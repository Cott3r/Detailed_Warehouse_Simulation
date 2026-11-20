import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, fireEvent, waitFor, within, act } from '@testing-library/react';
import { ProfileStateSelector } from '../ProfileStateSelector';
import { useSimStore, type SimActions } from '../../store/useSimStore';
import type {
  BranchStateResponse,
  CheckpointSummaryDTO,
  ProfileWithStatesDTO,
  WarehouseSnapshotPayload,
} from '../../types/warehouse';

const mockSnapshot: WarehouseSnapshotPayload = {
  profile_id: 'default_warehouse',
  profile_name: 'default_warehouse',
  state_id: 'state-branch-1',
  state_name: 'Branch Alpha',
  mode: 'LIVE',
  run_status: 'PAUSED',
  sim_time: 185.0,
  sim_time_formatted: '00:03:05',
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
    current_trays: 120,
    inbound_reserved_trays: 5,
    max_trays: 200,
    utilization_pct: 60.0,
    hours_of_supply: 2.2,
    target_hours_of_supply: 2.0,
    health_level: 'EMERALD',
    sku_tray_counts: {},
    sample_trays: [],
  },
  picking_stations: [],
  shipping_buffer_zone: {
    zone_id: 'ZONE_5_SHIPPING_BUFFER',
    completed_pallets_count: 2,
    total_cases_shipped: 100,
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

const genesisCheckpoint: CheckpointSummaryDTO = {
  checkpoint_id: 'ckpt-genesis',
  active_state_id: 'state-root-1',
  snapshot_state_id: 'snap-genesis',
  checkpoint_name: 'Genesis',
  checkpoint_type: 'GENESIS',
  sim_time: 0,
  event_seq_at_snapshot: 0,
  state_digest: 'digest-0',
  created_at: '2026-11-20T10:00:00Z',
  parent_checkpoint_id: null,
};

const wave1Checkpoint: CheckpointSummaryDTO = {
  checkpoint_id: 'ckpt-wave1',
  active_state_id: 'state-root-1',
  snapshot_state_id: 'snap-wave1',
  checkpoint_name: 'Wave 1',
  checkpoint_type: 'MANUAL',
  sim_time: 120,
  event_seq_at_snapshot: 42,
  state_digest: 'digest-120',
  created_at: '2026-11-20T10:02:00Z',
  parent_checkpoint_id: 'ckpt-genesis',
};

const branchGenesisCheckpoint: CheckpointSummaryDTO = {
  checkpoint_id: 'ckpt-branch-gen',
  active_state_id: 'state-branch-1',
  snapshot_state_id: 'snap-branch-gen',
  checkpoint_name: 'Branch Start',
  checkpoint_type: 'GENESIS',
  sim_time: 120,
  event_seq_at_snapshot: 42,
  state_digest: 'digest-120',
  created_at: '2026-11-20T10:03:00Z',
  parent_checkpoint_id: 'ckpt-wave1',
};

const stressCheckpoint: CheckpointSummaryDTO = {
  checkpoint_id: 'ckpt-stress-1',
  active_state_id: 'state-stress-1',
  snapshot_state_id: 'snap-stress-1',
  checkpoint_name: 'Stress Surge',
  checkpoint_type: 'MANUAL',
  sim_time: 60,
  event_seq_at_snapshot: 18,
  state_digest: 'digest-stress-60',
  created_at: '2026-11-20T09:01:00Z',
  parent_checkpoint_id: null,
};

const mockProfiles: ProfileWithStatesDTO[] = [
  {
    profile_id: 'default_warehouse',
    profile_name: 'default_warehouse',
    active_state_id: 'state-branch-1',
    saved_states: [
      {
        state_id: 'state-root-1',
        state_name: 'Baseline Run',
        sim_time: 240,
        status: 'RUNNING',
        created_at: '2026-11-20T10:00:00Z',
        updated_at: '2026-11-20T10:04:00Z',
        parent_state_id: null,
        parent_checkpoint_id: null,
        genesis_checkpoint_id: 'ckpt-genesis',
        master_seed: 42,
        checkpoints: [genesisCheckpoint, wave1Checkpoint],
      },
      {
        state_id: 'state-branch-1',
        state_name: 'Branch Alpha',
        sim_time: 185,
        status: 'PAUSED',
        created_at: '2026-11-20T10:03:00Z',
        updated_at: '2026-11-20T10:05:00Z',
        parent_state_id: 'state-root-1',
        parent_checkpoint_id: 'ckpt-wave1',
        genesis_checkpoint_id: 'ckpt-branch-gen',
        master_seed: 777,
        checkpoints: [branchGenesisCheckpoint],
      },
    ],
  },
  {
    profile_id: 'stress_test_5k',
    profile_name: 'stress_test_5k',
    active_state_id: 'state-stress-1',
    saved_states: [
      {
        state_id: 'state-stress-1',
        state_name: '5k Baseline',
        sim_time: 60,
        status: 'SAVED',
        created_at: '2026-11-20T09:00:00Z',
        updated_at: '2026-11-20T09:01:00Z',
        parent_state_id: null,
        parent_checkpoint_id: null,
        master_seed: 101,
        checkpoints: [stressCheckpoint],
      },
    ],
  },
];

const mockBranchResponse: BranchStateResponse = {
  state: {
    state_id: 'state-new-branch',
    profile_name: 'default_warehouse',
    state_name: 'Branch Beta',
    sim_time: 120,
    speed_multiplier: 1,
    status: 'PAUSED',
    hours_of_supply: 2.2,
    master_seed: 777,
    state_digest: 'digest-120',
    created_at: '2026-11-20T10:06:00Z',
    updated_at: '2026-11-20T10:06:00Z',
    parent_state_id: 'state-root-1',
    parent_checkpoint_id: 'ckpt-wave1',
  },
  source_checkpoint_id: 'ckpt-wave1',
  snapshot: mockSnapshot,
};

type TypedMock<T extends (...args: never[]) => unknown> = ReturnType<
  typeof vi.fn<Parameters<T>, ReturnType<T>>
>;

describe('ProfileStateSelector Component', () => {
  let loadProfileSpy: TypedMock<SimActions['loadProfile']>;
  let createNewSavestateSpy: TypedMock<SimActions['createNewSavestate']>;
  let branchFromCheckpointSpy: TypedMock<SimActions['branchFromCheckpoint']>;
  let fetchProfilesSpy: TypedMock<SimActions['fetchProfiles']>;

  beforeEach(() => {
    loadProfileSpy = vi.fn<
      Parameters<SimActions['loadProfile']>,
      ReturnType<SimActions['loadProfile']>
    >().mockResolvedValue(undefined);
    createNewSavestateSpy = vi.fn<
      Parameters<SimActions['createNewSavestate']>,
      ReturnType<SimActions['createNewSavestate']>
    >().mockResolvedValue(mockSnapshot);
    branchFromCheckpointSpy = vi.fn<
      Parameters<SimActions['branchFromCheckpoint']>,
      ReturnType<SimActions['branchFromCheckpoint']>
    >().mockResolvedValue(mockBranchResponse);
    fetchProfilesSpy = vi.fn<
      Parameters<SimActions['fetchProfiles']>,
      ReturnType<SimActions['fetchProfiles']>
    >().mockResolvedValue(undefined);

    useSimStore.setState({
      profiles: mockProfiles,
      activeProfileId: 'default_warehouse',
      activeStateId: 'state-branch-1',
      snapshot: mockSnapshot,
      isBranchingState: false,
      loadProfile: loadProfileSpy,
      createNewSavestate: createNewSavestateSpy,
      branchFromCheckpoint: branchFromCheckpointSpy,
      fetchProfiles: fetchProfilesSpy,
    });
  });

  it('displays active profile, active state, formatted sim_time, and active-branch-badge on trigger when active state is branched', () => {
    render(<ProfileStateSelector />);

    const trigger = screen.getByTestId('profile-selector-trigger');
    expect(trigger).toHaveTextContent('default_warehouse');
    expect(trigger).toHaveTextContent('Branch Alpha');
    expect(trigger).toHaveTextContent('00:03:05');
    expect(screen.getByTestId('active-branch-badge')).toHaveTextContent('Branched');
    expect(fetchProfilesSpy).not.toHaveBeenCalled();

    // Root active state should not render active-branch-badge
    act(() => {
      useSimStore.setState({
        activeStateId: 'state-root-1',
        snapshot: { ...mockSnapshot, state_id: 'state-root-1', state_name: 'Baseline Run', sim_time: 240 },
      });
    });
    expect(screen.queryByTestId('active-branch-badge')).not.toBeInTheDocument();
  });

  it('opens hierarchical popover displaying profiles, lineage badges, seed metadata, and expandable checkpoints with branch counts', () => {
    render(<ProfileStateSelector />);

    fireEvent.click(screen.getByTestId('profile-selector-trigger'));
    expect(fetchProfilesSpy).toHaveBeenCalledTimes(1);

    const popover = screen.getByTestId('profile-selector-popover');
    expect(popover).toBeInTheDocument();

    const defaultGroup = within(popover).getByTestId('profile-group-default_warehouse');
    expect(within(defaultGroup).getByText('2 states')).toBeInTheDocument();
    expect(within(defaultGroup).getByTestId('state-lineage-badge-state-root-1')).toHaveTextContent('Root');
    expect(within(defaultGroup).getByTestId('state-lineage-badge-state-branch-1')).toHaveTextContent(
      'Branch <- Baseline Run @ Wave 1',
    );
    expect(within(defaultGroup).getByText('seed: 42')).toBeInTheDocument();
    expect(within(defaultGroup).getByText('seed: 777')).toBeInTheDocument();
    expect(within(defaultGroup).getByTestId('state-row-state-branch-1')).toHaveStyle({
      paddingLeft: '14px',
    });

    // Active state checkpoints are expanded by default
    expect(within(defaultGroup).getByTestId('checkpoint-row-ckpt-branch-gen')).toHaveTextContent('GENESIS');

    // Expand root state checkpoints to inspect Wave 1 branch count and type pills
    fireEvent.click(within(defaultGroup).getByTestId('toggle-checkpoints-btn-state-root-1'));
    const genesisRow = within(defaultGroup).getByTestId('checkpoint-row-ckpt-genesis');
    const wave1Row = within(defaultGroup).getByTestId('checkpoint-row-ckpt-wave1');
    expect(genesisRow).toHaveTextContent('GENESIS');
    expect(wave1Row).toHaveTextContent('MANUAL');
    expect(wave1Row).toHaveTextContent('1 branch');

    const stressGroup = within(popover).getByTestId('profile-group-stress_test_5k');
    expect(within(stressGroup).getByText('1 state')).toBeInTheDocument();
  });

  it('switches to a different saved state via loadProfile(profileName, stateId) and closes popover', async () => {
    render(<ProfileStateSelector />);

    fireEvent.click(screen.getByTestId('profile-selector-trigger'));
    fireEvent.click(screen.getByTestId('select-state-btn-state-root-1'));

    await waitFor(() => {
      expect(loadProfileSpy).toHaveBeenCalledWith('default_warehouse', 'state-root-1');
    });
    expect(screen.queryByTestId('profile-selector-popover')).not.toBeInTheDocument();
  });

  it('creates a brand-new t=0 savestate with optional name and master seed from a profile header', async () => {
    render(<ProfileStateSelector />);

    fireEvent.click(screen.getByTestId('profile-selector-trigger'));
    fireEvent.click(screen.getByTestId('new-savestate-btn-stress_test_5k'));

    const form = screen.getByTestId('new-savestate-form-stress_test_5k');
    expect(form).toBeInTheDocument();

    fireEvent.change(screen.getByTestId('new-savestate-name-input-stress_test_5k'), {
      target: { value: 'Experiment Seed 99' },
    });
    fireEvent.change(screen.getByTestId('new-savestate-seed-input-stress_test_5k'), {
      target: { value: '99' },
    });
    fireEvent.click(screen.getByTestId('confirm-new-savestate-btn-stress_test_5k'));

    await waitFor(() => {
      expect(createNewSavestateSpy).toHaveBeenCalledWith('stress_test_5k', {
        newStateName: 'Experiment Seed 99',
        masterSeed: 99,
      });
    });
    expect(screen.queryByTestId('profile-selector-popover')).not.toBeInTheDocument();
  });

  it('branches from an active-profile checkpoint using branchFromCheckpoint', async () => {
    render(<ProfileStateSelector />);

    fireEvent.click(screen.getByTestId('profile-selector-trigger'));
    fireEvent.click(screen.getByTestId('toggle-checkpoints-btn-state-root-1'));
    fireEvent.click(screen.getByTestId('branch-checkpoint-btn-ckpt-wave1'));

    fireEvent.change(screen.getByTestId('branch-name-input-ckpt-wave1'), {
      target: { value: 'Branch Beta' },
    });
    fireEvent.click(screen.getByTestId('confirm-branch-checkpoint-btn-ckpt-wave1'));

    await waitFor(() => {
      expect(branchFromCheckpointSpy).toHaveBeenCalledWith('ckpt-wave1', {
        newStateName: 'Branch Beta',
      });
    });
    expect(loadProfileSpy).not.toHaveBeenCalled();
    expect(screen.queryByTestId('profile-selector-popover')).not.toBeInTheDocument();
  });

  it('routes cross-profile checkpoint branching through loadProfile({ checkpointId }) instead of branchFromCheckpoint', async () => {
    render(<ProfileStateSelector />);

    fireEvent.click(screen.getByTestId('profile-selector-trigger'));
    fireEvent.click(screen.getByTestId('toggle-checkpoints-btn-state-stress-1'));
    fireEvent.click(screen.getByTestId('branch-checkpoint-btn-ckpt-stress-1'));

    fireEvent.change(screen.getByTestId('branch-name-input-ckpt-stress-1'), {
      target: { value: 'Cross Profile Branch' },
    });
    fireEvent.click(screen.getByTestId('confirm-branch-checkpoint-btn-ckpt-stress-1'));

    await waitFor(() => {
      expect(loadProfileSpy).toHaveBeenCalledWith('stress_test_5k', {
        checkpointId: 'ckpt-stress-1',
        newStateName: 'Cross Profile Branch',
      });
    });
    expect(branchFromCheckpointSpy).not.toHaveBeenCalled();
    expect(screen.queryByTestId('profile-selector-popover')).not.toBeInTheDocument();
  });

  it('dismisses popover on Escape key and outside mousedown click', () => {
    render(
      <div>
        <ProfileStateSelector />
        <button type="button" data-testid="outside-element">
          Outside
        </button>
      </div>,
    );

    const trigger = screen.getByTestId('profile-selector-trigger');
    fireEvent.click(trigger);
    expect(screen.getByTestId('profile-selector-popover')).toBeInTheDocument();

    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByTestId('profile-selector-popover')).not.toBeInTheDocument();

    fireEvent.click(trigger);
    expect(screen.getByTestId('profile-selector-popover')).toBeInTheDocument();

    fireEvent.mouseDown(screen.getByTestId('outside-element'));
    expect(screen.queryByTestId('profile-selector-popover')).not.toBeInTheDocument();
  });

  it('validates integer master seed input and renders fallback profile entry when profiles list is empty', async () => {
    useSimStore.setState({
      profiles: [],
      activeProfileId: 'default_warehouse',
      activeStateId: null,
    });

    render(<ProfileStateSelector />);
    fireEvent.click(screen.getByTestId('profile-selector-trigger'));

    const fallbackGroup = screen.getByTestId('profile-group-default_warehouse');
    expect(fallbackGroup).toBeInTheDocument();
    expect(within(fallbackGroup).getByText('0 states')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('new-savestate-btn-default_warehouse'));
    fireEvent.change(screen.getByTestId('new-savestate-seed-input-default_warehouse'), {
      target: { value: '12.5' },
    });
    fireEvent.click(screen.getByTestId('confirm-new-savestate-btn-default_warehouse'));

    expect(screen.getByText('Seed must be an integer.')).toBeInTheDocument();
    expect(createNewSavestateSpy).not.toHaveBeenCalled();

    fireEvent.change(screen.getByTestId('new-savestate-seed-input-default_warehouse'), {
      target: { value: '' },
    });
    fireEvent.click(screen.getByTestId('confirm-new-savestate-btn-default_warehouse'));

    await waitFor(() => {
      expect(createNewSavestateSpy).toHaveBeenCalledWith('default_warehouse', {
        newStateName: undefined,
        masterSeed: undefined,
      });
    });
  });
});
