import React, { useEffect, useMemo, useState } from 'react';
import {
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  Clock,
  Cpu,
  Filter,
  Layers,
  Package,
  Search,
  X,
} from 'lucide-react';
import {
  formatCountdown,
  getSkuDotColor,
  OperatorBadge,
  PalletMiniToken,
  StatusPill,
  TrayMiniToken,
} from '../ZoneCard';
import { formatTimelineTime } from '../../utils/orderTimeline';
import type {
  EntityType,
  QueuedLU,
  StationaryLUSummary,
  ZoneQueueSummary,
  ZoneStationDetail,
} from '../../types/warehouse';

const PAGE_SIZE = 50;

type LUTypeFilter =
  | 'ALL'
  | 'FULL'
  | 'PARTIAL'
  | 'INHOMOGENEOUS'
  | 'PALLET'
  | 'TRAY'
  | 'ROBOT_OK'
  | 'MANUAL_ONLY';

type StationFilter = 'ALL' | 'ROBOT' | 'WORKER' | 'ACTIVE';

/**
 * Infers the EntityInspector order type from an order number prefix.
 */
export function inferOrderEntityType(orderNumber: string): 'RPO' | 'PIO' {
  return orderNumber.trim().toUpperCase().startsWith('RPO') ? 'RPO' : 'PIO';
}

// =============================================================================
// ZoneMetricTile
// =============================================================================

export interface ZoneMetricTileProps {
  label: string;
  value: React.ReactNode;
  subtext?: React.ReactNode;
  accentClass?: string;
  icon?: React.ReactNode;
  testId?: string;
}

/**
 * Concise dark-industrial KPI tile shared across all 5 zone detail views.
 */
export const ZoneMetricTile: React.FC<ZoneMetricTileProps> = ({
  label,
  value,
  subtext,
  accentClass = 'text-slate-100',
  icon,
  testId,
}) => {
  return (
    <div
      data-testid={testId}
      className="rounded-lg border border-slate-800 bg-slate-900/90 p-3.5 flex items-start justify-between gap-3 shadow-sm"
    >
      <div className="min-w-0">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 truncate">
          {label}
        </div>
        <div className={`mt-1 text-xl font-mono font-bold leading-tight ${accentClass}`}>
          {value}
        </div>
        {subtext != null && (
          <div className="mt-1 text-[11px] font-mono text-slate-400">
            {subtext}
          </div>
        )}
      </div>
      {icon != null && <div className="shrink-0 mt-0.5">{icon}</div>}
    </div>
  );
};

// =============================================================================
// ZoneQueuePanel
// =============================================================================

export interface ZoneQueuePanelProps {
  inboundQueues: ZoneQueueSummary[];
  outboundQueues: ZoneQueueSummary[];
  onSelectEntity: (id: string, type: EntityType) => void;
  title?: string;
}

function QueuedLURow({
  qlu,
  onSelectEntity,
}: {
  qlu: QueuedLU;
  onSelectEntity: (id: string, type: EntityType) => void;
}) {
  const dotColor = getSkuDotColor(qlu.item_number);
  const isPallet = qlu.loading_aid_type === 'PALLET';

  return (
    <tr
      data-testid={`queued-lu-row-${qlu.tpo_id}`}
      className="border-t border-slate-800/80 hover:bg-slate-800/40 transition-colors"
    >
      <td className="py-1.5 pr-3 font-mono">
        <button
          type="button"
          onClick={() => onSelectEntity(qlu.tpo_id, 'TPO')}
          data-testid={`queued-tpo-${qlu.tpo_id}`}
          className="text-sky-400 hover:text-sky-300 hover:underline font-semibold cursor-pointer"
        >
          {qlu.tpo_number}
        </button>
      </td>
      <td className="py-1.5 pr-3">
        <span
          className={`inline-block px-1.5 py-0.5 rounded text-[10px] font-mono font-semibold border ${
            isPallet
              ? 'bg-amber-950/70 text-amber-300 border-amber-700/70'
              : 'bg-emerald-950/70 text-emerald-300 border-emerald-700/70'
          }`}
        >
          {qlu.loading_aid_type}
        </span>
      </td>
      <td className="py-1.5 pr-3 font-mono text-slate-200">
        <span className="inline-flex items-center gap-1.5">
          <span
            className="w-2 h-2 rounded-full shrink-0"
            style={{ backgroundColor: dotColor }}
          />
          <span>{qlu.item_number}</span>
        </span>
      </td>
      <td className="py-1.5 pr-3 font-mono text-slate-300 text-right">
        {qlu.quantity_cases} cases
      </td>
      <td className="py-1.5 pr-3 font-mono text-slate-300 text-right">
        P{qlu.priority}
      </td>
      <td className="py-1.5 pr-3 font-mono text-slate-400">
        {formatTimelineTime(qlu.release_time)}
      </td>
      <td className="py-1.5 font-mono">
        {qlu.related_order_number ? (
          <button
            type="button"
            onClick={() =>
              onSelectEntity(
                qlu.related_order_number as string,
                inferOrderEntityType(qlu.related_order_number as string)
              )
            }
            className="text-amber-300 hover:text-amber-200 hover:underline font-semibold cursor-pointer"
          >
            {qlu.related_order_number}
          </button>
        ) : (
          <span className="text-slate-500">--</span>
        )}
      </td>
    </tr>
  );
}

function QueueCard({
  queue,
  laneDirectionLabel,
  onSelectEntity,
}: {
  queue: ZoneQueueSummary;
  laneDirectionLabel: 'Inbound' | 'Outbound';
  onSelectEntity: (id: string, type: EntityType) => void;
}) {
  const isInbound = laneDirectionLabel === 'Inbound';

  return (
    <div
      data-testid={`queue-card-${queue.corridor_id}`}
      className="rounded-lg border border-slate-800 bg-slate-950/60 p-3.5 flex flex-col gap-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`px-1.5 py-0.5 rounded text-[10px] font-mono font-bold uppercase border ${
              isInbound
                ? 'bg-sky-950/80 text-sky-300 border-sky-700/70'
                : 'bg-indigo-950/80 text-indigo-300 border-indigo-700/70'
            }`}
          >
            {laneDirectionLabel}
          </span>
          <span className="font-mono text-xs font-bold text-slate-100">
            {queue.corridor_id}
          </span>
          <span className="text-[11px] font-mono text-slate-400">
            {queue.direction}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-3 text-[11px] font-mono">
          <span className="text-slate-300">
            In Transit:{' '}
            <strong className="text-sky-300">{queue.active_transit_count}</strong>
          </span>
          <span className="text-slate-300">
            Queued:{' '}
            <strong
              className={
                queue.queued_count > 0 ? 'text-amber-300' : 'text-slate-200'
              }
            >
              {queue.queued_count}
            </strong>
          </span>
          <span className="text-slate-300">
            <strong className="text-emerald-300">
              {queue.flow_rate_lus_per_min.toFixed(1)}
            </strong>{' '}
            LUs/min
          </span>
        </div>
      </div>

      {queue.queued_lus.length > 0 ? (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
                <th className="py-1 pr-3">TPO</th>
                <th className="py-1 pr-3">Aid</th>
                <th className="py-1 pr-3">SKU</th>
                <th className="py-1 pr-3 text-right">Qty</th>
                <th className="py-1 pr-3 text-right">Priority</th>
                <th className="py-1 pr-3">Release</th>
                <th className="py-1">Order</th>
              </tr>
            </thead>
            <tbody>
              {queue.queued_lus.map((qlu) => (
                <QueuedLURow
                  key={qlu.tpo_id}
                  qlu={qlu}
                  onSelectEntity={onSelectEntity}
                />
              ))}
            </tbody>
          </table>
        </div>
      ) : queue.queued_count > 0 ? (
        <div
          data-testid={`queue-high-speed-${queue.corridor_id}`}
          className="rounded border border-amber-700/50 bg-amber-950/30 px-3 py-2 text-xs font-mono text-amber-200"
        >
          Queued items aggregated in high-speed mode ({queue.queued_count} queued)
        </div>
      ) : (
        <div className="text-xs font-mono text-slate-500">
          No queued loading units waiting on this corridor.
        </div>
      )}
    </div>
  );
}

/**
 * Displays inbound and outbound corridor queue & transit summaries with clickable TPO and Order links.
 */
export const ZoneQueuePanel: React.FC<ZoneQueuePanelProps> = ({
  inboundQueues,
  outboundQueues,
  onSelectEntity,
  title = 'Corridor Queues & Transit',
}) => {
  const hasAny = inboundQueues.length > 0 || outboundQueues.length > 0;

  return (
    <section
      data-testid="zone-queue-panel"
      className="rounded-lg border border-slate-800 bg-slate-900/90 p-4 flex flex-col gap-4"
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <ArrowRight className="w-4 h-4 text-sky-400" />
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-200">
            {title}
          </h2>
        </div>
        <span className="text-[11px] font-mono text-slate-400">
          {inboundQueues.length} Inbound · {outboundQueues.length} Outbound
        </span>
      </div>

      {!hasAny ? (
        <div className="text-xs font-mono text-slate-500">
          No corridor queues connected to this zone.
        </div>
      ) : (
        <div className="flex flex-col gap-3">
          {inboundQueues.map((q) => (
            <QueueCard
              key={`in-${q.corridor_id}`}
              queue={q}
              laneDirectionLabel="Inbound"
              onSelectEntity={onSelectEntity}
            />
          ))}
          {outboundQueues.map((q) => (
            <QueueCard
              key={`out-${q.corridor_id}`}
              queue={q}
              laneDirectionLabel="Outbound"
              onSelectEntity={onSelectEntity}
            />
          ))}
        </div>
      )}
    </section>
  );
};

// =============================================================================
// ZoneLUExplorer
// =============================================================================

export interface ZoneLUExplorerServerQueryPatch {
  offset?: number;
  search?: string;
  luType?: string;
  skuFilter?: string | null;
}

export interface ZoneLUExplorerProps {
  title: string;
  lus: StationaryLUSummary[];
  mode: 'PALLET' | 'TRAY' | 'MIXED';
  skuFilter?: string | null;
  onClearSkuFilter?: () => void;
  onSelectEntity: (id: string, type: EntityType) => void;
  emptyMessage?: string;
  isServerPaginated?: boolean;
  totalLusCount?: number | null;
  filteredLusCount?: number | null;
  hasMoreLus?: boolean;
  serverOffset?: number;
  serverLimit?: number;
  serverSearch?: string;
  serverLuType?: string;
  serverSkuFilter?: string | null;
  onServerQueryChange?: (patch: ZoneLUExplorerServerQueryPatch) => void;
}

const FILTER_OPTIONS_BY_MODE: Record<
  ZoneLUExplorerProps['mode'],
  Array<{ id: LUTypeFilter; label: string }>
> = {
  PALLET: [
    { id: 'ALL', label: 'ALL' },
    { id: 'FULL', label: 'FULL' },
    { id: 'PARTIAL', label: 'PARTIAL' },
    { id: 'INHOMOGENEOUS', label: 'INHOMOGENEOUS' },
  ],
  TRAY: [
    { id: 'ALL', label: 'ALL' },
    { id: 'ROBOT_OK', label: 'ROBOT_OK' },
    { id: 'MANUAL_ONLY', label: 'MANUAL_ONLY' },
  ],
  MIXED: [
    { id: 'ALL', label: 'ALL' },
    { id: 'PALLET', label: 'PALLET' },
    { id: 'TRAY', label: 'TRAY' },
    { id: 'ROBOT_OK', label: 'ROBOT_OK' },
    { id: 'MANUAL_ONLY', label: 'MANUAL_ONLY' },
  ],
};

function matchesLUFilter(lu: StationaryLUSummary, filter: LUTypeFilter): boolean {
  switch (filter) {
    case 'ALL':
      return true;
    case 'FULL':
      return lu.is_full_pallet;
    case 'PARTIAL':
      return !lu.is_full_pallet;
    case 'INHOMOGENEOUS':
      return !lu.is_homogeneous;
    case 'PALLET':
      return lu.loading_aid_type === 'PALLET';
    case 'TRAY':
      return lu.loading_aid_type === 'TRAY';
    case 'ROBOT_OK':
      return lu.is_robot_compatible;
    case 'MANUAL_ONLY':
      return !lu.is_robot_compatible;
  }
}

/**
 * Searchable, filterable, paginated explorer over uncapped stationary Pallets and Trays.
 * Intentionally avoids rendering a cubature bar from StationaryLUSummary.current_load_volume_m3 (0.0);
 * users inspect cubature lazily via EntityInspector drill-down.
 */
export const ZoneLUExplorer: React.FC<ZoneLUExplorerProps> = ({
  title,
  lus,
  mode,
  skuFilter,
  onClearSkuFilter,
  onSelectEntity,
  emptyMessage = 'No loading units currently in this zone.',
  isServerPaginated = false,
  totalLusCount,
  filteredLusCount,
  hasMoreLus = false,
  serverOffset = 0,
  serverLimit = 100,
  serverSearch = '',
  serverLuType = 'ALL',
  serverSkuFilter,
  onServerQueryChange,
}) => {
  const [searchQuery, setSearchQuery] = useState('');
  const [typeFilter, setTypeFilter] = useState<LUTypeFilter>('ALL');
  const [page, setPage] = useState(1);
  const [showAll, setShowAll] = useState(false);

  const filterChips = FILTER_OPTIONS_BY_MODE[mode];

  useEffect(() => {
    setTypeFilter('ALL');
    setPage(1);
  }, [mode]);

  useEffect(() => {
    setPage(1);
  }, [skuFilter, searchQuery, typeFilter]);

  const activeSearch = isServerPaginated ? serverSearch : searchQuery;
  const activeTypeFilter = isServerPaginated
    ? ((serverLuType || 'ALL') as LUTypeFilter)
    : typeFilter;
  const activeSkuFilter =
    isServerPaginated && serverSkuFilter !== undefined ? serverSkuFilter : skuFilter;

  const filteredLus = useMemo(() => {
    if (isServerPaginated) {
      return lus;
    }
    const normalizedSearch = searchQuery.trim().toLowerCase();
    return lus.filter((lu) => {
      if (skuFilter && lu.item_number !== skuFilter) {
        return false;
      }
      if (!matchesLUFilter(lu, typeFilter)) {
        return false;
      }
      if (!normalizedSearch) {
        return true;
      }
      return (
        lu.lu_barcode.toLowerCase().includes(normalizedSearch) ||
        lu.item_number.toLowerCase().includes(normalizedSearch) ||
        lu.pkv_code.toLowerCase().includes(normalizedSearch) ||
        (lu.allocated_order_number ?? '').toLowerCase().includes(normalizedSearch)
      );
    });
  }, [isServerPaginated, lus, skuFilter, typeFilter, searchQuery]);

  const effectiveTotalCount = isServerPaginated
    ? (totalLusCount ?? lus.length)
    : lus.length;
  const effectiveFilteredCount = isServerPaginated
    ? (filteredLusCount ?? effectiveTotalCount)
    : filteredLus.length;

  const effectivePageSize = isServerPaginated ? Math.max(1, serverLimit) : PAGE_SIZE;
  const totalPages = Math.max(1, Math.ceil(effectiveFilteredCount / effectivePageSize));
  const safePage = isServerPaginated
    ? Math.floor(Math.max(0, serverOffset) / effectivePageSize) + 1
    : Math.min(page, totalPages);

  const visibleLus = useMemo(() => {
    if (isServerPaginated || showAll) {
      return filteredLus;
    }
    const start = (safePage - 1) * PAGE_SIZE;
    return filteredLus.slice(start, start + PAGE_SIZE);
  }, [isServerPaginated, filteredLus, safePage, showAll]);

  const rangeStart = isServerPaginated
    ? visibleLus.length === 0
      ? 0
      : serverOffset + 1
    : filteredLus.length === 0
      ? 0
      : showAll
        ? 1
        : (safePage - 1) * PAGE_SIZE + 1;
  const rangeEnd = isServerPaginated
    ? serverOffset + visibleLus.length
    : showAll
      ? filteredLus.length
      : Math.min(filteredLus.length, safePage * PAGE_SIZE);

  const canGoPrev = isServerPaginated ? serverOffset > 0 : !showAll && safePage > 1;
  const canGoNext = isServerPaginated
    ? hasMoreLus || serverOffset + visibleLus.length < effectiveFilteredCount
    : !showAll && safePage < totalPages;
  const showPaginationBar = isServerPaginated
    ? effectiveFilteredCount > effectivePageSize || serverOffset > 0 || hasMoreLus
    : filteredLus.length > PAGE_SIZE;

  const handleSearchInputChange = (nextValue: string) => {
    if (isServerPaginated) {
      onServerQueryChange?.({ search: nextValue, offset: 0 });
    } else {
      setSearchQuery(nextValue);
    }
  };

  const handleTypeChipClick = (nextType: LUTypeFilter) => {
    if (isServerPaginated) {
      onServerQueryChange?.({ luType: nextType, offset: 0 });
    } else {
      setTypeFilter(nextType);
    }
  };

  const handleClearSku = () => {
    if (isServerPaginated) {
      onServerQueryChange?.({ skuFilter: null, offset: 0 });
    }
    onClearSkuFilter?.();
  };

  const handlePrevPage = () => {
    if (isServerPaginated) {
      onServerQueryChange?.({
        offset: Math.max(0, serverOffset - effectivePageSize),
      });
    } else {
      setPage((p) => Math.max(1, p - 1));
    }
  };

  const handleNextPage = () => {
    if (isServerPaginated) {
      onServerQueryChange?.({
        offset: serverOffset + effectivePageSize,
      });
    } else {
      setPage((p) => Math.min(totalPages, p + 1));
    }
  };

  return (
    <section
      data-testid="zone-lu-explorer"
      className="rounded-lg border border-slate-800 bg-slate-900/90 p-4 flex flex-col gap-3"
    >
      {/* Explorer Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Package className="w-4 h-4 text-amber-400" />
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-200">
            {title}
          </h2>
          <span
            data-testid="lu-explorer-count-badge"
            className="px-2 py-0.5 rounded bg-slate-800 text-[11px] font-mono text-slate-300"
          >
            {effectiveFilteredCount.toLocaleString()}
            {effectiveFilteredCount !== effectiveTotalCount
              ? ` / ${effectiveTotalCount.toLocaleString()}`
              : ''}
          </span>
        </div>

        {/* Search Input */}
        <div className="relative w-full sm:w-72">
          <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="text"
            value={activeSearch}
            onChange={(e) => handleSearchInputChange(e.target.value)}
            placeholder="Search barcode, SKU, PKV, order..."
            aria-label="Search loading units"
            data-testid="lu-explorer-search"
            className="w-full pl-8 pr-7 py-1.5 rounded bg-slate-950 border border-slate-700 text-xs font-mono text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-sky-500"
          />
          {activeSearch && (
            <button
              type="button"
              onClick={() => handleSearchInputChange('')}
              aria-label="Clear LU search"
              className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-200"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* Filter Chips & Active SKU Filter */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <Filter className="w-3.5 h-3.5 text-slate-400 mr-0.5" />
          {filterChips.map((chip) => {
            const active = activeTypeFilter === chip.id;
            return (
              <button
                key={chip.id}
                type="button"
                onClick={() => handleTypeChipClick(chip.id)}
                data-testid={`lu-filter-${chip.id}`}
                className={`px-2 py-1 rounded text-[11px] font-mono font-semibold border transition cursor-pointer ${
                  active
                    ? 'bg-sky-950 text-sky-300 border-sky-500'
                    : 'bg-slate-950/70 text-slate-400 border-slate-800 hover:text-slate-200 hover:border-slate-700'
                }`}
              >
                {chip.label}
              </button>
            );
          })}

          {activeSkuFilter && (
            <button
              type="button"
              onClick={handleClearSku}
              data-testid="lu-explorer-sku-filter"
              aria-label={`Clear SKU filter ${activeSkuFilter}`}
              className="inline-flex items-center gap-1.5 px-2 py-1 rounded text-[11px] font-mono font-semibold bg-emerald-950/80 text-emerald-300 border border-emerald-500/70 hover:bg-emerald-900/70 cursor-pointer"
            >
              <span
                className="w-2 h-2 rounded-full"
                style={{ backgroundColor: getSkuDotColor(activeSkuFilter) }}
              />
              <span>SKU: {activeSkuFilter}</span>
              <X className="w-3 h-3" />
            </button>
          )}
        </div>

        <div data-testid="lu-explorer-range" className="text-[11px] font-mono text-slate-400">
          Showing {rangeStart.toLocaleString()}–{rangeEnd.toLocaleString()} of{' '}
          {effectiveFilteredCount.toLocaleString()}
        </div>
      </div>

      {/* LU List */}
      {visibleLus.length === 0 ? (
        <div className="rounded border border-dashed border-slate-800 bg-slate-950/50 p-6 text-center text-xs font-mono text-slate-400">
          {effectiveTotalCount === 0
            ? emptyMessage
            : 'No loading units match the active search or filter.'}
        </div>
      ) : (
        <div className="divide-y divide-slate-800/80 rounded-md border border-slate-800 bg-slate-950/50">
          {visibleLus.map((lu) => {
            const dotColor = getSkuDotColor(lu.item_number);
            const isPallet = lu.loading_aid_type === 'PALLET';
            return (
              <div
                key={lu.lu_id}
                data-testid={`lu-row-${lu.lu_id}`}
                className="px-3 py-2 flex flex-wrap items-center justify-between gap-3 hover:bg-slate-900/70 transition-colors text-xs"
              >
                <div className="flex flex-wrap items-center gap-2.5 min-w-0">
                  {isPallet ? (
                    <PalletMiniToken
                      lu={lu}
                      onClick={() => onSelectEntity(lu.lu_id, 'LU')}
                    />
                  ) : (
                    <TrayMiniToken
                      tray={lu}
                      onClick={() => onSelectEntity(lu.lu_id, 'LU')}
                    />
                  )}

                  <button
                    type="button"
                    onClick={() => onSelectEntity(lu.lu_id, 'LU')}
                    data-testid={`lu-barcode-${lu.lu_id}`}
                    className="font-mono font-bold text-sky-400 hover:text-sky-300 hover:underline cursor-pointer"
                  >
                    {lu.lu_barcode}
                  </button>

                  <span className="inline-flex items-center gap-1.5 font-mono text-slate-200">
                    <span
                      className="w-2 h-2 rounded-full shrink-0"
                      style={{ backgroundColor: dotColor }}
                    />
                    <span>{lu.item_number}</span>
                  </span>

                  <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] font-mono text-slate-300">
                    {lu.pkv_code}
                  </span>

                  <span
                    className={`px-1.5 py-0.5 rounded text-[10px] font-mono font-semibold border ${
                      lu.is_robot_compatible
                        ? 'bg-cyan-950/60 text-cyan-300 border-cyan-700/70'
                        : 'bg-orange-950/60 text-orange-300 border-orange-700/70'
                    }`}
                  >
                    {lu.is_robot_compatible ? 'Robot OK' : 'Manual'}
                  </span>

                  {!lu.is_homogeneous && (
                    <span className="px-1.5 py-0.5 rounded text-[10px] font-mono font-semibold border border-dashed border-cyan-400 bg-cyan-950/50 text-cyan-300">
                      Mixed
                    </span>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-4 font-mono text-[11px]">
                  <span className="text-slate-200">
                    <strong>{lu.quantity_cases}</strong> cases
                    {isPallet && (
                      <span className="text-slate-400 ml-1.5">
                        ({lu.quantity_layers} layers)
                      </span>
                    )}
                  </span>

                  <span className="text-slate-400">
                    Entered {formatTimelineTime(lu.enter_sim_time)}
                  </span>

                  {lu.allocated_order_number ? (
                    <button
                      type="button"
                      onClick={() =>
                        onSelectEntity(
                          lu.allocated_order_number as string,
                          inferOrderEntityType(lu.allocated_order_number as string)
                        )
                      }
                      data-testid={`lu-order-${lu.lu_id}`}
                      className="text-amber-300 hover:text-amber-200 hover:underline font-semibold cursor-pointer"
                    >
                      {lu.allocated_order_number}
                    </button>
                  ) : (
                    <span className="text-slate-500">Unallocated</span>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Pagination Bar */}
      {showPaginationBar && (
        <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              data-testid="lu-page-prev"
              disabled={!canGoPrev}
              onClick={handlePrevPage}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-slate-950 border border-slate-700 text-xs font-mono text-slate-200 disabled:opacity-40 hover:bg-slate-800 cursor-pointer disabled:cursor-not-allowed"
            >
              <ChevronLeft className="w-3.5 h-3.5" />
              Previous
            </button>
            <span className="px-2 text-xs font-mono text-slate-400">
              Page {safePage} of {totalPages}
            </span>
            <button
              type="button"
              data-testid="lu-page-next"
              disabled={!canGoNext}
              onClick={handleNextPage}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-slate-950 border border-slate-700 text-xs font-mono text-slate-200 disabled:opacity-40 hover:bg-slate-800 cursor-pointer disabled:cursor-not-allowed"
            >
              Next
              <ChevronRight className="w-3.5 h-3.5" />
            </button>
          </div>

          {!isServerPaginated && (
            <button
              type="button"
              onClick={() => setShowAll((prev) => !prev)}
              className="px-2.5 py-1 rounded bg-slate-950 border border-slate-700 text-xs font-mono text-sky-300 hover:bg-slate-800 cursor-pointer"
            >
              {showAll ? `Paginate (${PAGE_SIZE})` : `Show All (${filteredLus.length})`}
            </button>
          )}
        </div>
      )}
    </section>
  );
};

// =============================================================================
// ZoneStationGrid
// =============================================================================

export interface ZoneStationGridProps {
  title?: string;
  stations: ZoneStationDetail[];
  onSelectEntity: (id: string, type: EntityType) => void;
  emptyMessage?: string;
}

function readDetailNumber(
  details: Record<string, unknown> | null | undefined,
  key: string
): number | null {
  if (!details) return null;
  const val = details[key];
  return typeof val === 'number' && Number.isFinite(val) ? val : null;
}

function readDetailString(
  details: Record<string, unknown> | null | undefined,
  key: string
): string | null {
  if (!details) return null;
  const val = details[key];
  return typeof val === 'string' && val.length > 0 ? val : null;
}

function renderStationOrderDetails(st: ZoneStationDetail) {
  const details = st.order_details;
  if (!details) return null;

  if (st.station_type === 'REPACKING') {
    const layersCompleted = readDetailNumber(details, 'layers_completed');
    const layersToRepack = readDetailNumber(details, 'layers_to_repack');
    const casesYielded = readDetailNumber(details, 'cases_yielded');
    const casesToYield = readDetailNumber(details, 'cases_to_yield');

    return (
      <div className="flex flex-wrap items-center gap-3 text-[11px] font-mono text-slate-300">
        {layersCompleted != null && layersToRepack != null && (
          <span>
            Layers:{' '}
            <strong className="text-amber-300">
              {layersCompleted} / {layersToRepack}
            </strong>
          </span>
        )}
        {casesYielded != null && casesToYield != null && (
          <span>
            Cases:{' '}
            <strong className="text-slate-100">
              {casesYielded} / {casesToYield}
            </strong>
          </span>
        )}
      </div>
    );
  }

  const customerNumber = readDetailString(details, 'customer_number');
  const casesPicked = readDetailNumber(details, 'cases_picked');
  const casesRequired = readDetailNumber(details, 'cases_required');

  return (
    <div className="flex flex-wrap items-center gap-3 text-[11px] font-mono text-slate-300">
      {customerNumber && (
        <span>
          Customer: <strong className="text-purple-300">{customerNumber}</strong>
        </span>
      )}
      {casesPicked != null && casesRequired != null && (
        <span>
          Cases:{' '}
          <strong className="text-slate-100">
            {casesPicked} / {casesRequired}
          </strong>
        </span>
      )}
    </div>
  );
}

/**
 * Renders Repacking or Picking stations with replay-accurate status filtering (status !== 'IDLE'),
 * operator badges, guarded active order progress, and staging countdown urgency.
 */
export const ZoneStationGrid: React.FC<ZoneStationGridProps> = ({
  title = 'Stations',
  stations,
  onSelectEntity,
  emptyMessage = 'No stations configured in this zone.',
}) => {
  const [filter, setFilter] = useState<StationFilter>('ALL');

  const counts = useMemo(() => {
    let robot = 0;
    let worker = 0;
    let active = 0;
    for (const st of stations) {
      if (st.operator_type === 'ROBOT') robot += 1;
      else worker += 1;
      // Derive busyness from historical snapshot status rather than live DB is_busy.
      if (st.status !== 'IDLE') active += 1;
    }
    return { all: stations.length, robot, worker, active };
  }, [stations]);

  const filteredStations = useMemo(() => {
    return stations.filter((st) => {
      if (filter === 'ROBOT') return st.operator_type === 'ROBOT';
      if (filter === 'WORKER') return st.operator_type === 'WORKER';
      if (filter === 'ACTIVE') return st.status !== 'IDLE';
      return true;
    });
  }, [stations, filter]);

  const filterPills: Array<{ id: StationFilter; label: string; count: number }> = [
    { id: 'ALL', label: 'ALL', count: counts.all },
    { id: 'ROBOT', label: 'ROBOT', count: counts.robot },
    { id: 'WORKER', label: 'WORKER', count: counts.worker },
    { id: 'ACTIVE', label: 'ACTIVE', count: counts.active },
  ];

  return (
    <section
      data-testid="zone-station-grid"
      className="rounded-lg border border-slate-800 bg-slate-900/90 p-4 flex flex-col gap-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Cpu className="w-4 h-4 text-sky-400" />
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-200">
            {title}
          </h2>
          <span className="px-2 py-0.5 rounded bg-slate-800 text-[11px] font-mono text-slate-300">
            {filteredStations.length}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {filterPills.map((pill) => {
            const isSelected = filter === pill.id;
            return (
              <button
                key={pill.id}
                type="button"
                onClick={() => setFilter(pill.id)}
                data-testid={`station-filter-${pill.id}`}
                className={`px-2 py-1 rounded text-[11px] font-mono font-semibold border transition cursor-pointer ${
                  isSelected
                    ? 'bg-sky-950 text-sky-300 border-sky-500'
                    : 'bg-slate-950/70 text-slate-400 border-slate-800 hover:text-slate-200 hover:border-slate-700'
                }`}
              >
                {pill.label} ({pill.count})
              </button>
            );
          })}
        </div>
      </div>

      {filteredStations.length === 0 ? (
        <div className="rounded border border-dashed border-slate-800 bg-slate-950/50 p-6 text-center text-xs font-mono text-slate-400">
          {stations.length === 0
            ? emptyMessage
            : 'No stations match the selected filter.'}
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {filteredStations.map((st) => {
            const hasActiveOrder = st.active_order_id != null;
            const orderEntityType: 'RPO' | 'PIO' =
              st.order_type ?? (st.station_type === 'REPACKING' ? 'RPO' : 'PIO');
            const isOverdue =
              st.staging_countdown_s != null && st.staging_countdown_s < 0;
            const isUrgent =
              st.staging_countdown_s != null &&
              st.staging_countdown_s >= 0 &&
              st.staging_countdown_s <= 60;
            const showCountdown =
              st.station_type === 'PICKING' || st.staging_countdown_s != null;

            return (
              <div
                key={st.station_id}
                data-testid={`detail-station-${st.station_code}`}
                className="rounded-lg border border-slate-800 bg-slate-950/65 p-3.5 flex flex-col gap-2.5"
              >
                {/* Station Header */}
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <button
                      type="button"
                      onClick={() => onSelectEntity(st.station_id, 'STATION')}
                      data-testid={`station-link-${st.station_code}`}
                      className="font-mono text-sm font-bold text-sky-400 hover:text-sky-300 hover:underline cursor-pointer"
                    >
                      {st.station_code}
                    </button>
                    <OperatorBadge operatorType={st.operator_type} />
                  </div>
                  <StatusPill status={st.status} />
                </div>

                {/* Processing Rate */}
                {st.processing_time_per_unit_s != null && (
                  <div className="text-[11px] font-mono text-slate-400 flex items-center gap-1.5">
                    <Layers className="w-3.5 h-3.5 text-slate-500" />
                    <span>Cycle Rate:</span>
                    <strong className="text-slate-200">
                      {st.processing_time_per_unit_s}s/unit
                    </strong>
                  </div>
                )}

                {/* Active Order Block (guarded on active_order_id != null) */}
                {hasActiveOrder ? (
                  <div
                    data-testid={`station-active-order-${st.station_code}`}
                    className="rounded border border-slate-800 bg-slate-900/80 p-2.5 flex flex-col gap-2"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-mono">
                      <div className="flex items-center gap-1.5">
                        <span className="text-slate-400">{orderEntityType}:</span>
                        <button
                          type="button"
                          onClick={() =>
                            onSelectEntity(
                              st.active_order_id as string,
                              orderEntityType
                            )
                          }
                          data-testid={`station-order-link-${st.station_code}`}
                          className="text-amber-300 hover:text-amber-200 hover:underline font-bold cursor-pointer"
                        >
                          {st.active_order_number ?? st.active_order_id}
                        </button>
                      </div>

                      {st.current_lu_id ? (
                        <button
                          type="button"
                          onClick={() =>
                            onSelectEntity(st.current_lu_id as string, 'LU')
                          }
                          data-testid={`station-lu-link-${st.station_code}`}
                          className="text-sky-400 hover:text-sky-300 hover:underline font-semibold cursor-pointer"
                        >
                          {st.current_lu_barcode ?? st.current_lu_id}
                        </button>
                      ) : (
                        <span className="text-slate-500 text-[11px]">
                          No LU docked
                        </span>
                      )}
                    </div>

                    {renderStationOrderDetails(st)}

                    {/* Progress Bar */}
                    <div className="space-y-1">
                      <div className="flex items-center justify-between text-[11px] font-mono text-slate-300">
                        <span>
                          Progress: {st.progress_completed} / {st.progress_total}
                        </span>
                        <span className="font-bold text-emerald-300">
                          {st.progress_pct.toFixed(0)}%
                        </span>
                      </div>
                      <div
                        role="progressbar"
                        aria-valuenow={Math.round(st.progress_pct)}
                        aria-valuemin={0}
                        aria-valuemax={100}
                        className="w-full h-1.5 rounded-full bg-slate-800 overflow-hidden"
                      >
                        <div
                          className={`h-full rounded-full transition-all duration-300 ${
                            st.station_type === 'REPACKING'
                              ? 'bg-amber-500'
                              : 'bg-purple-500'
                          }`}
                          style={{
                            width: `${Math.min(100, Math.max(0, st.progress_pct))}%`,
                          }}
                        />
                      </div>
                    </div>
                  </div>
                ) : (
                  <div
                    data-testid={`station-idle-${st.station_code}`}
                    className="rounded border border-dashed border-slate-800 bg-slate-900/40 px-2.5 py-2 text-[11px] font-mono text-slate-500"
                  >
                    Station idle — awaiting next order assignment
                  </div>
                )}

                {/* Staging Countdown (Zone 4 Picking) */}
                {showCountdown && (
                  <div
                    data-testid={`station-countdown-${st.station_code}`}
                    className={`rounded border px-2.5 py-1.5 flex items-center justify-between text-[11px] font-mono ${
                      isOverdue
                        ? 'border-red-500/70 bg-red-950/50 text-red-300 font-bold'
                        : isUrgent
                        ? 'border-amber-500/70 bg-amber-950/40 text-amber-300 font-bold'
                        : 'border-slate-800 bg-slate-900/60 text-slate-300'
                    }`}
                  >
                    <span className="inline-flex items-center gap-1.5">
                      <Clock className="w-3.5 h-3.5 shrink-0" />
                      Staging Due
                    </span>
                    <span>{formatCountdown(st.staging_countdown_s)}</span>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
};
