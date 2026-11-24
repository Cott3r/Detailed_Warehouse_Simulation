import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import {
  api,
  ApiError,
  branchAtTime,
  branchFromCheckpoint,
  controlSimulation,
  createCheckpoint,
  exportRepackingYaml,
  generateOrders,
  getEntityDetail,
  getHealth,
  getOrdersConfig,
  getOrderTimeline,
  getProfiles,
  getSimulationState,
  getStatistics,
  getTimeline,
  getZoneDetail,
  listCheckpoints,
  loadProfile,
  triggerYamlFileDownload,
  updateOrdersConfig,
} from '../api';
import type {
  BranchStateResponse,
  CheckpointResponse,
  CheckpointSummaryDTO,
  EntityInspectorDetail,
  GenerateOrdersResponse,
  OrderTimelineResponse,
  PIOConfigResponse,
  ProfileWithStatesDTO,
  SimulationControlRequest,
  SimulationStatisticsResponse,
  TimelineResponse,
  UpdatePIOConfigRequest,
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

  it('generateOrders posts extended mode="exact" payload without count', async () => {
    const mockOrderRes: GenerateOrdersResponse = {
      generated_count: 1,
      pio_numbers: ['PIO-010'],
      snapshot: mockSnapshot,
    };

    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => mockOrderRes,
    });

    const exactPayload = {
      mode: 'exact' as const,
      exact_orders: [
        {
          lines: [{ item_number: 'SKU-001', cases_needed: 4 }],
          simultaneous_items_picked: 2,
        },
      ],
    };

    const res = await generateOrders('default_warehouse', exactPayload);
    expect(res.generated_count).toBe(1);
    expect(globalThis.fetch).toHaveBeenCalledWith(
      '/api/simulation/default_warehouse/orders/generate',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify(exactPayload),
      }),
    );
  });

  it('generateOrders serializes max_concurrent_orders and stagger_gap_s when provided', async () => {
    const mockOrderRes: GenerateOrdersResponse = {
      generated_count: 6,
      pio_numbers: ['PIO-001', 'PIO-002', 'PIO-003', 'PIO-004', 'PIO-005', 'PIO-006'],
      snapshot: mockSnapshot,
    };

    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => mockOrderRes,
    });

    const staggeredPayload = {
      count: 6,
      mode: 'statistical' as const,
      max_concurrent_orders: 2,
      stagger_gap_s: 15,
    };

    const res = await generateOrders('default_warehouse', staggeredPayload);
    expect(res.generated_count).toBe(6);
    expect(globalThis.fetch).toHaveBeenCalledWith(
      '/api/simulation/default_warehouse/orders/generate',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify(staggeredPayload),
      }),
    );
    const sentBody = JSON.parse(
      (globalThis.fetch as ReturnType<typeof vi.fn>).mock.calls[0][1].body,
    );
    expect(sentBody).toEqual({
      count: 6,
      mode: 'statistical',
      max_concurrent_orders: 2,
      stagger_gap_s: 15,
    });
  });

  it('getOrdersConfig fetches /api/simulation/{encodedProfileId}/orders/config', async () => {
    const mockConfig: PIOConfigResponse = {
      profile_id: 'warehouse a/b',
      state_id: 'state-1',
      sim_time: 120,
      auto_generate_pios: true,
      auto_mode: 'statistical',
      auto_wave_batch_size: null,
      order_arrival_interval_s: 120,
      strategy_name: 'statistical_multi_sku',
      avg_items_needed_per_order: 4,
      sku_count_distribution: 'POISSON',
      avg_cases_per_item: 3,
      cases_per_item_distribution: 'POISSON',
      simultaneous_items_picked: 2,
      planned_start_lead_time_s: 600,
      staging_slack_time_s: 1800,
      target_outbound_cubature: 'CUB-EURO-PALLET-STD',
      random_seed: 42,
      custom_options: {},
      exact_orders: [],
      exact_wave_queue: [],
      queue_exhausted_behavior: 'stop',
      exact_wave_cursor: 0,
      remaining_exact_waves: 0,
      next_wave_sim_time: 240,
      target_cubature: {
        name: 'CUB-EURO-PALLET-STD',
        loading_aid_code: 'EURO',
        max_load_volume_m3: 1.44,
        max_weight_kg: 1000,
      },
      available_items: [
        {
          item_number: 'SKU-001',
          name: 'Widget A',
          abc_class: 'A',
          weight_kg_per_case: 5.5,
          default_pkv_code: 'PKV-1',
          cases_per_layer: 10,
          layers_per_pallet: 4,
          case_volume_m3: 0.025,
        },
      ],
      snapshot: null,
    };

    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => mockConfig,
    });

    const config = await getOrdersConfig('warehouse a/b');
    expect(config).toEqual(mockConfig);
    expect(globalThis.fetch).toHaveBeenCalledWith(
      '/api/simulation/warehouse%20a%2Fb/orders/config',
      expect.any(Object),
    );
  });

  it('updateOrdersConfig sends PUT with explicit null auto_wave_batch_size and exact_wave_queue', async () => {
    const updateReq: UpdatePIOConfigRequest = {
      auto_generate_pios: true,
      auto_mode: 'exact_queue',
      auto_wave_batch_size: null,
      order_arrival_interval_s: 90,
      exact_wave_queue: [
        [{ lines: [{ item_number: 'SKU-001', cases_needed: 6 }] }],
      ],
      queue_exhausted_behavior: 'fallback_statistical',
      reset_exact_wave_cursor: true,
      reschedule_pending_wave: true,
    };

    const mockUpdatedConfig: PIOConfigResponse = {
      profile_id: 'default_warehouse',
      state_id: 'state-1',
      sim_time: 120,
      auto_generate_pios: true,
      auto_mode: 'exact_queue',
      auto_wave_batch_size: null,
      order_arrival_interval_s: 90,
      strategy_name: 'statistical_multi_sku',
      avg_items_needed_per_order: 4,
      sku_count_distribution: 'POISSON',
      avg_cases_per_item: 3,
      cases_per_item_distribution: 'POISSON',
      simultaneous_items_picked: 2,
      planned_start_lead_time_s: 600,
      staging_slack_time_s: 1800,
      target_outbound_cubature: 'CUB-EURO-PALLET-STD',
      random_seed: 42,
      custom_options: {},
      exact_orders: [],
      exact_wave_queue: updateReq.exact_wave_queue ?? [],
      queue_exhausted_behavior: 'fallback_statistical',
      exact_wave_cursor: 0,
      remaining_exact_waves: 1,
      next_wave_sim_time: 210,
      target_cubature: {
        name: 'CUB-EURO-PALLET-STD',
        loading_aid_code: 'EURO',
        max_load_volume_m3: 1.44,
        max_weight_kg: 1000,
      },
      available_items: [],
      snapshot: mockSnapshot,
    };

    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => mockUpdatedConfig,
    });

    const res = await updateOrdersConfig('default_warehouse', updateReq);
    expect(res).toEqual(mockUpdatedConfig);
    expect(globalThis.fetch).toHaveBeenCalledWith(
      '/api/simulation/default_warehouse/orders/config',
      expect.objectContaining({
        method: 'PUT',
        body: JSON.stringify(updateReq),
      }),
    );
    expect(JSON.parse((globalThis.fetch as ReturnType<typeof vi.fn>).mock.calls[0][1].body)).toHaveProperty(
      'auto_wave_batch_size',
      null,
    );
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

  it('formats FastAPI Pydantic 422 array detail payloads while preserving string detail', async () => {
    globalThis.fetch = vi.fn().mockResolvedValueOnce({
      ok: false,
      status: 422,
      statusText: 'Unprocessable Entity',
      text: async () =>
        JSON.stringify({
          detail: [
            {
              loc: ['body', 'order_arrival_interval_s'],
              msg: 'Input should be greater than 0',
              type: 'greater_than',
            },
          ],
        }),
    });

    await expect(
      api.updateOrdersConfig('default_warehouse', { order_arrival_interval_s: 0 }),
    ).rejects.toMatchObject({
      status: 422,
      message: 'order_arrival_interval_s: Input should be greater than 0',
    });

    globalThis.fetch = vi.fn().mockResolvedValueOnce({
      ok: false,
      status: 422,
      statusText: 'Unprocessable Entity',
      text: async () =>
        JSON.stringify({
          detail: [
            {
              loc: ['body', 'exact_orders', 0, 'lines', 1, 'cases_needed'],
              msg: 'Input should be greater than or equal to 1',
            },
            {
              loc: ['body'],
              msg: 'exact_orders is required when mode="exact".',
            },
          ],
        }),
    });

    await expect(
      api.generateOrders('default_warehouse', { mode: 'exact' }),
    ).rejects.toMatchObject({
      status: 422,
      message:
        'exact_orders.0.lines.1.cases_needed: Input should be greater than or equal to 1; exact_orders is required when mode="exact".',
    });

    globalThis.fetch = vi.fn().mockResolvedValueOnce({
      ok: false,
      status: 422,
      statusText: 'Unprocessable Entity',
      text: async () =>
        JSON.stringify({
          detail: 'Unknown SKU item_number: SKU-999',
        }),
    });

    await expect(
      api.generateOrders('default_warehouse', {
        mode: 'exact',
        exact_orders: [{ lines: [{ item_number: 'SKU-999', cases_needed: 2 }] }],
      }),
    ).rejects.toMatchObject({
      status: 422,
      message: 'Unknown SKU item_number: SKU-999',
    });
  });

  it('loadProfile sends create_new + master_seed and checkpoint_id branching bodies', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => mockSnapshot,
    });

    await loadProfile({
      profile_name: 'default_warehouse',
      create_new: true,
      new_state_name: 'Fresh Run',
      master_seed: 777,
    });

    expect(globalThis.fetch).toHaveBeenLastCalledWith(
      '/api/profiles/load',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({
          profile_name: 'default_warehouse',
          create_new: true,
          new_state_name: 'Fresh Run',
          master_seed: 777,
        }),
      }),
    );

    await loadProfile({
      profile_name: 'default_warehouse',
      checkpoint_id: 'ckpt-abc',
      new_state_name: 'Branched Run',
    });

    expect(globalThis.fetch).toHaveBeenLastCalledWith(
      '/api/profiles/load',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({
          profile_name: 'default_warehouse',
          checkpoint_id: 'ckpt-abc',
          new_state_name: 'Branched Run',
        }),
      }),
    );
  });

  it('listCheckpoints fetches checkpoints with optional state_id and URI encoding', async () => {
    const mockCheckpoints: CheckpointSummaryDTO[] = [
      {
        checkpoint_id: 'ckpt-1',
        active_state_id: 'state-1',
        snapshot_state_id: 'snap-1',
        checkpoint_name: 'Genesis',
        checkpoint_type: 'GENESIS',
        sim_time: 0,
        event_seq_at_snapshot: 0,
        state_digest: 'sha256:000',
        created_at: '2026-11-20T10:00:00Z',
        parent_checkpoint_id: null,
      },
    ];

    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => mockCheckpoints,
    });

    const resWithoutState = await listCheckpoints('default_warehouse');
    expect(resWithoutState).toHaveLength(1);
    expect(globalThis.fetch).toHaveBeenLastCalledWith(
      '/api/simulation/default_warehouse/checkpoints',
      expect.any(Object),
    );

    await api.listCheckpoints('profile a/b', 'state-123');
    expect(globalThis.fetch).toHaveBeenLastCalledWith(
      '/api/simulation/profile%20a%2Fb/checkpoints?state_id=state-123',
      expect.any(Object),
    );
  });

  it('createCheckpoint posts default empty payload and explicit t=0 payload', async () => {
    const mockResp: CheckpointResponse = {
      checkpoint: {
        checkpoint_id: 'ckpt-manual-0',
        active_state_id: 'state-1',
        snapshot_state_id: 'snap-0',
        checkpoint_name: 'T0 Manual',
        checkpoint_type: 'MANUAL',
        sim_time: 0,
        event_seq_at_snapshot: 0,
        state_digest: 'sha256:t0',
        created_at: '2026-11-20T10:01:00Z',
        parent_checkpoint_id: null,
      },
      snapshot: mockSnapshot,
    };

    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => mockResp,
    });

    const defaultRes = await createCheckpoint('default_warehouse');
    expect(defaultRes.checkpoint.checkpoint_id).toBe('ckpt-manual-0');
    expect(globalThis.fetch).toHaveBeenLastCalledWith(
      '/api/simulation/default_warehouse/checkpoints',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({}),
      }),
    );

    await api.createCheckpoint('profile a', {
      checkpoint_name: 'T0 Manual',
      target_sim_time: 0,
      state_id: 'state-1',
    });
    expect(globalThis.fetch).toHaveBeenLastCalledWith(
      '/api/simulation/profile%20a/checkpoints',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({
          checkpoint_name: 'T0 Manual',
          target_sim_time: 0,
          state_id: 'state-1',
        }),
      }),
    );
  });

  it('branchFromCheckpoint and branchAtTime post to branching routes with URI encoding', async () => {
    const mockBranchResp: BranchStateResponse = {
      state: {
        state_id: 'state-branch',
        profile_name: 'default_warehouse',
        state_name: 'Branch Run',
        sim_time: 120.0,
        speed_multiplier: 1.0,
        status: 'PAUSED',
        hours_of_supply: 2.5,
        master_seed: 42,
        state_digest: 'sha256:branch',
        created_at: '2026-11-20T10:02:00Z',
        updated_at: '2026-11-20T10:02:00Z',
        parent_state_id: 'state-1',
        parent_checkpoint_id: 'ckpt-1',
        genesis_checkpoint_id: 'ckpt-genesis',
      },
      source_checkpoint_id: 'ckpt-1',
      snapshot: mockSnapshot,
    };

    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => mockBranchResp,
    });

    const ckptBranchRes = await branchFromCheckpoint('profile/1', 'ckpt/9', {
      new_state_name: 'Branch Run',
      activate: true,
    });
    expect(ckptBranchRes.state.parent_checkpoint_id).toBe('ckpt-1');
    expect(globalThis.fetch).toHaveBeenLastCalledWith(
      '/api/simulation/profile%2F1/checkpoints/ckpt%2F9/branch',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({
          new_state_name: 'Branch Run',
          activate: true,
        }),
      }),
    );

    const timeBranchRes = await branchAtTime('default_warehouse', {
      target_sim_time: 0,
      new_state_name: 'Branch @ T0',
      checkpoint_name: 'Before Wave',
      activate: false,
    });
    expect(timeBranchRes.source_checkpoint_id).toBe('ckpt-1');
    expect(globalThis.fetch).toHaveBeenLastCalledWith(
      '/api/simulation/default_warehouse/states/branch',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({
          target_sim_time: 0,
          new_state_name: 'Branch @ T0',
          checkpoint_name: 'Before Wave',
          activate: false,
        }),
      }),
    );
  });

  it('getStatistics fetches statistics with state_id, sim_time=0, and max_points', async () => {
    const mockStats: SimulationStatisticsResponse = {
      profile_id: 'default_warehouse',
      state_id: 'state-1',
      sim_time: 0,
      mode: 'REPLAY',
      current: {
        high_bay_pallets_total: 80,
        high_bay_pallets_by_item: { 'SKU-001': 80 },
        scp_reserve_cases_total: 320,
        scp_reserve_cases_by_item: { 'SKU-001': 320 },
        active_repacking_stations: 1,
        active_tpos: 4,
        active_picking_stations: 2,
      },
      min_sim_time: 0,
      max_sim_time: 300,
      series: [
        {
          sim_time: 0,
          scp_reserve_trays: 40,
          scp_reserve_utilization_pct: 20.0,
          hours_of_supply: 1.5,
          high_bay_pallets_total: 80,
          high_bay_pallets_by_item: { 'SKU-001': 80 },
          scp_reserve_cases_total: 320,
          scp_reserve_cases_by_item: { 'SKU-001': 320 },
          active_repacking_stations: 1,
          active_tpos: 4,
          active_picking_stations: 2,
        },
      ],
      markers: [],
    };

    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => mockStats,
    });

    const plainStats = await getStatistics('default_warehouse');
    expect(plainStats.current.high_bay_pallets_total).toBe(80);
    expect(globalThis.fetch).toHaveBeenLastCalledWith(
      '/api/simulation/default_warehouse/statistics',
      expect.any(Object),
    );

    const parameterized = await api.getStatistics('warehouse a/b', {
      stateId: 'state-1',
      simTime: 0,
      maxPoints: 250,
    });
    expect(parameterized.series[0].scp_reserve_cases_by_item?.['SKU-001']).toBe(320);
    expect(globalThis.fetch).toHaveBeenLastCalledWith(
      '/api/simulation/warehouse%20a%2Fb/statistics?state_id=state-1&sim_time=0&max_points=250',
      expect.any(Object),
    );
  });

  it('propagates ApiError on 404/409/422 across checkpoint, branching, and statistics routes', async () => {
    globalThis.fetch = vi.fn().mockResolvedValueOnce({
      ok: false,
      status: 404,
      statusText: 'Not Found',
      text: async () =>
        JSON.stringify({
          detail: 'Checkpoint ckpt-foreign does not belong to profile default_warehouse.',
        }),
    });

    await expect(
      branchFromCheckpoint('default_warehouse', 'ckpt-foreign'),
    ).rejects.toMatchObject({
      status: 404,
      message: 'Checkpoint ckpt-foreign does not belong to profile default_warehouse.',
    });

    globalThis.fetch = vi.fn().mockResolvedValueOnce({
      ok: false,
      status: 409,
      statusText: 'Conflict',
      text: async () =>
        JSON.stringify({
          detail: 'State conflict while creating checkpoint.',
        }),
    });

    await expect(
      createCheckpoint('default_warehouse', { checkpoint_name: 'Conflict' }),
    ).rejects.toMatchObject({
      status: 409,
      message: 'State conflict while creating checkpoint.',
    });

    globalThis.fetch = vi.fn().mockResolvedValueOnce({
      ok: false,
      status: 422,
      statusText: 'Unprocessable Entity',
      text: async () =>
        JSON.stringify({
          detail: 'target_sim_time 9999.0 exceeds state max sim_time 120.0.',
        }),
    });

    await expect(
      branchAtTime('default_warehouse', { target_sim_time: 9999.0 }),
    ).rejects.toMatchObject({
      status: 422,
      message: 'target_sim_time 9999.0 exceeds state max sim_time 120.0.',
    });

    globalThis.fetch = vi.fn().mockResolvedValueOnce({
      ok: false,
      status: 422,
      statusText: 'Unprocessable Entity',
      text: async () =>
        JSON.stringify({
          detail: 'sim_time must be >= 0.0',
        }),
    });

    await expect(
      getStatistics('default_warehouse', { simTime: -5 }),
    ).rejects.toMatchObject({
      status: 422,
      message: 'sim_time must be >= 0.0',
    });
  });
});

describe('exportRepackingYaml & triggerYamlFileDownload', () => {
  const originalFetch = globalThis.fetch;
  const originalCreateObjectURL = URL.createObjectURL;
  const originalRevokeObjectURL = URL.revokeObjectURL;

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    URL.createObjectURL = originalCreateObjectURL;
    URL.revokeObjectURL = originalRevokeObjectURL;
    vi.restoreAllMocks();
  });

  it('calls default export endpoint and extracts filename from Content-Disposition', async () => {
    const sampleYaml = 'run_metadata:\n  run_id: default_warehouse_Genesis_State_t120s\n';
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({
        'Content-Type': 'application/x-yaml',
        'Content-Disposition':
          'attachment; filename="default_warehouse_Genesis_State_t120s.yaml"',
      }),
      text: async () => sampleYaml,
    });

    const result = await exportRepackingYaml('default_warehouse');
    expect(result).toEqual({
      yamlContent: sampleYaml,
      filename: 'default_warehouse_Genesis_State_t120s.yaml',
    });
    expect(globalThis.fetch).toHaveBeenCalledWith(
      '/api/simulation/default_warehouse/export/repacking.yaml',
      expect.objectContaining({
        headers: expect.objectContaining({
          Accept: 'application/x-yaml, text/yaml, application/json',
        }),
      }),
    );
    expect(api.exportRepackingYaml).toBe(exportRepackingYaml);
    expect(api.triggerYamlFileDownload).toBe(triggerYamlFileDownload);
  });

  it('serializes all custom query parameters including simTime=0 and maxStationSpreadZDelta=0', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers({
        'Content-Disposition': 'attachment; filename="custom_run.yaml"',
      }),
      text: async () => 'horizon:\n  t_max: 8\n',
    });

    await exportRepackingYaml('default_warehouse', {
      stateId: '11111111-1111-1111-1111-111111111111',
      simTime: 0,
      tBucketDuration: 30,
      tMax: 8,
      safetyLimitSLim: 150,
      maxStationSpreadZDelta: 0,
      solverStrategy: 'BASELINE',
      timeLimitSeconds: 45,
      runId: 'custom_run',
      w1: 0.25,
      w2: 0.25,
      w3: 0.25,
      w4: 0.25,
      alpha1NormalPenalty: 0.2,
      alpha2SafetyPenalty: 6.0,
      strictDeadlineMode: true,
      demandTimeBasis: 'latest_finish_time',
      includeDerivedFields: true,
      onlyActiveItems: true,
    });

    const [calledUrl] = (globalThis.fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    const parsedUrl = new URL(calledUrl as string, 'http://localhost');
    expect(parsedUrl.pathname).toBe(
      '/api/simulation/default_warehouse/export/repacking.yaml',
    );
    expect(parsedUrl.searchParams.get('state_id')).toBe(
      '11111111-1111-1111-1111-111111111111',
    );
    expect(parsedUrl.searchParams.get('sim_time')).toBe('0');
    expect(parsedUrl.searchParams.get('t_bucket_duration')).toBe('30');
    expect(parsedUrl.searchParams.get('t_max')).toBe('8');
    expect(parsedUrl.searchParams.get('safety_limit_s_lim')).toBe('150');
    expect(parsedUrl.searchParams.get('max_station_spread_z_delta')).toBe('0');
    expect(parsedUrl.searchParams.get('solver_strategy')).toBe('BASELINE');
    expect(parsedUrl.searchParams.get('time_limit_seconds')).toBe('45');
    expect(parsedUrl.searchParams.get('run_id')).toBe('custom_run');
    expect(parsedUrl.searchParams.get('w1')).toBe('0.25');
    expect(parsedUrl.searchParams.get('w2')).toBe('0.25');
    expect(parsedUrl.searchParams.get('w3')).toBe('0.25');
    expect(parsedUrl.searchParams.get('w4')).toBe('0.25');
    expect(parsedUrl.searchParams.get('alpha_1_normal_penalty')).toBe('0.2');
    expect(parsedUrl.searchParams.get('alpha_2_safety_penalty')).toBe('6');
    expect(parsedUrl.searchParams.get('strict_deadline_mode')).toBe('true');
    expect(parsedUrl.searchParams.get('demand_time_basis')).toBe('latest_finish_time');
    expect(parsedUrl.searchParams.get('include_derived_fields')).toBe('true');
    expect(parsedUrl.searchParams.get('only_active_items')).toBe('true');
  });

  it('appends repeated objective_weights and falls back to default filename when header is absent', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: new Headers(),
      text: async () => 'run_metadata: {}\n',
    });

    const result = await exportRepackingYaml('warehouse_10000_skus', {
      objectiveWeights: [0.4, 0.3, 0.2, 0.1],
    });

    expect(result.filename).toBe('warehouse_10000_skus_repacking.yaml');
    const [calledUrl] = (globalThis.fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    const parsedUrl = new URL(calledUrl as string, 'http://localhost');
    expect(parsedUrl.searchParams.getAll('objective_weights')).toEqual([
      '0.4',
      '0.3',
      '0.2',
      '0.1',
    ]);
  });

  it('formats 422 Pydantic query arrays, 422 string detail, and 404 responses into ApiError', async () => {
    globalThis.fetch = vi
      .fn()
      .mockResolvedValueOnce({
        ok: false,
        status: 422,
        statusText: 'Unprocessable Entity',
        text: async () =>
          JSON.stringify({
            detail: [
              {
                loc: ['query', 't_max'],
                msg: 'Input should be greater than or equal to 1',
                type: 'greater_than_equal',
              },
            ],
          }),
      })
      .mockResolvedValueOnce({
        ok: false,
        status: 422,
        statusText: 'Unprocessable Entity',
        text: async () =>
          JSON.stringify({
            detail: 'ERR_CAPACITY_CONSISTENCY: safety_limit_s_lim must be < total_capacity_s',
          }),
      })
      .mockResolvedValueOnce({
        ok: false,
        status: 404,
        statusText: 'Not Found',
        text: async () =>
          JSON.stringify({
            detail: "Profile runner 'missing_profile' not found.",
          }),
      });

    await expect(
      exportRepackingYaml('default_warehouse', { tMax: 0 }),
    ).rejects.toMatchObject({
      name: 'ApiError',
      status: 422,
      message: 't_max: Input should be greater than or equal to 1',
    });

    await expect(
      exportRepackingYaml('default_warehouse', { safetyLimitSLim: 99999 }),
    ).rejects.toSatisfy(
      (err: unknown) =>
        err instanceof ApiError &&
        err.status === 422 &&
        err.message ===
          'ERR_CAPACITY_CONSISTENCY: safety_limit_s_lim must be < total_capacity_s',
    );

    await expect(exportRepackingYaml('missing_profile')).rejects.toMatchObject({
      name: 'ApiError',
      status: 404,
      message: "Profile runner 'missing_profile' not found.",
    });
  });

  it('triggerYamlFileDownload creates Blob URL, clicks hidden anchor, removes it, and revokes URL', () => {
    const createObjectURLSpy = vi.fn().mockReturnValue('blob:http://localhost/yaml-123');
    const revokeObjectURLSpy = vi.fn();
    URL.createObjectURL = createObjectURLSpy;
    URL.revokeObjectURL = revokeObjectURLSpy;

    const clickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => {});
    const appendSpy = vi.spyOn(document.body, 'appendChild');
    const removeSpy = vi.spyOn(document.body, 'removeChild');

    triggerYamlFileDownload('run_metadata: {}\n', 'test_export.yaml');

    expect(createObjectURLSpy).toHaveBeenCalledTimes(1);
    const [blobArg] = createObjectURLSpy.mock.calls[0];
    expect(blobArg).toBeInstanceOf(Blob);
    expect((blobArg as Blob).type).toBe('application/x-yaml;charset=utf-8');

    expect(appendSpy).toHaveBeenCalledTimes(1);
    const anchor = appendSpy.mock.calls[0][0] as HTMLAnchorElement;
    expect(anchor.tagName).toBe('A');
    expect(anchor.getAttribute('href')).toBe('blob:http://localhost/yaml-123');
    expect(anchor.download).toBe('test_export.yaml');
    expect(anchor.style.display).toBe('none');

    expect(clickSpy).toHaveBeenCalledTimes(1);
    expect(removeSpy).toHaveBeenCalledWith(anchor);
    expect(document.body.contains(anchor)).toBe(false);
    expect(revokeObjectURLSpy).toHaveBeenCalledWith('blob:http://localhost/yaml-123');
  });
});
