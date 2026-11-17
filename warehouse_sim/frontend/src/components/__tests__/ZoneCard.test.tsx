import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent, within } from '@testing-library/react';
import {
  ZoneCard,
  OperatorBadge,
  StatusPill,
  PalletMiniToken,
  TrayMiniToken,
  formatCountdown,
  getSkuDotColor,
} from '../ZoneCard';
import {
  HighBayZoneState,
  SCPReserveZoneState,
  ShippingBufferZoneState,
  StationCardState,
} from '../../types/warehouse';

const mockHighBayData: HighBayZoneState = {
  zone_id: 'ZONE_1_HIGH_BAY',
  total_pallets: 120,
  full_pallets_count: 100,
  partial_pallets_count: 20,
  total_cases: 4800,
  sku_breakdown: [
    {
      item_id: 'item-1',
      item_number: 'SKU-001',
      item_name: 'Widget A',
      abc_class: 'A',
      pallet_count: 50,
      full_pallet_count: 45,
      partial_pallet_count: 5,
      total_cases: 2000,
    },
    {
      item_id: 'item-2',
      item_number: 'SKU-002',
      item_name: 'Widget B',
      abc_class: 'B',
      pallet_count: 40,
      full_pallet_count: 35,
      partial_pallet_count: 5,
      total_cases: 1600,
    },
    {
      item_id: 'item-3',
      item_number: 'SKU-003',
      item_name: 'Widget C',
      abc_class: 'C',
      pallet_count: 30,
      full_pallet_count: 20,
      partial_pallet_count: 10,
      total_cases: 1200,
    },
  ],
  sample_lus: [
    {
      lu_id: 'lu-pallet-1',
      lu_barcode: 'PAL-001',
      loading_aid_type: 'PALLET',
      is_full_pallet: true,
      is_homogeneous: true,
      is_robot_compatible: true,
      item_number: 'SKU-001',
      pkv_code: 'PKV-A',
      cubature_name: 'STANDARD',
      quantity_cases: 40,
      quantity_layers: 4,
      current_load_volume_m3: 1.2,
      max_load_volume_m3: 1.5,
      enter_sim_time: 100,
    },
    {
      lu_id: 'lu-pallet-2',
      lu_barcode: 'PAL-002',
      loading_aid_type: 'PALLET',
      is_full_pallet: false,
      is_homogeneous: false,
      is_robot_compatible: false,
      item_number: 'SKU-002',
      pkv_code: 'PKV-B',
      cubature_name: 'STANDARD',
      quantity_cases: 15,
      quantity_layers: 2,
      current_load_volume_m3: 0.6,
      max_load_volume_m3: 1.5,
      enter_sim_time: 120,
    },
  ],
};

const mockRepackStations: StationCardState[] = [
  {
    station_id: 'st-robot-1',
    station_code: 'RS-ROBOT-01',
    station_type: 'REPACKING',
    operator_type: 'ROBOT',
    status: 'REPACKING',
    active_order_id: 'rpo-1',
    active_order_number: 'RPO-1001',
    current_lu_id: 'lu-repack-1',
    current_lu_barcode: 'PAL-101',
    progress_completed: 3,
    progress_total: 4,
    progress_pct: 75.0,
  },
  {
    station_id: 'st-worker-1',
    station_code: 'RS-WORKER-01',
    station_type: 'REPACKING',
    operator_type: 'WORKER',
    status: 'WAITING_FOR_LU',
    active_order_id: null,
    active_order_number: null,
    current_lu_id: null,
    current_lu_barcode: null,
    progress_completed: 0,
    progress_total: 4,
    progress_pct: 0,
  },
];

const createScpReserveData = (
  health: 'EMERALD' | 'AMBER' | 'CRIMSON'
): SCPReserveZoneState => ({
  zone_id: 'ZONE_3_SCP_RESERVE',
  current_trays: 850,
  inbound_reserved_trays: 50,
  max_trays: 1000,
  utilization_pct: 85.0,
  hours_of_supply: 2.4,
  target_hours_of_supply: 2.0,
  health_level: health,
  sku_tray_counts: { 'SKU-001': 500, 'SKU-002': 350 },
  sample_trays: [
    {
      lu_id: 'tray-1',
      lu_barcode: 'TRY-001',
      loading_aid_type: 'TRAY',
      is_full_pallet: true,
      is_homogeneous: true,
      is_robot_compatible: true,
      item_number: 'SKU-001',
      pkv_code: 'PKV-A',
      cubature_name: 'TRAY-STD',
      quantity_cases: 1,
      quantity_layers: 1,
      current_load_volume_m3: 0.05,
      max_load_volume_m3: 0.06,
      enter_sim_time: 200,
    },
  ],
});

const mockPickingStations: StationCardState[] = [
  {
    station_id: 'ps-1',
    station_code: 'PS-PICK-01',
    station_type: 'PICKING',
    operator_type: 'WORKER',
    status: 'PICKING',
    active_order_id: 'pio-1',
    active_order_number: 'PIO-5001',
    current_lu_id: 'tray-pick-1',
    current_lu_barcode: 'TRY-501',
    progress_completed: 18,
    progress_total: 20,
    progress_pct: 90.0,
    staging_countdown_s: 45,
  },
  {
    station_id: 'ps-2',
    station_code: 'PS-PICK-02',
    station_type: 'PICKING',
    operator_type: 'ROBOT',
    status: 'IDLE',
    active_order_id: null,
    active_order_number: null,
    current_lu_id: null,
    current_lu_barcode: null,
    progress_completed: 0,
    progress_total: 10,
    progress_pct: 0,
    staging_countdown_s: 180,
  },
];

const mockShippingBufferData: ShippingBufferZoneState = {
  zone_id: 'ZONE_5_SHIPPING_BUFFER',
  completed_pallets_count: 42,
  total_cases_shipped: 12500,
  on_time_pct: 98.5,
  outbound_pallets: [
    {
      lu_id: 'out-pal-1',
      lu_barcode: 'PAL-OUT-01',
      loading_aid_type: 'PALLET',
      is_full_pallet: true,
      is_homogeneous: false,
      is_robot_compatible: true,
      item_number: 'MULTI',
      pkv_code: 'PKV-OUT',
      cubature_name: 'STANDARD',
      quantity_cases: 48,
      quantity_layers: 4,
      current_load_volume_m3: 1.4,
      max_load_volume_m3: 1.5,
      enter_sim_time: 300,
    },
  ],
};

describe('ZoneCard Component', () => {
  describe('Zone 1: High Bay Reserve', () => {
    it('renders concise operational summary without individual SKU rows or pallet tokens', () => {
      const onNavigate = vi.fn();
      render(
        <ZoneCard
          zoneType="HIGH_BAY"
          data={mockHighBayData}
          onNavigate={onNavigate}
        />
      );

      expect(screen.getByTestId('zone-1-high-bay')).toBeInTheDocument();
      expect(screen.getByText('ZONE 1')).toBeInTheDocument();
      expect(screen.getByText('HIGH BAY RESERVE')).toBeInTheDocument();
      expect(screen.getByText('120 Pallets')).toBeInTheDocument();
      expect(screen.getByText('4,800 Cases')).toBeInTheDocument();

      expect(screen.getByText('Full Pallets')).toBeInTheDocument();
      expect(screen.getByText('100')).toBeInTheDocument();
      expect(screen.getByText('Partial Pallets')).toBeInTheDocument();
      expect(screen.getByText('20')).toBeInTheDocument();

      expect(screen.getByText('Active SKUs')).toBeInTheDocument();
      expect(screen.getByTestId('high-bay-active-sku-count')).toHaveTextContent('3');
      expect(screen.getByText('Ready for Retrieval')).toBeInTheDocument();
      expect(screen.getByText('View Details →')).toBeInTheDocument();

      // Individual SKU breakdown rows & pallet tokens must NOT render on overview
      expect(screen.queryByTestId('sku-abc-SKU-001')).not.toBeInTheDocument();
      expect(screen.queryByText('SKU-001')).not.toBeInTheDocument();
      expect(screen.queryByText('50p')).not.toBeInTheDocument();
      expect(screen.queryByTestId('pallet-token-lu-pallet-1')).not.toBeInTheDocument();
      expect(screen.queryByTestId('pallet-token-lu-pallet-2')).not.toBeInTheDocument();

      const card = screen.getByTestId('zone-card-high-bay');
      fireEvent.click(card);
      expect(onNavigate).toHaveBeenCalledWith('/zones/high-bay');

      fireEvent.keyDown(card, { key: 'Enter' });
      expect(onNavigate).toHaveBeenCalledTimes(2);
    });

    it('renders Empty Reserve operational status when total_pallets is 0', () => {
      render(
        <ZoneCard
          zoneType="ZONE_1_HIGH_BAY"
          data={{
            ...mockHighBayData,
            total_pallets: 0,
            full_pallets_count: 0,
            partial_pallets_count: 0,
            total_cases: 0,
            sku_breakdown: [],
            sample_lus: [],
          }}
        />
      );

      expect(screen.getByText('Empty Reserve')).toBeInTheDocument();
      expect(screen.getByTestId('high-bay-active-sku-count')).toHaveTextContent('0');
    });
  });

  describe('Zone 2: Repacking Stations', () => {
    it('renders aggregate fleet mix, status counts, active RPO count, and average progress without station cards', () => {
      const onNavigate = vi.fn();
      render(
        <ZoneCard
          zoneType="REPACKING"
          data={mockRepackStations}
          onNavigate={onNavigate}
        />
      );

      expect(screen.getByTestId('zone-2-repacking')).toBeInTheDocument();
      expect(screen.getByText('ZONE 2')).toBeInTheDocument();
      expect(screen.getByText('REPACKING STATIONS')).toBeInTheDocument();
      expect(screen.getByText('2 Stations')).toBeInTheDocument();
      expect(screen.getByText('1 Robots · 1 Workers')).toBeInTheDocument();
      expect(screen.getByText('1 Active RPOs')).toBeInTheDocument();

      // Status breakdown counts
      const activeCell = screen.getByText('Active').closest('div')!;
      expect(within(activeCell).getByText('1')).toBeInTheDocument();
      const waitingCell = screen.getByText('Waiting').closest('div')!;
      expect(within(waitingCell).getByText('1')).toBeInTheDocument();
      const blockedCell = screen.getByText('Blocked').closest('div')!;
      expect(within(blockedCell).getByText('0')).toBeInTheDocument();
      const idleCell = screen.getByText('Idle').closest('div')!;
      expect(within(idleCell).getByText('0')).toBeInTheDocument();

      // Aggregate average layer progress ((75 + 0) / 2 = 37.5 -> 38%)
      expect(screen.getByText('Avg Layer Progress')).toBeInTheDocument();
      expect(screen.getByText('38%')).toBeInTheDocument();
      expect(screen.getByText('View Details →')).toBeInTheDocument();

      // Individual stations, badges, pills, orders, and pallets must NOT render
      expect(screen.queryByTestId('repack-station-RS-ROBOT-01')).not.toBeInTheDocument();
      expect(screen.queryByTestId('repack-station-RS-WORKER-01')).not.toBeInTheDocument();
      expect(screen.queryByText('RS-ROBOT-01')).not.toBeInTheDocument();
      expect(screen.queryByText('RS-WORKER-01')).not.toBeInTheDocument();
      expect(screen.queryByTestId('operator-badge-robot')).not.toBeInTheDocument();
      expect(screen.queryByTestId('operator-badge-worker')).not.toBeInTheDocument();
      expect(screen.queryByTestId('status-pill-REPACKING')).not.toBeInTheDocument();
      expect(screen.queryByTestId('status-pill-WAITING_FOR_LU')).not.toBeInTheDocument();
      expect(screen.queryByText('RPO-1001')).not.toBeInTheDocument();
      expect(screen.queryByText('PAL-101')).not.toBeInTheDocument();

      fireEvent.click(screen.getByTestId('zone-card-repacking'));
      expect(onNavigate).toHaveBeenCalledWith('/zones/repacking');
    });

    it('aggregates blocked status counts cleanly when stations are blocked by reserve capacity', () => {
      const blockedStations: StationCardState[] = [
        {
          station_id: 'st-blocked-1',
          station_code: 'RS-ROBOT-99',
          station_type: 'REPACKING',
          operator_type: 'ROBOT',
          status: 'BLOCKED_BY_RESERVE_CAPACITY',
          active_order_id: 'rpo-99',
          active_order_number: 'RPO-9999',
          current_lu_id: 'lu-blocked-1',
          current_lu_barcode: 'PAL-999',
          progress_completed: 4,
          progress_total: 4,
          progress_pct: 100.0,
        },
      ];

      render(<ZoneCard zoneType="REPACKING" data={blockedStations} />);

      expect(screen.getByText('1 Stations')).toBeInTheDocument();
      expect(screen.getByText('1 Robots · 0 Workers')).toBeInTheDocument();
      expect(screen.getByText('1 Active RPOs')).toBeInTheDocument();
      const blockedCell = screen.getByText('Blocked').closest('div')!;
      expect(within(blockedCell).getByText('1')).toBeInTheDocument();
      expect(screen.getByText('100%')).toBeInTheDocument();

      expect(screen.queryByText('RS-ROBOT-99')).not.toBeInTheDocument();
      expect(screen.queryByText('RPO-9999')).not.toBeInTheDocument();
      expect(screen.queryByTestId('status-pill-BLOCKED_BY_RESERVE_CAPACITY')).not.toBeInTheDocument();
    });
  });

  describe('Zone 3: SCP Reserve', () => {
    it('applies border-emerald-500 for EMERALD health', () => {
      const { container } = render(
        <ZoneCard
          zoneType="SCP_RESERVE"
          data={createScpReserveData('EMERALD')}
        />
      );
      const zoneEl = container.querySelector('[data-testid="zone-3-scp-reserve"]');
      expect(zoneEl?.className).toContain('border-emerald-500');
      expect(screen.getByTestId('health-badge-EMERALD')).toBeInTheDocument();
    });

    it('applies border-amber-500 for AMBER health', () => {
      const { container } = render(
        <ZoneCard zoneType="SCP_RESERVE" data={createScpReserveData('AMBER')} />
      );
      const zoneEl = container.querySelector('[data-testid="zone-3-scp-reserve"]');
      expect(zoneEl?.className).toContain('border-amber-500');
      expect(screen.getByTestId('health-badge-AMBER')).toBeInTheDocument();
    });

    it('applies border-red-500 and pulse animation for CRIMSON health', () => {
      const { container } = render(
        <ZoneCard
          zoneType="SCP_RESERVE"
          data={createScpReserveData('CRIMSON')}
        />
      );
      const zoneEl = container.querySelector('[data-testid="zone-3-scp-reserve"]');
      expect(zoneEl?.className).toContain('border-red-500');
      expect(zoneEl?.className).toContain('animate-pulse');
      expect(screen.getByTestId('health-badge-CRIMSON')).toBeInTheDocument();
    });

    it('renders capacity gauge, hours of supply, stocked SKU count, and navigates without tray tokens', () => {
      const onNavigate = vi.fn();
      render(
        <ZoneCard
          zoneType="SCP_RESERVE"
          data={createScpReserveData('EMERALD')}
          onNavigate={onNavigate}
        />
      );

      expect(screen.getByText('ZONE 3')).toBeInTheDocument();
      expect(screen.getByText('SCP RESERVE')).toBeInTheDocument();
      expect(screen.getByText('850 / 1000')).toBeInTheDocument();
      expect(screen.getByText('85.0% Utilized')).toBeInTheDocument();
      expect(screen.getByText('Inbound Res: 50')).toBeInTheDocument();
      expect(screen.getByText('2.4h')).toBeInTheDocument();
      expect(screen.getByText('2.0h')).toBeInTheDocument();
      expect(screen.getByText('Stocked SKUs')).toBeInTheDocument();
      expect(screen.getByTestId('scp-stocked-sku-count')).toHaveTextContent('2');
      expect(screen.getByText('View Details →')).toBeInTheDocument();

      // Sample trays & individual SKU keys must NOT render
      expect(screen.queryByTestId('tray-token-tray-1')).not.toBeInTheDocument();
      expect(screen.queryByText('TRY-001')).not.toBeInTheDocument();
      expect(screen.queryByText('SKU-001')).not.toBeInTheDocument();
      expect(screen.queryByText('SKU-002')).not.toBeInTheDocument();

      fireEvent.click(screen.getByTestId('zone-card-picking-reserve'));
      expect(onNavigate).toHaveBeenCalledWith('/zones/picking-reserve');
    });
  });

  describe('Zone 4: Picking Stations', () => {
    it('renders aggregate fleet mix, status counts, case progress, and earliest staging countdown without station cards', () => {
      const onNavigate = vi.fn();
      render(
        <ZoneCard
          zoneType="PICKING"
          data={mockPickingStations}
          onNavigate={onNavigate}
        />
      );

      expect(screen.getByTestId('zone-4-picking')).toBeInTheDocument();
      expect(screen.getByText('ZONE 4')).toBeInTheDocument();
      expect(screen.getByText('PICKING STATIONS')).toBeInTheDocument();
      expect(screen.getByText('2 Stations')).toBeInTheDocument();
      expect(screen.getByText('1 Robots · 1 Workers')).toBeInTheDocument();
      expect(screen.getByText('1 Active PIOs')).toBeInTheDocument();

      const pickingCell = screen.getByText('Picking').closest('div')!;
      expect(within(pickingCell).getByText('1')).toBeInTheDocument();
      const idleCell = screen.getByText('Idle').closest('div')!;
      expect(within(idleCell).getByText('1')).toBeInTheDocument();

      expect(screen.getByText('Cases: 18/30')).toBeInTheDocument();
      expect(screen.getByText('60%')).toBeInTheDocument();

      const countdown = screen.getByTestId('picking-next-staging-countdown');
      expect(countdown).toHaveTextContent('00:45');
      expect(countdown.className).toContain('text-red-400');
      expect(countdown.className).toContain('animate-pulse');
      expect(screen.getByText('View Details →')).toBeInTheDocument();

      // Individual station cards, codes, badges, PIO orders, and per-station countdowns must NOT render
      expect(screen.queryByTestId('pick-station-PS-PICK-01')).not.toBeInTheDocument();
      expect(screen.queryByTestId('pick-station-PS-PICK-02')).not.toBeInTheDocument();
      expect(screen.queryByText('PS-PICK-01')).not.toBeInTheDocument();
      expect(screen.queryByText('PS-PICK-02')).not.toBeInTheDocument();
      expect(screen.queryByTestId('operator-badge-robot')).not.toBeInTheDocument();
      expect(screen.queryByTestId('operator-badge-worker')).not.toBeInTheDocument();
      expect(screen.queryByTestId('status-pill-PICKING')).not.toBeInTheDocument();
      expect(screen.queryByTestId('status-pill-IDLE')).not.toBeInTheDocument();
      expect(screen.queryByText('PIO-5001')).not.toBeInTheDocument();
      expect(screen.queryByTestId('staging-countdown-PS-PICK-01')).not.toBeInTheDocument();

      fireEvent.click(screen.getByTestId('zone-card-picking'));
      expect(onNavigate).toHaveBeenCalledWith('/zones/picking');
    });
  });

  describe('Zone 5: Shipping Buffer', () => {
    it('renders shipping buffer stats and on-time SLA gauge without outbound pallet tokens', () => {
      const onNavigate = vi.fn();
      render(
        <ZoneCard
          zoneType="SHIPPING_BUFFER"
          data={mockShippingBufferData}
          onNavigate={onNavigate}
        />
      );

      expect(screen.getByTestId('zone-5-shipping-buffer')).toBeInTheDocument();
      expect(screen.getByText('ZONE 5')).toBeInTheDocument();
      expect(screen.getByText('SHIPPING BUFFER')).toBeInTheDocument();
      expect(screen.getByText('Completed Pallets')).toBeInTheDocument();
      expect(screen.getByText('42')).toBeInTheDocument();
      expect(screen.getByText('Shipped Cases')).toBeInTheDocument();
      expect(screen.getByText('12,500')).toBeInTheDocument();
      expect(screen.getByText('On-Time SLA')).toBeInTheDocument();
      expect(screen.getByText('98.5%')).toBeInTheDocument();
      expect(screen.getByText('View Details →')).toBeInTheDocument();

      // Outbound pallet tokens must NOT render
      expect(screen.queryByTestId('pallet-token-out-pal-1')).not.toBeInTheDocument();
      expect(screen.queryByText('PAL-OUT-01')).not.toBeInTheDocument();

      fireEvent.click(screen.getByTestId('zone-card-shipping-buffer'));
      expect(onNavigate).toHaveBeenCalledWith('/zones/shipping-buffer');
    });

    it('renders all three metrics with accurate formatted values', () => {
      const testBufferData: ShippingBufferZoneState = {
        zone_id: 'ZONE_5_SHIPPING_BUFFER',
        completed_pallets_count: 128,
        total_cases_shipped: 45678,
        on_time_pct: 99.4,
        outbound_pallets: [],
      };

      render(
        <ZoneCard zoneType="SHIPPING_BUFFER" data={testBufferData} />
      );

      expect(screen.getByText('Completed Pallets')).toBeInTheDocument();
      expect(screen.getByText('Shipped Cases')).toBeInTheDocument();
      expect(screen.getByText('On-Time SLA')).toBeInTheDocument();

      expect(screen.getByText('128')).toBeInTheDocument();
      expect(screen.getByText('45,678')).toBeInTheDocument();
      expect(screen.getByText('99.4%')).toBeInTheDocument();
    });
  });

  describe('Utility Functions & Shared Exports', () => {
    it('formatCountdown formats positive and negative seconds properly', () => {
      expect(formatCountdown(null)).toBe('--:--');
      expect(formatCountdown(undefined)).toBe('--:--');
      expect(formatCountdown(0)).toBe('00:00');
      expect(formatCountdown(65)).toBe('01:05');
      expect(formatCountdown(-30)).toBe('-00:30');
    });

    it('getSkuDotColor returns deterministic color string for same SKU', () => {
      const c1 = getSkuDotColor('SKU-1234');
      const c2 = getSkuDotColor('SKU-1234');
      const c3 = getSkuDotColor('SKU-5678');
      expect(c1).toBe(c2);
      expect(typeof c1).toBe('string');
      expect(c1.startsWith('#')).toBe(true);
      expect(typeof c3).toBe('string');
    });

    it('keeps OperatorBadge, StatusPill, PalletMiniToken, and TrayMiniToken exported and renderable', () => {
      const onPalletClick = vi.fn();
      const onTrayClick = vi.fn();
      render(
        <div>
          <OperatorBadge operatorType="ROBOT" />
          <OperatorBadge operatorType="WORKER" />
          <StatusPill status="REPACKING" />
          <PalletMiniToken
            lu={mockHighBayData.sample_lus[1]}
            onClick={onPalletClick}
          />
          <TrayMiniToken
            tray={createScpReserveData('EMERALD').sample_trays[0]}
            onClick={onTrayClick}
          />
        </div>
      );

      expect(screen.getByTestId('operator-badge-robot')).toHaveTextContent('ROBOT');
      expect(screen.getByTestId('operator-badge-worker')).toHaveTextContent('WORKER');
      expect(screen.getByTestId('status-pill-REPACKING')).toHaveTextContent('REPACKING');

      const palletToken = screen.getByTestId('pallet-token-lu-pallet-2');
      expect(palletToken).toHaveTextContent('L:2');
      fireEvent.click(palletToken);
      expect(onPalletClick).toHaveBeenCalledTimes(1);

      const trayToken = screen.getByTestId('tray-token-tray-1');
      fireEvent.click(trayToken);
      expect(onTrayClick).toHaveBeenCalledTimes(1);
    });
  });
});
