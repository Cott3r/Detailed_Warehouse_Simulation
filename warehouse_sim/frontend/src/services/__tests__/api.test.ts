import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import {
  api,
  ApiError,
  controlSimulation,
  generateOrders,
  getEntityDetail,
  getHealth,
  getOrderTimeline,
  getProfiles,
  getSimulationState,
  getTimeline,
  getZoneDetail,
  loadProfile,
} from '../api';
import type {
  EntityInspectorDetail,
  GenerateOrdersResponse,
  OrderTimelineResponse,
  ProfileWithStatesDTO,
  SimulationControlRequest,
  TimelineResponse,
  WarehouseSnapshotPayload,
  ZoneDetailResponse,
} from '../../types/warehouse';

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

describe('REST API Client (src/services/api.ts)', () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
  });

  it('getHealth fetches /api/health and parses response', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({ status: 'ok', version: '2.0.0' }),
    });

    const res = await getHealth();
    expect(res.status).toBe('ok');
    expect(res.version).toBe('2.0.0');
    expect(globalThis.fetch).toHaveBeenCalledWith(
      '/api/health',
      expect.objectContaining({
        headers: expect.objectContaining({ Accept: 'application/json' }),
      }),
    );
  });

  it('getProfiles parses profile lists correctly', async () => {
    const mockProfiles: ProfileWithStatesDTO[] = [
      {
        profile_name: 'default_warehouse',
        config_yaml: 'config.yaml',
        saved_states: [],
      },
    ];

    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => mockProfiles,
    });

    const profiles = await getProfiles();
    expect(profiles).toHaveLength(1);
    expect(profiles[0].profile_name).toBe('default_warehouse');
    expect(globalThis.fetch).toHaveBeenCalledWith('/api/profiles', expect.any(Object));
  });

  it('loadProfile sends correct POST request body and returns snapshot', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => mockSnapshot,
    });

    const res = await loadProfile({
      profile_name: 'default_warehouse',
      state_id: 'state-123',
    });

    expect(res.profile_id).toBe('default_warehouse');
    expect(globalThis.fetch).toHaveBeenCalledWith(
      '/api/profiles/load',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({
          profile_name: 'default_warehouse',
          state_id: 'state-123',
        }),
      }),
    );
  });

  it('controlSimulation sends set_speed, pause, and save_state commands', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => mockSnapshot,
    });

    // 1. set_speed
    const speedReq: SimulationControlRequest = { action: 'set_speed', speed: 5.0 };
    await controlSimulation('default_warehouse', speedReq);
    expect(globalThis.fetch).toHaveBeenLastCalledWith(
      '/api/simulation/default_warehouse/control',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify(speedReq),
      }),
    );

    // 2. pause
    const pauseReq: SimulationControlRequest = { action: 'pause' };
    await controlSimulation('default_warehouse', pauseReq);
    expect(globalThis.fetch).toHaveBeenLastCalledWith(
      '/api/simulation/default_warehouse/control',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify(pauseReq),
      }),
    );

    // 3. save_state
    const saveReq: SimulationControlRequest = {
      action: 'save_state',
      checkpoint_name: 'checkpoint-test',
    };
    await controlSimulation('default_warehouse', saveReq);
    expect(globalThis.fetch).toHaveBeenLastCalledWith(
      '/api/simulation/default_warehouse/control',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify(saveReq),
      }),
    );
  });

  it('generateOrders posts batch request and receives PIOs', async () => {
    const mockOrderRes: GenerateOrdersResponse = {
      generated_count: 3,
      pio_numbers: ['PIO-001', 'PIO-002', 'PIO-003'],
      snapshot: mockSnapshot,
    };

    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => mockOrderRes,
    });

    const res = await generateOrders('default_warehouse', { count: 3, avg_items_needed: 2 });
    expect(res.generated_count).toBe(3);
    expect(res.pio_numbers).toEqual(['PIO-001', 'PIO-002', 'PIO-003']);
  });

  it('getSimulationState appends sim_time and state_id query parameters', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => mockSnapshot,
    });

    await getSimulationState('default_warehouse', 350.5, 'state-abc');
    expect(globalThis.fetch).toHaveBeenCalledWith(
      '/api/simulation/default_warehouse/state?sim_time=350.5&state_id=state-abc',
      expect.any(Object),
    );
  });

  it('getTimeline fetches time-series data with query params', async () => {
    const mockTimeline: TimelineResponse = {
      profile_id: 'default_warehouse',
      state_id: 'state-1',
      min_sim_time: 0,
      max_sim_time: 1000,
      current_sim_time: 500,
      max_trays: 200,
      target_hours_of_supply: 2.0,
      series: [],
      markers: [],
    };

    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => mockTimeline,
    });

    const timeline = await getTimeline('default_warehouse', 'state-1', 250);
    expect(timeline.profile_id).toBe('default_warehouse');
    expect(globalThis.fetch).toHaveBeenCalledWith(
      '/api/simulation/default_warehouse/timeline?state_id=state-1&max_points=250',
      expect.any(Object),
    );
  });

  it('getEntityDetail fetches entity inspection data', async () => {
    const mockDetail: EntityInspectorDetail = {
      entity_id: 'station-01',
      entity_type: 'STATION',
      name: 'Repacking Robot Station 1',
      general_info: {},
      items: null,
    };

    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => mockDetail,
    });

    const detail = await getEntityDetail('default_warehouse', 'station-01', 120.0);
    expect(detail.entity_id).toBe('station-01');
    expect(globalThis.fetch).toHaveBeenCalledWith(
      '/api/simulation/default_warehouse/entities/station-01?sim_time=120',
      expect.any(Object),
    );
  });

  it('getZoneDetail fetches zone detail for plain and parameterized calls with URI encoding', async () => {
    const mockZoneDetail: ZoneDetailResponse = {
      profile_id: 'default_warehouse',
      state_id: 'state-1',
      sim_time: 120.0,
      sim_time_formatted: '00:02:00',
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

    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => mockZoneDetail,
    });

    const plainRes = await getZoneDetail('default_warehouse', 'high-bay');
    expect(plainRes.zone_id).toBe('ZONE_1_HIGH_BAY');
    expect(globalThis.fetch).toHaveBeenCalledWith(
      '/api/simulation/default_warehouse/zones/high-bay',
      expect.any(Object),
    );

    await api.getZoneDetail('profile with space', 'zone/high-bay', {
      simTime: 120,
      stateId: 'state-1',
    });
    expect(globalThis.fetch).toHaveBeenLastCalledWith(
      '/api/simulation/profile%20with%20space/zones/zone%2Fhigh-bay?sim_time=120&state_id=state-1',
      expect.any(Object),
    );
  });

  it('getOrderTimeline fetches order timeline for plain and filtered calls', async () => {
    const mockOrderTimeline: OrderTimelineResponse = {
      profile_id: 'default_warehouse',
      state_id: 'state-1',
      current_sim_time: 180.0,
      total_orders: 4,
      filtered_orders_count: 1,
      counts_by_stage: { PICKING: 1 },
      orders: [],
    };

    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => mockOrderTimeline,
    });

    const plainRes = await getOrderTimeline('default_warehouse');
    expect(plainRes.total_orders).toBe(4);
    expect(globalThis.fetch).toHaveBeenCalledWith(
      '/api/simulation/default_warehouse/orders/timeline',
      expect.any(Object),
    );

    await api.getOrderTimeline('warehouse a', {
      stateId: 'state-1',
      status: 'IN_PROGRESS',
      stage: 'PICKING',
      limit: 50,
      offset: 0,
    });
    expect(globalThis.fetch).toHaveBeenLastCalledWith(
      '/api/simulation/warehouse%20a/orders/timeline?state_id=state-1&status=IN_PROGRESS&stage=PICKING&limit=50&offset=0',
      expect.any(Object),
    );
  });

  it('throws ApiError with status 409 and detailed error message on conflict', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: false,
      status: 409,
      statusText: 'Conflict',
      text: async () =>
        JSON.stringify({
          detail: 'Simulation state is running; command rejected.',
        }),
    });

    await expect(
      controlSimulation('default_warehouse', { action: 'start' }),
    ).rejects.toThrowError(ApiError);

    try {
      await controlSimulation('default_warehouse', { action: 'start' });
    } catch (err) {
      expect(err).toBeInstanceOf(ApiError);
      const apiErr = err as ApiError;
      expect(apiErr.status).toBe(409);
      expect(apiErr.message).toBe('Simulation state is running; command rejected.');
      expect(apiErr.details).toEqual({
        detail: 'Simulation state is running; command rejected.',
      });
    }
  });

  it('handles non-JSON error response gracefully in ApiError', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: false,
      status: 502,
      statusText: 'Bad Gateway',
      text: async () => '502 Bad Gateway from upstream proxy',
    });

    try {
      await api.getHealth();
      expect.unreachable('Should have thrown ApiError');
    } catch (err) {
      expect(err).toBeInstanceOf(ApiError);
      const apiErr = err as ApiError;
      expect(apiErr.status).toBe(502);
      expect(apiErr.message).toContain('502 Bad Gateway');
    }
  });
});
