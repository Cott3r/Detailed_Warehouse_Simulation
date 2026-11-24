// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest';
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, fireEvent, act, cleanup } from '@testing-library/react';
import { ReplayTimeline, formatSimTime } from '../ReplayTimeline';
import { useSimStore } from '../../store/useSimStore';
import type {
  CheckpointSummaryDTO,
  ProfileWithStatesDTO,
  WarehouseSnapshotPayload,
  TimelineResponse,
} from '../../types/warehouse';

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
    CORRIDOR_A_FORWARD: {} as any,
    CORRIDOR_A_RETURN: {} as any,
    CORRIDOR_B: {} as any,
    CORRIDOR_C: {} as any,
    CORRIDOR_D: {} as any,
  },
};

const mockTimelineData: TimelineResponse = {
  profile_id: 'default_warehouse',
  state_id: 'state-uuid-1',
  min_sim_time: 0,
  max_sim_time: 300,
  current_sim_time: 120,
  max_trays: 200,
  target_hours_of_supply: 2.0,
  series: [
    {
      sim_time: 0,
      scp_reserve_trays: 50,
      scp_reserve_utilization_pct: 25.0,
      hours_of_supply: 1.0,
    },
    {
      sim_time: 100,
      scp_reserve_trays: 120,
      scp_reserve_utilization_pct: 60.0,
      hours_of_supply: 2.2,
    },
    {
      sim_time: 200,
      scp_reserve_trays: 160,
      scp_reserve_utilization_pct: 80.0,
      hours_of_supply: 2.8,
    },
    {
      sim_time: 300,
      scp_reserve_trays: 140,
      scp_reserve_utilization_pct: 70.0,
      hours_of_supply: 2.4,
    },
  ],
  markers: [
    {
      sim_time: 100,
      marker_type: 'CHECKPOINT',
      label: 'Genesis + 100s',
    },
    {
      sim_time: 200,
      marker_type: 'CAPACITY_BOTTLENECK',
      label: 'Reserve High Watermark',
    },
    {
      sim_time: 250,
      marker_type: 'PIO_WAVE',
      label: 'Order Wave #4',
    },
  ],
};

describe('ReplayTimeline Component', () => {
  beforeEach(() => {
    useSimStore.setState({
      mode: 'LIVE',
      snapshot: mockSnapshot,
      profiles: [],
      activeProfileId: 'default_warehouse',
      activeStateId: 'state-uuid-1',
      checkpoints: [],
      replaySimTime: null,
      timelineData: mockTimelineData,
      isReplayPlaying: false,
      replaySpeed: 1.0,
      isSavingState: false,
      isBranchingState: false,
      isExportModalOpen: false,
      isExportingYaml: false,
      setExportModalOpen: vi.fn(),
      fetchTimeline: vi.fn().mockResolvedValue(undefined),
      scrubToTime: vi.fn().mockResolvedValue(undefined),
      rewindToTime: vi.fn().mockResolvedValue(undefined),
      setMode: vi.fn().mockResolvedValue(undefined),
      setReplaySpeed: vi.fn(),
      setReplayPlaying: vi.fn(),
      createCheckpoint: vi.fn().mockResolvedValue({}),
      branchFromCheckpoint: vi.fn().mockResolvedValue({}),
      branchAtTime: vi.fn().mockResolvedValue({}),
      loadProfile: vi.fn().mockResolvedValue(undefined),
    });
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('formatSimTime formats seconds into HH:MM:SS correctly', () => {
    expect(formatSimTime(0)).toBe('00:00:00');
    expect(formatSimTime(65)).toBe('00:01:05');
    expect(formatSimTime(3665)).toBe('01:01:05');
    expect(formatSimTime(43200)).toBe('12:00:00');
  });

  it('test_timeline_renders_controls_and_timestamps: asserts clock displays, mode indicator, and speed pills render', () => {
    render(<ReplayTimeline />);

    // Mode status indicator in LIVE mode
    expect(screen.getByTestId('mode-live-indicator')).toBeInTheDocument();
    expect(screen.getByText('LIVE STREAM')).toBeInTheDocument();

    // Clock display
    const clock = screen.getByTestId('timeline-clock');
    expect(clock).toBeInTheDocument();
    expect(screen.getByTestId('current-sim-time-text')).toHaveTextContent('00:02:00');
    expect(screen.getByTestId('max-sim-time-text')).toHaveTextContent('00:05:00');

    // Speed pills
    expect(screen.getByTestId('replay-speed-0.5x')).toBeInTheDocument();
    expect(screen.getByTestId('replay-speed-1x')).toBeInTheDocument();
    expect(screen.getByTestId('replay-speed-5x')).toBeInTheDocument();
    expect(screen.getByTestId('replay-speed-10x')).toBeInTheDocument();
    expect(screen.getByTestId('replay-speed-100x')).toBeInTheDocument();

    // Play/Pause button
    expect(screen.getByTestId('replay-play-pause-btn')).toBeInTheDocument();

    // Range slider
    const scrubber = screen.getByTestId('timeline-scrubber') as HTMLInputElement;
    expect(scrubber).toBeInTheDocument();
    expect(scrubber.min).toBe('0');
    expect(scrubber.max).toBe('300');
  });

  it('test_timeline_renders_svg_sparkline_and_markers: provides mock timelineData and verifies SVG paths and marker pins render in DOM', () => {
    render(<ReplayTimeline />);

    const svg = screen.getByTestId('timeline-sparkline-svg');
    expect(svg).toBeInTheDocument();

    // Curves and reference line
    expect(screen.getByTestId('utilization-area')).toBeInTheDocument();
    expect(screen.getByTestId('utilization-curve')).toBeInTheDocument();
    expect(screen.getByTestId('hos-curve')).toBeInTheDocument();
    expect(screen.getByTestId('target-hos-line')).toBeInTheDocument();

    // Markers: CHECKPOINT, CAPACITY_BOTTLENECK, PIO_WAVE
    expect(screen.getByTestId('marker-checkpoint-0')).toBeInTheDocument();
    expect(screen.getByTestId('marker-capacity_bottleneck-1')).toBeInTheDocument();
    expect(screen.getByTestId('marker-pio_wave-2')).toBeInTheDocument();

    // Playhead cursor
    expect(screen.getByTestId('playhead-cursor')).toBeInTheDocument();
  });

  it('test_marker_click_scrubs_to_marker_time: clicks on rendered marker pin, asserts scrubToTime is called with marker.sim_time', () => {
    const scrubSpy = vi.fn().mockResolvedValue(undefined);
    useSimStore.setState({
      scrubToTime: scrubSpy,
    });

    render(<ReplayTimeline />);

    const checkpointMarker = screen.getByTestId('marker-checkpoint-0');
    fireEvent.click(checkpointMarker);
    expect(scrubSpy).toHaveBeenCalledWith(100);

    const bottleneckMarker = screen.getByTestId('marker-capacity_bottleneck-1');
    fireEvent.click(bottleneckMarker);
    expect(scrubSpy).toHaveBeenCalledWith(200);

    const pioWaveMarker = screen.getByTestId('marker-pio_wave-2');
    fireEvent.click(pioWaveMarker);
    expect(scrubSpy).toHaveBeenCalledWith(250);
  });

  it('test_scrubber_range_input_triggers_scrub: changes range slider value, asserts scrubToTime is called', () => {
    const scrubSpy = vi.fn().mockResolvedValue(undefined);
    useSimStore.setState({
      scrubToTime: scrubSpy,
    });

    render(<ReplayTimeline />);

    const scrubber = screen.getByTestId('timeline-scrubber');
    fireEvent.change(scrubber, { target: { value: '185.5' } });
    expect(scrubSpy).toHaveBeenCalledWith(185.5);
  });

  it('test_return_to_live_action: in mode: REPLAY, clicks Return to LIVE button, asserts setMode(LIVE) is called', () => {
    const setModeSpy = vi.fn().mockResolvedValue(undefined);
    useSimStore.setState({
      mode: 'REPLAY',
      replaySimTime: 180,
      setMode: setModeSpy,
    });

    render(<ReplayTimeline />);

    expect(screen.getByTestId('mode-replay-indicator')).toBeInTheDocument();
    expect(screen.getByText('HISTORICAL REPLAY')).toBeInTheDocument();

    const returnBtn = screen.getByTestId('return-to-live-btn');
    expect(returnBtn).toBeInTheDocument();
    fireEvent.click(returnBtn);

    expect(setModeSpy).toHaveBeenCalledWith('LIVE');
  });

  it('test_rewind_here_action: in mode: REPLAY, clicks Rewind Here button, confirms action, asserts rewindToTime is called with current replay time', async () => {
    const rewindSpy = vi.fn().mockResolvedValue(undefined);
    useSimStore.setState({
      mode: 'REPLAY',
      replaySimTime: 160.0,
      rewindToTime: rewindSpy,
    });

    render(<ReplayTimeline />);

    const rewindBtn = screen.getByTestId('rewind-here-btn');
    expect(rewindBtn).toBeInTheDocument();

    // Click "Rewind Here" to open guarded confirmation
    act(() => {
      fireEvent.click(rewindBtn);
    });

    expect(screen.getByTestId('rewind-confirmation-panel')).toBeInTheDocument();
    expect(screen.getByText('Rollback to 00:02:40?')).toBeInTheDocument();

    const confirmBtn = screen.getByTestId('confirm-rewind-btn');
    await act(async () => {
      fireEvent.click(confirmBtn);
    });

    expect(rewindSpy).toHaveBeenCalledWith(160.0);
  });

  it('test_rewind_here_cancel_action: cancels guarded confirmation without calling rewindToTime', () => {
    const rewindSpy = vi.fn().mockResolvedValue(undefined);
    useSimStore.setState({
      mode: 'REPLAY',
      replaySimTime: 160.0,
      rewindToTime: rewindSpy,
    });

    render(<ReplayTimeline />);

    fireEvent.click(screen.getByTestId('rewind-here-btn'));
    expect(screen.getByTestId('rewind-confirmation-panel')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('cancel-rewind-btn'));
    expect(screen.queryByTestId('rewind-confirmation-panel')).not.toBeInTheDocument();
    expect(screen.getByTestId('rewind-here-btn')).toBeInTheDocument();
    expect(rewindSpy).not.toHaveBeenCalled();
  });

  it('test_replay_playback_controls: clicks replay Play button, asserts setReplayPlaying is toggled; clicks speed pill, asserts setReplaySpeed is called', () => {
    const setReplayPlayingSpy = vi.fn();
    const setReplaySpeedSpy = vi.fn();
    useSimStore.setState({
      isReplayPlaying: false,
      replaySpeed: 1.0,
      setReplayPlaying: setReplayPlayingSpy,
      setReplaySpeed: setReplaySpeedSpy,
    });

    render(<ReplayTimeline />);

    // Toggle play
    const playPauseBtn = screen.getByTestId('replay-play-pause-btn');
    fireEvent.click(playPauseBtn);
    expect(setReplayPlayingSpy).toHaveBeenCalledWith(true);

    // Speed pill clicks
    const speed5x = screen.getByTestId('replay-speed-5x');
    fireEvent.click(speed5x);
    expect(setReplaySpeedSpy).toHaveBeenCalledWith(5);

    const speed100x = screen.getByTestId('replay-speed-100x');
    fireEvent.click(speed100x);
    expect(setReplaySpeedSpy).toHaveBeenCalledWith(100);
  });

  it('test_replay_playback_loop_advances_simulation_time: when isReplayPlaying and mode is REPLAY, timer advances scrubToTime', () => {
    vi.useFakeTimers();
    const scrubSpy = vi.fn().mockResolvedValue(undefined);
    useSimStore.setState({
      mode: 'REPLAY',
      isReplayPlaying: true,
      replaySimTime: 100.0,
      replaySpeed: 10.0,
      scrubToTime: scrubSpy,
    });

    render(<ReplayTimeline />);

    act(() => {
      vi.advanceTimersByTime(100);
    });

    // In 100ms at 10x speed, sim advances by 10 * 0.1 = 1.0s -> 101.0s
    expect(scrubSpy).toHaveBeenCalledWith(101.0);

    vi.useRealTimers();
  });

  it('test_auto_fetches_timeline_if_null_on_mount: calls fetchTimeline once when timelineData is null', () => {
    const fetchSpy = vi.fn().mockResolvedValue(undefined);
    useSimStore.setState({
      timelineData: null,
      fetchTimeline: fetchSpy,
    });

    render(<ReplayTimeline />);
    expect(fetchSpy).toHaveBeenCalled();
  });

  it('clicking on SVG sparkline scrubs to interpolated timestamp', () => {
    const scrubSpy = vi.fn().mockResolvedValue(undefined);
    useSimStore.setState({
      scrubToTime: scrubSpy,
    });

    render(<ReplayTimeline />);

    const svg = screen.getByTestId('timeline-sparkline-svg');
    // Mock getBoundingClientRect
    vi.spyOn(svg, 'getBoundingClientRect').mockReturnValue({
      left: 0,
      top: 0,
      width: 1000,
      height: 64,
      right: 1000,
      bottom: 64,
      x: 0,
      y: 0,
      toJSON: () => {},
    });

    // Click at 50% width (x = 500) -> 0 + 0.5 * 300 = 150
    fireEvent.click(svg, { clientX: 500 });
    expect(scrubSpy).toHaveBeenCalledWith(150);
  });

  it('saves a checkpoint in LIVE mode without passing targetSimTime', async () => {
    const createCheckpointSpy = vi.fn().mockResolvedValue({
      checkpoint_id: 'ckpt-live-1',
    });
    useSimStore.setState({
      mode: 'LIVE',
      createCheckpoint: createCheckpointSpy,
    });

    render(<ReplayTimeline />);

    fireEvent.click(screen.getByTestId('timeline-save-checkpoint-btn'));
    const panel = screen.getByTestId('timeline-save-checkpoint-panel');
    expect(panel).toBeInTheDocument();
    expect(panel).toHaveTextContent('At 00:02:00');

    const input = screen.getByTestId('timeline-checkpoint-name-input');
    fireEvent.change(input, { target: { value: '  Live Snapshot  ' } });

    await act(async () => {
      fireEvent.click(screen.getByTestId('confirm-timeline-save-checkpoint-btn'));
    });

    expect(createCheckpointSpy).toHaveBeenCalledWith({
      checkpointName: 'Live Snapshot',
      targetSimTime: undefined,
    });
    expect(
      screen.queryByTestId('timeline-save-checkpoint-panel'),
    ).not.toBeInTheDocument();
  });

  it('saves a historical checkpoint at scrubbed replaySimTime in REPLAY mode and supports cancel', async () => {
    const createCheckpointSpy = vi.fn().mockResolvedValue({
      checkpoint_id: 'ckpt-hist-1',
    });
    useSimStore.setState({
      mode: 'REPLAY',
      replaySimTime: 160,
      createCheckpoint: createCheckpointSpy,
    });

    render(<ReplayTimeline />);

    // Open and cancel first
    fireEvent.click(screen.getByTestId('timeline-save-checkpoint-btn'));
    expect(screen.getByTestId('timeline-save-checkpoint-panel')).toHaveTextContent(
      'At 00:02:40',
    );
    fireEvent.click(screen.getByTestId('cancel-timeline-save-checkpoint-btn'));
    expect(
      screen.queryByTestId('timeline-save-checkpoint-panel'),
    ).not.toBeInTheDocument();
    expect(createCheckpointSpy).not.toHaveBeenCalled();

    // Open and confirm
    fireEvent.click(screen.getByTestId('timeline-save-checkpoint-btn'));
    fireEvent.change(screen.getByTestId('timeline-checkpoint-name-input'), {
      target: { value: 'Before Bottleneck' },
    });

    await act(async () => {
      fireEvent.click(screen.getByTestId('confirm-timeline-save-checkpoint-btn'));
    });

    expect(createCheckpointSpy).toHaveBeenCalledWith({
      checkpointName: 'Before Bottleneck',
      targetSimTime: 160,
    });
  });

  it('branches non-destructively via Branch Here in REPLAY mode and cancels cleanly', async () => {
    const branchAtTimeSpy = vi.fn().mockResolvedValue({});
    useSimStore.setState({
      mode: 'REPLAY',
      replaySimTime: 160,
      branchAtTime: branchAtTimeSpy,
    });

    render(<ReplayTimeline />);

    fireEvent.click(screen.getByTestId('branch-here-btn'));
    const panel = screen.getByTestId('branch-confirmation-panel');
    expect(panel).toBeInTheDocument();
    expect(panel).toHaveTextContent('Branch at 00:02:40?');
    // Mutually exclusive: Rewind panel is not shown
    expect(screen.queryByTestId('rewind-confirmation-panel')).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId('cancel-branch-btn'));
    expect(screen.queryByTestId('branch-confirmation-panel')).not.toBeInTheDocument();
    expect(screen.getByTestId('branch-here-btn')).toBeInTheDocument();
    expect(branchAtTimeSpy).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId('branch-here-btn'));
    fireEvent.change(screen.getByTestId('branch-state-name-input'), {
      target: { value: 'Counterfactual A' },
    });

    await act(async () => {
      fireEvent.click(screen.getByTestId('confirm-branch-btn'));
    });

    expect(branchAtTimeSpy).toHaveBeenCalledWith(160, {
      newStateName: 'Counterfactual A',
    });
  });

  it('correlates CHECKPOINT markers with child branches, renders branch badge & lineage pill, and supports branch/jump actions', async () => {
    const checkpointAt100: CheckpointSummaryDTO = {
      checkpoint_id: 'ckpt-100',
      active_state_id: 'state-uuid-1',
      snapshot_state_id: 'snap-100',
      checkpoint_name: 'Genesis + 100s',
      checkpoint_type: 'MANUAL',
      sim_time: 100,
      event_seq_at_snapshot: 42,
      state_digest: 'digest-100',
      created_at: '2026-11-20T12:00:00Z',
    };

    const profilesWithBranch: ProfileWithStatesDTO[] = [
      {
        profile_name: 'default_warehouse',
        active_state_id: 'state-uuid-1',
        saved_states: [
          {
            state_id: 'state-root-0',
            state_name: 'Root Run',
            sim_time: 220,
            status: 'PAUSED',
            created_at: '2026-11-20T10:00:00Z',
            updated_at: '2026-11-20T10:05:00Z',
            checkpoints: [],
          },
          {
            state_id: 'state-uuid-1',
            state_name: 'Active Branch',
            sim_time: 120,
            status: 'RUNNING',
            created_at: '2026-11-20T11:00:00Z',
            updated_at: '2026-11-20T11:05:00Z',
            parent_state_id: 'state-root-0',
            parent_checkpoint_id: 'ckpt-root-50',
            checkpoints: [checkpointAt100],
          },
          {
            state_id: 'state-child-2',
            state_name: 'Alt Branch B',
            sim_time: 140,
            status: 'PAUSED',
            created_at: '2026-11-20T12:10:00Z',
            updated_at: '2026-11-20T12:15:00Z',
            parent_state_id: 'state-uuid-1',
            parent_checkpoint_id: 'ckpt-100',
            checkpoints: [],
          },
        ],
      },
    ];

    const branchFromCheckpointSpy = vi.fn().mockResolvedValue({});
    const loadProfileSpy = vi.fn().mockResolvedValue(undefined);
    const scrubSpy = vi.fn().mockResolvedValue(undefined);

    useSimStore.setState({
      profiles: profilesWithBranch,
      activeProfileId: 'default_warehouse',
      activeStateId: 'state-uuid-1',
      checkpoints: [checkpointAt100],
      branchFromCheckpoint: branchFromCheckpointSpy,
      loadProfile: loadProfileSpy,
      scrubToTime: scrubSpy,
    });

    render(<ReplayTimeline />);

    // Branch lineage pill on active branched state
    const lineagePill = screen.getByTestId('timeline-branch-lineage-pill');
    expect(lineagePill).toBeInTheDocument();
    expect(lineagePill).toHaveTextContent('Branch <- Root Run');

    // Marker 0 has a branch badge diamond and enriched tooltip
    expect(screen.getByTestId('marker-branch-badge-0')).toBeInTheDocument();
    const marker0 = screen.getByTestId('marker-checkpoint-0');
    expect(marker0.querySelector('title')?.textContent).toContain('Alt Branch B');

    // Click marker 0 -> scrubs AND opens selected-checkpoint-bar
    fireEvent.click(marker0);
    expect(scrubSpy).toHaveBeenCalledWith(100);

    const bar = screen.getByTestId('selected-checkpoint-bar');
    expect(bar).toBeInTheDocument();
    expect(bar).toHaveTextContent('MANUAL');
    expect(bar).toHaveTextContent('Genesis + 100s');

    // Click Branch from Checkpoint
    await act(async () => {
      fireEvent.click(screen.getByTestId('branch-from-checkpoint-btn'));
    });
    expect(branchFromCheckpointSpy).toHaveBeenCalledWith('ckpt-100');

    // Re-open bar by clicking marker and test jump-branch pill
    fireEvent.click(screen.getByTestId('marker-checkpoint-0'));
    const jumpPill = screen.getByTestId('jump-branch-state-child-2');
    expect(jumpPill).toHaveTextContent('Alt Branch B');

    await act(async () => {
      fireEvent.click(jumpPill);
    });
    expect(loadProfileSpy).toHaveBeenCalledWith(
      'default_warehouse',
      'state-child-2',
    );
  });

  it('re-fetches timeline automatically when activeStateId switches while mounted', () => {
    const fetchSpy = vi.fn().mockResolvedValue(undefined);
    useSimStore.setState({
      activeProfileId: 'default_warehouse',
      activeStateId: 'state-uuid-1',
      timelineData: mockTimelineData,
      fetchTimeline: fetchSpy,
    });

    render(<ReplayTimeline />);
    expect(fetchSpy).not.toHaveBeenCalled();

    act(() => {
      useSimStore.setState({
        activeStateId: 'state-uuid-2',
        timelineData: null,
      });
    });

    expect(fetchSpy).toHaveBeenCalledTimes(1);
  });

  it('renders timeline-export-yaml-btn in both LIVE and REPLAY modes and opens export modal on click', () => {
    const setExportModalOpenSpy = vi.fn();
    useSimStore.setState({
      mode: 'LIVE',
      setExportModalOpen: setExportModalOpenSpy,
    });

    const { rerender } = render(<ReplayTimeline />);

    const liveExportBtn = screen.getByTestId('timeline-export-yaml-btn');
    expect(liveExportBtn).toBeInTheDocument();
    fireEvent.click(liveExportBtn);
    expect(setExportModalOpenSpy).toHaveBeenCalledWith(true);

    setExportModalOpenSpy.mockClear();
    act(() => {
      useSimStore.setState({
        mode: 'REPLAY',
        replaySimTime: 185,
      });
    });
    rerender(<ReplayTimeline />);

    const replayExportBtn = screen.getByTestId('timeline-export-yaml-btn');
    expect(replayExportBtn).toBeInTheDocument();
    fireEvent.click(replayExportBtn);
    expect(setExportModalOpenSpy).toHaveBeenCalledWith(true);
  });
});
