import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { TransitCorridor, getCorridorLabel } from '../TransitCorridor';
import { CorridorTelemetry } from '../../types/warehouse';

const mockCorridorWithLUs: CorridorTelemetry = {
  corridor_id: 'CORRIDOR_A_FORWARD',
  source_zone: 'ZONE_1_HIGH_BAY',
  target_zone: 'ZONE_2_REPACKING',
  direction: 'FORWARD',
  loading_aid_type: 'PALLET',
  active_transit_count: 2,
  flow_rate_lus_per_min: 15.0,
  high_speed_aggregated_mode: false,
  in_transit_lus: [
    {
      lu_id: 'lu-transit-pallet',
      lu_barcode: 'PAL-TR-01',
      tpo_id: 'tpo-1',
      tpo_number: 'TPO-100',
      related_order_number: 'RPO-100',
      loading_aid_type: 'PALLET',
      is_full_pallet: false,
      is_homogeneous: false,
      item_number: 'SKU-A',
      pkv_code: 'PKV-1',
      quantity_cases: 20,
      quantity_layers: 2,
      corridor_id: 'CORRIDOR_A_FORWARD',
      source_zone: 'ZONE_1_HIGH_BAY',
      target_zone: 'ZONE_2_REPACKING',
      start_sim_time: 100,
      end_sim_time: 200,
      progress: 0.5,
    },
    {
      lu_id: 'lu-transit-tray',
      lu_barcode: 'TRY-TR-01',
      tpo_id: 'tpo-2',
      tpo_number: 'TPO-101',
      related_order_number: null,
      loading_aid_type: 'TRAY',
      is_full_pallet: true,
      is_homogeneous: true,
      item_number: 'SKU-B',
      pkv_code: 'PKV-2',
      quantity_cases: 1,
      quantity_layers: 1,
      corridor_id: 'CORRIDOR_A_FORWARD',
      source_zone: 'ZONE_1_HIGH_BAY',
      target_zone: 'ZONE_2_REPACKING',
      start_sim_time: 120,
      end_sim_time: 220,
      progress: 0.25,
    },
  ],
};

const mockEmptyCorridor: CorridorTelemetry = {
  corridor_id: 'CORRIDOR_A_RETURN',
  source_zone: 'ZONE_2_REPACKING',
  target_zone: 'ZONE_1_HIGH_BAY',
  direction: 'RETURN',
  loading_aid_type: 'PALLET',
  active_transit_count: 0,
  flow_rate_lus_per_min: 0,
  high_speed_aggregated_mode: false,
  in_transit_lus: [],
};

const mockHighSpeedCorridor: CorridorTelemetry = {
  corridor_id: 'CORRIDOR_B',
  source_zone: 'ZONE_2_REPACKING',
  target_zone: 'ZONE_3_SCP_RESERVE',
  direction: 'UNIDIRECTIONAL',
  loading_aid_type: 'TRAY',
  active_transit_count: 42,
  flow_rate_lus_per_min: 120.0,
  high_speed_aggregated_mode: true,
  in_transit_lus: [],
};

describe('TransitCorridor Component', () => {
  it('renders Pallet tokens and Tray tokens at correct interpolated coordinates', () => {
    const onSelectEntity = vi.fn();
    render(
      <svg>
        <TransitCorridor
          corridor={mockCorridorWithLUs}
          startX={100}
          startY={200}
          endX={300}
          endY={200}
          onSelectEntity={onSelectEntity}
          speedMultiplier={1}
        />
      </svg>
    );

    // Corridor label & chevrons
    expect(screen.getByTestId('corridor-label')).toHaveTextContent('Corridor A (Forward) ›››');

    // Pallet token interpolated at progress 0.5: x = 100 + 0.5 * 200 = 200, y = 200
    const palletToken = screen.getByTestId('pallet-token-lu-transit-pallet');
    expect(palletToken).toBeInTheDocument();
    expect(palletToken).toHaveAttribute('data-x', '200');
    expect(palletToken).toHaveAttribute('data-y', '200');
    expect(palletToken).toHaveAttribute('data-progress', '0.5');

    // Pallet visual decorations: partial layer badge (L:2), inhomogeneous dashed border
    expect(palletToken).toHaveTextContent('L:2');
    expect(palletToken.className).toContain('border-cyan-400');
    expect(palletToken.className).toContain('border-dashed');

    // Tray token interpolated at progress 0.25: x = 100 + 0.25 * 200 = 150, y = 200
    const trayToken = screen.getByTestId('tray-token-lu-transit-tray');
    expect(trayToken).toBeInTheDocument();
    expect(trayToken).toHaveAttribute('data-x', '150');
    expect(trayToken).toHaveAttribute('data-y', '200');
    expect(trayToken).toHaveAttribute('data-progress', '0.25');

    // Tray center dot
    const skuDot = screen.getByTestId('tray-sku-dot-lu-transit-tray');
    expect(skuDot).toBeInTheDocument();

    // Pallet click dispatches onSelectEntity
    fireEvent.click(palletToken);
    expect(onSelectEntity).toHaveBeenCalledWith('lu-transit-pallet', 'LU');

    // Tray click dispatches onSelectEntity
    fireEvent.click(trayToken);
    expect(onSelectEntity).toHaveBeenCalledWith('lu-transit-tray', 'LU');
  });

  it('displays flow rate pill and particle line in high-speed mode (speed >= 1000)', () => {
    render(
      <svg>
        <TransitCorridor
          corridor={{
            ...mockCorridorWithLUs,
            flow_rate_lus_per_min: 88.0,
            active_transit_count: 14,
            high_speed_aggregated_mode: false,
          }}
          startX={100}
          startY={200}
          endX={300}
          endY={200}
          speedMultiplier={1000}
        />
      </svg>
    );

    // Flow rate badge pill
    const flowPill = screen.getByTestId('high-speed-flow-pill');
    expect(flowPill).toBeInTheDocument();
    expect(flowPill).toHaveTextContent('Flow: 88 LUs/min | In Transit: 14');

    // Particle stream line rendered
    expect(screen.getByTestId('high-speed-conveyor-stream')).toBeInTheDocument();

    // Individual tokens are suppressed to avoid DOM flooding
    expect(screen.queryByTestId('pallet-token-lu-transit-pallet')).not.toBeInTheDocument();
    expect(screen.queryByTestId('tray-token-lu-transit-tray')).not.toBeInTheDocument();
  });

  it('displays flow rate pill when high_speed_aggregated_mode is true even if speedMultiplier < 1000', () => {
    render(
      <svg>
        <TransitCorridor
          corridor={mockHighSpeedCorridor}
          startX={540}
          startY={340}
          endX={660}
          endY={340}
          speedMultiplier={1}
        />
      </svg>
    );

    const flowPill = screen.getByTestId('high-speed-flow-pill');
    expect(flowPill).toBeInTheDocument();
    expect(flowPill).toHaveTextContent('Flow: 120 LUs/min | In Transit: 42');
  });

  it('displays clean empty dashed conveyor state when active transit count is 0', () => {
    render(
      <svg>
        <TransitCorridor
          corridor={mockEmptyCorridor}
          startX={340}
          startY={480}
          endX={220}
          endY={480}
          speedMultiplier={1}
        />
      </svg>
    );

    expect(screen.getByTestId('corridor-empty-state')).toHaveTextContent('0 in transit');
    expect(screen.getByTestId('normal-conveyor-track')).toBeInTheDocument();
    expect(screen.queryByTestId('high-speed-flow-pill')).not.toBeInTheDocument();
  });

  it('getCorridorLabel returns expected human-readable titles', () => {
    expect(getCorridorLabel('CORRIDOR_A_FORWARD')).toBe('Corridor A (Forward)');
    expect(getCorridorLabel('CORRIDOR_A_RETURN')).toBe('Corridor A (Return)');
    expect(getCorridorLabel('CORRIDOR_B')).toBe('Corridor B (Repack → Reserve)');
    expect(getCorridorLabel('CORRIDOR_C')).toBe('Corridor C (Reserve → Pick)');
    expect(getCorridorLabel('CORRIDOR_D')).toBe('Corridor D (Pick → Ship)');
    expect(getCorridorLabel('UNKNOWN')).toBe('UNKNOWN');
  });
});
