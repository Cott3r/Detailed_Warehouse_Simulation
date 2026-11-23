import React, { useState } from 'react';
import { describe, it, expect, beforeEach, vi } from 'vitest';
import {
  render,
  screen,
  fireEvent,
  waitFor,
  within,
} from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { ZoneDetailPage } from '../pages/ZoneDetailPage';
import { ExactOrdersEditor } from '../components/orders/ExactOrdersEditor';
import { OrderGeneratorModal } from '../components/OrderGeneratorModal';
import {
  estimateExactOrderCubature,
  validateExactOrders,
} from '../utils/orderBuilder';
import { useSimStore, type SimStore } from '../store/useSimStore';
import type {
  AvailableCatalogItem,
  ExactOrderSpec,
  SKUBreakdownItem,
  StationaryLUSummary,
  TargetCubatureSummary,
  WarehouseSnapshotPayload,
  ZoneDetailResponse,
  ZoneSlug,
} from '../types/warehouse';

function makeSnapshot(
  overrides: Partial<WarehouseSnapshotPayload> = {},
): WarehouseSnapshotPayload {
  return {
    profile_id: 'warehouse_10000_skus',
    profile_name: 'warehouse_10000_skus',
    state_id: 'state-10k',
    state_name: '10k State',
    mode: 'LIVE',
    run_status: 'PAUSED',
    sim_time: 180,
    sim_time_formatted: '00:03:00',
    speed_multiplier: 1,
    high_speed_aggregation_active: false,
    high_bay_zone: {
      zone_id: 'ZONE_1_HIGH_BAY',
      total_pallets: 29510,
      full_pallets_count: 25000,
      partial_pallets_count: 4510,
      total_cases: 1180400,
      active_sku_count: 10000,
      sku_breakdown: [],
      sample_lus: [],
    },
    repacking_stations: [],
    scp_reserve_zone: {
      zone_id: 'ZONE_3_SCP_RESERVE',
      current_trays: 2500,
      inbound_reserved_trays: 12,
      max_trays: 5000,
      utilization_pct: 50,
      hours_of_supply: 4.0,
      target_hours_of_supply: 4.0,
      health_level: 'EMERALD',
      stocked_sku_count: 2500,
      sku_tray_counts: {},
      sample_trays: [],
    },
    picking_stations: [],
    shipping_buffer_zone: {
      zone_id: 'ZONE_5_SHIPPING_BUFFER',
      completed_pallets_count: 12,
      total_cases_shipped: 360,
      on_time_pct: 100,
      outbound_pallets: [],
    },
    corridors: {
      CORRIDOR_A_FORWARD: {
        corridor_id: 'CORRIDOR_A_FORWARD',
        source_zone: 'ZONE_1_HIGH_BAY',
        target_zone: 'ZONE_2_REPACKING',
        direction: 'FORWARD',
        loading_aid_type: 'PALLET',
        active_transit_count: 0,
        flow_rate_lus_per_min: 0,
        high_speed_aggregated_mode: false,
        in_transit_lus: [],
      },
      CORRIDOR_A_RETURN: {
        corridor_id: 'CORRIDOR_A_RETURN',
        source_zone: 'ZONE_2_REPACKING',
        target_zone: 'ZONE_1_HIGH_BAY',
        direction: 'RETURN',
        loading_aid_type: 'PALLET',
        active_transit_count: 0,
        flow_rate_lus_per_min: 0,
        high_speed_aggregated_mode: false,
        in_transit_lus: [],
      },
      CORRIDOR_B: {
        corridor_id: 'CORRIDOR_B',
        source_zone: 'ZONE_2_REPACKING',
        target_zone: 'ZONE_3_SCP_RESERVE',
        direction: 'UNIDIRECTIONAL',
        loading_aid_type: 'TRAY',
        active_transit_count: 0,
        flow_rate_lus_per_min: 0,
        high_speed_aggregated_mode: false,
        in_transit_lus: [],
      },
      CORRIDOR_C: {
        corridor_id: 'CORRIDOR_C',
        source_zone: 'ZONE_3_SCP_RESERVE',
        target_zone: 'ZONE_4_PICKING',
        direction: 'UNIDIRECTIONAL',
        loading_aid_type: 'TRAY',
        active_transit_count: 0,
        flow_rate_lus_per_min: 0,
        high_speed_aggregated_mode: false,
        in_transit_lus: [],
      },
      CORRIDOR_D: {
        corridor_id: 'CORRIDOR_D',
        source_zone: 'ZONE_4_PICKING',
        target_zone: 'ZONE_5_SHIPPING_BUFFER',
        direction: 'UNIDIRECTIONAL',
        loading_aid_type: 'PALLET',
        active_transit_count: 0,
        flow_rate_lus_per_min: 0,
        high_speed_aggregated_mode: false,
        in_transit_lus: [],
      },
    },
    ...overrides,
  };
}

function makeSkuBreakdownPage(count: number, startIdx = 1): SKUBreakdownItem[] {
  return Array.from({ length: count }, (_, idx) => {
    const num = startIdx + idx;
    const sku = `SKU-${String(num).padStart(5, '0')}`;
    return {
      item_id: `item-${num}`,
      item_number: sku,
      item_name: `Procedural Item ${num}`,
      abc_class: num % 5 === 0 ? 'A' : num % 3 === 0 ? 'B' : 'C',
      pallet_count: 3,
      full_pallet_count: 2,
      partial_pallet_count: 1,
      total_cases: 120,
    };
  });
}

function makeStationaryLupage(
  count: number,
  loadingAidType: 'PALLET' | 'TRAY' = 'PALLET',
  startIdx = 1,
): StationaryLUSummary[] {
  return Array.from({ length: count }, (_, idx) => {
    const num = startIdx + idx;
    const sku = `SKU-${String(((num - 1) % 100) + 1).padStart(5, '0')}`;
    return {
      lu_id: `lu-${num}`,
      lu_barcode: `${loadingAidType === 'PALLET' ? 'PLT' : 'TRY'}-${String(num).padStart(6, '0')}`,
      loading_aid_type: loadingAidType,
      is_full_pallet: loadingAidType === 'PALLET' && num % 2 === 1,
      is_homogeneous: true,
      is_robot_compatible: true,
      item_number: sku,
      pkv_code: 'PKV-STD',
      cubature_name: 'EURO-1200x800',
      quantity_cases: loadingAidType === 'PALLET' ? 40 : 1,
      quantity_layers: loadingAidType === 'PALLET' ? 4 : 1,
      current_load_volume_m3: 0,
      max_load_volume_m3: 1.5,
      allocated_order_number: null,
      enter_sim_time: 0,
    };
  });
}

function makeCatalogPreview(count: number, startIdx = 1): AvailableCatalogItem[] {
  return Array.from({ length: count }, (_, idx) => {
    const num = startIdx + idx;
    const sku = `SKU-${String(num).padStart(5, '0')}`;
    return {
      item_number: sku,
      name: `Catalog Product ${num}`,
      abc_class: num <= 10 ? 'A' : num <= 30 ? 'B' : 'C',
      weight_kg_per_case: 10,
      default_pkv_code: 'PKV-STD',
      cases_per_layer: 8,
      layers_per_pallet: 5,
      case_volume_m3: 0.025,
    };
  });
}

const mockCubature: TargetCubatureSummary = {
  name: 'CUB-EURO-PALLET-STD',
  loading_aid_code: 'EURO',
  max_load_volume_m3: 1.75,
  max_weight_kg: 1000,
};

function renderZonePage(zoneSlug: ZoneSlug) {
  return render(
    <MemoryRouter>
      <ZoneDetailPage zoneSlug={zoneSlug} />
    </MemoryRouter>,
  );
}

describe('Phase 2 ZoneDetail & Order Generator 10k-SKU Scalability', () => {
  let fetchZoneDetailSpy: ReturnType<typeof vi.fn>;
  let selectEntitySpy: ReturnType<typeof vi.fn>;
  let searchCatalogSpy: ReturnType<typeof vi.fn>;
  let generateOrdersSpy: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    fetchZoneDetailSpy = vi.fn().mockResolvedValue(undefined);
    selectEntitySpy = vi.fn().mockResolvedValue(undefined);
    searchCatalogSpy = vi.fn().mockResolvedValue({
      total_count: 10000,
      returned_count: 1,
      has_more: false,
      items: [
        {
          item_number: 'SKU-08421',
          name: 'Precision Gear 8421',
          abc_class: 'C',
          weight_kg_per_case: 12,
          default_pkv_code: 'PKV-C',
          cases_per_layer: 8,
          layers_per_pallet: 5,
          case_volume_m3: 0.025,
        },
      ],
    });
    generateOrdersSpy = vi.fn().mockResolvedValue({
      generated_count: 1,
      pio_numbers: ['PIO-009999'],
    });

    useSimStore.setState({
      activeProfileId: 'warehouse_10000_skus',
      activeStateId: 'state-10k',
      snapshot: makeSnapshot(),
      mode: 'LIVE',
      replaySimTime: null,
      dataRevision: 0,
      zoneDetail: null,
      isLoadingZoneDetail: false,
      catalogTotalCount: 10000,
      catalogIsTruncated: true,
      knownCatalogItems: {},
      isOrderModalOpen: false,
      fetchZoneDetail: fetchZoneDetailSpy as unknown as SimStore['fetchZoneDetail'],
      selectEntity: selectEntitySpy as unknown as SimStore['selectEntity'],
      searchCatalog: searchCatalogSpy as unknown as SimStore['searchCatalog'],
      generateOrders: generateOrdersSpy as unknown as SimStore['generateOrders'],
    });
  });

  describe('ZoneDetailPage & ZoneSpecificViews 10k-SKU server pagination and search', () => {
    it('displays 29,510 LUs and 10,000 SKUs for paginated Zone 1 High Bay and forwards LU & SKU pagination/search/filter queries to fetchZoneDetail', async () => {
      const paginatedHighBay: ZoneDetailResponse = {
        profile_id: 'warehouse_10000_skus',
        state_id: 'state-10k',
        sim_time: 180,
        sim_time_formatted: '00:03:00',
        zone_id: 'ZONE_1_HIGH_BAY',
        zone_name: 'High Bay Reserve',
        metrics: {
          total_pallets: 29510,
          full_pallets_count: 25000,
          partial_pallets_count: 4510,
          total_cases: 1180400,
          active_sku_count: 10000,
        },
        sku_breakdown: makeSkuBreakdownPage(100, 1),
        stationary_lus: makeStationaryLupage(100, 'PALLET', 1),
        total_lus_count: 29510,
        filtered_lus_count: 29510,
        has_more_lus: true,
        total_skus_count: 10000,
        filtered_skus_count: 10000,
        has_more_skus: true,
        is_paginated: true,
        stations: [],
        inbound_queues: [],
        outbound_queues: [],
        extra: {},
      };

      useSimStore.setState({ zoneDetail: paginatedHighBay });
      renderZonePage('high-bay');

      // Initial mount triggers standard fetchZoneDetail('ZONE_1_HIGH_BAY', undefined)
      await waitFor(() => {
        expect(fetchZoneDetailSpy).toHaveBeenCalledWith(
          'ZONE_1_HIGH_BAY',
          undefined,
        );
      });

      // Exact server totals are displayed in header summary and badges
      expect(screen.getByTestId('zone-summary-lus')).toHaveTextContent('29510');
      expect(screen.getByTestId('zone-summary-skus')).toHaveTextContent('10000');
      expect(screen.getByTestId('high-bay-sku-count-badge')).toHaveTextContent(
        '10,000 SKUs',
      );
      expect(screen.getByTestId('lu-explorer-count-badge')).toHaveTextContent(
        '29,510',
      );
      expect(screen.getByTestId('sku-table-range')).toHaveTextContent(
        'Showing 1–100 of 10,000',
      );
      expect(screen.getByTestId('lu-explorer-range')).toHaveTextContent(
        'Showing 1–100 of 29,510',
      );

      // Clicking Next Page on SKU Breakdown table invokes fetchZoneDetail with skuOffset: 100
      fireEvent.click(screen.getByTestId('sku-page-next'));
      await waitFor(() => {
        expect(fetchZoneDetailSpy).toHaveBeenLastCalledWith(
          'ZONE_1_HIGH_BAY',
          expect.objectContaining({
            limit: 100,
            offset: 0,
            skuLimit: 100,
            skuOffset: 100,
          }),
        );
      });

      // Typing in SKU search box debounces and queries skuSearch on server with skuOffset reset to 0
      fireEvent.change(screen.getByTestId('sku-table-search'), {
        target: { value: 'SKU-09999' },
      });
      await waitFor(
        () => {
          expect(fetchZoneDetailSpy).toHaveBeenLastCalledWith(
            'ZONE_1_HIGH_BAY',
            expect.objectContaining({
              skuLimit: 100,
              skuOffset: 0,
              skuSearch: 'SKU-09999',
            }),
          );
        },
        { timeout: 1000 },
      );

      // Clicking a SKU row filters the 29,510-pallet explorer server-side via skuFilter
      fireEvent.click(screen.getByTestId('sku-row-SKU-00001'));
      await waitFor(() => {
        expect(fetchZoneDetailSpy).toHaveBeenLastCalledWith(
          'ZONE_1_HIGH_BAY',
          expect.objectContaining({
            skuFilter: 'SKU-00001',
            offset: 0,
          }),
        );
      });

      // Clicking Next Page on LU Explorer requests offset: 100
      fireEvent.click(screen.getByTestId('lu-page-next'));
      await waitFor(() => {
        expect(fetchZoneDetailSpy).toHaveBeenLastCalledWith(
          'ZONE_1_HIGH_BAY',
          expect.objectContaining({
            limit: 100,
            offset: 100,
            skuFilter: 'SKU-00001',
          }),
        );
      });

      // Typing in LU Explorer search box triggers server search with offset reset to 0
      fireEvent.change(screen.getByTestId('lu-explorer-search'), {
        target: { value: 'PLT-029510' },
      });
      await waitFor(
        () => {
          expect(fetchZoneDetailSpy).toHaveBeenLastCalledWith(
            'ZONE_1_HIGH_BAY',
            expect.objectContaining({
              offset: 0,
              search: 'PLT-029510',
            }),
          );
        },
        { timeout: 1000 },
      );
    });

    it('computes Zone 3 Picking Reserve tray share percentages against total current_trays (2,500) rather than the 100-SKU page sum when paginated', () => {
      const skuTrayCountsPage: Record<string, number> = {};
      for (let idx = 1; idx <= 100; idx += 1) {
        skuTrayCountsPage[`SKU-${String(idx).padStart(5, '0')}`] = idx === 1 ? 50 : 1;
      }

      const paginatedZone3: ZoneDetailResponse = {
        profile_id: 'warehouse_10000_skus',
        state_id: 'state-10k',
        sim_time: 180,
        sim_time_formatted: '00:03:00',
        zone_id: 'ZONE_3_SCP_RESERVE',
        zone_name: 'Picking Reserve',
        metrics: {
          current_trays: 2500,
          inbound_reserved_trays: 10,
          max_trays: 5000,
          utilization_pct: 50.0,
          hours_of_supply: 3.5,
          target_hours_of_supply: 4.0,
          health_level: 'EMERALD',
          stocked_sku_count: 2500,
          sku_tray_counts: skuTrayCountsPage,
        },
        sku_breakdown: [],
        stationary_lus: makeStationaryLupage(100, 'TRAY', 1),
        total_lus_count: 2500,
        filtered_lus_count: 2500,
        has_more_lus: true,
        total_skus_count: 2500,
        filtered_skus_count: 2500,
        has_more_skus: true,
        is_paginated: true,
        stations: [],
        inbound_queues: [],
        outbound_queues: [],
        extra: {},
      };

      useSimStore.setState({ zoneDetail: paginatedZone3 });
      renderZonePage('picking-reserve');

      expect(screen.getByTestId('zone-summary-skus')).toHaveTextContent('2500');
      expect(
        screen.getByTestId('picking-reserve-sku-count-badge'),
      ).toHaveTextContent('2,500 SKUs');

      // SKU-00001 has 50 trays out of 2,500 current_trays => 2.0% (NOT 50 / 149 = 33.6%)
      const firstRow = screen.getByTestId('sku-tray-row-SKU-00001');
      expect(within(firstRow).getByText('50')).toBeInTheDocument();
      expect(within(firstRow).getByText('2.0%')).toBeInTheDocument();
    });

    it('renders small untruncated Zone 1 High Bay (<= 50 SKUs, is_paginated: false) without extra server pagination calls or SKU pagination controls', async () => {
      const smallHighBay: ZoneDetailResponse = {
        profile_id: 'default_warehouse',
        state_id: 'state-small',
        sim_time: 60,
        sim_time_formatted: '00:01:00',
        zone_id: 'ZONE_1_HIGH_BAY',
        zone_name: 'High Bay Reserve',
        metrics: {
          total_pallets: 16,
          full_pallets_count: 14,
          partial_pallets_count: 2,
          total_cases: 640,
          active_sku_count: 8,
        },
        sku_breakdown: makeSkuBreakdownPage(8, 1),
        stationary_lus: makeStationaryLupage(16, 'PALLET', 1),
        total_lus_count: 16,
        total_skus_count: 8,
        is_paginated: false,
        has_more_lus: false,
        has_more_skus: false,
        stations: [],
        inbound_queues: [],
        outbound_queues: [],
        extra: {},
      };

      useSimStore.setState({ zoneDetail: smallHighBay });
      renderZonePage('high-bay');

      await waitFor(() => {
        expect(fetchZoneDetailSpy).toHaveBeenCalledTimes(1);
      });

      expect(screen.queryByTestId('sku-table-search')).not.toBeInTheDocument();
      expect(screen.queryByTestId('sku-page-next')).not.toBeInTheDocument();

      // Clicking a SKU row filters locally without triggering another server fetchZoneDetail call
      fireEvent.click(screen.getByTestId('sku-row-SKU-00001'));
      expect(fetchZoneDetailSpy).toHaveBeenCalledTimes(1);
    });
  });

  describe('ExactOrdersEditor searchable combobox & orderBuilder truncated-catalog validation', () => {
    it('renders role="combobox" for truncated 10k-SKU catalog, searches via onSearchCatalog, updates order line to SKU-08421, and shows zero Unknown SKU errors', async () => {
      const preview50 = makeCatalogPreview(50, 1);
      const onSearchCatalog = vi.fn().mockResolvedValue([
        {
          item_number: 'SKU-08421',
          name: 'Precision Gear 8421',
          abc_class: 'C',
          weight_kg_per_case: 12,
          default_pkv_code: 'PKV-C',
          cases_per_layer: 8,
          layers_per_pallet: 5,
          case_volume_m3: 0.025,
        } satisfies AvailableCatalogItem,
      ]);

      const Wrapper: React.FC = () => {
        const [orders, setOrders] = useState<ExactOrderSpec[]>([
          { lines: [{ item_number: 'SKU-00001', cases_needed: 10 }] },
        ]);
        return (
          <div>
            <ExactOrdersEditor
              orders={orders}
              onChange={setOrders}
              availableItems={preview50}
              targetCubature={mockCubature}
              catalogTotalCount={10000}
              catalogIsTruncated={true}
              onSearchCatalog={onSearchCatalog}
            />
            <pre data-testid="orders-state">{JSON.stringify(orders)}</pre>
          </div>
        );
      };

      render(<Wrapper />);

      const combobox = screen.getByRole('combobox', {
        name: 'Order 1 Line 1 SKU',
      }) as HTMLInputElement;
      expect(combobox.tagName).toBe('INPUT');
      expect(combobox.value).toBe('SKU-00001');

      // Focus opens listbox capped at max 50 options (never 10,000 DOM nodes)
      fireEvent.focus(combobox);
      const initialOptions = screen.getAllByRole('option');
      expect(initialOptions.length).toBeLessThanOrEqual(50);

      // Type SKU-08421 -> debounced server catalog lookup
      fireEvent.change(combobox, { target: { value: 'SKU-08421' } });
      await waitFor(
        () => {
          expect(onSearchCatalog).toHaveBeenCalledWith('SKU-08421');
        },
        { timeout: 1000 },
      );

      const matchedOption = await screen.findByRole('option', {
        name: /SKU-08421 — Precision Gear 8421/i,
      });
      fireEvent.click(matchedOption);

      expect(combobox.value).toBe('SKU-08421');
      expect(JSON.parse(screen.getByTestId('orders-state').textContent || '[]')).toEqual([
        { lines: [{ item_number: 'SKU-08421', cases_needed: 10 }] },
      ]);

      // Cubature uses SKU-08421 (10 * 0.025 = 0.25 m³, 10 * 12 = 120.0 kg) and no Unknown SKU error appears
      expect(
        screen.getByTestId('exact-editor-order-0-cubature'),
      ).toHaveTextContent('Vol: 0.25/1.75 m³ · Wt: 120.0/1000.0 kg');
      expect(
        screen.queryByText(/Unlisted SKU\(s\) not in profile catalog/i),
      ).not.toBeInTheDocument();
      expect(screen.queryByText(/Unknown SKU/i)).not.toBeInTheDocument();
    });

    it('validates and estimates cubature for knownCatalogItems and truncated un-hydrated SKUs without false Unknown SKU errors', () => {
      const preview50 = makeCatalogPreview(50, 1);
      const knownCatalogItems: Record<string, AvailableCatalogItem> = {
        'SKU-08421': {
          item_number: 'SKU-08421',
          name: 'Precision Gear 8421',
          abc_class: 'C',
          weight_kg_per_case: 12,
          default_pkv_code: 'PKV-C',
          cases_per_layer: 8,
          layers_per_pallet: 5,
          case_volume_m3: 0.025,
        },
      };

      const orderWithSearchedSku: ExactOrderSpec = {
        lines: [{ item_number: 'SKU-08421', cases_needed: 20 }],
      };

      // Server-searched item in knownCatalogItems validates even when catalogIsTruncated is false
      expect(
        validateExactOrders([orderWithSearchedSku], preview50, {
          knownCatalogItems,
          catalogIsTruncated: false,
        }),
      ).toBeNull();

      const cubature = estimateExactOrderCubature(
        orderWithSearchedSku,
        preview50,
        mockCubature,
        {
          knownCatalogItems,
          catalogIsTruncated: true,
        },
      );
      expect(cubature.totalCases).toBe(20);
      expect(cubature.totalVolumeM3).toBeCloseTo(0.5, 6);
      expect(cubature.totalWeightKg).toBeCloseTo(240, 6);
      expect(cubature.unknownSkus).toEqual([]);
      expect(cubature.hasCatalogMatch).toBe(true);

      // Un-hydrated saved SKU outside the 50-item preview passes client validation when catalogIsTruncated is true
      const unhydratedOrder: ExactOrderSpec = {
        lines: [{ item_number: 'SKU-09995', cases_needed: 4 }],
      };
      expect(
        validateExactOrders([unhydratedOrder], preview50, {
          knownCatalogItems,
          catalogIsTruncated: true,
        }),
      ).toBeNull();

      // When catalogIsTruncated is false, an unlisted SKU is still rejected
      expect(
        validateExactOrders([unhydratedOrder], preview50, {
          knownCatalogItems,
          catalogIsTruncated: false,
        }),
      ).toMatch(/Unknown SKU "SKU-09995"/i);
    });

    it('preserves native <select> for small 8-SKU untruncated catalogs and submits exact orders from OrderGeneratorModal on 10k-SKU catalogs', async () => {
      const small8 = makeCatalogPreview(8, 1);
      const { unmount } = render(
        <ExactOrdersEditor
          orders={[{ lines: [{ item_number: 'SKU-00001', cases_needed: 2 }] }]}
          onChange={vi.fn()}
          availableItems={small8}
          targetCubature={mockCubature}
          catalogTotalCount={8}
          catalogIsTruncated={false}
        />,
      );

      const nativeSelect = screen.getByLabelText('Order 1 Line 1 SKU');
      expect(nativeSelect.tagName).toBe('SELECT');
      expect(nativeSelect.querySelectorAll('option')).toHaveLength(8);
      unmount();

      // Render OrderGeneratorModal with 10,000-SKU truncated config
      const preview50 = makeCatalogPreview(50, 1);
      useSimStore.setState({
        isOrderModalOpen: true,
        orderModalTab: 'manual',
        catalogTotalCount: 10000,
        catalogIsTruncated: true,
        knownCatalogItems: {
          'SKU-08421': {
            item_number: 'SKU-08421',
            name: 'Precision Gear 8421',
            abc_class: 'C',
            weight_kg_per_case: 12,
            default_pkv_code: 'PKV-C',
            cases_per_layer: 8,
            layers_per_pallet: 5,
            case_volume_m3: 0.025,
          },
        },
        ordersConfig: {
          profile_id: 'warehouse_10000_skus',
          state_id: 'state-10k',
          sim_time: 180,
          auto_generate_pios: false,
          order_arrival_interval_s: 60,
          next_wave_sim_time: null,
          auto_mode: 'statistical',
          strategy_name: 'statistical_multi_sku',
          auto_wave_batch_size: null,
          avg_items_needed_per_order: 4,
          sku_count_distribution: 'POISSON',
          avg_cases_per_item: 3,
          cases_per_item_distribution: 'POISSON',
          simultaneous_items_picked: 2,
          planned_start_lead_time_s: 600,
          staging_slack_time_s: 1800,
          target_outbound_cubature: 'CUB-EURO-PALLET-STD',
          random_seed: 42,
          custom_options: {},
          exact_orders: [],
          exact_wave_queue: [],
          exact_wave_cursor: 0,
          remaining_exact_waves: 0,
          queue_exhausted_behavior: 'stop',
          target_cubature: mockCubature,
          available_items: preview50,
          catalog_total_count: 10000,
          catalog_is_truncated: true,
        },
      });

      render(<OrderGeneratorModal />);

      fireEvent.click(screen.getByTestId('manual-mode-exact'));
      const modalCombobox = screen.getByRole('combobox', {
        name: 'Order 1 Line 1 SKU',
      });
      fireEvent.change(modalCombobox, { target: { value: 'SKU-08421' } });
      fireEvent.click(screen.getByRole('button', { name: /Generate Wave/i }));

      await waitFor(() => {
        expect(generateOrdersSpy).toHaveBeenCalledWith({
          mode: 'exact',
          exact_orders: [
            {
              lines: [{ item_number: 'SKU-08421', cases_needed: 1 }],
            },
          ],
        });
      });
      expect(screen.queryByTestId('modal-error-banner')).not.toBeInTheDocument();
    });
  });
});
