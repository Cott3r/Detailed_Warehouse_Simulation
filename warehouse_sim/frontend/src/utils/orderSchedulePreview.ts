import type {
  AvailableCatalogItem,
  ExactOrderSpec,
  ManualOrderGenerationMode,
  TargetCubatureSummary,
} from '../types/warehouse';
import {
  estimateExactOrderCubature,
  type ExactOrderCatalogOptions,
} from './orderBuilder';

export interface ManualStatisticalPreviewInput {
  count: number;
  avgItemsNeeded: number;
  avgCasesPerItem: number;
}

export interface ManualExactPreviewInput {
  orders: ExactOrderSpec[];
  availableItems: AvailableCatalogItem[];
  targetCubature: TargetCubatureSummary | null;
  knownCatalogItems?: Record<string, AvailableCatalogItem>;
  catalogIsTruncated?: boolean;
}

export interface ManualSchedulePreviewInput {
  mode: ManualOrderGenerationMode;
  simTime: number;
  defaultLeadTimeS: number;
  fastestPickingCaseTimeS: number | null;
  transitTimeS: number | null;
  maxConcurrentOrders: number | null;
  staggerGapS?: number;
  physicalPickingStations: number | null;
  statistical?: ManualStatisticalPreviewInput;
  exact?: ManualExactPreviewInput;
}

export interface ManualBatchSchedulePreview {
  totalOrders: number;
  estimatedPallets: number;
  staggeredPallets: number;
  pinnedOrders: number;
  pinnedPallets: number;
  concurrencyLanes: number | null;
  waveSlotDepth: number;
  estimatedStartS: number | null;
  estimatedFinishS: number | null;
  estimatedSpanS: number | null;
  hasTimingMetadata: boolean;
  exceedsPhysicalStations: boolean;
  physicalPickingStations: number | null;
  isValidInput: boolean;
}

interface PreviewSlot {
  estCases: number;
  explicitLeadTimeS: number | null;
}

interface VirtualLane {
  availT: number;
  count: number;
}

export function round6(val: number): number {
  return Math.round(val * 1e6) / 1e6;
}

function isNonNegativeFinite(val: unknown): val is number {
  return typeof val === 'number' && Number.isFinite(val) && val >= 0;
}

function createInvalidPreview(
  concurrencyLanes: number | null,
  hasTimingMetadata: boolean,
  exceedsPhysicalStations: boolean,
  physicalPickingStations: number | null,
): ManualBatchSchedulePreview {
  return {
    totalOrders: 0,
    estimatedPallets: 0,
    staggeredPallets: 0,
    pinnedOrders: 0,
    pinnedPallets: 0,
    concurrencyLanes,
    waveSlotDepth: 0,
    estimatedStartS: null,
    estimatedFinishS: null,
    estimatedSpanS: null,
    hasTimingMetadata,
    exceedsPhysicalStations,
    physicalPickingStations,
    isValidInput: false,
  };
}

function pickBestLaneIndex(lanes: VirtualLane[], hasTimingMetadata: boolean): number {
  let bestIdx = 0;
  for (let idx = 1; idx < lanes.length; idx += 1) {
    const candidate = lanes[idx];
    const best = lanes[bestIdx];
    if (candidate.availT < best.availT) {
      bestIdx = idx;
      continue;
    }
    if (
      !hasTimingMetadata &&
      candidate.availT === best.availT &&
      candidate.count < best.count
    ) {
      bestIdx = idx;
    }
  }
  return bestIdx;
}

/**
 * Computes a deterministic live schedule preview mirroring the backend
 * duration-packed virtual concurrency lane scheduler (`_apply_concurrency_lane_schedule`).
 */
export function computeManualBatchSchedulePreview(
  input: ManualSchedulePreviewInput,
): ManualBatchSchedulePreview {
  const physicalStations =
    typeof input.physicalPickingStations === 'number' &&
    Number.isFinite(input.physicalPickingStations) &&
    input.physicalPickingStations >= 1
      ? Math.trunc(input.physicalPickingStations)
      : null;

  const hasTimingMetadata =
    isNonNegativeFinite(input.fastestPickingCaseTimeS) &&
    isNonNegativeFinite(input.transitTimeS);

  const safeCaseTime = hasTimingMetadata ? (input.fastestPickingCaseTimeS as number) : 0;
  const safeTransitTime = hasTimingMetadata ? (input.transitTimeS as number) : 0;

  let effectiveLanes: number | null = null;
  let validLanes = true;
  if (input.maxConcurrentOrders !== null) {
    if (
      typeof input.maxConcurrentOrders === 'number' &&
      Number.isFinite(input.maxConcurrentOrders) &&
      Number.isInteger(input.maxConcurrentOrders) &&
      input.maxConcurrentOrders >= 1
    ) {
      effectiveLanes = input.maxConcurrentOrders;
    } else {
      validLanes = false;
    }
  }

  const exceedsPhysicalStations =
    effectiveLanes !== null &&
    physicalStations !== null &&
    effectiveLanes > physicalStations;

  const rawGap = input.staggerGapS === undefined ? 0 : input.staggerGapS;
  const validGap = isNonNegativeFinite(rawGap);
  const safeGap = validGap ? rawGap : 0;

  const validSimTime = isNonNegativeFinite(input.simTime);
  const validDefaultLead = isNonNegativeFinite(input.defaultLeadTimeS);

  if (!validLanes || !validGap || !validSimTime || !validDefaultLead) {
    return createInvalidPreview(
      effectiveLanes,
      hasTimingMetadata,
      exceedsPhysicalStations,
      physicalStations,
    );
  }

  const safeSimTime = input.simTime;
  const safeDefaultLead = input.defaultLeadTimeS;

  let totalOrders = 0;
  let estimatedPallets = 0;
  let staggeredPallets = 0;
  let pinnedOrders = 0;
  let pinnedPallets = 0;
  const slots: PreviewSlot[] = [];

  if (input.mode === 'statistical') {
    const stats = input.statistical;
    if (
      !stats ||
      !Number.isFinite(stats.count) ||
      !Number.isInteger(stats.count) ||
      stats.count < 1 ||
      !Number.isFinite(stats.avgItemsNeeded) ||
      stats.avgItemsNeeded <= 0 ||
      !Number.isFinite(stats.avgCasesPerItem) ||
      stats.avgCasesPerItem <= 0
    ) {
      return createInvalidPreview(
        effectiveLanes,
        hasTimingMetadata,
        exceedsPhysicalStations,
        physicalStations,
      );
    }

    totalOrders = stats.count;
    estimatedPallets = stats.count;
    staggeredPallets = stats.count;

    const estCasesPerOrder = stats.avgItemsNeeded * stats.avgCasesPerItem;
    // Closed-form guard if an extreme count is typed transiently to avoid blocking the UI thread.
    if (stats.count > 50000) {
      const baseStart = round6(safeSimTime + safeDefaultLead);
      const estDuration = hasTimingMetadata
        ? round6(estCasesPerOrder * safeCaseTime + safeTransitTime)
        : 0;
      const laneCount = effectiveLanes ?? stats.count;
      const waveSlotDepth =
        effectiveLanes === null ? 1 : Math.ceil(stats.count / laneCount);
      const estimatedFinishS = hasTimingMetadata
        ? round6(
            baseStart +
              waveSlotDepth * estDuration +
              (effectiveLanes === null ? 0 : (waveSlotDepth - 1) * safeGap),
          )
        : null;
      const estimatedSpanS =
        estimatedFinishS !== null ? round6(estimatedFinishS - baseStart) : null;

      return {
        totalOrders,
        estimatedPallets,
        staggeredPallets,
        pinnedOrders: 0,
        pinnedPallets: 0,
        concurrencyLanes: effectiveLanes,
        waveSlotDepth,
        estimatedStartS: baseStart,
        estimatedFinishS,
        estimatedSpanS,
        hasTimingMetadata,
        exceedsPhysicalStations,
        physicalPickingStations: physicalStations,
        isValidInput: true,
      };
    }

    for (let idx = 0; idx < stats.count; idx += 1) {
      slots.push({ estCases: estCasesPerOrder, explicitLeadTimeS: null });
    }
  } else {
    const exact = input.exact;
    if (!exact || !Array.isArray(exact.orders) || exact.orders.length === 0) {
      return createInvalidPreview(
        effectiveLanes,
        hasTimingMetadata,
        exceedsPhysicalStations,
        physicalStations,
      );
    }

    totalOrders = exact.orders.length;

    for (const order of exact.orders) {
      if (!order.lines || order.lines.length === 0) {
        return createInvalidPreview(
          effectiveLanes,
          hasTimingMetadata,
          exceedsPhysicalStations,
          physicalStations,
        );
      }

      for (const line of order.lines) {
        const sku = typeof line.item_number === 'string' ? line.item_number.trim() : '';
        if (
          !sku ||
          !Number.isFinite(line.cases_needed) ||
          !Number.isInteger(line.cases_needed) ||
          line.cases_needed < 1
        ) {
          return createInvalidPreview(
            effectiveLanes,
            hasTimingMetadata,
            exceedsPhysicalStations,
            physicalStations,
          );
        }
      }

      if (
        order.planned_start_lead_time_s !== undefined &&
        order.planned_start_lead_time_s !== null &&
        !isNonNegativeFinite(order.planned_start_lead_time_s)
      ) {
        return createInvalidPreview(
          effectiveLanes,
          hasTimingMetadata,
          exceedsPhysicalStations,
          physicalStations,
        );
      }

      const catalogOpts: ExactOrderCatalogOptions = {
        knownCatalogItems: exact.knownCatalogItems,
        catalogIsTruncated: exact.catalogIsTruncated,
      };
      const cubEst = estimateExactOrderCubature(
        order,
        exact.availableItems,
        exact.targetCubature,
        catalogOpts,
      );
      const pallets = Math.max(1, cubEst.estimatedPallets);
      const explicitLead =
        typeof order.planned_start_lead_time_s === 'number' &&
        Number.isFinite(order.planned_start_lead_time_s) &&
        order.planned_start_lead_time_s >= 0
          ? order.planned_start_lead_time_s
          : null;

      estimatedPallets += pallets;
      if (explicitLead !== null) {
        pinnedOrders += 1;
        pinnedPallets += pallets;
      } else {
        staggeredPallets += pallets;
      }

      const estCasesPerPallet = cubEst.totalCases / pallets;
      for (let p = 0; p < pallets; p += 1) {
        slots.push({ estCases: estCasesPerPallet, explicitLeadTimeS: explicitLead });
      }
    }
  }

  const baseStart = round6(safeSimTime + safeDefaultLead);
  let minStart: number | null = null;
  let maxFinish: number | null = null;

  const lanesToSimulate =
    effectiveLanes !== null && staggeredPallets > 0
      ? Math.min(effectiveLanes, staggeredPallets)
      : 0;
  const lanes: VirtualLane[] = Array.from({ length: lanesToSimulate }, () => ({
    availT: baseStart,
    count: 0,
  }));

  for (const slot of slots) {
    const estDuration = hasTimingMetadata
      ? round6(slot.estCases * safeCaseTime + safeTransitTime)
      : 0;

    let start: number;
    if (slot.explicitLeadTimeS !== null) {
      start = round6(safeSimTime + slot.explicitLeadTimeS);
    } else if (effectiveLanes === null) {
      start = baseStart;
    } else {
      const laneIdx = pickBestLaneIndex(lanes, hasTimingMetadata);
      const lane = lanes[laneIdx];
      start = lane.count === 0 ? baseStart : round6(lane.availT + safeGap);
      if (hasTimingMetadata) {
        const finish = round6(start + estDuration);
        lane.availT = finish;
      } else {
        lane.availT = start;
      }
      lane.count += 1;
    }

    if (minStart === null || start < minStart) {
      minStart = start;
    }

    if (hasTimingMetadata) {
      const finish = round6(start + estDuration);
      if (maxFinish === null || finish > maxFinish) {
        maxFinish = finish;
      }
    }
  }

  let waveSlotDepth = 0;
  if (staggeredPallets > 0) {
    if (effectiveLanes === null) {
      waveSlotDepth = 1;
    } else {
      for (const lane of lanes) {
        if (lane.count > waveSlotDepth) {
          waveSlotDepth = lane.count;
        }
      }
    }
  }

  const estimatedStartS = minStart;
  const estimatedFinishS = hasTimingMetadata ? maxFinish : null;
  const estimatedSpanS =
    estimatedFinishS !== null && estimatedStartS !== null
      ? round6(estimatedFinishS - estimatedStartS)
      : null;

  return {
    totalOrders,
    estimatedPallets,
    staggeredPallets,
    pinnedOrders,
    pinnedPallets,
    concurrencyLanes: effectiveLanes,
    waveSlotDepth,
    estimatedStartS,
    estimatedFinishS,
    estimatedSpanS,
    hasTimingMetadata,
    exceedsPhysicalStations,
    physicalPickingStations: physicalStations,
    isValidInput: true,
  };
}
