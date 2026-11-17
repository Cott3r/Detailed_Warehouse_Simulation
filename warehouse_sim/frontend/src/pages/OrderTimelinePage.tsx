import React, { useCallback, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Clock,
  GanttChart,
  Loader2,
  PackageCheck,
  RefreshCw,
  Search,
  X,
} from 'lucide-react';
import { OrderTimelineChart } from '../components/orders/OrderTimelineChart';
import { useSimAutoRefresh } from '../hooks/useSimAutoRefresh';
import { useSimStore } from '../store/useSimStore';
import type { OrderLifecycleStage, OrderStatus } from '../types/warehouse';
import {
  STAGE_VISUAL_META,
  filterOrdersForDisplay,
  formatTimelineTime,
} from '../utils/orderTimeline';

type StageFilter = 'ALL' | OrderLifecycleStage;
type StatusFilter =
  | 'ALL'
  | Extract<
      OrderStatus,
      'PLANNED' | 'RELEASED' | 'IN_PROGRESS' | 'COMPLETED' | 'BLOCKED'
    >;

const STAGE_CHIP_KEYS: OrderLifecycleStage[] = [
  'PLANNED',
  'REPACKING',
  'PICKING',
  'SHIPPING',
  'SHIPPED',
  'BLOCKED',
];

const STATUS_OPTIONS: Array<{ value: StatusFilter; label: string }> = [
  { value: 'ALL', label: 'All Statuses' },
  { value: 'PLANNED', label: 'PLANNED' },
  { value: 'RELEASED', label: 'RELEASED' },
  { value: 'IN_PROGRESS', label: 'IN_PROGRESS' },
  { value: 'COMPLETED', label: 'COMPLETED' },
  { value: 'BLOCKED', label: 'BLOCKED' },
];

const ZOOM_LEVELS: Array<1 | 2 | 4> = [1, 2, 4];
const DEFAULT_LIMIT = 500;
const MAX_LIMIT = 5000;

/**
 * Continuous Picking Order (PIO) processing timeline page on /orders.
 * Displays lifecycle intervals across sim_time with filtering, zoom, pagination,
 * live/step/rewind/state-switch synchronization, and EntityInspector drill-down.
 */
export const OrderTimelinePage: React.FC = () => {
  const snapshot = useSimStore((s) => s.snapshot);
  const activeProfileId = useSimStore((s) => s.activeProfileId);
  const activeStateId = useSimStore((s) => s.activeStateId);
  const mode = useSimStore((s) => s.mode);
  const replaySimTime = useSimStore((s) => s.replaySimTime);
  const dataRevision = useSimStore((s) => s.dataRevision ?? 0);
  const orderTimeline = useSimStore((s) => s.orderTimeline);
  const isLoadingOrderTimeline = useSimStore((s) => s.isLoadingOrderTimeline);
  const selectedEntityId = useSimStore((s) => s.selectedEntityId);
  const selectedEntityType = useSimStore((s) => s.selectedEntityType);
  const fetchOrderTimeline = useSimStore((s) => s.fetchOrderTimeline);
  const selectEntity = useSimStore((s) => s.selectEntity);

  const [stageFilter, setStageFilter] = useState<StageFilter>('ALL');
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('ALL');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [zoom, setZoom] = useState<1 | 2 | 4>(1);
  const [limit, setLimit] = useState<number>(DEFAULT_LIMIT);

  const isReplayMode = mode === 'REPLAY' || snapshot?.mode === 'REPLAY';

  const triggerRefresh = useCallback(() => {
    if (!activeProfileId) return;
    if (stageFilter === 'ALL' && statusFilter === 'ALL' && limit === DEFAULT_LIMIT) {
      void fetchOrderTimeline?.();
      return;
    }

    const filters: {
      stage?: string;
      status?: string;
      limit?: number;
    } = { limit };

    if (stageFilter !== 'ALL') {
      filters.stage = stageFilter;
    }
    if (statusFilter !== 'ALL') {
      filters.status = statusFilter;
    }

    void fetchOrderTimeline?.(filters);
  }, [activeProfileId, fetchOrderTimeline, stageFilter, statusFilter, limit]);

  useSimAutoRefresh({
    enabled: Boolean(activeProfileId),
    scopeKey: `${activeProfileId ?? ''}|${activeStateId ?? ''}|${stageFilter}|${statusFilter}|${limit}`,
    simTime: snapshot?.sim_time,
    runStatus: snapshot?.run_status,
    mode: isReplayMode ? 'REPLAY' : snapshot?.mode,
    dataRevision,
    onRefresh: triggerRefresh,
  });

  const handleToggleStage = (stage: OrderLifecycleStage) => {
    setStageFilter((prev) => (prev === stage ? 'ALL' : stage));
    setLimit(DEFAULT_LIMIT);
  };

  const handleSelectAllStages = () => {
    setStageFilter('ALL');
    setLimit(DEFAULT_LIMIT);
  };

  const handleStatusChange = (nextStatus: StatusFilter) => {
    setStatusFilter(nextStatus);
    setLimit(DEFAULT_LIMIT);
  };

  const handleLoadMore = () => {
    setLimit((prev) => Math.min(MAX_LIMIT, prev + DEFAULT_LIMIT));
  };

  const totalOrders = orderTimeline?.total_orders ?? 0;
  const countsByStage = orderTimeline?.counts_by_stage;
  const displaySimTime = snapshot?.sim_time_formatted ?? '00:00:00';
  const currentSimTime =
    orderTimeline?.current_sim_time ?? snapshot?.sim_time ?? 0;

  const displayedOrders = useMemo(() => {
    const rawOrders = orderTimeline?.orders ?? [];
    const stageMatched =
      stageFilter === 'ALL'
        ? rawOrders
        : rawOrders.filter((order) => order.lifecycle_stage === stageFilter);
    const statusMatched =
      statusFilter === 'ALL'
        ? stageMatched
        : stageMatched.filter((order) => order.status === statusFilter);
    return filterOrdersForDisplay(statusMatched, searchQuery);
  }, [orderTimeline?.orders, stageFilter, statusFilter, searchQuery]);

  const showInitialSkeleton = isLoadingOrderTimeline && !orderTimeline;
  const isBackgroundRefreshing =
    isLoadingOrderTimeline && orderTimeline !== null;
  const hasMoreOrders =
    Boolean(orderTimeline) &&
    (orderTimeline?.filtered_orders_count ?? 0) >
      (orderTimeline?.orders.length ?? 0);

  return (
    <div
      data-testid="order-timeline-page"
      className="flex-1 flex flex-col overflow-y-auto bg-[#090D16] p-6"
    >
      <div className="max-w-7xl w-full mx-auto flex flex-col gap-5">
        {/* Top Bar */}
        <div className="flex flex-wrap items-center justify-between gap-4 pb-4 border-b border-slate-800">
          <div className="flex flex-wrap items-center gap-3">
            <Link
              to="/"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-medium text-slate-200 transition"
            >
              ← Back to Overview
            </Link>
            <div className="flex items-center gap-2.5">
              <GanttChart className="w-5 h-5 text-sky-400 shrink-0" />
              <h1 className="text-lg font-bold tracking-wide text-slate-100">
                Order Processing Timeline
              </h1>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            {isReplayMode && (
              <div
                data-testid="order-timeline-replay-notice"
                className="inline-flex items-center gap-2 px-3 py-1.5 rounded bg-violet-950/40 border border-violet-500/40 text-xs text-violet-200"
              >
                <span className="w-2 h-2 rounded-full bg-violet-400 shrink-0" />
                <span>
                  Replay active — order lifecycle tracks active sim time (
                  <span className="font-mono font-semibold">
                    {formatTimelineTime(currentSimTime)}
                  </span>
                  )
                </span>
              </div>
            )}

            <div className="flex items-center gap-2 px-3 py-1.5 rounded bg-slate-900 border border-slate-800">
              <PackageCheck className="w-3.5 h-3.5 text-emerald-400" />
              <span className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
                Total Orders
              </span>
              <span className="font-mono text-xs font-bold text-slate-100">
                {totalOrders}
              </span>
            </div>

            <div className="flex items-center gap-2 px-3 py-1.5 rounded bg-slate-900 border border-slate-800">
              <Clock className="w-3.5 h-3.5 text-slate-400" />
              <span className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
                Sim Time
              </span>
              <span className="font-mono text-xs font-bold text-sky-300">
                {displaySimTime}
              </span>
            </div>
          </div>
        </div>

        {/* Interactive Stage Pipeline Filter Chips */}
        <section className="rounded-lg border border-slate-800 bg-slate-900/70 p-4 flex flex-col gap-3 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Order Lifecycle Stage Pipeline
            </h2>
            {isBackgroundRefreshing && (
              <div
                data-testid="order-timeline-refreshing"
                className="inline-flex items-center gap-1.5 text-xs font-mono text-sky-300"
              >
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                <span>Syncing timeline...</span>
              </div>
            )}
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2.5">
            <button
              type="button"
              data-testid="order-stage-chip-ALL"
              aria-pressed={stageFilter === 'ALL'}
              onClick={handleSelectAllStages}
              className={`rounded-md border px-3 py-2.5 flex flex-col items-start gap-0.5 text-left transition ${
                stageFilter === 'ALL'
                  ? 'border-sky-400 bg-sky-950/50 text-sky-100 ring-1 ring-sky-400/60'
                  : 'border-slate-700 bg-slate-950/80 text-slate-300 hover:border-slate-500'
              }`}
            >
              <span className="text-[11px] font-semibold uppercase tracking-wider opacity-90">
                All Stages
              </span>
              <span className="text-xl font-mono font-bold">{totalOrders}</span>
            </button>

            {STAGE_CHIP_KEYS.map((stageKey) => {
              const meta = STAGE_VISUAL_META[stageKey];
              const count = countsByStage?.[stageKey] ?? 0;
              const isActive = stageFilter === stageKey;

              return (
                <button
                  key={stageKey}
                  type="button"
                  data-testid={`order-stage-chip-${stageKey}`}
                  aria-pressed={isActive}
                  onClick={() => handleToggleStage(stageKey)}
                  className={`rounded-md border px-3 py-2.5 flex flex-col items-start gap-0.5 text-left transition ${meta.badgeClass} ${
                    isActive
                      ? 'ring-2 ring-sky-400 brightness-110'
                      : 'hover:brightness-110'
                  }`}
                >
                  <span className="text-[11px] font-semibold uppercase tracking-wider opacity-90 truncate w-full">
                    {meta.label}
                  </span>
                  <span className="text-xl font-mono font-bold">{count}</span>
                </button>
              );
            })}
          </div>
        </section>

        {/* Toolbar Controls: Search, Status Filter, Zoom & Manual Refresh */}
        <section className="rounded-lg border border-slate-800 bg-slate-900/70 px-4 py-3 flex flex-wrap items-center justify-between gap-3 shadow-sm">
          <div className="flex flex-wrap items-center gap-3 flex-1 min-w-[240px]">
            <div className="relative flex-1 min-w-[200px] max-w-sm">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="text"
                aria-label="Search orders"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search PIO# or station..."
                className="w-full pl-8 pr-8 py-1.5 rounded bg-slate-950 border border-slate-700 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-sky-500"
              />
              {searchQuery && (
                <button
                  type="button"
                  aria-label="Clear order search"
                  onClick={() => setSearchQuery('')}
                  className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-200"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>

            <select
              aria-label="Filter by order status"
              value={statusFilter}
              onChange={(e) =>
                handleStatusChange(e.target.value as StatusFilter)
              }
              className="px-3 py-1.5 rounded bg-slate-950 border border-slate-700 text-xs font-medium text-slate-200 focus:outline-none focus:border-sky-500"
            >
              {STATUS_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <div
              role="group"
              aria-label="Timeline zoom"
              className="inline-flex items-center rounded bg-slate-950 border border-slate-700 p-0.5"
            >
              {ZOOM_LEVELS.map((level) => (
                <button
                  key={level}
                  type="button"
                  data-testid={`timeline-zoom-${level}x`}
                  aria-pressed={zoom === level}
                  onClick={() => setZoom(level)}
                  className={`px-2.5 py-1 rounded text-xs font-mono font-semibold transition ${
                    zoom === level
                      ? 'bg-sky-500/20 text-sky-300 border border-sky-500/50'
                      : 'text-slate-400 hover:text-slate-200 border border-transparent'
                  }`}
                >
                  {level}x
                </button>
              ))}
            </div>

            <button
              type="button"
              onClick={triggerRefresh}
              disabled={!activeProfileId}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-slate-800 hover:bg-slate-700 disabled:opacity-50 border border-slate-700 text-xs font-medium text-slate-200 transition"
            >
              {isBackgroundRefreshing ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin text-sky-400" />
              ) : (
                <RefreshCw className="w-3.5 h-3.5 text-slate-300" />
              )}
              <span>Refresh</span>
            </button>
          </div>
        </section>

        {/* Continuous Timeline Chart or Initial Loading Skeleton */}
        {showInitialSkeleton ? (
          <section
            data-testid="order-timeline-skeleton"
            className="rounded-lg border border-slate-800 bg-slate-900/60 p-8 flex flex-col items-center justify-center gap-3 min-h-[200px]"
          >
            <Loader2 className="w-5 h-5 animate-spin text-sky-400" />
            <span className="text-xs font-mono text-slate-300">
              Loading order timeline...
            </span>
          </section>
        ) : (
          <OrderTimelineChart
            orders={displayedOrders}
            currentSimTime={currentSimTime}
            replaySimTime={mode === 'REPLAY' ? replaySimTime : null}
            selectedOrderId={
              selectedEntityType === 'PIO' ? selectedEntityId : null
            }
            zoom={zoom}
            onSelectOrder={(pioId) => void selectEntity?.(pioId, 'PIO')}
          />
        )}

        {/* Pagination Footer */}
        {hasMoreOrders && orderTimeline && (
          <div
            data-testid="order-timeline-pagination"
            className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-slate-900/70 px-4 py-3 text-xs text-slate-300"
          >
            <span className="font-mono">
              Showing {orderTimeline.orders.length} of{' '}
              {orderTimeline.filtered_orders_count} orders
            </span>

            {limit < MAX_LIMIT ? (
              <button
                type="button"
                onClick={handleLoadMore}
                disabled={isLoadingOrderTimeline}
                className="px-3 py-1.5 rounded bg-sky-600/20 hover:bg-sky-600/30 border border-sky-500/50 text-sky-200 font-semibold transition disabled:opacity-50"
              >
                Load More (+500)
              </button>
            ) : (
              <span className="font-mono text-slate-400">
                Maximum display limit ({MAX_LIMIT}) reached
              </span>
            )}
          </div>
        )}
      </div>
    </div>
  );
};

export default OrderTimelinePage;
