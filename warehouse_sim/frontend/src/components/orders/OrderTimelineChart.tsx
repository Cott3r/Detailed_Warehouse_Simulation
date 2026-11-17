import React from 'react';
import type { OrderLifecycleStage, OrderTimelineItem } from '../../types/warehouse';
import {
  STAGE_VISUAL_META,
  computeStageSegmentStyle,
  computeTimelineBounds,
  formatDuration,
  formatTimelineTime,
  timeToPercent,
} from '../../utils/orderTimeline';

export interface OrderTimelineChartProps {
  orders: OrderTimelineItem[];
  currentSimTime: number;
  replaySimTime?: number | null;
  selectedOrderId?: string | null;
  zoom: 1 | 2 | 4;
  onSelectOrder: (pioId: string) => void;
}

const LEGEND_STAGES: OrderLifecycleStage[] = [
  'PLANNED',
  'REPACKING',
  'PICKING',
  'SHIPPING',
  'SHIPPED',
  'BLOCKED',
];

function getTickTransform(pct: number): string {
  if (pct <= 2) return 'translateX(0%)';
  if (pct >= 98) return 'translateX(-100%)';
  return 'translateX(-50%)';
}

function getSlaStatusPill(order: OrderTimelineItem): {
  label: string;
  className: string;
} | null {
  if (order.lifecycle_stage === 'BLOCKED') {
    return {
      label: 'Blocked',
      className: 'border-rose-600/50 bg-rose-950/60 text-rose-300',
    };
  }
  if (order.is_on_time === false) {
    return {
      label: 'Late',
      className: 'border-amber-600/50 bg-amber-950/60 text-amber-300',
    };
  }
  if (order.is_on_time === true) {
    return {
      label: 'On Time',
      className: 'border-emerald-600/40 bg-emerald-950/50 text-emerald-300',
    };
  }
  return null;
}

/**
 * Continuous sim_time timeline chart visualizing all Picking Orders (PIOs)
 * across Planned, Repacking/Stock Prep, Picking, Shipping/Shipped, and Blocked stages.
 */
export const OrderTimelineChart: React.FC<OrderTimelineChartProps> = ({
  orders,
  currentSimTime,
  replaySimTime = null,
  selectedOrderId = null,
  zoom,
  onSelectOrder,
}) => {
  const bounds = computeTimelineBounds(orders, currentSimTime);
  const playheadPct = timeToPercent(currentSimTime, bounds);
  const replayPct =
    replaySimTime != null ? timeToPercent(replaySimTime, bounds) : null;

  return (
    <section
      data-testid="order-timeline-chart"
      className="rounded-lg border border-slate-800 bg-slate-900 shadow-sm overflow-hidden flex flex-col"
    >
      {/* Legend Strip */}
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 bg-slate-950/70 border-b border-slate-800 text-[11px] text-slate-300">
        <div className="flex flex-wrap items-center gap-3">
          {LEGEND_STAGES.map((stageKey) => {
            const meta = STAGE_VISUAL_META[stageKey];
            return (
              <span key={stageKey} className="inline-flex items-center gap-1.5">
                <span
                  className="w-2.5 h-2.5 rounded-sm shrink-0"
                  style={{ backgroundColor: meta.dotColor }}
                />
                <span>{meta.label}</span>
              </span>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-4">
          <span className="inline-flex items-center gap-1.5 text-amber-300/90">
            <span className="w-0.5 h-3.5 bg-amber-400/90 inline-block" />
            <span>SLA Deadline</span>
          </span>
          <span className="inline-flex items-center gap-1.5 text-sky-300">
            <span className="w-0.5 h-3.5 bg-sky-400 inline-block" />
            <span>Sim Playhead ({formatTimelineTime(currentSimTime)})</span>
          </span>
          {replaySimTime != null && (
            <span className="inline-flex items-center gap-1.5 text-violet-300">
              <span className="w-0.5 h-3.5 border-l-2 border-dashed border-violet-400 inline-block" />
              <span>Replay ({formatTimelineTime(replaySimTime)})</span>
            </span>
          )}
        </div>
      </div>

      {/* Horizontally Scrollable Continuous Time Canvas */}
      <div className="overflow-x-auto">
        <div
          data-testid="order-timeline-canvas"
          style={{ width: `${zoom * 100}%`, minWidth: '100%' }}
          className="relative flex flex-col"
        >
          {/* Axis Header Row */}
          <div className="flex items-stretch border-b border-slate-800 bg-slate-950/90">
            <div className="w-64 sm:w-72 shrink-0 sticky left-0 z-30 bg-slate-950 border-r border-slate-800 px-3 py-2 flex items-center justify-between">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Order / Essential Info
              </span>
              <span className="text-[10px] font-mono text-slate-500">
                {orders.length} shown
              </span>
            </div>

            <div className="relative flex-1 h-10 bg-slate-950/60">
              {bounds.ticks.map((tick) => {
                const tickPct = timeToPercent(tick, bounds);
                return (
                  <div
                    key={tick}
                    style={{
                      left: `${tickPct}%`,
                      transform: getTickTransform(tickPct),
                    }}
                    className="absolute top-0 bottom-0 flex flex-col justify-end pb-1 pointer-events-none"
                  >
                    <span className="text-[10px] font-mono text-slate-400 whitespace-nowrap px-1">
                      {formatTimelineTime(tick)}
                    </span>
                    <span className="w-px h-1.5 bg-slate-700 mx-auto" />
                  </div>
                );
              })}

              {/* Playhead Badge on Axis */}
              <div
                style={{
                  left: `${playheadPct}%`,
                  transform: getTickTransform(playheadPct),
                }}
                className="absolute top-1 z-20 pointer-events-none"
              >
                <span className="px-1.5 py-0.5 rounded bg-sky-500/20 border border-sky-400/60 text-[9px] font-mono font-semibold text-sky-200 whitespace-nowrap">
                  {formatTimelineTime(currentSimTime)}
                </span>
              </div>
            </div>
          </div>

          {/* Timeline Body with Playhead & Gridlines Overlay */}
          <div className="relative flex flex-col divide-y divide-slate-800/80">
            {/* Full-Height Playhead & Gridlines Track Overlay */}
            <div className="pointer-events-none absolute inset-0 flex z-10">
              <div className="w-64 sm:w-72 shrink-0" />
              <div className="relative flex-1">
                {bounds.ticks.map((tick) => {
                  const tickPct = timeToPercent(tick, bounds);
                  return (
                    <div
                      key={tick}
                      style={{ left: `${tickPct}%` }}
                      className="absolute top-0 bottom-0 w-px bg-slate-800/60"
                    />
                  );
                })}
                <div
                  data-testid="timeline-playhead"
                  style={{ left: `${playheadPct}%` }}
                  className="absolute top-0 bottom-0 w-0.5 bg-sky-400/85 shadow-[0_0_8px_rgba(56,189,248,0.45)]"
                />
                {replayPct !== null && (
                  <div
                    data-testid="timeline-replay-cursor"
                    style={{ left: `${replayPct}%` }}
                    className="absolute top-0 bottom-0 border-l-2 border-dashed border-violet-400/85"
                  />
                )}
              </div>
            </div>

            {orders.length === 0 ? (
              <div className="flex items-stretch min-h-[120px]">
                <div className="w-64 sm:w-72 shrink-0 sticky left-0 z-20 bg-slate-900 border-r border-slate-800 px-3 py-6 flex items-center text-xs text-slate-500">
                  0 matching PIOs
                </div>
                <div className="flex-1 flex items-center justify-center px-4 py-8 text-sm text-slate-400">
                  No orders match the current filters
                </div>
              </div>
            ) : (
              orders.map((order) => {
                const isSelected = selectedOrderId === order.pio_id;
                const stageMeta =
                  STAGE_VISUAL_META[order.lifecycle_stage] ??
                  STAGE_VISUAL_META.PLANNED;
                const slaPill = getSlaStatusPill(order);
                const slaPct = timeToPercent(order.latest_finish_time, bounds);

                return (
                  <div
                    key={order.pio_id}
                    data-testid={`order-timeline-row-${order.pio_number}`}
                    onClick={() => onSelectOrder(order.pio_id)}
                    onKeyDown={(e) => {
                      if (
                        e.target === e.currentTarget &&
                        (e.key === 'Enter' || e.key === ' ')
                      ) {
                        e.preventDefault();
                        onSelectOrder(order.pio_id);
                      }
                    }}
                    tabIndex={0}
                    role="button"
                    aria-label={`Inspect order ${order.pio_number}`}
                    className={`group flex items-stretch cursor-pointer transition-colors ${
                      isSelected
                        ? 'bg-sky-950/30 ring-1 ring-inset ring-sky-500/70'
                        : 'hover:bg-slate-800/40'
                    }`}
                  >
                    {/* Sticky Essential-Info Column */}
                    <div
                      className={`w-64 sm:w-72 shrink-0 sticky left-0 z-20 border-r border-slate-800 px-3 py-2 flex flex-col justify-center gap-1 transition-colors ${
                        isSelected
                          ? 'bg-slate-800'
                          : 'bg-slate-900 group-hover:bg-slate-800/95'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-xs font-bold text-slate-100 truncate">
                          {order.pio_number}
                        </span>
                        <span
                          className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold uppercase tracking-wide shrink-0 ${stageMeta.badgeClass}`}
                        >
                          {stageMeta.label}
                        </span>
                      </div>

                      <div className="flex flex-wrap items-center justify-between gap-1.5 text-[11px] text-slate-400">
                        <span className="font-mono text-slate-300">
                          {order.total_cases_picked}/{order.total_cases_required} cases ·{' '}
                          {order.sku_count} SKUs
                        </span>
                        <div className="flex items-center gap-1.5">
                          <span className="font-mono text-[10px] text-slate-400">
                            {order.target_station_code ?? 'Unassigned'}
                          </span>
                          {slaPill && (
                            <span
                              className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold ${slaPill.className}`}
                            >
                              {slaPill.label}
                            </span>
                          )}
                        </div>
                      </div>
                    </div>

                    {/* Continuous Stage Track Cell */}
                    <div className="relative flex-1 min-h-[48px] flex items-center">
                      {/* Subtle SLA Deadline Marker */}
                      <div
                        data-testid={`order-sla-marker-${order.pio_number}`}
                        style={{ left: `${slaPct}%` }}
                        title={`SLA Deadline: ${formatTimelineTime(order.latest_finish_time)}`}
                        className={`absolute top-1.5 bottom-1.5 w-0.5 pointer-events-none z-10 ${
                          order.is_on_time === false
                            ? 'bg-rose-400/80'
                            : 'bg-amber-400/75'
                        }`}
                      >
                        <span
                          className={`block w-1.5 h-1.5 rotate-45 -ml-[2px] -mt-0.5 ${
                            order.is_on_time === false
                              ? 'bg-rose-400'
                              : 'bg-amber-400'
                          }`}
                        />
                      </div>

                      {/* Stage Interval Bars */}
                      {order.stages.map((stage) => {
                        const seg = computeStageSegmentStyle(
                          stage,
                          bounds,
                          currentSimTime,
                        );
                        if (!seg.visible) {
                          return null;
                        }
                        const meta =
                          STAGE_VISUAL_META[stage.stage] ??
                          STAGE_VISUAL_META.PLANNED;
                        const tooltip = `${meta.label} (${stage.status}): ${formatTimelineTime(seg.startSimTime)} → ${formatTimelineTime(seg.endSimTime)} (${formatDuration(stage.duration_s)})`;

                        return (
                          <button
                            key={stage.stage}
                            type="button"
                            data-testid={`order-stage-bar-${order.pio_number}-${stage.stage}`}
                            onClick={(e) => {
                              e.stopPropagation();
                              onSelectOrder(order.pio_id);
                            }}
                            title={tooltip}
                            aria-label={`${order.pio_number} ${tooltip}`}
                            style={{
                              left: `${seg.leftPct}%`,
                              width: `${seg.widthPct}%`,
                              minWidth: `${seg.minWidthPx}px`,
                            }}
                            className={`absolute top-1/2 -translate-y-1/2 h-6 rounded-sm border px-1.5 flex items-center overflow-hidden text-[10px] font-semibold tracking-tight transition-opacity hover:opacity-95 focus:outline-none focus:ring-2 focus:ring-sky-400 ${meta.barClass} ${
                              stage.status === 'ACTIVE'
                                ? 'ring-1 ring-white/25'
                                : ''
                            }`}
                          >
                            <span className="truncate">{meta.shortLabel}</span>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>
      </div>
    </section>
  );
};

export default OrderTimelineChart;
