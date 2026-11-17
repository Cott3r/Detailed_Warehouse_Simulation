import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent, within } from '@testing-library/react';
import {
  ZoneQueuePanel,
  inferOrderEntityType,
} from '../ZoneDetailShared';
import { ZoneSpecificViewRouter } from '../ZoneSpecificViews';
import type {
  QueuedLU,
  StationaryLUSummary,
  ZoneDetailResponse,
  ZoneQueueSummary,
  ZoneStationDetail,
} from '../../../types/warehouse';

function makeStationaryLU(
  overrides: Partial<StationaryLUSummary> = {}
): StationaryLUSummary {
  return {
    lu_id: 'lu-default-1',
    lu_barcode: 'PAL-0001',
    loading_aid_type: 'PALLET',
    is_full_pallet: true,
    is_homogeneous: true,
    is_robot_compatible: true,
    item_number: 'SKU-001',
    pkv_code: 'PKV-A',
    cubature_name: 'STANDARD_PALLET',
    quantity_cases: 40,
    quantity_layers: 4,
    current_load_volume_m3: 0.0,
    max_load_volume_m3: 1.5,
    allocated_order_number: null,
    enter_sim_time: 120,
    ...overrides,
  };
}

function makeStationDetail(
  overrides: Partial<ZoneStationDetail> = {}
): ZoneStationDetail {
  return {
    station_id: 'st-1',
    station_code: 'RS-ROBOT-01',
    station_type: 'REPACKING',
    operator_type: 'ROBOT',
    status: 'IDLE',
    is_busy: false,
    active_order_id: null,
    active_order_number: null,
    order_type: null,
    current_lu_id: null,
    current_lu_barcode: null,
    progress_completed: 0,
    progress_total: 1,
    progress_pct: 0,
    processing_time_per_unit_s: 10,
    staging_countdown_s: null,
    order_details: null,
    ...overrides,
  };
}

function makeQueuedLU(overrides: Partial<QueuedLU> = {}): QueuedLU {
  return {
    tpo_id: 'tpo-1',
    tpo_number: 'TPO-0001',
    related_order_number: 'RPO-100',
    loading_aid_type: 'PALLET',
    item_number: 'SKU-001',
    quantity_cases: 24,
    source_zone: 'ZONE_1_HIGH_BAY',
    target_zone: 'ZONE_2_REPACKING',
    priority: 1,
    release_time: 90,
    ...overrides,
  };
}

function makeQueueSummary(
  overrides: Partial<ZoneQueueSummary> = {}
): ZoneQueueSummary {
  return {
    corridor_id: 'CORRIDOR_A_FORWARD',
    direction: 'ZONE_1 -> ZONE_2',
    queued_count: 0,
    active_transit_count: 2,
    flow_rate_lus_per_min: 12.5,
    queued_lus: [],
    ...overrides,
  };
}

function makeZoneDetail(
  zoneId: ZoneDetailResponse['zone_id'],
  overrides: Partial<ZoneDetailResponse> = {}
): ZoneDetailResponse {
  const zoneNames: Record<string, string> = {
    ZONE_1_HIGH_BAY: 'High Bay Reserve',
    ZONE_2_REPACKING: 'Repacking Stations',
    ZONE_3_SCP_RESERVE: 'Picking Reserve',
    ZONE_4_PICKING: 'Picking Stations',
    ZONE_5_SHIPPING_BUFFER: 'Shipping Buffer',
  };

  return {
    profile_id: 'default_warehouse',
    state_id: 'state-uuid-1',
    sim_time: 365,
    sim_time_formatted: '00:06:05',
    zone_id: zoneId,
    zone_name: zoneNames[zoneId] ?? zoneId,
    metrics: {},
    sku_breakdown: [],
    stationary_lus: [],
    total_lus_count: 0,
    stations: [],
    inbound_queues: [],
    outbound_queues: [],
    extra: {},
    ...overrides,
  };
}

describe('ZoneDetailViews', () => {
  it('infers RPO vs PIO entity types from order number prefix', () => {
    expect(inferOrderEntityType('RPO-001')).toBe('RPO');
    expect(inferOrderEntityType('rpo-999')).toBe('RPO');
    expect(inferOrderEntityType('PIO-042')).toBe('PIO');
  });

  describe('Zone 1 (ZONE_1_HIGH_BAY)', () => {
    it('renders KPIs, SKU breakdown with ABC badges, pallets, SKU filtering, entity selection, and no 0% volume bar', () => {
      const onSelectEntity = vi.fn();
      const detail = makeZoneDetail('ZONE_1_HIGH_BAY', {
        metrics: {
          total_pallets: 2,
          full_pallets_count: 1,
          partial_pallets_count: 1,
          total_cases: 55,
        },
        sku_breakdown: [
          {
            item_id: 'item-1',
            item_number: 'SKU-001',
            item_name: 'Widget Alpha',
            abc_class: 'A',
            pallet_count: 1,
            full_pallet_count: 1,
            partial_pallet_count: 0,
            total_cases: 40,
          },
          {
            item_id: 'item-2',
            item_number: 'SKU-002',
            item_name: 'Widget Beta',
            abc_class: 'B',
            pallet_count: 1,
            full_pallet_count: 0,
            partial_pallet_count: 1,
            total_cases: 15,
          },
        ],
        stationary_lus: [
          makeStationaryLU({
            lu_id: 'lu-1',
            lu_barcode: 'PAL-1001',
            item_number: 'SKU-001',
            is_full_pallet: true,
            current_load_volume_m3: 0.0,
            allocated_order_number: 'PIO-001',
          }),
          makeStationaryLU({
            lu_id: 'lu-2',
            lu_barcode: 'PAL-1002',
            item_number: 'SKU-002',
            is_full_pallet: false,
            is_homogeneous: false,
            is_robot_compatible: false,
            quantity_cases: 15,
            quantity_layers: 2,
            current_load_volume_m3: 0.0,
            allocated_order_number: null,
          }),
        ],
        total_lus_count: 2,
      });

      render(
        <ZoneSpecificViewRouter detail={detail} onSelectEntity={onSelectEntity} />
      );

      expect(screen.getByTestId('zone-view-high-bay')).toBeInTheDocument();
      expect(screen.getByText('55')).toBeInTheDocument();
      expect(screen.getByTestId('sku-row-SKU-001')).toBeInTheDocument();
      expect(screen.getByTestId('sku-row-SKU-002')).toBeInTheDocument();
      expect(screen.getByText('Widget Alpha')).toBeInTheDocument();
      expect(screen.getByText('A')).toBeInTheDocument();
      expect(screen.getByText('B')).toBeInTheDocument();

      expect(screen.getByTestId('pallet-token-lu-1')).toBeInTheDocument();
      expect(screen.getByTestId('pallet-token-lu-2')).toBeInTheDocument();

      // Must NOT render a 0% cubature/volume bar from hardcoded current_load_volume_m3 = 0.0
      expect(screen.queryByRole('progressbar')).not.toBeInTheDocument();
      expect(screen.queryByText(/0%/)).not.toBeInTheDocument();

      // Click SKU row filters Pallet Explorer
      fireEvent.click(screen.getByTestId('sku-row-SKU-001'));
      expect(screen.getByTestId('pallet-token-lu-1')).toBeInTheDocument();
      expect(screen.queryByTestId('pallet-token-lu-2')).not.toBeInTheDocument();
      expect(screen.getByTestId('lu-explorer-sku-filter')).toBeInTheDocument();

      // Clearing SKU filter restores all pallets
      fireEvent.click(screen.getByTestId('lu-explorer-sku-filter'));
      expect(screen.getByTestId('pallet-token-lu-2')).toBeInTheDocument();

      // Entity clicks
      fireEvent.click(screen.getByTestId('pallet-token-lu-1'));
      expect(onSelectEntity).toHaveBeenCalledWith('lu-1', 'LU');

      fireEvent.click(screen.getByTestId('lu-order-lu-1'));
      expect(onSelectEntity).toHaveBeenCalledWith('PIO-001', 'PIO');
    });

    it('paginates large uncapped pallet inventories at 50 per page with Show All toggle', () => {
      const manyPallets = Array.from({ length: 55 }, (_, i) =>
        makeStationaryLU({
          lu_id: `lu-many-${i}`,
          lu_barcode: `PAL-${String(i + 1).padStart(4, '0')}`,
        })
      );
      const detail = makeZoneDetail('ZONE_1_HIGH_BAY', {
        stationary_lus: manyPallets,
        total_lus_count: 55,
      });

      render(<ZoneSpecificViewRouter detail={detail} onSelectEntity={vi.fn()} />);

      expect(screen.getByText('Showing 1–50 of 55')).toBeInTheDocument();
      expect(screen.getByTestId('pallet-token-lu-many-0')).toBeInTheDocument();
      expect(screen.queryByTestId('pallet-token-lu-many-54')).not.toBeInTheDocument();

      fireEvent.click(screen.getByRole('button', { name: /Next/i }));
      expect(screen.getByText('Showing 51–55 of 55')).toBeInTheDocument();
      expect(screen.getByTestId('pallet-token-lu-many-54')).toBeInTheDocument();

      fireEvent.click(screen.getByRole('button', { name: /Show All/i }));
      expect(screen.getByText('Showing 1–55 of 55')).toBeInTheDocument();
      expect(screen.getByTestId('pallet-token-lu-many-0')).toBeInTheDocument();
      expect(screen.getByTestId('pallet-token-lu-many-54')).toBeInTheDocument();
    });
  });

  describe('Zone 2 (ZONE_2_REPACKING)', () => {
    it('renders robot/worker stations, active RPO details, replay busyness via status, and entity callbacks', () => {
      const onSelectEntity = vi.fn();
      const detail = makeZoneDetail('ZONE_2_REPACKING', {
        metrics: {
          total_stations: 2,
          // Deliberately stale live DB counts (0 busy / 2 idle) to verify replay status wins
          busy_stations: 0,
          idle_stations: 2,
          robot_stations: 1,
          worker_stations: 1,
        },
        stations: [
          makeStationDetail({
            station_id: 'st-r1',
            station_code: 'RS-ROBOT-01',
            station_type: 'REPACKING',
            operator_type: 'ROBOT',
            status: 'REPACKING',
            is_busy: false, // Replay caveat: is_busy is false while snapshot status is REPACKING
            active_order_id: 'rpo-1',
            active_order_number: 'RPO-001',
            order_type: 'RPO',
            current_lu_id: 'lu-src-1',
            current_lu_barcode: 'PAL-SRC-01',
            progress_completed: 2,
            progress_total: 4,
            progress_pct: 50,
            processing_time_per_unit_s: 12,
            order_details: {
              rpo_number: 'RPO-001',
              layers_completed: 2,
              layers_to_repack: 4,
              cases_yielded: 20,
              cases_to_yield: 40,
            },
          }),
          makeStationDetail({
            station_id: 'st-w1',
            station_code: 'RS-WORKER-01',
            station_type: 'REPACKING',
            operator_type: 'WORKER',
            status: 'IDLE',
            is_busy: false,
            active_order_id: null,
          }),
        ],
        stationary_lus: [
          makeStationaryLU({
            lu_id: 'lu-src-1',
            lu_barcode: 'PAL-SRC-01',
            loading_aid_type: 'PALLET',
          }),
          makeStationaryLU({
            lu_id: 'lu-stg-1',
            lu_barcode: 'TRAY-STG-01',
            loading_aid_type: 'TRAY',
            is_full_pallet: false,
          }),
        ],
        total_lus_count: 2,
      });

      render(
        <ZoneSpecificViewRouter detail={detail} onSelectEntity={onSelectEntity} />
      );

      expect(screen.getByTestId('zone-view-repacking')).toBeInTheDocument();
      expect(screen.getByTestId('operator-badge-robot')).toBeInTheDocument();
      expect(screen.getByTestId('operator-badge-worker')).toBeInTheDocument();
      expect(screen.getByText('12s/unit')).toBeInTheDocument();
      expect(screen.getByText('2 / 4')).toBeInTheDocument();
      expect(screen.getByText('20 / 40')).toBeInTheDocument();
      expect(screen.getByTestId('pallet-token-lu-src-1')).toBeInTheDocument();
      expect(screen.getByTestId('tray-token-lu-stg-1')).toBeInTheDocument();

      // Verify replay busyness uses station.status !== 'IDLE' even when is_busy === false
      expect(screen.getByTestId('station-filter-ACTIVE')).toHaveTextContent(
        'ACTIVE (1)'
      );
      fireEvent.click(screen.getByTestId('station-filter-ACTIVE'));
      expect(screen.getByTestId('detail-station-RS-ROBOT-01')).toBeInTheDocument();
      expect(
        screen.queryByTestId('detail-station-RS-WORKER-01')
      ).not.toBeInTheDocument();

      // Entity clicks on station, RPO order, and LU
      fireEvent.click(screen.getByTestId('station-link-RS-ROBOT-01'));
      expect(onSelectEntity).toHaveBeenCalledWith('st-r1', 'STATION');

      fireEvent.click(screen.getByTestId('station-order-link-RS-ROBOT-01'));
      expect(onSelectEntity).toHaveBeenCalledWith('rpo-1', 'RPO');

      fireEvent.click(screen.getByTestId('station-lu-link-RS-ROBOT-01'));
      expect(onSelectEntity).toHaveBeenCalledWith('lu-src-1', 'LU');
    });
  });

  describe('Zone 3 (ZONE_3_SCP_RESERVE)', () => {
    it.each(['EMERALD', 'AMBER', 'CRIMSON'] as const)(
      'renders %s health badge, capacity, metrics.sku_tray_counts, tray filtering, and tray clicks',
      (healthLevel) => {
        const onSelectEntity = vi.fn();
        const detail = makeZoneDetail('ZONE_3_SCP_RESERVE', {
          sku_breakdown: [], // Backend leaves sku_breakdown empty for Zone 3
          metrics: {
            current_trays: 45,
            inbound_reserved_trays: 5,
            max_trays: 100,
            utilization_pct: 45.0,
            hours_of_supply: 3.2,
            target_hours_of_supply: 4.0,
            health_level: healthLevel,
            sku_tray_counts: {
              'SKU-A': 30,
              'SKU-B': 15,
            },
          },
          stationary_lus: [
            makeStationaryLU({
              lu_id: 'tray-1',
              lu_barcode: 'TRAY-001',
              loading_aid_type: 'TRAY',
              is_full_pallet: false,
              item_number: 'SKU-A',
              quantity_cases: 10,
              quantity_layers: 0,
            }),
            makeStationaryLU({
              lu_id: 'tray-2',
              lu_barcode: 'TRAY-002',
              loading_aid_type: 'TRAY',
              is_full_pallet: false,
              item_number: 'SKU-B',
              quantity_cases: 8,
              quantity_layers: 0,
            }),
          ],
          total_lus_count: 2,
        });

        render(
          <ZoneSpecificViewRouter detail={detail} onSelectEntity={onSelectEntity} />
        );

        expect(
          screen.getByTestId(`reserve-health-badge-${healthLevel}`)
        ).toHaveTextContent(healthLevel);
        expect(screen.getByText('45 / 100')).toBeInTheDocument();
        expect(screen.getByText('Inbound Reserved: 5')).toBeInTheDocument();
        expect(screen.getByTestId('sku-tray-row-SKU-A')).toBeInTheDocument();
        expect(screen.getByTestId('sku-tray-row-SKU-B')).toBeInTheDocument();
        expect(screen.getByTestId('tray-token-tray-1')).toBeInTheDocument();
        expect(screen.getByTestId('tray-token-tray-2')).toBeInTheDocument();

        // Filter trays by clicking SKU row
        fireEvent.click(screen.getByTestId('sku-tray-row-SKU-A'));
        expect(screen.getByTestId('tray-token-tray-1')).toBeInTheDocument();
        expect(screen.queryByTestId('tray-token-tray-2')).not.toBeInTheDocument();

        fireEvent.click(screen.getByTestId('lu-explorer-sku-filter'));
        expect(screen.getByTestId('tray-token-tray-2')).toBeInTheDocument();

        fireEvent.click(screen.getByTestId('tray-token-tray-1'));
        expect(onSelectEntity).toHaveBeenCalledWith('tray-1', 'LU');
      }
    );

    it('guards max_trays === 0 without producing NaN', () => {
      const detail = makeZoneDetail('ZONE_3_SCP_RESERVE', {
        metrics: {
          current_trays: 0,
          inbound_reserved_trays: 0,
          max_trays: 0,
          hours_of_supply: 0,
          target_hours_of_supply: 4,
          health_level: 'CRIMSON',
          sku_tray_counts: {},
        },
      });

      const { container } = render(
        <ZoneSpecificViewRouter detail={detail} onSelectEntity={vi.fn()} />
      );

      expect(screen.getByText('0 / 0')).toBeInTheDocument();
      expect(screen.getByText('0.0%')).toBeInTheDocument();
      expect(container.textContent).not.toContain('NaN');
    });
  });

  describe('Zone 4 (ZONE_4_PICKING)', () => {
    it('renders picking stations, customer_number, overdue staging countdown, guards null active_order_id, and emits entity callbacks', () => {
      const onSelectEntity = vi.fn();
      const detail = makeZoneDetail('ZONE_4_PICKING', {
        metrics: {
          total_stations: 2,
          busy_stations: 0,
          idle_stations: 2,
          robot_stations: 1,
          worker_stations: 1,
        },
        stations: [
          makeStationDetail({
            station_id: 'st-p1',
            station_code: 'PS-ROBOT-01',
            station_type: 'PICKING',
            operator_type: 'ROBOT',
            status: 'PICKING',
            is_busy: false,
            active_order_id: 'pio-1',
            active_order_number: 'PIO-100',
            order_type: 'PIO',
            current_lu_id: 'lu-pick-1',
            current_lu_barcode: 'PAL-OUT-01',
            progress_completed: 6,
            progress_total: 10,
            progress_pct: 60,
            staging_countdown_s: -65,
            order_details: {
              pio_number: 'PIO-100',
              customer_number: 'CUST-42',
              cases_picked: 6,
              cases_required: 10,
            },
          }),
          makeStationDetail({
            station_id: 'st-p2',
            station_code: 'PS-WORKER-01',
            station_type: 'PICKING',
            operator_type: 'WORKER',
            status: 'IDLE',
            is_busy: false,
            active_order_id: null,
            progress_completed: 0,
            progress_total: 1,
            progress_pct: 0,
          }),
        ],
      });

      render(
        <ZoneSpecificViewRouter detail={detail} onSelectEntity={onSelectEntity} />
      );

      expect(screen.getByTestId('zone-view-picking')).toBeInTheDocument();
      expect(screen.getByText('CUST-42')).toBeInTheDocument();

      // Negative overdue staging countdown (-65s => -01:05)
      expect(
        within(screen.getByTestId('picking-earliest-staging-due')).getByText(
          '-01:05'
        )
      ).toBeInTheDocument();
      expect(
        within(screen.getByTestId('station-countdown-PS-ROBOT-01')).getByText(
          '-01:05'
        )
      ).toBeInTheDocument();

      // Idle station hides active progress bar when active_order_id is null
      const idleStationCard = screen.getByTestId('detail-station-PS-WORKER-01');
      expect(
        within(idleStationCard).getByTestId('station-idle-PS-WORKER-01')
      ).toBeInTheDocument();
      expect(within(idleStationCard).queryByRole('progressbar')).not.toBeInTheDocument();
      expect(within(idleStationCard).queryByText('0 / 1')).not.toBeInTheDocument();

      // Entity callbacks
      fireEvent.click(screen.getByTestId('station-link-PS-ROBOT-01'));
      expect(onSelectEntity).toHaveBeenCalledWith('st-p1', 'STATION');

      fireEvent.click(screen.getByTestId('station-order-link-PS-ROBOT-01'));
      expect(onSelectEntity).toHaveBeenCalledWith('pio-1', 'PIO');

      fireEvent.click(screen.getByTestId('station-lu-link-PS-ROBOT-01'));
      expect(onSelectEntity).toHaveBeenCalledWith('lu-pick-1', 'LU');
    });

    it('renders cleanly when order_details.customer_number is null (real PickingOrder payload)', () => {
      const onSelectEntity = vi.fn();
      const detail = makeZoneDetail('ZONE_4_PICKING', {
        metrics: {
          total_stations: 1,
          busy_stations: 1,
          idle_stations: 0,
          robot_stations: 1,
          worker_stations: 0,
        },
        stations: [
          makeStationDetail({
            station_id: 'st-p-real',
            station_code: 'PS-ROBOT-01',
            station_type: 'PICKING',
            operator_type: 'ROBOT',
            status: 'PICKING',
            is_busy: true,
            active_order_id: 'pio-real-1',
            active_order_number: 'PIO-000001',
            order_type: 'PIO',
            progress_completed: 4,
            progress_total: 12,
            progress_pct: 33.33,
            order_details: {
              order_id: 'pio-real-1',
              pio_number: 'PIO-000001',
              customer_number: null,
              status: 'IN_PROGRESS',
              cases_picked: 4,
              cases_required: 12,
            },
          }),
        ],
      });

      render(
        <ZoneSpecificViewRouter detail={detail} onSelectEntity={onSelectEntity} />
      );

      expect(screen.getByTestId('zone-view-picking')).toBeInTheDocument();
      expect(screen.queryByText(/Customer:/i)).not.toBeInTheDocument();
      expect(screen.getByText('4 / 12')).toBeInTheDocument();

      const pioLink = screen.getByTestId('station-order-link-PS-ROBOT-01');
      expect(pioLink).toHaveTextContent('PIO-000001');
      fireEvent.click(pioLink);
      expect(onSelectEntity).toHaveBeenCalledWith('pio-real-1', 'PIO');
    });
  });

  describe('Zone 5 (ZONE_5_SHIPPING_BUFFER)', () => {
    it('renders completed pallets, shipped cases, clickable outbound pallets & PIO orders', () => {
      const onSelectEntity = vi.fn();
      const detail = makeZoneDetail('ZONE_5_SHIPPING_BUFFER', {
        metrics: {
          completed_pallets_count: 3,
          total_cases_shipped: 120,
          on_time_pct: 90.0,
          on_time_count: 9,
          late_count: 1,
          completed_orders_count: 10,
        },
        stationary_lus: [
          makeStationaryLU({
            lu_id: 'lu-ship-1',
            lu_barcode: 'PAL-SHIP-01',
            allocated_order_number: 'PIO-900',
            quantity_cases: 40,
          }),
        ],
        total_lus_count: 1,
      });

      render(
        <ZoneSpecificViewRouter detail={detail} onSelectEntity={onSelectEntity} />
      );

      expect(screen.getByTestId('zone-view-shipping-buffer')).toBeInTheDocument();
      expect(screen.getByText('120')).toBeInTheDocument();
      expect(screen.getByText('90.0%')).toBeInTheDocument();
      expect(screen.getByText('9 / 10 on time · 1 late')).toBeInTheDocument();

      fireEvent.click(screen.getByTestId('pallet-token-lu-ship-1'));
      expect(onSelectEntity).toHaveBeenCalledWith('lu-ship-1', 'LU');

      fireEvent.click(screen.getByTestId('lu-order-lu-ship-1'));
      expect(onSelectEntity).toHaveBeenCalledWith('PIO-900', 'PIO');
    });

    it('renders "0 / 0" explicitly when completed_orders_count === 0', () => {
      const detail = makeZoneDetail('ZONE_5_SHIPPING_BUFFER', {
        metrics: {
          completed_pallets_count: 0,
          total_cases_shipped: 0,
          on_time_pct: 100.0,
          on_time_count: 0,
          late_count: 0,
          completed_orders_count: 0,
        },
      });

      render(<ZoneSpecificViewRouter detail={detail} onSelectEntity={vi.fn()} />);

      expect(screen.getByTestId('shipping-sla-tile')).toHaveTextContent(
        '0 / 0 orders (No orders shipped yet)'
      );
    });
  });

  describe('ZoneQueuePanel', () => {
    it('renders inbound/outbound queues, clickable TPO & RPO/PIO links, and high-speed fallback notice', () => {
      const onSelectEntity = vi.fn();
      const inboundQueues: ZoneQueueSummary[] = [
        makeQueueSummary({
          corridor_id: 'CORRIDOR_A_FORWARD',
          direction: 'ZONE_1 -> ZONE_2',
          queued_count: 2,
          active_transit_count: 3,
          flow_rate_lus_per_min: 14.2,
          queued_lus: [
            makeQueuedLU({
              tpo_id: 'tpo-rpo',
              tpo_number: 'TPO-101',
              related_order_number: 'RPO-111',
            }),
            makeQueuedLU({
              tpo_id: 'tpo-pio',
              tpo_number: 'TPO-102',
              loading_aid_type: 'TRAY',
              related_order_number: 'PIO-222',
            }),
          ],
        }),
      ];
      const outboundQueues: ZoneQueueSummary[] = [
        makeQueueSummary({
          corridor_id: 'CORRIDOR_B',
          direction: 'ZONE_2 -> ZONE_3',
          queued_count: 18,
          active_transit_count: 4,
          flow_rate_lus_per_min: 125.0,
          queued_lus: [],
        }),
      ];

      render(
        <ZoneQueuePanel
          inboundQueues={inboundQueues}
          outboundQueues={outboundQueues}
          onSelectEntity={onSelectEntity}
        />
      );

      expect(screen.getByText('CORRIDOR_A_FORWARD')).toBeInTheDocument();
      expect(screen.getByText('14.2')).toBeInTheDocument();
      expect(screen.getByText('CORRIDOR_B')).toBeInTheDocument();

      // High-speed mode indicator when queued_count > 0 && queued_lus.length === 0
      expect(
        screen.getByTestId('queue-high-speed-CORRIDOR_B')
      ).toHaveTextContent('Queued items aggregated in high-speed mode');

      // TPO & Order callbacks
      fireEvent.click(screen.getByTestId('queued-tpo-tpo-rpo'));
      expect(onSelectEntity).toHaveBeenCalledWith('tpo-rpo', 'TPO');

      fireEvent.click(screen.getByRole('button', { name: 'RPO-111' }));
      expect(onSelectEntity).toHaveBeenCalledWith('RPO-111', 'RPO');

      fireEvent.click(screen.getByRole('button', { name: 'PIO-222' }));
      expect(onSelectEntity).toHaveBeenCalledWith('PIO-222', 'PIO');
    });
  });
});
