/**
 * Unified Zustand Simulation Store.
 *
 * Coordinates live state streaming (~30 Hz), historical replay scrubbing,
 * interactive entity inspections, and simulation lifecycle controls.
 */

import { create } from 'zustand';
import { api } from '../services/api';
import { SimWebSocketClient } from '../services/websocket';
import type {
  AvailableCatalogItem,
  BranchStateResponse,
  CatalogSearchResponse,
  CheckpointSummaryDTO,
  EntityInspectorDetail,
  EntityType,
  GenerateOrdersRequest,
  GenerateOrdersResponse,
  LoadProfileRequest,
  OrderModalTab,
  OrderTimelineResponse,
  PIOConfigResponse,
  ProfileWithStatesDTO,
  RepackingExportOptions,
  RepackingExportResult,
  SimMode,
  SimulationStatisticsResponse,
  TimelineResponse,
  UpdatePIOConfigRequest,
  WarehouseSnapshotPayload,
  ZoneDetailQueryOptions,
  ZoneDetailResponse,
} from '../types/warehouse';

export interface SimState {
  profiles: ProfileWithStatesDTO[];
  activeProfileId: string | null;
  activeStateId: string | null;
  snapshot: WarehouseSnapshotPayload | null;
  checkpoints: CheckpointSummaryDTO[];
  isConnected: boolean;
  isReconnecting: boolean;
  reconnectAttempt: number;
  lastError: string | null;
  mode: SimMode;
  speedMultiplier: number;
  selectedEntityId: string | null;
  selectedEntityType: EntityType | null;
  selectedEntityDetail: EntityInspectorDetail | null;
  isLoadingEntityDetail: boolean;
  zoneDetail: ZoneDetailResponse | null;
  isLoadingZoneDetail: boolean;
  orderTimeline: OrderTimelineResponse | null;
  isLoadingOrderTimeline: boolean;
  statistics: SimulationStatisticsResponse | null;
  isLoadingStatistics: boolean;
  ordersConfig: PIOConfigResponse | null;
  catalogTotalCount: number;
  catalogIsTruncated: boolean;
  knownCatalogItems: Record<string, AvailableCatalogItem>;
  isLoadingOrdersConfig: boolean;
  isUpdatingOrdersConfig: boolean;
  isOrderModalOpen: boolean;
  orderModalTab: OrderModalTab;
  isExportModalOpen: boolean;
  isExportingYaml: boolean;
  isSavingState: boolean;
  isBranchingState: boolean;
  isReplayTimelineOpen: boolean;
  replaySimTime: number | null;
  timelineData: TimelineResponse | null;
  isReplayPlaying: boolean;
  replaySpeed: number;
  dataRevision: number;
}

export interface LoadProfileOptions {
  stateId?: string;
  checkpointId?: string;
  createNew?: boolean;
  newStateName?: string;
  masterSeed?: number;
}

export interface SimActions {
  fetchProfiles: () => Promise<void>;
  loadProfile: (
    profileName: string,
    optionsOrStateId?: string | LoadProfileOptions,
  ) => Promise<void>;
  createNewSavestate: (
    profileName: string,
    options?: { newStateName?: string; masterSeed?: number },
  ) => Promise<WarehouseSnapshotPayload>;
  fetchCheckpoints: (
    stateId?: string,
    options?: { silent?: boolean },
  ) => Promise<CheckpointSummaryDTO[]>;
  setReplayTimelineOpen: (open: boolean) => void;
  toggleReplayTimeline: () => void;
  connectWebSocket: (profileId: string, stateId?: string) => void;
  disconnectWebSocket: () => void;
  play: () => Promise<void>;
  pause: () => Promise<void>;
  step: (stepSeconds?: number) => Promise<void>;
  setSpeed: (speed: number) => Promise<void>;
  saveState: (checkpointName: string) => Promise<void>;
  createCheckpoint: (options?: {
    checkpointName?: string;
    targetSimTime?: number;
    stateId?: string;
  }) => Promise<CheckpointSummaryDTO>;
  branchFromCheckpoint: (
    checkpointId: string,
    options?: { newStateName?: string; activate?: boolean },
  ) => Promise<BranchStateResponse>;
  branchAtTime: (
    targetSimTime: number,
    options?: {
      newStateName?: string;
      checkpointName?: string;
      stateId?: string;
      activate?: boolean;
    },
  ) => Promise<BranchStateResponse>;
  generateOrders: (req: GenerateOrdersRequest) => Promise<GenerateOrdersResponse>;
  setMode: (mode: SimMode) => Promise<void>;
  setReplaySpeed: (speed: number) => void;
  setReplayPlaying: (playing: boolean) => void;
  rewindToTime: (targetSimTime: number) => Promise<void>;
  scrubToTime: (simTime: number) => Promise<void>;
  selectEntity: (entityId: string, entityType: EntityType) => Promise<void>;
  clearSelectedEntity: () => void;
  setOrderModalOpen: (open: boolean, tab?: OrderModalTab) => void;
  setExportModalOpen: (open: boolean) => void;
  exportRepackingYaml: (
    options?: RepackingExportOptions,
  ) => Promise<RepackingExportResult>;
  fetchOrdersConfig: () => Promise<PIOConfigResponse | null>;
  searchCatalog: (options?: {
    q?: string;
    abcClass?: 'A' | 'B' | 'C';
    limit?: number;
    offset?: number;
  }) => Promise<CatalogSearchResponse | null>;
  updateOrdersConfig: (req: UpdatePIOConfigRequest) => Promise<PIOConfigResponse>;
  fetchTimeline: (maxPoints?: number, includePerItem?: boolean) => Promise<void>;
  fetchZoneDetail: (
    zoneId: string,
    simTimeOrQuery?: number | Omit<ZoneDetailQueryOptions, 'stateId'>,
    extraQuery?: Omit<ZoneDetailQueryOptions, 'stateId' | 'simTime'>,
  ) => Promise<void>;
  fetchOrderTimeline: (filters?: {
    status?: string;
    stage?: string;
    limit?: number;
    offset?: number;
  }) => Promise<void>;
  fetchStatistics: (options?: {
    simTime?: number;
    maxPoints?: number;
    skus?: string[];
    topN?: number;
  }) => Promise<SimulationStatisticsResponse | null>;
  reset: () => void;
  getWsClient: () => SimWebSocketClient | null;
}

export type SimStore = SimState & SimActions;

const initialState: SimState = {
  profiles: [],
  activeProfileId: null,
  activeStateId: null,
  snapshot: null,
  checkpoints: [],
  isConnected: false,
  isReconnecting: false,
  reconnectAttempt: 0,
  lastError: null,
  mode: 'LIVE',
  speedMultiplier: 1.0,
  selectedEntityId: null,
  selectedEntityType: null,
  selectedEntityDetail: null,
  isLoadingEntityDetail: false,
  zoneDetail: null,
  isLoadingZoneDetail: false,
  orderTimeline: null,
  isLoadingOrderTimeline: false,
  statistics: null,
  isLoadingStatistics: false,
  ordersConfig: null,
  catalogTotalCount: 0,
  catalogIsTruncated: false,
  knownCatalogItems: {},
  isLoadingOrdersConfig: false,
  isUpdatingOrdersConfig: false,
  isOrderModalOpen: false,
  orderModalTab: 'manual',
  isExportModalOpen: false,
  isExportingYaml: false,
  isSavingState: false,
  isBranchingState: false,
  isReplayTimelineOpen: false,
  replaySimTime: null,
  timelineData: null,
  isReplayPlaying: false,
  replaySpeed: 1.0,
  dataRevision: 0,
};

let activeWsClient: SimWebSocketClient | null = null;
let storeResetSeq = 0;
let ordersConfigResetSeq = 0;
let ordersConfigFetchSeq = 0;
let statisticsFetchSeq = 0;

function mergeKnownCatalogItems(
  existing: Record<string, AvailableCatalogItem>,
  items: AvailableCatalogItem[] | undefined,
): Record<string, AvailableCatalogItem> {
  if (!items || items.length === 0) {
    return existing;
  }
  const next = { ...existing };
  for (const item of items) {
    next[item.item_number] = item;
  }
  return next;
}

function createStateSwitchPatch(state: SimState, snapshot: WarehouseSnapshotPayload) {
  return {
    snapshot,
    activeStateId: snapshot.state_id,
    mode: snapshot.mode,
    speedMultiplier: snapshot.speed_multiplier,
    replaySimTime: null,
    isReplayPlaying: false,
    timelineData: null,
    checkpoints: [],
    selectedEntityId: null,
    selectedEntityType: null,
    selectedEntityDetail: null,
    isLoadingEntityDetail: false,
    zoneDetail: null,
    isLoadingZoneDetail: false,
    orderTimeline: null,
    isLoadingOrderTimeline: false,
    statistics: null,
    isLoadingStatistics: false,
    ordersConfig: null,
    catalogTotalCount: 0,
    catalogIsTruncated: false,
    knownCatalogItems: {},
    isLoadingOrdersConfig: false,
    isUpdatingOrdersConfig: false,
    dataRevision: state.dataRevision + 1,
  };
}

export const useSimStore = create<SimStore>((set, get) => {
  const refreshProfilesSilently = async () => {
    const resetSeq = storeResetSeq;
    try {
      const profiles = await api.getProfiles();
      if (resetSeq === storeResetSeq && Array.isArray(profiles)) {
        set({ profiles });
      }
    } catch {
      // Ignore background profile sync failures so unmocked test suites stay deterministic
    }
  };

  const applyActivatedSnapshot = (
    snapshot: WarehouseSnapshotPayload,
    fallbackProfileId?: string,
  ) => {
    ordersConfigResetSeq += 1;
    ordersConfigFetchSeq += 1;
    statisticsFetchSeq += 1;
    const resolvedProfileId =
      snapshot.profile_name || fallbackProfileId || get().activeProfileId || '';

    set((state) => ({
      ...createStateSwitchPatch(state, snapshot),
      activeProfileId: resolvedProfileId,
      lastError: null,
    }));

    get().connectWebSocket(resolvedProfileId, snapshot.state_id);
    void get().fetchTimeline();
    void get().fetchOrdersConfig();
    void get().fetchCheckpoints(snapshot.state_id, { silent: true });
  };

  const executeBranch = async (
    activeProfileId: string,
    activate: boolean,
    runBranch: (shouldActivate: boolean) => Promise<BranchStateResponse>,
  ): Promise<BranchStateResponse> => {
    set({ isBranchingState: true, lastError: null });
    try {
      const res = await runBranch(activate);
      if (activate) {
        applyActivatedSnapshot(res.snapshot, activeProfileId);
      }
      await refreshProfilesSilently();
      set({ isBranchingState: false });
      return res;
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      set({ isBranchingState: false, lastError: message });
      throw err;
    }
  };

  return {
    ...initialState,

    getWsClient: () => activeWsClient,

    reset: () => {
      if (activeWsClient) {
        activeWsClient.disconnect();
        activeWsClient = null;
      }
      storeResetSeq += 1;
      ordersConfigResetSeq += 1;
      ordersConfigFetchSeq += 1;
      statisticsFetchSeq += 1;
      set({ ...initialState });
    },

    fetchProfiles: async () => {
      try {
        const profiles = await api.getProfiles();
        set({ profiles, lastError: null });
      } catch (err) {
        const message = err instanceof Error ? err.message : String(err);
        set({ lastError: message });
        throw err;
      }
    },

    loadProfile: async (
      profileName: string,
      optionsOrStateId?: string | LoadProfileOptions,
    ) => {
      try {
        const isOptions =
          typeof optionsOrStateId === 'object' && optionsOrStateId !== null;
        const req: LoadProfileRequest = isOptions
          ? {
              profile_name: profileName,
              ...(optionsOrStateId.stateId !== undefined
                ? { state_id: optionsOrStateId.stateId }
                : {}),
              ...(optionsOrStateId.checkpointId !== undefined
                ? { checkpoint_id: optionsOrStateId.checkpointId }
                : {}),
              ...(optionsOrStateId.createNew !== undefined
                ? { create_new: optionsOrStateId.createNew }
                : {}),
              ...(optionsOrStateId.newStateName
                ? { new_state_name: optionsOrStateId.newStateName }
                : {}),
              ...(optionsOrStateId.masterSeed !== undefined
                ? { master_seed: optionsOrStateId.masterSeed }
                : {}),
            }
          : {
              profile_name: profileName,
              state_id: optionsOrStateId,
            };

        const snapshot = await api.loadProfile(req);
        applyActivatedSnapshot(snapshot, profileName);

        if (
          isOptions &&
          (optionsOrStateId.createNew || optionsOrStateId.checkpointId)
        ) {
          await refreshProfilesSilently();
        } else {
          void refreshProfilesSilently();
        }
      } catch (err) {
        const message = err instanceof Error ? err.message : String(err);
        set({ lastError: message });
        throw err;
      }
    },

    createNewSavestate: async (
      profileName: string,
      options?: { newStateName?: string; masterSeed?: number },
    ) => {
      try {
        const snapshot = await api.loadProfile({
          profile_name: profileName,
          create_new: true,
          ...(options?.newStateName ? { new_state_name: options.newStateName } : {}),
          ...(options?.masterSeed !== undefined
            ? { master_seed: options.masterSeed }
            : {}),
        });
        applyActivatedSnapshot(snapshot, profileName);
        await refreshProfilesSilently();
        return snapshot;
      } catch (err) {
        const message = err instanceof Error ? err.message : String(err);
        set({ lastError: message });
        throw err;
      }
    },

    fetchCheckpoints: async (
      stateId?: string,
      options?: { silent?: boolean },
    ) => {
      const { activeProfileId, activeStateId } = get();
      if (!activeProfileId) {
        return [];
      }

      const resetSeq = ordersConfigResetSeq;
      try {
        const checkpoints = await api.listCheckpoints(
          activeProfileId,
          stateId ?? activeStateId ?? undefined,
        );
        const current = get();
        if (
          resetSeq === ordersConfigResetSeq &&
          current.activeProfileId === activeProfileId &&
          current.activeStateId === activeStateId
        ) {
          set({
            checkpoints,
            ...(options?.silent ? {} : { lastError: null }),
          });
        }
        return checkpoints;
      } catch (err) {
        const message = err instanceof Error ? err.message : String(err);
        if (!options?.silent) {
          const current = get();
          if (
            resetSeq === ordersConfigResetSeq &&
            current.activeProfileId === activeProfileId &&
            current.activeStateId === activeStateId
          ) {
            set({ lastError: message });
          }
        }
        return [];
      }
    },

    setReplayTimelineOpen: (open: boolean) => {
      set({ isReplayTimelineOpen: open });
    },

    toggleReplayTimeline: () => {
      set((state) => ({ isReplayTimelineOpen: !state.isReplayTimelineOpen }));
    },

    connectWebSocket: (profileId: string, stateId?: string) => {
      if (activeWsClient) {
        activeWsClient.disconnect();
        activeWsClient = null;
      }

      set({
        isConnected: false,
        isReconnecting: false,
        reconnectAttempt: 0,
        lastError: null,
      });

      activeWsClient = new SimWebSocketClient(profileId, stateId, {
        onSnapshot: (snapshot: WarehouseSnapshotPayload) => {
          const prev = get();
          const stateChanged = Boolean(
            snapshot.state_id &&
              prev.activeStateId &&
              snapshot.state_id !== prev.activeStateId,
          );
          const exitedReplay = snapshot.mode === 'LIVE' && prev.mode === 'REPLAY';

          if (stateChanged) {
            ordersConfigResetSeq += 1;
            ordersConfigFetchSeq += 1;
            statisticsFetchSeq += 1;
            set((state) => ({
              ...createStateSwitchPatch(state, snapshot),
              isConnected: true,
              isReconnecting: false,
              reconnectAttempt: 0,
            }));
            void get().fetchTimeline();
            void get().fetchOrdersConfig();
            void get().fetchCheckpoints(snapshot.state_id, { silent: true });
            void refreshProfilesSilently();
          } else if (exitedReplay) {
            set({
              snapshot,
              mode: 'LIVE',
              replaySimTime: null,
              isReplayPlaying: false,
              speedMultiplier: snapshot.speed_multiplier,
              isConnected: true,
              isReconnecting: false,
              reconnectAttempt: 0,
            });
          } else {
            set({
              snapshot,
              isConnected: true,
              isReconnecting: false,
              reconnectAttempt: 0,
              mode: snapshot.mode,
              speedMultiplier: snapshot.speed_multiplier,
            });
          }
        },
        onError: (error) => {
          set({ lastError: error.message });
        },
        onOpen: () => {
          set({
            isConnected: true,
            isReconnecting: false,
            reconnectAttempt: 0,
          });
        },
        onClose: () => {
          // Keep existing snapshot rendered during disconnect/reconnect
          set({ isConnected: false });
        },
        onReconnecting: (attempt: number) => {
          // Keep existing snapshot; mark reconnecting for UI warning banner
          set({
            isConnected: false,
            isReconnecting: true,
            reconnectAttempt: attempt,
          });
        },
      });
    },

  disconnectWebSocket: () => {
    if (activeWsClient) {
      activeWsClient.disconnect();
      activeWsClient = null;
    }
    set({ isConnected: false, isReconnecting: false });
  },

  play: async () => {
    const { activeProfileId, snapshot } = get();
    if (!activeProfileId) return;

    const action = snapshot?.run_status === 'INITIALIZED' ? 'start' : 'resume';
    if (activeWsClient?.isConnected()) {
      activeWsClient.send({ action });
    } else {
      const updated = await api.controlSimulation(activeProfileId, { action });
      set({
        snapshot: updated,
        speedMultiplier: updated.speed_multiplier,
        mode: updated.mode,
      });
    }
  },

  pause: async () => {
    const { activeProfileId } = get();
    if (!activeProfileId) return;

    if (activeWsClient?.isConnected()) {
      activeWsClient.send({ action: 'pause' });
    } else {
      const updated = await api.controlSimulation(activeProfileId, { action: 'pause' });
      set({
        snapshot: updated,
        speedMultiplier: updated.speed_multiplier,
        mode: updated.mode,
      });
    }
  },

  step: async (stepSeconds?: number) => {
    const { activeProfileId } = get();
    if (!activeProfileId) return;

    const seconds = stepSeconds ?? 10;
    if (activeWsClient?.isConnected()) {
      activeWsClient.send({ action: 'step', step_seconds: seconds });
    } else {
      const updated = await api.controlSimulation(activeProfileId, {
        action: 'step',
        step_seconds: seconds,
      });
      set({
        snapshot: updated,
        speedMultiplier: updated.speed_multiplier,
        mode: updated.mode,
      });
    }
  },

  setSpeed: async (speed: number) => {
    const { activeProfileId } = get();
    if (!activeProfileId) return;

    set({ speedMultiplier: speed });
    if (activeWsClient?.isConnected()) {
      activeWsClient.send({ action: 'set_speed', speed });
    } else {
      const updated = await api.controlSimulation(activeProfileId, {
        action: 'set_speed',
        speed,
      });
      set({ snapshot: updated, speedMultiplier: updated.speed_multiplier });
    }
  },

  saveState: async (checkpointName: string) => {
    const { activeProfileId } = get();
    if (!activeProfileId) return;

    set({ isSavingState: true, lastError: null });
    try {
      const updated = await api.controlSimulation(activeProfileId, {
        action: 'save_state',
        checkpoint_name: checkpointName,
      });
      set({ snapshot: updated, isSavingState: false });
      void get().fetchTimeline();
      void get().fetchCheckpoints(undefined, { silent: true });
      void refreshProfilesSilently();
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      set({ isSavingState: false, lastError: message });
      throw err;
    }
  },

  createCheckpoint: async (options?: {
    checkpointName?: string;
    targetSimTime?: number;
    stateId?: string;
  }) => {
    const { activeProfileId } = get();
    if (!activeProfileId) {
      throw new Error('Cannot create checkpoint: no active profile.');
    }

    set({ isSavingState: true, lastError: null });
    try {
      const preCallState = get();
      const resolvedTargetSimTime =
        options?.targetSimTime !== undefined
          ? options.targetSimTime
          : preCallState.mode === 'REPLAY' && preCallState.replaySimTime !== null
            ? preCallState.replaySimTime
            : undefined;

      const res = await api.createCheckpoint(activeProfileId, {
        ...(options?.checkpointName
          ? { checkpoint_name: options.checkpointName }
          : {}),
        ...(resolvedTargetSimTime !== undefined
          ? { target_sim_time: resolvedTargetSimTime }
          : {}),
        ...(options?.stateId ? { state_id: options.stateId } : {}),
      });

      const state = get();
      const shouldApplyLiveSnapshot =
        state.mode === 'LIVE' &&
        resolvedTargetSimTime === undefined &&
        (!options?.stateId || options.stateId === state.activeStateId);

      set({
        isSavingState: false,
        lastError: null,
        ...(shouldApplyLiveSnapshot ? { snapshot: res.snapshot } : {}),
      });

      void get().fetchTimeline();
      void get().fetchCheckpoints(undefined, { silent: true });
      await refreshProfilesSilently();
      return res.checkpoint;
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      set({ isSavingState: false, lastError: message });
      throw err;
    }
  },

  branchFromCheckpoint: async (
    checkpointId: string,
    options?: { newStateName?: string; activate?: boolean },
  ) => {
    const { activeProfileId } = get();
    if (!activeProfileId) {
      throw new Error('Cannot branch checkpoint: no active profile.');
    }

    const activate = options?.activate ?? true;
    return executeBranch(activeProfileId, activate, (shouldActivate) =>
      api.branchFromCheckpoint(activeProfileId, checkpointId, {
        ...(options?.newStateName ? { new_state_name: options.newStateName } : {}),
        activate: shouldActivate,
      }),
    );
  },

  branchAtTime: async (
    targetSimTime: number,
    options?: {
      newStateName?: string;
      checkpointName?: string;
      stateId?: string;
      activate?: boolean;
    },
  ) => {
    const { activeProfileId } = get();
    if (!activeProfileId) {
      throw new Error('Cannot branch at time: no active profile.');
    }

    const activate = options?.activate ?? true;
    return executeBranch(activeProfileId, activate, (shouldActivate) =>
      api.branchAtTime(activeProfileId, {
        target_sim_time: targetSimTime,
        ...(options?.newStateName ? { new_state_name: options.newStateName } : {}),
        ...(options?.checkpointName
          ? { checkpoint_name: options.checkpointName }
          : {}),
        ...(options?.stateId ? { state_id: options.stateId } : {}),
        activate: shouldActivate,
      }),
    );
  },

  generateOrders: async (req: GenerateOrdersRequest) => {
    const { activeProfileId } = get();
    if (!activeProfileId) {
      throw new Error('Cannot generate orders: no active profile.');
    }

    try {
      const res = await api.generateOrders(activeProfileId, req);
      set({
        snapshot: res.snapshot,
        dataRevision: get().dataRevision + 1,
        lastError: null,
      });
      void get().fetchTimeline();
      return res;
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      set({ lastError: message });
      throw err;
    }
  },

  setMode: async (mode: SimMode) => {
    if (mode === 'LIVE') {
      if (activeWsClient?.isConnected()) {
        activeWsClient.send({ action: 'live' });
      }
      const { activeProfileId } = get();
      if (activeProfileId) {
        try {
          const liveSnapshot = await api.getSimulationState(activeProfileId);
          set({
            snapshot: liveSnapshot,
            mode: 'LIVE',
            replaySimTime: null,
            lastError: null,
          });
        } catch (err) {
          const message = err instanceof Error ? err.message : String(err);
          set({ mode: 'LIVE', replaySimTime: null, lastError: message });
        }
      } else {
        set({ mode: 'LIVE', replaySimTime: null });
      }
    } else {
      const { snapshot, replaySimTime } = get();
      set({
        mode: 'REPLAY',
        replaySimTime: replaySimTime === null ? (snapshot?.sim_time ?? 0.0) : replaySimTime,
      });
    }
  },

  setReplaySpeed: (speed: number) => {
    set({ replaySpeed: speed });
  },

  setReplayPlaying: (playing: boolean) => {
    set({ isReplayPlaying: playing });
  },

  rewindToTime: async (targetSimTime: number) => {
    const { activeProfileId } = get();
    if (!activeProfileId) return;

    try {
      const updated = await api.controlSimulation(activeProfileId, {
        action: 'rewind',
        target_sim_time: targetSimTime,
      });
      ordersConfigResetSeq += 1;
      ordersConfigFetchSeq += 1;
      statisticsFetchSeq += 1;
      set({
        snapshot: updated,
        mode: 'LIVE',
        replaySimTime: null,
        selectedEntityId: null,
        selectedEntityType: null,
        selectedEntityDetail: null,
        isLoadingEntityDetail: false,
        statistics: null,
        isLoadingStatistics: false,
        ordersConfig: null,
        isLoadingOrdersConfig: false,
        dataRevision: get().dataRevision + 1,
        lastError: null,
      });
      if (activeWsClient?.isConnected()) {
        activeWsClient.send({ action: 'live' });
      }
      await get().fetchTimeline();
      void get().fetchOrdersConfig();
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      set({ lastError: message });
      throw err;
    }
  },

  scrubToTime: async (simTime: number) => {
    const { activeProfileId } = get();
    if (!activeProfileId) return;

    set({ mode: 'REPLAY', replaySimTime: simTime });
    if (activeWsClient?.isConnected()) {
      activeWsClient.send({ action: 'scrub', sim_time: simTime });
    } else {
      const scrubSnapshot = await api.getSimulationState(activeProfileId, simTime);
      set({ snapshot: scrubSnapshot, mode: 'REPLAY' });
    }
  },

  selectEntity: async (entityId: string, entityType: EntityType) => {
    const { activeProfileId, snapshot, mode, replaySimTime } = get();
    set({
      selectedEntityId: entityId,
      selectedEntityType: entityType,
      selectedEntityDetail: null,
      isLoadingEntityDetail: true,
      lastError: null,
    });

    if (!activeProfileId) {
      set({ isLoadingEntityDetail: false });
      return;
    }

    const targetSimTime =
      mode === 'REPLAY' && replaySimTime !== null
        ? replaySimTime
        : snapshot?.sim_time;

    try {
      const detail = await api.getEntityDetail(
        activeProfileId,
        entityId,
        targetSimTime,
      );
      if (get().selectedEntityId === entityId) {
        set({ selectedEntityDetail: detail, isLoadingEntityDetail: false });
      }
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      if (get().selectedEntityId === entityId) {
        set({ isLoadingEntityDetail: false, lastError: message });
      }
    }
  },

  clearSelectedEntity: () => {
    set({
      selectedEntityId: null,
      selectedEntityType: null,
      selectedEntityDetail: null,
      isLoadingEntityDetail: false,
    });
  },

  setOrderModalOpen: (open: boolean, tab?: OrderModalTab) => {
    set((state) => ({
      isOrderModalOpen: open,
      orderModalTab: open ? (tab ?? state.orderModalTab) : 'manual',
    }));
  },

  setExportModalOpen: (open: boolean) => {
    set({ isExportModalOpen: open });
  },

  exportRepackingYaml: async (options?: RepackingExportOptions) => {
    const { activeProfileId, activeStateId, snapshot, mode, replaySimTime } = get();
    if (!activeProfileId) {
      throw new Error('Cannot export repacking YAML: no active profile.');
    }

    const stateId = options?.stateId ?? (activeStateId || snapshot?.state_id || undefined);
    const simTime =
      options && 'simTime' in options
        ? options.simTime
        : mode === 'REPLAY' && replaySimTime !== null
          ? replaySimTime
          : undefined;

    set({ isExportingYaml: true, lastError: null });
    try {
      const res = await api.exportRepackingYaml(activeProfileId, {
        ...options,
        stateId,
        simTime,
      });
      set({ isExportingYaml: false, lastError: null });
      return res;
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      set({ isExportingYaml: false, lastError: message });
      throw err;
    }
  },

  fetchOrdersConfig: async () => {
    const { activeProfileId, activeStateId } = get();
    if (!activeProfileId) {
      return null;
    }

    const fetchSeq = ++ordersConfigFetchSeq;
    const resetSeq = ordersConfigResetSeq;
    set({ isLoadingOrdersConfig: true });

    try {
      const config = await api.getOrdersConfig(activeProfileId);
      if (
        fetchSeq === ordersConfigFetchSeq &&
        resetSeq === ordersConfigResetSeq &&
        get().activeProfileId === activeProfileId &&
        get().activeStateId === activeStateId
      ) {
        set((state) => ({
          ordersConfig: config,
          catalogTotalCount:
            config.catalog_total_count ?? config.available_items?.length ?? 0,
          catalogIsTruncated: Boolean(config.catalog_is_truncated),
          knownCatalogItems: mergeKnownCatalogItems(
            state.knownCatalogItems,
            config.available_items,
          ),
          isLoadingOrdersConfig: false,
        }));
        return config;
      }
      return null;
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      if (
        fetchSeq === ordersConfigFetchSeq &&
        resetSeq === ordersConfigResetSeq &&
        get().activeProfileId === activeProfileId &&
        get().activeStateId === activeStateId
      ) {
        set({ isLoadingOrdersConfig: false, lastError: message });
      }
      return null;
    }
  },

  searchCatalog: async (options?: {
    q?: string;
    abcClass?: 'A' | 'B' | 'C';
    limit?: number;
    offset?: number;
  }) => {
    const { activeProfileId, activeStateId } = get();
    if (!activeProfileId) {
      return null;
    }

    const resetSeq = ordersConfigResetSeq;
    try {
      const result = await api.searchCatalog(activeProfileId, options);
      if (
        resetSeq === ordersConfigResetSeq &&
        get().activeProfileId === activeProfileId &&
        get().activeStateId === activeStateId
      ) {
        set((state) => ({
          catalogTotalCount: result.total_count,
          knownCatalogItems: mergeKnownCatalogItems(
            state.knownCatalogItems,
            result.items,
          ),
        }));
        return result;
      }
      return null;
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      if (
        resetSeq === ordersConfigResetSeq &&
        get().activeProfileId === activeProfileId &&
        get().activeStateId === activeStateId
      ) {
        set({ lastError: message });
      }
      return null;
    }
  },

  updateOrdersConfig: async (req: UpdatePIOConfigRequest) => {
    const { activeProfileId, activeStateId } = get();
    if (!activeProfileId) {
      throw new Error('Cannot update order config: no active profile.');
    }

    const resetSeq = ordersConfigResetSeq;
    set({ isUpdatingOrdersConfig: true, lastError: null });

    try {
      const res = await api.updateOrdersConfig(activeProfileId, req);
      if (
        resetSeq === ordersConfigResetSeq &&
        get().activeProfileId === activeProfileId &&
        get().activeStateId === activeStateId
      ) {
        ordersConfigFetchSeq += 1;
        set((state) => ({
          ordersConfig: res,
          catalogTotalCount:
            res.catalog_total_count ?? res.available_items?.length ?? state.catalogTotalCount,
          catalogIsTruncated:
            res.catalog_is_truncated ?? state.catalogIsTruncated,
          knownCatalogItems: mergeKnownCatalogItems(
            state.knownCatalogItems,
            res.available_items,
          ),
          ...(res.snapshot ? { snapshot: res.snapshot } : {}),
          isUpdatingOrdersConfig: false,
          dataRevision: get().dataRevision + 1,
          lastError: null,
        }));
        void get().fetchTimeline();
      } else {
        set({ isUpdatingOrdersConfig: false });
      }
      return res;
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      set({ isUpdatingOrdersConfig: false, lastError: message });
      throw err;
    }
  },

  fetchTimeline: async (maxPoints?: number, includePerItem?: boolean) => {
    const { activeProfileId, activeStateId } = get();
    if (!activeProfileId) return;

    const resetSeq = ordersConfigResetSeq;
    try {
      const timelineData =
        includePerItem !== undefined
          ? await api.getTimeline(
              activeProfileId,
              activeStateId || undefined,
              maxPoints,
              includePerItem,
            )
          : await api.getTimeline(
              activeProfileId,
              activeStateId || undefined,
              maxPoints,
            );
      if (
        resetSeq === ordersConfigResetSeq &&
        get().activeProfileId === activeProfileId &&
        get().activeStateId === activeStateId
      ) {
        set({ timelineData, lastError: null });
      }
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      if (
        resetSeq === ordersConfigResetSeq &&
        get().activeProfileId === activeProfileId &&
        get().activeStateId === activeStateId
      ) {
        set({ lastError: message });
      }
    }
  },

  fetchZoneDetail: async (
    zoneId: string,
    simTimeOrQuery?: number | Omit<ZoneDetailQueryOptions, 'stateId'>,
    extraQuery?: Omit<ZoneDetailQueryOptions, 'stateId' | 'simTime'>,
  ) => {
    const { activeProfileId, activeStateId } = get();
    if (!activeProfileId) return;

    const queryOptions: ZoneDetailQueryOptions =
      typeof simTimeOrQuery === 'object' && simTimeOrQuery !== null
        ? {
            ...simTimeOrQuery,
            stateId: activeStateId || undefined,
          }
        : {
            simTime: simTimeOrQuery,
            stateId: activeStateId || undefined,
            ...(extraQuery ?? {}),
          };

    set({ isLoadingZoneDetail: true, lastError: null });
    try {
      const zoneDetail = await api.getZoneDetail(
        activeProfileId,
        zoneId,
        queryOptions,
      );
      if (get().activeProfileId === activeProfileId && get().activeStateId === activeStateId) {
        set({ zoneDetail, isLoadingZoneDetail: false });
      }
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      if (get().activeProfileId === activeProfileId && get().activeStateId === activeStateId) {
        set({ isLoadingZoneDetail: false, lastError: message });
      }
    }
  },

  fetchOrderTimeline: async (filters?: {
    status?: string;
    stage?: string;
    limit?: number;
    offset?: number;
  }) => {
    const { activeProfileId, activeStateId } = get();
    if (!activeProfileId) return;

    set({ isLoadingOrderTimeline: true, lastError: null });
    try {
      const orderTimeline = await api.getOrderTimeline(activeProfileId, {
        stateId: activeStateId || undefined,
        ...filters,
      });
      if (get().activeProfileId === activeProfileId && get().activeStateId === activeStateId) {
        set({ orderTimeline, isLoadingOrderTimeline: false });
      }
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      if (get().activeProfileId === activeProfileId && get().activeStateId === activeStateId) {
        set({ isLoadingOrderTimeline: false, lastError: message });
      }
    }
  },

  fetchStatistics: async (options?: {
    simTime?: number;
    maxPoints?: number;
    skus?: string[];
    topN?: number;
  }) => {
    const { activeProfileId, activeStateId } = get();
    if (!activeProfileId) {
      return null;
    }

    const fetchSeq = ++statisticsFetchSeq;
    const resetSeq = storeResetSeq;
    set({ isLoadingStatistics: true, lastError: null });

    try {
      const apiOptions: {
        stateId?: string;
        simTime?: number;
        maxPoints?: number;
        skus?: string[];
        topN?: number;
      } = {
        stateId: activeStateId || undefined,
        simTime: options?.simTime,
        maxPoints: options?.maxPoints,
      };
      if (options?.skus !== undefined) {
        apiOptions.skus = options.skus;
      }
      if (options?.topN !== undefined) {
        apiOptions.topN = options.topN;
      }
      const statistics = await api.getStatistics(activeProfileId, apiOptions);
      if (
        fetchSeq === statisticsFetchSeq &&
        resetSeq === storeResetSeq &&
        get().activeProfileId === activeProfileId &&
        get().activeStateId === activeStateId
      ) {
        set({ statistics, isLoadingStatistics: false });
        return statistics;
      }
      return null;
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      if (
        fetchSeq === statisticsFetchSeq &&
        resetSeq === storeResetSeq &&
        get().activeProfileId === activeProfileId &&
        get().activeStateId === activeStateId
      ) {
        set({ isLoadingStatistics: false, lastError: message });
      }
      return null;
    }
  },
  };
});

export default useSimStore;
