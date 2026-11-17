import React, { useEffect } from 'react';
import { Link } from 'react-router-dom';
import { Clock, GanttChart, Loader2, PackageCheck } from 'lucide-react';
import { useSimStore } from '../store/useSimStore';

interface StageChipMeta {
  key: string;
  label: string;
  badgeClass: string;
}

const STAGE_CHIPS: StageChipMeta[] = [
  {
    key: 'PLANNED',
    label: 'Planned',
    badgeClass: 'border-slate-700 bg-slate-950/80 text-slate-300',
  },
  {
    key: 'REPACKING',
    label: 'Repacking/Stock Prep',
    badgeClass: 'border-amber-600/40 bg-amber-950/40 text-amber-300',
  },
  {
    key: 'PICKING',
    label: 'Picking',
    badgeClass: 'border-sky-600/40 bg-sky-950/40 text-sky-300',
  },
  {
    key: 'SHIPPED',
    label: 'Shipped',
    badgeClass: 'border-emerald-600/40 bg-emerald-950/40 text-emerald-300',
  },
  {
    key: 'BLOCKED',
    label: 'Blocked',
    badgeClass: 'border-rose-600/40 bg-rose-950/40 text-rose-300',
  },
];

/** Shell view for the continuous PIO Order Processing Timeline prior to Phase 4. */
export const OrderTimelinePage: React.FC = () => {
  const {
    snapshot,
    activeProfileId,
    orderTimeline,
    isLoadingOrderTimeline,
    fetchOrderTimeline,
  } = useSimStore();

  useEffect(() => {
    if (!activeProfileId) return;
    void fetchOrderTimeline?.();
  }, [activeProfileId, fetchOrderTimeline]);

  const totalOrders = orderTimeline?.total_orders ?? 0;
  const countsByStage = orderTimeline?.counts_by_stage;
  const displaySimTime = snapshot?.sim_time_formatted ?? '00:00:00';

  return (
    <div
      data-testid="order-timeline-page"
      className="flex-1 flex flex-col overflow-y-auto bg-[#090D16] p-6"
    >
      <div className="max-w-6xl w-full mx-auto flex flex-col gap-5">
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

          <div className="flex items-center gap-3">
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

        {/* Stage Pipeline Summary Chips */}
        <section className="rounded-lg border border-slate-800 bg-slate-900/70 p-5 flex flex-col gap-4 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Order Lifecycle Stage Pipeline
            </h2>
            {isLoadingOrderTimeline && !orderTimeline && (
              <div className="inline-flex items-center gap-1.5 text-xs font-mono text-sky-300">
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                <span>Loading order timeline...</span>
              </div>
            )}
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
            {STAGE_CHIPS.map((chip) => {
              const count = countsByStage?.[chip.key] ?? 0;
              return (
                <div
                  key={chip.key}
                  data-testid={`order-stage-chip-${chip.key}`}
                  className={`rounded-md border px-3.5 py-3 flex flex-col gap-1 ${chip.badgeClass}`}
                >
                  <span className="text-[11px] font-semibold uppercase tracking-wider opacity-90">
                    {chip.label}
                  </span>
                  <span className="text-xl font-mono font-bold">{count}</span>
                </div>
              );
            })}
          </div>
        </section>

        {/* Phase 4 Placeholder Notice */}
        <section className="rounded-lg border border-dashed border-slate-700 bg-slate-900/40 p-6 flex flex-col gap-2">
          <span className="text-xs font-semibold uppercase tracking-wider text-sky-400">
            Phase 4 Continuous Timeline Ready
          </span>
          <p className="text-sm text-slate-300">
            The full continuous <span className="font-mono">sim_time</span>{' '}
            Picking Order (PIO) timeline visualizing{' '}
            <span className="font-mono text-slate-200">
              Planned → Repacking/Stock Prep → Picking → Shipped / Blocked
            </span>{' '}
            intervals arrives in Phase 4.
          </p>
        </section>
      </div>
    </div>
  );
};

export default OrderTimelinePage;
