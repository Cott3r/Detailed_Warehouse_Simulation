import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, fireEvent, within, act, waitFor, cleanup } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { ControlHeader } from '../ControlHeader';
import { useSimStore } from '../../store/useSimStore';
import {
  ZONE_ROUTES,
  ORDER_TIMELINE_PATH,
  STATISTICS_PATH,
} from '../../constants/routes';
import type {
  BranchStateResponse,
  CheckpointSummaryDTO,
  PIOConfigResponse,
  WarehouseSnapshotPayload,
  ProfileWithStatesDTO,
} from '../../types/warehouse';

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

const mockOrdersConfig: PIOConfigResponse = {
  profile_id: 'default_warehouse',
  state_id: 'state-uuid-1',
  sim_time: 120.0,
  auto_generate_pios: true,
  auto_mode: 'statistical',
  auto_wave_batch_size: null,
  order_arrival_interval_s: 120,
  strategy_name: 'statistical_multi_sku',
  avg_items_needed_per_order: 4.0,
  sku_count_distribution: 'POISSON',
  avg_cases_per_item: 3.0,
  cases_per_item_distribution: 'POISSON',
  simultaneous_items_picked: 2,
  planned_start_lead_time_s: 600,
  staging_slack_time_s: 1800,
  target_outbound_cubature: 'CUB-EURO-PALLET-STD',
  random_seed: 42,
  custom_options: {},
  exact_orders: [],
  exact_wave_queue: [],
  queue_exhausted_behavior: 'stop',
  exact_wave_cursor: 0,
  remaining_exact_waves: 0,
  next_wave_sim_time: 180,
  target_cubature: {
    name: 'CUB-EURO-PALLET-STD',
    loading_aid_code: 'EURO',
    max_load_volume_m3: 1.5,
    max_weight_kg: 1000,
  },
  available_items: [],
};

const mockCheckpointSummary: CheckpointSummaryDTO = {
  checkpoint_id: 'ckpt-created-1',
  active_state_id: 'state-uuid-1',
  snapshot_state_id: 'snap-created-1',
  checkpoint_name: 'Pre-Surge',
  checkpoint_type: 'MANUAL',
  sim_time: 120.0,
  event_seq_at_snapshot: 10,
  state_digest: 'digest-120',
  created_at: '2026-11-20T10:02:00Z',
  parent_checkpoint_id: null,
};

const mockBranchStateResponse: BranchStateResponse = {
  state: {
    state_id: 'state-branch-1',
    profile_name: 'default_warehouse',
    state_name: 'Branch 1',
    sim_time: 120.0,
    speed_multiplier: 1.0,
    status: 'PAUSED',
    hours_of_supply: 2.5,
    master_seed: 42,
    state_digest: 'digest-120',
    created_at: '2026-11-20T10:03:00Z',
    updated_at: '2026-11-20T10:03:00Z',
    parent_state_id: 'state-uuid-1',
    parent_checkpoint_id: 'ckpt-created-1',
  },
  source_checkpoint_id: 'ckpt-created-1',
  snapshot: mockSnapshot,
};

describe('ControlHeader Component', () => {
  beforeEach(() => {
    useSimStore.setState({
      profiles: mockProfiles,
      activeProfileId: 'default_warehouse',
      activeStateId: null,
      snapshot: mockSnapshot,
      checkpoints: [],
      isConnected: true,
      isReconnecting: false,
      reconnectAttempt: 0,
      lastError: null,
      mode: 'LIVE',
      replaySimTime: null,
      speedMultiplier: 1.0,
      isSavingState: false,
      isBranchingState: false,
      isReplayTimelineOpen: false,
      isOrderModalOpen: false,
      isExportModalOpen: false,
      isExportingYaml: false,
      orderModalTab: 'manual',
      ordersConfig: null,
      isUpdatingOrdersConfig: false,
      setExportModalOpen: vi.fn(),
      createCheckpoint: vi.fn().mockResolvedValue(mockCheckpointSummary),
      toggleReplayTimeline: vi.fn(),
      createNewSavestate: vi.fn().mockResolvedValue(mockSnapshot),
      branchFromCheckpoint: vi.fn().mockResolvedValue(mockBranchStateResponse),
      fetchProfiles: vi.fn().mockResolvedValue(mockProfiles),
      fetchOrdersConfig: vi.fn().mockResolvedValue(null),
      updateOrdersConfig: vi.fn().mockResolvedValue(null),
    });
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('renders brand title and unified hierarchical profile/state selector trigger and popover', () => {
    renderHeader();

    expect(screen.getByText(/warehouse digital twin/i)).toBeInTheDocument();
    const trigger = screen.getByTestId('profile-selector-trigger');
    expect(trigger).toBeInTheDocument();
    expect(screen.getByLabelText('Profile and State Selector')).toBe(trigger);
    expect(trigger).toHaveTextContent('default_warehouse');
    expect(trigger).toHaveTextContent('Default State');
    expect(trigger).toHaveTextContent('00:02:00');

    fireEvent.click(trigger);

    const popover = screen.getByTestId('profile-selector-popover');
    expect(popover).toBeInTheDocument();
    expect(within(popover).getByTestId('profile-group-default_warehouse')).toBeInTheDocument();
    expect(within(popover).getByTestId('profile-group-stress_test_5k')).toBeInTheDocument();
    expect(within(popover).getByText(/Midday Peak/)).toBeInTheDocument();
    expect(screen.queryByTitle(/switch to/i)).not.toBeInTheDocument();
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

  it('opens Save Checkpoint popover and submits LIVE and REPLAY checkpoints via createCheckpoint', async () => {
    const createCheckpointSpy = vi.fn().mockResolvedValue(mockCheckpointSummary);
    useSimStore.setState({
      createCheckpoint: createCheckpointSpy,
      mode: 'LIVE',
      replaySimTime: null,
    });

    renderHeader();

    fireEvent.click(screen.getByTestId('save-checkpoint-btn'));
    const popover = screen.getByTestId('save-checkpoint-popover');
    expect(popover).toBeInTheDocument();
    expect(popover).toHaveTextContent('LIVE');
    expect(popover).toHaveTextContent('00:02:00');

    fireEvent.change(screen.getByTestId('checkpoint-name-input'), {
      target: { value: 'Pre-Surge' },
    });
    fireEvent.click(screen.getByTestId('confirm-save-checkpoint-btn'));

    await waitFor(() => {
      expect(createCheckpointSpy).toHaveBeenCalledWith({
        checkpointName: 'Pre-Surge',
        targetSimTime: undefined,
      });
    });
    expect(screen.queryByTestId('save-checkpoint-popover')).not.toBeInTheDocument();

    // REPLAY mode uses replaySimTime as targetSimTime
    act(() => {
      useSimStore.setState({
        mode: 'REPLAY',
        replaySimTime: 75,
      });
    });

    fireEvent.click(screen.getByTestId('save-checkpoint-btn'));
    const replayPopover = screen.getByTestId('save-checkpoint-popover');
    expect(replayPopover).toHaveTextContent('REPLAY');
    expect(replayPopover).toHaveTextContent('00:01:15');

    fireEvent.click(screen.getByTestId('confirm-save-checkpoint-btn'));
    await waitFor(() => {
      expect(createCheckpointSpy).toHaveBeenCalledWith({
        checkpointName: undefined,
        targetSimTime: 75,
      });
    });
  });

  it('renders Timeline / Replay toggle button calling toggleReplayTimeline and displaying REPLAY badge in REPLAY mode', () => {
    const toggleReplayTimelineSpy = vi.fn();
    useSimStore.setState({
      toggleReplayTimeline: toggleReplayTimelineSpy,
      isReplayTimelineOpen: false,
      mode: 'LIVE',
    });

    renderHeader();

    const toggleBtn = screen.getByTestId('toggle-replay-timeline-btn');
    expect(toggleBtn).toHaveAttribute('aria-pressed', 'false');
    expect(toggleBtn).not.toHaveTextContent('REPLAY');

    fireEvent.click(toggleBtn);
    expect(toggleReplayTimelineSpy).toHaveBeenCalledTimes(1);

    act(() => {
      useSimStore.setState({ mode: 'REPLAY', replaySimTime: 75 });
    });

    expect(toggleBtn).toHaveAttribute('aria-pressed', 'true');
    expect(toggleBtn).toHaveTextContent('REPLAY');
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

  it('renders Export YAML trigger button, disables when no profile or snapshot, and opens export modal on click', () => {
    const setExportModalOpenSpy = vi.fn();
    useSimStore.setState({
      setExportModalOpen: setExportModalOpenSpy,
    });

    const { rerender } = renderHeader();

    const exportBtn = screen.getByTestId('open-export-yaml-modal-btn');
    expect(exportBtn).toBeInTheDocument();
    expect(exportBtn).not.toBeDisabled();
    fireEvent.click(exportBtn);
    expect(setExportModalOpenSpy).toHaveBeenCalledWith(true);

    act(() => {
      useSimStore.setState({
        activeProfileId: null,
        snapshot: null,
      });
    });
    rerender(
      <MemoryRouter initialEntries={['/']}>
        <ControlHeader />
      </MemoryRouter>,
    );
    expect(screen.getByTestId('open-export-yaml-modal-btn')).toBeDisabled();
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
    const statsLink = within(nav).getByRole('link', { name: 'Statistics' });
    expect(statsLink).toHaveAttribute('href', STATISTICS_PATH);
    expect(screen.queryByTitle(/switch to/i)).not.toBeInTheDocument();
  });

  it('highlights active Statistics nav link and leaves Overview and Order Timeline inactive on /statistics', () => {
    renderHeader([STATISTICS_PATH]);

    const nav = screen.getByTestId('primary-nav');
    const overviewLink = within(nav).getByRole('link', { name: 'Overview' });
    const orderLink = within(nav).getByRole('link', { name: 'Order Timeline' });
    const statsLink = within(nav).getByRole('link', { name: 'Statistics' });

    expect(statsLink).toHaveAttribute('aria-current', 'page');
    expect(statsLink.className).toContain('bg-sky-600/20');
    expect(overviewLink).not.toHaveAttribute('aria-current', 'page');
    expect(overviewLink.className).not.toContain('bg-sky-600/20');
    expect(orderLink).not.toHaveAttribute('aria-current', 'page');
    expect(orderLink.className).not.toContain('bg-sky-600/20');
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

  it('omits Auto-Wave controls and does not fetch ordersConfig on mount when ordersConfig is null', () => {
    const fetchOrdersConfigSpy = vi.fn().mockResolvedValue(null);
    useSimStore.setState({
      ordersConfig: null,
      fetchOrdersConfig: fetchOrdersConfigSpy,
    });

    renderHeader();

    expect(screen.queryByTestId('auto-wave-toggle-btn')).not.toBeInTheDocument();
    expect(screen.queryByTestId('auto-wave-status-pill')).not.toBeInTheDocument();
    expect(fetchOrdersConfigSpy).not.toHaveBeenCalled();
  });

  it('renders AUTO ON, interval, mode (Stat / Repeat / Queue N left), and formatted Next wave time when ordersConfig is populated', () => {
    useSimStore.setState({
      ordersConfig: {
        ...mockOrdersConfig,
        auto_generate_pios: true,
        auto_mode: 'statistical',
        order_arrival_interval_s: 120,
        next_wave_sim_time: 180,
      },
    });

    renderHeader();

    expect(screen.getByTestId('auto-wave-toggle-btn')).toHaveTextContent('AUTO ON');
    const statusPill = screen.getByTestId('auto-wave-status-pill');
    expect(statusPill).toHaveTextContent('Stat');
    expect(statusPill).toHaveTextContent('120s');
    expect(statusPill).toHaveTextContent('Next 00:03:00');
    expect(screen.getByRole('button', { name: /Generate Orders/i })).toBeInTheDocument();
    expect(screen.queryByTitle(/switch to/i)).not.toBeInTheDocument();

    act(() => {
      useSimStore.setState({
        ordersConfig: {
          ...mockOrdersConfig,
          auto_generate_pios: true,
          auto_mode: 'exact_repeat',
          order_arrival_interval_s: 90,
          next_wave_sim_time: 240,
          exact_orders: [{ lines: [{ item_number: 'SKU-1', cases_needed: 2 }] }],
        },
      });
    });

    expect(statusPill).toHaveTextContent('Repeat');
    expect(statusPill).toHaveTextContent('90s');
    expect(statusPill).toHaveTextContent('Next 00:04:00');

    act(() => {
      useSimStore.setState({
        ordersConfig: {
          ...mockOrdersConfig,
          auto_generate_pios: false,
          auto_mode: 'exact_queue',
          remaining_exact_waves: 2,
          order_arrival_interval_s: 120,
          next_wave_sim_time: null,
        },
      });
    });

    expect(screen.getByTestId('auto-wave-toggle-btn')).toHaveTextContent('AUTO OFF');
    expect(statusPill).toHaveTextContent('Queue 2 left');
    expect(statusPill).toHaveTextContent('120s');
    expect(statusPill).not.toHaveTextContent('Next');
  });

  it('clicking auto-wave-toggle-btn toggles auto_generate_pios via updateOrdersConfig when valid', () => {
    const updateOrdersConfigSpy = vi.fn().mockResolvedValue(mockOrdersConfig);
    useSimStore.setState({
      ordersConfig: {
        ...mockOrdersConfig,
        auto_generate_pios: true,
        auto_mode: 'statistical',
      },
      updateOrdersConfig: updateOrdersConfigSpy,
    });

    renderHeader();

    fireEvent.click(screen.getByTestId('auto-wave-toggle-btn'));
    expect(updateOrdersConfigSpy).toHaveBeenCalledWith({ auto_generate_pios: false });

    act(() => {
      useSimStore.setState({
        ordersConfig: {
          ...mockOrdersConfig,
          auto_generate_pios: false,
          auto_mode: 'statistical',
        },
      });
    });

    fireEvent.click(screen.getByTestId('auto-wave-toggle-btn'));
    expect(updateOrdersConfigSpy).toHaveBeenCalledWith({ auto_generate_pios: true });
  });

  it('clicking auto-wave-toggle-btn when OFF in exact_repeat with empty exact_orders opens Auto modal tab without calling updateOrdersConfig', () => {
    const updateOrdersConfigSpy = vi.fn().mockResolvedValue(mockOrdersConfig);
    const setOrderModalOpenSpy = vi.fn();
    useSimStore.setState({
      ordersConfig: {
        ...mockOrdersConfig,
        auto_generate_pios: false,
        auto_mode: 'exact_repeat',
        exact_orders: [],
      },
      updateOrdersConfig: updateOrdersConfigSpy,
      setOrderModalOpen: setOrderModalOpenSpy,
    });

    renderHeader();

    fireEvent.click(screen.getByTestId('auto-wave-toggle-btn'));
    expect(updateOrdersConfigSpy).not.toHaveBeenCalled();
    expect(setOrderModalOpenSpy).toHaveBeenCalledWith(true, 'auto');
  });

  it('clicking auto-wave-toggle-btn when OFF in exact_queue with empty queue opens Auto modal tab and respects isUpdatingOrdersConfig disabled state', () => {
    const updateOrdersConfigSpy = vi.fn().mockResolvedValue(mockOrdersConfig);
    const setOrderModalOpenSpy = vi.fn();
    useSimStore.setState({
      ordersConfig: {
        ...mockOrdersConfig,
        auto_generate_pios: false,
        auto_mode: 'exact_queue',
        exact_wave_queue: [],
      },
      isUpdatingOrdersConfig: false,
      updateOrdersConfig: updateOrdersConfigSpy,
      setOrderModalOpen: setOrderModalOpenSpy,
    });

    renderHeader();

    const toggleBtn = screen.getByTestId('auto-wave-toggle-btn');
    expect(toggleBtn).not.toBeDisabled();
    fireEvent.click(toggleBtn);
    expect(updateOrdersConfigSpy).not.toHaveBeenCalled();
    expect(setOrderModalOpenSpy).toHaveBeenCalledWith(true, 'auto');

    act(() => {
      useSimStore.setState({ isUpdatingOrdersConfig: true });
    });
    expect(toggleBtn).toBeDisabled();
  });

  it('clicking auto-wave-status-pill opens OrderGeneratorModal directly on auto tab', () => {
    const setOrderModalOpenSpy = vi.fn();
    useSimStore.setState({
      ordersConfig: mockOrdersConfig,
      setOrderModalOpen: setOrderModalOpenSpy,
    });

    renderHeader();

    fireEvent.click(screen.getByTestId('auto-wave-status-pill'));
    expect(setOrderModalOpenSpy).toHaveBeenCalledWith(true, 'auto');
  });

  it('triggers guarded once-per-wave fetchOrdersConfig when LIVE sim_time passes next_wave_sim_time', () => {
    const fetchOrdersConfigSpy = vi.fn().mockResolvedValue(mockOrdersConfig);
    useSimStore.setState({
      ordersConfig: {
        ...mockOrdersConfig,
        auto_generate_pios: true,
        next_wave_sim_time: 180,
      },
      snapshot: {
        ...mockSnapshot,
        mode: 'LIVE',
        sim_time: 120,
      },
      fetchOrdersConfig: fetchOrdersConfigSpy,
    });

    renderHeader();
    expect(fetchOrdersConfigSpy).not.toHaveBeenCalled();

    act(() => {
      useSimStore.setState({
        snapshot: {
          ...mockSnapshot,
          mode: 'LIVE',
          sim_time: 180,
        },
      });
    });
    expect(fetchOrdersConfigSpy).toHaveBeenCalledTimes(1);

    act(() => {
      useSimStore.setState({
        snapshot: {
          ...mockSnapshot,
          mode: 'LIVE',
          sim_time: 195,
        },
      });
    });
    expect(fetchOrdersConfigSpy).toHaveBeenCalledTimes(1);

    act(() => {
      useSimStore.setState({
        ordersConfig: {
          ...mockOrdersConfig,
          auto_generate_pios: true,
          next_wave_sim_time: 300,
        },
      });
    });
    expect(fetchOrdersConfigSpy).toHaveBeenCalledTimes(1);

    act(() => {
      useSimStore.setState({
        snapshot: {
          ...mockSnapshot,
          mode: 'LIVE',
          sim_time: 300,
        },
      });
    });
    expect(fetchOrdersConfigSpy).toHaveBeenCalledTimes(2);
  });

  it('does not trigger fetchOrdersConfig on wave crossing when snapshot mode is REPLAY', () => {
    const fetchOrdersConfigSpy = vi.fn().mockResolvedValue(mockOrdersConfig);
    useSimStore.setState({
      ordersConfig: {
        ...mockOrdersConfig,
        auto_generate_pios: true,
        next_wave_sim_time: 180,
      },
      snapshot: {
        ...mockSnapshot,
        mode: 'REPLAY',
        sim_time: 500,
      },
      fetchOrdersConfig: fetchOrdersConfigSpy,
    });

    renderHeader();
    expect(fetchOrdersConfigSpy).not.toHaveBeenCalled();
  });
});
