import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Boxes,
  Clock,
  Cpu,
  Layers,
  Loader2,
  RefreshCw,
  Warehouse,
} from 'lucide-react';
import type { ZoneLUExplorerServerQueryPatch } from '../components/zone-detail/ZoneDetailShared';
import { ZoneSpecificViewRouter } from '../components/zone-detail/ZoneSpecificViews';
import { getZoneMetaBySlug } from '../constants/routes';
import { useSimAutoRefresh } from '../hooks/useSimAutoRefresh';
import { useSimStore } from '../store/useSimStore';
import type {
  CanonicalZoneId,
  WarehouseSnapshotPayload,
  ZoneDetailQueryOptions,
  ZoneSlug,
} from '../types/warehouse';

export interface ZoneDetailPageProps {
  zoneSlug: ZoneSlug;
}

interface ZoneFallbackSummary {
  totalLusCount: number;
  stationsCount: number;
  skuCount: number;
  contextNote: string;
}

function getFallbackZoneSummary(
  zoneId: CanonicalZoneId,
  snapshot: WarehouseSnapshotPayload | null
): ZoneFallbackSummary {
  if (!snapshot) {
    return {
      totalLusCount: 0,
      stationsCount: 0,
      skuCount: 0,
      contextNote: 'Awaiting live telemetry snapshot...',
    };
  }

  switch (zoneId) {
    case 'ZONE_1_HIGH_BAY':
      return {
        totalLusCount: snapshot.high_bay_zone.total_pallets,
        stationsCount: 0,
        skuCount:
          typeof snapshot.high_bay_zone.active_sku_count === 'number'
            ? snapshot.high_bay_zone.active_sku_count
            : snapshot.high_bay_zone.sku_breakdown.length,
        contextNote: `${snapshot.high_bay_zone.total_cases} total cases (${snapshot.high_bay_zone.full_pallets_count} full / ${snapshot.high_bay_zone.partial_pallets_count} partial pallets)`,
      };
    case 'ZONE_2_REPACKING': {
      const activeCount = snapshot.repacking_stations.filter(
        (s) => s.status !== 'IDLE'
      ).length;
      return {
        totalLusCount: 0,
        stationsCount: snapshot.repacking_stations.length,
        skuCount: 0,
        contextNote: `${activeCount} of ${snapshot.repacking_stations.length} repacking stations active`,
      };
    }
    case 'ZONE_3_SCP_RESERVE':
      return {
        totalLusCount: snapshot.scp_reserve_zone.current_trays,
        stationsCount: 0,
        skuCount:
          typeof snapshot.scp_reserve_zone.stocked_sku_count === 'number'
            ? snapshot.scp_reserve_zone.stocked_sku_count
            : Object.keys(snapshot.scp_reserve_zone.sku_tray_counts).length,
        contextNote: `${snapshot.scp_reserve_zone.current_trays} / ${snapshot.scp_reserve_zone.max_trays} trays (${snapshot.scp_reserve_zone.utilization_pct.toFixed(1)}% utilization)`,
      };
    case 'ZONE_4_PICKING': {
      const activeCount = snapshot.picking_stations.filter(
        (s) => s.status !== 'IDLE'
      ).length;
      return {
        totalLusCount: 0,
        stationsCount: snapshot.picking_stations.length,
        skuCount: 0,
        contextNote: `${activeCount} of ${snapshot.picking_stations.length} picking stations active`,
      };
    }
    case 'ZONE_5_SHIPPING_BUFFER':
      return {
        totalLusCount: snapshot.shipping_buffer_zone.completed_pallets_count,
        stationsCount: 0,
        skuCount: 0,
        contextNote: `${snapshot.shipping_buffer_zone.total_cases_shipped} cases shipped (${snapshot.shipping_buffer_zone.on_time_pct.toFixed(1)}% on-time SLA)`,
      };
  }
}

/**
 * Dedicated Zone Detail route view rendering full uncapped inventory, stations,
 * corridor queues, and live/replay/step/state-switch synchronization for Zones 1–5.
 */
export const ZoneDetailPage: React.FC<ZoneDetailPageProps> = ({ zoneSlug }) => {
  const meta = getZoneMetaBySlug(zoneSlug);
  const snapshot = useSimStore((s) => s.snapshot);
  const activeProfileId = useSimStore((s) => s.activeProfileId);
  const activeStateId = useSimStore((s) => s.activeStateId);
  const mode = useSimStore((s) => s.mode);
  const replaySimTime = useSimStore((s) => s.replaySimTime);
  const dataRevision = useSimStore((s) => s.dataRevision ?? 0);
  const zoneDetail = useSimStore((s) => s.zoneDetail);
  const isLoadingZoneDetail = useSimStore((s) => s.isLoadingZoneDetail);
  const fetchZoneDetail = useSimStore((s) => s.fetchZoneDetail);
  const selectEntity = useSimStore((s) => s.selectEntity);

  const effectiveReplayTime =
    mode === 'REPLAY' && replaySimTime !== null
      ? replaySimTime
      : snapshot?.mode === 'REPLAY'
        ? snapshot.sim_time
        : undefined;
  const isReplayMode = mode === 'REPLAY' || snapshot?.mode === 'REPLAY';

  const [luOffset, setLuOffset] = useState(0);
  const [luSearch, setLuSearch] = useState('');
  const [debouncedLuSearch, setDebouncedLuSearch] = useState('');
  const [luTypeFilter, setLuTypeFilter] = useState('ALL');
  const [luSkuFilter, setLuSkuFilter] = useState<string | null>(null);
  const [skuOffset, setSkuOffset] = useState(0);
  const [skuSearch, setSkuSearch] = useState('');
  const [debouncedSkuSearch, setDebouncedSkuSearch] = useState('');

  useEffect(() => {
    setLuOffset(0);
    setLuSearch('');
    setDebouncedLuSearch('');
    setLuTypeFilter('ALL');
    setLuSkuFilter(null);
    setSkuOffset(0);
    setSkuSearch('');
    setDebouncedSkuSearch('');
  }, [meta.zoneId, activeProfileId, activeStateId]);

  useEffect(() => {
    const trimmed = luSearch.trim();
    if (trimmed === debouncedLuSearch) return;
    if (!trimmed) {
      setDebouncedLuSearch('');
      return;
    }
    const timer = window.setTimeout(() => {
      setDebouncedLuSearch(trimmed);
    }, 200);
    return () => window.clearTimeout(timer);
  }, [luSearch, debouncedLuSearch]);

  useEffect(() => {
    const trimmed = skuSearch.trim();
    if (trimmed === debouncedSkuSearch) return;
    if (!trimmed) {
      setDebouncedSkuSearch('');
      return;
    }
    const timer = window.setTimeout(() => {
      setDebouncedSkuSearch(trimmed);
    }, 200);
    return () => window.clearTimeout(timer);
  }, [skuSearch, debouncedSkuSearch]);

  const currentDetail =
    zoneDetail?.zone_id === meta.zoneId ? zoneDetail : null;
  const isPaginatedZone = Boolean(currentDetail?.is_paginated);
  const hasActiveServerQuery =
    luOffset > 0 ||
    Boolean(debouncedLuSearch) ||
    (Boolean(luTypeFilter) && luTypeFilter !== 'ALL') ||
    Boolean(luSkuFilter) ||
    skuOffset > 0 ||
    Boolean(debouncedSkuSearch);

  const buildServerQueryOptions = useCallback(
    (): Omit<ZoneDetailQueryOptions, 'stateId'> => ({
      ...(effectiveReplayTime !== undefined ? { simTime: effectiveReplayTime } : {}),
      limit: 100,
      offset: luOffset,
      search: debouncedLuSearch || undefined,
      luType:
        luTypeFilter && luTypeFilter !== 'ALL' ? luTypeFilter : undefined,
      skuFilter: luSkuFilter || undefined,
      skuLimit: 100,
      skuOffset,
      skuSearch: debouncedSkuSearch || undefined,
    }),
    [
      effectiveReplayTime,
      luOffset,
      debouncedLuSearch,
      luTypeFilter,
      luSkuFilter,
      skuOffset,
      debouncedSkuSearch,
    ]
  );

  const triggerZoneFetch = useCallback(() => {
    if (!fetchZoneDetail) return;
    if (isPaginatedZone && hasActiveServerQuery) {
      void fetchZoneDetail(meta.zoneId, buildServerQueryOptions());
    } else {
      void fetchZoneDetail(meta.zoneId, effectiveReplayTime);
    }
  }, [
    fetchZoneDetail,
    isPaginatedZone,
    hasActiveServerQuery,
    meta.zoneId,
    buildServerQueryOptions,
    effectiveReplayTime,
  ]);

  useSimAutoRefresh({
    enabled: Boolean(activeProfileId && meta.zoneId),
    scopeKey: `${activeProfileId ?? ''}|${activeStateId ?? ''}|${meta.zoneId}|${effectiveReplayTime ?? 'live'}`,
    simTime: snapshot?.sim_time,
    runStatus: snapshot?.run_status,
    mode: isReplayMode ? 'REPLAY' : (snapshot?.mode ?? mode),
    dataRevision,
    onRefresh: triggerZoneFetch,
  });

  useEffect(() => {
    if (!activeProfileId || !isPaginatedZone || !fetchZoneDetail) return;
    if (!hasActiveServerQuery) return;
    void fetchZoneDetail(meta.zoneId, buildServerQueryOptions());
  }, [
    activeProfileId,
    isPaginatedZone,
    fetchZoneDetail,
    hasActiveServerQuery,
    meta.zoneId,
    buildServerQueryOptions,
  ]);

  const handleLuServerQueryChange = useCallback(
    (patch: ZoneLUExplorerServerQueryPatch) => {
      if (patch.offset !== undefined) {
        setLuOffset(patch.offset);
      }
      if (patch.search !== undefined) {
        setLuSearch(patch.search);
      }
      if (patch.luType !== undefined) {
        setLuTypeFilter(patch.luType);
      }
      if (patch.skuFilter !== undefined) {
        setLuSkuFilter(patch.skuFilter);
      }
      if (
        currentDetail?.is_paginated &&
        patch.search === '' &&
        (patch.offset ?? luOffset) === 0 &&
        (patch.luType ?? luTypeFilter) === 'ALL' &&
        (patch.skuFilter !== undefined ? patch.skuFilter : luSkuFilter) === null &&
        skuOffset === 0 &&
        !debouncedSkuSearch
      ) {
        void fetchZoneDetail?.(meta.zoneId, buildServerQueryOptions());
      }
    },
    [
      currentDetail?.is_paginated,
      luOffset,
      luTypeFilter,
      luSkuFilter,
      skuOffset,
      debouncedSkuSearch,
      fetchZoneDetail,
      meta.zoneId,
      buildServerQueryOptions,
    ]
  );

  const handleSkuSearchChange = useCallback(
    (nextSearch: string) => {
      setSkuSearch(nextSearch);
      setSkuOffset(0);
      if (
        currentDetail?.is_paginated &&
        nextSearch === '' &&
        luOffset === 0 &&
        !debouncedLuSearch &&
        luTypeFilter === 'ALL' &&
        luSkuFilter === null
      ) {
        void fetchZoneDetail?.(meta.zoneId, {
          ...(effectiveReplayTime !== undefined ? { simTime: effectiveReplayTime } : {}),
          limit: 100,
          offset: 0,
          skuLimit: 100,
          skuOffset: 0,
        });
      }
    },
    [
      currentDetail?.is_paginated,
      luOffset,
      debouncedLuSearch,
      luTypeFilter,
      luSkuFilter,
      fetchZoneDetail,
      meta.zoneId,
      effectiveReplayTime,
    ]
  );

  const handleSkuPageChange = useCallback(
    (nextOffset: number) => {
      setSkuOffset(nextOffset);
      if (
        currentDetail?.is_paginated &&
        nextOffset === 0 &&
        !debouncedSkuSearch &&
        luOffset === 0 &&
        !debouncedLuSearch &&
        luTypeFilter === 'ALL' &&
        luSkuFilter === null
      ) {
        void fetchZoneDetail?.(meta.zoneId, {
          ...(effectiveReplayTime !== undefined ? { simTime: effectiveReplayTime } : {}),
          limit: 100,
          offset: 0,
          skuLimit: 100,
          skuOffset: 0,
        });
      }
    },
    [
      currentDetail?.is_paginated,
      debouncedSkuSearch,
      luOffset,
      debouncedLuSearch,
      luTypeFilter,
      luSkuFilter,
      fetchZoneDetail,
      meta.zoneId,
      effectiveReplayTime,
    ]
  );

  const handleSkuFilterClick = useCallback(
    (nextSku: string | null) => {
      setLuSkuFilter(nextSku);
      setLuOffset(0);
      if (
        currentDetail?.is_paginated &&
        nextSku === null &&
        luOffset === 0 &&
        !debouncedLuSearch &&
        luTypeFilter === 'ALL' &&
        skuOffset === 0 &&
        !debouncedSkuSearch
      ) {
        void fetchZoneDetail?.(meta.zoneId, {
          ...(effectiveReplayTime !== undefined ? { simTime: effectiveReplayTime } : {}),
          limit: 100,
          offset: 0,
          skuLimit: 100,
          skuOffset: 0,
        });
      }
    },
    [
      currentDetail?.is_paginated,
      luOffset,
      debouncedLuSearch,
      luTypeFilter,
      skuOffset,
      debouncedSkuSearch,
      fetchZoneDetail,
      meta.zoneId,
      effectiveReplayTime,
    ]
  );

  const fallback = getFallbackZoneSummary(meta.zoneId, snapshot);

  const totalLusCount =
    currentDetail?.total_lus_count ??
    (currentDetail ? currentDetail.stationary_lus.length : fallback.totalLusCount);
  const stationsCount = currentDetail?.stations.length ?? fallback.stationsCount;
  const rawSkuTrayCounts = currentDetail?.metrics?.sku_tray_counts;
  const zone3SkuCount =
    rawSkuTrayCounts &&
    typeof rawSkuTrayCounts === 'object' &&
    !Array.isArray(rawSkuTrayCounts)
      ? Object.keys(rawSkuTrayCounts as Record<string, number>).length
      : 0;
  const skuCount = currentDetail
    ? meta.zoneId === 'ZONE_3_SCP_RESERVE'
      ? (typeof currentDetail.total_skus_count === 'number'
          ? currentDetail.total_skus_count
          : typeof currentDetail.metrics?.stocked_sku_count === 'number'
            ? currentDetail.metrics.stocked_sku_count
            : zone3SkuCount)
      : meta.zoneId === 'ZONE_1_HIGH_BAY'
        ? (typeof currentDetail.total_skus_count === 'number'
            ? currentDetail.total_skus_count
            : typeof currentDetail.metrics?.active_sku_count === 'number'
              ? currentDetail.metrics.active_sku_count
              : currentDetail.sku_breakdown.length)
        : (currentDetail.total_skus_count ?? currentDetail.sku_breakdown.length)
    : fallback.skuCount;

  const displaySimTime =
    currentDetail?.sim_time_formatted ??
    snapshot?.sim_time_formatted ??
    '00:00:00';
  const isBackgroundRefreshing = isLoadingZoneDetail && currentDetail !== null;

  return (
    <div
      data-testid="zone-detail-page"
      className="flex-1 flex flex-col overflow-y-auto bg-[#090D16] p-6"
    >
      <div
        data-testid={`zone-detail-${zoneSlug}`}
        className="max-w-6xl w-full mx-auto flex flex-col gap-5"
      >
        {/* Top Navigation & Zone Title Bar */}
        <div className="flex flex-wrap items-center justify-between gap-4 pb-4 border-b border-slate-800">
          <div className="flex flex-wrap items-center gap-3">
            <Link
              to="/"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-medium text-slate-200 transition"
            >
              ← Back to Overview
            </Link>
            <div className="flex items-center gap-2.5">
              <Warehouse className="w-5 h-5 text-sky-400 shrink-0" />
              <h1 className="text-lg font-bold tracking-wide text-slate-100">
                Zone {meta.zoneNumber}: {meta.label}
              </h1>
              <span className="px-2 py-0.5 rounded border border-slate-700 bg-slate-900 text-[11px] font-mono text-sky-300">
                {meta.zoneId}
              </span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <span
              data-testid="zone-detail-mode-badge"
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded border text-[11px] font-mono font-bold uppercase ${
                isReplayMode
                  ? 'border-violet-500/60 bg-violet-950/60 text-violet-200'
                  : 'border-emerald-600/50 bg-emerald-950/50 text-emerald-300'
              }`}
            >
              <span
                className={`w-1.5 h-1.5 rounded-full ${
                  isReplayMode ? 'bg-violet-400' : 'bg-emerald-400'
                }`}
              />
              {isReplayMode ? 'REPLAY' : 'LIVE'}
            </span>

            <div className="flex items-center gap-2 px-3 py-1.5 rounded bg-slate-900 border border-slate-800">
              <Clock className="w-3.5 h-3.5 text-slate-400" />
              <span className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
                Sim Time
              </span>
              <span className="font-mono text-xs font-bold text-sky-300">
                {displaySimTime}
              </span>
            </div>

            <button
              type="button"
              onClick={triggerZoneFetch}
              disabled={!activeProfileId}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-slate-800 hover:bg-slate-700 disabled:opacity-50 border border-slate-700 text-xs font-medium text-slate-200 transition cursor-pointer disabled:cursor-not-allowed"
            >
              {isBackgroundRefreshing ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin text-sky-400" />
              ) : (
                <RefreshCw className="w-3.5 h-3.5 text-slate-300" />
              )}
              <span>Refresh</span>
            </button>
          </div>
        </div>

        {/* Quick Status Summary Panel */}
        <section className="rounded-lg border border-slate-800 bg-slate-900/70 p-5 flex flex-col gap-4 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                Zone Telemetry Summary
              </h2>
              <p className="text-xs text-slate-400 mt-0.5 font-mono">
                {currentDetail
                  ? `Detail payload synced (${currentDetail.zone_name})`
                  : fallback.contextNote}
              </p>
            </div>
            {(isLoadingZoneDetail && !currentDetail) && (
              <div className="inline-flex items-center gap-1.5 text-xs font-mono text-sky-300">
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                <span>Syncing zone telemetry...</span>
              </div>
            )}
            {isBackgroundRefreshing && (
              <div
                data-testid="zone-detail-refreshing"
                className="inline-flex items-center gap-1.5 text-xs font-mono text-sky-300"
              >
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                <span>Syncing zone telemetry...</span>
              </div>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div className="rounded-md border border-slate-800 bg-slate-950/70 p-4 flex items-center justify-between">
              <div>
                <span className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
                  Loading Units
                </span>
                <div
                  data-testid="zone-summary-lus"
                  className="text-2xl font-mono font-bold text-slate-100 mt-1"
                >
                  {totalLusCount}
                </div>
              </div>
              <Boxes className="w-6 h-6 text-amber-400/80" />
            </div>

            <div className="rounded-md border border-slate-800 bg-slate-950/70 p-4 flex items-center justify-between">
              <div>
                <span className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
                  Stations
                </span>
                <div
                  data-testid="zone-summary-stations"
                  className="text-2xl font-mono font-bold text-slate-100 mt-1"
                >
                  {stationsCount}
                </div>
              </div>
              <Cpu className="w-6 h-6 text-sky-400/80" />
            </div>

            <div className="rounded-md border border-slate-800 bg-slate-950/70 p-4 flex items-center justify-between">
              <div>
                <span className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
                  Distinct SKUs
                </span>
                <div
                  data-testid="zone-summary-skus"
                  className="text-2xl font-mono font-bold text-slate-100 mt-1"
                >
                  {skuCount}
                </div>
              </div>
              <Layers className="w-6 h-6 text-emerald-400/80" />
            </div>
          </div>
        </section>

        {/* Specialized Zone Detail View or Loading Skeleton */}
        {currentDetail ? (
          <ZoneSpecificViewRouter
            detail={currentDetail}
            onSelectEntity={(id, type) => void selectEntity?.(id, type)}
            skuOffset={skuOffset}
            skuLimit={100}
            totalSkusCount={currentDetail.total_skus_count}
            filteredSkusCount={currentDetail.filtered_skus_count}
            hasMoreSkus={currentDetail.has_more_skus}
            skuSearch={skuSearch}
            onSkuSearchChange={handleSkuSearchChange}
            onSkuPageChange={handleSkuPageChange}
            onSkuFilterClick={
              isPaginatedZone ? handleSkuFilterClick : undefined
            }
            activeSkuFilter={isPaginatedZone ? luSkuFilter : undefined}
            luOffset={luOffset}
            luLimit={100}
            luSearch={luSearch}
            luTypeFilter={luTypeFilter}
            onLuServerQueryChange={
              isPaginatedZone ? handleLuServerQueryChange : undefined
            }
          />
        ) : isLoadingZoneDetail ? (
          <section
            data-testid="zone-detail-skeleton"
            className="rounded-lg border border-slate-800 bg-slate-900/60 p-8 flex flex-col items-center justify-center gap-3 min-h-[220px]"
          >
            <Loader2 className="w-5 h-5 animate-spin text-sky-400" />
            <span className="text-xs font-mono text-slate-300">
              Loading zone detail telemetry...
            </span>
          </section>
        ) : (
          <section
            data-testid="zone-detail-empty"
            className="rounded-lg border border-dashed border-slate-800 bg-slate-900/40 p-6 flex flex-col items-center justify-center gap-2 text-center"
          >
            <span className="text-xs font-mono text-slate-400">
              {activeProfileId
                ? 'Zone detail payload not loaded yet. Click Refresh to fetch telemetry.'
                : 'Load a simulation profile to inspect zone details.'}
            </span>
          </section>
        )}
      </div>
    </div>
  );
};

export default ZoneDetailPage;
