import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { useSimStore } from '../useSimStore';
import { api } from '../../services/api';
import type {
  BranchStateResponse,
  CheckpointSummaryDTO,
  EntityInspectorDetail,
  GenerateOrdersResponse,
  OrderTimelineResponse,
  PIOConfigResponse,
  ProfileWithStatesDTO,
  RepackingExportResult,
  SimulationStatisticsResponse,
  TimelineResponse,
  WarehouseSnapshotPayload,
  ZoneDetailResponse,
} from '../../types/warehouse';

const mockSnapshot: WarehouseSnapshotPayload = {
  profile_id: 'default_warehouse',
  profile_name: 'default_warehouse',
  state_id: 'state-uuid-1',
  state_name: 'Default Snapshot',
  mode: 'LIVE',
  run_status: 'RUNNING',
  sim_time: 100.0,
  sim_time_formatted: '00:01:40',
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

class MockWebSocketForStore {
  public static instances: MockWebSocketForStore[] = [];
  public static readonly CONNECTING = 0;
  public static readonly OPEN = 1;
  public static readonly CLOSING = 2;
  public static readonly CLOSED = 3;

  public url: string;
  public readyState: number = MockWebSocketForStore.OPEN;
  public sentMessages: string[] = [];
  public onopen: (() => void) | null = null;
  public onclose: ((event: { code: number; reason: string; wasClean: boolean }) => void) | null =
    null;
  public onerror: ((event: unknown) => void) | null = null;
  public onmessage: ((event: { data: string }) => void) | null = null;

  constructor(url: string) {
    this.url = url;
    MockWebSocketForStore.instances.push(this);
  }

  send(data: string) {
    this.sentMessages.push(data);
  }

  close() {
    this.readyState = MockWebSocketForStore.CLOSED;
    if (this.onclose) {
      this.onclose({ code: 1000, reason: 'Normal', wasClean: true });
    }
  }

  simulateSnapshot(snapshot: WarehouseSnapshotPayload) {
    if (this.onmessage) {
      this.onmessage({ data: JSON.stringify(snapshot) });
    }
  }

  simulateClose(clean = false) {
    this.readyState = MockWebSocketForStore.CLOSED;
    if (this.onclose) {
      this.onclose({ code: clean ? 1000 : 1006, reason: 'Drop', wasClean: clean });
    }
  }
}

describe('Zustand Simulation Store (src/store/useSimStore.ts)', () => {
  beforeEach(() => {
    MockWebSocketForStore.instances = [];
    vi.stubGlobal('WebSocket', MockWebSocketForStore);
    useSimStore.getState().reset();
    vi.restoreAllMocks();
  });

  afterEach(() => {
    useSimStore.getState().reset();
    vi.restoreAllMocks();
  });

  it('loadProfile calls api.loadProfile, updates activeProfileId/stateId, and connects WebSocket', async () => {
    vi.spyOn(api, 'loadProfile').mockResolvedValue(mockSnapshot);

    await useSimStore.getState().loadProfile('default_warehouse');

    const state = useSimStore.getState();
    expect(state.activeProfileId).toBe('default_warehouse');
    expect(state.activeStateId).toBe('state-uuid-1');
    expect(state.snapshot).toEqual(mockSnapshot);
    expect(state.mode).toBe('LIVE');
    expect(state.speedMultiplier).toBe(1.0);

    // Verify WebSocket connection was initiated
    expect(MockWebSocketForStore.instances.length).toBe(1);
    expect(MockWebSocketForStore.instances[0].url).toContain('default_warehouse');
  });

  it('play and pause invoke WebSocket commands when connected', async () => {
    vi.spyOn(api, 'loadProfile').mockResolvedValue(mockSnapshot);
    await useSimStore.getState().loadProfile('default_warehouse');

    const ws = MockWebSocketForStore.instances[0];

    // Trigger play
    await useSimStore.getState().play();
    expect(ws.sentMessages).toHaveLength(1);
    expect(JSON.parse(ws.sentMessages[0])).toEqual({ action: 'resume' });

    // Trigger pause
    await useSimStore.getState().pause();
    expect(ws.sentMessages).toHaveLength(2);
    expect(JSON.parse(ws.sentMessages[1])).toEqual({ action: 'pause' });
  });

  it('play and pause fall back to REST when WebSocket is not connected', async () => {
    vi.spyOn(api, 'loadProfile').mockResolvedValue(mockSnapshot);
    const controlSpy = vi.spyOn(api, 'controlSimulation').mockResolvedValue({
      ...mockSnapshot,
      run_status: 'PAUSED',
    });

    await useSimStore.getState().loadProfile('default_warehouse');
    useSimStore.getState().disconnectWebSocket();

    await useSimStore.getState().pause();
    expect(controlSpy).toHaveBeenCalledWith('default_warehouse', { action: 'pause' });
    expect(useSimStore.getState().snapshot?.run_status).toBe('PAUSED');
  });

  it('selectEntity sets selected ID, type, and loads detail asynchronously', async () => {
    const mockDetail: EntityInspectorDetail = {
      entity_id: 'RS-01',
      entity_type: 'STATION',
      name: 'Repack Station 1',
      status: 'REPACKING',
      general_info: { operator: 'ROBOT' },
      items: null,
    };

    vi.spyOn(api, 'loadProfile').mockResolvedValue(mockSnapshot);
    vi.spyOn(api, 'getEntityDetail').mockResolvedValue(mockDetail);

    await useSimStore.getState().loadProfile('default_warehouse');

    await useSimStore.getState().selectEntity('RS-01', 'STATION');

    const state = useSimStore.getState();
    expect(state.selectedEntityId).toBe('RS-01');
    expect(state.selectedEntityType).toBe('STATION');
    expect(state.selectedEntityDetail).toEqual(mockDetail);
    expect(state.isLoadingEntityDetail).toBe(false);

    // Test clearSelectedEntity
    useSimStore.getState().clearSelectedEntity();
    const cleared = useSimStore.getState();
    expect(cleared.selectedEntityId).toBeNull();
    expect(cleared.selectedEntityType).toBeNull();
    expect(cleared.selectedEntityDetail).toBeNull();
  });

  it('preserves snapshot when connection drops and sets isReconnecting to true', async () => {
    vi.spyOn(api, 'loadProfile').mockResolvedValue(mockSnapshot);
    await useSimStore.getState().loadProfile('default_warehouse');

    const ws = MockWebSocketForStore.instances[0];

    // Trigger a live incoming frame
    const updatedSnapshot: WarehouseSnapshotPayload = {
      ...mockSnapshot,
      sim_time: 150.0,
      sim_time_formatted: '00:02:30',
    };
    ws.simulateSnapshot(updatedSnapshot);
    expect(useSimStore.getState().snapshot?.sim_time).toBe(150.0);
    expect(useSimStore.getState().isConnected).toBe(true);

    // Simulate unexpected network drop
    ws.simulateClose(false);

    const state = useSimStore.getState();
    // Snapshot MUST be preserved so map stays rendered!
    expect(state.snapshot).not.toBeNull();
    expect(state.snapshot?.sim_time).toBe(150.0);
    expect(state.isConnected).toBe(false);
    expect(state.isReconnecting).toBe(true);
    expect(state.reconnectAttempt).toBe(1);
  });

  it('generateOrders calls api.generateOrders and updates snapshot', async () => {
    vi.spyOn(api, 'loadProfile').mockResolvedValue(mockSnapshot);
    await useSimStore.getState().loadProfile('default_warehouse');

    const newSnapshot: WarehouseSnapshotPayload = {
      ...mockSnapshot,
      sim_time: 105.0,
    };
    const mockOrderRes: GenerateOrdersResponse = {
      generated_count: 5,
      pio_numbers: ['PIO-1', 'PIO-2', 'PIO-3', 'PIO-4', 'PIO-5'],
      snapshot: newSnapshot,
    };

    vi.spyOn(api, 'generateOrders').mockResolvedValue(mockOrderRes);

    const res = await useSimStore.getState().generateOrders({ count: 5 });
    expect(res.generated_count).toBe(5);
    expect(useSimStore.getState().snapshot?.sim_time).toBe(105.0);
  });

  it('scrubToTime dispatches scrub action and sets mode to REPLAY', async () => {
    vi.spyOn(api, 'loadProfile').mockResolvedValue(mockSnapshot);
    await useSimStore.getState().loadProfile('default_warehouse');

    const ws = MockWebSocketForStore.instances[0];
    await useSimStore.getState().scrubToTime(45.0);

    expect(useSimStore.getState().mode).toBe('REPLAY');
    expect(useSimStore.getState().replaySimTime).toBe(45.0);
    expect(ws.sentMessages).toHaveLength(1);
    expect(JSON.parse(ws.sentMessages[0])).toEqual({ action: 'scrub', sim_time: 45.0 });
  });

  it('saveState calls controlSimulation with save_state action and toggles isSavingState', async () => {
    vi.spyOn(api, 'loadProfile').mockResolvedValue(mockSnapshot);
    await useSimStore.getState().loadProfile('default_warehouse');

    const controlSpy = vi.spyOn(api, 'controlSimulation').mockResolvedValue(mockSnapshot);

    await useSimStore.getState().saveState('checkpoint-midday');
    expect(controlSpy).toHaveBeenCalledWith('default_warehouse', {
      action: 'save_state',
      checkpoint_name: 'checkpoint-midday',
    });
    expect(useSimStore.getState().isSavingState).toBe(false);
  });

  it('rewindToTime invokes controlSimulation with rewind action, updates snapshot, notifies WS, and fetches timeline', async () => {
    vi.spyOn(api, 'loadProfile').mockResolvedValue(mockSnapshot);
    await useSimStore.getState().loadProfile('default_warehouse');

    const rewoundSnapshot: WarehouseSnapshotPayload = {
      ...mockSnapshot,
      sim_time: 30.0,
      mode: 'LIVE',
    };
    const controlSpy = vi.spyOn(api, 'controlSimulation').mockResolvedValue(rewoundSnapshot);
    const timelineSpy = vi.spyOn(api, 'getTimeline').mockResolvedValue({
      profile_id: 'default_warehouse',
      state_id: 'state-uuid-1',
      min_sim_time: 0,
      max_sim_time: 100,
      current_sim_time: 30,
      max_trays: 200,
      target_hours_of_supply: 2.0,
      series: [],
      markers: [],
    });

    const ws = MockWebSocketForStore.instances[0];
    ws.sentMessages = [];

    // Set store in REPLAY first to verify transition
    useSimStore.setState({ mode: 'REPLAY', replaySimTime: 50.0 });

    await useSimStore.getState().rewindToTime(30.0);

    expect(controlSpy).toHaveBeenCalledWith('default_warehouse', {
      action: 'rewind',
      target_sim_time: 30.0,
    });
    const state = useSimStore.getState();
    expect(state.snapshot?.sim_time).toBe(30.0);
    expect(state.mode).toBe('LIVE');
    expect(state.replaySimTime).toBeNull();
    expect(ws.sentMessages).toHaveLength(1);
    expect(JSON.parse(ws.sentMessages[0])).toEqual({ action: 'live' });
    expect(timelineSpy).toHaveBeenCalled();
  });

  it('setMode LIVE sends live action to WS, fetches live state via REST, and clears replaySimTime', async () => {
    vi.spyOn(api, 'loadProfile').mockResolvedValue(mockSnapshot);
    await useSimStore.getState().loadProfile('default_warehouse');

    const liveSnapshot: WarehouseSnapshotPayload = {
      ...mockSnapshot,
      sim_time: 120.0,
      mode: 'LIVE',
    };
    const getStateSpy = vi.spyOn(api, 'getSimulationState').mockResolvedValue(liveSnapshot);

    const ws = MockWebSocketForStore.instances[0];
    ws.sentMessages = [];

    // Switch to REPLAY first
    await useSimStore.getState().setMode('REPLAY');
    expect(useSimStore.getState().mode).toBe('REPLAY');
    expect(useSimStore.getState().replaySimTime).toBe(100.0);

    // Switch back to LIVE
    await useSimStore.getState().setMode('LIVE');

    expect(ws.sentMessages).toHaveLength(1);
    expect(JSON.parse(ws.sentMessages[0])).toEqual({ action: 'live' });
    expect(getStateSpy).toHaveBeenCalledWith('default_warehouse');
    const state = useSimStore.getState();
    expect(state.mode).toBe('LIVE');
    expect(state.replaySimTime).toBeNull();
    expect(state.snapshot?.sim_time).toBe(120.0);
  });

  it('setReplaySpeed and setReplayPlaying update store state', () => {
    expect(useSimStore.getState().replaySpeed).toBe(1.0);
    expect(useSimStore.getState().isReplayPlaying).toBe(false);

    useSimStore.getState().setReplaySpeed(5.0);
    expect(useSimStore.getState().replaySpeed).toBe(5.0);

    useSimStore.getState().setReplayPlaying(true);
    expect(useSimStore.getState().isReplayPlaying).toBe(true);

    useSimStore.getState().setReplayPlaying(false);
    expect(useSimStore.getState().isReplayPlaying).toBe(false);
  });

  it('timeline is automatically fetched on loadProfile, saveState, and generateOrders', async () => {
    const timelineSpy = vi.spyOn(api, 'getTimeline').mockResolvedValue({
      profile_id: 'default_warehouse',
      state_id: 'state-uuid-1',
      min_sim_time: 0,
      max_sim_time: 100,
      current_sim_time: 100,
      max_trays: 200,
      target_hours_of_supply: 2.0,
      series: [],
      markers: [],
    });
    vi.spyOn(api, 'loadProfile').mockResolvedValue(mockSnapshot);
    vi.spyOn(api, 'controlSimulation').mockResolvedValue(mockSnapshot);
    vi.spyOn(api, 'generateOrders').mockResolvedValue({
      generated_count: 2,
      pio_numbers: ['PIO-1', 'PIO-2'],
      snapshot: mockSnapshot,
    });

    // 1. loadProfile triggers fetchTimeline
    await useSimStore.getState().loadProfile('default_warehouse');
    expect(timelineSpy).toHaveBeenCalledTimes(1);

    // 2. saveState triggers fetchTimeline
    await useSimStore.getState().saveState('chk-1');
    expect(timelineSpy).toHaveBeenCalledTimes(2);

    // 3. generateOrders triggers fetchTimeline
    await useSimStore.getState().generateOrders({ count: 2 });
    expect(timelineSpy).toHaveBeenCalledTimes(3);
  });

  it('fetchZoneDetail populates zoneDetail, forwards activeStateId and simTime, and handles errors', async () => {
    // Early return when no activeProfileId
    const zoneSpy = vi.spyOn(api, 'getZoneDetail');
    await useSimStore.getState().fetchZoneDetail('high-bay');
    expect(zoneSpy).not.toHaveBeenCalled();

    const mockZoneDetail: ZoneDetailResponse = {
      profile_id: 'default_warehouse',
      state_id: 'state-uuid-1',
      sim_time: 100.0,
      sim_time_formatted: '00:01:40',
      zone_id: 'ZONE_1_HIGH_BAY',
      zone_name: 'High Bay Reserve',
      metrics: { total_pallets: 100 },
      sku_breakdown: [],
      stationary_lus: [],
      total_lus_count: 100,
      stations: [],
      inbound_queues: [],
      outbound_queues: [],
      extra: {},
    };

    useSimStore.setState({
      activeProfileId: 'default_warehouse',
      activeStateId: 'state-uuid-1',
    });
    zoneSpy.mockResolvedValueOnce(mockZoneDetail);

    const pending = useSimStore.getState().fetchZoneDetail('high-bay', 100.0);
    expect(useSimStore.getState().isLoadingZoneDetail).toBe(true);
    await pending;

    expect(zoneSpy).toHaveBeenCalledWith('default_warehouse', 'high-bay', {
      simTime: 100.0,
      stateId: 'state-uuid-1',
    });
    expect(useSimStore.getState().zoneDetail).toEqual(mockZoneDetail);
    expect(useSimStore.getState().isLoadingZoneDetail).toBe(false);
    expect(useSimStore.getState().lastError).toBeNull();

    // Error handling
    zoneSpy.mockRejectedValueOnce(new Error('Zone not found'));
    await useSimStore.getState().fetchZoneDetail('unknown-zone');
    expect(useSimStore.getState().isLoadingZoneDetail).toBe(false);
    expect(useSimStore.getState().lastError).toBe('Zone not found');
  });

  it('fetchOrderTimeline populates orderTimeline, forwards filters, and handles errors', async () => {
    const timelineSpy = vi.spyOn(api, 'getOrderTimeline');
    await useSimStore.getState().fetchOrderTimeline();
    expect(timelineSpy).not.toHaveBeenCalled();

    const mockOrderTimeline: OrderTimelineResponse = {
      profile_id: 'default_warehouse',
      state_id: 'state-uuid-1',
      current_sim_time: 100.0,
      total_orders: 12,
      filtered_orders_count: 3,
      counts_by_stage: { PICKING: 3 },
      orders: [],
    };

    useSimStore.setState({
      activeProfileId: 'default_warehouse',
      activeStateId: 'state-uuid-1',
    });
    timelineSpy.mockResolvedValueOnce(mockOrderTimeline);

    const pending = useSimStore.getState().fetchOrderTimeline({
      status: 'IN_PROGRESS',
      stage: 'PICKING',
      limit: 25,
      offset: 5,
    });
    expect(useSimStore.getState().isLoadingOrderTimeline).toBe(true);
    await pending;

    expect(timelineSpy).toHaveBeenCalledWith('default_warehouse', {
      stateId: 'state-uuid-1',
      status: 'IN_PROGRESS',
      stage: 'PICKING',
      limit: 25,
      offset: 5,
    });
    expect(useSimStore.getState().orderTimeline).toEqual(mockOrderTimeline);
    expect(useSimStore.getState().isLoadingOrderTimeline).toBe(false);
    expect(useSimStore.getState().lastError).toBeNull();

    // Error handling
    timelineSpy.mockRejectedValueOnce(new Error('Timeline fetch failed'));
    await useSimStore.getState().fetchOrderTimeline();
    expect(useSimStore.getState().isLoadingOrderTimeline).toBe(false);
    expect(useSimStore.getState().lastError).toBe('Timeline fetch failed');
  });

  it('loadProfile and reset clear cached zoneDetail and orderTimeline and ignore stale responses', async () => {
    const mockZoneDetail: ZoneDetailResponse = {
      profile_id: 'default_warehouse',
      state_id: 'state-uuid-1',
      sim_time: 100.0,
      sim_time_formatted: '00:01:40',
      zone_id: 'ZONE_1_HIGH_BAY',
      zone_name: 'High Bay Reserve',
      metrics: {},
      sku_breakdown: [],
      stationary_lus: [],
      total_lus_count: 0,
      stations: [],
      inbound_queues: [],
      outbound_queues: [],
      extra: {},
    };
    const mockOrderTimeline: OrderTimelineResponse = {
      profile_id: 'default_warehouse',
      state_id: 'state-uuid-1',
      current_sim_time: 100.0,
      total_orders: 1,
      filtered_orders_count: 1,
      counts_by_stage: {},
      orders: [],
    };

    let resolveDelayedZone!: (value: ZoneDetailResponse) => void;
    const delayedZonePromise = new Promise<ZoneDetailResponse>((resolve) => {
      resolveDelayedZone = resolve;
    });
    const zoneSpy = vi.spyOn(api, 'getZoneDetail').mockReturnValueOnce(delayedZonePromise);
    const orderSpy = vi.spyOn(api, 'getOrderTimeline');

    useSimStore.setState({
      activeProfileId: 'old_profile',
      activeStateId: 'old_state',
      zoneDetail: mockZoneDetail,
      orderTimeline: mockOrderTimeline,
    });

    // Start an in-flight request for old_profile
    const inFlightZone = useSimStore.getState().fetchZoneDetail('high-bay');

    vi.spyOn(api, 'loadProfile').mockResolvedValueOnce(mockSnapshot);
    vi.spyOn(api, 'getTimeline').mockResolvedValueOnce({
      profile_id: 'default_warehouse',
      state_id: 'state-uuid-1',
      min_sim_time: 0,
      max_sim_time: 100,
      current_sim_time: 100,
      max_trays: 200,
      target_hours_of_supply: 2.0,
      series: [],
      markers: [],
    });

    await useSimStore.getState().loadProfile('default_warehouse');

    // loadProfile clears stale detail/timeline and does not fetch them unconditionally
    expect(useSimStore.getState().zoneDetail).toBeNull();
    expect(useSimStore.getState().isLoadingZoneDetail).toBe(false);
    expect(useSimStore.getState().orderTimeline).toBeNull();
    expect(useSimStore.getState().isLoadingOrderTimeline).toBe(false);
    expect(zoneSpy).toHaveBeenCalledTimes(1);
    expect(orderSpy).not.toHaveBeenCalled();

    // Resolving stale old_profile response must not overwrite new profile state
    resolveDelayedZone(mockZoneDetail);
    await inFlightZone;
    expect(useSimStore.getState().zoneDetail).toBeNull();

    // Populate again and verify reset clears both
    useSimStore.setState({
      zoneDetail: mockZoneDetail,
      isLoadingZoneDetail: true,
      orderTimeline: mockOrderTimeline,
      isLoadingOrderTimeline: true,
    });
    useSimStore.getState().reset();
    expect(useSimStore.getState().zoneDetail).toBeNull();
    expect(useSimStore.getState().isLoadingZoneDetail).toBe(false);
    expect(useSimStore.getState().orderTimeline).toBeNull();
    expect(useSimStore.getState().isLoadingOrderTimeline).toBe(false);
  });

  it('dataRevision increments on loadProfile, generateOrders, and rewindToTime, and resets to 0 on reset()', async () => {
    expect(useSimStore.getState().dataRevision).toBe(0);

    vi.spyOn(api, 'loadProfile').mockResolvedValue(mockSnapshot);
    vi.spyOn(api, 'getTimeline').mockResolvedValue({
      profile_id: 'default_warehouse',
      state_id: 'state-uuid-1',
      min_sim_time: 0,
      max_sim_time: 100,
      current_sim_time: 100,
      max_trays: 200,
      target_hours_of_supply: 2.0,
      series: [],
      markers: [],
    });
    vi.spyOn(api, 'generateOrders').mockResolvedValue({
      generated_count: 3,
      pio_numbers: ['PIO-1', 'PIO-2', 'PIO-3'],
      snapshot: { ...mockSnapshot, sim_time: 100.0 },
    });
    vi.spyOn(api, 'controlSimulation').mockResolvedValue({
      ...mockSnapshot,
      sim_time: 50.0,
      mode: 'LIVE',
    });

    await useSimStore.getState().loadProfile('default_warehouse');
    expect(useSimStore.getState().dataRevision).toBe(1);

    await useSimStore.getState().generateOrders({ count: 3 });
    expect(useSimStore.getState().dataRevision).toBe(2);

    await useSimStore.getState().rewindToTime(50.0);
    expect(useSimStore.getState().dataRevision).toBe(3);

    useSimStore.getState().reset();
    expect(useSimStore.getState().dataRevision).toBe(0);
  });

  it('selectEntity passes replaySimTime in REPLAY mode and snapshot sim_time in LIVE mode', async () => {
    const mockDetail: EntityInspectorDetail = {
      entity_id: 'LU-001',
      entity_type: 'LU',
      name: 'LU-001',
      status: 'IN_STORAGE',
      general_info: {},
      items: null,
    };

    const getEntitySpy = vi.spyOn(api, 'getEntityDetail').mockResolvedValue(mockDetail);

    // LIVE mode uses snapshot.sim_time
    useSimStore.setState({
      activeProfileId: 'default_warehouse',
      snapshot: { ...mockSnapshot, sim_time: 245.5 },
      mode: 'LIVE',
      replaySimTime: 40.0,
    });
    await useSimStore.getState().selectEntity('LU-001', 'LU');
    expect(getEntitySpy).toHaveBeenLastCalledWith('default_warehouse', 'LU-001', 245.5);

    // REPLAY mode with non-null replaySimTime uses replaySimTime (including 0)
    useSimStore.setState({
      mode: 'REPLAY',
      replaySimTime: 0,
    });
    await useSimStore.getState().selectEntity('LU-001', 'LU');
    expect(getEntitySpy).toHaveBeenLastCalledWith('default_warehouse', 'LU-001', 0);

    // REPLAY mode with replaySimTime = 62.25 uses 62.25
    useSimStore.setState({
      mode: 'REPLAY',
      replaySimTime: 62.25,
    });
    await useSimStore.getState().selectEntity('LU-001', 'LU');
    expect(getEntitySpy).toHaveBeenLastCalledWith('default_warehouse', 'LU-001', 62.25);

    // REPLAY mode with null replaySimTime falls back to snapshot.sim_time
    useSimStore.setState({
      mode: 'REPLAY',
      replaySimTime: null,
    });
    await useSimStore.getState().selectEntity('LU-001', 'LU');
    expect(getEntitySpy).toHaveBeenLastCalledWith('default_warehouse', 'LU-001', 245.5);
  });

  it('loadProfile and rewindToTime clear stale EntityInspector selection state', async () => {
    const staleDetail: EntityInspectorDetail = {
      entity_id: 'LU-STALE-1',
      entity_type: 'LU',
      name: 'LU-STALE-1',
      status: 'IN_TRANSIT',
      general_info: { barcode: 'LU-STALE-1' },
      items: null,
    };

    vi.spyOn(api, 'loadProfile').mockResolvedValue(mockSnapshot);
    vi.spyOn(api, 'controlSimulation').mockResolvedValue({
      ...mockSnapshot,
      sim_time: 25.0,
      mode: 'LIVE',
    });
    vi.spyOn(api, 'getTimeline').mockResolvedValue({
      profile_id: 'default_warehouse',
      state_id: 'state-uuid-1',
      min_sim_time: 0,
      max_sim_time: 100,
      current_sim_time: 25,
      max_trays: 200,
      target_hours_of_supply: 2.0,
      series: [],
      markers: [],
    });

    // 1. Populate stale inspector selection prior to loadProfile
    useSimStore.setState({
      activeProfileId: 'old_profile',
      selectedEntityId: 'LU-STALE-1',
      selectedEntityType: 'LU',
      selectedEntityDetail: staleDetail,
      isLoadingEntityDetail: true,
    });

    await useSimStore.getState().loadProfile('default_warehouse');

    let state = useSimStore.getState();
    expect(state.selectedEntityId).toBeNull();
    expect(state.selectedEntityType).toBeNull();
    expect(state.selectedEntityDetail).toBeNull();
    expect(state.isLoadingEntityDetail).toBe(false);

    // 2. Populate stale inspector selection prior to rewindToTime
    useSimStore.setState({
      selectedEntityId: 'RS-STALE-2',
      selectedEntityType: 'STATION',
      selectedEntityDetail: {
        ...staleDetail,
        entity_id: 'RS-STALE-2',
        entity_type: 'STATION',
        name: 'RS-STALE-2',
      },
      isLoadingEntityDetail: true,
    });

    await useSimStore.getState().rewindToTime(25.0);

    state = useSimStore.getState();
    expect(state.selectedEntityId).toBeNull();
    expect(state.selectedEntityType).toBeNull();
    expect(state.selectedEntityDetail).toBeNull();
    expect(state.isLoadingEntityDetail).toBe(false);
  });

  it('fetchOrdersConfig early-returns null without activeProfileId, populates ordersConfig, ignores stale responses, and handles errors safely', async () => {
    const getOrdersSpy = vi.spyOn(api, 'getOrdersConfig');

    // 1. No activeProfileId -> early return null
    const emptyRes = await useSimStore.getState().fetchOrdersConfig();
    expect(emptyRes).toBeNull();
    expect(getOrdersSpy).not.toHaveBeenCalled();

    const mockOrdersConfig: PIOConfigResponse = {
      profile_id: 'default_warehouse',
      state_id: 'state-uuid-1',
      sim_time: 100.0,
      auto_generate_pios: true,
      auto_mode: 'statistical',
      auto_wave_batch_size: 4,
      order_arrival_interval_s: 120.0,
      strategy_name: 'statistical_multi_sku',
      avg_items_needed_per_order: 4.0,
      sku_count_distribution: 'POISSON',
      avg_cases_per_item: 3.0,
      cases_per_item_distribution: 'POISSON',
      simultaneous_items_picked: 2,
      planned_start_lead_time_s: 600.0,
      staging_slack_time_s: 1800.0,
      target_outbound_cubature: 'CUB-EURO-PALLET-STD',
      random_seed: 42,
      custom_options: {},
      exact_orders: [],
      exact_wave_queue: [],
      queue_exhausted_behavior: 'stop',
      exact_wave_cursor: 0,
      remaining_exact_waves: 0,
      next_wave_sim_time: 220.0,
      target_cubature: {
        name: 'CUB-EURO-PALLET-STD',
        loading_aid_code: 'EURO',
        max_load_volume_m3: 1.44,
        max_weight_kg: 1000,
      },
      available_items: [],
      snapshot: null,
    };

    useSimStore.setState({
      activeProfileId: 'default_warehouse',
      activeStateId: 'state-uuid-1',
    });
    getOrdersSpy.mockResolvedValueOnce(mockOrdersConfig);

    const pending = useSimStore.getState().fetchOrdersConfig();
    expect(useSimStore.getState().isLoadingOrdersConfig).toBe(true);
    const loaded = await pending;

    expect(loaded).toEqual(mockOrdersConfig);
    expect(useSimStore.getState().ordersConfig).toEqual(mockOrdersConfig);
    expect(useSimStore.getState().isLoadingOrdersConfig).toBe(false);

    // 2. Stale response ignored after loadProfile/reset
    let resolveStale!: (val: PIOConfigResponse) => void;
    const stalePromise = new Promise<PIOConfigResponse>((resolve) => {
      resolveStale = resolve;
    });
    getOrdersSpy.mockReturnValueOnce(stalePromise);
    const inFlight = useSimStore.getState().fetchOrdersConfig();

    useSimStore.getState().reset();
    resolveStale(mockOrdersConfig);
    const staleResult = await inFlight;
    expect(staleResult).toBeNull();
    expect(useSimStore.getState().ordersConfig).toBeNull();
    expect(useSimStore.getState().isLoadingOrdersConfig).toBe(false);

    // 3. Error handling surfaces lastError safely and returns null
    useSimStore.setState({
      activeProfileId: 'default_warehouse',
      activeStateId: 'state-uuid-1',
    });
    getOrdersSpy.mockRejectedValueOnce(new Error('Config endpoint unavailable'));
    const failed = await useSimStore.getState().fetchOrdersConfig();
    expect(failed).toBeNull();
    expect(useSimStore.getState().isLoadingOrdersConfig).toBe(false);
    expect(useSimStore.getState().lastError).toBe('Config endpoint unavailable');
  });

  it('updateOrdersConfig updates config/snapshot/dataRevision, fetches timeline, and rethrows validation errors cleanly', async () => {
    await expect(
      useSimStore.getState().updateOrdersConfig({ auto_generate_pios: false }),
    ).rejects.toThrow('Cannot update order config: no active profile.');

    useSimStore.setState({
      activeProfileId: 'default_warehouse',
      activeStateId: 'state-uuid-1',
      snapshot: mockSnapshot,
      dataRevision: 1,
    });

    const updatedSnapshot: WarehouseSnapshotPayload = {
      ...mockSnapshot,
      sim_time: 100.0,
      run_status: 'PAUSED',
    };
    const updatedConfig: PIOConfigResponse = {
      profile_id: 'default_warehouse',
      state_id: 'state-uuid-1',
      sim_time: 100.0,
      auto_generate_pios: false,
      auto_mode: 'exact_repeat',
      auto_wave_batch_size: null,
      order_arrival_interval_s: 60.0,
      strategy_name: 'statistical_multi_sku',
      avg_items_needed_per_order: 4.0,
      sku_count_distribution: 'POISSON',
      avg_cases_per_item: 3.0,
      cases_per_item_distribution: 'POISSON',
      simultaneous_items_picked: 2,
      planned_start_lead_time_s: 600.0,
      staging_slack_time_s: 1800.0,
      target_outbound_cubature: 'CUB-EURO-PALLET-STD',
      random_seed: 42,
      custom_options: {},
      exact_orders: [{ lines: [{ item_number: 'SKU-001', cases_needed: 5 }] }],
      exact_wave_queue: [],
      queue_exhausted_behavior: 'stop',
      exact_wave_cursor: 0,
      remaining_exact_waves: 0,
      next_wave_sim_time: null,
      target_cubature: {
        name: 'CUB-EURO-PALLET-STD',
        loading_aid_code: 'EURO',
        max_load_volume_m3: 1.44,
        max_weight_kg: 1000,
      },
      available_items: [],
      snapshot: updatedSnapshot,
    };

    const updateSpy = vi
      .spyOn(api, 'updateOrdersConfig')
      .mockResolvedValueOnce(updatedConfig);
    const timelineSpy = vi.spyOn(api, 'getTimeline').mockResolvedValue({
      profile_id: 'default_warehouse',
      state_id: 'state-uuid-1',
      min_sim_time: 0,
      max_sim_time: 100,
      current_sim_time: 100,
      max_trays: 200,
      target_hours_of_supply: 2.0,
      series: [],
      markers: [],
    });

    const pending = useSimStore.getState().updateOrdersConfig({
      auto_generate_pios: false,
      auto_mode: 'exact_repeat',
      exact_orders: [{ lines: [{ item_number: 'SKU-001', cases_needed: 5 }] }],
    });
    expect(useSimStore.getState().isUpdatingOrdersConfig).toBe(true);
    const res = await pending;

    expect(updateSpy).toHaveBeenCalledWith('default_warehouse', {
      auto_generate_pios: false,
      auto_mode: 'exact_repeat',
      exact_orders: [{ lines: [{ item_number: 'SKU-001', cases_needed: 5 }] }],
    });
    expect(res).toEqual(updatedConfig);
    expect(useSimStore.getState().ordersConfig).toEqual(updatedConfig);
    expect(useSimStore.getState().snapshot).toEqual(updatedSnapshot);
    expect(useSimStore.getState().isUpdatingOrdersConfig).toBe(false);
    expect(useSimStore.getState().dataRevision).toBe(2);
    expect(useSimStore.getState().lastError).toBeNull();
    expect(timelineSpy).toHaveBeenCalledTimes(1);

    // 422 failure resets isUpdatingOrdersConfig, sets lastError, and rethrows
    updateSpy.mockRejectedValueOnce(
      new Error('exact_orders is required when auto_mode="exact_repeat"'),
    );
    await expect(
      useSimStore.getState().updateOrdersConfig({ auto_mode: 'exact_repeat', exact_orders: [] }),
    ).rejects.toThrow('exact_orders is required when auto_mode="exact_repeat"');
    expect(useSimStore.getState().isUpdatingOrdersConfig).toBe(false);
    expect(useSimStore.getState().lastError).toBe(
      'exact_orders is required when auto_mode="exact_repeat"',
    );
  });

  it('loadProfile and rewindToTime clear stale ordersConfig and trigger api.getOrdersConfig', async () => {
    const staleConfig: PIOConfigResponse = {
      profile_id: 'old_profile',
      state_id: 'old-state',
      sim_time: 999.0,
      auto_generate_pios: false,
      auto_mode: 'exact_queue',
      auto_wave_batch_size: null,
      order_arrival_interval_s: 300.0,
      strategy_name: 'statistical_multi_sku',
      avg_items_needed_per_order: 2.0,
      sku_count_distribution: 'FIXED',
      avg_cases_per_item: 2.0,
      cases_per_item_distribution: 'FIXED',
      simultaneous_items_picked: 1,
      planned_start_lead_time_s: 600.0,
      staging_slack_time_s: 1800.0,
      target_outbound_cubature: 'CUB-EURO-PALLET-STD',
      random_seed: 1,
      custom_options: {},
      exact_orders: [],
      exact_wave_queue: [],
      queue_exhausted_behavior: 'stop',
      exact_wave_cursor: 2,
      remaining_exact_waves: 1,
      next_wave_sim_time: null,
      target_cubature: {
        name: 'CUB-EURO-PALLET-STD',
        loading_aid_code: 'EURO',
        max_load_volume_m3: 1.44,
        max_weight_kg: 1000,
      },
      available_items: [],
      snapshot: null,
    };

    const freshProfileConfig: PIOConfigResponse = {
      ...staleConfig,
      profile_id: 'default_warehouse',
      state_id: 'state-uuid-1',
      sim_time: 100.0,
      auto_generate_pios: true,
      auto_mode: 'statistical',
      exact_wave_cursor: 0,
      remaining_exact_waves: 0,
      next_wave_sim_time: 220.0,
    };

    const rewoundConfig: PIOConfigResponse = {
      ...freshProfileConfig,
      sim_time: 30.0,
      next_wave_sim_time: 150.0,
    };

    useSimStore.setState({ ordersConfig: staleConfig });

    vi.spyOn(api, 'loadProfile').mockResolvedValueOnce(mockSnapshot);
    vi.spyOn(api, 'getTimeline').mockResolvedValue({
      profile_id: 'default_warehouse',
      state_id: 'state-uuid-1',
      min_sim_time: 0,
      max_sim_time: 100,
      current_sim_time: 100,
      max_trays: 200,
      target_hours_of_supply: 2.0,
      series: [],
      markers: [],
    });

    let resolveProfileConfig!: (val: PIOConfigResponse) => void;
    const profileConfigPromise = new Promise<PIOConfigResponse>((resolve) => {
      resolveProfileConfig = resolve;
    });
    const getOrdersSpy = vi
      .spyOn(api, 'getOrdersConfig')
      .mockReturnValueOnce(profileConfigPromise);

    await useSimStore.getState().loadProfile('default_warehouse');

    // Immediately cleared before new config resolves
    expect(useSimStore.getState().ordersConfig).toBeNull();
    expect(getOrdersSpy).toHaveBeenCalledWith('default_warehouse');

    resolveProfileConfig(freshProfileConfig);
    await vi.waitFor(() => {
      expect(useSimStore.getState().ordersConfig).toEqual(freshProfileConfig);
    });

    // Now test rewindToTime clears stale config and triggers getOrdersConfig
    vi.spyOn(api, 'controlSimulation').mockResolvedValueOnce({
      ...mockSnapshot,
      sim_time: 30.0,
      mode: 'LIVE',
    });
    let resolveRewoundConfig!: (val: PIOConfigResponse) => void;
    const rewoundConfigPromise = new Promise<PIOConfigResponse>((resolve) => {
      resolveRewoundConfig = resolve;
    });
    getOrdersSpy.mockReturnValueOnce(rewoundConfigPromise);

    await useSimStore.getState().rewindToTime(30.0);
    expect(useSimStore.getState().ordersConfig).toBeNull();
    expect(getOrdersSpy).toHaveBeenCalledTimes(2);

    resolveRewoundConfig(rewoundConfig);
    await vi.waitFor(() => {
      expect(useSimStore.getState().ordersConfig).toEqual(rewoundConfig);
    });
  });

  it('setOrderModalOpen routes orderModalTab to auto and resets to manual on close', () => {
    expect(useSimStore.getState().isOrderModalOpen).toBe(false);
    expect(useSimStore.getState().orderModalTab).toBe('manual');

    useSimStore.getState().setOrderModalOpen(true, 'auto');
    expect(useSimStore.getState().isOrderModalOpen).toBe(true);
    expect(useSimStore.getState().orderModalTab).toBe('auto');

    useSimStore.getState().setOrderModalOpen(false);
    expect(useSimStore.getState().isOrderModalOpen).toBe(false);
    expect(useSimStore.getState().orderModalTab).toBe('manual');

    useSimStore.getState().setOrderModalOpen(true);
    expect(useSimStore.getState().isOrderModalOpen).toBe(true);
    expect(useSimStore.getState().orderModalTab).toBe('manual');
  });

  it('createNewSavestate creates a t=0 genesis state, resets stale caches, reconnects WS, and refreshes profiles', async () => {
    const genesisSnapshot: WarehouseSnapshotPayload = {
      ...mockSnapshot,
      state_id: 'state-genesis-new',
      state_name: 'Fresh Run',
      run_status: 'INITIALIZED',
      sim_time: 0.0,
      sim_time_formatted: '00:00:00',
    };
    const updatedProfiles: ProfileWithStatesDTO[] = [
      {
        profile_name: 'default_warehouse',
        active_state_id: 'state-genesis-new',
        saved_states: [
          {
            state_id: 'state-genesis-new',
            state_name: 'Fresh Run',
            sim_time: 0.0,
            status: 'INITIALIZED',
            created_at: '2026-11-20T12:00:00Z',
            updated_at: '2026-11-20T12:00:00Z',
            master_seed: 0,
            checkpoints: [],
          },
        ],
      },
    ];
    const staleTimeline: TimelineResponse = {
      profile_id: 'default_warehouse',
      state_id: 'old-state',
      min_sim_time: 0,
      max_sim_time: 100,
      current_sim_time: 100,
      max_trays: 200,
      target_hours_of_supply: 2.0,
      series: [],
      markers: [],
    };

    useSimStore.setState({
      activeProfileId: 'default_warehouse',
      activeStateId: 'old-state',
      mode: 'REPLAY',
      replaySimTime: 42.0,
      isReplayPlaying: true,
      timelineData: staleTimeline,
      dataRevision: 2,
      selectedEntityId: 'RS-01',
      selectedEntityType: 'STATION',
    });

    const loadSpy = vi.spyOn(api, 'loadProfile').mockResolvedValueOnce(genesisSnapshot);
    const getProfilesSpy = vi.spyOn(api, 'getProfiles').mockResolvedValueOnce(updatedProfiles);
    const getTimelineSpy = vi.spyOn(api, 'getTimeline').mockResolvedValueOnce({
      ...staleTimeline,
      state_id: 'state-genesis-new',
      max_sim_time: 0,
      current_sim_time: 0,
    });
    const getOrdersSpy = vi.spyOn(api, 'getOrdersConfig').mockRejectedValueOnce(new Error('ignore'));
    const listCkptsSpy = vi.spyOn(api, 'listCheckpoints').mockResolvedValueOnce([]);

    const result = await useSimStore.getState().createNewSavestate('default_warehouse', {
      newStateName: 'Fresh Run',
      masterSeed: 0,
    });

    expect(result).toEqual(genesisSnapshot);
    expect(loadSpy).toHaveBeenCalledWith({
      profile_name: 'default_warehouse',
      create_new: true,
      new_state_name: 'Fresh Run',
      master_seed: 0,
    });
    expect(getProfilesSpy).toHaveBeenCalledTimes(1);
    expect(getTimelineSpy).toHaveBeenCalled();
    expect(getOrdersSpy).toHaveBeenCalled();
    expect(listCkptsSpy).toHaveBeenCalledWith('default_warehouse', 'state-genesis-new');

    const state = useSimStore.getState();
    expect(state.activeStateId).toBe('state-genesis-new');
    expect(state.snapshot).toEqual(genesisSnapshot);
    expect(state.mode).toBe('LIVE');
    expect(state.replaySimTime).toBeNull();
    expect(state.isReplayPlaying).toBe(false);
    expect(state.selectedEntityId).toBeNull();
    expect(state.dataRevision).toBe(3);
    expect(state.profiles).toEqual(updatedProfiles);
    expect(MockWebSocketForStore.instances).toHaveLength(1);
    expect(MockWebSocketForStore.instances[0].url).toContain('state_id=state-genesis-new');

    // Error propagation sets lastError and rethrows
    loadSpy.mockRejectedValueOnce(new Error('Profile config invalid'));
    await expect(
      useSimStore.getState().createNewSavestate('default_warehouse'),
    ).rejects.toThrow('Profile config invalid');
    expect(useSimStore.getState().lastError).toBe('Profile config invalid');
  });

  it('loadProfile supports checkpoint branching options and updates profiles', async () => {
    const branchedSnapshot: WarehouseSnapshotPayload = {
      ...mockSnapshot,
      state_id: 'state-branch-ckpt',
      state_name: 'Branch From Checkpoint',
      sim_time: 55.0,
    };
    const updatedProfiles: ProfileWithStatesDTO[] = [
      {
        profile_name: 'default_warehouse',
        active_state_id: 'state-branch-ckpt',
        saved_states: [],
      },
    ];

    const loadSpy = vi.spyOn(api, 'loadProfile').mockResolvedValueOnce(branchedSnapshot);
    const profilesSpy = vi.spyOn(api, 'getProfiles').mockResolvedValueOnce(updatedProfiles);
    vi.spyOn(api, 'getTimeline').mockResolvedValueOnce({
      profile_id: 'default_warehouse',
      state_id: 'state-branch-ckpt',
      min_sim_time: 0,
      max_sim_time: 55,
      current_sim_time: 55,
      max_trays: 200,
      target_hours_of_supply: 2.0,
      series: [],
      markers: [],
    });
    vi.spyOn(api, 'listCheckpoints').mockResolvedValueOnce([]);

    await useSimStore.getState().loadProfile('default_warehouse', {
      checkpointId: 'ckpt-42',
      newStateName: 'Branch From Checkpoint',
    });

    expect(loadSpy).toHaveBeenCalledWith({
      profile_name: 'default_warehouse',
      checkpoint_id: 'ckpt-42',
      new_state_name: 'Branch From Checkpoint',
    });
    expect(profilesSpy).toHaveBeenCalledTimes(1);
    expect(useSimStore.getState().activeStateId).toBe('state-branch-ckpt');
    expect(useSimStore.getState().profiles).toEqual(updatedProfiles);
    expect(MockWebSocketForStore.instances[0].url).toContain('state_id=state-branch-ckpt');
  });

  it('createCheckpoint updates snapshot in LIVE mode, preserves REPLAY snapshot and mode in REPLAY mode, and handles errors', async () => {
    await expect(
      useSimStore.getState().createCheckpoint({ checkpointName: 'no-profile' }),
    ).rejects.toThrow('Cannot create checkpoint: no active profile.');

    vi.spyOn(api, 'loadProfile').mockResolvedValue(mockSnapshot);
    await useSimStore.getState().loadProfile('default_warehouse');

    const liveCheckpoint: CheckpointSummaryDTO = {
      checkpoint_id: 'ckpt-live-1',
      active_state_id: 'state-uuid-1',
      snapshot_state_id: 'snap-state-1',
      checkpoint_name: 'Live Save',
      checkpoint_type: 'MANUAL',
      sim_time: 100.0,
      event_seq_at_snapshot: 120,
      state_digest: 'digest-live',
      created_at: '2026-11-20T12:01:00Z',
    };
    const autoPausedLiveSnapshot: WarehouseSnapshotPayload = {
      ...mockSnapshot,
      run_status: 'PAUSED',
      sim_time: 100.0,
    };
    const updatedProfiles: ProfileWithStatesDTO[] = [
      {
        profile_name: 'default_warehouse',
        active_state_id: 'state-uuid-1',
        saved_states: [],
      },
    ];

    let resolveCreate!: (val: {
      checkpoint: CheckpointSummaryDTO;
      snapshot: WarehouseSnapshotPayload;
    }) => void;
    const deferredCreate = new Promise<{
      checkpoint: CheckpointSummaryDTO;
      snapshot: WarehouseSnapshotPayload;
    }>((resolve) => {
      resolveCreate = resolve;
    });

    const createCkptSpy = vi
      .spyOn(api, 'createCheckpoint')
      .mockReturnValueOnce(deferredCreate);
    const timelineSpy = vi.spyOn(api, 'getTimeline').mockResolvedValue({
      profile_id: 'default_warehouse',
      state_id: 'state-uuid-1',
      min_sim_time: 0,
      max_sim_time: 100,
      current_sim_time: 100,
      max_trays: 200,
      target_hours_of_supply: 2.0,
      series: [],
      markers: [],
    });
    const listCkptsSpy = vi
      .spyOn(api, 'listCheckpoints')
      .mockResolvedValue([liveCheckpoint]);
    const getProfilesSpy = vi
      .spyOn(api, 'getProfiles')
      .mockResolvedValue(updatedProfiles);

    // 1. LIVE mode updates snapshot & toggles isSavingState
    const pendingLive = useSimStore
      .getState()
      .createCheckpoint({ checkpointName: 'Live Save' });
    expect(useSimStore.getState().isSavingState).toBe(true);

    resolveCreate({
      checkpoint: liveCheckpoint,
      snapshot: autoPausedLiveSnapshot,
    });
    const returnedLiveCkpt = await pendingLive;

    expect(returnedLiveCkpt).toEqual(liveCheckpoint);
    expect(createCkptSpy).toHaveBeenCalledWith('default_warehouse', {
      checkpoint_name: 'Live Save',
    });
    expect(useSimStore.getState().isSavingState).toBe(false);
    expect(useSimStore.getState().snapshot).toEqual(autoPausedLiveSnapshot);
    expect(useSimStore.getState().profiles).toEqual(updatedProfiles);
    expect(timelineSpy).toHaveBeenCalled();
    expect(listCkptsSpy).toHaveBeenCalled();
    expect(getProfilesSpy).toHaveBeenCalled();

    // 2. REPLAY mode preserves REPLAY snapshot, mode, and replaySimTime!
    const replaySnapshot: WarehouseSnapshotPayload = {
      ...mockSnapshot,
      mode: 'REPLAY',
      sim_time: 45.0,
      sim_time_formatted: '00:00:45',
    };
    const backendLiveResponseSnapshot: WarehouseSnapshotPayload = {
      ...mockSnapshot,
      mode: 'LIVE',
      run_status: 'PAUSED',
      sim_time: 180.0,
      sim_time_formatted: '00:03:00',
    };
    const replayCheckpoint: CheckpointSummaryDTO = {
      ...liveCheckpoint,
      checkpoint_id: 'ckpt-replay-45',
      checkpoint_name: 'Replay @ 45s',
      sim_time: 45.0,
    };

    useSimStore.setState({
      mode: 'REPLAY',
      replaySimTime: 45.0,
      snapshot: replaySnapshot,
    });

    createCkptSpy.mockResolvedValueOnce({
      checkpoint: replayCheckpoint,
      snapshot: backendLiveResponseSnapshot,
    });

    const returnedReplayCkpt = await useSimStore
      .getState()
      .createCheckpoint({ checkpointName: 'Replay @ 45s' });

    expect(returnedReplayCkpt).toEqual(replayCheckpoint);
    expect(createCkptSpy).toHaveBeenLastCalledWith('default_warehouse', {
      checkpoint_name: 'Replay @ 45s',
      target_sim_time: 45.0,
    });
    const replayState = useSimStore.getState();
    expect(replayState.mode).toBe('REPLAY');
    expect(replayState.replaySimTime).toBe(45.0);
    expect(replayState.snapshot).toEqual(replaySnapshot);
    expect(replayState.isSavingState).toBe(false);

    // 3. API failure resets isSavingState, sets lastError, and rethrows
    createCkptSpy.mockRejectedValueOnce(new Error('Checkpoint target invalid'));
    await expect(
      useSimStore.getState().createCheckpoint({ checkpointName: 'Bad' }),
    ).rejects.toThrow('Checkpoint target invalid');
    expect(useSimStore.getState().isSavingState).toBe(false);
    expect(useSimStore.getState().lastError).toBe('Checkpoint target invalid');
  });

  it('branchFromCheckpoint handles activate=true, activate=false, and failure states cleanly', async () => {
    await expect(
      useSimStore.getState().branchFromCheckpoint('ckpt-1'),
    ).rejects.toThrow('Cannot branch checkpoint: no active profile.');

    vi.spyOn(api, 'loadProfile').mockResolvedValueOnce(mockSnapshot);
    await useSimStore.getState().loadProfile('default_warehouse');

    const initialWs = MockWebSocketForStore.instances[0];
    useSimStore.setState({
      mode: 'REPLAY',
      replaySimTime: 45.0,
      isReplayPlaying: true,
      zoneDetail: {
        profile_id: 'default_warehouse',
        state_id: 'state-uuid-1',
        sim_time: 45,
        sim_time_formatted: '00:00:45',
        zone_id: 'ZONE_1_HIGH_BAY',
        zone_name: 'High Bay',
        metrics: {},
        sku_breakdown: [],
        stationary_lus: [],
        total_lus_count: 0,
        stations: [],
        inbound_queues: [],
        outbound_queues: [],
        extra: {},
      },
      orderTimeline: {
        profile_id: 'default_warehouse',
        state_id: 'state-uuid-1',
        current_sim_time: 45,
        total_orders: 0,
        filtered_orders_count: 0,
        counts_by_stage: {},
        orders: [],
      },
      ordersConfig: {
        profile_id: 'default_warehouse',
        state_id: 'state-uuid-1',
        sim_time: 45,
        auto_generate_pios: true,
        auto_mode: 'statistical',
        auto_wave_batch_size: null,
        order_arrival_interval_s: 120,
        strategy_name: 'statistical_multi_sku',
        avg_items_needed_per_order: 2,
        sku_count_distribution: 'POISSON',
        avg_cases_per_item: 2,
        cases_per_item_distribution: 'POISSON',
        simultaneous_items_picked: 1,
        planned_start_lead_time_s: 600,
        staging_slack_time_s: 1800,
        target_outbound_cubature: 'CUB-EURO-PALLET-STD',
        random_seed: 1,
        custom_options: {},
        exact_orders: [],
        exact_wave_queue: [],
        queue_exhausted_behavior: 'stop',
        exact_wave_cursor: 0,
        remaining_exact_waves: 0,
        next_wave_sim_time: null,
        target_cubature: {
          name: 'CUB-EURO-PALLET-STD',
          loading_aid_code: 'EURO',
          max_load_volume_m3: 1.44,
          max_weight_kg: 1000,
        },
        available_items: [],
      },
    });

    const branchedSnapshot: WarehouseSnapshotPayload = {
      ...mockSnapshot,
      state_id: 'state-branch-1',
      state_name: 'Experiment A',
      mode: 'LIVE',
      run_status: 'PAUSED',
      sim_time: 45.0,
    };
    const branchResponse: BranchStateResponse = {
      state: {
        state_id: 'state-branch-1',
        profile_name: 'default_warehouse',
        state_name: 'Experiment A',
        sim_time: 45.0,
        speed_multiplier: 1.0,
        status: 'PAUSED',
        hours_of_supply: 2.0,
        master_seed: 42,
        state_digest: 'digest-branch-1',
        created_at: '2026-11-20T12:05:00Z',
        updated_at: '2026-11-20T12:05:00Z',
        parent_state_id: 'state-uuid-1',
        parent_checkpoint_id: 'ckpt-45',
      },
      source_checkpoint_id: 'ckpt-45',
      snapshot: branchedSnapshot,
    };
    const profilesWithBranch: ProfileWithStatesDTO[] = [
      {
        profile_name: 'default_warehouse',
        active_state_id: 'state-branch-1',
        saved_states: [],
      },
    ];

    const branchSpy = vi
      .spyOn(api, 'branchFromCheckpoint')
      .mockResolvedValueOnce(branchResponse);
    const profilesSpy = vi
      .spyOn(api, 'getProfiles')
      .mockResolvedValueOnce(profilesWithBranch);
    vi.spyOn(api, 'getTimeline').mockResolvedValue({
      profile_id: 'default_warehouse',
      state_id: 'state-branch-1',
      min_sim_time: 0,
      max_sim_time: 45,
      current_sim_time: 45,
      max_trays: 200,
      target_hours_of_supply: 2.0,
      series: [],
      markers: [],
    });
    vi.spyOn(api, 'listCheckpoints').mockResolvedValue([]);

    const revisionBefore = useSimStore.getState().dataRevision;
    const res = await useSimStore
      .getState()
      .branchFromCheckpoint('ckpt-45', { newStateName: 'Experiment A' });

    expect(res).toEqual(branchResponse);
    expect(branchSpy).toHaveBeenCalledWith('default_warehouse', 'ckpt-45', {
      new_state_name: 'Experiment A',
      activate: true,
    });
    expect(profilesSpy).toHaveBeenCalledTimes(1);

    const stateAfterActivate = useSimStore.getState();
    expect(stateAfterActivate.activeStateId).toBe('state-branch-1');
    expect(stateAfterActivate.snapshot).toEqual(branchedSnapshot);
    expect(stateAfterActivate.mode).toBe('LIVE');
    expect(stateAfterActivate.replaySimTime).toBeNull();
    expect(stateAfterActivate.isReplayPlaying).toBe(false);
    expect(stateAfterActivate.zoneDetail).toBeNull();
    expect(stateAfterActivate.orderTimeline).toBeNull();
    expect(stateAfterActivate.ordersConfig).toBeNull();
    expect(stateAfterActivate.dataRevision).toBe(revisionBefore + 1);
    expect(stateAfterActivate.isBranchingState).toBe(false);
    expect(stateAfterActivate.profiles).toEqual(profilesWithBranch);
    expect(MockWebSocketForStore.instances).toHaveLength(2);
    expect(MockWebSocketForStore.instances[1].url).toContain('state_id=state-branch-1');
    expect(initialWs.readyState).toBe(MockWebSocketForStore.CLOSED);

    // 2. activate=false creates branch in profiles without changing activeStateId, snapshot, or WS
    const inactiveBranchResponse: BranchStateResponse = {
      ...branchResponse,
      state: {
        ...branchResponse.state,
        state_id: 'state-branch-bg',
        state_name: 'Background Branch',
      },
      snapshot: {
        ...branchedSnapshot,
        state_id: 'state-branch-bg',
        state_name: 'Background Branch',
      },
    };
    const updatedProfilesBg: ProfileWithStatesDTO[] = [
      {
        profile_name: 'default_warehouse',
        active_state_id: 'state-branch-1',
        saved_states: [
          {
            state_id: 'state-branch-bg',
            state_name: 'Background Branch',
            sim_time: 45.0,
            status: 'PAUSED',
            created_at: '2026-11-20T12:06:00Z',
            updated_at: '2026-11-20T12:06:00Z',
            parent_state_id: 'state-branch-1',
            parent_checkpoint_id: 'ckpt-45',
            checkpoints: [],
          },
        ],
      },
    ];
    branchSpy.mockResolvedValueOnce(inactiveBranchResponse);
    profilesSpy.mockResolvedValueOnce(updatedProfilesBg);

    await useSimStore.getState().branchFromCheckpoint('ckpt-45', {
      newStateName: 'Background Branch',
      activate: false,
    });

    expect(branchSpy).toHaveBeenLastCalledWith('default_warehouse', 'ckpt-45', {
      new_state_name: 'Background Branch',
      activate: false,
    });
    expect(useSimStore.getState().activeStateId).toBe('state-branch-1');
    expect(useSimStore.getState().snapshot).toEqual(branchedSnapshot);
    expect(useSimStore.getState().profiles).toEqual(updatedProfilesBg);
    expect(MockWebSocketForStore.instances).toHaveLength(2);

    // 3. Error resets isBranchingState and sets lastError
    branchSpy.mockRejectedValueOnce(new Error('Checkpoint not found'));
    await expect(
      useSimStore.getState().branchFromCheckpoint('missing-ckpt'),
    ).rejects.toThrow('Checkpoint not found');
    expect(useSimStore.getState().isBranchingState).toBe(false);
    expect(useSimStore.getState().lastError).toBe('Checkpoint not found');
  });

  it('branchAtTime calls api.branchAtTime, activates branched state, reconnects WS, and clears REPLAY state', async () => {
    await expect(useSimStore.getState().branchAtTime(30.0)).rejects.toThrow(
      'Cannot branch at time: no active profile.',
    );

    vi.spyOn(api, 'loadProfile').mockResolvedValueOnce(mockSnapshot);
    await useSimStore.getState().loadProfile('default_warehouse');

    useSimStore.setState({
      mode: 'REPLAY',
      replaySimTime: 30.0,
      isReplayPlaying: true,
    });

    const branchedSnapshot: WarehouseSnapshotPayload = {
      ...mockSnapshot,
      state_id: 'state-branch-t30',
      state_name: 'Branch @ 30s',
      mode: 'LIVE',
      sim_time: 30.0,
    };
    const branchRes: BranchStateResponse = {
      state: {
        state_id: 'state-branch-t30',
        profile_name: 'default_warehouse',
        state_name: 'Branch @ 30s',
        sim_time: 30.0,
        speed_multiplier: 1.0,
        status: 'PAUSED',
        hours_of_supply: 2.0,
        master_seed: 42,
        state_digest: 'digest-t30',
        created_at: '2026-11-20T12:10:00Z',
        updated_at: '2026-11-20T12:10:00Z',
        parent_state_id: 'state-uuid-1',
        parent_checkpoint_id: 'ckpt-t30',
      },
      source_checkpoint_id: 'ckpt-t30',
      snapshot: branchedSnapshot,
    };

    const branchAtTimeSpy = vi
      .spyOn(api, 'branchAtTime')
      .mockResolvedValueOnce(branchRes);
    vi.spyOn(api, 'getProfiles').mockResolvedValueOnce([]);
    vi.spyOn(api, 'getTimeline').mockResolvedValue({
      profile_id: 'default_warehouse',
      state_id: 'state-branch-t30',
      min_sim_time: 0,
      max_sim_time: 30,
      current_sim_time: 30,
      max_trays: 200,
      target_hours_of_supply: 2.0,
      series: [],
      markers: [],
    });
    vi.spyOn(api, 'listCheckpoints').mockResolvedValue([]);

    const revisionBefore = useSimStore.getState().dataRevision;
    const res = await useSimStore.getState().branchAtTime(30.0, {
      newStateName: 'Branch @ 30s',
      checkpointName: 'Fork Point 30s',
    });

    expect(res).toEqual(branchRes);
    expect(branchAtTimeSpy).toHaveBeenCalledWith('default_warehouse', {
      target_sim_time: 30.0,
      new_state_name: 'Branch @ 30s',
      checkpoint_name: 'Fork Point 30s',
      activate: true,
    });

    const state = useSimStore.getState();
    expect(state.activeStateId).toBe('state-branch-t30');
    expect(state.snapshot).toEqual(branchedSnapshot);
    expect(state.mode).toBe('LIVE');
    expect(state.replaySimTime).toBeNull();
    expect(state.isReplayPlaying).toBe(false);
    expect(state.dataRevision).toBe(revisionBefore + 1);
    expect(state.isBranchingState).toBe(false);
    expect(MockWebSocketForStore.instances).toHaveLength(2);
    expect(MockWebSocketForStore.instances[1].url).toContain('state_id=state-branch-t30');
  });

  it('fetchCheckpoints populates checkpoints for active state and ignores stale mid-flight responses', async () => {
    const listSpy = vi.spyOn(api, 'listCheckpoints');
    expect(await useSimStore.getState().fetchCheckpoints()).toEqual([]);
    expect(listSpy).not.toHaveBeenCalled();

    const ckptsState1: CheckpointSummaryDTO[] = [
      {
        checkpoint_id: 'ckpt-s1',
        active_state_id: 'state-uuid-1',
        snapshot_state_id: 'snap-s1',
        checkpoint_name: 'S1 Checkpoint',
        checkpoint_type: 'MANUAL',
        sim_time: 50.0,
        event_seq_at_snapshot: 10,
        state_digest: 'd1',
        created_at: '2026-11-20T12:00:00Z',
      },
    ];

    useSimStore.setState({
      activeProfileId: 'default_warehouse',
      activeStateId: 'state-uuid-1',
    });
    listSpy.mockResolvedValueOnce(ckptsState1);

    const fetched = await useSimStore.getState().fetchCheckpoints();
    expect(fetched).toEqual(ckptsState1);
    expect(useSimStore.getState().checkpoints).toEqual(ckptsState1);

    // Mid-flight state change must ignore stale response
    let resolveStale!: (value: CheckpointSummaryDTO[]) => void;
    const stalePromise = new Promise<CheckpointSummaryDTO[]>((resolve) => {
      resolveStale = resolve;
    });
    listSpy.mockReturnValueOnce(stalePromise);

    const inFlight = useSimStore.getState().fetchCheckpoints();
    useSimStore.setState({ activeStateId: 'state-uuid-2', checkpoints: [] });

    resolveStale(ckptsState1);
    await inFlight;
    expect(useSimStore.getState().checkpoints).toEqual([]);

    // Silent vs non-silent error handling
    listSpy.mockRejectedValueOnce(new Error('Silent error'));
    await useSimStore.getState().fetchCheckpoints(undefined, { silent: true });
    expect(useSimStore.getState().lastError).toBeNull();

    listSpy.mockRejectedValueOnce(new Error('Checkpoints unavailable'));
    await useSimStore.getState().fetchCheckpoints();
    expect(useSimStore.getState().lastError).toBe('Checkpoints unavailable');
  });

  it('setReplayTimelineOpen and toggleReplayTimeline control drawer state and reset on reset()', () => {
    expect(useSimStore.getState().isReplayTimelineOpen).toBe(false);

    useSimStore.getState().setReplayTimelineOpen(true);
    expect(useSimStore.getState().isReplayTimelineOpen).toBe(true);

    useSimStore.getState().toggleReplayTimeline();
    expect(useSimStore.getState().isReplayTimelineOpen).toBe(false);

    useSimStore.getState().toggleReplayTimeline();
    expect(useSimStore.getState().isReplayTimelineOpen).toBe(true);

    useSimStore.getState().reset();
    expect(useSimStore.getState().isReplayTimelineOpen).toBe(false);
  });

  it('WebSocket onSnapshot synchronizes state_id changes and REPLAY -> LIVE transitions cleanly', async () => {
    vi.spyOn(api, 'loadProfile').mockResolvedValueOnce(mockSnapshot);
    await useSimStore.getState().loadProfile('default_warehouse');

    const ws = MockWebSocketForStore.instances[0];

    // 1. REPLAY -> LIVE transition clears replaySimTime & isReplayPlaying without resetting state
    useSimStore.setState({
      mode: 'REPLAY',
      replaySimTime: 40.0,
      isReplayPlaying: true,
    });
    const revisionBeforeExit = useSimStore.getState().dataRevision;

    ws.simulateSnapshot({
      ...mockSnapshot,
      mode: 'LIVE',
      sim_time: 105.0,
    });

    expect(useSimStore.getState().mode).toBe('LIVE');
    expect(useSimStore.getState().replaySimTime).toBeNull();
    expect(useSimStore.getState().isReplayPlaying).toBe(false);
    expect(useSimStore.getState().snapshot?.sim_time).toBe(105.0);
    expect(useSimStore.getState().dataRevision).toBe(revisionBeforeExit);

    // 2. Backend-driven state_id switch clears stale caches, increments dataRevision, and refreshes
    useSimStore.setState({
      mode: 'REPLAY',
      replaySimTime: 25.0,
      isReplayPlaying: true,
      selectedEntityId: 'LU-OLD',
      selectedEntityType: 'LU',
      zoneDetail: {
        profile_id: 'default_warehouse',
        state_id: 'state-uuid-1',
        sim_time: 105,
        sim_time_formatted: '00:01:45',
        zone_id: 'ZONE_1_HIGH_BAY',
        zone_name: 'High Bay',
        metrics: {},
        sku_breakdown: [],
        stationary_lus: [],
        total_lus_count: 0,
        stations: [],
        inbound_queues: [],
        outbound_queues: [],
        extra: {},
      },
      orderTimeline: {
        profile_id: 'default_warehouse',
        state_id: 'state-uuid-1',
        current_sim_time: 105,
        total_orders: 0,
        filtered_orders_count: 0,
        counts_by_stage: {},
        orders: [],
      },
      ordersConfig: {
        profile_id: 'default_warehouse',
        state_id: 'state-uuid-1',
        sim_time: 105,
        auto_generate_pios: true,
        auto_mode: 'statistical',
        auto_wave_batch_size: null,
        order_arrival_interval_s: 120,
        strategy_name: 'statistical_multi_sku',
        avg_items_needed_per_order: 2,
        sku_count_distribution: 'POISSON',
        avg_cases_per_item: 2,
        cases_per_item_distribution: 'POISSON',
        simultaneous_items_picked: 1,
        planned_start_lead_time_s: 600,
        staging_slack_time_s: 1800,
        target_outbound_cubature: 'CUB-EURO-PALLET-STD',
        random_seed: 1,
        custom_options: {},
        exact_orders: [],
        exact_wave_queue: [],
        queue_exhausted_behavior: 'stop',
        exact_wave_cursor: 0,
        remaining_exact_waves: 0,
        next_wave_sim_time: null,
        target_cubature: {
          name: 'CUB-EURO-PALLET-STD',
          loading_aid_code: 'EURO',
          max_load_volume_m3: 1.44,
          max_weight_kg: 1000,
        },
        available_items: [],
      },
      timelineData: {
        profile_id: 'default_warehouse',
        state_id: 'state-uuid-1',
        min_sim_time: 0,
        max_sim_time: 105,
        current_sim_time: 105,
        max_trays: 200,
        target_hours_of_supply: 2.0,
        series: [],
        markers: [],
      },
    });

    const timelineSpy = vi.spyOn(api, 'getTimeline').mockResolvedValueOnce({
      profile_id: 'default_warehouse',
      state_id: 'state-uuid-2',
      min_sim_time: 0,
      max_sim_time: 50,
      current_sim_time: 50,
      max_trays: 200,
      target_hours_of_supply: 2.0,
      series: [],
      markers: [],
    });
    const ordersConfigSpy = vi
      .spyOn(api, 'getOrdersConfig')
      .mockRejectedValueOnce(new Error('ignore'));
    const listCkptsSpy = vi.spyOn(api, 'listCheckpoints').mockResolvedValueOnce([]);
    const getProfilesSpy = vi.spyOn(api, 'getProfiles').mockResolvedValueOnce([]);

    const switchedSnapshot: WarehouseSnapshotPayload = {
      ...mockSnapshot,
      state_id: 'state-uuid-2',
      state_name: 'Switched Branch',
      mode: 'LIVE',
      sim_time: 50.0,
    };
    ws.simulateSnapshot(switchedSnapshot);

    const switchedState = useSimStore.getState();
    expect(switchedState.activeStateId).toBe('state-uuid-2');
    expect(switchedState.snapshot).toEqual(switchedSnapshot);
    expect(switchedState.mode).toBe('LIVE');
    expect(switchedState.replaySimTime).toBeNull();
    expect(switchedState.isReplayPlaying).toBe(false);
    expect(switchedState.selectedEntityId).toBeNull();
    expect(switchedState.zoneDetail).toBeNull();
    expect(switchedState.orderTimeline).toBeNull();
    expect(switchedState.ordersConfig).toBeNull();
    expect(switchedState.dataRevision).toBe(revisionBeforeExit + 1);

    await vi.waitFor(() => {
      expect(timelineSpy).toHaveBeenCalledWith('default_warehouse', 'state-uuid-2', undefined);
      expect(ordersConfigSpy).toHaveBeenCalledWith('default_warehouse');
      expect(listCkptsSpy).toHaveBeenCalledWith('default_warehouse', 'state-uuid-2');
      expect(getProfilesSpy).toHaveBeenCalled();
    });
  });

  it('initializes statistics state cleanly and fetchStatistics forwards options including simTime: 0', async () => {
    expect(useSimStore.getState().statistics).toBeNull();
    expect(useSimStore.getState().isLoadingStatistics).toBe(false);

    const getStatsSpy = vi.spyOn(api, 'getStatistics');
    expect(await useSimStore.getState().fetchStatistics()).toBeNull();
    expect(getStatsSpy).not.toHaveBeenCalled();

    useSimStore.setState({
      activeProfileId: 'default_warehouse',
      activeStateId: 'state-uuid-1',
    });

    let resolveStats!: (value: SimulationStatisticsResponse) => void;
    const pendingStats = new Promise<SimulationStatisticsResponse>((resolve) => {
      resolveStats = resolve;
    });
    getStatsSpy.mockReturnValueOnce(pendingStats);

    const mockStats: SimulationStatisticsResponse = {
      profile_id: 'default_warehouse',
      state_id: 'state-uuid-1',
      sim_time: 0,
      mode: 'REPLAY',
      current: {
        high_bay_pallets_total: 40,
        high_bay_pallets_by_item: { 'SKU-1001': 40 },
        scp_reserve_cases_total: 120,
        scp_reserve_cases_by_item: { 'SKU-1001': 120 },
        active_repacking_stations: 1,
        active_tpos: 2,
        active_picking_stations: 1,
      },
      min_sim_time: 0,
      max_sim_time: 100,
      series: [
        {
          sim_time: 0,
          scp_reserve_trays: 12,
          scp_reserve_utilization_pct: 10,
          hours_of_supply: 2.0,
          high_bay_pallets_total: 40,
          high_bay_pallets_by_item: { 'SKU-1001': 40 },
          scp_reserve_cases_total: 120,
          scp_reserve_cases_by_item: { 'SKU-1001': 120 },
          active_repacking_stations: 1,
          active_tpos: 2,
          active_picking_stations: 1,
        },
      ],
      markers: [],
    };

    const fetchPromise = useSimStore
      .getState()
      .fetchStatistics({ simTime: 0, maxPoints: 250 });

    expect(useSimStore.getState().isLoadingStatistics).toBe(true);
    expect(getStatsSpy).toHaveBeenCalledWith('default_warehouse', {
      stateId: 'state-uuid-1',
      simTime: 0,
      maxPoints: 250,
    });

    resolveStats(mockStats);
    const result = await fetchPromise;

    expect(result).toEqual(mockStats);
    expect(useSimStore.getState().statistics).toEqual(mockStats);
    expect(useSimStore.getState().isLoadingStatistics).toBe(false);
    expect(useSimStore.getState().lastError).toBeNull();
  });

  it('fetchStatistics drops stale responses across loadProfile, branchFromCheckpoint, reset, and newer requests', async () => {
    const staleStats: SimulationStatisticsResponse = {
      profile_id: 'default_warehouse',
      state_id: 'state-uuid-1',
      sim_time: 50,
      mode: 'LIVE',
      current: {
        high_bay_pallets_total: 99,
        high_bay_pallets_by_item: {},
        scp_reserve_cases_total: 99,
        scp_reserve_cases_by_item: {},
        active_repacking_stations: 1,
        active_tpos: 1,
        active_picking_stations: 1,
      },
      min_sim_time: 0,
      max_sim_time: 50,
      series: [],
      markers: [],
    };
    const newerStats: SimulationStatisticsResponse = {
      ...staleStats,
      state_id: 'state-uuid-2',
      sim_time: 120,
      current: {
        ...staleStats.current,
        high_bay_pallets_total: 55,
      },
    };

    vi.spyOn(api, 'getTimeline').mockResolvedValue({
      profile_id: 'default_warehouse',
      state_id: 'state-uuid-2',
      min_sim_time: 0,
      max_sim_time: 120,
      current_sim_time: 120,
      max_trays: 200,
      target_hours_of_supply: 2.0,
      series: [],
      markers: [],
    });
    vi.spyOn(api, 'getOrdersConfig').mockRejectedValue(new Error('ignore'));
    vi.spyOn(api, 'listCheckpoints').mockResolvedValue([]);
    vi.spyOn(api, 'getProfiles').mockResolvedValue([]);

    // 1. loadProfile invalidates in-flight fetchStatistics
    useSimStore.setState({
      activeProfileId: 'default_warehouse',
      activeStateId: 'state-uuid-1',
    });

    let resolve1!: (val: SimulationStatisticsResponse) => void;
    const p1 = new Promise<SimulationStatisticsResponse>((r) => {
      resolve1 = r;
    });
    const getStatsSpy = vi.spyOn(api, 'getStatistics').mockReturnValueOnce(p1);

    const inflight1 = useSimStore.getState().fetchStatistics();
    expect(useSimStore.getState().isLoadingStatistics).toBe(true);

    vi.spyOn(api, 'loadProfile').mockResolvedValueOnce({
      ...mockSnapshot,
      state_id: 'state-uuid-2',
    });
    await useSimStore.getState().loadProfile('default_warehouse', 'state-uuid-2');

    resolve1(staleStats);
    expect(await inflight1).toBeNull();
    expect(useSimStore.getState().statistics).toBeNull();
    expect(useSimStore.getState().isLoadingStatistics).toBe(false);

    // 2. branchFromCheckpoint invalidates in-flight fetchStatistics
    let resolve2!: (val: SimulationStatisticsResponse) => void;
    const p2 = new Promise<SimulationStatisticsResponse>((r) => {
      resolve2 = r;
    });
    getStatsSpy.mockReturnValueOnce(p2);

    const inflight2 = useSimStore.getState().fetchStatistics();
    expect(useSimStore.getState().isLoadingStatistics).toBe(true);

    vi.spyOn(api, 'branchFromCheckpoint').mockResolvedValueOnce({
      state: {
        state_id: 'state-branch-2',
        profile_name: 'default_warehouse',
        state_name: 'Branch 2',
        sim_time: 40,
        speed_multiplier: 1,
        status: 'PAUSED',
        hours_of_supply: 2.0,
        master_seed: 1,
        state_digest: 'd2',
        created_at: '2026-11-20T12:00:00Z',
        updated_at: '2026-11-20T12:00:00Z',
      },
      source_checkpoint_id: 'ckpt-2',
      snapshot: {
        ...mockSnapshot,
        state_id: 'state-branch-2',
      },
    });
    await useSimStore.getState().branchFromCheckpoint('ckpt-2');

    resolve2(staleStats);
    expect(await inflight2).toBeNull();
    expect(useSimStore.getState().statistics).toBeNull();
    expect(useSimStore.getState().isLoadingStatistics).toBe(false);

    // 3. Overlapping fetchStatistics on same state preserves newer response
    let resolveSlow!: (val: SimulationStatisticsResponse) => void;
    let resolveFast!: (val: SimulationStatisticsResponse) => void;
    getStatsSpy
      .mockReturnValueOnce(
        new Promise<SimulationStatisticsResponse>((r) => {
          resolveSlow = r;
        }),
      )
      .mockReturnValueOnce(
        new Promise<SimulationStatisticsResponse>((r) => {
          resolveFast = r;
        }),
      );

    const slowCall = useSimStore.getState().fetchStatistics();
    const fastCall = useSimStore.getState().fetchStatistics();

    resolveFast(newerStats);
    expect(await fastCall).toEqual(newerStats);
    expect(useSimStore.getState().statistics).toEqual(newerStats);
    expect(useSimStore.getState().isLoadingStatistics).toBe(false);

    resolveSlow(staleStats);
    expect(await slowCall).toBeNull();
    expect(useSimStore.getState().statistics).toEqual(newerStats);

    // 4. reset() invalidates in-flight fetchStatistics and clears statistics
    let resolveReset!: (val: SimulationStatisticsResponse) => void;
    getStatsSpy.mockReturnValueOnce(
      new Promise<SimulationStatisticsResponse>((r) => {
        resolveReset = r;
      }),
    );
    const inflightBeforeReset = useSimStore.getState().fetchStatistics();
    useSimStore.getState().reset();

    resolveReset(staleStats);
    expect(await inflightBeforeReset).toBeNull();
    expect(useSimStore.getState().statistics).toBeNull();
    expect(useSimStore.getState().isLoadingStatistics).toBe(false);
  });

  it('clears stale statistics on branchFromCheckpoint, rewindToTime, and WebSocket stateChanged', async () => {
    const existingStats: SimulationStatisticsResponse = {
      profile_id: 'default_warehouse',
      state_id: 'state-uuid-1',
      sim_time: 100,
      mode: 'LIVE',
      current: {
        high_bay_pallets_total: 80,
        high_bay_pallets_by_item: { 'SKU-1001': 80 },
        scp_reserve_cases_total: 200,
        scp_reserve_cases_by_item: { 'SKU-1001': 200 },
        active_repacking_stations: 2,
        active_tpos: 3,
        active_picking_stations: 1,
      },
      min_sim_time: 0,
      max_sim_time: 100,
      series: [],
      markers: [],
    };

    vi.spyOn(api, 'loadProfile').mockResolvedValueOnce(mockSnapshot);
    vi.spyOn(api, 'getTimeline').mockResolvedValue({
      profile_id: 'default_warehouse',
      state_id: 'state-uuid-1',
      min_sim_time: 0,
      max_sim_time: 100,
      current_sim_time: 100,
      max_trays: 200,
      target_hours_of_supply: 2.0,
      series: [],
      markers: [],
    });
    vi.spyOn(api, 'getOrdersConfig').mockRejectedValue(new Error('ignore'));
    vi.spyOn(api, 'listCheckpoints').mockResolvedValue([]);
    vi.spyOn(api, 'getProfiles').mockResolvedValue([]);

    await useSimStore.getState().loadProfile('default_warehouse');

    // 1. rewindToTime clears stale statistics
    useSimStore.setState({ statistics: existingStats, isLoadingStatistics: true });
    vi.spyOn(api, 'controlSimulation').mockResolvedValueOnce({
      ...mockSnapshot,
      sim_time: 20,
    });
    await useSimStore.getState().rewindToTime(20);
    expect(useSimStore.getState().statistics).toBeNull();
    expect(useSimStore.getState().isLoadingStatistics).toBe(false);

    // 2. branchFromCheckpoint clears stale statistics
    useSimStore.setState({ statistics: existingStats, isLoadingStatistics: true });
    vi.spyOn(api, 'branchFromCheckpoint').mockResolvedValueOnce({
      state: {
        state_id: 'state-branch-clear',
        profile_name: 'default_warehouse',
        state_name: 'Branch Clear',
        sim_time: 20,
        speed_multiplier: 1,
        status: 'PAUSED',
        hours_of_supply: 2.0,
        master_seed: 1,
        state_digest: 'd-clear',
        created_at: '2026-11-20T12:00:00Z',
        updated_at: '2026-11-20T12:00:00Z',
      },
      source_checkpoint_id: 'ckpt-clear',
      snapshot: {
        ...mockSnapshot,
        state_id: 'state-branch-clear',
      },
    });
    await useSimStore.getState().branchFromCheckpoint('ckpt-clear');
    expect(useSimStore.getState().statistics).toBeNull();
    expect(useSimStore.getState().isLoadingStatistics).toBe(false);

    // 3. WebSocket stateChanged clears stale statistics
    useSimStore.setState({ statistics: existingStats, isLoadingStatistics: true });
    const latestWs =
      MockWebSocketForStore.instances[MockWebSocketForStore.instances.length - 1];
    latestWs.simulateSnapshot({
      ...mockSnapshot,
      state_id: 'state-ws-next',
    });
    expect(useSimStore.getState().statistics).toBeNull();
    expect(useSimStore.getState().isLoadingStatistics).toBe(false);
  });

  it('fetchStatistics handles errors cleanly without leaking stale rejections', async () => {
    useSimStore.setState({
      activeProfileId: 'default_warehouse',
      activeStateId: 'state-uuid-1',
    });

    const getStatsSpy = vi
      .spyOn(api, 'getStatistics')
      .mockRejectedValueOnce(new Error('Statistics endpoint unavailable'));

    const res = await useSimStore.getState().fetchStatistics();
    expect(res).toBeNull();
    expect(useSimStore.getState().isLoadingStatistics).toBe(false);
    expect(useSimStore.getState().lastError).toBe(
      'Statistics endpoint unavailable',
    );

    // Stale rejection after reset must not set lastError
    let rejectStale!: (reason?: unknown) => void;
    getStatsSpy.mockReturnValueOnce(
      new Promise<SimulationStatisticsResponse>((_, reject) => {
        rejectStale = reject;
      }),
    );

    const inflightErr = useSimStore.getState().fetchStatistics();
    useSimStore.getState().reset();
    rejectStale(new Error('Late stale error'));
    expect(await inflightErr).toBeNull();
    expect(useSimStore.getState().lastError).toBeNull();
    expect(useSimStore.getState().isLoadingStatistics).toBe(false);
  });
});

describe('Section 5.1 Repacking YAML Export actions', () => {
  beforeEach(() => {
    MockWebSocketForStore.instances = [];
    vi.stubGlobal('WebSocket', MockWebSocketForStore);
    useSimStore.getState().reset();
    vi.restoreAllMocks();
  });

  afterEach(() => {
    useSimStore.getState().reset();
    vi.restoreAllMocks();
  });

  it('setExportModalOpen toggles isExportModalOpen', () => {
    expect(useSimStore.getState().isExportModalOpen).toBe(false);

    useSimStore.getState().setExportModalOpen(true);
    expect(useSimStore.getState().isExportModalOpen).toBe(true);

    useSimStore.getState().setExportModalOpen(false);
    expect(useSimStore.getState().isExportModalOpen).toBe(false);
  });

  it('exportRepackingYaml in LIVE mode supplies activeStateId and simTime=undefined and toggles isExportingYaml', async () => {
    useSimStore.setState({
      mode: 'LIVE',
      replaySimTime: null,
      activeProfileId: 'default_warehouse',
      activeStateId: 'state-uuid-1',
    });

    let resolveExport!: (value: RepackingExportResult) => void;
    const exportSpy = vi.spyOn(api, 'exportRepackingYaml').mockReturnValueOnce(
      new Promise<RepackingExportResult>((resolve) => {
        resolveExport = resolve;
      }),
    );

    const exportPromise = useSimStore
      .getState()
      .exportRepackingYaml({ tMax: 6, onlyActiveItems: true });

    expect(useSimStore.getState().isExportingYaml).toBe(true);
    expect(exportSpy).toHaveBeenCalledWith(
      'default_warehouse',
      expect.objectContaining({
        stateId: 'state-uuid-1',
        simTime: undefined,
        tMax: 6,
        onlyActiveItems: true,
      }),
    );

    const expectedResult: RepackingExportResult = {
      yamlContent: 'run_metadata:\n  run_id: live_export\n',
      filename: 'live_export.yaml',
    };
    resolveExport(expectedResult);

    await expect(exportPromise).resolves.toEqual(expectedResult);
    expect(useSimStore.getState().isExportingYaml).toBe(false);
    expect(useSimStore.getState().lastError).toBeNull();
  });

  it('exportRepackingYaml in REPLAY mode preserves replaySimTime=0', async () => {
    useSimStore.setState({
      mode: 'REPLAY',
      replaySimTime: 0,
      activeProfileId: 'default_warehouse',
      activeStateId: 'state-uuid-1',
    });

    const expectedResult: RepackingExportResult = {
      yamlContent: 'run_metadata:\n  run_id: replay_t0\n',
      filename: 'replay_t0.yaml',
    };
    const exportSpy = vi
      .spyOn(api, 'exportRepackingYaml')
      .mockResolvedValueOnce(expectedResult);

    const result = await useSimStore.getState().exportRepackingYaml();

    expect(result).toEqual(expectedResult);
    expect(exportSpy).toHaveBeenCalledWith(
      'default_warehouse',
      expect.objectContaining({
        stateId: 'state-uuid-1',
        simTime: 0,
      }),
    );
    expect(useSimStore.getState().isExportingYaml).toBe(false);
  });

  it('exportRepackingYaml handles API errors and rejects when activeProfileId is missing', async () => {
    await expect(useSimStore.getState().exportRepackingYaml()).rejects.toThrow(
      'Cannot export repacking YAML: no active profile.',
    );

    useSimStore.setState({
      mode: 'REPLAY',
      replaySimTime: 45,
      activeProfileId: 'default_warehouse',
      snapshot: mockSnapshot,
    });

    vi.spyOn(api, 'exportRepackingYaml').mockRejectedValueOnce(
      new Error('ERR_STRICT_DEADLINE_INFEASIBLE: backlog exceeded'),
    );

    await expect(
      useSimStore.getState().exportRepackingYaml({ strictDeadlineMode: true }),
    ).rejects.toThrow('ERR_STRICT_DEADLINE_INFEASIBLE: backlog exceeded');

    expect(useSimStore.getState().isExportingYaml).toBe(false);
    expect(useSimStore.getState().lastError).toBe(
      'ERR_STRICT_DEADLINE_INFEASIBLE: backlog exceeded',
    );
  });
});
