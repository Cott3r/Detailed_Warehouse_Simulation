import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { TransitCorridor, getCorridorLabel } from '../TransitCorridor';
import { CorridorTelemetry, InTransitLU } from '../../types/warehouse';

function makeTrayLU(
  overrides: Partial<InTransitLU> & { lu_id: string }
): InTransitLU {
  return {
    lu_barcode: `TRY-${overrides.lu_id}`,
    tpo_id: `tpo-${overrides.lu_id}`,
    tpo_number: `TPO-${overrides.lu_id}`,
    related_order_number: null,
    loading_aid_type: 'TRAY',
    is_full_pallet: true,
    is_homogeneous: true,
    item_number: 'SKU-A',
    pkv_code: 'PKV-1',
    quantity_cases: 1,
    quantity_layers: 1,
    corridor_id: 'CORRIDOR_B',
    source_zone: 'ZONE_2_REPACKING',
    target_zone: 'ZONE_3_SCP_RESERVE',
    start_sim_time: 100,
    end_sim_time: 200,
    progress: 0.5,
    ...overrides,
  };
}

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

  it('renders lane_count parallel tracks and lane badge for multi-lane Corridor B', () => {
    const multiLaneCorridor: CorridorTelemetry = {
      corridor_id: 'CORRIDOR_B',
      source_zone: 'ZONE_2_REPACKING',
      target_zone: 'ZONE_3_SCP_RESERVE',
      direction: 'UNIDIRECTIONAL',
      loading_aid_type: 'TRAY',
      active_transit_count: 0,
      flow_rate_lus_per_min: 0,
      high_speed_aggregated_mode: false,
      lane_count: 3,
      queued_count: 0,
      in_transit_lus: [],
    };

    render(
      <svg>
        <TransitCorridor
          corridor={multiLaneCorridor}
          startX={804}
          startY={340}
          endX={964}
          endY={340}
          speedMultiplier={1}
        />
      </svg>
    );

    const root = screen.getByTestId('corridor-CORRIDOR_B');
    expect(root).toHaveAttribute('data-lane-count', '3');

    const track0 = screen.getByTestId('corridor-lane-track-0');
    const track1 = screen.getByTestId('corridor-lane-track-1');
    const track2 = screen.getByTestId('corridor-lane-track-2');
    expect(track0).toHaveAttribute('data-lane-index', '0');
    expect(track1).toHaveAttribute('data-lane-index', '1');
    expect(track2).toHaveAttribute('data-lane-index', '2');

    const y0 = Number(track0.getAttribute('y1'));
    const y1 = Number(track1.getAttribute('y1'));
    const y2 = Number(track2.getAttribute('y1'));
    expect(y0).toBeLessThan(y1);
    expect(y1).toBe(340);
    expect(y1).toBeLessThan(y2);

    expect(screen.getByTestId('corridor-lane-badge')).toHaveTextContent('3 lanes');
    expect(screen.getByTestId('corridor-empty-state')).toHaveTextContent('0 in transit');
  });

  it('positions in-transit LUs onto assigned lane_index with fallback and clamping', () => {
    const onSelectEntity = vi.fn();
    const corridor: CorridorTelemetry = {
      corridor_id: 'CORRIDOR_B',
      source_zone: 'ZONE_2_REPACKING',
      target_zone: 'ZONE_3_SCP_RESERVE',
      direction: 'UNIDIRECTIONAL',
      loading_aid_type: 'TRAY',
      active_transit_count: 5,
      flow_rate_lus_per_min: 30,
      high_speed_aggregated_mode: false,
      lane_count: 3,
      in_transit_lus: [
        makeTrayLU({ lu_id: 'tray-lane-0', lane_index: 0, progress: 0.5 }),
        makeTrayLU({
          lu_id: 'pallet-lane-1',
          loading_aid_type: 'PALLET',
          lu_barcode: 'PAL-LN-1',
          lane_index: 1,
          progress: 0.5,
        }),
        makeTrayLU({ lu_id: 'tray-lane-2', lane_index: 2, progress: 0.5 }),
        makeTrayLU({ lu_id: 'tray-clamped', lane_index: 9, progress: 0.25 }),
        makeTrayLU({ lu_id: 'tray-fallback', lane_index: undefined, progress: 0.75 }),
      ],
    };

    render(
      <svg>
        <TransitCorridor
          corridor={corridor}
          startX={804}
          startY={340}
          endX={964}
          endY={340}
          onSelectEntity={onSelectEntity}
          speedMultiplier={1}
        />
      </svg>
    );

    const wrapper0 = screen.getByTestId('transit-tray-wrapper-tray-lane-0');
    const token0 = screen.getByTestId('tray-token-tray-lane-0');
    const palletWrapper1 = screen.getByTestId('transit-pallet-wrapper-pallet-lane-1');
    const palletToken1 = screen.getByTestId('pallet-token-pallet-lane-1');
    const token2 = screen.getByTestId('tray-token-tray-lane-2');
    const tokenClamped = screen.getByTestId('tray-token-tray-clamped');
    const tokenFallback = screen.getByTestId('tray-token-tray-fallback');

    expect(wrapper0).toHaveAttribute('data-lane-index', '0');
    expect(wrapper0).toHaveAttribute('data-resolved-lane', '0');
    expect(token0).toHaveAttribute('data-lane-index', '0');
    expect(token0).toHaveAttribute('data-resolved-lane', '0');

    expect(palletWrapper1).toHaveAttribute('data-lane-index', '1');
    expect(palletWrapper1).toHaveAttribute('data-resolved-lane', '1');
    expect(palletToken1).toHaveAttribute('data-lane-index', '1');
    expect(palletToken1).toHaveAttribute('data-resolved-lane', '1');
    expect(Number(palletToken1.getAttribute('data-y'))).toBe(340);

    expect(token2).toHaveAttribute('data-lane-index', '2');
    expect(token2).toHaveAttribute('data-resolved-lane', '2');

    const yLane0 = Number(token0.getAttribute('data-y'));
    const yLane2 = Number(token2.getAttribute('data-y'));
    expect(yLane0).toBeLessThan(340);
    expect(yLane2).toBeGreaterThan(340);

    // Out-of-range lane_index (9) clamps to lane 2 (lane_count - 1)
    expect(tokenClamped).toHaveAttribute('data-lane-index', '9');
    expect(tokenClamped).toHaveAttribute('data-resolved-lane', '2');
    expect(Number(tokenClamped.getAttribute('data-y'))).toBe(yLane2);

    // Omitted lane_index at idx=4 falls back deterministically to 4 % 3 = 1
    expect(tokenFallback).toHaveAttribute('data-lane-index', '');
    expect(tokenFallback).toHaveAttribute('data-resolved-lane', '1');
    expect(Number(tokenFallback.getAttribute('data-y'))).toBe(340);

    fireEvent.click(token0);
    expect(onSelectEntity).toHaveBeenCalledWith('tray-lane-0', 'LU');
    fireEvent.click(palletToken1);
    expect(onSelectEntity).toHaveBeenCalledWith('pallet-lane-1', 'LU');
  });

  it('compresses large lane counts adaptively inside map bounds [40, 660]', () => {
    const denseCorridor: CorridorTelemetry = {
      corridor_id: 'CORRIDOR_C',
      source_zone: 'ZONE_3_SCP_RESERVE',
      target_zone: 'ZONE_4_PICKING',
      direction: 'UNIDIRECTIONAL',
      loading_aid_type: 'TRAY',
      active_transit_count: 0,
      flow_rate_lus_per_min: 0,
      high_speed_aggregated_mode: false,
      lane_count: 15,
      in_transit_lus: [],
    };

    const { rerender } = render(
      <svg>
        <TransitCorridor
          corridor={denseCorridor}
          startX={1244}
          startY={340}
          endX={1404}
          endY={340}
          speedMultiplier={1}
        />
      </svg>
    );

    let prevY = -Infinity;
    for (let i = 0; i < 15; i += 1) {
      const track = screen.getByTestId(`corridor-lane-track-${i}`);
      const y1 = Number(track.getAttribute('y1'));
      expect(y1).toBeGreaterThanOrEqual(40);
      expect(y1).toBeLessThanOrEqual(660);
      expect(y1).toBeGreaterThan(prevY);
      prevY = y1;
    }

    // Even 25 lanes should stay compressed inside [40, 660]
    rerender(
      <svg>
        <TransitCorridor
          corridor={{ ...denseCorridor, lane_count: 25 }}
          startX={1244}
          startY={340}
          endX={1404}
          endY={340}
          speedMultiplier={1}
        />
      </svg>
    );

    for (let i = 0; i < 25; i += 1) {
      const track = screen.getByTestId(`corridor-lane-track-${i}`);
      const y1 = Number(track.getAttribute('y1'));
      expect(y1).toBeGreaterThanOrEqual(40);
      expect(y1).toBeLessThanOrEqual(660);
    }
  });

  it('renders queued_count badge when queued_count > 0 and omits it when 0 or undefined', () => {
    const baseCorridor: CorridorTelemetry = {
      corridor_id: 'CORRIDOR_B',
      source_zone: 'ZONE_2_REPACKING',
      target_zone: 'ZONE_3_SCP_RESERVE',
      direction: 'UNIDIRECTIONAL',
      loading_aid_type: 'TRAY',
      active_transit_count: 2,
      flow_rate_lus_per_min: 20,
      high_speed_aggregated_mode: false,
      lane_count: 3,
      queued_count: 4,
      in_transit_lus: [],
    };

    const { rerender } = render(
      <svg>
        <TransitCorridor
          corridor={baseCorridor}
          startX={804}
          startY={340}
          endX={964}
          endY={340}
          speedMultiplier={1}
        />
      </svg>
    );

    const badge = screen.getByTestId('corridor-queue-badge');
    expect(badge).toHaveTextContent('Queued: 4');
    expect(badge.className).toContain('border-amber-500/80');

    // Saturated lanes (active_transit_count >= lane_count) switch badge to pulsing rose styling
    rerender(
      <svg>
        <TransitCorridor
          corridor={{ ...baseCorridor, active_transit_count: 3 }}
          startX={804}
          startY={340}
          endX={964}
          endY={340}
          speedMultiplier={1}
        />
      </svg>
    );
    const saturatedBadge = screen.getByTestId('corridor-queue-badge');
    expect(saturatedBadge).toHaveTextContent('Queued: 4');
    expect(saturatedBadge.className).toContain('border-rose-500');
    expect(saturatedBadge.className).toContain('animate-pulse');

    // Omitted when queued_count === 0
    rerender(
      <svg>
        <TransitCorridor
          corridor={{ ...baseCorridor, queued_count: 0 }}
          startX={804}
          startY={340}
          endX={964}
          endY={340}
          speedMultiplier={1}
        />
      </svg>
    );
    expect(screen.queryByTestId('corridor-queue-badge')).not.toBeInTheDocument();

    // Omitted when queued_count is undefined
    rerender(
      <svg>
        <TransitCorridor
          corridor={{ ...baseCorridor, queued_count: undefined }}
          startX={804}
          startY={340}
          endX={964}
          endY={340}
          speedMultiplier={1}
        />
      </svg>
    );
    expect(screen.queryByTestId('corridor-queue-badge')).not.toBeInTheDocument();
  });

  it('renders parallel cyan streams, flow pill, and queue badge in multi-lane high-speed mode', () => {
    const highSpeedMultiLane: CorridorTelemetry = {
      corridor_id: 'CORRIDOR_C',
      source_zone: 'ZONE_3_SCP_RESERVE',
      target_zone: 'ZONE_4_PICKING',
      direction: 'UNIDIRECTIONAL',
      loading_aid_type: 'TRAY',
      active_transit_count: 10,
      flow_rate_lus_per_min: 240,
      high_speed_aggregated_mode: false,
      lane_count: 10,
      queued_count: 2,
      in_transit_lus: [
        makeTrayLU({
          lu_id: 'tray-suppressed',
          corridor_id: 'CORRIDOR_C',
          lane_index: 4,
          progress: 0.5,
        }),
      ],
    };

    render(
      <svg>
        <TransitCorridor
          corridor={highSpeedMultiLane}
          startX={1244}
          startY={340}
          endX={1404}
          endY={340}
          speedMultiplier={1000}
        />
      </svg>
    );

    const streamGroup = screen.getByTestId('high-speed-conveyor-stream');
    expect(streamGroup).toBeInTheDocument();
    for (let i = 0; i < 10; i += 1) {
      const laneTrack = screen.getByTestId(`corridor-lane-track-${i}`);
      expect(streamGroup).toContainElement(laneTrack);
      expect(laneTrack).toHaveAttribute('stroke', '#06B6D4');
    }

    expect(screen.getByTestId('high-speed-flow-pill')).toHaveTextContent(
      'Flow: 240 LUs/min | In Transit: 10'
    );
    expect(screen.getByTestId('corridor-queue-badge')).toHaveTextContent(
      'Queued: 2'
    );
    expect(
      screen.queryByTestId('tray-token-tray-suppressed')
    ).not.toBeInTheDocument();
  });
});
