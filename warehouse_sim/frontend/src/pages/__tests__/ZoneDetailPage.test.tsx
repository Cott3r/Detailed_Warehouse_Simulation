import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, fireEvent, waitFor, act } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { ZoneDetailPage } from '../ZoneDetailPage';
import { useSimStore, type SimStore } from '../../store/useSimStore';
import type {
  WarehouseSnapshotPayload,
  ZoneDetailResponse,
  ZoneSlug,
} from '../../types/warehouse';

function makeSnapshot(
  overrides: Partial<WarehouseSnapshotPayload> = {},
): WarehouseSnapshotPayload {
  return {
    profile_id: 'default_warehouse',
    profile_name: 'default_warehouse',
    state_id: 'state-1',
    state_name: 'State 1',
    mode: 'LIVE',
    run_status: 'PAUSED',
    sim_time: 120,
    sim_time_formatted: '00:02:00',
    speed_multiplier: 1,
    high_speed_aggregation_active: false,
    high_bay_zone: {
      zone_id: 'ZONE_1_HIGH_BAY',
      total_pallets: 10,
      full_pallets_count: 8,
      partial_pallets_count: 2,
      total_cases: 400,
      sku_breakdown: [],
      sample_lus: [],
    },
    repacking_stations: [],
    scp_reserve_zone: {
      zone_id: 'ZONE_3_SCP_RESERVE',
      current_trays: 40,
      inbound_reserved_trays: 4,
      max_trays: 100,
      utilization_pct: 40,
      hours_of_supply: 2.5,
      target_hours_of_supply: 2.0,
      health_level: 'EMERALD',
      sku_tray_counts: {},
      sample_trays: [],
    },
    picking_stations: [],
    shipping_buffer_zone: {
      zone_id: 'ZONE_5_SHIPPING_BUFFER',
      completed_pallets_count: 2,
      total_cases_shipped: 60,
      on_time_pct: 100,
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
    ...overrides,
  };
}

function makeHighBayDetail(): ZoneDetailResponse {
  return {
    profile_id: 'default_warehouse',
    state_id: 'state-1',
    sim_time: 120,
    sim_time_formatted: '00:02:00',
    zone_id: 'ZONE_1_HIGH_BAY',
    zone_name: 'High Bay Reserve',
    metrics: {
      total_pallets: 2,
      full_pallets_count: 1,
      partial_pallets_count: 1,
      total_cases: 72,
    },
    sku_breakdown: [
      {
        item_id: 'item-1',
        item_number: 'SKU-1001',
        item_name: 'Sparkling Water',
        abc_class: 'A',
        pallet_count: 2,
        full_pallet_count: 1,
        partial_pallet_count: 1,
        total_cases: 72,
      },
    ],
    stationary_lus: [
      {
        lu_id: 'lu-hb-1',
        lu_barcode: 'PLT-HB-001',
        loading_aid_type: 'PALLET',
        item_number: 'SKU-1001',
        pkv_code: 'PKV-A',
        cubature_name: 'EURO-1200x800',
        quantity_cases: 48,
        quantity_layers: 4,
        is_full_pallet: true,
        is_homogeneous: true,
        is_robot_compatible: true,
        current_load_volume_m3: 0,
        max_load_volume_m3: 1.5,
        enter_sim_time: 0,
      },
      {
        lu_id: 'lu-hb-2',
        lu_barcode: 'PLT-HB-002',
        loading_aid_type: 'PALLET',
        item_number: 'SKU-1001',
        pkv_code: 'PKV-A',
        cubature_name: 'EURO-1200x800',
        quantity_cases: 24,
        quantity_layers: 2,
        is_full_pallet: false,
        is_homogeneous: true,
        is_robot_compatible: true,
        current_load_volume_m3: 0,
        max_load_volume_m3: 1.5,
        enter_sim_time: 15,
      },
    ],
    total_lus_count: 2,
    stations: [],
    inbound_queues: [],
    outbound_queues: [
      {
        corridor_id: 'CORRIDOR_A_FORWARD',
        direction: 'FORWARD',
        queued_count: 1,
        active_transit_count: 1,
        flow_rate_lus_per_min: 3.0,
        queued_lus: [
          {
            tpo_id: 'tpo-hb-1',
            tpo_number: 'TPO-101',
            loading_aid_type: 'PALLET',
            item_number: 'SKU-1001',
            quantity_cases: 48,
            source_zone: 'ZONE_1_HIGH_BAY',
            target_zone: 'ZONE_2_REPACKING',
            priority: 1,
            release_time: 120,
            related_order_number: 'RPO-201',
          },
        ],
      },
    ],
    extra: {},
  };
}

function makeRepackingDetail(): ZoneDetailResponse {
  return {
    profile_id: 'default_warehouse',
    state_id: 'state-1',
    sim_time: 120,
    sim_time_formatted: '00:02:00',
    zone_id: 'ZONE_2_REPACKING',
    zone_name: 'Repacking Stations',
    metrics: {
      total_stations: 2,
      busy_stations: 1,
      idle_stations: 1,
      robot_stations: 1,
      worker_stations: 1,
    },
    sku_breakdown: [],
    stationary_lus: [
      {
        lu_id: 'lu-rp-1',
        lu_barcode: 'PLT-RP-009',
        loading_aid_type: 'PALLET',
        item_number: 'SKU-2001',
        pkv_code: 'PKV-B',
        cubature_name: 'EURO-1200x800',
        quantity_cases: 36,
        quantity_layers: 3,
        is_full_pallet: false,
        is_homogeneous: true,
        is_robot_compatible: true,
        current_load_volume_m3: 0,
        max_load_volume_m3: 1.5,
        allocated_order_number: 'RPO-301',
        enter_sim_time: 60,
      },
    ],
    total_lus_count: 1,
    stations: [
      {
        station_id: 'st-rs-r01',
        station_code: 'RS-R01',
        station_type: 'REPACKING',
        operator_type: 'ROBOT',
        status: 'REPACKING',
        is_busy: true,
        active_order_id: 'rpo-301',
        active_order_number: 'RPO-301',
        order_type: 'RPO',
        current_lu_id: 'lu-rp-1',
        current_lu_barcode: 'PLT-RP-009',
        progress_completed: 2,
        progress_total: 4,
        progress_pct: 50,
        processing_time_per_unit_s: 12,
        order_details: {
          rpo_number: 'RPO-301',
          layers_to_repack: 4,
          layers_completed: 2,
          cases_to_yield: 48,
          cases_yielded: 24,
        },
      },
    ],
    inbound_queues: [],
    outbound_queues: [],
    extra: {},
  };
}

function makePickingReserveDetail(): ZoneDetailResponse {
  return {
    profile_id: 'default_warehouse',
    state_id: 'state-1',
    sim_time: 120,
    sim_time_formatted: '00:02:00',
    zone_id: 'ZONE_3_SCP_RESERVE',
    zone_name: 'Picking Reserve',
    metrics: {
      current_trays: 40,
      inbound_reserved_trays: 5,
      max_trays: 100,
      utilization_pct: 40,
      hours_of_supply: 2.5,
      target_hours_of_supply: 2.0,
      health_level: 'EMERALD',
      sku_tray_counts: {
        'SKU-3001': 25,
        'SKU-3002': 15,
      },
    },
    sku_breakdown: [],
    stationary_lus: [
      {
        lu_id: 'lu-tr-1',
        lu_barcode: 'TRY-3001',
        loading_aid_type: 'TRAY',
        item_number: 'SKU-3001',
        pkv_code: 'PKV-T',
        cubature_name: 'TRAY-600x400',
        quantity_cases: 12,
        quantity_layers: 1,
        is_full_pallet: false,
        is_homogeneous: true,
        is_robot_compatible: true,
        current_load_volume_m3: 0,
        max_load_volume_m3: 0.25,
        enter_sim_time: 40,
      },
    ],
    total_lus_count: 40,
    stations: [],
    inbound_queues: [],
    outbound_queues: [],
    extra: {},
  };
}

function makePickingDetail(): ZoneDetailResponse {
  return {
    profile_id: 'default_warehouse',
    state_id: 'state-1',
    sim_time: 120,
    sim_time_formatted: '00:02:00',
    zone_id: 'ZONE_4_PICKING',
    zone_name: 'Picking Stations',
    metrics: {
      total_stations: 1,
      busy_stations: 1,
      idle_stations: 0,
      robot_stations: 0,
      worker_stations: 1,
    },
    sku_breakdown: [],
    stationary_lus: [
      {
        lu_id: 'lu-pk-1',
        lu_barcode: 'PLT-OUT-401',
        loading_aid_type: 'PALLET',
        item_number: 'SKU-4001',
        pkv_code: 'PKV-M',
        cubature_name: 'EURO-1200x800',
        quantity_cases: 10,
        quantity_layers: 1,
        is_full_pallet: false,
        is_homogeneous: false,
        is_robot_compatible: false,
        current_load_volume_m3: 0,
        max_load_volume_m3: 1.5,
        allocated_order_number: 'PIO-401',
        enter_sim_time: 90,
      },
    ],
    total_lus_count: 1,
    stations: [
      {
        station_id: 'st-ps-w01',
        station_code: 'PS-W01',
        station_type: 'PICKING',
        operator_type: 'WORKER',
        status: 'PICKING',
        is_busy: true,
        active_order_id: 'pio-401',
        active_order_number: 'PIO-401',
        order_type: 'PIO',
        current_lu_id: 'lu-pk-1',
        current_lu_barcode: 'PLT-OUT-401',
        progress_completed: 10,
        progress_total: 20,
        progress_pct: 50,
        staging_countdown_s: 45,
        order_details: {
          pio_number: 'PIO-401',
          customer_number: 'CUST-42',
          cases_picked: 10,
          cases_required: 20,
        },
      },
    ],
    inbound_queues: [],
    outbound_queues: [],
    extra: {},
  };
}

function makeShippingBufferDetail(): ZoneDetailResponse {
  return {
    profile_id: 'default_warehouse',
    state_id: 'state-1',
    sim_time: 120,
    sim_time_formatted: '00:02:00',
    zone_id: 'ZONE_5_SHIPPING_BUFFER',
    zone_name: 'Shipping Buffer',
    metrics: {
      completed_pallets_count: 2,
      total_cases_shipped: 60,
      on_time_pct: 100,
      on_time_count: 2,
      late_count: 0,
      completed_orders_count: 2,
    },
    sku_breakdown: [],
    stationary_lus: [
      {
        lu_id: 'lu-sb-1',
        lu_barcode: 'PLT-SHIP-501',
        loading_aid_type: 'PALLET',
        item_number: 'SKU-5001',
        pkv_code: 'PKV-S',
        cubature_name: 'EURO-1200x800',
        quantity_cases: 30,
        quantity_layers: 3,
        is_full_pallet: true,
        is_homogeneous: true,
        is_robot_compatible: true,
        current_load_volume_m3: 0,
        max_load_volume_m3: 1.5,
        allocated_order_number: 'PIO-501',
        enter_sim_time: 110,
      },
    ],
    total_lus_count: 2,
    stations: [],
    inbound_queues: [
      {
        corridor_id: 'CORRIDOR_D',
        direction: 'UNIDIRECTIONAL',
        queued_count: 0,
        active_transit_count: 1,
        flow_rate_lus_per_min: 1.5,
        queued_lus: [],
      },
    ],
    outbound_queues: [],
    extra: {},
  };
}

function renderZonePage(zoneSlug: ZoneSlug) {
  return render(
    <MemoryRouter>
      <ZoneDetailPage zoneSlug={zoneSlug} />
    </MemoryRouter>,
  );
}

describe('ZoneDetailPage', () => {
  let fetchZoneDetailSpy: ReturnType<typeof vi.fn>;
  let selectEntitySpy: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    fetchZoneDetailSpy = vi.fn().mockResolvedValue(undefined);
    selectEntitySpy = vi.fn().mockResolvedValue(undefined);

    useSimStore.setState({
      activeProfileId: 'default_warehouse',
      activeStateId: 'state-1',
      snapshot: makeSnapshot(),
      mode: 'LIVE',
      replaySimTime: null,
      dataRevision: 0,
      zoneDetail: null,
      isLoadingZoneDetail: false,
      fetchZoneDetail: fetchZoneDetailSpy as unknown as SimStore['fetchZoneDetail'],
      selectEntity: selectEntitySpy as unknown as SimStore['selectEntity'],
    });
  });

  it('renders specialized Zone 1 High Bay detail sections and triggers LU & TPO entity selection', () => {
    useSimStore.setState({ zoneDetail: makeHighBayDetail() });
    renderZonePage('high-bay');

    expect(screen.getByTestId('zone-view-high-bay')).toBeInTheDocument();
    expect(screen.getByTestId('high-bay-sku-table')).toBeInTheDocument();
    expect(screen.getByTestId('sku-row-SKU-1001')).toBeInTheDocument();
    expect(screen.getByTestId('lu-row-lu-hb-1')).toBeInTheDocument();
    expect(screen.getByTestId('queue-card-CORRIDOR_A_FORWARD')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('lu-barcode-lu-hb-1'));
    expect(selectEntitySpy).toHaveBeenCalledWith('lu-hb-1', 'LU');

    fireEvent.click(screen.getByTestId('queued-tpo-tpo-hb-1'));
    expect(selectEntitySpy).toHaveBeenCalledWith('tpo-hb-1', 'TPO');
  });

  it('renders specialized Zone 2 Repacking detail sections and triggers station & RPO selection', () => {
    useSimStore.setState({ zoneDetail: makeRepackingDetail() });
    renderZonePage('repacking');

    expect(screen.getByTestId('zone-view-repacking')).toBeInTheDocument();
    expect(screen.getByTestId('detail-station-RS-R01')).toBeInTheDocument();
    expect(screen.getByTestId('station-order-link-RS-R01')).toHaveTextContent('RPO-301');
    expect(screen.getByTestId('lu-row-lu-rp-1')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('station-link-RS-R01'));
    expect(selectEntitySpy).toHaveBeenCalledWith('st-rs-r01', 'STATION');

    fireEvent.click(screen.getByTestId('station-order-link-RS-R01'));
    expect(selectEntitySpy).toHaveBeenCalledWith('rpo-301', 'RPO');
  });

  it('renders specialized Zone 3 Picking Reserve detail and derives Distinct SKUs header KPI from metrics.sku_tray_counts', () => {
    useSimStore.setState({ zoneDetail: makePickingReserveDetail() });
    renderZonePage('picking-reserve');

    expect(screen.getByTestId('zone-view-picking-reserve')).toBeInTheDocument();
    expect(screen.getByTestId('reserve-health-badge-EMERALD')).toBeInTheDocument();
    expect(screen.getByTestId('picking-reserve-sku-table')).toBeInTheDocument();
    expect(screen.getByTestId('sku-tray-row-SKU-3001')).toBeInTheDocument();
    expect(screen.getByTestId('sku-tray-row-SKU-3002')).toBeInTheDocument();
    expect(screen.getByTestId('lu-row-lu-tr-1')).toBeInTheDocument();

    // Critical bugfix check: sku_breakdown is [] for Zone 3, so Distinct SKUs must come from sku_tray_counts (2)
    expect(screen.getByTestId('zone-summary-skus')).toHaveTextContent('2');
    expect(screen.getByTestId('zone-summary-lus')).toHaveTextContent('40');
  });

  it('renders specialized Zone 4 Picking detail sections including staging countdown and PIO selection', () => {
    useSimStore.setState({ zoneDetail: makePickingDetail() });
    renderZonePage('picking');

    expect(screen.getByTestId('zone-view-picking')).toBeInTheDocument();
    expect(screen.getByTestId('picking-earliest-staging-due')).toHaveTextContent('00:45');
    expect(screen.getByTestId('detail-station-PS-W01')).toBeInTheDocument();
    expect(screen.getByTestId('station-countdown-PS-W01')).toHaveTextContent('00:45');

    fireEvent.click(screen.getByTestId('station-order-link-PS-W01'));
    expect(selectEntitySpy).toHaveBeenCalledWith('pio-401', 'PIO');
  });

  it('renders specialized Zone 5 Shipping Buffer detail sections with SLA tile and outbound pallets', () => {
    useSimStore.setState({ zoneDetail: makeShippingBufferDetail() });
    renderZonePage('shipping-buffer');

    expect(screen.getByTestId('zone-view-shipping-buffer')).toBeInTheDocument();
    expect(screen.getByTestId('shipping-sla-tile')).toHaveTextContent('100.0%');
    expect(screen.getByTestId('lu-row-lu-sb-1')).toBeInTheDocument();
    expect(screen.getByTestId('queue-card-CORRIDOR_D')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('lu-order-lu-sb-1'));
    expect(selectEntitySpy).toHaveBeenCalledWith('PIO-501', 'PIO');
  });

  it('re-fetches zone detail when activeStateId changes within the same profile', async () => {
    renderZonePage('high-bay');

    await waitFor(() => {
      expect(fetchZoneDetailSpy).toHaveBeenCalledTimes(1);
    });
    expect(fetchZoneDetailSpy).toHaveBeenLastCalledWith('ZONE_1_HIGH_BAY', undefined);

    act(() => {
      useSimStore.setState({ activeStateId: 'state-2' });
    });

    await waitFor(() => {
      expect(fetchZoneDetailSpy).toHaveBeenCalledTimes(2);
    });
    expect(fetchZoneDetailSpy).toHaveBeenLastCalledWith('ZONE_1_HIGH_BAY', undefined);
  });

  it('passes replay sim_time in REPLAY mode and updates when replaySimTime changes', async () => {
    useSimStore.setState({
      mode: 'REPLAY',
      replaySimTime: null,
      snapshot: makeSnapshot({ mode: 'REPLAY', sim_time: 75.5, sim_time_formatted: '00:01:15' }),
    });

    renderZonePage('high-bay');

    expect(screen.getByTestId('zone-detail-mode-badge')).toHaveTextContent('REPLAY');
    await waitFor(() => {
      expect(fetchZoneDetailSpy).toHaveBeenCalledWith('ZONE_1_HIGH_BAY', 75.5);
    });

    act(() => {
      useSimStore.setState({ replaySimTime: 42.0 });
    });

    await waitFor(() => {
      expect(fetchZoneDetailSpy).toHaveBeenCalledWith('ZONE_1_HIGH_BAY', 42.0);
    });
  });

  it('refreshes on PAUSED step sim_time change and dataRevision bump', async () => {
    renderZonePage('high-bay');

    await waitFor(() => {
      expect(fetchZoneDetailSpy).toHaveBeenCalledTimes(1);
    });

    act(() => {
      useSimStore.setState({
        snapshot: makeSnapshot({ run_status: 'PAUSED', sim_time: 125, sim_time_formatted: '00:02:05' }),
      });
    });

    await waitFor(() => {
      expect(fetchZoneDetailSpy).toHaveBeenCalledTimes(2);
    });

    act(() => {
      useSimStore.setState({ dataRevision: 1 });
    });

    await waitFor(() => {
      expect(fetchZoneDetailSpy).toHaveBeenCalledTimes(3);
    });
  });

  it('keeps rendered detail view and explorer filter state mounted during background refresh and supports manual Refresh', () => {
    useSimStore.setState({
      zoneDetail: makeHighBayDetail(),
      isLoadingZoneDetail: false,
    });

    renderZonePage('high-bay');
    expect(screen.getByTestId('zone-view-high-bay')).toBeInTheDocument();

    const searchInput = screen.getByTestId('lu-explorer-search') as HTMLInputElement;
    fireEvent.change(searchInput, { target: { value: 'PLT-HB-001' } });
    expect(searchInput.value).toBe('PLT-HB-001');

    act(() => {
      useSimStore.setState({ isLoadingZoneDetail: true });
    });

    expect(screen.getByTestId('zone-view-high-bay')).toBeInTheDocument();
    expect(screen.queryByTestId('zone-detail-skeleton')).not.toBeInTheDocument();
    expect(screen.getByTestId('zone-detail-refreshing')).toBeInTheDocument();
    expect((screen.getByTestId('lu-explorer-search') as HTMLInputElement).value).toBe('PLT-HB-001');

    const callsBefore = fetchZoneDetailSpy.mock.calls.length;
    fireEvent.click(screen.getByRole('button', { name: /refresh/i }));
    expect(fetchZoneDetailSpy).toHaveBeenCalledTimes(callsBefore + 1);
    expect(fetchZoneDetailSpy).toHaveBeenLastCalledWith('ZONE_1_HIGH_BAY', undefined);
  });
});
