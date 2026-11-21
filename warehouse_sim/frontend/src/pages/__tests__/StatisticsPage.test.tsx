import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { StatisticsPage } from '../StatisticsPage';
import { useSimStore, type SimStore } from '../../store/useSimStore';
import type {
  ExtendedSimulationStatistics,
  ProfileWithStatesDTO,
  SimulationStatisticsResponse,
  StationCardState,
  TimelinePoint,
  WarehouseSnapshotPayload,
} from '../../types/warehouse';

function makeStation(
  stationId: string,
  stationCode: string,
  stationType: 'REPACKING' | 'PICKING',
  status: StationCardState['status'] = 'IDLE',
): StationCardState {
  return {
    station_id: stationId,
    station_code: stationCode,
    station_type: stationType,
    operator_type: 'WORKER',
    status,
    progress_completed: 0,
    progress_total: 0,
    progress_pct: 0,
  };
}

function makeStats(
  overrides: Partial<ExtendedSimulationStatistics> = {},
): ExtendedSimulationStatistics {
  return {
    high_bay_pallets_total: 15,
    high_bay_pallets_by_item: {
      'SKU-1001': 8,
      'SKU-1002': 5,
      'SKU-2001': 2,
    },
    scp_reserve_cases_total: 42,
    scp_reserve_cases_by_item: {
      'SKU-1001': 20,
      'SKU-1002': 14,
      'SKU-2001': 8,
    },
    active_repacking_stations: 2,
    active_tpos: 4,
    active_picking_stations: 3,
    ...overrides,
  };
}

function makePoint(
  simTime: number,
  overrides: Partial<TimelinePoint> = {},
): TimelinePoint {
  return {
    sim_time: simTime,
    scp_reserve_trays: 20,
    scp_reserve_utilization_pct: 25,
    hours_of_supply: 2.0,
    high_bay_pallets_total: 15,
    high_bay_pallets_by_item: {
      'SKU-1001': 8,
      'SKU-1002': 5,
      'SKU-2001': 2,
    },
    scp_reserve_cases_total: 42,
    scp_reserve_cases_by_item: {
      'SKU-1001': 20,
      'SKU-1002': 14,
      'SKU-2001': 8,
    },
    active_repacking_stations: 2,
    active_tpos: 4,
    active_picking_stations: 3,
    ...overrides,
  };
}

function makeSnapshot(
  overrides: Partial<WarehouseSnapshotPayload> = {},
): WarehouseSnapshotPayload {
  return {
    profile_id: 'default_warehouse',
    profile_name: 'default_warehouse',
    state_id: 'state-root',
    state_name: 'Root State',
    mode: 'LIVE',
    run_status: 'PAUSED',
    sim_time: 120,
    sim_time_formatted: '00:02:00',
    speed_multiplier: 1,
    high_speed_aggregation_active: false,
    high_bay_zone: {
      zone_id: 'ZONE_1_HIGH_BAY',
      total_pallets: 15,
      full_pallets_count: 10,
      partial_pallets_count: 5,
      total_cases: 600,
      sku_breakdown: [],
      sample_lus: [],
    },
    repacking_stations: [
      makeStation('rs-1', 'RS-01', 'REPACKING', 'REPACKING'),
      makeStation('rs-2', 'RS-02', 'REPACKING', 'REPACKING'),
      makeStation('rs-3', 'RS-03', 'REPACKING', 'IDLE'),
    ],
    scp_reserve_zone: {
      zone_id: 'ZONE_3_SCP_RESERVE',
      current_trays: 24,
      inbound_reserved_trays: 2,
      max_trays: 200,
      utilization_pct: 12,
      hours_of_supply: 2.2,
      target_hours_of_supply: 2.0,
      health_level: 'EMERALD',
      sku_tray_counts: {},
      total_cases: 42,
      sku_case_counts: {
        'SKU-1001': 20,
        'SKU-1002': 14,
        'SKU-2001': 8,
      },
      sample_trays: [],
    },
    picking_stations: [
      makeStation('ps-1', 'PS-01', 'PICKING', 'PICKING'),
      makeStation('ps-2', 'PS-02', 'PICKING', 'PICKING'),
      makeStation('ps-3', 'PS-03', 'PICKING', 'PICKING'),
      makeStation('ps-4', 'PS-04', 'PICKING', 'IDLE'),
    ],
    shipping_buffer_zone: {
      zone_id: 'ZONE_5_SHIPPING_BUFFER',
      completed_pallets_count: 2,
      total_cases_shipped: 40,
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
    extended_statistics: makeStats(),
    ...overrides,
  };
}

function makeStatisticsResponse(
  overrides: Partial<SimulationStatisticsResponse> = {},
): SimulationStatisticsResponse {
  const series: TimelinePoint[] = [
    makePoint(0, {
      high_bay_pallets_total: 20,
      high_bay_pallets_by_item: {
        'SKU-1001': 10,
        'SKU-1002': 6,
        'SKU-2001': 4,
      },
      scp_reserve_cases_total: 25,
      scp_reserve_cases_by_item: {
        'SKU-1001': 12,
        'SKU-1002': 8,
        'SKU-2001': 5,
      },
      active_repacking_stations: 1,
      active_tpos: 2,
      active_picking_stations: 1,
    }),
    makePoint(60, {
      high_bay_pallets_total: 18,
      high_bay_pallets_by_item: {
        'SKU-1001': 9,
        'SKU-1002': 6,
        'SKU-2001': 3,
      },
      scp_reserve_cases_total: 36,
      scp_reserve_cases_by_item: {
        'SKU-1001': 18,
        'SKU-1002': 12,
        'SKU-2001': 6,
      },
      active_repacking_stations: 3,
      active_tpos: 6,
      active_picking_stations: 2,
    }),
    makePoint(120, {
      high_bay_pallets_total: 15,
      high_bay_pallets_by_item: {
        'SKU-1001': 8,
        'SKU-1002': 5,
        'SKU-2001': 2,
      },
      scp_reserve_cases_total: 42,
      scp_reserve_cases_by_item: {
        'SKU-1001': 20,
        'SKU-1002': 14,
        'SKU-2001': 8,
      },
      active_repacking_stations: 2,
      active_tpos: 4,
      active_picking_stations: 3,
    }),
  ];

  return {
    profile_id: 'default_warehouse',
    state_id: 'state-root',
    sim_time: 120,
    mode: 'LIVE',
    current: makeStats(),
    min_sim_time: 0,
    max_sim_time: 120,
    series,
    markers: [
      {
        sim_time: 60,
        marker_type: 'CHECKPOINT',
        label: 'CP-1 Manual',
      },
    ],
    ...overrides,
  };
}

function makeProfiles(): ProfileWithStatesDTO[] {
  return [
    {
      profile_id: 'default_warehouse',
      profile_name: 'default_warehouse',
      active_state_id: 'state-root',
      saved_states: [
        {
          state_id: 'state-root',
          state_name: 'Root State',
          sim_time: 120,
          status: 'PAUSED',
          created_at: '2026-11-20T10:00:00Z',
          updated_at: '2026-11-20T10:02:00Z',
          parent_state_id: null,
          parent_checkpoint_id: null,
          checkpoints: [
            {
              checkpoint_id: 'cp-1',
              active_state_id: 'state-root',
              snapshot_state_id: 'state-root',
              checkpoint_name: 'CP-1 Manual',
              checkpoint_type: 'MANUAL',
              sim_time: 60,
              event_seq_at_snapshot: 42,
              state_digest: 'digest-1',
              created_at: '2026-11-20T10:01:00Z',
            },
          ],
        },
        {
          state_id: 'state-branch',
          state_name: 'Branch Alpha',
          sim_time: 90,
          status: 'PAUSED',
          created_at: '2026-11-20T10:05:00Z',
          updated_at: '2026-11-20T10:06:00Z',
          parent_state_id: 'state-root',
          parent_checkpoint_id: 'cp-1',
          checkpoints: [],
        },
      ],
    },
  ];
}

function mockPlotRect(
  plotEl: HTMLElement,
  rect: Partial<DOMRect> = {},
): void {
  const fullRect: DOMRect = {
    x: 0,
    y: 0,
    left: 0,
    top: 0,
    width: 400,
    height: 230,
    right: 400,
    bottom: 230,
    toJSON: () => ({}),
    ...rect,
  };
  vi.spyOn(plotEl, 'getBoundingClientRect').mockReturnValue(fullRect);
}

function renderStatisticsPage() {
  return render(
    <MemoryRouter>
      <StatisticsPage />
    </MemoryRouter>,
  );
}

describe('StatisticsPage', () => {
  let fetchStatisticsSpy: ReturnType<
    typeof vi.fn<
      Parameters<SimStore['fetchStatistics']>,
      ReturnType<SimStore['fetchStatistics']>
    >
  >;
  let scrubToTimeSpy: ReturnType<
    typeof vi.fn<
      Parameters<SimStore['scrubToTime']>,
      ReturnType<SimStore['scrubToTime']>
    >
  >;

  beforeEach(() => {
    useSimStore.getState().reset();

    fetchStatisticsSpy = vi
      .fn<
        Parameters<SimStore['fetchStatistics']>,
        ReturnType<SimStore['fetchStatistics']>
      >()
      .mockResolvedValue(makeStatisticsResponse());
    scrubToTimeSpy = vi
      .fn<
        Parameters<SimStore['scrubToTime']>,
        ReturnType<SimStore['scrubToTime']>
      >()
      .mockResolvedValue(undefined);

    useSimStore.setState({
      profiles: makeProfiles(),
      activeProfileId: 'default_warehouse',
      activeStateId: 'state-root',
      mode: 'LIVE',
      replaySimTime: null,
      dataRevision: 0,
      snapshot: makeSnapshot(),
      statistics: makeStatisticsResponse(),
      isLoadingStatistics: false,
      fetchStatistics: fetchStatisticsSpy,
      scrubToTime: scrubToTimeSpy,
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('fetches statistics on mount, renders all 5 KPI cards and all 3 time-series charts', async () => {
    renderStatisticsPage();

    expect(screen.getByTestId('statistics-page')).toBeInTheDocument();
    expect(
      screen.getByRole('link', { name: /Back to Overview/i }),
    ).toHaveAttribute('href', '/');

    await waitFor(() => {
      expect(fetchStatisticsSpy).toHaveBeenCalledWith({
        simTime: undefined,
        maxPoints: 500,
      });
    });

    expect(screen.getByTestId('statistics-state-pill')).toHaveTextContent(
      'default_warehouse/Root State',
    );
    expect(
      screen.queryByTestId('statistics-branch-badge'),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByTestId('statistics-replay-notice'),
    ).not.toBeInTheDocument();

    // Verify all 5 KPI summary cards
    const hbKpi = screen.getByTestId('kpi-high-bay-pallets');
    expect(hbKpi).toHaveTextContent('High Bay Pallets');
    expect(hbKpi).toHaveTextContent('15');
    expect(hbKpi).toHaveTextContent('3 active SKUs');

    const scpKpi = screen.getByTestId('kpi-scp-reserve-cases');
    expect(scpKpi).toHaveTextContent('SCP Reserve Cases');
    expect(scpKpi).toHaveTextContent('42');
    expect(scpKpi).toHaveTextContent('3 active SKUs');

    const repackingKpi = screen.getByTestId('kpi-active-repacking');
    expect(repackingKpi).toHaveTextContent('Active Repacking Stations');
    expect(repackingKpi).toHaveTextContent('2');
    expect(repackingKpi).toHaveTextContent('/ 3 total');

    const tposKpi = screen.getByTestId('kpi-active-tpos');
    expect(tposKpi).toHaveTextContent('Active TPOs');
    expect(tposKpi).toHaveTextContent('4');
    expect(tposKpi).toHaveTextContent('In-flight / queued transport');

    const pickingKpi = screen.getByTestId('kpi-active-picking');
    expect(pickingKpi).toHaveTextContent('Active Picking Stations');
    expect(pickingKpi).toHaveTextContent('3');
    expect(pickingKpi).toHaveTextContent('/ 4 total');

    // Verify all 3 charts and their SVG series
    expect(screen.getByTestId('chart-high-bay-pallets')).toBeInTheDocument();
    expect(
      screen.getByTestId('chart-high-bay-pallets-line-total'),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId('chart-high-bay-pallets-line-sku-SKU-1001'),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId('chart-high-bay-pallets-line-sku-SKU-1002'),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId('chart-high-bay-pallets-line-sku-SKU-2001'),
    ).toBeInTheDocument();

    expect(screen.getByTestId('chart-scp-reserve-cases')).toBeInTheDocument();
    expect(
      screen.getByTestId('chart-scp-reserve-cases-line-total'),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId('chart-scp-reserve-cases-line-sku-SKU-1001'),
    ).toBeInTheDocument();

    expect(screen.getByTestId('chart-active-resources')).toBeInTheDocument();
    expect(
      screen.getByTestId(
        'chart-active-resources-line-active_repacking_stations',
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId(
        'chart-active-resources-line-active_picking_stations',
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId('chart-active-resources-line-active_tpos'),
    ).toBeInTheDocument();

    // Clicking a chart in LIVE mode does NOT accidentally enter REPLAY scrub
    fireEvent.click(screen.getByTestId('chart-high-bay-pallets-plot'));
    expect(scrubToTimeSpy).not.toHaveBeenCalled();
  });

  it('updates KPI cards immediately on LIVE 30 Hz WS snapshot.extended_statistics updates before HTTP /statistics refresh completes', () => {
    renderStatisticsPage();

    expect(screen.getByTestId('kpi-high-bay-pallets')).toHaveTextContent('15');
    expect(screen.getByTestId('kpi-scp-reserve-cases')).toHaveTextContent('42');
    expect(screen.getByTestId('statistics-sim-time-pill')).toHaveTextContent(
      '00:02:00',
    );

    // Push a newer LIVE WebSocket snapshot while HTTP statistics still sits at t = 120
    act(() => {
      useSimStore.setState({
        snapshot: makeSnapshot({
          sim_time: 135,
          sim_time_formatted: '00:02:15',
          extended_statistics: makeStats({
            high_bay_pallets_total: 11,
            high_bay_pallets_by_item: {
              'SKU-1001': 6,
              'SKU-1002': 3,
              'SKU-2001': 2,
              'SKU-3001': 0,
            },
            scp_reserve_cases_total: 67,
            scp_reserve_cases_by_item: {
              'SKU-1001': 35,
              'SKU-1002': 20,
              'SKU-2001': 12,
            },
            active_repacking_stations: 3,
            active_tpos: 9,
            active_picking_stations: 4,
          }),
        }),
      });
    });

    expect(screen.getByTestId('statistics-sim-time-pill')).toHaveTextContent(
      '00:02:15',
    );
    expect(screen.getByTestId('kpi-high-bay-pallets')).toHaveTextContent('11');
    expect(screen.getByTestId('kpi-high-bay-pallets')).toHaveTextContent(
      '3 active SKUs',
    );
    expect(screen.getByTestId('kpi-scp-reserve-cases')).toHaveTextContent('67');
    expect(screen.getByTestId('kpi-active-repacking')).toHaveTextContent('3');
    expect(screen.getByTestId('kpi-active-tpos')).toHaveTextContent('9');
    expect(screen.getByTestId('kpi-active-picking')).toHaveTextContent('4');

    // Newly observed live SKU appears automatically when user has not customized filter
    expect(
      screen.getByTestId('hb-sku-filter-sku-SKU-3001'),
    ).toHaveAttribute('aria-pressed', 'true');
  });

  it('filters High Bay SKUs independently via Clear, Non-Zero, Top 5, All, Total, and individual SKU pills without affecting SCP chart', () => {
    const sevenSkuCurrent: ExtendedSimulationStatistics = makeStats({
      high_bay_pallets_total: 51,
      high_bay_pallets_by_item: {
        'SKU-1001': 18,
        'SKU-1002': 12,
        'SKU-2001': 9,
        'SKU-2002': 6,
        'SKU-3001': 4,
        'SKU-3002': 2,
        'SKU-ZERO': 0,
      },
    });
    const sevenSkuSeries: TimelinePoint[] = [
      makePoint(0, {
        high_bay_pallets_total: 40,
        high_bay_pallets_by_item: {
          'SKU-1001': 14,
          'SKU-1002': 10,
          'SKU-2001': 7,
          'SKU-2002': 5,
          'SKU-3001': 3,
          'SKU-3002': 1,
          'SKU-ZERO': 0,
        },
      }),
      makePoint(60, {
        high_bay_pallets_total: 51,
        high_bay_pallets_by_item: { ...sevenSkuCurrent.high_bay_pallets_by_item },
      }),
    ];

    useSimStore.setState({
      snapshot: makeSnapshot({
        sim_time: 60,
        extended_statistics: sevenSkuCurrent,
      }),
      statistics: makeStatisticsResponse({
        sim_time: 60,
        max_sim_time: 60,
        current: sevenSkuCurrent,
        series: sevenSkuSeries,
      }),
    });

    renderStatisticsPage();

    // Initially all 7 High Bay SKUs and 3 SCP SKUs are selected
    expect(screen.getByTestId('hb-sku-filter-summary')).toHaveTextContent(
      '7 / 7 SKUs shown',
    );
    expect(screen.getByTestId('scp-sku-filter-summary')).toHaveTextContent(
      '3 / 3 SKUs shown',
    );

    // 1. Clear all High Bay SKU pills
    fireEvent.click(screen.getByTestId('hb-sku-filter-preset-clear'));
    expect(screen.getByTestId('hb-sku-filter-summary')).toHaveTextContent(
      '0 / 7 SKUs shown',
    );
    expect(
      screen.getByTestId('hb-sku-filter-sku-SKU-1001'),
    ).toHaveAttribute('aria-pressed', 'false');
    expect(
      screen.queryByTestId('chart-high-bay-pallets-line-sku-SKU-1001'),
    ).not.toBeInTheDocument();
    expect(
      screen.getByTestId('chart-high-bay-pallets-line-total'),
    ).toBeInTheDocument();

    // SCP Reserve filter and lines remain completely unaffected!
    expect(screen.getByTestId('scp-sku-filter-summary')).toHaveTextContent(
      '3 / 3 SKUs shown',
    );
    expect(
      screen.getByTestId('scp-sku-filter-sku-SKU-1001'),
    ).toHaveAttribute('aria-pressed', 'true');
    expect(
      screen.getByTestId('chart-scp-reserve-cases-line-sku-SKU-1001'),
    ).toBeInTheDocument();

    // 2. Non-Zero keeps the 6 active SKUs and excludes SKU-ZERO
    fireEvent.click(screen.getByTestId('hb-sku-filter-preset-nonzero'));
    expect(screen.getByTestId('hb-sku-filter-summary')).toHaveTextContent(
      '6 / 7 SKUs shown',
    );
    expect(
      screen.getByTestId('hb-sku-filter-sku-SKU-3002'),
    ).toHaveAttribute('aria-pressed', 'true');
    expect(
      screen.getByTestId('hb-sku-filter-sku-SKU-ZERO'),
    ).toHaveAttribute('aria-pressed', 'false');
    expect(
      screen.queryByTestId('chart-high-bay-pallets-line-sku-SKU-ZERO'),
    ).not.toBeInTheDocument();

    // 3. Top 5 selects the 5 highest-peak SKUs and hides SKU-3002 & SKU-ZERO
    fireEvent.click(screen.getByTestId('hb-sku-filter-preset-top5'));
    expect(screen.getByTestId('hb-sku-filter-summary')).toHaveTextContent(
      '5 / 7 SKUs shown',
    );
    expect(
      screen.getByTestId('hb-sku-filter-sku-SKU-3001'),
    ).toHaveAttribute('aria-pressed', 'true');
    expect(
      screen.getByTestId('hb-sku-filter-sku-SKU-3002'),
    ).toHaveAttribute('aria-pressed', 'false');
    expect(
      screen.queryByTestId('chart-high-bay-pallets-line-sku-SKU-3002'),
    ).not.toBeInTheDocument();

    // 4. All restores all 7 SKUs
    fireEvent.click(screen.getByTestId('hb-sku-filter-preset-all'));
    expect(screen.getByTestId('hb-sku-filter-summary')).toHaveTextContent(
      '7 / 7 SKUs shown',
    );
    expect(
      screen.getByTestId('chart-high-bay-pallets-line-sku-SKU-ZERO'),
    ).toBeInTheDocument();

    // 5. Toggle individual SKU-1001 pill off and back on
    const sku1001Btn = screen.getByTestId('hb-sku-filter-sku-SKU-1001');
    fireEvent.click(sku1001Btn);
    expect(sku1001Btn).toHaveAttribute('aria-pressed', 'false');
    expect(
      screen.queryByTestId('chart-high-bay-pallets-line-sku-SKU-1001'),
    ).not.toBeInTheDocument();
    expect(screen.getByTestId('hb-sku-filter-summary')).toHaveTextContent(
      '6 / 7 SKUs shown',
    );

    fireEvent.click(sku1001Btn);
    expect(sku1001Btn).toHaveAttribute('aria-pressed', 'true');
    expect(
      screen.getByTestId('chart-high-bay-pallets-line-sku-SKU-1001'),
    ).toBeInTheDocument();

    // 6. Toggle Total series off and back on without changing SCP Total
    const hbTotalToggle = screen.getByTestId('hb-sku-filter-total-toggle');
    expect(hbTotalToggle).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(hbTotalToggle);
    expect(hbTotalToggle).toHaveAttribute('aria-pressed', 'false');
    expect(
      screen.queryByTestId('chart-high-bay-pallets-line-total'),
    ).not.toBeInTheDocument();
    expect(
      screen.getByTestId('chart-scp-reserve-cases-line-total'),
    ).toBeInTheDocument();

    fireEvent.click(hbTotalToggle);
    expect(hbTotalToggle).toHaveAttribute('aria-pressed', 'true');
    expect(
      screen.getByTestId('chart-high-bay-pallets-line-total'),
    ).toBeInTheDocument();

    // 7. Toggle SCP Reserve SKU-2001 & Total independently without affecting High Bay
    fireEvent.click(screen.getByTestId('scp-sku-filter-sku-SKU-2001'));
    expect(
      screen.getByTestId('scp-sku-filter-sku-SKU-2001'),
    ).toHaveAttribute('aria-pressed', 'false');
    expect(
      screen.queryByTestId('chart-scp-reserve-cases-line-sku-SKU-2001'),
    ).not.toBeInTheDocument();
    expect(
      screen.getByTestId('hb-sku-filter-sku-SKU-2001'),
    ).toHaveAttribute('aria-pressed', 'true');
    expect(
      screen.getByTestId('chart-high-bay-pallets-line-sku-SKU-2001'),
    ).toBeInTheDocument();
  });

  it('toggles Active Stations & TPOs series cleanly via the chart legend', () => {
    renderStatisticsPage();

    const tposLegendBtn = screen.getByTestId(
      'chart-active-resources-legend-active_tpos',
    );
    expect(tposLegendBtn).toHaveAttribute('aria-pressed', 'true');
    expect(
      screen.getByTestId('chart-active-resources-line-active_tpos'),
    ).toBeInTheDocument();

    fireEvent.click(tposLegendBtn);
    expect(tposLegendBtn).toHaveAttribute('aria-pressed', 'false');
    expect(
      screen.queryByTestId('chart-active-resources-line-active_tpos'),
    ).not.toBeInTheDocument();
    expect(
      screen.getByTestId(
        'chart-active-resources-line-active_repacking_stations',
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId(
        'chart-active-resources-line-active_picking_stations',
      ),
    ).toBeInTheDocument();

    fireEvent.click(tposLegendBtn);
    expect(tposLegendBtn).toHaveAttribute('aria-pressed', 'true');
    expect(
      screen.getByTestId('chart-active-resources-line-active_tpos'),
    ).toBeInTheDocument();
  });

  it('renders REPLAY notice and dashed cursor, updates KPIs across replaySimTime without HTTP /statistics flood, and supports plot scrubbing', async () => {
    useSimStore.setState({
      mode: 'REPLAY',
      replaySimTime: 0,
      snapshot: makeSnapshot({
        mode: 'REPLAY',
        sim_time: 0,
        sim_time_formatted: '00:00:00',
        extended_statistics: makeStats({
          high_bay_pallets_total: 20,
          high_bay_pallets_by_item: {
            'SKU-1001': 10,
            'SKU-1002': 6,
            'SKU-2001': 4,
          },
          scp_reserve_cases_total: 25,
          scp_reserve_cases_by_item: {
            'SKU-1001': 12,
            'SKU-1002': 8,
            'SKU-2001': 5,
          },
          active_repacking_stations: 1,
          active_tpos: 2,
          active_picking_stations: 1,
        }),
      }),
    });

    renderStatisticsPage();

    await waitFor(() => {
      expect(fetchStatisticsSpy).toHaveBeenCalledTimes(1);
    });
    expect(fetchStatisticsSpy).toHaveBeenCalledWith({
      simTime: 0,
      maxPoints: 500,
    });

    expect(screen.getByTestId('statistics-replay-notice')).toHaveTextContent(
      'REPLAY @ 00:00:00',
    );
    expect(screen.getByTestId('kpi-high-bay-pallets')).toHaveTextContent('20');
    expect(screen.getByTestId('kpi-scp-reserve-cases')).toHaveTextContent('25');
    expect(screen.getByTestId('kpi-active-repacking')).toHaveTextContent('1');
    expect(screen.getByTestId('kpi-active-tpos')).toHaveTextContent('2');
    expect(screen.getByTestId('kpi-active-picking')).toHaveTextContent('1');

    const hbCursor = screen.getByTestId('chart-high-bay-pallets-cursor');
    expect(hbCursor).toHaveAttribute('data-mode', 'REPLAY');
    expect(hbCursor.className).toContain('border-dashed');
    expect(hbCursor.style.left).toBe('0%');
    expect(
      screen.getByTestId('chart-scp-reserve-cases-cursor'),
    ).toHaveAttribute('data-mode', 'REPLAY');
    expect(
      screen.getByTestId('chart-active-resources-cursor'),
    ).toHaveAttribute('data-mode', 'REPLAY');

    // Simulate rapid 10 Hz replay playback scrubbing across intermediate ticks to t = 60
    for (const nextTime of [15, 30, 45, 60]) {
      act(() => {
        useSimStore.setState({ replaySimTime: nextTime });
      });
    }

    // Must NOT flood HTTP /statistics while scrubbing in REPLAY mode
    expect(fetchStatisticsSpy).toHaveBeenCalledTimes(1);

    // KPI cards and cursors resolve cleanly to t = 60 values
    expect(screen.getByTestId('statistics-replay-notice')).toHaveTextContent(
      'REPLAY @ 00:01:00',
    );
    expect(screen.getByTestId('kpi-high-bay-pallets')).toHaveTextContent('18');
    expect(screen.getByTestId('kpi-scp-reserve-cases')).toHaveTextContent('36');
    expect(screen.getByTestId('kpi-active-repacking')).toHaveTextContent('3');
    expect(screen.getByTestId('kpi-active-tpos')).toHaveTextContent('6');
    expect(screen.getByTestId('kpi-active-picking')).toHaveTextContent('2');
    expect(hbCursor.style.left).toBe('50%');

    // Clicking chart plot in REPLAY mode scrubs to nearest sampled point time
    const hbPlot = screen.getByTestId('chart-high-bay-pallets-plot');
    mockPlotRect(hbPlot, { left: 0, width: 400, right: 400 });
    fireEvent.click(hbPlot, { clientX: 400, clientY: 100 });
    expect(scrubToTimeSpy).toHaveBeenCalledWith(120);
  });

  it('displays branch lineage badge, re-fetches statistics, and resets SKU filters on state/branch switch', async () => {
    renderStatisticsPage();

    await waitFor(() => {
      expect(fetchStatisticsSpy).toHaveBeenCalledTimes(1);
    });
    expect(
      screen.queryByTestId('statistics-branch-badge'),
    ).not.toBeInTheDocument();

    // Customize High Bay SKU filter on Root State before switching
    fireEvent.click(screen.getByTestId('hb-sku-filter-preset-clear'));
    expect(
      screen.getByTestId('hb-sku-filter-sku-SKU-1001'),
    ).toHaveAttribute('aria-pressed', 'false');
    expect(
      screen.queryByTestId('chart-high-bay-pallets-line-sku-SKU-1001'),
    ).not.toBeInTheDocument();

    const branchedStats = makeStats({
      high_bay_pallets_total: 9,
      high_bay_pallets_by_item: {
        'SKU-1001': 5,
        'SKU-2001': 4,
      },
      scp_reserve_cases_total: 18,
      scp_reserve_cases_by_item: {
        'SKU-1001': 11,
        'SKU-2001': 7,
      },
      active_repacking_stations: 1,
      active_tpos: 1,
      active_picking_stations: 2,
    });

    // Switch activeStateId to branched child state
    act(() => {
      useSimStore.setState({
        activeStateId: 'state-branch',
        dataRevision: 1,
        snapshot: makeSnapshot({
          state_id: 'state-branch',
          state_name: 'Branch Alpha',
          sim_time: 90,
          sim_time_formatted: '00:01:30',
          extended_statistics: branchedStats,
        }),
        statistics: makeStatisticsResponse({
          state_id: 'state-branch',
          sim_time: 90,
          max_sim_time: 90,
          current: branchedStats,
          series: [
            makePoint(0, {
              high_bay_pallets_total: 12,
              high_bay_pallets_by_item: { 'SKU-1001': 7, 'SKU-2001': 5 },
              scp_reserve_cases_total: 10,
              scp_reserve_cases_by_item: { 'SKU-1001': 6, 'SKU-2001': 4 },
            }),
            makePoint(90, {
              high_bay_pallets_total: 9,
              high_bay_pallets_by_item: { 'SKU-1001': 5, 'SKU-2001': 4 },
              scp_reserve_cases_total: 18,
              scp_reserve_cases_by_item: { 'SKU-1001': 11, 'SKU-2001': 7 },
              active_repacking_stations: 1,
              active_tpos: 1,
              active_picking_stations: 2,
            }),
          ],
        }),
      });
    });

    await waitFor(() => {
      expect(fetchStatisticsSpy).toHaveBeenCalledTimes(2);
    });

    expect(screen.getByTestId('statistics-state-pill')).toHaveTextContent(
      'default_warehouse/Branch Alpha',
    );
    const branchBadge = screen.getByTestId('statistics-branch-badge');
    expect(branchBadge).toHaveTextContent('Branch <- Root State');

    // SKU filter state resets cleanly on branch switch (no stale cleared selection)
    await waitFor(() => {
      expect(
        screen.getByTestId('hb-sku-filter-sku-SKU-1001'),
      ).toHaveAttribute('aria-pressed', 'true');
    });
    expect(
      screen.getByTestId('chart-high-bay-pallets-line-sku-SKU-1001'),
    ).toBeInTheDocument();
    expect(screen.getByTestId('hb-sku-filter-summary')).toHaveTextContent(
      '2 / 2 SKUs shown',
    );
    expect(screen.getByTestId('kpi-high-bay-pallets')).toHaveTextContent('9');
  });

  it('handles empty series while keeping KPI cards intact, single-point t = 0 markers without NaN, maxPoints select, and manual refresh', async () => {
    // 1. Empty series edge case
    useSimStore.setState({
      statistics: makeStatisticsResponse({
        sim_time: 0,
        min_sim_time: 0,
        max_sim_time: 0,
        series: [],
        markers: [],
      }),
    });

    const { rerender } = renderStatisticsPage();

    await waitFor(() => {
      expect(fetchStatisticsSpy).toHaveBeenCalledTimes(1);
    });

    expect(
      screen.getByTestId('chart-high-bay-pallets-empty'),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId('chart-scp-reserve-cases-empty'),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId('chart-active-resources-empty'),
    ).toBeInTheDocument();

    // KPI cards remain populated from snapshot/statistics current
    expect(screen.getByTestId('kpi-high-bay-pallets')).toHaveTextContent('15');
    expect(screen.getByTestId('kpi-scp-reserve-cases')).toHaveTextContent('42');
    expect(screen.getByTestId('kpi-active-repacking')).toHaveTextContent('2');
    expect(screen.getByTestId('kpi-active-tpos')).toHaveTextContent('4');
    expect(screen.getByTestId('kpi-active-picking')).toHaveTextContent('3');

    // 2. Single-point t = 0 genesis state
    const t0Stats = makeStats({
      high_bay_pallets_total: 10,
      high_bay_pallets_by_item: { 'SKU-1001': 10 },
      scp_reserve_cases_total: 0,
      scp_reserve_cases_by_item: {},
      active_repacking_stations: 0,
      active_tpos: 0,
      active_picking_stations: 0,
    });

    act(() => {
      useSimStore.setState({
        snapshot: makeSnapshot({
          sim_time: 0,
          sim_time_formatted: '00:00:00',
          extended_statistics: t0Stats,
        }),
        statistics: makeStatisticsResponse({
          sim_time: 0,
          min_sim_time: 0,
          max_sim_time: 0,
          current: t0Stats,
          markers: [],
          series: [
            makePoint(0, {
              high_bay_pallets_total: 10,
              high_bay_pallets_by_item: { 'SKU-1001': 10 },
              scp_reserve_cases_total: 0,
              scp_reserve_cases_by_item: {},
              active_repacking_stations: 0,
              active_tpos: 0,
              active_picking_stations: 0,
            }),
          ],
        }),
      });
    });

    rerender(
      <MemoryRouter>
        <StatisticsPage />
      </MemoryRouter>,
    );

    expect(
      screen.getByTestId('chart-high-bay-pallets-single-point-total'),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId('chart-high-bay-pallets-single-point-sku-SKU-1001'),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId('chart-scp-reserve-cases-single-point-total'),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId(
        'chart-active-resources-single-point-active_repacking_stations',
      ),
    ).toBeInTheDocument();

    const hbSvg = screen.getByTestId('chart-high-bay-pallets-svg');
    expect(hbSvg.innerHTML).not.toContain('NaN');
    expect(
      screen.getByTestId('chart-high-bay-pallets-cursor').style.left,
    ).toBe('0%');

    // 3. Max points select & manual refresh re-fetch with updated maxPoints
    fireEvent.change(screen.getByTestId('statistics-max-points-select'), {
      target: { value: '1500' },
    });

    await waitFor(() => {
      expect(fetchStatisticsSpy).toHaveBeenLastCalledWith({
        simTime: undefined,
        maxPoints: 1500,
      });
    });

    const callsBeforeRefresh = fetchStatisticsSpy.mock.calls.length;
    fireEvent.click(screen.getByTestId('statistics-refresh-btn'));
    expect(fetchStatisticsSpy).toHaveBeenCalledTimes(callsBeforeRefresh + 1);
    expect(fetchStatisticsSpy).toHaveBeenLastCalledWith({
      simTime: undefined,
      maxPoints: 1500,
    });
  });

  it('displays initial loading placeholder when statistics and extended_statistics are absent, and background spinner during refresh', () => {
    useSimStore.setState({
      snapshot: makeSnapshot({ extended_statistics: undefined }),
      statistics: null,
      isLoadingStatistics: true,
    });

    renderStatisticsPage();
    expect(screen.getByTestId('statistics-loading')).toBeInTheDocument();

    act(() => {
      useSimStore.setState({
        snapshot: makeSnapshot(),
        statistics: makeStatisticsResponse(),
        isLoadingStatistics: true,
      });
    });

    expect(screen.queryByTestId('statistics-loading')).not.toBeInTheDocument();
    expect(screen.getByTestId('statistics-refreshing')).toBeInTheDocument();
    expect(screen.getByTestId('chart-high-bay-pallets')).toBeInTheDocument();

    // Hover tooltip interaction on chart plot works cleanly inside StatisticsPage
    const plot = screen.getByTestId('chart-high-bay-pallets-plot');
    mockPlotRect(plot, { left: 0, width: 400, right: 400 });
    fireEvent.mouseMove(plot, { clientX: 200, clientY: 80 });
    const tooltip = screen.getByTestId('chart-high-bay-pallets-tooltip');
    expect(within(tooltip).getByText('00:01:00')).toBeInTheDocument();
    expect(within(tooltip).getByText('18 plt')).toBeInTheDocument();

    fireEvent.mouseLeave(plot);
    expect(
      screen.queryByTestId('chart-high-bay-pallets-tooltip'),
    ).not.toBeInTheDocument();
  });
});
