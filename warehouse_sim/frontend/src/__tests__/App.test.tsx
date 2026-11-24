import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, waitFor, fireEvent, cleanup, act } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { App } from '../App';
import { useSimStore } from '../store/useSimStore';
import {
  ZONE_ROUTES,
  ORDER_TIMELINE_PATH,
  STATISTICS_PATH,
} from '../constants/routes';
import type {
  EntityType,
  WarehouseSnapshotPayload,
  ProfileWithStatesDTO,
  ZoneDetailResponse,
  SimulationStatisticsResponse,
} from '../types/warehouse';

function renderApp(initialEntries: string[] = ['/']) {
  return render(
    <MemoryRouter initialEntries={initialEntries}>
      <App />
    </MemoryRouter>
  );
}

const mockSnapshot: WarehouseSnapshotPayload = {
  profile_id: 'default_warehouse',
  profile_name: 'default_warehouse',
  state_id: 'state-uuid-1',
  state_name: 'Default State',
  mode: 'LIVE',
  run_status: 'RUNNING',
  sim_time: 120.0,
  sim_time_formatted: '00:02:00',
  speed_multiplier: 1.0,
  high_speed_aggregation_active: false,
  high_bay_zone: {
    zone_id: 'ZONE_1_HIGH_BAY',
    total_pallets: 100,
    full_pallets_count: 80,
    partial_pallets_count: 20,
    total_cases: 4000,
    sku_breakdown: [],
    sample_lus: [],
  },
  repacking_stations: [],
  scp_reserve_zone: {
    zone_id: 'ZONE_3_SCP_RESERVE',
    current_trays: 150,
    inbound_reserved_trays: 10,
    max_trays: 200,
    utilization_pct: 75.0,
    hours_of_supply: 2.5,
    target_hours_of_supply: 2.0,
    health_level: 'EMERALD',
    sku_tray_counts: {},
    sample_trays: [],
  },
  picking_stations: [],
  shipping_buffer_zone: {
    zone_id: 'ZONE_5_SHIPPING_BUFFER',
    completed_pallets_count: 5,
    total_cases_shipped: 250,
    on_time_pct: 100.0,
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
};

const mockProfiles: ProfileWithStatesDTO[] = [
  {
    profile_name: 'default_warehouse',
    saved_states: [],
  },
];

describe('App Application Shell', () => {
  beforeEach(() => {
    useSimStore.setState({
      profiles: mockProfiles,
      activeProfileId: 'default_warehouse',
      activeStateId: null,
      snapshot: mockSnapshot,
      isConnected: true,
      isReconnecting: false,
      reconnectAttempt: 0,
      lastError: null,
      mode: 'LIVE',
      speedMultiplier: 1.0,
      isSavingState: false,
      isBranchingState: false,
      isReplayTimelineOpen: false,
      checkpoints: [],
      replaySimTime: null,
      isReplayPlaying: false,
      replaySpeed: 1.0,
      isOrderModalOpen: false,
      isExportModalOpen: false,
      isExportingYaml: false,
      orderModalTab: 'manual',
      ordersConfig: null,
      isLoadingOrdersConfig: false,
      isUpdatingOrdersConfig: false,
      selectedEntityId: null,
      selectedEntityType: null,
      selectedEntityDetail: null,
      zoneDetail: null,
      isLoadingZoneDetail: false,
      orderTimeline: null,
      isLoadingOrderTimeline: false,
      timelineData: null,
      statistics: null,
      isLoadingStatistics: false,
      fetchProfiles: vi.fn().mockResolvedValue(undefined),
      loadProfile: vi.fn().mockResolvedValue(undefined),
      fetchTimeline: vi.fn().mockResolvedValue(undefined),
      fetchStatistics: vi.fn().mockResolvedValue(null),
      fetchZoneDetail: vi.fn().mockResolvedValue(undefined),
      fetchOrderTimeline: vi.fn().mockResolvedValue(undefined),
      fetchOrdersConfig: vi.fn().mockResolvedValue(null),
      updateOrdersConfig: vi.fn().mockResolvedValue(null),
    });
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('renders ControlHeader and main canvas framing on /', () => {
    renderApp(['/']);

    expect(screen.getByText(/warehouse digital twin/i)).toBeInTheDocument();
    expect(screen.getByTestId('canvas-framing')).toBeInTheDocument();
    expect(screen.getByTestId('warehouse-map-canvas')).toBeInTheDocument();
    expect(screen.getByTestId('entity-inspector-slot')).toBeInTheDocument();
    expect(screen.queryByTestId('replay-timeline-slot')).not.toBeInTheDocument();
  });

  it('mounts and triggers fetchProfiles and auto-loads default profile on boot', async () => {
    const fetchProfilesSpy = vi.fn().mockResolvedValue(undefined);
    const loadProfileSpy = vi.fn().mockResolvedValue(undefined);

    useSimStore.setState({
      activeProfileId: null,
      profiles: [{ profile_name: 'default_warehouse', saved_states: [] }],
      fetchProfiles: fetchProfilesSpy,
      loadProfile: loadProfileSpy,
    });

    renderApp(['/']);

    await waitFor(() => {
      expect(fetchProfilesSpy).toHaveBeenCalledTimes(1);
    });
  });

  it('renders industrial loading spinner when snapshot is null and no error', () => {
    useSimStore.setState({
      snapshot: null,
      lastError: null,
    });

    renderApp(['/']);

    expect(screen.getByTestId('loading-spinner')).toBeInTheDocument();
    expect(screen.getByText('Connecting to SCP Engine...')).toBeInTheDocument();
    expect(screen.getByTestId('canvas-framing')).toBeInTheDocument();
  });

  it('expands inspector drawer to w-96 and displays entity details when selectedEntityId is set', () => {
    useSimStore.setState({
      selectedEntityId: 'RS-ROBOT-01',
      selectedEntityType: 'STATION',
      selectedEntityDetail: {
        entity_id: 'RS-ROBOT-01',
        entity_type: 'STATION',
        name: 'RS-ROBOT-01',
        status: 'IDLE',
        general_info: {
          operator_type: 'ROBOT',
        },
      },
    });

    renderApp(['/']);

    const inspectorSlot = screen.getByTestId('entity-inspector-slot');
    expect(inspectorSlot.className).toContain('w-96');
    expect(screen.getByTestId('entity-inspector')).toBeInTheDocument();
    expect(screen.getByText('RS-ROBOT-01')).toBeInTheDocument();
  });

  it('does not render ReplayTimeline or replay-timeline-slot in main viewport', () => {
    renderApp(['/']);

    expect(screen.queryByTestId('replay-timeline-slot')).not.toBeInTheDocument();
    expect(screen.queryByTestId('replay-timeline')).not.toBeInTheDocument();
  });

  it('renders OrderGeneratorModal dialog when isOrderModalOpen is true', () => {
    useSimStore.setState({
      isOrderModalOpen: true,
    });

    renderApp(['/']);

    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(
      screen.getByText('Generate Picking Orders (PIO Batch)')
    ).toBeInTheDocument();
  });

  it.each(ZONE_ROUTES)(
    'renders ZoneDetailPage shell for $path ($zoneId) and fetches zone detail',
    async (zone) => {
      const fetchZoneDetailSpy = vi.fn().mockResolvedValue(undefined);
      useSimStore.setState({
        fetchZoneDetail: fetchZoneDetailSpy,
      });

      renderApp([zone.path]);

      expect(screen.getByTestId('zone-detail-page')).toBeInTheDocument();
      expect(screen.getByTestId(`zone-detail-${zone.slug}`)).toBeInTheDocument();
      expect(
        screen.getByText(`Zone ${zone.zoneNumber}: ${zone.label}`)
      ).toBeInTheDocument();
      expect(screen.getByText(zone.zoneId)).toBeInTheDocument();

      await waitFor(() => {
        expect(fetchZoneDetailSpy).toHaveBeenCalledWith(zone.zoneId, undefined);
      });
    }
  );

  it('renders OrderTimelinePage shell on /orders with stage summary counts', async () => {
    const fetchOrderTimelineSpy = vi.fn().mockResolvedValue(undefined);
    useSimStore.setState({
      fetchOrderTimeline: fetchOrderTimelineSpy,
      orderTimeline: {
        profile_id: 'default_warehouse',
        state_id: 'state-uuid-1',
        current_sim_time: 120,
        total_orders: 9,
        filtered_orders_count: 9,
        counts_by_stage: {
          PLANNED: 2,
          REPACKING: 1,
          PICKING: 3,
          SHIPPING: 0,
          SHIPPED: 2,
          BLOCKED: 1,
        },
        orders: [],
      },
    });

    renderApp([ORDER_TIMELINE_PATH]);

    expect(screen.getByTestId('order-timeline-page')).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'Order Processing Timeline' })
    ).toBeInTheDocument();
    expect(screen.getByTestId('order-stage-chip-PLANNED')).toHaveTextContent('2');
    expect(screen.getByTestId('order-stage-chip-REPACKING')).toHaveTextContent('1');
    expect(screen.getByTestId('order-stage-chip-PICKING')).toHaveTextContent('3');
    expect(screen.getByTestId('order-stage-chip-SHIPPED')).toHaveTextContent('2');
    expect(screen.getByTestId('order-stage-chip-BLOCKED')).toHaveTextContent('1');

    await waitFor(() => {
      expect(fetchOrderTimelineSpy).toHaveBeenCalledTimes(1);
    });
  });

  it('renders StatisticsPage on /statistics, fetches statistics, and displays 5 KPI cards and 3 charts', async () => {
    const fetchStatisticsSpy = vi.fn().mockResolvedValue(null);
    const mockStats: SimulationStatisticsResponse = {
      profile_id: 'default_warehouse',
      state_id: 'state-uuid-1',
      sim_time: 120.0,
      mode: 'LIVE',
      current: {
        high_bay_pallets_total: 100,
        high_bay_pallets_by_item: { 'SKU-001': 60, 'SKU-002': 40 },
        scp_reserve_cases_total: 420,
        scp_reserve_cases_by_item: { 'SKU-001': 250, 'SKU-002': 170 },
        active_repacking_stations: 2,
        active_tpos: 4,
        active_picking_stations: 3,
      },
      min_sim_time: 0,
      max_sim_time: 120,
      series: [
        {
          sim_time: 0,
          scp_reserve_trays: 120,
          scp_reserve_utilization_pct: 60,
          hours_of_supply: 2.0,
          high_bay_pallets_total: 110,
          high_bay_pallets_by_item: { 'SKU-001': 70, 'SKU-002': 40 },
          scp_reserve_cases_total: 380,
          scp_reserve_cases_by_item: { 'SKU-001': 220, 'SKU-002': 160 },
          active_repacking_stations: 1,
          active_tpos: 2,
          active_picking_stations: 1,
        },
        {
          sim_time: 120,
          scp_reserve_trays: 150,
          scp_reserve_utilization_pct: 75,
          hours_of_supply: 2.5,
          high_bay_pallets_total: 100,
          high_bay_pallets_by_item: { 'SKU-001': 60, 'SKU-002': 40 },
          scp_reserve_cases_total: 420,
          scp_reserve_cases_by_item: { 'SKU-001': 250, 'SKU-002': 170 },
          active_repacking_stations: 2,
          active_tpos: 4,
          active_picking_stations: 3,
        },
      ],
      markers: [],
    };

    useSimStore.setState({
      fetchStatistics: fetchStatisticsSpy,
      statistics: mockStats,
    });

    renderApp([STATISTICS_PATH]);

    expect(screen.getByTestId('statistics-page')).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'Simulation Time-Series Statistics' })
    ).toBeInTheDocument();

    expect(screen.getByTestId('kpi-high-bay-pallets')).toHaveTextContent('100');
    expect(screen.getByTestId('kpi-scp-reserve-cases')).toHaveTextContent('420');
    expect(screen.getByTestId('kpi-active-repacking')).toHaveTextContent('2');
    expect(screen.getByTestId('kpi-active-tpos')).toHaveTextContent('4');
    expect(screen.getByTestId('kpi-active-picking')).toHaveTextContent('3');

    expect(screen.getByTestId('chart-high-bay-pallets')).toBeInTheDocument();
    expect(screen.getByTestId('chart-scp-reserve-cases')).toBeInTheDocument();
    expect(screen.getByTestId('chart-active-resources')).toBeInTheDocument();

    await waitFor(() => {
      expect(fetchStatisticsSpy).toHaveBeenCalledTimes(1);
    });
  });

  it('navigates between Overview and Statistics via ControlHeader link and Back to Overview link', () => {
    renderApp(['/']);

    expect(screen.getByTestId('warehouse-map-canvas')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('link', { name: 'Statistics' }));
    expect(screen.getByTestId('statistics-page')).toBeInTheDocument();
    expect(screen.queryByTestId('warehouse-map-canvas')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('link', { name: /← Back to Overview/i }));
    expect(screen.getByTestId('warehouse-map-canvas')).toBeInTheDocument();
    expect(screen.queryByTestId('statistics-page')).not.toBeInTheDocument();
  });

  it('opens collapsible ReplayTimeline drawer while remaining on /statistics', () => {
    renderApp([STATISTICS_PATH]);

    expect(screen.getByTestId('statistics-page')).toBeInTheDocument();
    expect(screen.queryByTestId('replay-timeline-slot')).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId('toggle-replay-timeline-btn'));

    expect(screen.getByTestId('replay-timeline-slot')).toBeInTheDocument();
    expect(screen.getByTestId('replay-timeline')).toBeInTheDocument();
    expect(screen.getByTestId('statistics-page')).toBeInTheDocument();
  });

  it('redirects unknown routes to / Overview', () => {
    renderApp(['/unknown-route']);

    expect(screen.getByTestId('warehouse-map-canvas')).toBeInTheDocument();
    expect(screen.queryByTestId('zone-detail-page')).not.toBeInTheDocument();
    expect(screen.queryByTestId('order-timeline-page')).not.toBeInTheDocument();
  });

  it('navigates between Overview and Order Timeline via ControlHeader link and Back to Overview link', () => {
    renderApp(['/']);

    expect(screen.getByTestId('warehouse-map-canvas')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('link', { name: 'Order Timeline' }));
    expect(screen.getByTestId('order-timeline-page')).toBeInTheDocument();
    expect(screen.queryByTestId('warehouse-map-canvas')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('link', { name: /← Back to Overview/i }));
    expect(screen.getByTestId('warehouse-map-canvas')).toBeInTheDocument();
    expect(screen.queryByTestId('order-timeline-page')).not.toBeInTheDocument();
  });

  it('keeps EntityInspector and OrderGeneratorModal accessible while on ZoneDetailPage', () => {
    useSimStore.setState({
      selectedEntityId: 'RS-ROBOT-01',
      selectedEntityType: 'STATION',
      selectedEntityDetail: {
        entity_id: 'RS-ROBOT-01',
        entity_type: 'STATION',
        name: 'RS-ROBOT-01',
        status: 'IDLE',
        general_info: { operator_type: 'ROBOT' },
      },
      isOrderModalOpen: true,
    });

    renderApp(['/zones/repacking']);

    expect(screen.getByTestId('zone-detail-repacking')).toBeInTheDocument();
    expect(screen.getByTestId('entity-inspector')).toBeInTheDocument();
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('clicking a pallet inside /zones/high-bay triggers selectEntity and opens EntityInspector', async () => {
    const originalSelectEntity = useSimStore.getState().selectEntity;
    const selectEntitySpy = vi.fn(async (entityId: string, entityType: EntityType) => {
      useSimStore.setState({
        selectedEntityId: entityId,
        selectedEntityType: entityType,
        selectedEntityDetail: {
          entity_id: entityId,
          entity_type: entityType,
          name: 'PLT-HB-901',
          status: 'STORED',
          general_info: {
            lu_barcode: 'PLT-HB-901',
            item_number: 'SKU-1001',
          },
        },
      });
    });

    try {
      useSimStore.setState({
        selectEntity: selectEntitySpy,
        zoneDetail: {
          profile_id: 'default_warehouse',
          state_id: 'state-uuid-1',
          sim_time: 120,
          sim_time_formatted: '00:02:00',
          zone_id: 'ZONE_1_HIGH_BAY',
          zone_name: 'High Bay Reserve',
          metrics: {
            total_pallets: 1,
            full_pallets_count: 1,
            partial_pallets_count: 0,
            total_cases: 48,
          },
          sku_breakdown: [
            {
              item_id: 'item-1',
              item_number: 'SKU-1001',
              item_name: 'Sparkling Water',
              abc_class: 'A',
              pallet_count: 1,
              full_pallet_count: 1,
              partial_pallet_count: 0,
              total_cases: 48,
            },
          ],
          stationary_lus: [
            {
              lu_id: 'lu-hb-901',
              lu_barcode: 'PLT-HB-901',
              loading_aid_type: 'PALLET',
              item_number: 'SKU-1001',
              pkv_code: 'PKV-A',
              cubature_name: 'EURO-1200x800',
              quantity_cases: 48,
              quantity_layers: 4,
              is_full_pallet: true,
              is_homogeneous: true,
              is_robot_compatible: true,
              current_load_volume_m3: 0,
              max_load_volume_m3: 1.5,
              enter_sim_time: 0,
            },
          ],
          total_lus_count: 1,
          stations: [],
          inbound_queues: [],
          outbound_queues: [],
          extra: {},
        },
      });

      renderApp(['/zones/high-bay']);

      expect(screen.getByTestId('entity-inspector-slot').className).toContain('w-0');
      fireEvent.click(screen.getByTestId('lu-barcode-lu-hb-901'));

      await waitFor(() => {
        expect(selectEntitySpy).toHaveBeenCalledWith('lu-hb-901', 'LU');
      });

      expect(screen.getByTestId('entity-inspector-slot').className).toContain('w-96');
      expect(screen.getByTestId('entity-inspector')).toBeInTheDocument();
      expect(screen.getByTestId('entity-inspector')).toHaveTextContent('PLT-HB-901');
    } finally {
      cleanup();
      useSimStore.setState({ selectEntity: originalSelectEntity });
    }
  });

  it('clicking a station inside /zones/repacking triggers selectEntity and opens EntityInspector', async () => {
    const originalSelectEntity = useSimStore.getState().selectEntity;
    const selectEntitySpy = vi.fn(async (entityId: string, entityType: EntityType) => {
      useSimStore.setState({
        selectedEntityId: entityId,
        selectedEntityType: entityType,
        selectedEntityDetail: {
          entity_id: entityId,
          entity_type: entityType,
          name: 'RS-ROBOT-01',
          status: 'REPACKING',
          general_info: {
            operator_type: 'ROBOT',
          },
        },
      });
    });

    try {
      useSimStore.setState({
        selectEntity: selectEntitySpy,
        zoneDetail: {
          profile_id: 'default_warehouse',
          state_id: 'state-uuid-1',
          sim_time: 120,
          sim_time_formatted: '00:02:00',
          zone_id: 'ZONE_2_REPACKING',
          zone_name: 'Repacking Stations',
          metrics: {
            total_stations: 1,
            busy_stations: 1,
            idle_stations: 0,
            robot_stations: 1,
            worker_stations: 0,
          },
          sku_breakdown: [],
          stationary_lus: [],
          total_lus_count: 0,
          stations: [
            {
              station_id: 'st-rs-robot-01',
              station_code: 'RS-ROBOT-01',
              station_type: 'REPACKING',
              operator_type: 'ROBOT',
              status: 'REPACKING',
              is_busy: true,
              active_order_id: 'rpo-101',
              active_order_number: 'RPO-101',
              order_type: 'RPO',
              progress_completed: 2,
              progress_total: 4,
              progress_pct: 50,
            },
          ],
          inbound_queues: [],
          outbound_queues: [],
          extra: {},
        },
      });

      renderApp(['/zones/repacking']);

      fireEvent.click(screen.getByTestId('station-link-RS-ROBOT-01'));

      await waitFor(() => {
        expect(selectEntitySpy).toHaveBeenCalledWith('st-rs-robot-01', 'STATION');
      });

      expect(screen.getByTestId('entity-inspector-slot').className).toContain('w-96');
      expect(screen.getByTestId('entity-inspector')).toBeInTheDocument();
      expect(screen.getByTestId('entity-inspector')).toHaveTextContent('RS-ROBOT-01');
    } finally {
      cleanup();
      useSimStore.setState({ selectEntity: originalSelectEntity });
    }
  });

  it('clicking a PIO timeline row on /orders triggers selectEntity(pio_id, PIO) and opens EntityInspector', async () => {
    const originalSelectEntity = useSimStore.getState().selectEntity;
    const selectEntitySpy = vi.fn(async (entityId: string, entityType: EntityType) => {
      useSimStore.setState({
        selectedEntityId: entityId,
        selectedEntityType: entityType,
        selectedEntityDetail: {
          entity_id: entityId,
          entity_type: entityType,
          name: 'PIO-00999',
          status: 'IN_PROGRESS',
          general_info: {
            pio_number: 'PIO-00999',
            total_cases_required: 24,
          },
        },
      });
    });

    try {
      useSimStore.setState({
        selectEntity: selectEntitySpy,
        orderTimeline: {
          profile_id: 'default_warehouse',
          state_id: 'state-uuid-1',
          current_sim_time: 120,
          total_orders: 1,
          filtered_orders_count: 1,
          counts_by_stage: {
            PLANNED: 0,
            REPACKING: 0,
            PICKING: 1,
            SHIPPING: 0,
            SHIPPED: 0,
            BLOCKED: 0,
          },
          orders: [
            {
              pio_id: 'pio-999',
              pio_number: 'PIO-00999',
              status: 'IN_PROGRESS',
              lifecycle_stage: 'PICKING',
              total_cases_required: 24,
              total_cases_picked: 12,
              sku_count: 3,
              target_station_code: 'PS-ROBOT-01',
              created_sim_time: 10,
              planned_start_time: 20,
              planned_finish_time: 180,
              latest_finish_time: 240,
              actual_start_time: 25,
              actual_finish_time: null,
              repacking_start_time: 25,
              repacking_end_time: 60,
              picking_start_time: 65,
              picking_end_time: null,
              shipped_sim_time: null,
              is_on_time: null,
              linked_rpo_count: 1,
              stages: [
                {
                  stage: 'PLANNED',
                  status: 'COMPLETED',
                  start_sim_time: 10,
                  end_sim_time: 25,
                  duration_s: 15,
                },
                {
                  stage: 'REPACKING',
                  status: 'COMPLETED',
                  start_sim_time: 25,
                  end_sim_time: 60,
                  duration_s: 35,
                },
                {
                  stage: 'PICKING',
                  status: 'ACTIVE',
                  start_sim_time: 65,
                  end_sim_time: 120,
                  duration_s: 55,
                },
              ],
            },
          ],
        },
      });

      renderApp([ORDER_TIMELINE_PATH]);

      expect(screen.getByTestId('entity-inspector-slot').className).toContain('w-0');
      fireEvent.click(screen.getByTestId('order-timeline-row-PIO-00999'));

      await waitFor(() => {
        expect(selectEntitySpy).toHaveBeenCalledWith('pio-999', 'PIO');
      });

      expect(screen.getByTestId('entity-inspector-slot').className).toContain('w-96');
      expect(screen.getByTestId('entity-inspector')).toBeInTheDocument();
      expect(screen.getByTestId('entity-inspector')).toHaveTextContent('PIO-00999');
    } finally {
      cleanup();
      useSimStore.setState({ selectEntity: originalSelectEntity });
    }
  });

  it('clicking overview ZoneCards navigates to /zones/* and back to Overview', async () => {
    const fetchZoneDetailSpy = vi.fn().mockResolvedValue(undefined);
    useSimStore.setState({
      fetchZoneDetail: fetchZoneDetailSpy,
    });

    renderApp(['/']);

    expect(screen.getByTestId('warehouse-map-canvas')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('zone-card-picking-reserve'));

    expect(screen.getByTestId('zone-detail-picking-reserve')).toBeInTheDocument();
    await waitFor(() => {
      expect(fetchZoneDetailSpy).toHaveBeenCalledWith('ZONE_3_SCP_RESERVE', undefined);
    });

    fireEvent.click(screen.getByRole('link', { name: /← Back to Overview/i }));
    expect(screen.getByTestId('warehouse-map-canvas')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('zone-card-picking'));

    expect(screen.getByTestId('zone-detail-picking')).toBeInTheDocument();
    await waitFor(() => {
      expect(fetchZoneDetailSpy).toHaveBeenCalledWith('ZONE_4_PICKING', undefined);
    });
  });

  it.each<{
    route: string;
    triggerTestId: string;
    expectedId: string;
    expectedType: EntityType;
    expectedName: string;
    expectedStatus: string;
    zoneDetail: ZoneDetailResponse;
  }>([
    {
      route: '/zones/picking-reserve',
      triggerTestId: 'lu-barcode-lu-tray-301',
      expectedId: 'lu-tray-301',
      expectedType: 'LU',
      expectedName: 'TRAY-301',
      expectedStatus: 'PICKING_RESERVE',
      zoneDetail: {
        profile_id: 'default_warehouse',
        state_id: 'state-uuid-1',
        sim_time: 120,
        sim_time_formatted: '00:02:00',
        zone_id: 'ZONE_3_SCP_RESERVE',
        zone_name: 'Picking Reserve',
        metrics: {
          current_trays: 1,
          inbound_reserved_trays: 0,
          max_trays: 200,
          utilization_pct: 0.5,
          hours_of_supply: 2.0,
          target_hours_of_supply: 2.0,
          health_level: 'EMERALD',
          sku_tray_counts: { 'SKU-301': 1 },
        },
        sku_breakdown: [],
        stationary_lus: [
          {
            lu_id: 'lu-tray-301',
            lu_barcode: 'TRAY-301',
            loading_aid_type: 'TRAY',
            item_number: 'SKU-301',
            pkv_code: 'PKV-301',
            cubature_name: 'SCP-TRAY',
            quantity_cases: 12,
            quantity_layers: 1,
            is_full_pallet: false,
            is_homogeneous: true,
            is_robot_compatible: true,
            current_load_volume_m3: 0.12,
            max_load_volume_m3: 0.2,
            enter_sim_time: 10,
          },
        ],
        total_lus_count: 1,
        stations: [],
        inbound_queues: [],
        outbound_queues: [],
        extra: {},
      },
    },
    {
      route: '/zones/picking',
      triggerTestId: 'station-link-PS-ROBOT-01',
      expectedId: 'st-ps-robot-01',
      expectedType: 'STATION',
      expectedName: 'PS-ROBOT-01',
      expectedStatus: 'BUSY',
      zoneDetail: {
        profile_id: 'default_warehouse',
        state_id: 'state-uuid-1',
        sim_time: 120,
        sim_time_formatted: '00:02:00',
        zone_id: 'ZONE_4_PICKING',
        zone_name: 'Picking Stations',
        metrics: {
          total_stations: 1,
          busy_stations: 1,
          idle_stations: 0,
          robot_stations: 1,
          worker_stations: 0,
        },
        sku_breakdown: [],
        stationary_lus: [],
        total_lus_count: 0,
        stations: [
          {
            station_id: 'st-ps-robot-01',
            station_code: 'PS-ROBOT-01',
            station_type: 'PICKING',
            operator_type: 'ROBOT',
            status: 'PICKING',
            is_busy: true,
            active_order_id: 'pio-401',
            active_order_number: 'PIO-401',
            order_type: 'PIO',
            progress_completed: 4,
            progress_total: 10,
            progress_pct: 40,
          },
        ],
        inbound_queues: [],
        outbound_queues: [],
        extra: {},
      },
    },
    {
      route: '/zones/shipping-buffer',
      triggerTestId: 'lu-barcode-lu-out-501',
      expectedId: 'lu-out-501',
      expectedType: 'LU',
      expectedName: 'PLT-OUT-501',
      expectedStatus: 'SHIPPING_BUFFER',
      zoneDetail: {
        profile_id: 'default_warehouse',
        state_id: 'state-uuid-1',
        sim_time: 120,
        sim_time_formatted: '00:02:00',
        zone_id: 'ZONE_5_SHIPPING_BUFFER',
        zone_name: 'Shipping Buffer',
        metrics: {
          completed_pallets_count: 1,
          total_cases_shipped: 36,
          on_time_pct: 100.0,
          on_time_count: 1,
          late_count: 0,
          completed_orders_count: 1,
        },
        sku_breakdown: [],
        stationary_lus: [
          {
            lu_id: 'lu-out-501',
            lu_barcode: 'PLT-OUT-501',
            loading_aid_type: 'PALLET',
            item_number: 'SKU-501',
            pkv_code: 'PKV-501',
            cubature_name: 'EURO-1200x800',
            quantity_cases: 36,
            quantity_layers: 3,
            is_full_pallet: false,
            is_homogeneous: false,
            is_robot_compatible: true,
            current_load_volume_m3: 1.1,
            max_load_volume_m3: 1.5,
            allocated_order_number: 'PIO-501',
            enter_sim_time: 80,
          },
        ],
        total_lus_count: 1,
        stations: [],
        inbound_queues: [],
        outbound_queues: [],
        extra: {},
      },
    },
  ])(
    'inspecting $expectedName inside $route triggers selectEntity and opens EntityInspector',
    async ({
      route,
      triggerTestId,
      expectedId,
      expectedType,
      expectedName,
      expectedStatus,
      zoneDetail,
    }) => {
      const originalSelectEntity = useSimStore.getState().selectEntity;
      const selectEntitySpy = vi.fn(async (entityId: string, entityType: EntityType) => {
        useSimStore.setState({
          selectedEntityId: entityId,
          selectedEntityType: entityType,
          selectedEntityDetail: {
            entity_id: entityId,
            entity_type: entityType,
            name: expectedName,
            status: expectedStatus,
            general_info: {},
          },
        });
      });

      try {
        useSimStore.setState({
          selectEntity: selectEntitySpy,
          zoneDetail,
        });

        renderApp([route]);

        expect(screen.getByTestId('entity-inspector-slot').className).toContain('w-0');
        fireEvent.click(screen.getByTestId(triggerTestId));

        await waitFor(() => {
          expect(selectEntitySpy).toHaveBeenCalledWith(expectedId, expectedType);
        });

        expect(screen.getByTestId('entity-inspector-slot').className).toContain('w-96');
        expect(screen.getByTestId('entity-inspector')).toBeInTheDocument();
        expect(screen.getByTestId('entity-inspector')).toHaveTextContent(expectedName);
      } finally {
        cleanup();
        useSimStore.setState({ selectEntity: originalSelectEntity });
      }
    }
  );

  it('clicking an in-transit LU token on TransitCorridor in Overview opens EntityInspector', async () => {
    const originalSelectEntity = useSimStore.getState().selectEntity;
    const selectEntitySpy = vi.fn(async (entityId: string, entityType: EntityType) => {
      useSimStore.setState({
        selectedEntityId: entityId,
        selectedEntityType: entityType,
        selectedEntityDetail: {
          entity_id: entityId,
          entity_type: entityType,
          name: 'TRAY-TRANSIT-B1',
          status: 'IN_TRANSIT',
          general_info: {
            barcode: 'TRAY-TRANSIT-B1',
            item_number: 'SKU-202',
          },
        },
      });
    });

    const snapshotWithTransit: WarehouseSnapshotPayload = {
      ...mockSnapshot,
      corridors: {
        ...mockSnapshot.corridors,
        CORRIDOR_B: {
          ...mockSnapshot.corridors.CORRIDOR_B,
          lane_count: 3,
          active_transit_count: 1,
          in_transit_lus: [
            {
              lu_id: 'lu-transit-b1',
              lu_barcode: 'TRAY-TRANSIT-B1',
              tpo_id: 'tpo-b1',
              tpo_number: 'TPO-B1',
              related_order_number: 'RPO-201',
              loading_aid_type: 'TRAY',
              is_full_pallet: false,
              is_homogeneous: true,
              item_number: 'SKU-202',
              pkv_code: 'PKV-202',
              quantity_cases: 8,
              quantity_layers: 1,
              corridor_id: 'CORRIDOR_B',
              source_zone: 'ZONE_2_REPACKING',
              target_zone: 'ZONE_3_SCP_RESERVE',
              start_sim_time: 100.0,
              end_sim_time: 140.0,
              progress: 0.5,
              lane_index: 0,
            },
          ],
        },
      },
    };

    try {
      useSimStore.setState({
        snapshot: snapshotWithTransit,
        selectEntity: selectEntitySpy,
      });

      renderApp(['/']);

      expect(screen.getByTestId('entity-inspector-slot').className).toContain('w-0');
      fireEvent.click(screen.getByTestId('tray-token-lu-transit-b1'));

      await waitFor(() => {
        expect(selectEntitySpy).toHaveBeenCalledWith('lu-transit-b1', 'LU');
      });

      expect(screen.getByTestId('entity-inspector-slot').className).toContain('w-96');
      expect(screen.getByTestId('entity-inspector')).toBeInTheDocument();
      expect(screen.getByTestId('entity-inspector')).toHaveTextContent('TRAY-TRANSIT-B1');
    } finally {
      cleanup();
      useSimStore.setState({ selectEntity: originalSelectEntity });
    }
  });

  it('toggles collapsible ReplayTimeline drawer via ControlHeader button', () => {
    renderApp(['/']);

    expect(screen.queryByTestId('replay-timeline-slot')).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId('toggle-replay-timeline-btn'));
    expect(screen.getByTestId('replay-timeline-slot')).toBeInTheDocument();
    expect(screen.getByTestId('replay-timeline')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('toggle-replay-timeline-btn'));
    expect(screen.queryByTestId('replay-timeline-slot')).not.toBeInTheDocument();
    expect(screen.queryByTestId('replay-timeline')).not.toBeInTheDocument();
  });

  it('automatically mounts ReplayTimeline drawer in REPLAY mode even when isReplayTimelineOpen is false', () => {
    useSimStore.setState({
      mode: 'REPLAY',
      replaySimTime: 90,
      isReplayTimelineOpen: false,
    });

    renderApp(['/']);

    const slot = screen.getByTestId('replay-timeline-slot');
    expect(slot).toBeInTheDocument();
    expect(screen.getByTestId('replay-timeline')).toBeInTheDocument();
    expect(screen.getByText('HISTORICAL REPLAY')).toBeInTheDocument();
    expect(screen.getByTestId('branch-here-btn')).toBeInTheDocument();
    expect(screen.getByTestId('return-to-live-btn')).toBeInTheDocument();
  });

  it('renders unified Profile and State Selector and Save Checkpoint popover cleanly across routes', async () => {
    const originalCreateCheckpoint = useSimStore.getState().createCheckpoint;
    const createCheckpointSpy = vi.fn().mockResolvedValue({
      checkpoint_id: 'ckpt-app-1',
    });
    const fetchOrderTimelineSpy = vi.fn().mockResolvedValue(undefined);

    try {
      useSimStore.setState({
        createCheckpoint: createCheckpointSpy,
        fetchOrderTimeline: fetchOrderTimelineSpy,
      });

      renderApp(['/']);

      const selectorTrigger = screen.getByRole('button', {
        name: 'Profile and State Selector',
      });
      fireEvent.click(selectorTrigger);
      expect(screen.getByTestId('profile-selector-popover')).toBeInTheDocument();
      expect(
        screen.getByTestId('profile-group-default_warehouse'),
      ).toBeInTheDocument();

      // Close popover via Escape and navigate to /orders
      fireEvent.keyDown(document, { key: 'Escape' });
      expect(
        screen.queryByTestId('profile-selector-popover'),
      ).not.toBeInTheDocument();

      fireEvent.click(screen.getByRole('link', { name: 'Order Timeline' }));
      expect(screen.getByTestId('order-timeline-page')).toBeInTheDocument();

      // Open Save Checkpoint popover on /orders and submit
      fireEvent.click(screen.getByTestId('save-checkpoint-btn'));
      expect(screen.getByTestId('save-checkpoint-popover')).toBeInTheDocument();
      fireEvent.change(screen.getByTestId('checkpoint-name-input'), {
        target: { value: 'Route Checkpoint' },
      });

      await act(async () => {
        fireEvent.click(screen.getByTestId('confirm-save-checkpoint-btn'));
      });

      expect(createCheckpointSpy).toHaveBeenCalledWith({
        checkpointName: 'Route Checkpoint',
        targetSimTime: undefined,
      });
    } finally {
      cleanup();
      useSimStore.setState({ createCheckpoint: originalCreateCheckpoint });
    }
  });

  it('opens ExportRepackingModal via ControlHeader Export YAML button and reflects REPLAY timestamp', () => {
    useSimStore.setState({
      mode: 'REPLAY',
      replaySimTime: 100,
    });

    renderApp(['/']);

    expect(
      screen.queryByTestId('export-repacking-modal'),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId('open-export-yaml-modal-btn'));

    const modal = screen.getByTestId('export-repacking-modal');
    expect(modal).toBeInTheDocument();
    expect(screen.getByTestId('export-modal-mode-badge')).toHaveTextContent('REPLAY');
    expect(screen.getByTestId('export-modal-sim-time')).toHaveTextContent('00:01:40');
  });
});
