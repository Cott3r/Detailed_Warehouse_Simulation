import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Check,
  ChevronDown,
  ChevronRight,
  GitBranch,
  Layers,
  Sparkles,
  X,
} from 'lucide-react';
import { useSimStore } from '../store/useSimStore';
import { formatTimelineTime } from '../utils/orderTimeline';
import type {
  CheckpointSummaryDTO,
  CheckpointType,
  ProfileWithStatesDTO,
  SavedStateItem,
  SimulationRunStatus,
} from '../types/warehouse';

export const RUN_STATUS_BADGE_CLASSES: Record<SimulationRunStatus, string> = {
  RUNNING: 'bg-emerald-950 text-emerald-300 border-emerald-600/50',
  PAUSED: 'bg-amber-950 text-amber-300 border-amber-600/50',
  SAVED: 'bg-blue-950 text-blue-300 border-blue-600/50',
  COMPLETED: 'bg-purple-950 text-purple-300 border-purple-600/50',
  INITIALIZED: 'bg-slate-800 text-slate-300 border-slate-700',
};

const CHECKPOINT_TYPE_CLASSES: Record<CheckpointType, string> = {
  GENESIS: 'bg-emerald-950/70 text-emerald-300 border-emerald-600/40',
  MANUAL: 'bg-sky-950/70 text-sky-300 border-sky-600/40',
  AUTO: 'bg-slate-800 text-slate-300 border-slate-700',
};

const MAX_INDENT_DEPTH = 4;

interface FlattenedStateNode {
  state: SavedStateItem;
  depth: number;
  parentState?: SavedStateItem;
  parentCheckpoint?: CheckpointSummaryDTO;
}

interface FlattenedProfileTree {
  nodes: FlattenedStateNode[];
  childBranchCountByCheckpoint: Map<string, number>;
}

function compareStatesChronologically(a: SavedStateItem, b: SavedStateItem): number {
  const timeCmp = (a.created_at ?? '').localeCompare(b.created_at ?? '');
  if (timeCmp !== 0) return timeCmp;
  return (a.state_name ?? '').localeCompare(b.state_name ?? '');
}

function compareCheckpointsChronologically(
  a: CheckpointSummaryDTO,
  b: CheckpointSummaryDTO,
): number {
  if (a.sim_time !== b.sim_time) return a.sim_time - b.sim_time;
  return (a.created_at ?? '').localeCompare(b.created_at ?? '');
}

function flattenProfileStateTree(states: SavedStateItem[]): FlattenedProfileTree {
  const sortedStates = [...(states ?? [])].sort(compareStatesChronologically);
  const stateById = new Map<string, SavedStateItem>();
  const checkpointById = new Map<string, CheckpointSummaryDTO>();
  const childBranchCountByCheckpoint = new Map<string, number>();

  for (const state of sortedStates) {
    stateById.set(state.state_id, state);
    for (const ckpt of state.checkpoints ?? []) {
      checkpointById.set(ckpt.checkpoint_id, ckpt);
    }
    if (state.parent_checkpoint_id) {
      childBranchCountByCheckpoint.set(
        state.parent_checkpoint_id,
        (childBranchCountByCheckpoint.get(state.parent_checkpoint_id) ?? 0) + 1,
      );
    }
  }

  const childrenByParentId = new Map<string | null, SavedStateItem[]>();
  for (const state of sortedStates) {
    const parentKey =
      state.parent_state_id &&
      state.parent_state_id !== state.state_id &&
      stateById.has(state.parent_state_id)
        ? state.parent_state_id
        : null;
    const siblings = childrenByParentId.get(parentKey);
    if (siblings) {
      siblings.push(state);
    } else {
      childrenByParentId.set(parentKey, [state]);
    }
  }

  const nodes: FlattenedStateNode[] = [];
  const visited = new Set<string>();

  const pushNode = (state: SavedStateItem, depth: number) => {
    if (visited.has(state.state_id)) return;
    visited.add(state.state_id);

    const parentState = state.parent_state_id
      ? stateById.get(state.parent_state_id)
      : undefined;
    const parentCheckpoint = state.parent_checkpoint_id
      ? checkpointById.get(state.parent_checkpoint_id)
      : undefined;

    nodes.push({
      state,
      depth: Math.min(depth, MAX_INDENT_DEPTH),
      parentState,
      parentCheckpoint,
    });

    const children = childrenByParentId.get(state.state_id) ?? [];
    for (const child of children) {
      pushNode(child, depth + 1);
    }
  };

  for (const root of childrenByParentId.get(null) ?? []) {
    pushNode(root, 0);
  }

  for (const state of sortedStates) {
    if (!visited.has(state.state_id)) {
      pushNode(state, 0);
    }
  }

  return { nodes, childBranchCountByCheckpoint };
}

function formatCountLabel(count: number, singular: string, plural: string): string {
  return `${count} ${count === 1 ? singular : plural}`;
}

interface NewSavestateFormProps {
  profileName: string;
  nameValue: string;
  seedValue: string;
  seedError: string | null;
  isSubmitting: boolean;
  onNameChange: (value: string) => void;
  onSeedChange: (value: string) => void;
  onSubmit: (e: React.FormEvent) => void;
  onCancel: () => void;
}

const NewSavestateForm: React.FC<NewSavestateFormProps> = ({
  profileName,
  nameValue,
  seedValue,
  seedError,
  isSubmitting,
  onNameChange,
  onSeedChange,
  onSubmit,
  onCancel,
}) => (
  <form
    data-testid={`new-savestate-form-${profileName}`}
    onSubmit={onSubmit}
    className="px-3 py-2 bg-slate-950/80 border-b border-slate-800 space-y-1.5"
  >
    <div className="flex flex-wrap items-center gap-1.5">
      <input
        type="text"
        value={nameValue}
        onChange={(e) => onNameChange(e.target.value)}
        data-testid={`new-savestate-name-input-${profileName}`}
        aria-label={`New savestate name for ${profileName}`}
        placeholder="State name (optional)..."
        className="flex-1 min-w-[10rem] bg-slate-900 border border-slate-700 rounded px-2 py-1 text-xs font-mono text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-1 focus:ring-sky-500"
      />
      <input
        type="number"
        step="1"
        value={seedValue}
        onChange={(e) => onSeedChange(e.target.value)}
        data-testid={`new-savestate-seed-input-${profileName}`}
        aria-label={`Master seed for ${profileName}`}
        placeholder="Seed (optional)"
        className="w-28 bg-slate-900 border border-slate-700 rounded px-2 py-1 text-xs font-mono text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-1 focus:ring-sky-500"
      />
      <button
        type="submit"
        disabled={isSubmitting}
        data-testid={`confirm-new-savestate-btn-${profileName}`}
        className="inline-flex items-center gap-1 px-2 py-1 rounded bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-[11px] font-semibold transition"
      >
        <Check className="w-3 h-3" />
        <span>Create</span>
      </button>
      <button
        type="button"
        onClick={onCancel}
        data-testid={`cancel-new-savestate-btn-${profileName}`}
        className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-[11px] transition"
      >
        <X className="w-3 h-3" />
        <span>Cancel</span>
      </button>
    </div>
    {seedError && (
      <p className="text-[11px] font-mono text-rose-400">{seedError}</p>
    )}
  </form>
);

interface CheckpointRowProps {
  checkpoint: CheckpointSummaryDTO;
  childBranchCount: number;
  isBranchFormOpen: boolean;
  branchNameValue: string;
  isBusy: boolean;
  onOpenBranchForm: () => void;
  onBranchNameChange: (value: string) => void;
  onConfirmBranch: (e: React.FormEvent) => void;
  onCancelBranch: () => void;
}

const CheckpointRow: React.FC<CheckpointRowProps> = ({
  checkpoint,
  childBranchCount,
  isBranchFormOpen,
  branchNameValue,
  isBusy,
  onOpenBranchForm,
  onBranchNameChange,
  onConfirmBranch,
  onCancelBranch,
}) => (
  <div
    data-testid={`checkpoint-row-${checkpoint.checkpoint_id}`}
    className="rounded border border-slate-800/80 bg-slate-950/60 px-2.5 py-1.5 text-[11px]"
  >
    <div className="flex items-center justify-between gap-2">
      <div className="flex items-center gap-1.5 min-w-0">
        <span
          className={`px-1.5 py-0.5 rounded border text-[9px] font-mono font-bold uppercase shrink-0 ${
            CHECKPOINT_TYPE_CLASSES[checkpoint.checkpoint_type] ?? CHECKPOINT_TYPE_CLASSES.AUTO
          }`}
        >
          {checkpoint.checkpoint_type}
        </span>
        <span className="font-mono text-slate-200 truncate">
          {checkpoint.checkpoint_name}
        </span>
        <span className="font-mono text-slate-400 shrink-0">
          {formatTimelineTime(checkpoint.sim_time)}
        </span>
        {childBranchCount > 0 && (
          <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-sky-950/70 border border-sky-700/50 text-sky-300 text-[10px] font-mono shrink-0">
            <GitBranch className="w-2.5 h-2.5" />
            <span>{formatCountLabel(childBranchCount, 'branch', 'branches')}</span>
          </span>
        )}
      </div>

      {!isBranchFormOpen && (
        <button
          type="button"
          disabled={isBusy}
          onClick={onOpenBranchForm}
          data-testid={`branch-checkpoint-btn-${checkpoint.checkpoint_id}`}
          title="Branch from this checkpoint"
          className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-sky-600/20 hover:bg-sky-600/35 border border-sky-500/40 text-sky-300 text-[10px] font-semibold disabled:opacity-50 shrink-0 transition"
        >
          <GitBranch className="w-3 h-3" />
          <span>Branch</span>
        </button>
      )}
    </div>

    {isBranchFormOpen && (
      <form
        data-testid={`branch-checkpoint-form-${checkpoint.checkpoint_id}`}
        onSubmit={onConfirmBranch}
        className="mt-1.5 pt-1.5 border-t border-slate-800 flex flex-wrap items-center gap-1.5"
      >
        <input
          type="text"
          value={branchNameValue}
          onChange={(e) => onBranchNameChange(e.target.value)}
          data-testid={`branch-name-input-${checkpoint.checkpoint_id}`}
          aria-label={`Branch name for ${checkpoint.checkpoint_name}`}
          placeholder="Branch name (optional)..."
          className="flex-1 min-w-[9rem] bg-slate-900 border border-slate-700 rounded px-2 py-1 text-[11px] font-mono text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-1 focus:ring-sky-500"
        />
        <button
          type="submit"
          disabled={isBusy}
          data-testid={`confirm-branch-checkpoint-btn-${checkpoint.checkpoint_id}`}
          className="inline-flex items-center gap-1 px-2 py-1 rounded bg-sky-600 hover:bg-sky-500 disabled:opacity-50 text-white text-[10px] font-semibold transition"
        >
          <Check className="w-3 h-3" />
          <span>Confirm Branch</span>
        </button>
        <button
          type="button"
          onClick={onCancelBranch}
          data-testid={`cancel-branch-checkpoint-btn-${checkpoint.checkpoint_id}`}
          className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-[10px] transition"
        >
          <X className="w-3 h-3" />
          <span>Cancel</span>
        </button>
      </form>
    )}
  </div>
);

interface StateTreeRowProps {
  node: FlattenedStateNode;
  isStateActive: boolean;
  isExpanded: boolean;
  childBranchCountByCheckpoint: Map<string, number>;
  branchingCheckpointId: string | null;
  branchNameInput: string;
  isBusy: boolean;
  onSelectState: (stateId: string) => void;
  onToggleCheckpoints: (stateId: string, isCurrentlyExpanded: boolean) => void;
  onOpenBranchForm: (checkpointId: string) => void;
  onBranchNameChange: (value: string) => void;
  onConfirmBranch: (e: React.FormEvent, checkpointId: string) => void;
  onCancelBranch: () => void;
}

const StateTreeRow: React.FC<StateTreeRowProps> = ({
  node,
  isStateActive,
  isExpanded,
  childBranchCountByCheckpoint,
  branchingCheckpointId,
  branchNameInput,
  isBusy,
  onSelectState,
  onToggleCheckpoints,
  onOpenBranchForm,
  onBranchNameChange,
  onConfirmBranch,
  onCancelBranch,
}) => {
  const { state, depth, parentState, parentCheckpoint } = node;
  const sortedCheckpoints = useMemo(
    () => [...(state.checkpoints ?? [])].sort(compareCheckpointsChronologically),
    [state.checkpoints],
  );

  const isBranched = state.parent_state_id != null;
  const parentStateLabel = parentState?.state_name || state.parent_state_id?.slice(0, 8);
  const parentCheckpointLabel = parentCheckpoint?.checkpoint_name;
  const lineageText = isBranched
    ? `Branch <- ${parentStateLabel}${parentCheckpointLabel ? ` @ ${parentCheckpointLabel}` : ''}`
    : 'Root';

  return (
    <div
      data-testid={`state-row-${state.state_id}`}
      style={{ paddingLeft: `${depth * 14}px` }}
      className="px-2.5 py-1"
    >
      <div
        className={`rounded-md border transition ${
          isStateActive
            ? 'bg-sky-950/35 border-sky-500/60 shadow-sm'
            : 'bg-slate-900/70 border-slate-800 hover:border-slate-700'
        }`}
      >
        <div className="flex items-center justify-between gap-2 px-2 py-1.5">
          <button
            type="button"
            disabled={isBusy}
            onClick={() => onSelectState(state.state_id)}
            data-testid={`select-state-btn-${state.state_id}`}
            title={state.state_name || state.state_id}
            className="flex-1 min-w-0 text-left flex flex-col gap-1 disabled:opacity-60"
          >
            <div className="flex flex-wrap items-center gap-1.5">
              {isStateActive && (
                <span className="h-2 w-2 rounded-full bg-sky-400 shrink-0" />
              )}
              <span className="font-mono text-xs font-semibold text-slate-100 truncate">
                {state.state_name || state.state_id.slice(0, 8)}
              </span>
              <span
                className={`text-[9px] font-mono px-1.5 py-0.5 rounded border uppercase font-bold ${
                  RUN_STATUS_BADGE_CLASSES[state.status] ?? RUN_STATUS_BADGE_CLASSES.INITIALIZED
                }`}
              >
                {state.status}
              </span>
              <span className="text-[11px] font-mono text-sky-300">
                {formatTimelineTime(state.sim_time)}
              </span>
              {state.master_seed != null && (
                <span className="text-[10px] font-mono text-slate-400">
                  seed: {state.master_seed}
                </span>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              <span
                data-testid={`state-lineage-badge-${state.state_id}`}
                className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border text-[10px] font-mono ${
                  isBranched
                    ? 'bg-sky-950/70 border-sky-700/50 text-sky-300'
                    : 'bg-slate-800/80 border-slate-700 text-slate-300'
                }`}
              >
                {isBranched && <GitBranch className="w-2.5 h-2.5 shrink-0" />}
                <span>{lineageText}</span>
              </span>
            </div>
          </button>

          {sortedCheckpoints.length > 0 && (
            <button
              type="button"
              onClick={() => onToggleCheckpoints(state.state_id, isExpanded)}
              data-testid={`toggle-checkpoints-btn-${state.state_id}`}
              aria-expanded={isExpanded}
              title={isExpanded ? 'Hide checkpoints' : 'Show checkpoints'}
              className="inline-flex items-center gap-1 px-1.5 py-1 rounded border border-slate-700/80 bg-slate-950/70 hover:bg-slate-800 text-slate-300 text-[10px] font-mono shrink-0 transition"
            >
              {isExpanded ? (
                <ChevronDown className="w-3 h-3" />
              ) : (
                <ChevronRight className="w-3 h-3" />
              )}
              <span>{sortedCheckpoints.length}</span>
            </button>
          )}
        </div>

        {isExpanded && sortedCheckpoints.length > 0 && (
          <div className="px-2 pb-2 pt-1 border-t border-slate-800/70 space-y-1">
            {sortedCheckpoints.map((checkpoint) => (
              <CheckpointRow
                key={checkpoint.checkpoint_id}
                checkpoint={checkpoint}
                childBranchCount={
                  childBranchCountByCheckpoint.get(checkpoint.checkpoint_id) ?? 0
                }
                isBranchFormOpen={branchingCheckpointId === checkpoint.checkpoint_id}
                branchNameValue={branchNameInput}
                isBusy={isBusy}
                onOpenBranchForm={() => onOpenBranchForm(checkpoint.checkpoint_id)}
                onBranchNameChange={onBranchNameChange}
                onConfirmBranch={(e) => onConfirmBranch(e, checkpoint.checkpoint_id)}
                onCancelBranch={onCancelBranch}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  );
};

export const ProfileStateSelector: React.FC = () => {
  const {
    profiles,
    activeProfileId,
    activeStateId,
    snapshot,
    isBranchingState,
    loadProfile,
    createNewSavestate,
    branchFromCheckpoint,
    fetchProfiles,
  } = useSimStore();

  const containerRef = useRef<HTMLDivElement>(null);
  const [isOpen, setIsOpen] = useState(false);
  const [newSavestateProfile, setNewSavestateProfile] = useState<string | null>(null);
  const [newStateNameInput, setNewStateNameInput] = useState('');
  const [newSeedInput, setNewSeedInput] = useState('');
  const [seedError, setSeedError] = useState<string | null>(null);
  const [expandedStates, setExpandedStates] = useState<Record<string, boolean>>({});
  const [branchingCheckpointId, setBranchingCheckpointId] = useState<string | null>(null);
  const [branchNameInput, setBranchNameInput] = useState('');
  const [isSubmittingAction, setIsSubmittingAction] = useState(false);

  const currentProfileName =
    snapshot?.profile_name || activeProfileId || 'default_warehouse';
  const currentStateId = activeStateId || snapshot?.state_id || null;

  const activeProfile = profiles.find((p) => p.profile_name === currentProfileName);
  const targetActiveStateId = currentStateId ?? activeProfile?.active_state_id ?? null;
  const activeState = targetActiveStateId
    ? activeProfile?.saved_states.find((s) => s.state_id === targetActiveStateId)
    : undefined;

  const activeStateLabel =
    activeState?.state_name || snapshot?.state_name || 'Genesis';
  const activeSimTime = activeState?.sim_time ?? snapshot?.sim_time ?? 0;
  const isActiveBranched = activeState?.parent_state_id != null;
  const isBusy = Boolean(isBranchingState || isSubmittingAction);

  const displayedProfiles: ProfileWithStatesDTO[] = useMemo(() => {
    if (profiles.length > 0) return profiles;
    return [
      {
        profile_name: currentProfileName,
        active_state_id: currentStateId,
        saved_states: [],
      },
    ];
  }, [profiles, currentProfileName, currentStateId]);

  const clearInlineForms = () => {
    setNewSavestateProfile(null);
    setNewStateNameInput('');
    setNewSeedInput('');
    setSeedError(null);
    setBranchingCheckpointId(null);
    setBranchNameInput('');
  };

  useEffect(() => {
    if (!isOpen) return;

    const handleMouseDown = (event: MouseEvent) => {
      if (
        containerRef.current &&
        !containerRef.current.contains(event.target as Node)
      ) {
        setIsOpen(false);
        clearInlineForms();
      }
    };

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setIsOpen(false);
        clearInlineForms();
      }
    };

    document.addEventListener('mousedown', handleMouseDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handleMouseDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [isOpen]);

  const handleTogglePopover = () => {
    if (isOpen) {
      setIsOpen(false);
      clearInlineForms();
      return;
    }
    clearInlineForms();
    setIsOpen(true);
    void Promise.resolve(fetchProfiles?.()).catch(() => undefined);
  };

  const handleOpenNewSavestateForm = (profileName: string) => {
    setBranchingCheckpointId(null);
    setBranchNameInput('');
    setNewSavestateProfile(profileName);
    setNewStateNameInput('');
    setNewSeedInput('');
    setSeedError(null);
  };

  const handleCreateNewSavestate = async (
    e: React.FormEvent,
    profileName: string,
  ) => {
    e.preventDefault();
    const trimmedSeed = newSeedInput.trim();
    let parsedSeed: number | undefined;
    if (trimmedSeed !== '') {
      const candidate = Number(trimmedSeed);
      if (!Number.isFinite(candidate) || !Number.isInteger(candidate)) {
        setSeedError('Seed must be an integer.');
        return;
      }
      parsedSeed = candidate;
    }

    setSeedError(null);
    setIsSubmittingAction(true);
    try {
      await createNewSavestate(profileName, {
        newStateName: newStateNameInput.trim() || undefined,
        masterSeed: parsedSeed,
      });
      clearInlineForms();
      setIsOpen(false);
    } catch {
      // Store sets lastError
    } finally {
      setIsSubmittingAction(false);
    }
  };

  const handleSelectState = async (profileName: string, stateId: string) => {
    setIsSubmittingAction(true);
    try {
      await loadProfile(profileName, stateId);
      clearInlineForms();
      setIsOpen(false);
    } catch {
      // Store sets lastError
    } finally {
      setIsSubmittingAction(false);
    }
  };

  const handleConfirmBranch = async (
    e: React.FormEvent,
    profileName: string,
    checkpointId: string,
  ) => {
    e.preventDefault();
    const trimmedName = branchNameInput.trim() || undefined;
    setIsSubmittingAction(true);
    try {
      if (profileName === currentProfileName && activeProfileId) {
        await branchFromCheckpoint(checkpointId, { newStateName: trimmedName });
      } else {
        await loadProfile(profileName, {
          checkpointId,
          newStateName: trimmedName,
        });
      }
      clearInlineForms();
      setIsOpen(false);
    } catch {
      // Store sets lastError
    } finally {
      setIsSubmittingAction(false);
    }
  };

  return (
    <div ref={containerRef} className="relative">
      <button
        id="profile-select"
        type="button"
        aria-label="Profile and State Selector"
        aria-expanded={isOpen}
        data-testid="profile-selector-trigger"
        onClick={handleTogglePopover}
        className="inline-flex items-center gap-2 bg-slate-950 hover:bg-slate-900 border border-slate-700 hover:border-slate-600 text-slate-200 text-xs rounded px-2.5 py-1.5 focus:outline-none focus:ring-1 focus:ring-sky-500 font-mono transition"
      >
        <Layers className="w-3.5 h-3.5 text-sky-400 shrink-0" />
        <span className="font-semibold text-slate-100">{currentProfileName}</span>
        <span className="text-slate-500">/</span>
        <span className="text-slate-300 max-w-[11rem] truncate">
          {activeStateLabel}
        </span>
        <span className="text-sky-300">{formatTimelineTime(activeSimTime)}</span>
        {isActiveBranched && (
          <span
            data-testid="active-branch-badge"
            className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-sky-950/80 border border-sky-600/50 text-sky-300 text-[10px] font-semibold"
          >
            <GitBranch className="w-2.5 h-2.5" />
            <span>Branched</span>
          </span>
        )}
        <ChevronDown
          className={`w-3.5 h-3.5 text-slate-400 transition-transform ${
            isOpen ? 'rotate-180' : ''
          }`}
        />
      </button>

      {isOpen && (
        <div
          data-testid="profile-selector-popover"
          className="absolute left-0 top-full mt-1.5 z-40 w-[34rem] max-w-[92vw] max-h-[75vh] overflow-y-auto bg-slate-900 border border-slate-700 rounded-lg shadow-2xl divide-y divide-slate-800"
        >
          {displayedProfiles.map((profile) => {
            const { nodes, childBranchCountByCheckpoint } = flattenProfileStateTree(
              profile.saved_states ?? [],
            );
            const stateCount = profile.saved_states?.length ?? 0;

            return (
              <section
                key={profile.profile_name}
                data-testid={`profile-group-${profile.profile_name}`}
                className="bg-slate-900"
              >
                <div className="flex items-center justify-between gap-2 px-3 py-2 bg-slate-950/60 border-b border-slate-800/80">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="font-mono text-xs font-bold text-slate-100 truncate">
                      {profile.profile_name}
                    </span>
                    <span className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-[10px] font-mono text-slate-300 shrink-0">
                      {formatCountLabel(stateCount, 'state', 'states')}
                    </span>
                  </div>

                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => handleOpenNewSavestateForm(profile.profile_name)}
                    data-testid={`new-savestate-btn-${profile.profile_name}`}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded bg-emerald-600/20 hover:bg-emerald-600/35 border border-emerald-500/40 text-emerald-300 text-[11px] font-mono font-semibold disabled:opacity-50 shrink-0 transition"
                  >
                    <Sparkles className="w-3 h-3" />
                    <span>+ New Savestate (t=0)</span>
                  </button>
                </div>

                {newSavestateProfile === profile.profile_name && (
                  <NewSavestateForm
                    profileName={profile.profile_name}
                    nameValue={newStateNameInput}
                    seedValue={newSeedInput}
                    seedError={seedError}
                    isSubmitting={isBusy}
                    onNameChange={setNewStateNameInput}
                    onSeedChange={(val) => {
                      setNewSeedInput(val);
                      if (seedError) setSeedError(null);
                    }}
                    onSubmit={(e) =>
                      void handleCreateNewSavestate(e, profile.profile_name)
                    }
                    onCancel={clearInlineForms}
                  />
                )}

                {nodes.length === 0 ? (
                  <p className="px-3 py-2 text-[11px] font-mono text-slate-500">
                    No saved states yet.
                  </p>
                ) : (
                  <div className="py-1">
                    {nodes.map((node) => {
                      const stateId = node.state.state_id;
                      const isStateActive =
                        stateId === currentStateId ||
                        (currentStateId === null && stateId === profile.active_state_id);
                      const isExpanded = expandedStates[stateId] ?? isStateActive;

                      return (
                        <StateTreeRow
                          key={stateId}
                          node={node}
                          isStateActive={isStateActive}
                          isExpanded={isExpanded}
                          childBranchCountByCheckpoint={childBranchCountByCheckpoint}
                          branchingCheckpointId={branchingCheckpointId}
                          branchNameInput={branchNameInput}
                          isBusy={isBusy}
                          onSelectState={(id) =>
                            void handleSelectState(profile.profile_name, id)
                          }
                          onToggleCheckpoints={(id, currentlyExpanded) =>
                            setExpandedStates((prev) => ({
                              ...prev,
                              [id]: !currentlyExpanded,
                            }))
                          }
                          onOpenBranchForm={(checkpointId) => {
                            setNewSavestateProfile(null);
                            setBranchingCheckpointId(checkpointId);
                            setBranchNameInput('');
                          }}
                          onBranchNameChange={setBranchNameInput}
                          onConfirmBranch={(e, checkpointId) =>
                            void handleConfirmBranch(
                              e,
                              profile.profile_name,
                              checkpointId,
                            )
                          }
                          onCancelBranch={() => {
                            setBranchingCheckpointId(null);
                            setBranchNameInput('');
                          }}
                        />
                      );
                    })}
                  </div>
                )}
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
};

export default ProfileStateSelector;
