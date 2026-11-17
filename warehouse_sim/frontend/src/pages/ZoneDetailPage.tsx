import React, { useEffect } from 'react';
import { Link } from 'react-router-dom';
import { Boxes, Cpu, Layers, Loader2, Clock, Warehouse } from 'lucide-react';
import { getZoneMetaBySlug } from '../constants/routes';
import { useSimStore } from '../store/useSimStore';
import type {
  CanonicalZoneId,
  WarehouseSnapshotPayload,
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
        skuCount: snapshot.high_bay_zone.sku_breakdown.length,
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
        skuCount: Object.keys(snapshot.scp_reserve_zone.sku_tray_counts).length,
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

/** Shell view for dedicated Zone Detail routes prior to Phase 4 full inspection UI. */
export const ZoneDetailPage: React.FC<ZoneDetailPageProps> = ({ zoneSlug }) => {
  const meta = getZoneMetaBySlug(zoneSlug);
  const {
    snapshot,
    activeProfileId,
    zoneDetail,
    isLoadingZoneDetail,
    fetchZoneDetail,
  } = useSimStore();

  const replaySimTime =
    snapshot?.mode === 'REPLAY' ? snapshot.sim_time : undefined;

  useEffect(() => {
    if (!activeProfileId || !meta.zoneId) return;
    void fetchZoneDetail?.(meta.zoneId, replaySimTime);
  }, [activeProfileId, meta.zoneId, replaySimTime, fetchZoneDetail]);

  const currentDetail =
    zoneDetail?.zone_id === meta.zoneId ? zoneDetail : null;
  const fallback = getFallbackZoneSummary(meta.zoneId, snapshot);

  const totalLusCount = currentDetail?.total_lus_count ?? fallback.totalLusCount;
  const stationsCount = currentDetail?.stations.length ?? fallback.stationsCount;
  const skuCount = currentDetail?.sku_breakdown.length ?? fallback.skuCount;
  const displaySimTime =
    currentDetail?.sim_time_formatted ??
    snapshot?.sim_time_formatted ??
    '00:00:00';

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

        {/* Quick Status Summary Panel */}
        <section className="rounded-lg border border-slate-800 bg-slate-900/70 p-5 flex flex-col gap-4 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                Zone Telemetry Summary
              </h2>
              <p className="text-xs text-slate-400 mt-0.5 font-mono">
                {currentDetail
                  ? `Live detail payload synced (${currentDetail.zone_name})`
                  : fallback.contextNote}
              </p>
            </div>
            {isLoadingZoneDetail && !currentDetail && (
              <div className="inline-flex items-center gap-1.5 text-xs font-mono text-sky-300">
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
                <div className="text-2xl font-mono font-bold text-slate-100 mt-1">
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
                <div className="text-2xl font-mono font-bold text-slate-100 mt-1">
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
                <div className="text-2xl font-mono font-bold text-slate-100 mt-1">
                  {skuCount}
                </div>
              </div>
              <Layers className="w-6 h-6 text-emerald-400/80" />
            </div>
          </div>
        </section>

        {/* Phase 4 Placeholder Notice */}
        <section className="rounded-lg border border-dashed border-slate-700 bg-slate-900/40 p-6 flex flex-col gap-2">
          <span className="text-xs font-semibold uppercase tracking-wider text-sky-400">
            Phase 4 Detail View Ready
          </span>
          <p className="text-sm text-slate-300">
            Full individual SKU, Pallet, Tray, Worker, Robot, and Station
            inspection for{' '}
            <span className="font-semibold text-slate-100">{meta.label}</span>{' '}
            arrives in Phase 4. Entity Inspector drawer remains available for
            selected entities across routes.
          </p>
        </section>
      </div>
    </div>
  );
};

export default ZoneDetailPage;
