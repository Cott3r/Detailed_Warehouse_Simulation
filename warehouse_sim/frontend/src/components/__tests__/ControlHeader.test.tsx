import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, fireEvent, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { ControlHeader } from '../ControlHeader';
import { useSimStore } from '../../store/useSimStore';
import { ZONE_ROUTES, ORDER_TIMELINE_PATH } from '../../constants/routes';
import type { WarehouseSnapshotPayload, ProfileWithStatesDTO } from '../../types/warehouse';

function renderHeader(initialEntries: string[] = ['/']) {
  return render(
    <MemoryRouter initialEntries={initialEntries}>
      <ControlHeader />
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
    saved_states: [
      {
        state_id: 'saved-1',
        state_name: 'Midday Peak',
        sim_time: 43200,
        status: 'PAUSED',
        created_at: '2026-11-14T10:00:00Z',
        updated_at: '2026-11-14T10:00:00Z',
        checkpoints: [],
      },
    ],
  },
  {
    profile_name: 'stress_test_5k',
    saved_states: [],
  },
];

describe('ControlHeader Component', () => {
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
    });
  });

  it('renders brand title and profile selector with loaded profiles', () => {
    renderHeader();

    expect(screen.getByText(/warehouse digital twin/i)).toBeInTheDocument();
    const select = screen.getByLabelText('Profile and State Selector') as HTMLSelectElement;
    expect(select).toBeInTheDocument();
    expect(screen.getByText('default_warehouse (Latest / Genesis)')).toBeInTheDocument();
    expect(screen.getByText('stress_test_5k (Latest / Genesis)')).toBeInTheDocument();
    expect(screen.getByText(/Midday Peak/)).toBeInTheDocument();
  });

  it('disables Step button when run_status is RUNNING to prevent HTTP 409 conflicts', () => {
    renderHeader();

    const stepButton = screen.getByRole('button', { name: /Step Forward/i });
    expect(stepButton).toBeDisabled();
    expect(stepButton).toHaveAttribute('title', 'Cannot step while simulation is running');
  });

  it('enables Step button and triggers step() when simulation is PAUSED', () => {
    const stepSpy = vi.fn().mockResolvedValue(undefined);
    useSimStore.setState({
      snapshot: { ...mockSnapshot, run_status: 'PAUSED' },
      step: stepSpy,
    });

    renderHeader();

    const stepButton = screen.getByRole('button', { name: /Step Forward/i });
    expect(stepButton).not.toBeDisabled();
    fireEvent.click(stepButton);
    expect(stepSpy).toHaveBeenCalledWith(10);
  });

  it('clicking Play button calls store play() when simulation is paused', () => {
    const playSpy = vi.fn().mockResolvedValue(undefined);
    useSimStore.setState({
      snapshot: { ...mockSnapshot, run_status: 'PAUSED' },
      play: playSpy,
    });

    renderHeader();

    const playButton = screen.getByRole('button', { name: 'Play' });
    fireEvent.click(playButton);
    expect(playSpy).toHaveBeenCalled();
  });

  it('clicking Pause button calls store pause() when simulation is running', () => {
    const pauseSpy = vi.fn().mockResolvedValue(undefined);
    useSimStore.setState({
      snapshot: { ...mockSnapshot, run_status: 'RUNNING' },
      pause: pauseSpy,
    });

    renderHeader();

    const pauseButton = screen.getByRole('button', { name: 'Pause' });
    fireEvent.click(pauseButton);
    expect(pauseSpy).toHaveBeenCalled();
  });

  it('clicking speed selector button calls store setSpeed()', () => {
    const setSpeedSpy = vi.fn().mockResolvedValue(undefined);
    useSimStore.setState({
      setSpeed: setSpeedSpy,
    });

    renderHeader();

    const speed100Btn = screen.getByRole('button', { name: '100x' });
    fireEvent.click(speed100Btn);
    expect(setSpeedSpy).toHaveBeenCalledWith(100);
  });

  it('renders non-interactive connection status badge with WS LIVE and no mode toggle button', () => {
    renderHeader();

    const pill = screen.getByTestId('connection-status-pill');
    expect(pill).toBeInTheDocument();
    expect(screen.getByText('WS LIVE')).toBeInTheDocument();
    expect(screen.queryByText('REPLAY SCRUBBER')).not.toBeInTheDocument();
    expect(screen.queryByTitle(/switch to/i)).not.toBeInTheDocument();
  });

  it('renders amber reconnecting banner when isReconnecting is true and snapshot is preserved', () => {
    useSimStore.setState({
      isConnected: false,
      isReconnecting: true,
      reconnectAttempt: 3,
      snapshot: mockSnapshot,
    });

    renderHeader();

    expect(
      screen.getByText(/Reconnecting to simulation engine \(attempt #3\)\.\.\. Last known state preserved\./i)
    ).toBeInTheDocument();
  });

  it('does not render Save State button or checkpoint name input form', () => {
    renderHeader();

    expect(screen.queryByRole('button', { name: /Save State/i })).not.toBeInTheDocument();
    expect(screen.queryByPlaceholderText('Checkpoint name...')).not.toBeInTheDocument();
    expect(screen.queryByTitle(/Save checkpoint/i)).not.toBeInTheDocument();
  });

  it('clicking Generate Orders opens the order generator modal', () => {
    const setOrderModalOpenSpy = vi.fn();
    useSimStore.setState({
      setOrderModalOpen: setOrderModalOpenSpy,
    });

    renderHeader();

    const genOrdersBtn = screen.getByRole('button', { name: /Generate Orders/i });
    fireEvent.click(genOrdersBtn);
    expect(setOrderModalOpenSpy).toHaveBeenCalledWith(true);
  });

  it('renders primary navigation links for Overview, all 5 Zones, and Order Timeline', () => {
    renderHeader(['/']);

    const nav = screen.getByTestId('primary-nav');
    expect(nav).toBeInTheDocument();

    const overviewLink = within(nav).getByRole('link', { name: 'Overview' });
    expect(overviewLink).toHaveAttribute('href', '/');
    expect(overviewLink).toHaveAttribute('aria-current', 'page');

    for (const zone of ZONE_ROUTES) {
      const zoneLink = within(nav).getByRole('link', { name: zone.shortLabel });
      expect(zoneLink).toHaveAttribute('href', zone.path);
    }

    const orderLink = within(nav).getByRole('link', { name: 'Order Timeline' });
    expect(orderLink).toHaveAttribute('href', ORDER_TIMELINE_PATH);
    expect(screen.queryByTitle(/switch to/i)).not.toBeInTheDocument();
  });

  it('highlights active zone route link and leaves Overview inactive on /zones/repacking', () => {
    renderHeader(['/zones/repacking']);

    const nav = screen.getByTestId('primary-nav');
    const overviewLink = within(nav).getByRole('link', { name: 'Overview' });
    const repackingLink = within(nav).getByRole('link', { name: 'Z2 Repacking' });
    const orderLink = within(nav).getByRole('link', { name: 'Order Timeline' });

    expect(repackingLink).toHaveAttribute('aria-current', 'page');
    expect(repackingLink.className).toContain('bg-sky-600/20');
    expect(overviewLink).not.toHaveAttribute('aria-current', 'page');
    expect(overviewLink.className).not.toContain('bg-sky-600/20');
    expect(orderLink).not.toHaveAttribute('aria-current', 'page');
  });
});
