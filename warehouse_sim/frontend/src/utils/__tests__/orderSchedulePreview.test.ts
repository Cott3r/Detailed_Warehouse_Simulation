import { describe, it, expect } from 'vitest';
import {
  computeManualBatchSchedulePreview,
  round6,
  type ManualSchedulePreviewInput,
} from '../orderSchedulePreview';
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

function makeStatisticalInput(
  overrides: Partial<ManualSchedulePreviewInput> = {},
): ManualSchedulePreviewInput {
  return {
    mode: 'statistical',
    simTime: 100,
    defaultLeadTimeS: 600,
    fastestPickingCaseTimeS: 2,
    transitTimeS: 30,
    maxConcurrentOrders: null,
    staggerGapS: 0,
    physicalPickingStations: 2,
    statistical: {
      count: 4,
      avgItemsNeeded: 4,
      avgCasesPerItem: 3,
    },
    ...overrides,
  };
}

describe('computeManualBatchSchedulePreview', () => {
  it('computes single-wave statistical preview when concurrency limiting is disabled', () => {
    const preview = computeManualBatchSchedulePreview(makeStatisticalInput());

    // expectedCases = 4 * 3 = 12 => estDuration = 12 * 2 + 30 = 54
    expect(preview).toEqual({
      totalOrders: 4,
      estimatedPallets: 4,
      staggeredPallets: 4,
      pinnedOrders: 0,
      pinnedPallets: 0,
      concurrencyLanes: null,
      waveSlotDepth: 1,
      estimatedStartS: 700,
      estimatedFinishS: 754,
      estimatedSpanS: 54,
      hasTimingMetadata: true,
      exceedsPhysicalStations: false,
      physicalPickingStations: 2,
      isValidInput: true,
    });
  });

  it('packs statistical batch across concurrency lanes with staggerGapS', () => {
    const preview = computeManualBatchSchedulePreview(
      makeStatisticalInput({
        maxConcurrentOrders: 2,
        staggerGapS: 30,
        statistical: {
          count: 5,
          avgItemsNeeded: 4,
          avgCasesPerItem: 3,
        },
      }),
    );

    const estDuration = 12 * 2 + 30; // 54
    const baseStart = 100 + 600; // 700
    const expectedFinish = baseStart + 3 * estDuration + 2 * 30; // 700 + 162 + 60 = 922

    expect(preview.isValidInput).toBe(true);
    expect(preview.totalOrders).toBe(5);
    expect(preview.estimatedPallets).toBe(5);
    expect(preview.staggeredPallets).toBe(5);
    expect(preview.concurrencyLanes).toBe(2);
    expect(preview.waveSlotDepth).toBe(3);
    expect(preview.estimatedStartS).toBe(baseStart);
    expect(preview.estimatedFinishS).toBe(expectedFinish);
    expect(preview.estimatedSpanS).toBe(expectedFinish - baseStart);
    expect(preview.exceedsPhysicalStations).toBe(false);
  });

  it('balances heterogeneous exact orders across lanes by earliest finish time', () => {
    const orders: ExactOrderSpec[] = [
      { lines: [{ item_number: 'SKU-1001', cases_needed: 20 }] }, // 20 * 5 + 10 = 110s
      { lines: [{ item_number: 'SKU-1001', cases_needed: 2 }] }, // 2 * 5 + 10 = 20s
      { lines: [{ item_number: 'SKU-1001', cases_needed: 2 }] }, // 2 * 5 + 10 = 20s
    ];

    const preview = computeManualBatchSchedulePreview({
      mode: 'exact',
      simTime: 0,
      defaultLeadTimeS: 600,
      fastestPickingCaseTimeS: 5,
      transitTimeS: 10,
      maxConcurrentOrders: 2,
      staggerGapS: 0,
      physicalPickingStations: 2,
      exact: {
        orders,
        availableItems: mockCatalog,
        targetCubature: mockCubature,
      },
    });

    // Lane 0: Order 1 [600, 710] (depth 1)
    // Lane 1: Order 2 [600, 620] -> Order 3 [620, 640] (depth 2)
    expect(preview.isValidInput).toBe(true);
    expect(preview.totalOrders).toBe(3);
    expect(preview.estimatedPallets).toBe(3);
    expect(preview.waveSlotDepth).toBe(2);
    expect(preview.estimatedStartS).toBe(600);
    expect(preview.estimatedFinishS).toBe(710);
    expect(preview.estimatedSpanS).toBe(110);

    // If Order 3 is heavy (30 cases = 160s), Lane 1 finishes at 620 + 160 = 780 > 710
    const heavyThirdPreview = computeManualBatchSchedulePreview({
      mode: 'exact',
      simTime: 0,
      defaultLeadTimeS: 600,
      fastestPickingCaseTimeS: 5,
      transitTimeS: 10,
      maxConcurrentOrders: 2,
      staggerGapS: 15,
      physicalPickingStations: 2,
      exact: {
        orders: [
          orders[0],
          orders[1],
          { lines: [{ item_number: 'SKU-1001', cases_needed: 30 }] },
        ],
        availableItems: mockCatalog,
        targetCubature: mockCubature,
      },
    });
    // Lane 1: Order 2 [600, 620], gap 15 -> Order 3 [635, 795]
    expect(heavyThirdPreview.waveSlotDepth).toBe(2);
    expect(heavyThirdPreview.estimatedFinishS).toBe(795);
    expect(heavyThirdPreview.estimatedSpanS).toBe(195);
  });

  it('preserves pinned exact orders without advancing concurrency lanes', () => {
    const orders: ExactOrderSpec[] = [
      {
        lines: [{ item_number: 'SKU-1001', cases_needed: 4 }],
        planned_start_lead_time_s: 10, // pinned at simTime + 10 = 110
      },
      { lines: [{ item_number: 'SKU-1001', cases_needed: 4 }] }, // unpinned -> lane 0 start 700
      { lines: [{ item_number: 'SKU-1001', cases_needed: 4 }] }, // unpinned -> lane 0 start 760
    ];

    const preview = computeManualBatchSchedulePreview({
      mode: 'exact',
      simTime: 100,
      defaultLeadTimeS: 600,
      fastestPickingCaseTimeS: 5,
      transitTimeS: 10,
      maxConcurrentOrders: 1,
      staggerGapS: 30,
      physicalPickingStations: 2,
      exact: {
        orders,
        availableItems: mockCatalog,
        targetCubature: mockCubature,
      },
    });

    // estDuration = 4 * 5 + 10 = 30s
    // Pinned order: [110, 140], does not touch lane 0
    // Unpinned #1: [700, 730], Unpinned #2: [760, 790]
    expect(preview.isValidInput).toBe(true);
    expect(preview.totalOrders).toBe(3);
    expect(preview.estimatedPallets).toBe(3);
    expect(preview.pinnedOrders).toBe(1);
    expect(preview.pinnedPallets).toBe(1);
    expect(preview.staggeredPallets).toBe(2);
    expect(preview.waveSlotDepth).toBe(2);
    expect(preview.estimatedStartS).toBe(110);
    expect(preview.estimatedFinishS).toBe(790);
    expect(preview.estimatedSpanS).toBe(680);

    // When all orders are pinned (including explicit 0 lead time), waveSlotDepth is 0
    const allPinned = computeManualBatchSchedulePreview({
      mode: 'exact',
      simTime: 50,
      defaultLeadTimeS: 600,
      fastestPickingCaseTimeS: 2,
      transitTimeS: 10,
      maxConcurrentOrders: 2,
      staggerGapS: 20,
      physicalPickingStations: 2,
      exact: {
        orders: [
          {
            lines: [{ item_number: 'SKU-1001', cases_needed: 5 }],
            planned_start_lead_time_s: 0,
          },
        ],
        availableItems: mockCatalog,
        targetCubature: mockCubature,
      },
    });
    expect(allPinned.pinnedOrders).toBe(1);
    expect(allPinned.staggeredPallets).toBe(0);
    expect(allPinned.waveSlotDepth).toBe(0);
    expect(allPinned.estimatedStartS).toBe(50);
    expect(allPinned.estimatedFinishS).toBe(70);
    expect(allPinned.estimatedSpanS).toBe(20);
  });

  it('expands multi-pallet cubature overflow orders into staggered pallet slots', () => {
    // SKU-2002: 80 kg/case, 26 cases => 2080 kg (> 2 * 1000 kg => 3 pallets)
    const orders: ExactOrderSpec[] = [
      { lines: [{ item_number: 'SKU-2002', cases_needed: 26 }] },
    ];

    const preview = computeManualBatchSchedulePreview({
      mode: 'exact',
      simTime: 0,
      defaultLeadTimeS: 600,
      fastestPickingCaseTimeS: 3,
      transitTimeS: 10,
      maxConcurrentOrders: 2,
      staggerGapS: 15,
      physicalPickingStations: 2,
      exact: {
        orders,
        availableItems: mockCatalog,
        targetCubature: mockCubature,
      },
    });

    const perPalletDur = round6((26 / 3) * 3 + 10); // round6(26 + 10) = 36
    // Lane 0 gets 2 pallets: [600, 636] -> [651, 687]; Lane 1 gets 1 pallet: [600, 636]
    expect(preview.isValidInput).toBe(true);
    expect(preview.totalOrders).toBe(1);
    expect(preview.estimatedPallets).toBe(3);
    expect(preview.staggeredPallets).toBe(3);
    expect(preview.waveSlotDepth).toBe(2);
    expect(preview.estimatedStartS).toBe(600);
    expect(preview.estimatedFinishS).toBe(round6(600 + 2 * perPalletDur + 15));
    expect(preview.estimatedSpanS).toBe(round6(2 * perPalletDur + 15));
  });

  it('detects when maxConcurrentOrders exceeds physicalPickingStations', () => {
    const exceeds = computeManualBatchSchedulePreview(
      makeStatisticalInput({
        maxConcurrentOrders: 4,
        physicalPickingStations: 2,
      }),
    );
    expect(exceeds.exceedsPhysicalStations).toBe(true);
    expect(exceeds.physicalPickingStations).toBe(2);

    const equal = computeManualBatchSchedulePreview(
      makeStatisticalInput({
        maxConcurrentOrders: 2,
        physicalPickingStations: 2,
      }),
    );
    expect(equal.exceedsPhysicalStations).toBe(false);

    const unknownStations = computeManualBatchSchedulePreview(
      makeStatisticalInput({
        maxConcurrentOrders: 4,
        physicalPickingStations: null,
      }),
    );
    expect(unknownStations.exceedsPhysicalStations).toBe(false);
    expect(unknownStations.physicalPickingStations).toBeNull();

    const unlimited = computeManualBatchSchedulePreview(
      makeStatisticalInput({
        maxConcurrentOrders: null,
        physicalPickingStations: 2,
      }),
    );
    expect(unlimited.exceedsPhysicalStations).toBe(false);
  });

  it('degrades gracefully when timing metadata is missing', () => {
    const previewNoGap = computeManualBatchSchedulePreview(
      makeStatisticalInput({
        fastestPickingCaseTimeS: null,
        transitTimeS: null,
        maxConcurrentOrders: 2,
        staggerGapS: 0,
        physicalPickingStations: 1,
        statistical: { count: 5, avgItemsNeeded: 4, avgCasesPerItem: 3 },
      }),
    );

    expect(previewNoGap.isValidInput).toBe(true);
    expect(previewNoGap.hasTimingMetadata).toBe(false);
    expect(previewNoGap.concurrencyLanes).toBe(2);
    expect(previewNoGap.waveSlotDepth).toBe(3);
    expect(previewNoGap.estimatedStartS).toBe(700);
    expect(previewNoGap.estimatedFinishS).toBeNull();
    expect(previewNoGap.estimatedSpanS).toBeNull();
    expect(previewNoGap.exceedsPhysicalStations).toBe(true);

    const partialMissing = computeManualBatchSchedulePreview(
      makeStatisticalInput({
        fastestPickingCaseTimeS: 2,
        transitTimeS: null,
        maxConcurrentOrders: 2,
        staggerGapS: 30,
        statistical: { count: 5, avgItemsNeeded: 4, avgCasesPerItem: 3 },
      }),
    );
    expect(partialMissing.hasTimingMetadata).toBe(false);
    expect(partialMissing.waveSlotDepth).toBe(3);
    expect(partialMissing.estimatedFinishS).toBeNull();
    expect(partialMissing.estimatedSpanS).toBeNull();
  });

  it('returns isValidInput=false without throwing on invalid or intermediate inputs', () => {
    const invalidCount = computeManualBatchSchedulePreview(
      makeStatisticalInput({
        statistical: { count: 0, avgItemsNeeded: 4, avgCasesPerItem: 3 },
      }),
    );
    expect(invalidCount.isValidInput).toBe(false);
    expect(invalidCount.waveSlotDepth).toBe(0);
    expect(invalidCount.estimatedStartS).toBeNull();

    const nanSimTime = computeManualBatchSchedulePreview(
      makeStatisticalInput({ simTime: Number.NaN }),
    );
    expect(nanSimTime.isValidInput).toBe(false);

    const nanLanes = computeManualBatchSchedulePreview(
      makeStatisticalInput({ maxConcurrentOrders: Number.NaN }),
    );
    expect(nanLanes.isValidInput).toBe(false);
    expect(nanLanes.concurrencyLanes).toBeNull();

    const negativeGap = computeManualBatchSchedulePreview(
      makeStatisticalInput({ maxConcurrentOrders: 2, staggerGapS: -5 }),
    );
    expect(negativeGap.isValidInput).toBe(false);

    const invalidExact = computeManualBatchSchedulePreview({
      mode: 'exact',
      simTime: 0,
      defaultLeadTimeS: 600,
      fastestPickingCaseTimeS: 2,
      transitTimeS: 10,
      maxConcurrentOrders: 2,
      staggerGapS: 0,
      physicalPickingStations: 2,
      exact: {
        orders: [{ lines: [{ item_number: 'SKU-1001', cases_needed: Number.NaN }] }],
        availableItems: mockCatalog,
        targetCubature: mockCubature,
      },
    });
    expect(invalidExact.isValidInput).toBe(false);

    const negativeLeadExact = computeManualBatchSchedulePreview({
      mode: 'exact',
      simTime: 0,
      defaultLeadTimeS: 600,
      fastestPickingCaseTimeS: 2,
      transitTimeS: 10,
      maxConcurrentOrders: 2,
      physicalPickingStations: 2,
      exact: {
        orders: [
          {
            lines: [{ item_number: 'SKU-1001', cases_needed: 2 }],
            planned_start_lead_time_s: -10,
          },
        ],
        availableItems: mockCatalog,
        targetCubature: mockCubature,
      },
    });
    expect(negativeLeadExact.isValidInput).toBe(false);
  });
});
