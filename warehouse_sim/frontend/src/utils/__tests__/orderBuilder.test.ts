import { describe, it, expect } from 'vitest';
import {
  cloneExactOrder,
  createEmptyExactOrder,
  createEmptyOrderLine,
  estimateExactOrderCubature,
  sanitizeExactOrder,
  sanitizeExactOrders,
  validateAutoWaveConfigDraft,
  validateExactOrders,
  type AutoWaveDraftLike,
} from '../orderBuilder';
import type {
  AvailableCatalogItem,
  ExactOrderSpec,
  TargetCubatureSummary,
} from '../../types/warehouse';

const mockCatalog: AvailableCatalogItem[] = [
  {
    item_number: 'SKU-1001',
    name: 'Widget Alpha',
    abc_class: 'A',
    weight_kg_per_case: 12.5,
    default_pkv_code: 'PKV-STD',
    cases_per_layer: 8,
    layers_per_pallet: 5,
    case_volume_m3: 0.05,
  },
  {
    item_number: 'SKU-2002',
    name: 'Heavy Bolt Pack',
    abc_class: 'B',
    weight_kg_per_case: 80,
    default_pkv_code: 'PKV-HVY',
    cases_per_layer: 4,
    layers_per_pallet: 4,
    case_volume_m3: 0.02,
  },
];

const mockCubature: TargetCubatureSummary = {
  name: 'CUB-EURO-PALLET-STD',
  loading_aid_code: 'EURO',
  max_load_volume_m3: 1.75,
  max_weight_kg: 1000,
};

function makeBaseDraft(overrides: Partial<AutoWaveDraftLike> = {}): AutoWaveDraftLike {
  return {
    auto_generate_pios: true,
    auto_mode: 'statistical',
    auto_wave_batch_size: null,
    order_arrival_interval_s: 120,
    strategy_name: 'statistical_multi_sku',
    avg_items_needed_per_order: 4,
    sku_count_distribution: 'POISSON',
    avg_cases_per_item: 3,
    cases_per_item_distribution: 'POISSON',
    simultaneous_items_picked: 2,
    planned_start_lead_time_s: 600,
    staging_slack_time_s: 1800,
    exact_orders: [],
    exact_wave_queue: [],
    queue_exhausted_behavior: 'stop',
    ...overrides,
  };
}

describe('orderBuilder utilities', () => {
  describe('factories and cloning', () => {
    it('creates empty order lines defaulting to first catalog SKU or empty string', () => {
      expect(createEmptyOrderLine(mockCatalog)).toEqual({
        item_number: 'SKU-1001',
        cases_needed: 1,
      });
      expect(createEmptyOrderLine([])).toEqual({
        item_number: '',
        cases_needed: 1,
      });
      expect(createEmptyExactOrder(mockCatalog)).toEqual({
        lines: [{ item_number: 'SKU-1001', cases_needed: 1 }],
      });
    });

    it('deep-clones exact orders without sharing line or scalar references', () => {
      const original: ExactOrderSpec = {
        lines: [{ item_number: 'SKU-1001', cases_needed: 4 }],
        simultaneous_items_picked: 2,
        planned_start_lead_time_s: 300,
        staging_slack_time_s: 900,
      };
      const cloned = cloneExactOrder(original);

      expect(cloned).toEqual(original);
      expect(cloned).not.toBe(original);
      expect(cloned.lines[0]).not.toBe(original.lines[0]);

      cloned.lines[0].cases_needed = 99;
      cloned.simultaneous_items_picked = 5;
      expect(original.lines[0].cases_needed).toBe(4);
      expect(original.simultaneous_items_picked).toBe(2);
    });
  });

  describe('sanitizeExactOrder', () => {
    it('trims SKUs, enforces integer cases, omits null/undefined/non-finite overrides, and preserves zero lead time', () => {
      const dirty: ExactOrderSpec = {
        lines: [
          { item_number: '  SKU-1001 \t', cases_needed: 3.9 },
          { item_number: ' SKU-2002', cases_needed: Number.NaN },
        ],
        simultaneous_items_picked: null,
        planned_start_lead_time_s: 0,
        staging_slack_time_s: Number.POSITIVE_INFINITY,
      };

      const sanitized = sanitizeExactOrder(dirty);
      expect(sanitized).toEqual({
        lines: [
          { item_number: 'SKU-1001', cases_needed: 3 },
          { item_number: 'SKU-2002', cases_needed: 1 },
        ],
        planned_start_lead_time_s: 0,
      });
      expect('simultaneous_items_picked' in sanitized).toBe(false);
      expect('staging_slack_time_s' in sanitized).toBe(false);
    });

    it('preserves finite overrides and truncates simultaneous_items_picked across batches', () => {
      const result = sanitizeExactOrders([
        {
          lines: [{ item_number: ' SKU-2002 ', cases_needed: 5 }],
          simultaneous_items_picked: 2.8,
          planned_start_lead_time_s: 450,
          staging_slack_time_s: 1200,
        },
      ]);

      expect(result).toEqual([
        {
          lines: [{ item_number: 'SKU-2002', cases_needed: 5 }],
          simultaneous_items_picked: 2,
          planned_start_lead_time_s: 450,
          staging_slack_time_s: 1200,
        },
      ]);
    });
  });

  describe('estimateExactOrderCubature', () => {
    it('aggregates duplicate SKU lines and computes volume, weight, and pallet splits', () => {
      const order: ExactOrderSpec = {
        lines: [
          { item_number: ' SKU-1001 ', cases_needed: 20 }, // 1.00 m³, 250 kg
          { item_number: 'SKU-1001', cases_needed: 20 }, // +1.00 m³, +250 kg => total 2.00 m³ (> 1.75)
          { item_number: 'SKU-2002', cases_needed: 2 }, // +0.04 m³, +160 kg
        ],
      };

      const estimate = estimateExactOrderCubature(order, mockCatalog, mockCubature);
      expect(estimate.totalCases).toBe(42);
      expect(estimate.totalVolumeM3).toBeCloseTo(2.04, 6);
      expect(estimate.totalWeightKg).toBeCloseTo(660, 6);
      expect(estimate.unknownSkus).toEqual([]);
      expect(estimate.exceedsVolume).toBe(true);
      expect(estimate.exceedsWeight).toBe(false);
      expect(estimate.estimatedPallets).toBe(2);
      expect(estimate.hasCatalogMatch).toBe(true);
    });

    it('detects weight-driven pallet splitting even when volume fits on one pallet', () => {
      const order: ExactOrderSpec = {
        lines: [{ item_number: 'SKU-2002', cases_needed: 26 }], // 0.52 m³, 2080 kg (> 2 * 1000 kg)
      };

      const estimate = estimateExactOrderCubature(order, mockCatalog, mockCubature);
      expect(estimate.exceedsVolume).toBe(false);
      expect(estimate.exceedsWeight).toBe(true);
      expect(estimate.estimatedPallets).toBe(3);
    });

    it('does not flag overflow at exact boundary with floating-point drift', () => {
      // 35 * 0.05 = 1.75 m³ exact boundary
      const order: ExactOrderSpec = {
        lines: [{ item_number: 'SKU-1001', cases_needed: 35 }],
      };
      const estimate = estimateExactOrderCubature(order, mockCatalog, mockCubature);
      expect(estimate.totalVolumeM3).toBeCloseTo(1.75, 10);
      expect(estimate.exceedsVolume).toBe(false);
      expect(estimate.estimatedPallets).toBe(1);
    });

    it('tracks deduplicated unknown non-empty SKUs and handles null cubature safely', () => {
      const order: ExactOrderSpec = {
        lines: [
          { item_number: 'MISSING-1', cases_needed: 3 },
          { item_number: ' MISSING-1 ', cases_needed: 2 },
          { item_number: '   ', cases_needed: 4 },
        ],
      };

      const estimate = estimateExactOrderCubature(order, mockCatalog, null);
      expect(estimate.totalCases).toBe(9);
      expect(estimate.totalVolumeM3).toBe(0);
      expect(estimate.totalWeightKg).toBe(0);
      expect(estimate.unknownSkus).toEqual(['MISSING-1']);
      expect(estimate.hasCatalogMatch).toBe(false);
      expect(estimate.exceedsVolume).toBe(false);
      expect(estimate.exceedsWeight).toBe(false);
      expect(estimate.estimatedPallets).toBe(1);
    });
  });

  describe('validateExactOrders', () => {
    it('requires at least one order and one line per order', () => {
      expect(validateExactOrders([], mockCatalog)).toMatch(/at least one/i);
      expect(validateExactOrders([], mockCatalog, 'Wave #2')).toMatch(/Wave #2/);
      expect(validateExactOrders([{ lines: [] }], mockCatalog)).toMatch(
        /Order #1.*at least one SKU line/i,
      );
    });

    it('validates SKU presence, catalog membership, and positive integer cases', () => {
      expect(
        validateExactOrders([{ lines: [{ item_number: '   ', cases_needed: 1 }] }], mockCatalog),
      ).toMatch(/SKU item number is required/i);

      expect(
        validateExactOrders(
          [{ lines: [{ item_number: 'SKU-UNKNOWN', cases_needed: 2 }] }],
          mockCatalog,
        ),
      ).toMatch(/Unknown SKU "SKU-UNKNOWN"/i);

      // Allows manual SKU when catalog is empty
      expect(
        validateExactOrders(
          [{ lines: [{ item_number: 'CUSTOM-SKU', cases_needed: 2 }] }],
          [],
        ),
      ).toBeNull();

      expect(
        validateExactOrders([{ lines: [{ item_number: 'SKU-1001', cases_needed: 0 }] }], mockCatalog),
      ).toMatch(/integer >= 1/i);

      expect(
        validateExactOrders(
          [{ lines: [{ item_number: 'SKU-1001', cases_needed: 2.5 }] }],
          mockCatalog,
        ),
      ).toMatch(/integer >= 1/i);
    });

    it('validates optional per-order timing and concurrency overrides', () => {
      const validOrder: ExactOrderSpec = {
        lines: [{ item_number: 'SKU-1001', cases_needed: 2 }],
        simultaneous_items_picked: 1,
        planned_start_lead_time_s: 0,
        staging_slack_time_s: 0.5,
      };
      expect(validateExactOrders([validOrder], mockCatalog)).toBeNull();

      expect(
        validateExactOrders(
          [{ ...validOrder, simultaneous_items_picked: 0 }],
          mockCatalog,
        ),
      ).toMatch(/Simultaneous items picked/i);

      expect(
        validateExactOrders(
          [{ ...validOrder, simultaneous_items_picked: 1.5 }],
          mockCatalog,
        ),
      ).toMatch(/Simultaneous items picked/i);

      expect(
        validateExactOrders(
          [{ ...validOrder, planned_start_lead_time_s: -1 }],
          mockCatalog,
        ),
      ).toMatch(/Lead time/i);

      expect(
        validateExactOrders([{ ...validOrder, staging_slack_time_s: 0 }], mockCatalog),
      ).toMatch(/Slack time/i);
    });
  });

  describe('validateAutoWaveConfigDraft', () => {
    it('validates statistical config bounds and nullable batch size', () => {
      expect(validateAutoWaveConfigDraft(makeBaseDraft(), mockCatalog)).toBeNull();
      expect(
        validateAutoWaveConfigDraft(makeBaseDraft({ auto_wave_batch_size: 4 }), mockCatalog),
      ).toBeNull();

      expect(
        validateAutoWaveConfigDraft(makeBaseDraft({ order_arrival_interval_s: 0 }), mockCatalog),
      ).toMatch(/interval/i);
      expect(
        validateAutoWaveConfigDraft(makeBaseDraft({ avg_items_needed_per_order: 0 }), mockCatalog),
      ).toMatch(/Average items/i);
      expect(
        validateAutoWaveConfigDraft(makeBaseDraft({ avg_cases_per_item: -2 }), mockCatalog),
      ).toMatch(/Average cases/i);
      expect(
        validateAutoWaveConfigDraft(makeBaseDraft({ simultaneous_items_picked: 1.2 }), mockCatalog),
      ).toMatch(/Simultaneous/i);
      expect(
        validateAutoWaveConfigDraft(makeBaseDraft({ planned_start_lead_time_s: -0.1 }), mockCatalog),
      ).toMatch(/lead time/i);
      expect(
        validateAutoWaveConfigDraft(makeBaseDraft({ staging_slack_time_s: 0 }), mockCatalog),
      ).toMatch(/slack time/i);
      expect(
        validateAutoWaveConfigDraft(makeBaseDraft({ auto_wave_batch_size: 0 }), mockCatalog),
      ).toMatch(/batch size/i);
    });

    it('enforces exact_repeat and exact_queue requirements when auto_generate_pios is true', () => {
      expect(
        validateAutoWaveConfigDraft(
          makeBaseDraft({ auto_generate_pios: true, auto_mode: 'exact_repeat', exact_orders: [] }),
          mockCatalog,
        ),
      ).toMatch(/At least one exact picking order/i);

      expect(
        validateAutoWaveConfigDraft(
          makeBaseDraft({
            auto_generate_pios: true,
            auto_mode: 'exact_repeat',
            exact_orders: [{ lines: [{ item_number: 'SKU-1001', cases_needed: 3 }] }],
          }),
          mockCatalog,
        ),
      ).toBeNull();

      expect(
        validateAutoWaveConfigDraft(
          makeBaseDraft({
            auto_generate_pios: true,
            auto_mode: 'exact_queue',
            exact_wave_queue: [],
          }),
          mockCatalog,
        ),
      ).toMatch(/at least one wave/i);

      expect(
        validateAutoWaveConfigDraft(
          makeBaseDraft({
            auto_generate_pios: true,
            auto_mode: 'exact_queue',
            exact_wave_queue: [
              [{ lines: [{ item_number: 'SKU-1001', cases_needed: 2 }] }],
              [],
            ],
          }),
          mockCatalog,
        ),
      ).toMatch(/Wave #2/);

      expect(
        validateAutoWaveConfigDraft(
          makeBaseDraft({
            auto_generate_pios: true,
            auto_mode: 'exact_queue',
            exact_wave_queue: [
              [{ lines: [{ item_number: 'SKU-1001', cases_needed: 2 }] }],
              [{ lines: [{ item_number: 'SKU-2002', cases_needed: 1 }] }],
            ],
          }),
          mockCatalog,
        ),
      ).toBeNull();
    });

    it('allows empty exact_orders/queue when auto_generate_pios is false, but rejects empty inner waves and invalid lines', () => {
      expect(
        validateAutoWaveConfigDraft(
          makeBaseDraft({
            auto_generate_pios: false,
            auto_mode: 'exact_repeat',
            exact_orders: [],
            exact_wave_queue: [],
          }),
          mockCatalog,
        ),
      ).toBeNull();

      expect(
        validateAutoWaveConfigDraft(
          makeBaseDraft({
            auto_generate_pios: false,
            auto_mode: 'exact_queue',
            exact_wave_queue: [],
          }),
          mockCatalog,
        ),
      ).toBeNull();

      // Empty inner wave inside non-empty queue must be rejected even when auto_generate_pios is false
      expect(
        validateAutoWaveConfigDraft(
          makeBaseDraft({
            auto_generate_pios: false,
            auto_mode: 'statistical',
            exact_wave_queue: [[]],
          }),
          mockCatalog,
        ),
      ).toMatch(/Wave #1/);

      // Invalid line/override inside populated exact_orders must be rejected even when auto_generate_pios is false
      expect(
        validateAutoWaveConfigDraft(
          makeBaseDraft({
            auto_generate_pios: false,
            auto_mode: 'statistical',
            exact_orders: [{ lines: [{ item_number: 'SKU-1001', cases_needed: 0 }] }],
          }),
          mockCatalog,
        ),
      ).toMatch(/integer >= 1/i);
    });
  });
});
