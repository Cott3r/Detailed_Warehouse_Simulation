import { describe, it, expect } from 'vitest';
import type {
  BranchAtTimeRequest,
  BranchCheckpointRequest,
  BranchStateResponse,
  CanonicalZoneId,
  CheckpointResponse,
  CheckpointSummaryDTO,
  CorridorTelemetry,
  CreateCheckpointRequest,
  EntityInspectorDetail,
  ExtendedSimulationStatistics,
  HighBayZoneState,
  InTransitLU,
  LoadProfileRequest,
  OrderStatus,
  OrderTimelineItem,
  OrderTimelineResponse,
  OrderTimelineStage,
  ProfileWithStatesDTO,
  QueuedLU,
  SavedStateItem,
  SCPReserveZoneState,
  ShippingBufferZoneState,
  SimulationControlRequest,
  SimulationStatisticsResponse,
  StateSummaryDTO,
  StationCardState,
  TimelinePoint,
  TimelineResponse,
  WarehouseSnapshotPayload,
  ZoneDetailResponse,
  ZoneQueueSummary,
  ZoneSlug,
  ZoneStationDetail,
} from '../warehouse';

describe('Warehouse TypeScript Data Contracts', () => {
  it('constructs and type-checks a valid WarehouseSnapshotPayload', () => {
    const mockRepackStation: StationCardState = {
      station_id: '11111111-1111-1111-1111-111111111111',
      station_code: 'RS-01',
      station_type: 'REPACKING',
      operator_type: 'ROBOT',
      status: 'REPACKING',
      active_order_id: '22222222-2222-2222-2222-222222222222',
      active_order_number: 'RPO-00001',
      current_lu_id: '33333333-3333-3333-3333-333333333333',
      current_lu_barcode: 'PALLET-0001',
      progress_completed: 2,
      progress_total: 5,
      progress_pct: 40.0,
      planned_start_time: 100.0,
      latest_finish_time: 250.0,
      staging_countdown_s: 150.0,
    };

    const mockPickStation: StationCardState = {
      station_id: '44444444-4444-4444-4444-444444444444',
      station_code: 'PS-01',
      station_type: 'PICKING',
      operator_type: 'ROBOT',
      status: 'PICKING',
      active_order_id: '55555555-5555-5555-5555-555555555555',
      active_order_number: 'PIO-00001',
      current_lu_id: '66666666-6666-6666-6666-666666666666',
      current_lu_barcode: 'TRAY-0001',
      progress_completed: 12,
      progress_total: 20,
      progress_pct: 60.0,
      planned_start_time: 120.0,
      latest_finish_time: 300.0,
      staging_countdown_s: 180.0,
    };

    const mockHighBay: HighBayZoneState = {
      zone_id: 'ZONE_1_HIGH_BAY',
      total_pallets: 100,
      full_pallets_count: 80,
      partial_pallets_count: 20,
      total_cases: 4500,
      sku_breakdown: [
        {
          item_id: 'item-1',
          item_number: 'SKU-001',
          item_name: 'Test Product A',
          abc_class: 'A',
          pallet_count: 10,
          full_pallet_count: 8,
          partial_pallet_count: 2,
          total_cases: 450,
        },
      ],
      sample_lus: [],
    };

    const mockSCPReserve: SCPReserveZoneState = {
      zone_id: 'ZONE_3_SCP_RESERVE',
      current_trays: 120,
      inbound_reserved_trays: 10,
      max_trays: 200,
      utilization_pct: 60.0,
      hours_of_supply: 2.5,
      target_hours_of_supply: 2.0,
      health_level: 'EMERALD',
      sku_tray_counts: { 'SKU-001': 50 },
      sample_trays: [],
    };

    const mockShippingBuffer: ShippingBufferZoneState = {
      zone_id: 'ZONE_5_SHIPPING_BUFFER',
      completed_pallets_count: 15,
      total_cases_shipped: 750,
      on_time_pct: 98.5,
      outbound_pallets: [],
    };

    const mockCorridors: Record<
      'CORRIDOR_A_FORWARD' | 'CORRIDOR_A_RETURN' | 'CORRIDOR_B' | 'CORRIDOR_C' | 'CORRIDOR_D',
      CorridorTelemetry
    > = {
      CORRIDOR_A_FORWARD: {
        corridor_id: 'CORRIDOR_A_FORWARD',
        source_zone: 'ZONE_1_HIGH_BAY',
        target_zone: 'ZONE_2_REPACKING',
        direction: 'FORWARD',
        loading_aid_type: 'PALLET',
        active_transit_count: 2,
        flow_rate_lus_per_min: 1.5,
        high_speed_aggregated_mode: false,
        in_transit_lus: [
          {
            lu_id: 'lu-trans-1',
            lu_barcode: 'PAL-0099',
            tpo_id: 'tpo-1',
            tpo_number: 'TPO-0001',
            related_order_number: 'RPO-00001',
            loading_aid_type: 'PALLET',
            is_full_pallet: true,
            is_homogeneous: true,
            item_number: 'SKU-001',
            pkv_code: 'PKV-01',
            quantity_cases: 40,
            quantity_layers: 4.0,
            corridor_id: 'CORRIDOR_A_FORWARD',
            source_zone: 'ZONE_1_HIGH_BAY',
            target_zone: 'ZONE_2_REPACKING',
            start_sim_time: 10.0,
            end_sim_time: 30.0,
            progress: 0.5,
          },
        ],
      },
      CORRIDOR_A_RETURN: {
        corridor_id: 'CORRIDOR_A_RETURN',
        source_zone: 'ZONE_2_REPACKING',
        target_zone: 'ZONE_1_HIGH_BAY',
        direction: 'RETURN',
        loading_aid_type: 'PALLET',
        active_transit_count: 0,
        flow_rate_lus_per_min: 0.0,
        high_speed_aggregated_mode: false,
        in_transit_lus: [],
      },
      CORRIDOR_B: {
        corridor_id: 'CORRIDOR_B',
        source_zone: 'ZONE_2_REPACKING',
        target_zone: 'ZONE_3_SCP_RESERVE',
        direction: 'UNIDIRECTIONAL',
        loading_aid_type: 'TRAY',
        active_transit_count: 1,
        flow_rate_lus_per_min: 3.2,
        high_speed_aggregated_mode: false,
        in_transit_lus: [],
      },
      CORRIDOR_C: {
        corridor_id: 'CORRIDOR_C',
        source_zone: 'ZONE_3_SCP_RESERVE',
        target_zone: 'ZONE_4_PICKING',
        direction: 'UNIDIRECTIONAL',
        loading_aid_type: 'TRAY',
        active_transit_count: 3,
        flow_rate_lus_per_min: 4.0,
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
        flow_rate_lus_per_min: 0.5,
        high_speed_aggregated_mode: false,
        in_transit_lus: [],
      },
    };

    const snapshot: WarehouseSnapshotPayload = {
      profile_id: 'profile-uuid',
      profile_name: 'default_warehouse',
      state_id: 'state-uuid',
      state_name: 'Initial State',
      mode: 'LIVE',
      run_status: 'RUNNING',
      sim_time: 150.0,
      sim_time_formatted: '00:02:30',
      speed_multiplier: 1.0,
      high_speed_aggregation_active: false,
      high_bay_zone: mockHighBay,
      repacking_stations: [mockRepackStation],
      scp_reserve_zone: mockSCPReserve,
      picking_stations: [mockPickStation],
      shipping_buffer_zone: mockShippingBuffer,
      corridors: mockCorridors,
    };

    expect(snapshot.run_status).toBe('RUNNING');
    expect(snapshot.high_bay_zone.zone_id).toBe('ZONE_1_HIGH_BAY');
    expect(snapshot.scp_reserve_zone.health_level).toBe('EMERALD');
    expect(snapshot.corridors.CORRIDOR_A_FORWARD.in_transit_lus[0].progress).toBe(0.5);
  });

  it('constructs and type-checks a valid TimelineResponse', () => {
    const timeline: TimelineResponse = {
      profile_id: 'profile-1',
      state_id: 'state-1',
      min_sim_time: 0,
      max_sim_time: 3600,
      current_sim_time: 1200,
      max_trays: 500,
      target_hours_of_supply: 2.0,
      series: [
        {
          sim_time: 0,
          scp_reserve_trays: 100,
          scp_reserve_utilization_pct: 20.0,
          hours_of_supply: 1.2,
        },
        {
          sim_time: 600,
          scp_reserve_trays: 250,
          scp_reserve_utilization_pct: 50.0,
          hours_of_supply: 2.1,
        },
      ],
      markers: [
        {
          sim_time: 0,
          marker_type: 'CHECKPOINT',
          label: 'Genesis Snapshot',
        },
        {
          sim_time: 1800,
          marker_type: 'PIO_WAVE',
          label: 'Wave 1 Released',
        },
      ],
    };

    expect(timeline.series.length).toBe(2);
    expect(timeline.markers[0].marker_type).toBe('CHECKPOINT');
    expect(timeline.series[1].scp_reserve_utilization_pct).toBe(50.0);
  });

  it('verifies SimulationControlRequest actions', () => {
    const startReq: SimulationControlRequest = { action: 'start' };
    const speedReq: SimulationControlRequest = { action: 'set_speed', speed: 10.0 };
    const stepReq: SimulationControlRequest = { action: 'step', step_seconds: 5.0 };
    const rewindReq: SimulationControlRequest = {
      action: 'rewind',
      target_sim_time: 120.0,
    };

    expect(startReq.action).toBe('start');
    expect(speedReq.speed).toBe(10.0);
    expect(stepReq.step_seconds).toBe(5.0);
    expect(rewindReq.target_sim_time).toBe(120.0);
  });

  it('verifies EntityInspectorDetail discriminator and structure', () => {
    const detail: EntityInspectorDetail = {
      entity_id: 'station-01',
      entity_type: 'STATION',
      name: 'Repacking Robot Station 1',
      status: 'REPACKING',
      general_info: { operator: 'ROBOT', capacity: 1 },
      items: null,
    };

    expect(detail.entity_type).toBe('STATION');
    expect(detail.name).toContain('Robot Station 1');
  });

  it('verifies InTransitLU.lane_index, QueuedLU, and multi-lane CorridorTelemetry contracts', () => {
    const queuedLu: QueuedLU = {
      tpo_id: 'tpo-q-1',
      tpo_number: 'TPO-0101',
      related_order_number: 'PIO-0042',
      loading_aid_type: 'TRAY',
      item_number: 'SKU-002',
      quantity_cases: 6,
      source_zone: 'ZONE_2_REPACKING',
      target_zone: 'ZONE_3_SCP_RESERVE',
      priority: 1,
      release_time: 145.0,
    };

    const inTransitLu: InTransitLU = {
      lu_id: 'lu-b-1',
      lu_barcode: 'TRAY-0099',
      tpo_id: 'tpo-b-1',
      tpo_number: 'TPO-0100',
      related_order_number: 'RPO-0010',
      loading_aid_type: 'TRAY',
      is_full_pallet: false,
      is_homogeneous: true,
      item_number: 'SKU-002',
      pkv_code: 'PKV-02',
      quantity_cases: 8,
      quantity_layers: 1.0,
      corridor_id: 'CORRIDOR_B',
      source_zone: 'ZONE_2_REPACKING',
      target_zone: 'ZONE_3_SCP_RESERVE',
      start_sim_time: 140.0,
      end_sim_time: 155.0,
      progress: 0.4,
      lane_index: 2,
    };

    const corridorB: CorridorTelemetry = {
      corridor_id: 'CORRIDOR_B',
      source_zone: 'ZONE_2_REPACKING',
      target_zone: 'ZONE_3_SCP_RESERVE',
      direction: 'UNIDIRECTIONAL',
      loading_aid_type: 'TRAY',
      active_transit_count: 3,
      flow_rate_lus_per_min: 12.5,
      high_speed_aggregated_mode: false,
      in_transit_lus: [inTransitLu],
      lane_count: 3,
      queued_count: 1,
      queued_lus: [queuedLu],
    };

    expect(corridorB.lane_count).toBe(3);
    expect(corridorB.queued_count).toBe(1);
    expect(corridorB.queued_lus?.[0].tpo_number).toBe('TPO-0101');
    expect(corridorB.in_transit_lus[0].lane_index).toBe(2);
  });

  it('verifies ZoneDetailResponse, ZoneStationDetail, ZoneQueueSummary, and zone union types', () => {
    const zoneId: CanonicalZoneId = 'ZONE_2_REPACKING';
    const zoneSlug: ZoneSlug = 'repacking';

    const station: ZoneStationDetail = {
      station_id: 'station-r1',
      station_code: 'RS-01',
      station_type: 'REPACKING',
      operator_type: 'ROBOT',
      status: 'REPACKING',
      is_busy: true,
      active_order_id: 'rpo-1',
      active_order_number: 'RPO-0001',
      order_type: 'RPO',
      current_lu_id: 'lu-1',
      current_lu_barcode: 'PAL-0001',
      progress_completed: 3,
      progress_total: 5,
      progress_pct: 60.0,
      processing_time_per_unit_s: 12.5,
      staging_countdown_s: null,
      order_details: { target_trays: 5 },
    };

    const queueSummary: ZoneQueueSummary = {
      corridor_id: 'CORRIDOR_B',
      direction: 'OUTBOUND',
      queued_count: 1,
      active_transit_count: 2,
      flow_rate_lus_per_min: 6.0,
      queued_lus: [
        {
          tpo_id: 'tpo-2',
          tpo_number: 'TPO-0002',
          related_order_number: 'RPO-0001',
          loading_aid_type: 'TRAY',
          item_number: 'SKU-001',
          quantity_cases: 4,
          source_zone: 'ZONE_2_REPACKING',
          target_zone: 'ZONE_3_SCP_RESERVE',
          priority: 2,
          release_time: 95.0,
        },
      ],
    };

    const zoneDetail: ZoneDetailResponse = {
      profile_id: 'default_warehouse',
      state_id: 'state-1',
      sim_time: 120.0,
      sim_time_formatted: '00:02:00',
      zone_id: zoneId,
      zone_name: 'Repacking Stations',
      metrics: { busy_stations: 1 },
      sku_breakdown: [],
      stationary_lus: [],
      total_lus_count: 4,
      stations: [station],
      inbound_queues: [],
      outbound_queues: [queueSummary],
      extra: { slug: zoneSlug },
    };

    expect(zoneDetail.zone_id).toBe('ZONE_2_REPACKING');
    expect(zoneDetail.stations[0].order_type).toBe('RPO');
    expect(zoneDetail.outbound_queues[0].queued_lus).toHaveLength(1);
  });

  it('verifies OrderTimelineResponse, OrderTimelineItem, and OrderTimelineStage contracts', () => {
    const status: OrderStatus = 'IN_PROGRESS';
    const stages: OrderTimelineStage[] = [
      {
        stage: 'PLANNED',
        status: 'COMPLETED',
        start_sim_time: 0,
        end_sim_time: 10,
        duration_s: 10,
      },
      {
        stage: 'PICKING',
        status: 'ACTIVE',
        start_sim_time: 40,
        end_sim_time: null,
        duration_s: null,
      },
    ];

    const order: OrderTimelineItem = {
      pio_id: 'pio-1',
      pio_number: 'PIO-00001',
      status,
      lifecycle_stage: 'PICKING',
      total_cases_required: 24,
      total_cases_picked: 12,
      sku_count: 3,
      target_station_code: 'PS-01',
      created_sim_time: 0,
      planned_start_time: 15,
      planned_finish_time: 120,
      latest_finish_time: 180,
      actual_start_time: 16,
      actual_finish_time: null,
      repacking_start_time: 16,
      repacking_end_time: 38,
      picking_start_time: 40,
      picking_end_time: null,
      shipped_sim_time: null,
      is_on_time: true,
      linked_rpo_count: 2,
      stages,
    };

    const response: OrderTimelineResponse = {
      profile_id: 'default_warehouse',
      state_id: 'state-1',
      current_sim_time: 75.0,
      total_orders: 10,
      filtered_orders_count: 1,
      counts_by_stage: { PICKING: 1, PLANNED: 9 },
      orders: [order],
    };

    expect(response.orders[0].lifecycle_stage).toBe('PICKING');
    expect(response.orders[0].stages).toHaveLength(2);
    expect(response.counts_by_stage.PICKING).toBe(1);
  });

  it('supports backward-compatible 5-field stages and multi-instance OrderTimelineStage metadata', () => {
    const legacyStage: OrderTimelineStage = {
      stage: 'REPACKING',
      status: 'COMPLETED',
      start_sim_time: 10,
      end_sim_time: 40,
      duration_s: 30,
    };

    const minimalStage: OrderTimelineStage = {
      stage: 'SHIPPING',
      status: 'PENDING',
    };

    const multiInstanceStages: OrderTimelineStage[] = [
      legacyStage,
      minimalStage,
      {
        stage: 'REPACKING',
        status: 'COMPLETED',
        start_sim_time: 12,
        end_sim_time: 42,
        duration_s: 30,
        instance_id: 'RPO-000001',
        label: 'RPO-000001',
        entity_id: 'rpo-uuid-1',
        entity_code: 'RPO-000001',
      },
      {
        stage: 'REPACKING',
        status: 'ACTIVE',
        start_sim_time: 18,
        end_sim_time: null,
        duration_s: null,
        instance_id: 'RPO-000002',
        label: 'RPO-000002',
        entity_id: 'rpo-uuid-2',
        entity_code: 'RPO-000002',
      },
      {
        stage: 'SHIPPING',
        status: 'COMPLETED',
        start_sim_time: 80,
        end_sim_time: 95,
        duration_s: 15,
        instance_id: null,
        label: null,
        entity_id: null,
        entity_code: null,
      },
    ];

    const pioDetail: EntityInspectorDetail = {
      entity_id: 'pio-1',
      entity_type: 'PIO',
      name: 'PIO-00001',
      status: 'IN_PROGRESS',
      general_info: { pio_number: 'PIO-00001' },
      order_lineage: {
        created_sim_time: 0,
        planned_start_time: 15,
        linked_rpo_count: 2,
      },
    };

    expect(legacyStage.instance_id).toBeUndefined();
    expect(multiInstanceStages[2].instance_id).toBe('RPO-000001');
    expect(multiInstanceStages[2].entity_code).toBe('RPO-000001');
    expect(multiInstanceStages[4].label).toBeNull();
    expect(pioDetail.order_lineage?.linked_rpo_count).toBe(2);
  });

  it('supports extended_statistics and SCP case counts on WarehouseSnapshotPayload and TimelinePoint', () => {
    const extStats: ExtendedSimulationStatistics = {
      high_bay_pallets_total: 120,
      high_bay_pallets_by_item: { 'SKU-001': 70, 'SKU-002': 50 },
      scp_reserve_cases_total: 840,
      scp_reserve_cases_by_item: { 'SKU-001': 500, 'SKU-002': 340 },
      active_repacking_stations: 2,
      active_tpos: 6,
      active_picking_stations: 3,
    };

    const scpReserve: SCPReserveZoneState = {
      zone_id: 'ZONE_3_SCP_RESERVE',
      current_trays: 120,
      inbound_reserved_trays: 10,
      max_trays: 200,
      utilization_pct: 60.0,
      hours_of_supply: 2.5,
      target_hours_of_supply: 2.0,
      health_level: 'EMERALD',
      sku_tray_counts: { 'SKU-001': 70, 'SKU-002': 50 },
      total_cases: 840,
      sku_case_counts: { 'SKU-001': 500, 'SKU-002': 340 },
      sample_trays: [],
    };

    const snapshot: WarehouseSnapshotPayload = {
      profile_id: 'default_warehouse',
      profile_name: 'default_warehouse',
      state_id: 'state-1',
      state_name: 'Run A',
      mode: 'LIVE',
      run_status: 'RUNNING',
      sim_time: 180.0,
      sim_time_formatted: '00:03:00',
      speed_multiplier: 2.0,
      high_speed_aggregation_active: false,
      high_bay_zone: {
        zone_id: 'ZONE_1_HIGH_BAY',
        total_pallets: 120,
        full_pallets_count: 100,
        partial_pallets_count: 20,
        total_cases: 5000,
        sku_breakdown: [],
        sample_lus: [],
      },
      repacking_stations: [],
      scp_reserve_zone: scpReserve,
      picking_stations: [],
      shipping_buffer_zone: {
        zone_id: 'ZONE_5_SHIPPING_BUFFER',
        completed_pallets_count: 4,
        total_cases_shipped: 200,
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
          active_transit_count: 1,
          flow_rate_lus_per_min: 1.0,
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
          active_transit_count: 2,
          flow_rate_lus_per_min: 2.0,
          high_speed_aggregated_mode: false,
          in_transit_lus: [],
        },
        CORRIDOR_C: {
          corridor_id: 'CORRIDOR_C',
          source_zone: 'ZONE_3_SCP_RESERVE',
          target_zone: 'ZONE_4_PICKING',
          direction: 'UNIDIRECTIONAL',
          loading_aid_type: 'TRAY',
          active_transit_count: 2,
          flow_rate_lus_per_min: 2.0,
          high_speed_aggregated_mode: false,
          in_transit_lus: [],
        },
        CORRIDOR_D: {
          corridor_id: 'CORRIDOR_D',
          source_zone: 'ZONE_4_PICKING',
          target_zone: 'ZONE_5_SHIPPING_BUFFER',
          direction: 'UNIDIRECTIONAL',
          loading_aid_type: 'PALLET',
          active_transit_count: 1,
          flow_rate_lus_per_min: 1.0,
          high_speed_aggregated_mode: false,
          in_transit_lus: [],
        },
      },
      extended_statistics: extStats,
    };

    const point: TimelinePoint = {
      sim_time: 180.0,
      scp_reserve_trays: 120,
      scp_reserve_utilization_pct: 60.0,
      hours_of_supply: 2.5,
      high_bay_pallets_total: 120,
      high_bay_pallets_by_item: { 'SKU-001': 70, 'SKU-002': 50 },
      scp_reserve_cases_total: 840,
      scp_reserve_cases_by_item: { 'SKU-001': 500, 'SKU-002': 340 },
      active_repacking_stations: 2,
      active_tpos: 6,
      active_picking_stations: 3,
    };

    const timeline: TimelineResponse = {
      profile_id: 'default_warehouse',
      state_id: 'state-1',
      min_sim_time: 0,
      max_sim_time: 180,
      current_sim_time: 180,
      max_trays: 200,
      target_hours_of_supply: 2.0,
      series: [point],
      markers: [],
    };

    const statsResponse: SimulationStatisticsResponse = {
      profile_id: 'default_warehouse',
      state_id: 'state-1',
      sim_time: 180.0,
      mode: 'LIVE',
      current: extStats,
      min_sim_time: 0,
      max_sim_time: 180,
      series: [point],
      markers: [],
    };

    expect(snapshot.scp_reserve_zone.total_cases).toBe(840);
    expect(snapshot.scp_reserve_zone.sku_case_counts?.['SKU-001']).toBe(500);
    expect(snapshot.extended_statistics?.active_tpos).toBe(6);
    expect(timeline.series[0].high_bay_pallets_by_item?.['SKU-002']).toBe(50);
    expect(statsResponse.current.active_picking_stations).toBe(3);
  });

  it('validates hierarchical profile/state/checkpoint lineage and checkpoint/branch request-response contracts', () => {
    const genesisCheckpoint: CheckpointSummaryDTO = {
      checkpoint_id: 'ckpt-genesis',
      active_state_id: 'state-root',
      snapshot_state_id: 'snap-genesis',
      checkpoint_name: 'Genesis',
      checkpoint_type: 'GENESIS',
      sim_time: 0,
      event_seq_at_snapshot: 0,
      state_digest: 'sha256:genesis',
      created_at: '2026-11-20T10:00:00Z',
      parent_checkpoint_id: null,
    };

    const manualCheckpoint: CheckpointSummaryDTO = {
      checkpoint_id: 'ckpt-mid',
      active_state_id: 'state-root',
      snapshot_state_id: 'snap-mid',
      checkpoint_name: 'Midday Peak',
      checkpoint_type: 'MANUAL',
      sim_time: 300.0,
      event_seq_at_snapshot: 42,
      state_digest: 'sha256:mid',
      created_at: '2026-11-20T10:05:00Z',
      parent_checkpoint_id: 'ckpt-genesis',
    };

    const branchedStateItem: SavedStateItem = {
      state_id: 'state-branch-1',
      state_name: 'Branch @ 300s',
      sim_time: 300.0,
      status: 'PAUSED',
      created_at: '2026-11-20T10:06:00Z',
      updated_at: '2026-11-20T10:06:00Z',
      parent_state_id: 'state-root',
      parent_checkpoint_id: 'ckpt-mid',
      genesis_checkpoint_id: 'ckpt-genesis',
      speed_multiplier: 5.0,
      master_seed: 99,
      checkpoints: [manualCheckpoint],
    };

    const profileTree: ProfileWithStatesDTO = {
      profile_id: 'prof-uuid-1',
      profile_name: 'default_warehouse',
      active_state_id: 'state-branch-1',
      config_yaml: 'default_warehouse.yaml',
      saved_states: [
        {
          state_id: 'state-root',
          state_name: 'Root Run',
          sim_time: 600.0,
          status: 'PAUSED',
          created_at: '2026-11-20T10:00:00Z',
          updated_at: '2026-11-20T10:10:00Z',
          parent_state_id: null,
          parent_checkpoint_id: null,
          genesis_checkpoint_id: 'ckpt-genesis',
          speed_multiplier: 1.0,
          master_seed: 42,
          checkpoints: [genesisCheckpoint, manualCheckpoint],
        },
        branchedStateItem,
      ],
    };

    const createNewReq: LoadProfileRequest = {
      profile_name: 'default_warehouse',
      create_new: true,
      new_state_name: 'Fresh Run',
      master_seed: 1234,
    };

    const loadCheckpointReq: LoadProfileRequest = {
      profile_name: 'default_warehouse',
      checkpoint_id: 'ckpt-mid',
      new_state_name: 'Branch from Selector',
    };

    const restartCtrl: SimulationControlRequest = { action: 'restart' };
    const branchCtrl: SimulationControlRequest = {
      action: 'branch',
      checkpoint_id: 'ckpt-mid',
      new_state_name: 'Ctrl Branch',
    };

    const createCkptReq: CreateCheckpointRequest = {
      checkpoint_name: 'Before Wave',
      target_sim_time: 0,
      state_id: 'state-root',
    };

    const branchCkptReq: BranchCheckpointRequest = {
      new_state_name: 'What-if Branch',
      activate: true,
    };

    const branchAtTimeReq: BranchAtTimeRequest = {
      target_sim_time: 240.0,
      new_state_name: 'Branch @ 240s',
      checkpoint_name: 'Ckpt @ 240s',
      state_id: 'state-root',
      activate: true,
    };

    const stateSummary: StateSummaryDTO = {
      state_id: 'state-branch-1',
      profile_name: 'default_warehouse',
      state_name: 'Branch @ 300s',
      sim_time: 300.0,
      speed_multiplier: 5.0,
      status: 'PAUSED',
      hours_of_supply: 2.3,
      master_seed: 99,
      state_digest: 'sha256:branch',
      created_at: '2026-11-20T10:06:00Z',
      updated_at: '2026-11-20T10:06:00Z',
      parent_state_id: 'state-root',
      parent_checkpoint_id: 'ckpt-mid',
      genesis_checkpoint_id: 'ckpt-genesis',
    };

    const minimalSnapshot = {
      profile_id: 'default_warehouse',
      profile_name: 'default_warehouse',
      state_id: 'state-branch-1',
      state_name: 'Branch @ 300s',
    } as WarehouseSnapshotPayload;

    const ckptResponse: CheckpointResponse = {
      checkpoint: manualCheckpoint,
      snapshot: minimalSnapshot,
    };

    const branchResponse: BranchStateResponse = {
      state: stateSummary,
      source_checkpoint_id: 'ckpt-mid',
      snapshot: minimalSnapshot,
    };

    expect(profileTree.profile_id).toBe('prof-uuid-1');
    expect(profileTree.active_state_id).toBe('state-branch-1');
    expect(profileTree.saved_states[1].parent_state_id).toBe('state-root');
    expect(profileTree.saved_states[1].parent_checkpoint_id).toBe('ckpt-mid');
    expect(profileTree.saved_states[1].master_seed).toBe(99);
    expect(manualCheckpoint.parent_checkpoint_id).toBe('ckpt-genesis');
    expect(createNewReq.create_new).toBe(true);
    expect(createNewReq.master_seed).toBe(1234);
    expect(loadCheckpointReq.checkpoint_id).toBe('ckpt-mid');
    expect(restartCtrl.action).toBe('restart');
    expect(branchCtrl.action).toBe('branch');
    expect(createCkptReq.target_sim_time).toBe(0);
    expect(branchCkptReq.activate).toBe(true);
    expect(branchAtTimeReq.target_sim_time).toBe(240.0);
    expect(ckptResponse.checkpoint.checkpoint_id).toBe('ckpt-mid');
    expect(branchResponse.state.parent_checkpoint_id).toBe('ckpt-mid');
    expect(branchResponse.source_checkpoint_id).toBe('ckpt-mid');
  });
});
