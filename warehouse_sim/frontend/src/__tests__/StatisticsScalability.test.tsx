import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { ZoneCard } from '../components/ZoneCard';
import {
  StatisticsLineChart,
  type StatisticsSeriesConfig,
} from '../components/statistics/StatisticsLineChart';
import { StatisticsPage } from '../pages/StatisticsPage';
import { api } from '../services/api';
import { useSimStore, type SimStore } from '../store/useSimStore';
import type {
  AvailableCatalogItem,
  CatalogSearchResponse,
  ExtendedSimulationStatistics,
  HighBayZoneState,
  ProfileWithStatesDTO,
  SCPReserveZoneState,
  SimulationStatisticsResponse,
  TimelinePoint,
  WarehouseSnapshotPayload,
} from '../types/warehouse';

function buildSkuCountMap(
  count: number,
  prefix = 'SKU-',
  padWidth = 5,
  baseWeight = 1,
): Record<string, number> {
  const result: Record<string, number> = {};
  for (let i = 1; i <= count; i += 1) {
    const key = `${prefix}${String(i).padStart(padWidth, '0')}`;
    // Descending counts so SKU-00001..SKU-00005 are strictly the Top 5
    result[key] = (count - i + 1) * baseWeight;
  }
  return result;
}

function makeCatalogItem(
  itemNumber: string,
  name: string,
  abcClass: 'A' | 'B' | 'C' = 'B',
): AvailableCatalogItem {
  return {
    item_number: itemNumber,
    name,
    abc_class: abcClass,
    weight_kg_per_case: 8.5,
    default_pkv_code: 'PKV-STD',
    cases_per_layer: 12,
    layers_per_pallet: 4,
    case_volume_m3: 0.04,
  };
}

function makeLargeSnapshot(
  hbMap: Record<string, number>,
  scpMap: Record<string, number>,
  overrides: Partial<WarehouseSnapshotPayload> = {},
): WarehouseSnapshotPayload {
  return {
    profile_id: 'warehouse_10000_skus',
    profile_name: 'warehouse_10000_skus',
    state_id: 'state-10k',
    state_name: '10k Genesis',
    mode: 'LIVE',
    run_status: 'PAUSED',
    sim_time: 120,
    sim_time_formatted: '00:02:00',
    speed_multiplier: 1,
    high_speed_aggregation_active: false,
    high_bay_zone: {
      zone_id: 'ZONE_1_HIGH_BAY',
      total_pallets: 15000,
      full_pallets_count: 14500,
      partial_pallets_count: 500,
      total_cases: 450000,
      active_sku_count: 4800,
      is_truncated: true,
      sku_breakdown: [],
      sample_lus: [],
    },
    repacking_stations: [],
    scp_reserve_zone: {
      zone_id: 'ZONE_3_SCP_RESERVE',
      current_trays: 2500,
      inbound_reserved_trays: 20,
      max_trays: 5000,
      utilization_pct: 50,
      hours_of_supply: 2.5,
      target_hours_of_supply: 2.0,
      health_level: 'EMERALD',
      stocked_sku_count: 1500,
      is_truncated: true,
      sku_tray_counts: {},
      total_cases: 12000,
      sku_case_counts: scpMap,
      sample_trays: [],
    },
    picking_stations: [],
    shipping_buffer_zone: {
      zone_id: 'ZONE_5_SHIPPING_BUFFER',
      completed_pallets_count: 10,
      total_cases_shipped: 320,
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
    extended_statistics: {
      high_bay_pallets_total: 15000,
      high_bay_pallets_by_item: hbMap,
      scp_reserve_cases_total: 12000,
      scp_reserve_cases_by_item: scpMap,
      active_repacking_stations: 2,
      active_tpos: 10,
      active_picking_stations: 4,
    },
    ...overrides,
  };
}

function makeLargeStatisticsResponse(
  hbMap: Record<string, number>,
  scpMap: Record<string, number>,
  overrides: Partial<SimulationStatisticsResponse> = {},
): SimulationStatisticsResponse {
  const current: ExtendedSimulationStatistics = {
    high_bay_pallets_total: 15000,
    high_bay_pallets_by_item: hbMap,
    scp_reserve_cases_total: 12000,
    scp_reserve_cases_by_item: scpMap,
    active_repacking_stations: 2,
    active_tpos: 10,
    active_picking_stations: 4,
  };

  const series: TimelinePoint[] = [
    {
      sim_time: 0,
      scp_reserve_trays: 2500,
      scp_reserve_utilization_pct: 50,
      hours_of_supply: 2.5,
      high_bay_pallets_total: 15050,
      high_bay_pallets_by_item: hbMap,
      scp_reserve_cases_total: 11800,
      scp_reserve_cases_by_item: scpMap,
      active_repacking_stations: 1,
      active_tpos: 5,
      active_picking_stations: 2,
    },
    {
      sim_time: 120,
      scp_reserve_trays: 2500,
      scp_reserve_utilization_pct: 50,
      hours_of_supply: 2.5,
      high_bay_pallets_total: 15000,
      high_bay_pallets_by_item: hbMap,
      scp_reserve_cases_total: 12000,
      scp_reserve_cases_by_item: scpMap,
      active_repacking_stations: 2,
      active_tpos: 10,
      active_picking_stations: 4,
    },
  ];

  return {
    profile_id: 'warehouse_10000_skus',
    state_id: 'state-10k',
    sim_time: 120,
    mode: 'LIVE',
    current,
    min_sim_time: 0,
    max_sim_time: 120,
    series,
    markers: [],
    catalog_sku_count: 5000,
    hb_active_sku_count: 4800,
    scp_active_sku_count: 1500,
    is_truncated: true,
    ...overrides,
  };
}

function makeProfiles(profileName = 'warehouse_10000_skus'): ProfileWithStatesDTO[] {
  return [
    {
      profile_id: profileName,
      profile_name: profileName,
      active_state_id: 'state-10k',
      saved_states: [
        {
          state_id: 'state-10k',
          state_name: '10k Genesis',
          sim_time: 120,
          status: 'PAUSED',
          created_at: '2026-11-23T10:00:00Z',
          updated_at: '2026-11-23T10:02:00Z',
          parent_state_id: null,
          parent_checkpoint_id: null,
          checkpoints: [],
        },
      ],
    },
  ];
}

function renderStatisticsPage() {
  return render(
    <MemoryRouter>
      <StatisticsPage />
    </MemoryRouter>,
  );
}

describe('Statistics & ZoneCard 10,000-SKU Scalability', () => {
  const originalFetch = globalThis.fetch;
  const initialStoreActions = {
    fetchStatistics: useSimStore.getState().fetchStatistics,
    searchCatalog: useSimStore.getState().searchCatalog,
    scrubToTime: useSimStore.getState().scrubToTime,
  };

  beforeEach(() => {
    useSimStore.setState(initialStoreActions);
    useSimStore.getState().reset();
    vi.restoreAllMocks();
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    useSimStore.setState(initialStoreActions);
    useSimStore.getState().reset();
    vi.restoreAllMocks();
  });

  it('auto-selects Top 5 SKUs, bounds DOM pills <= 50, and renders search bar + 5000 SKUs caption on truncated payloads', async () => {
    const hbTop50 = buildSkuCountMap(50, 'SKU-', 5, 2);
    const scpTop20 = buildSkuCountMap(20, 'SKU-', 5, 5);
    const statsResp = makeLargeStatisticsResponse(hbTop50, scpTop20, {
      catalog_sku_count: 5000,
      hb_active_sku_count: 4800,
      scp_active_sku_count: 1500,
      is_truncated: true,
    });

    const fetchStatsSpy = vi
      .fn<
        Parameters<SimStore['fetchStatistics']>,
        ReturnType<SimStore['fetchStatistics']>
      >()
      .mockResolvedValue(statsResp);

    useSimStore.setState({
      profiles: makeProfiles(),
      activeProfileId: 'warehouse_10000_skus',
      activeStateId: 'state-10k',
      mode: 'LIVE',
      replaySimTime: null,
      snapshot: makeLargeSnapshot(hbTop50, scpTop20),
      statistics: statsResp,
      isLoadingStatistics: false,
      catalogTotalCount: 5000,
      catalogIsTruncated: true,
      fetchStatistics: fetchStatsSpy,
      searchCatalog: vi.fn().mockResolvedValue(null),
      scrubToTime: vi.fn().mockResolvedValue(undefined),
    });

    renderStatisticsPage();

    await waitFor(() => {
      expect(fetchStatsSpy).toHaveBeenCalledTimes(1);
    });

    // Search input and 5000 SKUs caption are present
    const hbSearch = screen.getByTestId('hb-sku-filter-search');
    expect(hbSearch).toBeInTheDocument();
    expect(
      screen.getByTestId('hb-sku-filter-truncation-badge'),
    ).toHaveTextContent('Showing 50 of 5000 SKUs — search to filter');

    // Pill button count is strictly bounded (<= 50, NOT 5000)
    const hbPillsContainer = screen.getByTestId('hb-sku-filter-pills');
    const hbPillButtons = within(hbPillsContainer).getAllByRole('button');
    expect(hbPillButtons.length).toBeLessThanOrEqual(50);
    expect(hbPillButtons.length).toBe(50);

    // Default active SKU selection is Top 5 (NOT all 50 or 5000)
    expect(screen.getByTestId('hb-sku-filter-summary')).toHaveTextContent(
      '5 / 50 SKUs shown',
    );
    const hbSvg = screen.getByTestId('chart-high-bay-pallets-svg');
    const renderedSkuPaths = hbSvg.querySelectorAll(
      '[data-testid^="chart-high-bay-pallets-line-sku-"]',
    );
    expect(renderedSkuPaths.length).toBe(5);

    // Top 5 SKUs (SKU-00001..SKU-00005) are active; SKU-00050 is inactive
    expect(
      screen.getByTestId('hb-sku-filter-sku-SKU-00001'),
    ).toHaveAttribute('aria-pressed', 'true');
    expect(
      screen.getByTestId('hb-sku-filter-sku-SKU-00005'),
    ).toHaveAttribute('aria-pressed', 'true');
    expect(
      screen.getByTestId('hb-sku-filter-sku-SKU-00050'),
    ).toHaveAttribute('aria-pressed', 'false');

    // KPI card shows accurate active SKU counts from truncated metadata (not 50/20)
    expect(screen.getByTestId('kpi-high-bay-pallets')).toHaveTextContent(
      '4800 active SKUs',
    );
    expect(screen.getByTestId('kpi-scp-reserve-cases')).toHaveTextContent(
      '1500 active SKUs',
    );

    // Typing a client-side filter narrows visible pills immediately
    fireEvent.change(hbSearch, { target: { value: 'SKU-00042' } });
    const filteredButtons = within(hbPillsContainer).getAllByRole('button');
    expect(filteredButtons).toHaveLength(1);
    expect(
      screen.getByTestId('hb-sku-filter-sku-SKU-00042'),
    ).toBeInTheDocument();
  });

  it('searches non-Top-N SKUs via /catalog, pins SKU-08421, invokes fetchStatistics({ skus }), and plots its series', async () => {
    const hbTop50 = buildSkuCountMap(50, 'SKU-', 5, 2);
    const scpTop20 = buildSkuCountMap(20, 'SKU-', 5, 5);
    const initialStats = makeLargeStatisticsResponse(hbTop50, scpTop20);

    const pinnedStats: SimulationStatisticsResponse = {
      ...initialStats,
      current: {
        ...initialStats.current,
        high_bay_pallets_by_item: {
          ...hbTop50,
          'SKU-08421': 17,
        },
      },
      series: initialStats.series.map((pt, idx) => ({
        ...pt,
        high_bay_pallets_by_item: {
          ...(pt.high_bay_pallets_by_item ?? {}),
          'SKU-08421': idx === 0 ? 19 : 17,
        },
      })),
    };

    const searchCatalogSpy = vi
      .fn<
        Parameters<SimStore['searchCatalog']>,
        ReturnType<SimStore['searchCatalog']>
      >()
      .mockResolvedValue({
        profile_id: 'warehouse_10000_skus',
        state_id: 'state-10k',
        total_count: 10000,
        filtered_count: 1,
        limit: 15,
        offset: 0,
        has_more: false,
        items: [makeCatalogItem('SKU-08421', 'widget 8421', 'B')],
      } satisfies CatalogSearchResponse);

    const fetchStatisticsSpy = vi
      .fn<
        Parameters<SimStore['fetchStatistics']>,
        ReturnType<SimStore['fetchStatistics']>
      >()
      .mockImplementation(async (options) => {
        if (options?.skus?.includes('SKU-08421')) {
          useSimStore.setState({ statistics: pinnedStats });
          return pinnedStats;
        }
        return initialStats;
      });

    useSimStore.setState({
      profiles: makeProfiles(),
      activeProfileId: 'warehouse_10000_skus',
      activeStateId: 'state-10k',
      mode: 'LIVE',
      replaySimTime: null,
      snapshot: makeLargeSnapshot(hbTop50, scpTop20),
      statistics: initialStats,
      isLoadingStatistics: false,
      catalogTotalCount: 10000,
      catalogIsTruncated: true,
      fetchStatistics: fetchStatisticsSpy,
      searchCatalog: searchCatalogSpy,
      scrubToTime: vi.fn().mockResolvedValue(undefined),
    });

    renderStatisticsPage();

    const hbSearch = screen.getByTestId('hb-sku-filter-search');
    fireEvent.change(hbSearch, { target: { value: 'SKU-08421' } });

    // Wait for debounced server catalog search + chip appearance
    await waitFor(() => {
      expect(searchCatalogSpy).toHaveBeenCalledWith(
        expect.objectContaining({ q: 'SKU-08421' }),
      );
    });

    const serverChip = await screen.findByTestId(
      'hb-sku-filter-server-sku-SKU-08421',
    );
    expect(serverChip).toHaveTextContent('widget 8421');

    // Pin SKU-08421 -> fetches /statistics?skus=SKU-08421 and enables series
    fireEvent.click(serverChip);

    await waitFor(() => {
      expect(fetchStatisticsSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          skus: expect.arrayContaining(['SKU-08421']),
        }),
      );
    });

    await waitFor(() => {
      expect(
        screen.getByTestId('hb-sku-filter-sku-SKU-08421'),
      ).toHaveAttribute('aria-pressed', 'true');
      expect(
        screen.getByTestId('chart-high-bay-pallets-line-sku-SKU-08421'),
      ).toBeInTheDocument();
    });
  });

  it('preserves auto-select-all behavior and omits search/truncation chrome for <= 50 untruncated SKUs', async () => {
    const eightHb = buildSkuCountMap(8, 'SKU-S-', 2, 3);
    const eightScp = buildSkuCountMap(8, 'SKU-S-', 2, 10);
    const smallStats = makeLargeStatisticsResponse(eightHb, eightScp, {
      profile_id: 'default_warehouse',
      state_id: 'state-8',
      catalog_sku_count: 8,
      hb_active_sku_count: 8,
      scp_active_sku_count: 8,
      is_truncated: false,
    });

    const fetchStatsSpy = vi.fn().mockResolvedValue(smallStats);

    useSimStore.setState({
      profiles: makeProfiles('default_warehouse'),
      activeProfileId: 'default_warehouse',
      activeStateId: 'state-8',
      mode: 'LIVE',
      replaySimTime: null,
      snapshot: makeLargeSnapshot(eightHb, eightScp, {
        profile_id: 'default_warehouse',
        profile_name: 'default_warehouse',
        state_id: 'state-8',
        high_bay_zone: {
          zone_id: 'ZONE_1_HIGH_BAY',
          total_pallets: 108,
          full_pallets_count: 100,
          partial_pallets_count: 8,
          total_cases: 4000,
          active_sku_count: 8,
          is_truncated: false,
          sku_breakdown: [],
          sample_lus: [],
        },
        scp_reserve_zone: {
          zone_id: 'ZONE_3_SCP_RESERVE',
          current_trays: 90,
          inbound_reserved_trays: 0,
          max_trays: 200,
          utilization_pct: 45,
          hours_of_supply: 2.5,
          target_hours_of_supply: 2.0,
          health_level: 'EMERALD',
          stocked_sku_count: 8,
          is_truncated: false,
          sku_tray_counts: {},
          total_cases: 360,
          sku_case_counts: eightScp,
          sample_trays: [],
        },
      }),
      statistics: smallStats,
      isLoadingStatistics: false,
      catalogTotalCount: 8,
      catalogIsTruncated: false,
      fetchStatistics: fetchStatsSpy,
      scrubToTime: vi.fn().mockResolvedValue(undefined),
    });

    renderStatisticsPage();

    await waitFor(() => {
      expect(fetchStatsSpy).toHaveBeenCalledWith({
        simTime: undefined,
        maxPoints: 500,
      });
    });

    expect(screen.queryByTestId('hb-sku-filter-search')).not.toBeInTheDocument();
    expect(
      screen.queryByTestId('hb-sku-filter-truncation-badge'),
    ).not.toBeInTheDocument();
    expect(screen.getByTestId('hb-sku-filter-summary')).toHaveTextContent(
      '8 / 8 SKUs shown',
    );
    expect(screen.getByTestId('scp-sku-filter-summary')).toHaveTextContent(
      '8 / 8 SKUs shown',
    );

    for (let i = 1; i <= 8; i += 1) {
      const sku = `SKU-S-${String(i).padStart(2, '0')}`;
      expect(
        screen.getByTestId(`hb-sku-filter-sku-${sku}`),
      ).toHaveAttribute('aria-pressed', 'true');
      expect(
        screen.getByTestId(`chart-high-bay-pallets-line-sku-${sku}`),
      ).toBeInTheDocument();
    }
  });

  it('displays accurate WS active_sku_count and stocked_sku_count on ZoneCard even when per-SKU arrays are empty', () => {
    const hbData: HighBayZoneState = {
      zone_id: 'ZONE_1_HIGH_BAY',
      total_pallets: 29510,
      full_pallets_count: 29510,
      partial_pallets_count: 0,
      total_cases: 1250000,
      active_sku_count: 10000,
      is_truncated: true,
      sku_breakdown: [],
      sample_lus: [],
    };

    const scpData: SCPReserveZoneState = {
      zone_id: 'ZONE_3_SCP_RESERVE',
      current_trays: 2500,
      inbound_reserved_trays: 12,
      max_trays: 5000,
      utilization_pct: 50.0,
      hours_of_supply: 2.4,
      target_hours_of_supply: 2.0,
      health_level: 'EMERALD',
      stocked_sku_count: 2500,
      is_truncated: true,
      sku_tray_counts: {},
      sample_trays: [],
    };

    render(
      <div>
        <ZoneCard zoneType="ZONE_1_HIGH_BAY" data={hbData} />
        <ZoneCard zoneType="ZONE_3_SCP_RESERVE" data={scpData} />
      </div>,
    );

    expect(screen.getByTestId('high-bay-active-sku-count')).toHaveTextContent(
      '10,000',
    );
    expect(screen.getByTestId('scp-stocked-sku-count')).toHaveTextContent(
      '2,500',
    );
  });

  it('handles empty selection in StatisticsLineChart on 2,000 configs using O(1) fallback slice', () => {
    let getterCalls = 0;
    const hugeConfigs: StatisticsSeriesConfig[] = [
      {
        id: 'total',
        label: 'Total Pallets',
        color: '#38bdf8',
        visible: false,
        getValue: (pt) => {
          getterCalls += 1;
          return pt.high_bay_pallets_total ?? 0;
        },
      },
      ...Array.from({ length: 2000 }, (_, i) => ({
        id: `sku-${i}`,
        label: `SKU-${i}`,
        color: '#34d399',
        visible: false,
        getValue: () => {
          getterCalls += 1;
          return 1;
        },
      })),
    ];

    const series: TimelinePoint[] = [
      {
        sim_time: 0,
        scp_reserve_trays: 10,
        scp_reserve_utilization_pct: 5,
        hours_of_supply: 2,
        high_bay_pallets_total: 100,
      },
      {
        sim_time: 60,
        scp_reserve_trays: 12,
        scp_reserve_utilization_pct: 6,
        hours_of_supply: 2,
        high_bay_pallets_total: 120,
      },
    ];

    render(
      <StatisticsLineChart
        testId="large-empty-chart"
        title="Large Hidden Chart"
        unitLabel="plt"
        series={series}
        minSimTime={0}
        maxSimTime={60}
        activeTime={60}
        mode="LIVE"
        seriesConfigs={hugeConfigs}
      />,
    );

    // Only the first config (2 points) should be evaluated for yDomain fallback
    expect(getterCalls).toBe(2);
    expect(
      screen.getByTestId('large-empty-chart-y-axis').querySelectorAll('span')
        .length,
    ).toBeGreaterThanOrEqual(2);
  });

  it('caches searchCatalog results in knownCatalogItems and passes skus/topN query params cleanly', async () => {
    const fetchSpy = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () =>
        ({
          profile_id: 'warehouse_10000_skus',
          state_id: 'state-10k',
          total_count: 10000,
          filtered_count: 1,
          limit: 15,
          offset: 0,
          has_more: false,
          items: [makeCatalogItem('SKU-08421', 'widget 8421', 'B')],
        }) satisfies CatalogSearchResponse,
    });
    vi.stubGlobal('fetch', fetchSpy);

    useSimStore.setState({
      activeProfileId: 'warehouse_10000_skus',
      activeStateId: 'state-10k',
    });

    const res = await useSimStore.getState().searchCatalog({
      q: 'SKU-08421',
      limit: 15,
      offset: 0,
    });

    expect(res?.items[0].item_number).toBe('SKU-08421');
    expect(fetchSpy).toHaveBeenCalledWith(
      '/api/simulation/warehouse_10000_skus/catalog?q=SKU-08421&limit=15&offset=0',
      expect.any(Object),
    );
    expect(useSimStore.getState().catalogTotalCount).toBe(10000);
    expect(useSimStore.getState().knownCatalogItems['SKU-08421']?.name).toBe(
      'widget 8421',
    );

    const getStatsSpy = vi
      .spyOn(api, 'getStatistics')
      .mockResolvedValue(
        makeLargeStatisticsResponse(
          buildSkuCountMap(5),
          buildSkuCountMap(3),
        ),
      );

    await useSimStore
      .getState()
      .fetchStatistics({ skus: ['SKU-08421', 'SKU-00001'], topN: 10 });

    expect(getStatsSpy).toHaveBeenCalledWith('warehouse_10000_skus', {
      stateId: 'state-10k',
      simTime: undefined,
      maxPoints: undefined,
      skus: ['SKU-08421', 'SKU-00001'],
      topN: 10,
    });
  });
});
