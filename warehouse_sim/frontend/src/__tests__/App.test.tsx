import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { App } from '../App';
import { useSimStore } from '../store/useSimStore';
import type { WarehouseSnapshotPayload, ProfileWithStatesDTO } from '../types/warehouse';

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
      timelineData: null,
      fetchProfiles: vi.fn().mockResolvedValue(undefined),
      loadProfile: vi.fn().mockResolvedValue(undefined),
      fetchTimeline: vi.fn().mockResolvedValue(undefined),
    });
  });

  it('renders ControlHeader and main canvas framing', () => {
    render(<App />);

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

    render(<App />);

    await waitFor(() => {
      expect(fetchProfilesSpy).toHaveBeenCalledTimes(1);
    });
  });

  it('renders industrial loading spinner when snapshot is null and no error', () => {
    useSimStore.setState({
      snapshot: null,
      lastError: null,
    });

    render(<App />);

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

    render(<App />);

    const inspectorSlot = screen.getByTestId('entity-inspector-slot');
    expect(inspectorSlot.className).toContain('w-96');
    expect(screen.getByTestId('entity-inspector')).toBeInTheDocument();
    expect(screen.getByText('RS-ROBOT-01')).toBeInTheDocument();
  });

  it('does not render ReplayTimeline or replay-timeline-slot in main viewport', () => {
    render(<App />);

    expect(screen.queryByTestId('replay-timeline-slot')).not.toBeInTheDocument();
    expect(screen.queryByTestId('replay-timeline')).not.toBeInTheDocument();
  });

  it('renders OrderGeneratorModal dialog when isOrderModalOpen is true', () => {
    useSimStore.setState({
      isOrderModalOpen: true,
    });

    render(<App />);

    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(
      screen.getByText('Generate Picking Orders (PIO Batch)')
    ).toBeInTheDocument();
  });
});
