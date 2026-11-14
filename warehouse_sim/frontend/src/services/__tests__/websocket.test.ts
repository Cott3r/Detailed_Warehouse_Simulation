import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { resolveWsUrl, SimWebSocketClient } from '../websocket';
import type { WarehouseSnapshotPayload, WSErrorFrame } from '../../types/warehouse';

const mockSnapshot: WarehouseSnapshotPayload = {
  profile_id: 'default_warehouse',
  profile_name: 'default_warehouse',
  state_id: '11111111-1111-1111-1111-111111111111',
  state_name: 'Genesis State',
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

class MockWebSocket {
  public static instances: MockWebSocket[] = [];
  public static readonly CONNECTING = 0;
  public static readonly OPEN = 1;
  public static readonly CLOSING = 2;
  public static readonly CLOSED = 3;

  public url: string;
  public readyState: number = MockWebSocket.CONNECTING;
  public sentData: string[] = [];
  public onopen: (() => void) | null = null;
  public onclose: ((event: { code: number; reason: string; wasClean: boolean }) => void) | null =
    null;
  public onerror: ((event: unknown) => void) | null = null;
  public onmessage: ((event: { data: string }) => void) | null = null;

  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
  }

  send(data: string): void {
    this.sentData.push(data);
  }

  close(code = 1000, reason = 'Normal Closure'): void {
    this.readyState = MockWebSocket.CLOSED;
    if (this.onclose) {
      this.onclose({ code, reason, wasClean: code === 1000 });
    }
  }

  simulateOpen(): void {
    this.readyState = MockWebSocket.OPEN;
    if (this.onopen) {
      this.onopen();
    }
  }

  simulateMessage(data: unknown): void {
    if (this.onmessage) {
      this.onmessage({
        data: typeof data === 'string' ? data : JSON.stringify(data),
      });
    }
  }

  simulateError(error: unknown = new Error('Socket error')): void {
    if (this.onerror) {
      this.onerror(error);
    }
  }

  simulateAbnormalClose(code = 1006, reason = 'Abnormal Closure'): void {
    this.readyState = MockWebSocket.CLOSED;
    if (this.onclose) {
      this.onclose({ code, reason, wasClean: false });
    }
  }
}

describe('SimWebSocketClient (src/services/websocket.ts)', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    MockWebSocket.instances = [];
    vi.stubGlobal('WebSocket', MockWebSocket);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it('resolves WebSocket URL with profile_id and state_id query', () => {
    const urlWithoutState = resolveWsUrl('default_warehouse');
    expect(urlWithoutState).toContain('/ws/simulation/default_warehouse');

    const urlWithState = resolveWsUrl('default_warehouse', 'uuid-1234');
    expect(urlWithState).toBe(`${urlWithoutState}?state_id=uuid-1234`);
  });

  it('receives snapshot frames and triggers onSnapshot callback', () => {
    const onSnapshot = vi.fn();
    const onOpen = vi.fn();

    const client = new SimWebSocketClient('default_warehouse', {
      onSnapshot,
      onOpen,
    });

    const ws = MockWebSocket.instances[0];
    expect(ws).toBeDefined();

    ws.simulateOpen();
    expect(onOpen).toHaveBeenCalledTimes(1);

    ws.simulateMessage(mockSnapshot);
    expect(onSnapshot).toHaveBeenCalledTimes(1);
    expect(onSnapshot).toHaveBeenCalledWith(mockSnapshot);

    client.disconnect();
  });

  it('discriminates error frames and invokes onError instead of onSnapshot', () => {
    const onSnapshot = vi.fn();
    const onError = vi.fn();

    const client = new SimWebSocketClient('default_warehouse', {
      onSnapshot,
      onError,
    });

    const ws = MockWebSocket.instances[0];
    ws.simulateOpen();

    const errorFrame: WSErrorFrame = {
      type: 'error',
      message: 'Engine halted due to exception',
    };
    ws.simulateMessage(errorFrame);

    expect(onError).toHaveBeenCalledTimes(1);
    expect(onError).toHaveBeenCalledWith(errorFrame);
    expect(onSnapshot).not.toHaveBeenCalled();

    client.disconnect();
  });

  it('implements exponential backoff auto-reconnect (1s, 2s, 5s) on unexpected close', () => {
    const onReconnecting = vi.fn();
    const onOpen = vi.fn();

    const client = new SimWebSocketClient('default_warehouse', {
      onSnapshot: () => {},
      onOpen,
      onReconnecting,
    });

    // 1st instance
    expect(MockWebSocket.instances.length).toBe(1);
    const ws1 = MockWebSocket.instances[0];
    ws1.simulateOpen();
    expect(client.getReconnectAttempt()).toBe(0);

    // Simulate unexpected drop
    ws1.simulateAbnormalClose();
    expect(onReconnecting).toHaveBeenCalledWith(1, 1000);
    expect(client.getReconnectAttempt()).toBe(1);

    // Advance 1000ms -> triggers reconnect attempt 1
    vi.advanceTimersByTime(1000);
    expect(MockWebSocket.instances.length).toBe(2);
    const ws2 = MockWebSocket.instances[1];

    // ws2 drops unexpectedly
    ws2.simulateAbnormalClose();
    expect(onReconnecting).toHaveBeenCalledWith(2, 2000);
    expect(client.getReconnectAttempt()).toBe(2);

    // Advance 2000ms -> triggers reconnect attempt 2
    vi.advanceTimersByTime(2000);
    expect(MockWebSocket.instances.length).toBe(3);
    const ws3 = MockWebSocket.instances[2];

    // ws3 drops unexpectedly
    ws3.simulateAbnormalClose();
    expect(onReconnecting).toHaveBeenCalledWith(3, 5000);
    expect(client.getReconnectAttempt()).toBe(3);

    // Advance 5000ms -> triggers reconnect attempt 3 (capped at 5s)
    vi.advanceTimersByTime(5000);
    expect(MockWebSocket.instances.length).toBe(4);
    const ws4 = MockWebSocket.instances[3];

    // Fourth drops -> delay capped at 5000ms
    ws4.simulateAbnormalClose();
    expect(onReconnecting).toHaveBeenCalledWith(4, 5000);

    // Advance 5000ms -> ws5 opens successfully, resetting counter
    vi.advanceTimersByTime(5000);
    expect(MockWebSocket.instances.length).toBe(5);
    const ws5 = MockWebSocket.instances[4];
    ws5.simulateOpen();
    expect(client.getReconnectAttempt()).toBe(0);

    client.disconnect();
  });

  it('disconnect cancels pending reconnect timers and prevents retry', () => {
    const onReconnecting = vi.fn();
    const client = new SimWebSocketClient('default_warehouse', {
      onSnapshot: () => {},
      onReconnecting,
    });

    const ws = MockWebSocket.instances[0];
    ws.simulateOpen();

    // Client explicitly disconnects
    client.disconnect();
    expect(ws.readyState).toBe(MockWebSocket.CLOSED);

    // Advancing timers should NOT create new socket
    vi.advanceTimersByTime(10000);
    expect(MockWebSocket.instances.length).toBe(1);
    expect(onReconnecting).not.toHaveBeenCalled();
  });

  it('sends commands when socket is OPEN and warns when closed', () => {
    const warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {});

    const client = new SimWebSocketClient('default_warehouse', {
      onSnapshot: () => {},
    });

    const ws = MockWebSocket.instances[0];

    // Attempting send while CONNECTING warns
    client.send({ action: 'pause' });
    expect(warnSpy).toHaveBeenCalledWith(
      expect.stringContaining('Cannot send command; socket is not OPEN'),
      { action: 'pause' },
    );
    expect(ws.sentData).toHaveLength(0);

    // Open socket
    ws.simulateOpen();
    client.send({ action: 'set_speed', speed: 2.5 });
    expect(ws.sentData).toHaveLength(1);
    expect(JSON.parse(ws.sentData[0])).toEqual({ action: 'set_speed', speed: 2.5 });

    client.disconnect();
    warnSpy.mockRestore();
  });
});
