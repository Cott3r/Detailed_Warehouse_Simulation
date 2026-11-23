import React, { useEffect, useMemo, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Boxes,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Cpu,
  Layers,
  Package,
  Search,
  Truck,
  X,
} from 'lucide-react';
import { formatCountdown, getSkuDotColor } from '../ZoneCard';
import {
  ZoneLUExplorer,
  type ZoneLUExplorerServerQueryPatch,
  ZoneMetricTile,
  ZoneQueuePanel,
  ZoneStationGrid,
} from './ZoneDetailShared';
import type {
  EntityType,
  HealthLevel,
  SKUBreakdownItem,
  ZoneDetailResponse,
} from '../../types/warehouse';

const SKU_CLIENT_PAGE_SIZE = 50;
const SKU_SERVER_PAGE_SIZE = 100;

export interface ZoneDetailViewProps {
  detail: ZoneDetailResponse;
  onSelectEntity: (id: string, type: EntityType) => void;
  skuOffset?: number;
  skuLimit?: number;
  totalSkusCount?: number | null;
  filteredSkusCount?: number | null;
  hasMoreSkus?: boolean;
  skuSearch?: string;
  onSkuSearchChange?: (search: string) => void;
  onSkuPageChange?: (nextOffset: number) => void;
  onSkuFilterClick?: (sku: string | null) => void;
  activeSkuFilter?: string | null;
  luOffset?: number;
  luLimit?: number;
  luSearch?: string;
  luTypeFilter?: string;
  onLuServerQueryChange?: (patch: ZoneLUExplorerServerQueryPatch) => void;
}

function asMetricNumber(value: unknown, fallback: number): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback;
}

function asHealthLevel(value: unknown): HealthLevel {
  if (value === 'AMBER' || value === 'CRIMSON' || value === 'EMERALD') {
    return value;
  }
  return 'EMERALD';
}

function parseSkuTrayCounts(raw: unknown): Array<[string, number]> {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
    return [];
  }
  const entries: Array<[string, number]> = [];
  for (const [sku, count] of Object.entries(raw as Record<string, unknown>)) {
    if (typeof count === 'number' && Number.isFinite(count) && count >= 0) {
      entries.push([sku, count]);
    }
  }
  return entries.sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}

function computeStationFleetStats(detail: ZoneDetailResponse) {
  const stations = detail.stations;
  const totalStations =
    stations.length > 0
      ? stations.length
      : asMetricNumber(detail.metrics.total_stations, 0);

  // Derive active/idle from historical snapshot `status` rather than live DB `is_busy`.
  const activeStations =
    stations.length > 0
      ? stations.filter((st) => st.status !== 'IDLE').length
      : asMetricNumber(detail.metrics.busy_stations, 0);
  const idleStations =
    stations.length > 0
      ? stations.length - activeStations
      : asMetricNumber(detail.metrics.idle_stations, 0);

  const fallbackRobots = stations.filter((st) => st.operator_type === 'ROBOT').length;
  const fallbackWorkers = stations.filter((st) => st.operator_type === 'WORKER').length;

  const robotStations = asMetricNumber(detail.metrics.robot_stations, fallbackRobots);
  const workerStations = asMetricNumber(detail.metrics.worker_stations, fallbackWorkers);

  return {
    totalStations,
    activeStations,
    idleStations,
    robotStations,
    workerStations,
  };
}

function AbcClassBadge({ abcClass }: { abcClass: SKUBreakdownItem['abc_class'] }) {
  const style =
    abcClass === 'A'
      ? 'bg-emerald-950/80 text-emerald-300 border-emerald-600/70'
      : abcClass === 'B'
      ? 'bg-amber-950/80 text-amber-300 border-amber-600/70'
      : 'bg-slate-800 text-slate-300 border-slate-600';

  return (
    <span
      className={`inline-flex items-center justify-center w-6 h-5 rounded text-[10px] font-mono font-bold border ${style}`}
    >
      {abcClass}
    </span>
  );
}

function buildLUExplorerServerProps(props: ZoneDetailViewProps) {
  const {
    detail,
    luOffset,
    luLimit,
    luSearch,
    luTypeFilter,
    activeSkuFilter,
    onLuServerQueryChange,
  } = props;
  if (!detail.is_paginated) {
    return {};
  }
  return {
    isServerPaginated: true,
    totalLusCount: detail.total_lus_count,
    filteredLusCount: detail.filtered_lus_count ?? detail.total_lus_count,
    hasMoreLus: Boolean(detail.has_more_lus),
    serverOffset: luOffset ?? 0,
    serverLimit: luLimit ?? 100,
    serverSearch: luSearch ?? '',
    serverLuType: luTypeFilter ?? 'ALL',
    serverSkuFilter: activeSkuFilter ?? null,
    onServerQueryChange: onLuServerQueryChange,
  };
}

function useSkuPagination<T>(
  rows: T[],
  props: ZoneDetailViewProps,
  defaultTotalCount: number,
  matchesSearch: (row: T, queryLower: string) => boolean
) {
  const {
    detail,
    skuOffset = 0,
    skuLimit = SKU_SERVER_PAGE_SIZE,
    totalSkusCount,
    filteredSkusCount,
    hasMoreSkus,
    skuSearch = '',
    onSkuSearchChange,
    onSkuPageChange,
  } = props;

  const isServerPaginated = Boolean(detail.is_paginated);
  const [localSearch, setLocalSearch] = useState('');
  const [localPage, setLocalPage] = useState(1);

  useEffect(() => {
    setLocalPage(1);
  }, [localSearch, rows.length]);

  const showControls = isServerPaginated || rows.length > SKU_CLIENT_PAGE_SIZE;

  const filteredClientRows = useMemo(() => {
    if (isServerPaginated || !showControls) {
      return rows;
    }
    const q = localSearch.trim().toLowerCase();
    if (!q) {
      return rows;
    }
    return rows.filter((row) => matchesSearch(row, q));
  }, [isServerPaginated, showControls, rows, localSearch, matchesSearch]);

  const effectiveTotalSkus =
    totalSkusCount ?? detail.total_skus_count ?? defaultTotalCount;
  const effectiveFilteredSkus = isServerPaginated
    ? (filteredSkusCount ?? detail.filtered_skus_count ?? effectiveTotalSkus)
    : filteredClientRows.length;

  const pageSize = isServerPaginated ? Math.max(1, skuLimit) : SKU_CLIENT_PAGE_SIZE;
  const totalPages = Math.max(1, Math.ceil(effectiveFilteredSkus / pageSize));
  const safePage = isServerPaginated
    ? Math.floor(Math.max(0, skuOffset) / pageSize) + 1
    : Math.min(localPage, totalPages);

  const visibleRows = useMemo(() => {
    if (isServerPaginated || !showControls) {
      return rows;
    }
    const start = (safePage - 1) * SKU_CLIENT_PAGE_SIZE;
    return filteredClientRows.slice(start, start + SKU_CLIENT_PAGE_SIZE);
  }, [isServerPaginated, showControls, rows, filteredClientRows, safePage]);

  const rangeStart = isServerPaginated
    ? visibleRows.length === 0
      ? 0
      : skuOffset + 1
    : visibleRows.length === 0
      ? 0
      : (safePage - 1) * SKU_CLIENT_PAGE_SIZE + 1;
  const rangeEnd = isServerPaginated
    ? skuOffset + visibleRows.length
    : (safePage - 1) * SKU_CLIENT_PAGE_SIZE + visibleRows.length;

  const canPrev = isServerPaginated ? skuOffset > 0 : safePage > 1;
  const canNext = isServerPaginated
    ? Boolean(hasMoreSkus ?? detail.has_more_skus) ||
      skuOffset + visibleRows.length < effectiveFilteredSkus
    : safePage < totalPages;

  const handleSearchChange = (nextSearch: string) => {
    if (isServerPaginated) {
      onSkuSearchChange?.(nextSearch);
    } else {
      setLocalSearch(nextSearch);
    }
  };

  const handlePrev = () => {
    if (isServerPaginated) {
      onSkuPageChange?.(Math.max(0, skuOffset - pageSize));
    } else {
      setLocalPage((p) => Math.max(1, p - 1));
    }
  };

  const handleNext = () => {
    if (isServerPaginated) {
      onSkuPageChange?.(skuOffset + pageSize);
    } else {
      setLocalPage((p) => Math.min(totalPages, p + 1));
    }
  };

  return {
    isServerPaginated,
    showControls,
    visibleRows,
    effectiveTotalSkus,
    effectiveFilteredSkus,
    searchValue: isServerPaginated ? skuSearch : localSearch,
    handleSearchChange,
    rangeStart,
    rangeEnd,
    safePage,
    totalPages,
    canPrev,
    canNext,
    handlePrev,
    handleNext,
  };
}

function SkuSearchInput({
  value,
  onChange,
}: {
  value: string;
  onChange: (nextValue: string) => void;
}) {
  return (
    <div className="relative w-full sm:w-64">
      <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
      <input
        type="text"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder="Search SKU or name..."
        aria-label="Search SKUs"
        data-testid="sku-table-search"
        className="w-full pl-8 pr-7 py-1.5 rounded bg-slate-950 border border-slate-700 text-xs font-mono text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-sky-500"
      />
      {value && (
        <button
          type="button"
          onClick={() => onChange('')}
          aria-label="Clear SKU search"
          className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-200"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      )}
    </div>
  );
}

function SkuPaginationFooter({
  rangeStart,
  rangeEnd,
  filteredCount,
  safePage,
  totalPages,
  canPrev,
  canNext,
  onPrev,
  onNext,
}: {
  rangeStart: number;
  rangeEnd: number;
  filteredCount: number;
  safePage: number;
  totalPages: number;
  canPrev: boolean;
  canNext: boolean;
  onPrev: () => void;
  onNext: () => void;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
      <div data-testid="sku-table-range" className="text-[11px] font-mono text-slate-400">
        Showing {rangeStart.toLocaleString()}–{rangeEnd.toLocaleString()} of{' '}
        {filteredCount.toLocaleString()}
      </div>
      <div className="flex items-center gap-1.5">
        <button
          type="button"
          data-testid="sku-page-prev"
          disabled={!canPrev}
          onClick={onPrev}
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
          data-testid="sku-page-next"
          disabled={!canNext}
          onClick={onNext}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-slate-950 border border-slate-700 text-xs font-mono text-slate-200 disabled:opacity-40 hover:bg-slate-800 cursor-pointer disabled:cursor-not-allowed"
        >
          Next
          <ChevronRight className="w-3.5 h-3.5" />
        </button>
      </div>
    </div>
  );
}

// =============================================================================
// Zone 1: High Bay Reserve
// =============================================================================

/**
 * Full High Bay Reserve view: KPI strip, interactive SKU breakdown table,
 * Pallet Explorer, and Corridor A queues.
 */
export const HighBayDetailView: React.FC<ZoneDetailViewProps> = (props) => {
  const {
    detail,
    onSelectEntity,
    onSkuFilterClick,
    activeSkuFilter,
  } = props;
  const [selectedSku, setSelectedSku] = useState<string | null>(null);

  const effectiveSkuFilter =
    activeSkuFilter !== undefined ? activeSkuFilter : selectedSku;

  const totalPallets = asMetricNumber(
    detail.metrics.total_pallets,
    detail.stationary_lus.length
  );
  const fullPallets = asMetricNumber(
    detail.metrics.full_pallets_count,
    detail.stationary_lus.filter((lu) => lu.is_full_pallet).length
  );
  const partialPallets = asMetricNumber(
    detail.metrics.partial_pallets_count,
    detail.stationary_lus.filter((lu) => !lu.is_full_pallet).length
  );
  const totalCases = asMetricNumber(
    detail.metrics.total_cases,
    detail.stationary_lus.reduce((sum, lu) => sum + lu.quantity_cases, 0)
  );

  const defaultTotalSkus =
    typeof detail.metrics.active_sku_count === 'number'
      ? detail.metrics.active_sku_count
      : detail.sku_breakdown.length;

  const skuPagination = useSkuPagination(
    detail.sku_breakdown,
    props,
    defaultTotalSkus,
    (sku, q) =>
      sku.item_number.toLowerCase().includes(q) ||
      sku.item_name.toLowerCase().includes(q)
  );

  const toggleSku = (itemNumber: string) => {
    const nextSku = effectiveSkuFilter === itemNumber ? null : itemNumber;
    if (onSkuFilterClick) {
      onSkuFilterClick(nextSku);
    } else {
      setSelectedSku(nextSku);
    }
  };

  return (
    <div data-testid="zone-view-high-bay" className="flex flex-col gap-5">
      {/* KPI Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <ZoneMetricTile
          label="Total Pallets"
          value={totalPallets.toLocaleString()}
          accentClass="text-sky-300"
          icon={<Boxes className="w-5 h-5 text-sky-400/80" />}
        />
        <ZoneMetricTile
          label="Full Pallets"
          value={fullPallets.toLocaleString()}
          accentClass="text-slate-100"
          icon={<Package className="w-5 h-5 text-emerald-400/80" />}
        />
        <ZoneMetricTile
          label="Partial Pallets"
          value={partialPallets.toLocaleString()}
          accentClass="text-amber-300"
          icon={<Layers className="w-5 h-5 text-amber-400/80" />}
        />
        <ZoneMetricTile
          label="Total Cases"
          value={totalCases.toLocaleString()}
          accentClass="text-cyan-300"
          icon={<Activity className="w-5 h-5 text-cyan-400/80" />}
        />
      </div>

      {/* Interactive SKU Breakdown Table */}
      <section
        data-testid="high-bay-sku-table"
        className="rounded-lg border border-slate-800 bg-slate-900/90 p-4 flex flex-col gap-3"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Layers className="w-4 h-4 text-cyan-400" />
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-200">
              SKU Breakdown
            </h2>
            <span
              data-testid="high-bay-sku-count-badge"
              className="px-2 py-0.5 rounded bg-slate-800 text-[11px] font-mono text-slate-300"
            >
              {skuPagination.effectiveFilteredSkus !== skuPagination.effectiveTotalSkus
                ? `${skuPagination.effectiveFilteredSkus.toLocaleString()} / ${skuPagination.effectiveTotalSkus.toLocaleString()} SKUs`
                : `${skuPagination.effectiveTotalSkus.toLocaleString()} SKUs`}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            {skuPagination.showControls && (
              <SkuSearchInput
                value={skuPagination.searchValue}
                onChange={skuPagination.handleSearchChange}
              />
            )}
            <span className="text-[11px] font-mono text-slate-400">
              Click a SKU row to filter pallets below
            </span>
          </div>
        </div>

        {skuPagination.visibleRows.length === 0 ? (
          <div className="rounded border border-dashed border-slate-800 bg-slate-950/50 p-5 text-center text-xs font-mono text-slate-400">
            {skuPagination.effectiveTotalSkus === 0
              ? 'No SKUs currently stored in High Bay Reserve.'
              : 'No SKUs match the active search.'}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-slate-800 text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
                  <th className="py-2 pr-3">SKU</th>
                  <th className="py-2 pr-3">Name</th>
                  <th className="py-2 pr-3 text-center">ABC</th>
                  <th className="py-2 pr-3 text-right">Pallets</th>
                  <th className="py-2 pr-3 text-right">Full</th>
                  <th className="py-2 pr-3 text-right">Partial</th>
                  <th className="py-2 text-right">Total Cases</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {skuPagination.visibleRows.map((sku) => {
                  const isSelected = effectiveSkuFilter === sku.item_number;
                  return (
                    <tr
                      key={sku.item_id}
                      role="button"
                      tabIndex={0}
                      aria-pressed={isSelected}
                      data-testid={`sku-row-${sku.item_number}`}
                      onClick={() => toggleSku(sku.item_number)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          toggleSku(sku.item_number);
                        }
                      }}
                      className={`cursor-pointer transition-colors ${
                        isSelected
                          ? 'bg-sky-950/60 text-sky-100'
                          : 'hover:bg-slate-800/50 text-slate-200'
                      }`}
                    >
                      <td className="py-2 pr-3 font-mono font-semibold">
                        <span className="inline-flex items-center gap-2">
                          <span
                            className="w-2.5 h-2.5 rounded-full shrink-0"
                            style={{ backgroundColor: getSkuDotColor(sku.item_number) }}
                          />
                          <span>{sku.item_number}</span>
                        </span>
                      </td>
                      <td className="py-2 pr-3 text-slate-300">{sku.item_name}</td>
                      <td className="py-2 pr-3 text-center">
                        <AbcClassBadge abcClass={sku.abc_class} />
                      </td>
                      <td className="py-2 pr-3 text-right font-mono font-semibold">
                        {sku.pallet_count}
                      </td>
                      <td className="py-2 pr-3 text-right font-mono text-emerald-300">
                        {sku.full_pallet_count}
                      </td>
                      <td className="py-2 pr-3 text-right font-mono text-amber-300">
                        {sku.partial_pallet_count}
                      </td>
                      <td className="py-2 text-right font-mono font-bold text-cyan-300">
                        {sku.total_cases.toLocaleString()}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {skuPagination.showControls && (
          <SkuPaginationFooter
            rangeStart={skuPagination.rangeStart}
            rangeEnd={skuPagination.rangeEnd}
            filteredCount={skuPagination.effectiveFilteredSkus}
            safePage={skuPagination.safePage}
            totalPages={skuPagination.totalPages}
            canPrev={skuPagination.canPrev}
            canNext={skuPagination.canNext}
            onPrev={skuPagination.handlePrev}
            onNext={skuPagination.handleNext}
          />
        )}
      </section>

      {/* Pallet Inventory */}
      <ZoneLUExplorer
        title="Pallet Inventory"
        lus={detail.stationary_lus}
        mode="PALLET"
        skuFilter={effectiveSkuFilter}
        onClearSkuFilter={() => {
          if (onSkuFilterClick) {
            onSkuFilterClick(null);
          } else {
            setSelectedSku(null);
          }
        }}
        onSelectEntity={onSelectEntity}
        emptyMessage="No pallets currently stored in High Bay Reserve."
        {...buildLUExplorerServerProps(props)}
      />

      {/* Corridor Queues */}
      <ZoneQueuePanel
        inboundQueues={detail.inbound_queues}
        outboundQueues={detail.outbound_queues}
        onSelectEntity={onSelectEntity}
      />
    </div>
  );
};

// =============================================================================
// Zone 2: Repacking Stations
// =============================================================================

/**
 * Full Repacking Stations view: station fleet KPIs, individual Robot/Worker station cards,
 * docked At-Station LUs, and inbound/outbound corridor queues.
 */
export const RepackingDetailView: React.FC<ZoneDetailViewProps> = (props) => {
  const { detail, onSelectEntity } = props;
  const fleet = computeStationFleetStats(detail);

  return (
    <div data-testid="zone-view-repacking" className="flex flex-col gap-5">
      {/* Station Fleet KPIs */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <ZoneMetricTile
          label="Total Stations"
          value={fleet.totalStations}
          accentClass="text-amber-300"
          icon={<Cpu className="w-5 h-5 text-amber-400/80" />}
        />
        <ZoneMetricTile
          label="Active"
          value={fleet.activeStations}
          accentClass="text-emerald-300"
          subtext="Status != IDLE"
        />
        <ZoneMetricTile
          label="Idle"
          value={fleet.idleStations}
          accentClass="text-slate-300"
          subtext="Available capacity"
        />
        <ZoneMetricTile
          label="Robots / Workers"
          value={`${fleet.robotStations} / ${fleet.workerStations}`}
          accentClass="text-cyan-300"
          subtext={`${fleet.robotStations} Robots · ${fleet.workerStations} Workers`}
        />
      </div>

      {/* Individual Stations */}
      <ZoneStationGrid
        title="Repacking Stations"
        stations={detail.stations}
        onSelectEntity={onSelectEntity}
        emptyMessage="No repacking stations configured."
      />

      {/* At-Station LUs */}
      <ZoneLUExplorer
        title="At-Station Loading Units"
        lus={detail.stationary_lus}
        mode="MIXED"
        onSelectEntity={onSelectEntity}
        emptyMessage="No pallets or staging trays currently docked at repacking stations."
        {...buildLUExplorerServerProps(props)}
      />

      {/* Corridor Queues */}
      <ZoneQueuePanel
        inboundQueues={detail.inbound_queues}
        outboundQueues={detail.outbound_queues}
        onSelectEntity={onSelectEntity}
      />
    </div>
  );
};

// =============================================================================
// Zone 3: Picking Reserve (SCP Reserve)
// =============================================================================

/**
 * Full Picking Reserve view: Reserve health & tray capacity panel (with max_trays===0 guard),
 * SKU distribution read from metrics.sku_tray_counts, Tray Explorer, and Corridor B/C queues.
 */
export const PickingReserveDetailView: React.FC<ZoneDetailViewProps> = (props) => {
  const {
    detail,
    onSelectEntity,
    hasMoreSkus,
    onSkuFilterClick,
    activeSkuFilter,
  } = props;
  const [selectedSku, setSelectedSku] = useState<string | null>(null);

  const effectiveSkuFilter =
    activeSkuFilter !== undefined ? activeSkuFilter : selectedSku;

  const currentTrays = asMetricNumber(
    detail.metrics.current_trays,
    detail.stationary_lus.length
  );
  const inboundReservedTrays = asMetricNumber(
    detail.metrics.inbound_reserved_trays,
    0
  );
  const maxTrays = asMetricNumber(detail.metrics.max_trays, 0);
  const safeUtilizationPct =
    maxTrays > 0
      ? asMetricNumber(
          detail.metrics.utilization_pct,
          (currentTrays / maxTrays) * 100
        )
      : 0;
  const hoursOfSupply = asMetricNumber(detail.metrics.hours_of_supply, 0);
  const targetHoursOfSupply = asMetricNumber(
    detail.metrics.target_hours_of_supply,
    0
  );
  const healthLevel = asHealthLevel(detail.metrics.health_level);

  // Zone 3 intentionally leaves detail.sku_breakdown empty; read metrics.sku_tray_counts.
  const skuEntries = useMemo(
    () => parseSkuTrayCounts(detail.metrics.sku_tray_counts),
    [detail.metrics.sku_tray_counts]
  );
  const totalSkuTrays = useMemo(
    () => skuEntries.reduce((sum, [, count]) => sum + count, 0),
    [skuEntries]
  );

  const defaultTotalSkus =
    typeof detail.metrics.stocked_sku_count === 'number'
      ? detail.metrics.stocked_sku_count
      : skuEntries.length;

  const skuPagination = useSkuPagination(
    skuEntries,
    props,
    defaultTotalSkus,
    ([itemNumber], q) => itemNumber.toLowerCase().includes(q)
  );

  const shareDenominator =
    detail.is_paginated || detail.has_more_skus || Boolean(hasMoreSkus)
      ? currentTrays > 0
        ? currentTrays
        : totalSkuTrays
      : totalSkuTrays;

  const healthBadgeStyle =
    healthLevel === 'CRIMSON'
      ? 'bg-red-950 text-red-300 border-red-500'
      : healthLevel === 'AMBER'
      ? 'bg-amber-950 text-amber-300 border-amber-500'
      : 'bg-emerald-950 text-emerald-300 border-emerald-500';

  const barColor =
    healthLevel === 'CRIMSON'
      ? 'bg-red-500'
      : healthLevel === 'AMBER'
      ? 'bg-amber-500'
      : 'bg-emerald-500';

  const toggleSku = (itemNumber: string) => {
    const nextSku = effectiveSkuFilter === itemNumber ? null : itemNumber;
    if (onSkuFilterClick) {
      onSkuFilterClick(nextSku);
    } else {
      setSelectedSku(nextSku);
    }
  };

  return (
    <div data-testid="zone-view-picking-reserve" className="flex flex-col gap-5">
      {/* Reserve Health & Capacity Panel */}
      <section className="rounded-lg border border-slate-800 bg-slate-900/90 p-4 flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Boxes className="w-4 h-4 text-emerald-400" />
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-200">
              Reserve Health & Capacity
            </h2>
          </div>
          <span
            data-testid={`reserve-health-badge-${healthLevel}`}
            className={`px-2.5 py-0.5 rounded text-xs font-mono font-bold uppercase border ${healthBadgeStyle}`}
          >
            {healthLevel}
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <ZoneMetricTile
            label="Tray Capacity"
            value={`${currentTrays} / ${maxTrays}`}
            accentClass="text-emerald-300"
            subtext={`Inbound Reserved: ${inboundReservedTrays}`}
          />
          <ZoneMetricTile
            label="Capacity Utilization"
            value={`${safeUtilizationPct.toFixed(1)}%`}
            accentClass={
              healthLevel === 'CRIMSON'
                ? 'text-red-300'
                : healthLevel === 'AMBER'
                ? 'text-amber-300'
                : 'text-emerald-300'
            }
            subtext={
              maxTrays === 0
                ? 'Max capacity is 0 trays'
                : `${Math.max(0, maxTrays - currentTrays)} slots free`
            }
          />
          <ZoneMetricTile
            label="Hours of Supply"
            value={`${hoursOfSupply.toFixed(1)}h`}
            accentClass="text-sky-300"
            subtext={`Target: ${targetHoursOfSupply.toFixed(1)}h`}
            icon={<Clock className="w-5 h-5 text-sky-400/80" />}
          />
        </div>

        <div className="space-y-1.5">
          <div className="flex justify-between text-[11px] font-mono text-slate-400">
            <span>Physical Occupancy ({currentTrays} trays)</span>
            <span>
              Reserved Inbound: {inboundReservedTrays} · Total Max: {maxTrays}
            </span>
          </div>
          <div className="w-full h-2.5 rounded-full bg-slate-800 overflow-hidden">
            <div
              className={`h-full rounded-full transition-all duration-300 ${barColor}`}
              style={{
                width: `${Math.min(100, Math.max(0, safeUtilizationPct))}%`,
              }}
            />
          </div>
        </div>
      </section>

      {/* SKU Tray Distribution Table */}
      <section
        data-testid="picking-reserve-sku-table"
        className="rounded-lg border border-slate-800 bg-slate-900/90 p-4 flex flex-col gap-3"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Layers className="w-4 h-4 text-emerald-400" />
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-200">
              SKU Tray Distribution
            </h2>
            <span
              data-testid="picking-reserve-sku-count-badge"
              className="px-2 py-0.5 rounded bg-slate-800 text-[11px] font-mono text-slate-300"
            >
              {skuPagination.effectiveFilteredSkus !== skuPagination.effectiveTotalSkus
                ? `${skuPagination.effectiveFilteredSkus.toLocaleString()} / ${skuPagination.effectiveTotalSkus.toLocaleString()} SKUs`
                : `${skuPagination.effectiveTotalSkus.toLocaleString()} SKUs`}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            {skuPagination.showControls && (
              <SkuSearchInput
                value={skuPagination.searchValue}
                onChange={skuPagination.handleSearchChange}
              />
            )}
            <span className="text-[11px] font-mono text-slate-400">
              Click a SKU row to filter trays below
            </span>
          </div>
        </div>

        {skuPagination.visibleRows.length === 0 ? (
          <div className="rounded border border-dashed border-slate-800 bg-slate-950/50 p-5 text-center text-xs font-mono text-slate-400">
            {skuPagination.effectiveTotalSkus === 0
              ? 'No trays stocked in Picking Reserve.'
              : 'No SKUs match the active search.'}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-slate-800 text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
                  <th className="py-2 pr-3">SKU</th>
                  <th className="py-2 pr-3 text-right">Trays</th>
                  <th className="py-2 pr-3 text-right">Share</th>
                  <th className="py-2 w-40">Distribution</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {skuPagination.visibleRows.map(([itemNumber, count]) => {
                  const sharePct =
                    shareDenominator > 0 ? (count / shareDenominator) * 100 : 0;
                  const isSelected = effectiveSkuFilter === itemNumber;
                  const dotColor = getSkuDotColor(itemNumber);

                  return (
                    <tr
                      key={itemNumber}
                      role="button"
                      tabIndex={0}
                      aria-pressed={isSelected}
                      data-testid={`sku-tray-row-${itemNumber}`}
                      onClick={() => toggleSku(itemNumber)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          toggleSku(itemNumber);
                        }
                      }}
                      className={`cursor-pointer transition-colors ${
                        isSelected
                          ? 'bg-emerald-950/50 text-emerald-100'
                          : 'hover:bg-slate-800/50 text-slate-200'
                      }`}
                    >
                      <td className="py-2 pr-3 font-mono font-semibold">
                        <span className="inline-flex items-center gap-2">
                          <span
                            className="w-2.5 h-2.5 rounded-full shrink-0"
                            style={{ backgroundColor: dotColor }}
                          />
                          <span>{itemNumber}</span>
                        </span>
                      </td>
                      <td className="py-2 pr-3 text-right font-mono font-bold text-emerald-300">
                        {count}
                      </td>
                      <td className="py-2 pr-3 text-right font-mono text-slate-300">
                        {sharePct.toFixed(1)}%
                      </td>
                      <td className="py-2">
                        <div className="w-full h-1.5 rounded-full bg-slate-800 overflow-hidden">
                          <div
                            className="h-full rounded-full"
                            style={{
                              width: `${Math.min(100, Math.max(0, sharePct))}%`,
                              backgroundColor: dotColor,
                            }}
                          />
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {skuPagination.showControls && (
          <SkuPaginationFooter
            rangeStart={skuPagination.rangeStart}
            rangeEnd={skuPagination.rangeEnd}
            filteredCount={skuPagination.effectiveFilteredSkus}
            safePage={skuPagination.safePage}
            totalPages={skuPagination.totalPages}
            canPrev={skuPagination.canPrev}
            canNext={skuPagination.canNext}
            onPrev={skuPagination.handlePrev}
            onNext={skuPagination.handleNext}
          />
        )}
      </section>

      {/* Individual Trays */}
      <ZoneLUExplorer
        title="Individual Trays"
        lus={detail.stationary_lus}
        mode="TRAY"
        skuFilter={effectiveSkuFilter}
        onClearSkuFilter={() => {
          if (onSkuFilterClick) {
            onSkuFilterClick(null);
          } else {
            setSelectedSku(null);
          }
        }}
        onSelectEntity={onSelectEntity}
        emptyMessage="No trays currently stored in Picking Reserve."
        {...buildLUExplorerServerProps(props)}
      />

      {/* Corridor Queues */}
      <ZoneQueuePanel
        inboundQueues={detail.inbound_queues}
        outboundQueues={detail.outbound_queues}
        onSelectEntity={onSelectEntity}
      />
    </div>
  );
};

// =============================================================================
// Zone 4: Picking Stations
// =============================================================================

/**
 * Full Picking Stations view: station fleet KPIs with earliest active staging countdown,
 * individual Robot/Worker picking station cards, docked At-Station LUs, and Corridor C/D queues.
 */
export const PickingDetailView: React.FC<ZoneDetailViewProps> = (props) => {
  const { detail, onSelectEntity } = props;
  const fleet = computeStationFleetStats(detail);

  const minCountdown = useMemo(() => {
    const activeCountdowns: number[] = [];
    const allCountdowns: number[] = [];
    for (const st of detail.stations) {
      if (st.staging_countdown_s == null) continue;
      allCountdowns.push(st.staging_countdown_s);
      if (st.status !== 'IDLE' || st.active_order_id != null) {
        activeCountdowns.push(st.staging_countdown_s);
      }
    }
    const pool = activeCountdowns.length > 0 ? activeCountdowns : allCountdowns;
    return pool.length > 0 ? Math.min(...pool) : null;
  }, [detail.stations]);

  const countdownAccent =
    minCountdown != null && minCountdown < 0
      ? 'text-red-400'
      : minCountdown != null && minCountdown <= 60
      ? 'text-amber-300'
      : 'text-slate-100';

  return (
    <div data-testid="zone-view-picking" className="flex flex-col gap-5">
      {/* Station Fleet KPIs */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        <ZoneMetricTile
          label="Total Stations"
          value={fleet.totalStations}
          accentClass="text-purple-300"
          icon={<Cpu className="w-5 h-5 text-purple-400/80" />}
        />
        <ZoneMetricTile
          label="Active"
          value={fleet.activeStations}
          accentClass="text-emerald-300"
          subtext="Status != IDLE"
        />
        <ZoneMetricTile
          label="Idle"
          value={fleet.idleStations}
          accentClass="text-slate-300"
          subtext="Available capacity"
        />
        <ZoneMetricTile
          label="Robots / Workers"
          value={`${fleet.robotStations} / ${fleet.workerStations}`}
          accentClass="text-cyan-300"
          subtext={`${fleet.robotStations} Robots · ${fleet.workerStations} Workers`}
        />
        <ZoneMetricTile
          label="Earliest Staging Due"
          value={formatCountdown(minCountdown)}
          accentClass={countdownAccent}
          subtext={
            minCountdown != null && minCountdown < 0
              ? 'Overdue staging window'
              : 'Next PIO deadline'
          }
          icon={<Clock className="w-5 h-5 text-purple-400/80" />}
          testId="picking-earliest-staging-due"
        />
      </div>

      {/* Individual Picking Stations */}
      <ZoneStationGrid
        title="Picking Stations"
        stations={detail.stations}
        onSelectEntity={onSelectEntity}
        emptyMessage="No picking stations configured."
      />

      {/* At-Station LUs */}
      <ZoneLUExplorer
        title="At-Station Loading Units"
        lus={detail.stationary_lus}
        mode="MIXED"
        onSelectEntity={onSelectEntity}
        emptyMessage="No loading units currently docked at picking stations."
        {...buildLUExplorerServerProps(props)}
      />

      {/* Corridor Queues */}
      <ZoneQueuePanel
        inboundQueues={detail.inbound_queues}
        outboundQueues={detail.outbound_queues}
        onSelectEntity={onSelectEntity}
      />
    </div>
  );
};

// =============================================================================
// Zone 5: Shipping Buffer
// =============================================================================

/**
 * Full Shipping Buffer view: SLA and shipped volume KPIs (handling 0 completed orders cleanly),
 * uncapped Completed Outbound Pallets Explorer, and inbound Corridor D queue.
 */
export const ShippingBufferDetailView: React.FC<ZoneDetailViewProps> = (props) => {
  const { detail, onSelectEntity } = props;
  const completedPallets = asMetricNumber(
    detail.metrics.completed_pallets_count,
    detail.stationary_lus.length
  );
  const totalCasesShipped = asMetricNumber(
    detail.metrics.total_cases_shipped,
    detail.stationary_lus.reduce((sum, lu) => sum + lu.quantity_cases, 0)
  );
  const onTimePct = asMetricNumber(detail.metrics.on_time_pct, 100.0);
  const onTimeCount = asMetricNumber(detail.metrics.on_time_count, 0);
  const lateCount = asMetricNumber(detail.metrics.late_count, 0);
  const completedOrdersCount = asMetricNumber(
    detail.metrics.completed_orders_count,
    0
  );

  const slaSubtext =
    completedOrdersCount === 0
      ? '0 / 0 orders (No orders shipped yet)'
      : `${onTimeCount} / ${completedOrdersCount} on time · ${lateCount} late`;

  return (
    <div data-testid="zone-view-shipping-buffer" className="flex flex-col gap-5">
      {/* Shipping & SLA KPIs */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <ZoneMetricTile
          label="Completed Pallets"
          value={completedPallets}
          accentClass="text-teal-300"
          icon={<Truck className="w-5 h-5 text-teal-400/80" />}
        />
        <ZoneMetricTile
          label="Total Cases Shipped"
          value={totalCasesShipped.toLocaleString()}
          accentClass="text-slate-100"
          icon={<Package className="w-5 h-5 text-teal-400/80" />}
        />
        <ZoneMetricTile
          label="On-Time SLA %"
          value={completedOrdersCount === 0 ? 'N/A (100.0%)' : `${onTimePct.toFixed(1)}%`}
          accentClass={
            completedOrdersCount === 0
              ? 'text-slate-300'
              : lateCount > 0
              ? 'text-amber-300'
              : 'text-emerald-300'
          }
          subtext={slaSubtext}
          icon={<CheckCircle2 className="w-5 h-5 text-emerald-400/80" />}
          testId="shipping-sla-tile"
        />
        <ZoneMetricTile
          label="Late Orders"
          value={lateCount}
          accentClass={lateCount > 0 ? 'text-red-400' : 'text-slate-200'}
          subtext={`${completedOrdersCount} total completed orders`}
          icon={
            <AlertTriangle
              className={`w-5 h-5 ${
                lateCount > 0 ? 'text-red-400' : 'text-slate-500'
              }`}
            />
          }
        />
      </div>

      {/* Completed Outbound Pallets */}
      <ZoneLUExplorer
        title="Completed Outbound Pallets"
        lus={detail.stationary_lus}
        mode="PALLET"
        onSelectEntity={onSelectEntity}
        emptyMessage="No completed outbound pallets in Shipping Buffer yet."
        {...buildLUExplorerServerProps(props)}
      />

      {/* Inbound Corridor Queue */}
      <ZoneQueuePanel
        inboundQueues={detail.inbound_queues}
        outboundQueues={detail.outbound_queues}
        onSelectEntity={onSelectEntity}
      />
    </div>
  );
};

// =============================================================================
// ZoneSpecificViewRouter
// =============================================================================

/**
 * Routes a ZoneDetailResponse to the specialized view matching detail.zone_id.
 */
export const ZoneSpecificViewRouter: React.FC<ZoneDetailViewProps> = (props) => {
  const { detail } = props;
  switch (detail.zone_id) {
    case 'ZONE_1_HIGH_BAY':
      return <HighBayDetailView {...props} />;
    case 'ZONE_2_REPACKING':
      return <RepackingDetailView {...props} />;
    case 'ZONE_3_SCP_RESERVE':
      return <PickingReserveDetailView {...props} />;
    case 'ZONE_4_PICKING':
      return <PickingDetailView {...props} />;
    case 'ZONE_5_SHIPPING_BUFFER':
      return <ShippingBufferDetailView {...props} />;
    default:
      return (
        <div
          data-testid="zone-view-unknown"
          className="rounded-lg border border-slate-800 bg-slate-900 p-6 text-xs font-mono text-slate-300"
        >
          Unsupported zone detail identifier: {detail.zone_id} ({detail.zone_name})
        </div>
      );
  }
};
