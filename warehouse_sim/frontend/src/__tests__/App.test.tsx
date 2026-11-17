import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { App } from '../App';
import { useSimStore } from '../store/useSimStore';
import { ZONE_ROUTES, ORDER_TIMELINE_PATH } from '../constants/routes';
import type { WarehouseSnapshotPayload, ProfileWithStatesDTO } from '../types/warehouse';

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
      isOrderModalOpen: false,
      selectedEntityId: null,
      selectedEntityType: null,
      selectedEntityDetail: null,
      zoneDetail: null,
      isLoadingZoneDetail: false,
      orderTimeline: null,
      isLoadingOrderTimeline: false,
      timelineData: null,
      fetchProfiles: vi.fn().mockResolvedValue(undefined),
      loadProfile: vi.fn().mockResolvedValue(undefined),
      fetchTimeline: vi.fn().mockResolvedValue(undefined),
      fetchZoneDetail: vi.fn().mockResolvedValue(undefined),
      fetchOrderTimeline: vi.fn().mockResolvedValue(undefined),
    });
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
});
