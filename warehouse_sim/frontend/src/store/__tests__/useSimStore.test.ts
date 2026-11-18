import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { useSimStore } from '../useSimStore';
import { api } from '../../services/api';
import type {
  EntityInspectorDetail,
  GenerateOrdersResponse,
  OrderTimelineResponse,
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
});
