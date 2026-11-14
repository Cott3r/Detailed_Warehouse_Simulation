import React from 'react';
import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, fireEvent, act } from '@testing-library/react';
import { ControlHeader } from '../ControlHeader';
import { useSimStore } from '../../store/useSimStore';
import type { WarehouseSnapshotPayload, ProfileWithStatesDTO } from '../../types/warehouse';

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
    render(<ControlHeader />);

    expect(screen.getByText(/warehouse digital twin/i)).toBeInTheDocument();
    const select = screen.getByLabelText('Profile and State Selector') as HTMLSelectElement;
    expect(select).toBeInTheDocument();
    expect(screen.getByText('default_warehouse (Latest / Genesis)')).toBeInTheDocument();
    expect(screen.getByText('stress_test_5k (Latest / Genesis)')).toBeInTheDocument();
    expect(screen.getByText(/Midday Peak/)).toBeInTheDocument();
  });

  it('disables Step button when run_status is RUNNING to prevent HTTP 409 conflicts', () => {
    render(<ControlHeader />);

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

    render(<ControlHeader />);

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

    render(<ControlHeader />);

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

    render(<ControlHeader />);

    const pauseButton = screen.getByRole('button', { name: 'Pause' });
    fireEvent.click(pauseButton);
    expect(pauseSpy).toHaveBeenCalled();
  });

  it('clicking speed selector button calls store setSpeed()', () => {
    const setSpeedSpy = vi.fn().mockResolvedValue(undefined);
    useSimStore.setState({
      setSpeed: setSpeedSpy,
    });

    render(<ControlHeader />);

    const speed100Btn = screen.getByRole('button', { name: '100x' });
    fireEvent.click(speed100Btn);
    expect(setSpeedSpy).toHaveBeenCalledWith(100);
  });

  it('toggles mode between LIVE and REPLAY when mode toggle button is clicked', () => {
    const setModeSpy = vi.fn();
    useSimStore.setState({
      mode: 'LIVE',
      setMode: setModeSpy,
    });

    render(<ControlHeader />);

    expect(screen.getByText('LIVE STREAM')).toBeInTheDocument();
    const modeButton = screen.getByTitle('Switch to REPLAY SCRUBBER');
    fireEvent.click(modeButton);
    expect(setModeSpy).toHaveBeenCalledWith('REPLAY');
  });

  it('renders amber reconnecting banner when isReconnecting is true and snapshot is preserved', () => {
    useSimStore.setState({
      isConnected: false,
      isReconnecting: true,
      reconnectAttempt: 3,
      snapshot: mockSnapshot,
    });

    render(<ControlHeader />);

    expect(
      screen.getByText(/Reconnecting to simulation engine \(attempt #3\)\.\.\. Last known state preserved\./i)
    ).toBeInTheDocument();
  });

  it('clicking Save State button prompts for name and triggers saveState', async () => {
    const saveStateSpy = vi.fn().mockResolvedValue(undefined);
    useSimStore.setState({
      saveState: saveStateSpy,
    });

    render(<ControlHeader />);

    const openSaveBtn = screen.getByRole('button', { name: /Save State/i });
    act(() => {
      fireEvent.click(openSaveBtn);
    });

    const input = screen.getByPlaceholderText('Checkpoint name...');
    act(() => {
      fireEvent.change(input, { target: { value: 'User Checkpoint Alpha' } });
    });

    const submitBtn = screen.getByTitle('Save checkpoint');
    await act(async () => {
      fireEvent.click(submitBtn);
    });

    expect(saveStateSpy).toHaveBeenCalledWith('User Checkpoint Alpha');
  });

  it('clicking Generate Orders opens the order generator modal', () => {
    const setOrderModalOpenSpy = vi.fn();
    useSimStore.setState({
      setOrderModalOpen: setOrderModalOpenSpy,
    });

    render(<ControlHeader />);

    const genOrdersBtn = screen.getByRole('button', { name: /Generate Orders/i });
    fireEvent.click(genOrdersBtn);
    expect(setOrderModalOpenSpy).toHaveBeenCalledWith(true);
  });
});
