// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest';
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, fireEvent, act, cleanup } from '@testing-library/react';
import { ReplayTimeline, formatSimTime } from '../ReplayTimeline';
import { useSimStore } from '../../store/useSimStore';
import type {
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
      replaySimTime: null,
      timelineData: mockTimelineData,
      isReplayPlaying: false,
      replaySpeed: 1.0,
      fetchTimeline: vi.fn().mockResolvedValue(undefined),
      scrubToTime: vi.fn().mockResolvedValue(undefined),
      rewindToTime: vi.fn().mockResolvedValue(undefined),
      setMode: vi.fn().mockResolvedValue(undefined),
      setReplaySpeed: vi.fn(),
      setReplayPlaying: vi.fn(),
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
});
