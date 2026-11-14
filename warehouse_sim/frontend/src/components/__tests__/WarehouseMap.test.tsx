import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { WarehouseMap } from '../WarehouseMap';
import { useSimStore } from '../../store/useSimStore';
import type { WarehouseSnapshotPayload } from '../../types/warehouse';

const mockSnapshot: WarehouseSnapshotPayload = {
  profile_id: 'default_warehouse',
  profile_name: 'default_warehouse',
  state_id: 'state-01',
  state_name: 'Initial State',
  mode: 'LIVE',
  run_status: 'RUNNING',
  sim_time: 125.5,
  sim_time_formatted: '00:02:05',
  speed_multiplier: 1.0,
  high_speed_aggregation_active: false,
  high_bay_zone: {
    zone_id: 'ZONE_1_HIGH_BAY',
    total_pallets: 150,
    full_pallets_count: 120,
    partial_pallets_count: 30,
    total_cases: 6000,
    sku_breakdown: [
      {
        item_id: 'item-1',
        item_number: 'SKU-001',
        item_name: 'Product 1',
        abc_class: 'A',
        pallet_count: 80,
        full_pallet_count: 70,
        partial_pallet_count: 10,
        total_cases: 3200,
      },
    ],
    sample_lus: [
      {
        lu_id: 'lu-hb-01',
        lu_barcode: 'PAL-HB-01',
        loading_aid_type: 'PALLET',
        is_full_pallet: true,
        is_homogeneous: true,
        is_robot_compatible: true,
        item_number: 'SKU-001',
        pkv_code: 'PKV-01',
        cubature_name: 'EUR_PALLET',
        quantity_cases: 40,
        quantity_layers: 4,
        current_load_volume_m3: 1.2,
        max_load_volume_m3: 1.2,
        allocated_order_number: null,
        enter_sim_time: 10,
      },
    ],
  },
  repacking_stations: [
    {
      station_id: 'RS-ROBOT-01',
      station_code: 'RS-ROBOT-01',
      station_type: 'REPACKING',
      operator_type: 'ROBOT',
      status: 'REPACKING',
      active_order_id: 'rpo-1',
      active_order_number: 'RPO-100',
      current_lu_id: 'lu-rs-01',
      current_lu_barcode: 'PAL-RS-01',
      progress_completed: 3,
      progress_total: 5,
      progress_pct: 60.0,
      staging_countdown_s: null,
      planned_start_time: 100,
      latest_finish_time: 200,
    },
  ],
  scp_reserve_zone: {
    zone_id: 'ZONE_3_SCP_RESERVE',
    current_trays: 800,
    inbound_reserved_trays: 50,
    max_trays: 1000,
    utilization_pct: 80.0,
    hours_of_supply: 2.2,
    target_hours_of_supply: 2.0,
    health_level: 'EMERALD',
    sku_tray_counts: { 'SKU-001': 400, 'SKU-002': 400 },
    sample_trays: [
      {
        lu_id: 'tray-sample-01',
        lu_barcode: 'TRY-001',
        loading_aid_type: 'TRAY',
        is_full_pallet: true,
        is_homogeneous: true,
        is_robot_compatible: true,
        item_number: 'SKU-001',
        pkv_code: 'PKV-01',
        cubature_name: 'TRAY_STD',
        quantity_cases: 1,
        quantity_layers: 1,
        current_load_volume_m3: 0.05,
        max_load_volume_m3: 0.05,
        allocated_order_number: null,
        enter_sim_time: 100,
      },
    ],
  },
  picking_stations: [
    {
      station_id: 'PS-ROBOT-01',
      station_code: 'PS-ROBOT-01',
      station_type: 'PICKING',
      operator_type: 'ROBOT',
      status: 'PICKING',
      active_order_id: 'pio-1',
      active_order_number: 'PIO-500',
      current_lu_id: null,
      current_lu_barcode: null,
      progress_completed: 12,
      progress_total: 20,
      progress_pct: 60.0,
      staging_countdown_s: 45,
      planned_start_time: 110,
      latest_finish_time: 170,
    },
  ],
  shipping_buffer_zone: {
    zone_id: 'ZONE_5_SHIPPING_BUFFER',
    completed_pallets_count: 15,
    total_cases_shipped: 1200,
    on_time_pct: 98.5,
    outbound_pallets: [
      {
        lu_id: 'lu-shipped-01',
        lu_barcode: 'PAL-OUT-01',
        loading_aid_type: 'PALLET',
        is_full_pallet: true,
        is_homogeneous: true,
        is_robot_compatible: true,
        item_number: 'SKU-001',
        pkv_code: 'PKV-01',
        cubature_name: 'EUR_PALLET',
        quantity_cases: 40,
        quantity_layers: 4,
        current_load_volume_m3: 1.2,
        max_load_volume_m3: 1.2,
        allocated_order_number: null,
        enter_sim_time: 120,
      },
    ],
  },
  corridors: {
    CORRIDOR_A_FORWARD: {
      corridor_id: 'CORRIDOR_A_FORWARD',
      source_zone: 'ZONE_1_HIGH_BAY',
      target_zone: 'ZONE_2_REPACKING',
      direction: 'FORWARD',
      loading_aid_type: 'PALLET',
      active_transit_count: 1,
      flow_rate_lus_per_min: 10.0,
      high_speed_aggregated_mode: false,
      in_transit_lus: [
        {
          lu_id: 'lu-transit-pallet-01',
          lu_barcode: 'PAL-TR-01',
          tpo_id: 'tpo-1',
          tpo_number: 'TPO-01',
          related_order_number: 'RPO-100',
          loading_aid_type: 'PALLET',
          is_full_pallet: false,
          is_homogeneous: true,
          item_number: 'SKU-001',
          pkv_code: 'PKV-01',
          quantity_cases: 20,
          quantity_layers: 2,
          corridor_id: 'CORRIDOR_A_FORWARD',
          source_zone: 'ZONE_1_HIGH_BAY',
          target_zone: 'ZONE_2_REPACKING',
          start_sim_time: 100,
          end_sim_time: 200,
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
      active_transit_count: 1,
      flow_rate_lus_per_min: 15.0,
      high_speed_aggregated_mode: false,
      in_transit_lus: [
        {
          lu_id: 'lu-transit-tray-01',
          lu_barcode: 'TRY-TR-01',
          tpo_id: 'tpo-2',
          tpo_number: 'TPO-02',
          related_order_number: null,
          loading_aid_type: 'TRAY',
          is_full_pallet: true,
          is_homogeneous: true,
          item_number: 'SKU-002',
          pkv_code: 'PKV-02',
          quantity_cases: 1,
          quantity_layers: 1,
          corridor_id: 'CORRIDOR_B',
          source_zone: 'ZONE_2_REPACKING',
          target_zone: 'ZONE_3_SCP_RESERVE',
          start_sim_time: 110,
          end_sim_time: 210,
          progress: 0.3,
        },
      ],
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
      active_transit_count: 1,
      flow_rate_lus_per_min: 5.0,
      high_speed_aggregated_mode: false,
      in_transit_lus: [
        {
          lu_id: 'lu-transit-pallet-02',
          lu_barcode: 'PAL-TR-02',
          tpo_id: 'tpo-3',
          tpo_number: 'TPO-03',
          related_order_number: 'PIO-500',
          loading_aid_type: 'PALLET',
          is_full_pallet: true,
          is_homogeneous: true,
          item_number: 'SKU-001',
          pkv_code: 'PKV-01',
          quantity_cases: 40,
          quantity_layers: 4,
          corridor_id: 'CORRIDOR_D',
          source_zone: 'ZONE_4_PICKING',
          target_zone: 'ZONE_5_SHIPPING_BUFFER',
          start_sim_time: 120,
          end_sim_time: 220,
          progress: 0.7,
        },
      ],
    },
  },
};

describe('WarehouseMap Component', () => {
  beforeEach(() => {
    useSimStore.setState({
      activeProfileId: 'default_warehouse',
      snapshot: mockSnapshot,
      speedMultiplier: 1.0,
      selectedEntityId: null,
      selectedEntityType: null,
    });
  });

  it('renders all 5 color-coded Zones on the 2188x700 canvas with viewBox scrolling', () => {
    render(<WarehouseMap />);

    // Top SVG canvas exists with coordinate viewBox 0 0 2188 700 and explicit width/height
    const svg = screen.getByTestId('warehouse-map-svg');
    expect(svg).toBeInTheDocument();
    expect(svg).toHaveAttribute('viewBox', '0 0 2188 700');
    expect(svg).toHaveAttribute('width', '2188');
    expect(svg).toHaveAttribute('height', '700');

    // Scroll container wraps the SVG canvas
    const scrollContainer = screen.getByTestId('warehouse-map-scroll-container');
    expect(scrollContainer).toBeInTheDocument();
    expect(scrollContainer).toHaveClass('overflow-auto');

    // All 5 Zone containers and Zone Cards are rendered with widened dimensions
    const zone1 = screen.getByTestId('zone-container-ZONE_1_HIGH_BAY');
    expect(zone1).toBeInTheDocument();
    expect(zone1).toHaveAttribute('width', '280');
    expect(screen.getByTestId('zone-1-high-bay')).toBeInTheDocument();
    expect(screen.getByText('ZONE 1')).toBeInTheDocument();
    expect(screen.getByText('HIGH BAY RESERVE')).toBeInTheDocument();

    const zone2 = screen.getByTestId('zone-container-ZONE_2_REPACKING');
    expect(zone2).toBeInTheDocument();
    expect(zone2).toHaveAttribute('width', '340');
    expect(screen.getByTestId('zone-2-repacking')).toBeInTheDocument();
    expect(screen.getByText('ZONE 2')).toBeInTheDocument();
    expect(screen.getByText('REPACKING STATIONS')).toBeInTheDocument();

    const zone3 = screen.getByTestId('zone-container-ZONE_3_SCP_RESERVE');
    expect(zone3).toBeInTheDocument();
    expect(zone3).toHaveAttribute('width', '280');
    expect(screen.getByTestId('zone-3-scp-reserve')).toBeInTheDocument();
    expect(screen.getByText('ZONE 3')).toBeInTheDocument();
    expect(screen.getByText('SCP RESERVE')).toBeInTheDocument();

    const zone4 = screen.getByTestId('zone-container-ZONE_4_PICKING');
    expect(zone4).toBeInTheDocument();
    expect(zone4).toHaveAttribute('width', '340');
    expect(screen.getByTestId('zone-4-picking')).toBeInTheDocument();
    expect(screen.getByText('ZONE 4')).toBeInTheDocument();
    expect(screen.getByText('PICKING STATIONS')).toBeInTheDocument();

    const zone5 = screen.getByTestId('zone-container-ZONE_5_SHIPPING_BUFFER');
    expect(zone5).toBeInTheDocument();
    expect(zone5).toHaveAttribute('width', '260');
    expect(screen.getByTestId('zone-5-shipping-buffer')).toBeInTheDocument();
    expect(screen.getByText('ZONE 5')).toBeInTheDocument();
    expect(screen.getByText('SHIPPING BUFFER')).toBeInTheDocument();
  });

  it('renders all 4 Corridors (5 directional lanes) with identifiers', () => {
    render(<WarehouseMap />);

    // 5 directional corridor lanes rendered
    expect(screen.getByTestId('corridor-CORRIDOR_A_FORWARD')).toBeInTheDocument();
    expect(screen.getByTestId('corridor-CORRIDOR_A_RETURN')).toBeInTheDocument();
    expect(screen.getByTestId('corridor-CORRIDOR_B')).toBeInTheDocument();
    expect(screen.getByTestId('corridor-CORRIDOR_C')).toBeInTheDocument();
    expect(screen.getByTestId('corridor-CORRIDOR_D')).toBeInTheDocument();
  });

  it('renders Warehouse Status HUD overlay with profile, sim time, transit count, and status', () => {
    render(<WarehouseMap />);

    const hud = screen.getByTestId('warehouse-status-hud');
    expect(hud).toBeInTheDocument();

    expect(screen.getByTestId('hud-profile-badge')).toHaveTextContent('default_warehouse');
    expect(screen.getByTestId('hud-sim-time')).toHaveTextContent('00:02:05');
    // Total in transit across corridors: 1 (A forward) + 0 (A return) + 1 (B) + 0 (C) + 1 (D) = 3 LUs
    expect(screen.getByTestId('hud-in-transit-count')).toHaveTextContent('3 LUs');
    expect(screen.getByTestId('hud-aggregation-status')).toHaveTextContent('DISCRETE TOKENS (30Hz)');
  });

  it('displays high-speed aggregation badge in HUD when speed multiplier is >= 1000', () => {
    render(<WarehouseMap speedMultiplier={1000} />);

    const badge = screen.getByTestId('hud-aggregation-status');
    expect(badge).toHaveTextContent('HIGH-SPEED AGGREGATION ACTIVE');
  });

  it('dispatches selectEntity when an in-transit LU token is clicked', () => {
    const selectEntitySpy = vi.fn();

    render(<WarehouseMap onSelectEntity={selectEntitySpy} />);

    // Pallet token in Corridor A Forward
    const palletToken = screen.getByTestId('pallet-token-lu-transit-pallet-01');
    expect(palletToken).toBeInTheDocument();

    fireEvent.click(palletToken);
    expect(selectEntitySpy).toHaveBeenCalledWith('lu-transit-pallet-01', 'LU');
  });

  it('dispatches selectEntity when a station card is clicked', () => {
    const selectEntitySpy = vi.fn();

    render(<WarehouseMap onSelectEntity={selectEntitySpy} />);

    // Repacking station RS-ROBOT-01 card
    const stationCard = screen.getByTestId('repack-station-RS-ROBOT-01');
    expect(stationCard).toBeInTheDocument();

    const stationButton = screen.getByRole('button', { name: 'RS-ROBOT-01' });
    fireEvent.click(stationButton);
    expect(selectEntitySpy).toHaveBeenCalledWith('RS-ROBOT-01', 'STATION');
  });

  it('renders empty skeleton placeholder when snapshot is null', () => {
    render(<WarehouseMap snapshot={null} />);

    expect(screen.getByTestId('warehouse-map-skeleton')).toBeInTheDocument();
    const skeletonSvg = screen.getByTestId('warehouse-skeleton-svg');
    expect(skeletonSvg).toBeInTheDocument();
    expect(skeletonSvg).toHaveAttribute('viewBox', '0 0 2188 700');
    expect(skeletonSvg).toHaveAttribute('width', '2188');
    expect(skeletonSvg).toHaveAttribute('height', '700');
    expect(screen.getByText(/awaiting simulation telemetry stream/i)).toBeInTheDocument();

    // Active canvas and HUD are NOT rendered in skeleton state
    expect(screen.queryByTestId('warehouse-map-canvas')).not.toBeInTheDocument();
    expect(screen.queryByTestId('warehouse-status-hud')).not.toBeInTheDocument();
  });
});
