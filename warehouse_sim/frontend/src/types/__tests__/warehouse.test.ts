import { describe, it, expect } from 'vitest';
import type {
  WarehouseSnapshotPayload,
  TimelineResponse,
  SimulationControlRequest,
  CorridorTelemetry,
  HighBayZoneState,
  SCPReserveZoneState,
  ShippingBufferZoneState,
  StationCardState,
  EntityInspectorDetail,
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
});
