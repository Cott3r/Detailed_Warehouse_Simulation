import type {
  ExtendedSimulationStatistics,
  SimMode,
  SimulationStatisticsResponse,
  TimelinePoint,
  WarehouseSnapshotPayload,
} from '../types/warehouse';
import { formatTimelineTime } from './orderTimeline';

export { formatTimelineTime };

export const SKU_SERIES_PALETTE: readonly string[] = [
  '#38bdf8', // sky-400
  '#34d399', // emerald-400
  '#f59e0b', // amber-500
  '#a78bfa', // violet-400
  '#fb7185', // rose-400
  '#2dd4bf', // teal-400
  '#fb923c', // orange-400
  '#818cf8', // indigo-400
  '#a3e635', // lime-400
  '#e879f9', // fuchsia-400
  '#22d3ee', // cyan-400
  '#facc15', // yellow-400
  '#f472b6', // pink-400
  '#60a5fa', // blue-400
  '#4ade80', // green-400
  '#f87171', // red-400
  '#c084fc', // purple-400
  '#fbbf24', // amber-400
  '#26a69a', // deep-teal
  '#94a3b8', // slate-400
] as const;

export const STATISTIC_SERIES_COLORS = {
  highBayTotal: '#38bdf8',
  scpCasesTotal: '#34d399',
  activeRepacking: '#f59e0b',
  activePicking: '#a78bfa',
  activeTpos: '#2dd4bf',
} as const;

export interface TimeDomain {
  minTime: number;
  maxTime: number;
  span: number;
  ticks: number[];
}

export interface CountYDomain {
  min: number;
  max: number;
  ticks: number[];
}

export type ItemSeriesField =
  | 'high_bay_pallets_by_item'
  | 'scp_reserve_cases_by_item';

export type StatisticNumericField =
  | 'high_bay_pallets_total'
  | 'scp_reserve_cases_total'
  | 'active_repacking_stations'
  | 'active_tpos'
  | 'active_picking_stations';

export interface ResolvedStatisticsResult {
  stats: ExtendedSimulationStatistics;
  source: 'snapshot' | 'statistics_current' | 'series_point' | 'fallback';
  effectiveSimTime: number;
}

const TIME_TICK_STEPS: readonly number[] = [
  1,
  2,
  5,
  10,
  30,
  60,
  120,
  300,
  600,
  1800,
  3600,
  7200,
  14400,
  28800,
  86400,
];

const COUNT_Y_STEPS: readonly number[] = [
  1,
  2,
  5,
  10,
  20,
  25,
  50,
  100,
  200,
  250,
  500,
  1000,
  2000,
  5000,
  10000,
  20000,
  50000,
  100000,
];

function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function normalizeZero(value: number): number {
  return Object.is(value, -0) || Math.abs(value) < 1e-9 ? 0 : value;
}

function collectMapKeys(target: Set<string>, map: unknown): void {
  if (!isRecord(map)) {
    return;
  }
  for (const key of Object.keys(map)) {
    if (key.length > 0) {
      target.add(key);
    }
  }
}

/**
 * Gathers the deterministically sorted union of SKU keys across an optional
 * current map and all TimelinePoint item maps.
 */
export function extractSortedSkuKeys(
  series: TimelinePoint[],
  currentMap?: Record<string, number>,
  field?: ItemSeriesField,
): string[] {
  const keys = new Set<string>();
  collectMapKeys(keys, currentMap);

  for (const point of series) {
    if (!point || typeof point !== 'object') {
      continue;
    }
    if (field) {
      collectMapKeys(keys, point[field]);
    } else {
      collectMapKeys(keys, point.high_bay_pallets_by_item);
      collectMapKeys(keys, point.scp_reserve_cases_by_item);
    }
  }

  return Array.from(keys).sort((a, b) => a.localeCompare(b));
}

/**
 * Deterministic color lookup with safe wrap-around for arbitrary SKU counts.
 */
export function getSkuColor(index: number): string {
  const len = SKU_SERIES_PALETTE.length;
  const safeIndex = Number.isFinite(index) ? Math.trunc(index) : 0;
  return SKU_SERIES_PALETTE[((safeIndex % len) + len) % len];
}

/**
 * Filters itemKeys to those with at least one strictly positive (> 0) count in
 * currentMap or anywhere across the provided series.
 */
export function selectNonZeroSkuKeys(
  series: TimelinePoint[],
  currentMap: Record<string, number> | undefined,
  itemKeys: string[],
  field: ItemSeriesField,
): string[] {
  return itemKeys.filter((itemKey) => {
    if (isRecord(currentMap)) {
      const currentVal = currentMap[itemKey];
      if (isFiniteNumber(currentVal) && currentVal > 0) {
        return true;
      }
    }
    for (const point of series) {
      const pointMap = point?.[field];
      if (isRecord(pointMap)) {
        const val = pointMap[itemKey];
        if (isFiniteNumber(val) && val > 0) {
          return true;
        }
      }
    }
    return false;
  });
}

/**
 * Ranks SKUs by maximum observed value across currentMap and series descending
 * (tie-breaking alphabetically) and returns up to `limit` SKU keys.
 */
export function selectTopSkuKeys(
  series: TimelinePoint[],
  currentMap: Record<string, number> | undefined,
  itemKeys: string[],
  field: ItemSeriesField,
  limit = 5,
): string[] {
  const safeLimit = Number.isFinite(limit) ? Math.max(0, Math.floor(limit)) : 0;
  if (safeLimit === 0 || itemKeys.length === 0) {
    return [];
  }

  const maxByItem = new Map<string, number>();
  for (const itemKey of itemKeys) {
    let peak = 0;
    if (isRecord(currentMap)) {
      const curVal = currentMap[itemKey];
      if (isFiniteNumber(curVal) && curVal > peak) {
        peak = curVal;
      }
    }
    for (const point of series) {
      const pointMap = point?.[field];
      if (isRecord(pointMap)) {
        const val = pointMap[itemKey];
        if (isFiniteNumber(val) && val > peak) {
          peak = val;
        }
      }
    }
    maxByItem.set(itemKey, peak);
  }

  const uniqueKeys = Array.from(new Set(itemKeys));
  uniqueKeys.sort((a, b) => {
    const diff = (maxByItem.get(b) ?? 0) - (maxByItem.get(a) ?? 0);
    return diff !== 0 ? diff : a.localeCompare(b);
  });

  return uniqueKeys.slice(0, safeLimit);
}

function buildTimeTicksForStep(
  minTime: number,
  maxTime: number,
  step: number,
): number[] {
  const startIndex = Math.ceil((minTime - 1e-9) / step);
  const endIndex = Math.floor((maxTime + 1e-9) / step);
  const ticks: number[] = [];
  for (let idx = startIndex; idx <= endIndex; idx += 1) {
    ticks.push(normalizeZero(idx * step));
  }
  return ticks;
}

/**
 * Computes NaN-safe continuous simulation time bounds and clean axis ticks.
 * Guarantees span >= 60 when rawMax <= minTime (e.g. empty series or single t=0 point)
 * and span >= 1 in all cases so x-scaling never divides by zero.
 */
export function computeStatisticsTimeDomain(
  series: TimelinePoint[],
  minSimTime?: number | null,
  maxSimTime?: number | null,
  activeTime?: number | null,
): TimeDomain {
  let firstSeriesTime: number | null = null;
  let lastSeriesTime: number | null = null;

  for (const point of series) {
    if (point && isFiniteNumber(point.sim_time)) {
      if (firstSeriesTime === null || point.sim_time < firstSeriesTime) {
        firstSeriesTime = point.sim_time;
      }
      if (lastSeriesTime === null || point.sim_time > lastSeriesTime) {
        lastSeriesTime = point.sim_time;
      }
    }
  }

  let minTime = 0;
  let hasMin = false;
  if (isFiniteNumber(minSimTime)) {
    minTime = minSimTime;
    hasMin = true;
  }
  if (firstSeriesTime !== null) {
    minTime = hasMin ? Math.min(minTime, firstSeriesTime) : firstSeriesTime;
    hasMin = true;
  }
  if (!hasMin) {
    minTime = 0;
  }

  let rawMax = minTime;
  if (isFiniteNumber(maxSimTime) && maxSimTime > rawMax) {
    rawMax = maxSimTime;
  }
  if (isFiniteNumber(activeTime) && activeTime > rawMax) {
    rawMax = activeTime;
  }
  if (lastSeriesTime !== null && lastSeriesTime > rawMax) {
    rawMax = lastSeriesTime;
  }

  let maxTime: number;
  if (rawMax <= minTime) {
    maxTime = minTime + 60;
  } else {
    maxTime = Math.max(rawMax, minTime + 1);
  }

  const span = Math.max(maxTime - minTime, 1);

  let ticks: number[] = [];
  for (const step of TIME_TICK_STEPS) {
    ticks = buildTimeTicksForStep(minTime, maxTime, step);
    if (ticks.length <= 7) {
      break;
    }
  }

  if (ticks.length > 7) {
    let dynamicStep = TIME_TICK_STEPS[TIME_TICK_STEPS.length - 1] * 2;
    while (ticks.length > 7) {
      ticks = buildTimeTicksForStep(minTime, maxTime, dynamicStep);
      dynamicStep *= 2;
    }
  }

  if (ticks.length === 0) {
    ticks = [normalizeZero(minTime), normalizeZero(maxTime)];
  }

  return {
    minTime: normalizeZero(minTime),
    maxTime: normalizeZero(maxTime),
    span,
    ticks,
  };
}

/**
 * Computes integer-friendly Y-axis bounds and ticks for discrete count metrics
 * (pallets, cases, stations, TPOs), clamping all-zero/empty inputs to [0, 1].
 */
export function computeCountYDomain(values: number[]): CountYDomain {
  let rawMax = 0;
  for (const val of values) {
    if (isFiniteNumber(val) && val >= 0 && val > rawMax) {
      rawMax = val;
    }
  }

  if (rawMax === 0) {
    return {
      min: 0,
      max: 1,
      ticks: [0, 1],
    };
  }

  let chosenStep = COUNT_Y_STEPS[COUNT_Y_STEPS.length - 1];
  let found = false;
  for (const step of COUNT_Y_STEPS) {
    if (Math.ceil(rawMax / step) <= 5) {
      chosenStep = step;
      found = true;
      break;
    }
  }

  if (!found) {
    const roughStep = Math.ceil(rawMax / 5);
    const magnitude = Math.pow(10, Math.floor(Math.log10(roughStep)));
    chosenStep = Math.ceil(roughStep / magnitude) * magnitude;
  }

  const intervals = Math.max(1, Math.ceil(rawMax / chosenStep));
  const max = chosenStep * intervals;
  const ticks: number[] = [];
  for (let idx = 0; idx <= intervals; idx += 1) {
    ticks.push(idx * chosenStep);
  }

  return {
    min: 0,
    max,
    ticks,
  };
}

function formatCoord(value: number): string {
  return normalizeZero(value).toFixed(2);
}

/**
 * Generates an SVG polyline path string (`M x y` for 1 point, `M ... L ...` for 2+).
 */
export function buildPolylinePath(
  coords: Array<{ x: number; y: number }>,
): string {
  const valid = coords.filter(
    (coord) => isFiniteNumber(coord.x) && isFiniteNumber(coord.y),
  );
  if (valid.length === 0) {
    return '';
  }
  const commands = valid.map(
    (coord, index) =>
      `${index === 0 ? 'M' : 'L'} ${formatCoord(coord.x)} ${formatCoord(coord.y)}`,
  );
  return commands.join(' ');
}

/**
 * Generates a closed SVG area polygon path down to baselineY (or "" for < 2 points).
 */
export function buildAreaPath(
  coords: Array<{ x: number; y: number }>,
  baselineY: number,
): string {
  if (!isFiniteNumber(baselineY)) {
    return '';
  }
  const valid = coords.filter(
    (coord) => isFiniteNumber(coord.x) && isFiniteNumber(coord.y),
  );
  if (valid.length < 2) {
    return '';
  }
  const linePath = buildPolylinePath(valid);
  const firstX = formatCoord(valid[0].x);
  const lastX = formatCoord(valid[valid.length - 1].x);
  const base = formatCoord(baselineY);
  return `${linePath} L ${lastX} ${base} L ${firstX} ${base} Z`;
}

/**
 * Binary-searches a sorted TimelinePoint array for the nearest point to targetSimTime.
 */
export function findNearestPointIndex(
  series: TimelinePoint[],
  targetSimTime: number,
): number {
  if (series.length === 0) {
    return -1;
  }
  if (series.length === 1 || !isFiniteNumber(targetSimTime)) {
    return 0;
  }
  if (targetSimTime <= series[0].sim_time) {
    return 0;
  }
  const lastIndex = series.length - 1;
  if (targetSimTime >= series[lastIndex].sim_time) {
    return lastIndex;
  }

  let lo = 0;
  let hi = lastIndex;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    const midTime = series[mid].sim_time;
    if (midTime === targetSimTime) {
      return mid;
    }
    if (midTime < targetSimTime) {
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }

  if (lo <= 0) {
    return 0;
  }
  if (lo >= series.length) {
    return lastIndex;
  }

  const distBefore = Math.abs(targetSimTime - series[lo - 1].sim_time);
  const distAfter = Math.abs(series[lo].sim_time - targetSimTime);
  return distBefore <= distAfter ? lo - 1 : lo;
}

/**
 * Safely reads a numeric extended statistic field from a TimelinePoint.
 */
export function getPointStatisticNumber(
  point: TimelinePoint,
  key: StatisticNumericField,
): number {
  const val = point?.[key];
  return isFiniteNumber(val) ? val : 0;
}

/**
 * Safely reads a SKU count from a TimelinePoint item map.
 */
export function getPointItemCount(
  point: TimelinePoint,
  field: ItemSeriesField,
  itemNumber: string,
): number {
  const map = point?.[field];
  if (!isRecord(map)) {
    return 0;
  }
  const val = map[itemNumber];
  return isFiniteNumber(val) ? val : 0;
}

function buildEmptyStatistics(): ExtendedSimulationStatistics {
  return {
    high_bay_pallets_total: 0,
    high_bay_pallets_by_item: {},
    scp_reserve_cases_total: 0,
    scp_reserve_cases_by_item: {},
    active_repacking_stations: 0,
    active_tpos: 0,
    active_picking_stations: 0,
  };
}

/**
 * Derives ExtendedSimulationStatistics safely from a legacy/partial
 * WarehouseSnapshotPayload when snapshot.extended_statistics is omitted.
 */
export function deriveSnapshotFallbackStatistics(
  snapshot: WarehouseSnapshotPayload | null,
): ExtendedSimulationStatistics {
  if (!snapshot) {
    return buildEmptyStatistics();
  }

  const highBayByItem: Record<string, number> = {};
  let highBayMapSum = 0;
  for (const sku of snapshot.high_bay_zone?.sku_breakdown ?? []) {
    if (sku && typeof sku.item_number === 'string' && sku.item_number.length > 0) {
      const count = isFiniteNumber(sku.pallet_count) ? sku.pallet_count : 0;
      highBayByItem[sku.item_number] =
        (highBayByItem[sku.item_number] ?? 0) + count;
      highBayMapSum += count;
    }
  }
  const highBayTotal = isFiniteNumber(snapshot.high_bay_zone?.total_pallets)
    ? snapshot.high_bay_zone.total_pallets
    : highBayMapSum;

  const scpCasesByItem: Record<string, number> = {};
  let scpCasesMapSum = 0;
  const rawCaseCounts = snapshot.scp_reserve_zone?.sku_case_counts;
  if (isRecord(rawCaseCounts)) {
    for (const [itemNumber, count] of Object.entries(rawCaseCounts)) {
      if (itemNumber.length > 0 && isFiniteNumber(count)) {
        scpCasesByItem[itemNumber] = count;
        scpCasesMapSum += count;
      }
    }
  }
  const scpCasesTotal = isFiniteNumber(snapshot.scp_reserve_zone?.total_cases)
    ? snapshot.scp_reserve_zone.total_cases
    : scpCasesMapSum;

  const activeRepacking = (snapshot.repacking_stations ?? []).filter(
    (station) => station && station.status !== 'IDLE',
  ).length;
  const activePicking = (snapshot.picking_stations ?? []).filter(
    (station) => station && station.status !== 'IDLE',
  ).length;

  const activeTpoIds = new Set<string>();
  for (const corridor of Object.values(snapshot.corridors ?? {})) {
    if (!corridor || typeof corridor !== 'object') {
      continue;
    }
    for (const lu of corridor.in_transit_lus ?? []) {
      if (lu && typeof lu.tpo_id === 'string' && lu.tpo_id.length > 0) {
        activeTpoIds.add(lu.tpo_id);
      }
    }
    for (const lu of corridor.queued_lus ?? []) {
      if (lu && typeof lu.tpo_id === 'string' && lu.tpo_id.length > 0) {
        activeTpoIds.add(lu.tpo_id);
      }
    }
  }

  return {
    high_bay_pallets_total: highBayTotal,
    high_bay_pallets_by_item: highBayByItem,
    scp_reserve_cases_total: scpCasesTotal,
    scp_reserve_cases_by_item: scpCasesByItem,
    active_repacking_stations: activeRepacking,
    active_tpos: activeTpoIds.size,
    active_picking_stations: activePicking,
  };
}

function buildStatisticsFromSeriesPoint(
  point: TimelinePoint,
): ExtendedSimulationStatistics {
  const highBayByItem: Record<string, number> = {};
  if (isRecord(point.high_bay_pallets_by_item)) {
    for (const [key, val] of Object.entries(point.high_bay_pallets_by_item)) {
      if (isFiniteNumber(val)) {
        highBayByItem[key] = val;
      }
    }
  }

  const scpCasesByItem: Record<string, number> = {};
  if (isRecord(point.scp_reserve_cases_by_item)) {
    for (const [key, val] of Object.entries(point.scp_reserve_cases_by_item)) {
      if (isFiniteNumber(val)) {
        scpCasesByItem[key] = val;
      }
    }
  }

  return {
    high_bay_pallets_total: getPointStatisticNumber(
      point,
      'high_bay_pallets_total',
    ),
    high_bay_pallets_by_item: highBayByItem,
    scp_reserve_cases_total: getPointStatisticNumber(
      point,
      'scp_reserve_cases_total',
    ),
    scp_reserve_cases_by_item: scpCasesByItem,
    active_repacking_stations: getPointStatisticNumber(
      point,
      'active_repacking_stations',
    ),
    active_tpos: getPointStatisticNumber(point, 'active_tpos'),
    active_picking_stations: getPointStatisticNumber(
      point,
      'active_picking_stations',
    ),
  };
}

/**
 * Resolves the active point-in-time ExtendedSimulationStatistics for both LIVE
 * (~30 Hz snapshot priority) and REPLAY (scrubbed snapshot or nearest series point) modes.
 */
export function resolveCurrentStatistics(params: {
  snapshot: WarehouseSnapshotPayload | null;
  statistics: SimulationStatisticsResponse | null;
  mode: SimMode;
  replaySimTime: number | null;
}): ResolvedStatisticsResult {
  const { snapshot, statistics, mode, replaySimTime } = params;

  const rawEffectiveTime =
    mode === 'REPLAY'
      ? (replaySimTime ?? snapshot?.sim_time ?? statistics?.sim_time ?? 0)
      : (snapshot?.sim_time ?? statistics?.sim_time ?? 0);
  const effectiveSimTime = isFiniteNumber(rawEffectiveTime)
    ? rawEffectiveTime
    : 0;

  if (mode === 'LIVE') {
    if (
      snapshot?.extended_statistics &&
      (!statistics ||
        (isFiniteNumber(snapshot.sim_time) ? snapshot.sim_time : 0) >=
          (isFiniteNumber(statistics.sim_time) ? statistics.sim_time : 0))
    ) {
      return {
        stats: snapshot.extended_statistics,
        source: 'snapshot',
        effectiveSimTime,
      };
    }

    if (statistics?.current) {
      return {
        stats: statistics.current,
        source: 'statistics_current',
        effectiveSimTime,
      };
    }

    return {
      stats: deriveSnapshotFallbackStatistics(snapshot),
      source: 'fallback',
      effectiveSimTime,
    };
  }

  // REPLAY mode
  if (
    snapshot?.extended_statistics &&
    snapshot.mode === 'REPLAY' &&
    isFiniteNumber(snapshot.sim_time) &&
    Math.abs(snapshot.sim_time - effectiveSimTime) < 0.05
  ) {
    return {
      stats: snapshot.extended_statistics,
      source: 'snapshot',
      effectiveSimTime,
    };
  }

  if (statistics?.series && statistics.series.length > 0) {
    const nearestIdx = findNearestPointIndex(
      statistics.series,
      effectiveSimTime,
    );
    if (nearestIdx >= 0) {
      return {
        stats: buildStatisticsFromSeriesPoint(statistics.series[nearestIdx]),
        source: 'series_point',
        effectiveSimTime,
      };
    }
  }

  if (statistics?.current) {
    return {
      stats: statistics.current,
      source: 'statistics_current',
      effectiveSimTime,
    };
  }

  if (snapshot?.extended_statistics) {
    return {
      stats: snapshot.extended_statistics,
      source: 'snapshot',
      effectiveSimTime,
    };
  }

  return {
    stats: deriveSnapshotFallbackStatistics(snapshot),
    source: 'fallback',
    effectiveSimTime,
  };
}
