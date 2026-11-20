import { describe, it, expect } from 'vitest';
import type {
  CorridorTelemetry,
  ExtendedSimulationStatistics,
  SimulationStatisticsResponse,
  TimelinePoint,
  WarehouseSnapshotPayload,
} from '../../types/warehouse';
import {
  SKU_SERIES_PALETTE,
  STATISTIC_SERIES_COLORS,
  buildAreaPath,
  buildPolylinePath,
  computeCountYDomain,
  computeStatisticsTimeDomain,
  deriveSnapshotFallbackStatistics,
  extractSortedSkuKeys,
  findNearestPointIndex,
  formatTimelineTime,
  getPointItemCount,
  getPointStatisticNumber,
  getSkuColor,
  resolveCurrentStatistics,
  selectNonZeroSkuKeys,
  selectTopSkuKeys,
} from '../statistics';

function makePoint(
  simTime: number,
  overrides: Partial<TimelinePoint> = {},
): TimelinePoint {
  return {
    sim_time: simTime,
    scp_reserve_trays: 10,
    scp_reserve_utilization_pct: 25,
    hours_of_supply: 2.0,
    ...overrides,
  };
}

function makeCorridor(
  corridorId: CorridorTelemetry['corridor_id'],
  overrides: Partial<CorridorTelemetry> = {},
): CorridorTelemetry {
  return {
    corridor_id: corridorId,
    source_zone: 'ZONE_1_HIGH_BAY',
    target_zone: 'ZONE_2_REPACKING',
    direction: 'FORWARD',
    loading_aid_type: 'PALLET',
    active_transit_count: 0,
    flow_rate_lus_per_min: 0,
    high_speed_aggregated_mode: false,
    in_transit_lus: [],
    queued_lus: [],
    ...overrides,
  };
}

function makeSnapshot(
  overrides: Partial<WarehouseSnapshotPayload> = {},
): WarehouseSnapshotPayload {
  return {
    profile_id: 'default_warehouse',
    profile_name: 'default_warehouse',
    state_id: 'state-1',
    state_name: 'Default State',
    mode: 'LIVE',
    run_status: 'PAUSED',
    sim_time: 120,
    sim_time_formatted: '00:02:00',
    speed_multiplier: 1,
    high_speed_aggregation_active: false,
    high_bay_zone: {
      zone_id: 'ZONE_1_HIGH_BAY',
      total_pallets: 42,
      full_pallets_count: 35,
      partial_pallets_count: 7,
      total_cases: 1680,
      sku_breakdown: [
        {
          item_id: 'item-1',
          item_number: 'SKU-1001',
          item_name: 'Widget A',
          abc_class: 'A',
          pallet_count: 25,
          full_pallet_count: 20,
          partial_pallet_count: 5,
          total_cases: 1000,
        },
        {
          item_id: 'item-2',
          item_number: 'SKU-1002',
          item_name: 'Widget B',
          abc_class: 'B',
          pallet_count: 17,
          full_pallet_count: 15,
          partial_pallet_count: 2,
          total_cases: 680,
        },
      ],
      sample_lus: [],
    },
    repacking_stations: [
      {
        station_id: 'RS-1',
        station_code: 'RS-01',
        station_type: 'REPACKING',
        operator_type: 'ROBOT',
        status: 'REPACKING',
        progress_completed: 2,
        progress_total: 5,
        progress_pct: 40,
      },
      {
        station_id: 'RS-2',
        station_code: 'RS-02',
        station_type: 'REPACKING',
        operator_type: 'WORKER',
        status: 'IDLE',
        progress_completed: 0,
        progress_total: 0,
        progress_pct: 0,
      },
    ],
    scp_reserve_zone: {
      zone_id: 'ZONE_3_SCP_RESERVE',
      current_trays: 30,
      inbound_reserved_trays: 4,
      max_trays: 120,
      utilization_pct: 25,
      hours_of_supply: 2.5,
      target_hours_of_supply: 2.0,
      health_level: 'EMERALD',
      sku_tray_counts: { 'SKU-1001': 18, 'SKU-1002': 12 },
      total_cases: 240,
      sku_case_counts: { 'SKU-1001': 160, 'SKU-1002': 80 },
      sample_trays: [],
    },
    picking_stations: [
      {
        station_id: 'PS-1',
        station_code: 'PS-01',
        station_type: 'PICKING',
        operator_type: 'WORKER',
        status: 'PICKING',
        progress_completed: 4,
        progress_total: 10,
        progress_pct: 40,
      },
      {
        station_id: 'PS-2',
        station_code: 'PS-02',
        station_type: 'PICKING',
        operator_type: 'WORKER',
        status: 'WAITING_FOR_LU',
        progress_completed: 0,
        progress_total: 4,
        progress_pct: 0,
      },
    ],
    shipping_buffer_zone: {
      zone_id: 'ZONE_5_SHIPPING_BUFFER',
      completed_pallets_count: 3,
      total_cases_shipped: 90,
      on_time_pct: 100,
      outbound_pallets: [],
    },
    corridors: {
      CORRIDOR_A_FORWARD: makeCorridor('CORRIDOR_A_FORWARD', {
        active_transit_count: 2,
        in_transit_lus: [
          {
            lu_id: 'LU-1',
            lu_barcode: 'LU-001',
            tpo_id: 'TPO-1',
            tpo_number: 'TPO-001',
            loading_aid_type: 'PALLET',
            is_full_pallet: true,
            is_homogeneous: true,
            item_number: 'SKU-1001',
            pkv_code: 'PKV-1',
            quantity_cases: 40,
            quantity_layers: 4,
            corridor_id: 'CORRIDOR_A_FORWARD',
            source_zone: 'ZONE_1_HIGH_BAY',
            target_zone: 'ZONE_2_REPACKING',
            start_sim_time: 100,
            end_sim_time: 130,
            progress: 0.5,
          },
          {
            lu_id: 'LU-2',
            lu_barcode: 'LU-002',
            tpo_id: 'TPO-1',
            tpo_number: 'TPO-001',
            loading_aid_type: 'PALLET',
            is_full_pallet: true,
            is_homogeneous: true,
            item_number: 'SKU-1001',
            pkv_code: 'PKV-1',
            quantity_cases: 40,
            quantity_layers: 4,
            corridor_id: 'CORRIDOR_A_FORWARD',
            source_zone: 'ZONE_1_HIGH_BAY',
            target_zone: 'ZONE_2_REPACKING',
            start_sim_time: 105,
            end_sim_time: 135,
            progress: 0.4,
          },
        ],
        queued_lus: [
          {
            tpo_id: 'TPO-2',
            tpo_number: 'TPO-002',
            loading_aid_type: 'PALLET',
            item_number: 'SKU-1002',
            quantity_cases: 30,
            source_zone: 'ZONE_1_HIGH_BAY',
            target_zone: 'ZONE_2_REPACKING',
            priority: 1,
            release_time: 120,
          },
        ],
      }),
      CORRIDOR_A_RETURN: makeCorridor('CORRIDOR_A_RETURN', {
        direction: 'RETURN',
      }),
      CORRIDOR_B: makeCorridor('CORRIDOR_B', {
        direction: 'UNIDIRECTIONAL',
        loading_aid_type: 'TRAY',
        queued_lus: [
          {
            tpo_id: 'TPO-3',
            tpo_number: 'TPO-003',
            loading_aid_type: 'TRAY',
            item_number: 'SKU-1001',
            quantity_cases: 12,
            source_zone: 'ZONE_2_REPACKING',
            target_zone: 'ZONE_3_SCP_RESERVE',
            priority: 1,
            release_time: 121,
          },
        ],
      }),
      CORRIDOR_C: makeCorridor('CORRIDOR_C', {
        direction: 'UNIDIRECTIONAL',
        loading_aid_type: 'TRAY',
      }),
      CORRIDOR_D: makeCorridor('CORRIDOR_D', {
        direction: 'UNIDIRECTIONAL',
      }),
    },
    ...overrides,
  };
}

describe('statistics utilities (src/utils/statistics.ts)', () => {
  it('extractSortedSkuKeys gathers deterministically sorted union across current and series points', () => {
    const series: TimelinePoint[] = [
      makePoint(0, { high_bay_pallets_by_item: {} }),
      makePoint(10, {
        high_bay_pallets_by_item: { 'SKU-2002': 5, 'SKU-1001': 12 },
      }),
      makePoint(20, {
        high_bay_pallets_by_item: { 'SKU-1003': 3 },
      }),
    ];

    const keys = extractSortedSkuKeys(
      series,
      { 'SKU-1002': 0, 'SKU-1001': 10 },
      'high_bay_pallets_by_item',
    );

    expect(keys).toEqual(['SKU-1001', 'SKU-1002', 'SKU-1003', 'SKU-2002']);

    // Works without field by uniting both High Bay and SCP Reserve maps
    const mixedSeries: TimelinePoint[] = [
      makePoint(0, {
        high_bay_pallets_by_item: { 'SKU-B': 2 },
        scp_reserve_cases_by_item: { 'SKU-A': 8 },
      }),
    ];
    expect(extractSortedSkuKeys(mixedSeries, { 'SKU-C': 1 })).toEqual([
      'SKU-A',
      'SKU-B',
      'SKU-C',
    ]);
  });

  it('supports 18+ SKUs with distinct initial palette colors and safe wrap-around', () => {
    expect(SKU_SERIES_PALETTE.length).toBeGreaterThanOrEqual(18);
    expect(STATISTIC_SERIES_COLORS.highBayTotal).toBe('#38bdf8');

    const htSkus = [
      'SKU-HT-101',
      'SKU-HT-102',
      'SKU-HT-103',
      'SKU-HT-104',
      'SKU-HT-105',
      'SKU-HT-106',
      'SKU-HT-201',
      'SKU-HT-202',
      'SKU-HT-203',
      'SKU-HT-204',
      'SKU-HT-205',
      'SKU-HT-206',
      'SKU-HT-301',
      'SKU-HT-302',
      'SKU-HT-303',
      'SKU-HT-304',
      'SKU-HT-305',
      'SKU-HT-306',
    ];
    const assigned = htSkus.map((_, idx) => getSkuColor(idx));
    expect(new Set(assigned).size).toBe(18);

    // Safe wrap-around & negative/non-finite index handling
    const wrapped = getSkuColor(25);
    expect(wrapped).toMatch(/^#[0-9a-fA-F]{6}$/);
    expect(wrapped).toBe(SKU_SERIES_PALETTE[25 % SKU_SERIES_PALETTE.length]);
    expect(getSkuColor(-1)).toBe(
      SKU_SERIES_PALETTE[SKU_SERIES_PALETTE.length - 1],
    );
    expect(getSkuColor(Number.NaN)).toBe(SKU_SERIES_PALETTE[0]);
  });

  it('selectNonZeroSkuKeys keeps SKUs active mid-series even if current value is 0', () => {
    const series: TimelinePoint[] = [
      makePoint(0, {
        scp_reserve_cases_by_item: {
          'SKU-1001': 12,
          'SKU-1002': 0,
          'SKU-1003': 0,
        },
      }),
      makePoint(30, {
        scp_reserve_cases_by_item: {
          'SKU-1001': 0,
          'SKU-1002': 24,
          'SKU-1003': 0,
        },
      }),
    ];
    const currentMap = {
      'SKU-1001': 0,
      'SKU-1002': 0,
      'SKU-1003': 0,
      'SKU-1004': 6,
    };
    const allKeys = ['SKU-1001', 'SKU-1002', 'SKU-1003', 'SKU-1004'];

    expect(
      selectNonZeroSkuKeys(
        series,
        currentMap,
        allKeys,
        'scp_reserve_cases_by_item',
      ),
    ).toEqual(['SKU-1001', 'SKU-1002', 'SKU-1004']);
  });

  it('selectTopSkuKeys ranks by peak value descending and tie-breaks alphabetically', () => {
    const series: TimelinePoint[] = [
      makePoint(0, {
        high_bay_pallets_by_item: {
          'SKU-B': 15,
          'SKU-A': 15,
          'SKU-C': 30,
          'SKU-D': 4,
          'SKU-E': 9,
        },
      }),
      makePoint(60, {
        high_bay_pallets_by_item: {
          'SKU-B': 5,
          'SKU-A': 5,
          'SKU-C': 10,
          'SKU-D': 22,
          'SKU-E': 9,
        },
      }),
    ];
    const itemKeys = ['SKU-E', 'SKU-D', 'SKU-C', 'SKU-B', 'SKU-A'];

    expect(
      selectTopSkuKeys(
        series,
        { 'SKU-F': 18 },
        [...itemKeys, 'SKU-F'],
        'high_bay_pallets_by_item',
        4,
      ),
    ).toEqual(['SKU-C', 'SKU-D', 'SKU-F', 'SKU-A']);

    expect(
      selectTopSkuKeys(series, undefined, itemKeys, 'high_bay_pallets_by_item', 0),
    ).toEqual([]);
  });

  it('computeStatisticsTimeDomain handles empty series, single-point t=0, and activeTime ahead of maxSimTime', () => {
    const emptyDomain = computeStatisticsTimeDomain([]);
    expect(emptyDomain.minTime).toBe(0);
    expect(emptyDomain.maxTime).toBe(60);
    expect(emptyDomain.span).toBe(60);
    expect(emptyDomain.ticks).toEqual([0, 10, 20, 30, 40, 50, 60]);

    const genesisDomain = computeStatisticsTimeDomain([makePoint(0)], 0, 0, 0);
    expect(genesisDomain.minTime).toBe(0);
    expect(genesisDomain.maxTime).toBe(60);
    expect(genesisDomain.span).toBe(60);
    expect(Number.isFinite(0 / genesisDomain.span)).toBe(true);

    const liveAheadDomain = computeStatisticsTimeDomain(
      [makePoint(0), makePoint(100), makePoint(240)],
      0,
      240,
      300,
    );
    expect(liveAheadDomain.minTime).toBe(0);
    expect(liveAheadDomain.maxTime).toBe(300);
    expect(liveAheadDomain.span).toBe(300);
    expect(liveAheadDomain.ticks).toEqual([0, 60, 120, 180, 240, 300]);
    expect(formatTimelineTime(300)).toBe('00:05:00');
  });

  it('computeCountYDomain enforces integer ticks and [0, 1] fallback on empty/all-zero series', () => {
    expect(computeCountYDomain([])).toEqual({
      min: 0,
      max: 1,
      ticks: [0, 1],
    });
    expect(computeCountYDomain([0, 0, 0])).toEqual({
      min: 0,
      max: 1,
      ticks: [0, 1],
    });
    expect(computeCountYDomain([Number.NaN, -5])).toEqual({
      min: 0,
      max: 1,
      ticks: [0, 1],
    });

    const smallCounts = computeCountYDomain([0, 3, 7]);
    expect(smallCounts).toEqual({
      min: 0,
      max: 8,
      ticks: [0, 2, 4, 6, 8],
    });

    const mediumCounts = computeCountYDomain([12, 480]);
    expect(mediumCounts).toEqual({
      min: 0,
      max: 500,
      ticks: [0, 100, 200, 300, 400, 500],
    });

    const unitCounts = computeCountYDomain([1, 4]);
    expect(unitCounts).toEqual({
      min: 0,
      max: 4,
      ticks: [0, 1, 2, 3, 4],
    });
  });

  it('findNearestPointIndex binary-searches sorted series cleanly', () => {
    expect(findNearestPointIndex([], 50)).toBe(-1);

    const single = [makePoint(15)];
    expect(findNearestPointIndex(single, 0)).toBe(0);
    expect(findNearestPointIndex(single, 100)).toBe(0);

    const series = [
      makePoint(0),
      makePoint(10),
      makePoint(25),
      makePoint(40),
      makePoint(100),
    ];
    expect(findNearestPointIndex(series, -5)).toBe(0);
    expect(findNearestPointIndex(series, 0)).toBe(0);
    expect(findNearestPointIndex(series, 4)).toBe(0);
    expect(findNearestPointIndex(series, 6)).toBe(1);
    expect(findNearestPointIndex(series, 25)).toBe(2);
    expect(findNearestPointIndex(series, 33)).toBe(3);
    expect(findNearestPointIndex(series, 150)).toBe(4);
  });

  it('buildPolylinePath and buildAreaPath generate valid SVG paths across 0, 1, and N points', () => {
    expect(buildPolylinePath([])).toBe('');
    expect(buildPolylinePath([{ x: 10, y: 20 }])).toBe('M 10.00 20.00');
    expect(
      buildPolylinePath([
        { x: 0, y: 100 },
        { x: 50, y: 40.5 },
        { x: 100, y: 10.25 },
      ]),
    ).toBe('M 0.00 100.00 L 50.00 40.50 L 100.00 10.25');

    expect(buildAreaPath([], 100)).toBe('');
    expect(buildAreaPath([{ x: 10, y: 20 }], 100)).toBe('');
    expect(
      buildAreaPath(
        [
          { x: 0, y: 80 },
          { x: 100, y: 20 },
        ],
        100,
      ),
    ).toBe('M 0.00 80.00 L 100.00 20.00 L 100.00 100.00 L 0.00 100.00 Z');
  });

  it('getPointStatisticNumber and getPointItemCount default missing optional fields to 0', () => {
    const legacyPoint = makePoint(10);
    expect(getPointStatisticNumber(legacyPoint, 'high_bay_pallets_total')).toBe(0);
    expect(getPointStatisticNumber(legacyPoint, 'active_tpos')).toBe(0);
    expect(
      getPointItemCount(legacyPoint, 'high_bay_pallets_by_item', 'SKU-1001'),
    ).toBe(0);

    const populatedPoint = makePoint(20, {
      scp_reserve_cases_total: 144,
      scp_reserve_cases_by_item: { 'SKU-1001': 96 },
    });
    expect(
      getPointStatisticNumber(populatedPoint, 'scp_reserve_cases_total'),
    ).toBe(144);
    expect(
      getPointItemCount(populatedPoint, 'scp_reserve_cases_by_item', 'SKU-1001'),
    ).toBe(96);
    expect(
      getPointItemCount(populatedPoint, 'scp_reserve_cases_by_item', 'SKU-9999'),
    ).toBe(0);
  });

  it('resolveCurrentStatistics handles LIVE snapshot vs statistics priority, REPLAY scrubbing, and fallback', () => {
    const snapshotStats: ExtendedSimulationStatistics = {
      high_bay_pallets_total: 88,
      high_bay_pallets_by_item: { 'SKU-1001': 50, 'SKU-1002': 38 },
      scp_reserve_cases_total: 320,
      scp_reserve_cases_by_item: { 'SKU-1001': 200, 'SKU-1002': 120 },
      active_repacking_stations: 2,
      active_tpos: 4,
      active_picking_stations: 3,
    };

    const apiStats: SimulationStatisticsResponse = {
      profile_id: 'default_warehouse',
      state_id: 'state-1',
      sim_time: 110,
      mode: 'LIVE',
      current: {
        high_bay_pallets_total: 90,
        high_bay_pallets_by_item: { 'SKU-1001': 52, 'SKU-1002': 38 },
        scp_reserve_cases_total: 300,
        scp_reserve_cases_by_item: { 'SKU-1001': 190, 'SKU-1002': 110 },
        active_repacking_stations: 1,
        active_tpos: 2,
        active_picking_stations: 2,
      },
      min_sim_time: 0,
      max_sim_time: 110,
      series: [
        makePoint(0, {
          high_bay_pallets_total: 100,
          high_bay_pallets_by_item: { 'SKU-1001': 60, 'SKU-1002': 40 },
          scp_reserve_cases_total: 100,
          scp_reserve_cases_by_item: { 'SKU-1001': 60, 'SKU-1002': 40 },
          active_repacking_stations: 0,
          active_tpos: 0,
          active_picking_stations: 0,
        }),
        makePoint(60, {
          high_bay_pallets_total: 94,
          high_bay_pallets_by_item: { 'SKU-1001': 55, 'SKU-1002': 39 },
          scp_reserve_cases_total: 250,
          scp_reserve_cases_by_item: { 'SKU-1001': 150, 'SKU-1002': 100 },
          active_repacking_stations: 3,
          active_tpos: 5,
          active_picking_stations: 2,
        }),
      ],
      markers: [],
    };

    // 1. LIVE mode prefers fresher 30Hz snapshot.extended_statistics (sim_time 120 >= 110)
    const liveFresher = resolveCurrentStatistics({
      snapshot: makeSnapshot({ sim_time: 120, extended_statistics: snapshotStats }),
      statistics: apiStats,
      mode: 'LIVE',
      replaySimTime: null,
    });
    expect(liveFresher.source).toBe('snapshot');
    expect(liveFresher.stats).toEqual(snapshotStats);
    expect(liveFresher.effectiveSimTime).toBe(120);

    // 2. LIVE mode falls back to statistics.current when snapshot lacks extended_statistics
    const liveNoExt = resolveCurrentStatistics({
      snapshot: makeSnapshot({ sim_time: 120, extended_statistics: undefined }),
      statistics: apiStats,
      mode: 'LIVE',
      replaySimTime: null,
    });
    expect(liveNoExt.source).toBe('statistics_current');
    expect(liveNoExt.stats).toEqual(apiStats.current);

    // 3. REPLAY mode uses matching REPLAY snapshot when timestamp aligns (< 0.05s)
    const replaySnapMatch = resolveCurrentStatistics({
      snapshot: makeSnapshot({
        mode: 'REPLAY',
        sim_time: 60.02,
        extended_statistics: snapshotStats,
      }),
      statistics: apiStats,
      mode: 'REPLAY',
      replaySimTime: 60.0,
    });
    expect(replaySnapMatch.source).toBe('snapshot');
    expect(replaySnapMatch.stats).toEqual(snapshotStats);
    expect(replaySnapMatch.effectiveSimTime).toBe(60);

    // 4. REPLAY mode falls back to nearest series point when snapshot is lagging or LIVE
    const replayNearest = resolveCurrentStatistics({
      snapshot: makeSnapshot({
        mode: 'LIVE',
        sim_time: 120,
        extended_statistics: snapshotStats,
      }),
      statistics: apiStats,
      mode: 'REPLAY',
      replaySimTime: 58.0,
    });
    expect(replayNearest.source).toBe('series_point');
    expect(replayNearest.effectiveSimTime).toBe(58);
    expect(replayNearest.stats).toEqual({
      high_bay_pallets_total: 94,
      high_bay_pallets_by_item: { 'SKU-1001': 55, 'SKU-1002': 39 },
      scp_reserve_cases_total: 250,
      scp_reserve_cases_by_item: { 'SKU-1001': 150, 'SKU-1002': 100 },
      active_repacking_stations: 3,
      active_tpos: 5,
      active_picking_stations: 2,
    });

    // 5. Legacy snapshot fallback derives counts cleanly when extended_statistics & statistics are absent
    const fallbackOnly = resolveCurrentStatistics({
      snapshot: makeSnapshot({ extended_statistics: undefined }),
      statistics: null,
      mode: 'LIVE',
      replaySimTime: null,
    });
    expect(fallbackOnly.source).toBe('fallback');
    expect(fallbackOnly.stats).toEqual({
      high_bay_pallets_total: 42,
      high_bay_pallets_by_item: { 'SKU-1001': 25, 'SKU-1002': 17 },
      scp_reserve_cases_total: 240,
      scp_reserve_cases_by_item: { 'SKU-1001': 160, 'SKU-1002': 80 },
      active_repacking_stations: 1, // RS-01 REPACKING; RS-02 IDLE
      active_tpos: 3, // unique TPO-1, TPO-2, TPO-3
      active_picking_stations: 2, // PS-01 PICKING, PS-02 WAITING_FOR_LU
    });

    // Null snapshot fallback returns safe zeros
    expect(deriveSnapshotFallbackStatistics(null)).toEqual({
      high_bay_pallets_total: 0,
      high_bay_pallets_by_item: {},
      scp_reserve_cases_total: 0,
      scp_reserve_cases_by_item: {},
      active_repacking_stations: 0,
      active_tpos: 0,
      active_picking_stations: 0,
    });
  });
});
