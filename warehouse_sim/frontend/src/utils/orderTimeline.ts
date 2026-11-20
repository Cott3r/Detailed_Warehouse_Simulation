import type {
  OrderLifecycleStage,
  OrderTimelineItem,
  OrderTimelineStage,
} from '../types/warehouse';

export interface StageVisualMeta {
  label: string;
  shortLabel: string;
  barClass: string;
  badgeClass: string;
  dotColor: string;
}

export const STAGE_VISUAL_META: Record<OrderLifecycleStage, StageVisualMeta> = {
  PLANNED: {
    label: 'Planned',
    shortLabel: 'Plan',
    barClass: 'bg-slate-600/80 border-slate-400/70 text-slate-100',
    badgeClass: 'border-slate-700 bg-slate-950/80 text-slate-300',
    dotColor: '#94a3b8',
  },
  REPACKING: {
    label: 'Repacking/Stock Prep',
    shortLabel: 'Repack',
    barClass: 'bg-amber-500/80 border-amber-400/80 text-amber-950',
    badgeClass: 'border-amber-600/40 bg-amber-950/40 text-amber-300',
    dotColor: '#f59e0b',
  },
  PICKING: {
    label: 'Picking',
    shortLabel: 'Pick',
    barClass: 'bg-sky-500/80 border-sky-400/80 text-sky-950',
    badgeClass: 'border-sky-600/40 bg-sky-950/40 text-sky-300',
    dotColor: '#38bdf8',
  },
  SHIPPING: {
    label: 'Shipping',
    shortLabel: 'Ship',
    barClass: 'bg-teal-500/80 border-teal-400/80 text-teal-950',
    badgeClass: 'border-teal-600/40 bg-teal-950/40 text-teal-300',
    dotColor: '#2dd4bf',
  },
  SHIPPED: {
    label: 'Shipped',
    shortLabel: 'Done',
    barClass: 'bg-emerald-500/85 border-emerald-400/80 text-emerald-950',
    badgeClass: 'border-emerald-600/40 bg-emerald-950/40 text-emerald-300',
    dotColor: '#10b981',
  },
  BLOCKED: {
    label: 'Blocked',
    shortLabel: 'Blocked',
    barClass: 'bg-rose-500/85 border-rose-400/80 text-rose-50',
    badgeClass: 'border-rose-600/40 bg-rose-950/40 text-rose-300',
    dotColor: '#f43f5e',
  },
};

export interface TimelineBounds {
  minTime: number;
  maxTime: number;
  span: number;
  ticks: number[];
}

export type StageSegmentGeometry =
  | { visible: false }
  | {
      visible: true;
      leftPct: number;
      widthPct: number;
      isZeroDuration: boolean;
      minWidthPx: number;
      startSimTime: number;
      endSimTime: number;
    };

const NICE_TICK_STEPS = [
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
] as const;

const SUB_MINUTE_STEPS = [1, 2, 5] as const;

function buildTicksForStep(minTime: number, maxTime: number, step: number): number[] {
  const startIndex = Math.ceil((minTime - 1e-9) / step);
  const endIndex = Math.floor((maxTime + 1e-9) / step);
  const ticks: number[] = [];
  for (let idx = startIndex; idx <= endIndex; idx++) {
    const tick = idx * step;
    ticks.push(tick === 0 ? 0 : tick);
  }
  return ticks;
}

function selectAxisTicks(minTime: number, maxTime: number, span: number): number[] {
  const candidates: readonly number[] =
    span < 40 ? [...SUB_MINUTE_STEPS, ...NICE_TICK_STEPS] : NICE_TICK_STEPS;

  let chosenTicks: number[] = [];
  for (const step of candidates) {
    const ticks = buildTicksForStep(minTime, maxTime, step);
    chosenTicks = ticks;
    if (ticks.length <= 8) {
      break;
    }
  }

  if (chosenTicks.length === 0) {
    return [minTime, maxTime];
  }

  return chosenTicks;
}

/**
 * Computes NaN-safe continuous sim_time axis bounds and rounded tick intervals
 * across all orders, lifecycle stages, SLA deadlines, and currentSimTime.
 */
export function computeTimelineBounds(
  orders: OrderTimelineItem[],
  currentSimTime: number,
): TimelineBounds {
  const timestamps: number[] = [];
  const pushFinite = (value: number | null | undefined) => {
    if (typeof value === 'number' && Number.isFinite(value)) {
      timestamps.push(value);
    }
  };

  pushFinite(currentSimTime);
  if (timestamps.length === 0) {
    timestamps.push(0);
  }

  for (const order of orders) {
    pushFinite(order.created_sim_time);
    pushFinite(order.planned_start_time);
    pushFinite(order.planned_finish_time);
    pushFinite(order.latest_finish_time);
    pushFinite(order.actual_start_time);
    pushFinite(order.actual_finish_time);
    pushFinite(order.shipped_sim_time);

    for (const stage of order.stages) {
      pushFinite(stage.start_sim_time);
      pushFinite(stage.end_sim_time);
    }
  }

  const rawMin = Math.min(...timestamps);
  const rawMax = Math.max(...timestamps);

  const minTime = rawMin;
  let maxTime: number;

  if (rawMax <= rawMin) {
    maxTime = rawMin + 60;
  } else {
    const rawSpan = rawMax - rawMin;
    maxTime = orders.length > 0 ? rawMax + rawSpan * 0.03 : rawMax;
  }

  const span = Math.max(maxTime - minTime, 1);
  if (maxTime - minTime < 1) {
    maxTime = minTime + span;
  }

  const ticks = selectAxisTicks(minTime, maxTime, span);

  return {
    minTime,
    maxTime,
    span,
    ticks,
  };
}

/**
 * Formats a simulation timestamp in seconds as HH:MM:SS, safely clamping
 * negative or non-finite values to 00:00:00.
 */
export function formatTimelineTime(seconds: number): string {
  const totalSeconds =
    Number.isFinite(seconds) && seconds > 0 ? Math.floor(seconds) : 0;
  const hrs = Math.floor(totalSeconds / 3600);
  const mins = Math.floor((totalSeconds % 3600) / 60);
  const secs = totalSeconds % 60;
  return `${hrs.toString().padStart(2, '0')}:${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
}

/**
 * Formats a stage or order duration in seconds into a compact human string.
 */
export function formatDuration(seconds?: number | null): string {
  if (seconds == null || !Number.isFinite(seconds)) {
    return '--';
  }
  const rounded = Math.round(Math.max(0, seconds));
  if (rounded < 60) {
    return `${rounded.toFixed(0)}s`;
  }
  if (rounded < 3600) {
    const mins = Math.floor(rounded / 60);
    const secs = rounded % 60;
    return `${mins}m ${secs}s`;
  }
  const hrs = Math.floor(rounded / 3600);
  const mins = Math.floor((rounded % 3600) / 60);
  return `${hrs}h ${mins}m`;
}

/**
 * Maps a sim_time coordinate into a clamped [0, 100] horizontal percentage.
 */
export function timeToPercent(simTime: number, bounds: TimelineBounds): number {
  if (!Number.isFinite(simTime)) {
    return 0;
  }
  const span = Math.max(bounds.span, bounds.maxTime - bounds.minTime, 1);
  const pct = ((simTime - bounds.minTime) / span) * 100;
  if (!Number.isFinite(pct)) {
    return 0;
  }
  return Math.max(0, Math.min(100, pct));
}

/**
 * Computes bar positioning and visibility metadata for a single PIO lifecycle stage.
 */
export function computeStageSegmentStyle(
  stage: OrderTimelineStage,
  bounds: TimelineBounds,
  currentSimTime: number,
): StageSegmentGeometry {
  if (
    stage.status === 'PENDING' ||
    stage.start_sim_time == null ||
    !Number.isFinite(stage.start_sim_time)
  ) {
    return { visible: false };
  }

  const startSimTime = stage.start_sim_time;
  const safeCurrent = Number.isFinite(currentSimTime)
    ? currentSimTime
    : startSimTime;

  // Both open-ended BLOCKED intervals and in-progress stages extend to currentSimTime.
  const endSimTime =
    stage.end_sim_time != null && Number.isFinite(stage.end_sim_time)
      ? Math.max(startSimTime, stage.end_sim_time)
      : Math.max(startSimTime, safeCurrent);

  const isZeroDuration = Math.abs(endSimTime - startSimTime) < 1e-6;
  const leftPct = timeToPercent(startSimTime, bounds);
  const rightPct = timeToPercent(endSimTime, bounds);
  const widthPct = Math.max(0, Math.min(100 - leftPct, rightPct - leftPct));
  const minWidthPx = isZeroDuration ? 6 : 4;

  return {
    visible: true,
    leftPct,
    widthPct,
    isZeroDuration,
    minWidthPx,
    startSimTime,
    endSimTime,
  };
}

/**
 * Filters orders by trimmed case-insensitive match against PIO number or target station code.
 */
export function filterOrdersForDisplay(
  orders: OrderTimelineItem[],
  searchQuery: string,
): OrderTimelineItem[] {
  const normalized = searchQuery.trim().toLowerCase();
  if (!normalized) {
    return orders;
  }
  return orders.filter((order) => {
    const pioMatch = order.pio_number.toLowerCase().includes(normalized);
    const stationMatch = (order.target_station_code ?? '')
      .toLowerCase()
      .includes(normalized);
    return pioMatch || stationMatch;
  });
}

export const STAGE_LANE_ORDER: readonly OrderLifecycleStage[] = [
  'PLANNED',
  'REPACKING',
  'PICKING',
  'SHIPPING',
  'SHIPPED',
  'BLOCKED',
];

export const SUB_LANE_HEIGHT_PX = 24;
export const SUB_LANE_GAP_PX = 4;
export const ROW_VERTICAL_PADDING_PX = 8;
export const MIN_ROW_HEIGHT_PX = 52;

export interface OrderTimelineStageLane {
  stage: OrderTimelineStage;
  segment: Extract<StageSegmentGeometry, { visible: true }>;
  laneIndex: number;
  topPx: number;
  heightPx: number;
  occurrenceIndex: number;
  stageInstanceCount: number;
  instanceKey: string;
  reactKey: string;
  testId: string;
  barLabel: string;
}

export interface OrderRowLaneLayout {
  lanes: OrderTimelineStageLane[];
  laneCount: number;
  rowHeightPx: number;
}

function getStageOrderIndex(stageType: OrderLifecycleStage): number {
  const index = STAGE_LANE_ORDER.indexOf(stageType);
  return index === -1 ? STAGE_LANE_ORDER.length : index;
}

/**
 * Generates deterministic data-testid values for stage bars while preserving
 * the legacy test ID format whenever a stage type has at most one instance.
 */
export function getStageBarTestId(
  pioNumber: string,
  stage: OrderTimelineStage,
  occurrenceIndex: number,
  stageInstanceCount: number,
): string {
  const baseTestId = `order-stage-bar-${pioNumber}-${stage.stage}`;
  if (stageInstanceCount <= 1) {
    return baseTestId;
  }
  const instanceSuffix = stage.instance_id?.trim() || String(occurrenceIndex + 1);
  return `${baseTestId}-${instanceSuffix}`;
}

/**
 * Computes deterministic non-overlapping vertical sub-lane placements and
 * synchronized row heights for every visible stage and stage instance on a PIO.
 */
export function computeOrderRowLayout(
  order: OrderTimelineItem,
  bounds: TimelineBounds,
  currentSimTime: number,
): OrderRowLaneLayout {
  const visibleEntries: Array<{
    stage: OrderTimelineStage;
    segment: Extract<StageSegmentGeometry, { visible: true }>;
    originalIndex: number;
  }> = [];

  order.stages.forEach((stage, originalIndex) => {
    const segment = computeStageSegmentStyle(stage, bounds, currentSimTime);
    if (segment.visible) {
      visibleEntries.push({ stage, segment, originalIndex });
    }
  });

  visibleEntries.sort((a, b) => {
    const orderDiff =
      getStageOrderIndex(a.stage.stage) - getStageOrderIndex(b.stage.stage);
    return orderDiff !== 0 ? orderDiff : a.originalIndex - b.originalIndex;
  });

  const stageCounts = new Map<OrderLifecycleStage, number>();
  for (const entry of visibleEntries) {
    stageCounts.set(
      entry.stage.stage,
      (stageCounts.get(entry.stage.stage) ?? 0) + 1,
    );
  }

  const laneCount = visibleEntries.length;
  const contentHeight =
    laneCount > 0
      ? laneCount * SUB_LANE_HEIGHT_PX + (laneCount - 1) * SUB_LANE_GAP_PX
      : 0;
  const rowHeightPx = Math.max(
    MIN_ROW_HEIGHT_PX,
    ROW_VERTICAL_PADDING_PX * 2 + contentHeight,
  );
  const startOffsetPx =
    laneCount > 0
      ? Math.round((rowHeightPx - contentHeight) / 2)
      : ROW_VERTICAL_PADDING_PX;

  const occurrenceCounters = new Map<OrderLifecycleStage, number>();
  const seenReactKeys = new Set<string>();
  const seenTestIds = new Set<string>();

  const lanes: OrderTimelineStageLane[] = visibleEntries.map((entry, laneIndex) => {
    const { stage, segment } = entry;
    const stageType = stage.stage;
    const occurrenceIndex = occurrenceCounters.get(stageType) ?? 0;
    occurrenceCounters.set(stageType, occurrenceIndex + 1);

    const stageInstanceCount = stageCounts.get(stageType) ?? 1;
    const normalizedInstanceId = stage.instance_id?.trim() || null;
    const instanceKey = normalizedInstanceId ?? String(occurrenceIndex + 1);

    const baseReactKey = `${order.pio_id}-${stageType}-${normalizedInstanceId ?? occurrenceIndex}`;
    const reactKey = seenReactKeys.has(baseReactKey)
      ? `${baseReactKey}-${laneIndex}`
      : baseReactKey;
    seenReactKeys.add(reactKey);

    const rawTestId = getStageBarTestId(
      order.pio_number,
      stage,
      occurrenceIndex,
      stageInstanceCount,
    );
    const testId = seenTestIds.has(rawTestId)
      ? `${rawTestId}-${laneIndex}`
      : rawTestId;
    seenTestIds.add(testId);

    const barLabel =
      stage.label?.trim() ||
      stage.entity_code?.trim() ||
      STAGE_VISUAL_META[stageType]?.shortLabel ||
      stageType;

    const topPx =
      startOffsetPx + laneIndex * (SUB_LANE_HEIGHT_PX + SUB_LANE_GAP_PX);
    const heightPx = SUB_LANE_HEIGHT_PX - 2;

    return {
      stage,
      segment,
      laneIndex,
      topPx,
      heightPx,
      occurrenceIndex,
      stageInstanceCount,
      instanceKey,
      reactKey,
      testId,
      barLabel,
    };
  });

  return {
    lanes,
    laneCount,
    rowHeightPx,
  };
}
