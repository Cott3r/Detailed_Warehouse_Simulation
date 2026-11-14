import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import {
  ZoneCard,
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

const createScpReserveData = (health: 'EMERALD' | 'AMBER' | 'CRIMSON'): SCPReserveZoneState => ({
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
    staging_countdown_s: 45, // < 60s urgent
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
    it('renders pallet count, cases count, SKU breakdown with ABC badges, and sample pallets', () => {
      const onSelectEntity = vi.fn();
      render(
        <ZoneCard
          zoneType="HIGH_BAY"
          data={mockHighBayData}
          onSelectEntity={onSelectEntity}
        />
      );

      // Header and metrics
      expect(screen.getByText('ZONE 1')).toBeInTheDocument();
      expect(screen.getByText('HIGH BAY RESERVE')).toBeInTheDocument();
      expect(screen.getByText('120 Pallets')).toBeInTheDocument();
      expect(screen.getByText('4,800 Cases')).toBeInTheDocument();

      // Full vs Partial breakdown
      expect(screen.getByText('100')).toBeInTheDocument();
      expect(screen.getByText('20')).toBeInTheDocument();

      // SKU breakdown with ABC badges
      expect(screen.getByTestId('sku-abc-SKU-001')).toHaveTextContent('A');
      expect(screen.getByTestId('sku-abc-SKU-002')).toHaveTextContent('B');
      expect(screen.getByTestId('sku-abc-SKU-003')).toHaveTextContent('C');
      expect(screen.getByText('SKU-001')).toBeInTheDocument();
      expect(screen.getByText('50p')).toBeInTheDocument();

      // Sample pallets
      const pallet1 = screen.getByTestId('pallet-token-lu-pallet-1');
      const pallet2 = screen.getByTestId('pallet-token-lu-pallet-2');
      expect(pallet1).toBeInTheDocument();
      expect(pallet2).toBeInTheDocument();

      // Partial pallet layer badge
      expect(pallet2).toHaveTextContent('L:2');

      // Click dispatches entity selection
      fireEvent.click(pallet1);
      expect(onSelectEntity).toHaveBeenCalledWith('lu-pallet-1', 'LU');
    });
  });

  describe('Zone 2: Repacking Stations', () => {
    it('renders stations with ROBOT badge (cyan) and WORKER badge (orange), and layer progress', () => {
      const onSelectEntity = vi.fn();
      render(
        <ZoneCard
          zoneType="REPACKING"
          data={mockRepackStations}
          onSelectEntity={onSelectEntity}
        />
      );

      expect(screen.getByText('ZONE 2')).toBeInTheDocument();
      expect(screen.getByText('REPACKING STATIONS')).toBeInTheDocument();

      // Operator Badges
      const robotBadge = screen.getByTestId('operator-badge-robot');
      expect(robotBadge).toHaveTextContent('ROBOT');
      expect(robotBadge.className).toContain('text-cyan-400');

      const workerBadge = screen.getByTestId('operator-badge-worker');
      expect(workerBadge).toHaveTextContent('WORKER');
      expect(workerBadge.className).toContain('text-orange-400');

      // Station codes
      expect(screen.getByText('RS-ROBOT-01')).toBeInTheDocument();
      expect(screen.getByText('RS-WORKER-01')).toBeInTheDocument();

      // Status pills
      expect(screen.getByTestId('status-pill-REPACKING')).toBeInTheDocument();
      expect(screen.getByTestId('status-pill-WAITING_FOR_LU')).toBeInTheDocument();

      // Order number and click dispatch
      const rpoBtn = screen.getByText('RPO-1001');
      expect(rpoBtn).toBeInTheDocument();
      fireEvent.click(rpoBtn);
      expect(onSelectEntity).toHaveBeenCalledWith('rpo-1', 'RPO');

      // Current LU barcode click dispatch
      const luBarcode = screen.getByText('PAL-101');
      expect(luBarcode).toBeInTheDocument();
      fireEvent.click(luBarcode);
      expect(onSelectEntity).toHaveBeenCalledWith('lu-repack-1', 'LU');

      // Layer progress
      expect(screen.getByText('Layers: 3/4')).toBeInTheDocument();
      expect(screen.getByText('75%')).toBeInTheDocument();
    });

    it('handles station with BLOCKED_BY_RESERVE_CAPACITY status and renders ROBOT badge and pulse pill cleanly', () => {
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

      render(
        <ZoneCard
          zoneType="REPACKING"
          data={blockedStations}
        />
      );

      expect(screen.getByText('RS-ROBOT-99')).toBeInTheDocument();
      const robotBadge = screen.getByTestId('operator-badge-robot');
      expect(robotBadge).toHaveTextContent('ROBOT');
      expect(robotBadge.className).toContain('shrink-0');

      const statusPill = screen.getByTestId('status-pill-BLOCKED_BY_RESERVE_CAPACITY');
      expect(statusPill).toHaveTextContent('BLOCKED_BY_RESERVE_CAPACITY');
      expect(statusPill.className).toContain('animate-pulse');
      expect(statusPill.className).toContain('text-red-400');
      expect(statusPill.className).toContain('shrink-0');

      expect(screen.getByText('RPO-9999')).toBeInTheDocument();
      expect(screen.getByText('PAL-999')).toBeInTheDocument();
      expect(screen.getByText('Layers: 4/4')).toBeInTheDocument();
      expect(screen.getByText('100%')).toBeInTheDocument();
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
        <ZoneCard
          zoneType="SCP_RESERVE"
          data={createScpReserveData('AMBER')}
        />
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

    it('renders capacity gauge, hours of supply, and sample tray clicks', () => {
      const onSelectEntity = vi.fn();
      render(
        <ZoneCard
          zoneType="SCP_RESERVE"
          data={createScpReserveData('EMERALD')}
          onSelectEntity={onSelectEntity}
        />
      );

      expect(screen.getByText('850 / 1000')).toBeInTheDocument();
      expect(screen.getByText('85.0% Utilized')).toBeInTheDocument();
      expect(screen.getByText('2.4h')).toBeInTheDocument();
      expect(screen.getByText('2.0h')).toBeInTheDocument();

      const tray = screen.getByTestId('tray-token-tray-1');
      expect(tray).toBeInTheDocument();
      fireEvent.click(tray);
      expect(onSelectEntity).toHaveBeenCalledWith('tray-1', 'LU');
    });
  });

  describe('Zone 4: Picking Stations', () => {
    it('renders picking stations with staging countdown and PIO order number', () => {
      const onSelectEntity = vi.fn();
      render(
        <ZoneCard
          zoneType="PICKING"
          data={mockPickingStations}
          onSelectEntity={onSelectEntity}
        />
      );

      expect(screen.getByText('ZONE 4')).toBeInTheDocument();
      expect(screen.getByText('PICKING STATIONS')).toBeInTheDocument();
      expect(screen.getByText('PS-PICK-01')).toBeInTheDocument();

      // PIO order button click
      const pioBtn = screen.getByText('PIO-5001');
      expect(pioBtn).toBeInTheDocument();
      fireEvent.click(pioBtn);
      expect(onSelectEntity).toHaveBeenCalledWith('pio-1', 'PIO');

      // Staging countdown (< 60s formats as mm:ss and shows red urgency)
      const countdown = screen.getByTestId('staging-countdown-PS-PICK-01');
      expect(countdown).toHaveTextContent('00:45');
      expect(countdown.className).toContain('text-red-400');

      // Second station countdown (> 60s)
      const countdown2 = screen.getByTestId('staging-countdown-PS-PICK-02');
      expect(countdown2).toHaveTextContent('03:00');

      // Case progress
      expect(screen.getByText('Cases: 18/20')).toBeInTheDocument();
      expect(screen.getByText('90%')).toBeInTheDocument();
    });
  });

  describe('Zone 5: Shipping Buffer', () => {
    it('renders shipping buffer stats, on-time SLA gauge, and sample outbound pallets', () => {
      const onSelectEntity = vi.fn();
      render(
        <ZoneCard
          zoneType="SHIPPING_BUFFER"
          data={mockShippingBufferData}
          onSelectEntity={onSelectEntity}
        />
      );

      expect(screen.getByText('ZONE 5')).toBeInTheDocument();
      expect(screen.getByText('SHIPPING BUFFER')).toBeInTheDocument();
      expect(screen.getByText('42')).toBeInTheDocument();
      expect(screen.getByText('12,500')).toBeInTheDocument();
      expect(screen.getByText('98.5%')).toBeInTheDocument();

      // Outbound pallet token click
      const outPallet = screen.getByTestId('pallet-token-out-pal-1');
      expect(outPallet).toBeInTheDocument();
      // Inhomogeneous pallet border
      expect(outPallet.className).toContain('border-dashed border-cyan-400');

      fireEvent.click(outPallet);
      expect(onSelectEntity).toHaveBeenCalledWith('out-pal-1', 'LU');
    });

    it('renders all three metrics (Completed Pallets, Shipped Cases, On-Time SLA) with accurate formatted values in expanded layout', () => {
      const testBufferData: ShippingBufferZoneState = {
        zone_id: 'ZONE_5_SHIPPING_BUFFER',
        completed_pallets_count: 128,
        total_cases_shipped: 45678,
        on_time_pct: 99.4,
        outbound_pallets: [],
      };

      render(
        <ZoneCard
          zoneType="SHIPPING_BUFFER"
          data={testBufferData}
        />
      );

      // Metric labels
      expect(screen.getByText('Completed Pallets')).toBeInTheDocument();
      expect(screen.getByText('Shipped Cases')).toBeInTheDocument();
      expect(screen.getByText('On-Time SLA')).toBeInTheDocument();

      // Formatted values
      expect(screen.getByText('128')).toBeInTheDocument();
      expect(screen.getByText('45,678')).toBeInTheDocument();
      expect(screen.getByText('99.4%')).toBeInTheDocument();
    });
  });

  describe('Utility Functions', () => {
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
  });
});
