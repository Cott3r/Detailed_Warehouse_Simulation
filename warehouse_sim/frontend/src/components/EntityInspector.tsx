import React, { useState } from 'react';
import {
  Box,
  Layers,
  Scale,
  Calendar,
  ChevronDown,
  ExternalLink,
  X,
  Copy,
  Check,
  AlertCircle,
  RefreshCw,
  ArrowRight,
  Clock,
  Activity,
  Warehouse,
} from 'lucide-react';
import { EntityType } from '../types/warehouse';
import { useSimStore } from '../store/useSimStore';

export function getEntityTypeBadgeClass(type: EntityType): string {
  switch (type) {
    case 'LU':
      return 'bg-sky-950 text-sky-400 border-sky-800';
    case 'STATION':
      return 'bg-purple-950 text-purple-400 border-purple-800';
    case 'ZONE':
      return 'bg-emerald-950 text-emerald-400 border-emerald-800';
    case 'RPO':
      return 'bg-amber-950 text-amber-400 border-amber-800';
    case 'PIO':
      return 'bg-teal-950 text-teal-400 border-teal-800';
    case 'TPO':
      return 'bg-indigo-950 text-indigo-400 border-indigo-800';
    default:
      return 'bg-slate-800 text-slate-300 border-slate-700';
  }
}

export function getStatusBadgeClass(status: string): string {
  const s = status.toUpperCase();
  if (['IDLE', 'COMPLETED'].includes(s)) {
    return 'bg-emerald-950/80 text-emerald-400 border-emerald-800';
  }
  if (
    [
      'BUSY',
      'IN_TRANSIT',
      'ALLOCATED',
      'RUNNING',
      'PICKING',
      'REPACKING',
      'IN_PROGRESS',
    ].includes(s)
  ) {
    return 'bg-amber-950/80 text-amber-400 border-amber-800';
  }
  if (['WAITING_FOR_LU', 'BLOCKED_BY_RESERVE_CAPACITY', 'PAUSED'].includes(s)) {
    return 'bg-orange-950/80 text-orange-400 border-orange-800';
  }
  if (['DECOMMISSIONED', 'ERROR', 'FAILED', 'CANCELLED'].includes(s)) {
    return 'bg-rose-950/80 text-rose-400 border-rose-800';
  }
  return 'bg-slate-800 text-slate-300 border-slate-700';
}

function formatSimTime(seconds: unknown): string {
  if (typeof seconds === 'number') {
    return `${seconds.toFixed(1)}s`;
  }
  if (typeof seconds === 'string' && !isNaN(Number(seconds))) {
    return `${Number(seconds).toFixed(1)}s`;
  }
  return String(seconds);
}

function formatOptionalSimTime(seconds: unknown): string {
  if (seconds == null || seconds === '') {
    return '--';
  }
  if (typeof seconds === 'number' && !Number.isFinite(seconds)) {
    return '--';
  }
  return formatSimTime(seconds);
}

interface StageInstanceRowProps {
  code: string;
  status: string | null;
  subtitle: string;
  timeRange: string;
  testId: string;
  buttonClassName: string;
  onInspect: () => void;
}

const StageInstanceRow: React.FC<StageInstanceRowProps> = ({
  code,
  status,
  subtitle,
  timeRange,
  testId,
  buttonClassName,
  onInspect,
}) => (
  <div className="p-2 rounded bg-slate-900/80 border border-slate-800 space-y-1">
    <div className="flex items-center justify-between gap-2">
      <div className="flex items-center gap-1.5 min-w-0">
        <span className="font-mono text-[11px] font-medium text-slate-200 truncate">
          {code}
        </span>
        {status && (
          <span
            className={`px-1.5 py-0.5 text-[10px] font-mono rounded border shrink-0 ${getStatusBadgeClass(
              status
            )}`}
          >
            {status}
          </span>
        )}
      </div>
      <button
        type="button"
        data-testid={testId}
        onClick={onInspect}
        className={`px-2 py-0.5 rounded border font-mono text-[11px] flex items-center gap-1 shrink-0 transition ${buttonClassName}`}
      >
        <ExternalLink className="w-3 h-3" />
        Inspect
      </button>
    </div>
    <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-0.5 text-[10px] font-mono text-slate-400">
      <span className="truncate">{subtitle}</span>
      <span className="text-slate-300 shrink-0">{timeRange}</span>
    </div>
  </div>
);

export const EntityInspector: React.FC = () => {
  const selectedEntityId = useSimStore((s) => s.selectedEntityId);
  const selectedEntityType = useSimStore((s) => s.selectedEntityType);
  const selectedEntityDetail = useSimStore((s) => s.selectedEntityDetail);
  const isLoadingEntityDetail = useSimStore((s) => s.isLoadingEntityDetail);
  const lastError = useSimStore((s) => s.lastError);
  const selectEntity = useSimStore((s) => s.selectEntity);
  const clearSelectedEntity = useSimStore((s) => s.clearSelectedEntity);

  const [copied, setCopied] = useState(false);

  // Guard / Empty state
  if (!selectedEntityId) {
    return null;
  }

  const handleCopy = () => {
    const text = selectedEntityDetail?.name ?? selectedEntityId;
    if (navigator?.clipboard?.writeText) {
      navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  const handleRetry = () => {
    if (selectedEntityId && selectedEntityType) {
      void selectEntity(selectedEntityId, selectedEntityType);
    }
  };

  const entityType = selectedEntityDetail?.entity_type ?? selectedEntityType ?? 'LU';
  const entityTitle = selectedEntityDetail?.name ?? selectedEntityId;
  const entityStatus = selectedEntityDetail?.status;

  const generalInfo = selectedEntityDetail?.general_info ?? {};
  const pkv = selectedEntityDetail?.packaging_version;
  const cubature = selectedEntityDetail?.cubature;
  const lineage = selectedEntityDetail?.order_lineage;
  const items = selectedEntityDetail?.items;
  const corridorLaneIndex =
    generalInfo.lane_index !== undefined
      ? generalInfo.lane_index
      : entityType === 'TPO'
        ? selectedEntityDetail?.raw_data?.lane_index
        : undefined;

  // Cubature utilization calculation
  const maxLoadVol =
    cubature?.max_load_volume_m3 != null ? Number(cubature.max_load_volume_m3) : null;
  const curLoadVol =
    cubature?.current_load_volume_m3 != null
      ? Number(cubature.current_load_volume_m3)
      : null;
  const cubatureUtilPct =
    maxLoadVol && maxLoadVol > 0 && curLoadVol != null
      ? Math.min(100, Math.round((curLoadVol / maxLoadVol) * 100))
      : null;

  // Timestamps
  const plannedStart =
    lineage?.planned_start_time ?? generalInfo?.planned_start_time;
  const plannedFinish =
    lineage?.planned_finish_time ?? generalInfo?.planned_finish_time;
  const latestFinish =
    lineage?.latest_finish_time ?? generalInfo?.latest_finish_time;
  const actualStart =
    lineage?.actual_start_time ?? generalInfo?.actual_start_time;
  const actualFinish =
    lineage?.actual_finish_time ?? generalInfo?.actual_finish_time;
  const hasTimestamps =
    plannedStart != null ||
    plannedFinish != null ||
    latestFinish != null ||
    actualStart != null ||
    actualFinish != null;

  const linkedRpos =
    entityType === 'PIO' && Array.isArray(lineage?.linked_rpos)
      ? lineage.linked_rpos.filter(
          (item): item is Record<string, unknown> =>
            Boolean(item && typeof item === 'object')
        )
      : [];
  const shippingTpos =
    entityType === 'PIO' && Array.isArray(lineage?.shipping_tpos)
      ? lineage.shipping_tpos.filter(
          (item): item is Record<string, unknown> =>
            Boolean(item && typeof item === 'object')
        )
      : [];

  return (
    <aside
      data-testid="entity-inspector"
      className="flex flex-col h-full w-full bg-slate-900 text-slate-100 divide-y divide-slate-800 select-text overflow-hidden"
      aria-label="Entity Inspector"
    >
      {/* Header */}
      <header className="p-4 flex flex-col gap-2 shrink-0 bg-slate-900/90">
        <div className="flex items-center justify-between gap-2">
          {/* Entity Type Badge */}
          <span
            data-testid="entity-type-badge"
            className={`px-2.5 py-0.5 text-xs font-mono font-semibold rounded border ${getEntityTypeBadgeClass(
              entityType
            )}`}
          >
            {entityType}
          </span>

          <div className="flex items-center gap-1.5">
            {/* Status Badge */}
            {Boolean(entityStatus) && (
              <span
                data-testid="entity-status-badge"
                className={`px-2 py-0.5 text-[11px] font-mono rounded border ${getStatusBadgeClass(
                  String(entityStatus)
                )}`}
              >
                {entityStatus}
              </span>
            )}

            {/* Close Button */}
            <button
              onClick={clearSelectedEntity}
              aria-label="Close Inspector"
              data-testid="close-inspector-button"
              className="p-1 rounded text-slate-400 hover:text-slate-100 hover:bg-slate-800 transition focus:outline-none focus:ring-1 focus:ring-sky-500"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Title + Copy */}
        <div className="flex items-center justify-between gap-2">
          <h2
            data-testid="entity-title"
            title={entityTitle}
            className="text-base font-bold text-slate-100 font-mono truncate"
          >
            {entityTitle}
          </h2>
          <button
            onClick={handleCopy}
            data-testid="copy-entity-name"
            aria-label="Copy Entity Identifier"
            title="Copy identifier to clipboard"
            className="p-1.5 rounded text-slate-400 hover:text-slate-200 hover:bg-slate-800 transition"
          >
            {copied ? (
              <Check className="w-3.5 h-3.5 text-emerald-400" />
            ) : (
              <Copy className="w-3.5 h-3.5" />
            )}
          </button>
        </div>
      </header>

      {/* State View: Loading Skeleton */}
      {Boolean(isLoadingEntityDetail) && (
        <div
          data-testid="inspector-loading"
          className="flex-1 p-4 space-y-4 animate-pulse overflow-y-auto"
        >
          <div className="h-4 bg-slate-800 rounded w-1/3"></div>
          <div className="space-y-2">
            <div className="h-3 bg-slate-800 rounded w-full"></div>
            <div className="h-3 bg-slate-800 rounded w-5/6"></div>
            <div className="h-3 bg-slate-800 rounded w-4/6"></div>
          </div>
          <div className="h-20 bg-slate-800/60 rounded border border-slate-800"></div>
          <div className="h-28 bg-slate-800/60 rounded border border-slate-800"></div>
          <div className="h-32 bg-slate-800/60 rounded border border-slate-800"></div>
        </div>
      )}

      {/* State View: Error Banner */}
      {!isLoadingEntityDetail && Boolean(lastError) && (
        <div className="p-4 shrink-0">
          <div
            data-testid="inspector-error"
            className="p-3.5 rounded bg-rose-950/40 border border-rose-800 text-rose-200 flex flex-col gap-2"
          >
            <div className="flex items-center gap-2">
              <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />
              <span className="text-xs font-semibold">Failed to load entity details</span>
            </div>
            <p className="text-xs text-rose-300 font-mono break-all">{lastError}</p>
            <button
              onClick={handleRetry}
              data-testid="retry-inspect-button"
              className="self-start mt-1 px-2.5 py-1 text-xs bg-rose-900/60 hover:bg-rose-800 border border-rose-700 rounded text-rose-100 flex items-center gap-1.5 transition"
            >
              <RefreshCw className="w-3 h-3" />
              Retry
            </button>
          </div>
        </div>
      )}

      {/* State View: Normal Detail Body */}
      {!isLoadingEntityDetail && Boolean(selectedEntityDetail) && (
        <div className="flex-1 overflow-y-auto p-4 space-y-4 text-xs">
          {/* General Information Card */}
          <section
            data-testid="section-general-info"
            className="p-3 rounded bg-slate-800/50 border border-slate-700/80 space-y-2.5"
          >
            <div className="flex items-center justify-between text-slate-400 font-medium">
              <span className="flex items-center gap-1.5 text-slate-300 font-semibold">
                <Activity className="w-3.5 h-3.5 text-sky-400" />
                General Information
              </span>
              {generalInfo.sim_time != null && (
                <span className="text-[11px] font-mono text-slate-400">
                  Sim: {formatSimTime(generalInfo.sim_time)}
                </span>
              )}
            </div>

            {/* Homogeneous & Robot-Compatible Badges */}
            {(generalInfo.is_homogeneous !== undefined ||
              generalInfo.is_robot_compatible !== undefined) && (
              <div className="flex flex-wrap gap-1.5 pt-1">
                {generalInfo.is_homogeneous !== undefined && (
                  <span
                    data-testid="homogeneous-pill"
                    className={`px-2 py-0.5 rounded text-[11px] font-mono border ${
                      generalInfo.is_homogeneous
                        ? 'bg-emerald-950 text-emerald-400 border-emerald-800'
                        : 'bg-slate-800 text-slate-400 border-slate-700'
                    }`}
                  >
                    {generalInfo.is_homogeneous ? 'Homogeneous' : 'Mixed SKU'}
                  </span>
                )}
                {generalInfo.is_robot_compatible !== undefined && (
                  <span
                    data-testid="robot-compatible-pill"
                    className={`px-2 py-0.5 rounded text-[11px] font-mono border ${
                      generalInfo.is_robot_compatible
                        ? 'bg-cyan-950 text-cyan-400 border-cyan-800'
                        : 'bg-slate-800 text-slate-400 border-slate-700'
                    }`}
                  >
                    {generalInfo.is_robot_compatible
                      ? 'Robot Compatible'
                      : 'Non-Robot Compatible'}
                  </span>
                )}
              </div>
            )}

            {/* Transit Route */}
            {Boolean(generalInfo.source_zone) && Boolean(generalInfo.target_zone) && (
              <div className="p-2 rounded bg-slate-900/80 border border-slate-800 flex items-center justify-between font-mono text-[11px]">
                <span className="text-slate-300">{String(generalInfo.source_zone)}</span>
                <ArrowRight className="w-3.5 h-3.5 text-sky-400" />
                <span className="text-slate-300">{String(generalInfo.target_zone)}</span>
              </div>
            )}

            {/* Key-Value Attributes Grid */}
            <div className="grid grid-cols-2 gap-x-3 gap-y-1.5 pt-1">
              {Boolean(generalInfo.barcode) && (
                <div>
                  <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                    Barcode
                  </span>
                  <span className="font-mono text-slate-200">
                    {String(generalInfo.barcode)}
                  </span>
                </div>
              )}
              {Boolean(generalInfo.loading_aid_name) && (
                <div>
                  <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                    Loading Aid
                  </span>
                  <span className="font-mono text-slate-200">
                    {String(generalInfo.loading_aid_name)}
                  </span>
                </div>
              )}
              {Boolean(generalInfo.loading_aid_type) && !generalInfo.loading_aid_name && (
                <div>
                  <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                    Loading Aid
                  </span>
                  <span className="font-mono text-slate-200">
                    {String(generalInfo.loading_aid_type)}
                  </span>
                </div>
              )}
              {Boolean(generalInfo.current_area) && (
                <div>
                  <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                    Current Area
                  </span>
                  <span className="font-mono text-slate-200">
                    {String(generalInfo.current_area)}
                  </span>
                </div>
              )}
              {Boolean(generalInfo.area_type) && (
                <div>
                  <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                    Area Type
                  </span>
                  <span className="font-mono text-slate-200">
                    {String(generalInfo.area_type)}
                  </span>
                </div>
              )}
              {generalInfo.current_units_count != null && (
                <div>
                  <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                    Units Count
                  </span>
                  <span className="font-mono text-slate-200">
                    {String(generalInfo.current_units_count)}
                    {generalInfo.max_capacity_units
                      ? ` / ${generalInfo.max_capacity_units}`
                      : ''}
                  </span>
                </div>
              )}
              {generalInfo.reserved_inbound_count != null && (
                <div>
                  <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                    Reserved Inbound
                  </span>
                  <span className="font-mono text-slate-200">
                    {String(generalInfo.reserved_inbound_count)}
                  </span>
                </div>
              )}
              {Boolean(generalInfo.item_number) && (
                <div>
                  <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                    Item SKU
                  </span>
                  <span className="font-mono text-slate-200">
                    {String(generalInfo.item_number)}
                  </span>
                </div>
              )}
              {generalInfo.layers_to_repack != null && (
                <div>
                  <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                    Layers to Repack
                  </span>
                  <span className="font-mono text-slate-200">
                    {String(generalInfo.layers_to_repack)}
                  </span>
                </div>
              )}
              {generalInfo.cases_to_yield != null && (
                <div>
                  <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                    Yield Cases
                  </span>
                  <span className="font-mono text-slate-200">
                    {String(generalInfo.cases_to_yield)}
                  </span>
                </div>
              )}
              {corridorLaneIndex != null && !Number.isNaN(Number(corridorLaneIndex)) && (
                <div>
                  <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                    Corridor Lane
                  </span>
                  <span
                    data-testid="inspector-lane-index"
                    className="font-mono text-slate-200"
                  >
                    {`Lane ${Number(corridorLaneIndex) + 1}`}
                  </span>
                </div>
              )}
              {generalInfo.priority != null && (
                <div>
                  <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                    Priority
                  </span>
                  <span className="font-mono text-slate-200">
                    {String(generalInfo.priority)}
                  </span>
                </div>
              )}
              {generalInfo.transit_duration_s != null && (
                <div>
                  <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                    Transit Duration
                  </span>
                  <span className="font-mono text-slate-200">
                    {formatSimTime(generalInfo.transit_duration_s)}
                  </span>
                </div>
              )}
              {generalInfo.enter_sim_time != null && (
                <div>
                  <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                    Enter Time
                  </span>
                  <span className="font-mono text-slate-200">
                    {formatSimTime(generalInfo.enter_sim_time)}
                  </span>
                </div>
              )}
              {generalInfo.exit_sim_time != null && (
                <div>
                  <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                    Exit Time
                  </span>
                  <span className="font-mono text-slate-200">
                    {formatSimTime(generalInfo.exit_sim_time)}
                  </span>
                </div>
              )}
            </div>

            {/* Drill-down cross-links in general info */}
            <div className="flex flex-wrap gap-1.5 pt-2">
              {Boolean(generalInfo.in_transit_tpo_id) && (
                <button
                  data-testid="link-in-transit-tpo"
                  onClick={() =>
                    selectEntity(String(generalInfo.in_transit_tpo_id), 'TPO')
                  }
                  className="px-2 py-1 rounded bg-indigo-950/80 hover:bg-indigo-900 border border-indigo-800 text-indigo-300 font-mono text-[11px] flex items-center gap-1 transition"
                >
                  <ExternalLink className="w-3 h-3" />
                  TPO: {String(generalInfo.in_transit_tpo_id).slice(0, 8)}
                </button>
              )}
              {Boolean(generalInfo.current_station_id) && (
                <button
                  data-testid="link-current-station"
                  onClick={() =>
                    selectEntity(String(generalInfo.current_station_id), 'STATION')
                  }
                  className="px-2 py-1 rounded bg-purple-950/80 hover:bg-purple-900 border border-purple-800 text-purple-300 font-mono text-[11px] flex items-center gap-1 transition"
                >
                  <ExternalLink className="w-3 h-3" />
                  Station
                </button>
              )}
              {Boolean(generalInfo.target_station_code) && (
                <button
                  data-testid="link-target-station"
                  onClick={() =>
                    selectEntity(String(generalInfo.target_station_code), 'STATION')
                  }
                  className="px-2 py-1 rounded bg-purple-950/80 hover:bg-purple-900 border border-purple-800 text-purple-300 font-mono text-[11px] flex items-center gap-1 transition"
                >
                  <ExternalLink className="w-3 h-3" />
                  Station: {String(generalInfo.target_station_code)}
                </button>
              )}
              {Boolean(generalInfo.source_lu_barcode) && (
                <button
                  data-testid="link-source-lu"
                  onClick={() =>
                    selectEntity(String(generalInfo.source_lu_barcode), 'LU')
                  }
                  className="px-2 py-1 rounded bg-sky-950/80 hover:bg-sky-900 border border-sky-800 text-sky-300 font-mono text-[11px] flex items-center gap-1 transition"
                >
                  <ExternalLink className="w-3 h-3" />
                  Source LU: {String(generalInfo.source_lu_barcode)}
                </button>
              )}
              {Boolean(generalInfo.outbound_lu_barcode) && (
                <button
                  data-testid="link-outbound-lu"
                  onClick={() =>
                    selectEntity(String(generalInfo.outbound_lu_barcode), 'LU')
                  }
                  className="px-2 py-1 rounded bg-sky-950/80 hover:bg-sky-900 border border-sky-800 text-sky-300 font-mono text-[11px] flex items-center gap-1 transition"
                >
                  <ExternalLink className="w-3 h-3" />
                  Outbound LU: {String(generalInfo.outbound_lu_barcode)}
                </button>
              )}
              {Boolean(generalInfo.lu_barcode) && entityType === 'TPO' && (
                <button
                  data-testid="link-tpo-lu"
                  onClick={() =>
                    selectEntity(String(generalInfo.lu_barcode), 'LU')
                  }
                  className="px-2 py-1 rounded bg-sky-950/80 hover:bg-sky-900 border border-sky-800 text-sky-300 font-mono text-[11px] flex items-center gap-1 transition"
                >
                  <ExternalLink className="w-3 h-3" />
                  LU: {String(generalInfo.lu_barcode)}
                </button>
              )}
              {Boolean(generalInfo.related_rpo_id) && (
                <button
                  data-testid="link-related-rpo"
                  onClick={() =>
                    selectEntity(String(generalInfo.related_rpo_id), 'RPO')
                  }
                  className="px-2 py-1 rounded bg-amber-950/80 hover:bg-amber-900 border border-amber-800 text-amber-300 font-mono text-[11px] flex items-center gap-1 transition"
                >
                  <ExternalLink className="w-3 h-3" />
                  RPO: {String(generalInfo.related_rpo_id).slice(0, 8)}
                </button>
              )}
              {Boolean(generalInfo.related_pio_id) && (
                <button
                  data-testid="link-related-pio"
                  onClick={() =>
                    selectEntity(String(generalInfo.related_pio_id), 'PIO')
                  }
                  className="px-2 py-1 rounded bg-teal-950/80 hover:bg-teal-900 border border-teal-800 text-teal-300 font-mono text-[11px] flex items-center gap-1 transition"
                >
                  <ExternalLink className="w-3 h-3" />
                  PIO: {String(generalInfo.related_pio_id).slice(0, 8)}
                </button>
              )}
            </div>
          </section>

          {/* Packaging Specifications Card */}
          {Boolean(pkv) && (
            <section
              data-testid="section-packaging-spec"
              className="p-3 rounded bg-slate-800/50 border border-slate-700/80 space-y-2.5"
            >
              <div className="flex items-center gap-1.5 text-slate-300 font-semibold">
                <Box className="w-3.5 h-3.5 text-amber-400" />
                Packaging Specifications
              </div>

              <div className="grid grid-cols-2 gap-x-3 gap-y-1.5">
                {Boolean(pkv?.pkv_code) && (
                  <div>
                    <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                      PKV Code
                    </span>
                    <span className="font-mono text-slate-200">
                      {String(pkv?.pkv_code)}
                    </span>
                  </div>
                )}
                {Boolean(pkv?.description) && (
                  <div>
                    <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                      Description
                    </span>
                    <span className="text-slate-200 truncate block">
                      {String(pkv?.description)}
                    </span>
                  </div>
                )}
                {pkv?.cases_per_layer != null && (
                  <div>
                    <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                      Cases / Layer
                    </span>
                    <span className="font-mono text-slate-200">
                      {String(pkv.cases_per_layer)}
                    </span>
                  </div>
                )}
                {pkv?.layers_per_pallet != null && (
                  <div>
                    <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                      Layers / Pallet
                    </span>
                    <span className="font-mono text-slate-200">
                      {String(pkv.layers_per_pallet)}
                    </span>
                  </div>
                )}
                {(pkv?.total_cases_per_pallet != null || pkv?.total_cases != null) && (
                  <div>
                    <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                      Total Cases
                    </span>
                    <span className="font-mono text-slate-200">
                      {String(pkv.total_cases_per_pallet ?? pkv.total_cases)}
                    </span>
                  </div>
                )}
                {pkv?.case_weight_kg != null && (
                  <div>
                    <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                      Case Weight
                    </span>
                    <span className="font-mono text-slate-200">
                      {Number(pkv.case_weight_kg).toFixed(2)} kg
                    </span>
                  </div>
                )}
                {pkv?.case_length_m != null &&
                  pkv?.case_width_m != null &&
                  pkv?.case_height_m != null && (
                    <div className="col-span-2">
                      <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                        Dimensions (L × W × H)
                      </span>
                      <span className="font-mono text-slate-200">
                        {Number(pkv.case_length_m).toFixed(2)} ×{' '}
                        {Number(pkv.case_width_m).toFixed(2)} ×{' '}
                        {Number(pkv.case_height_m).toFixed(2)} m
                      </span>
                    </div>
                  )}
                {pkv?.case_volume_m3 != null && (
                  <div>
                    <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                      Case Volume
                    </span>
                    <span className="font-mono text-slate-200">
                      {Number(pkv.case_volume_m3).toFixed(3)} m³
                    </span>
                  </div>
                )}
              </div>
            </section>
          )}

          {/* Cubature Utilization Card */}
          {Boolean(cubature) && (
            <section
              data-testid="section-cubature"
              className="p-3 rounded bg-slate-800/50 border border-slate-700/80 space-y-2.5"
            >
              <div className="flex items-center gap-1.5 text-slate-300 font-semibold">
                <Scale className="w-3.5 h-3.5 text-sky-400" />
                Cubature Utilization
              </div>

              {cubatureUtilPct !== null && (
                <div className="space-y-1">
                  <div className="flex items-center justify-between text-[11px] font-mono">
                    <span className="text-slate-400">Volume Utilization</span>
                    <span className="font-semibold text-slate-200">
                      {cubatureUtilPct}%
                    </span>
                  </div>
                  <div className="w-full h-2 rounded-full bg-slate-700 overflow-hidden">
                    <div
                      role="progressbar"
                      aria-valuenow={cubatureUtilPct}
                      aria-valuemin={0}
                      aria-valuemax={100}
                      className={`h-full rounded-full transition-all duration-300 ${
                        cubatureUtilPct > 95
                          ? 'bg-rose-500'
                          : cubatureUtilPct > 85
                          ? 'bg-amber-500'
                          : 'bg-sky-500'
                      }`}
                      style={{ width: `${cubatureUtilPct}%` }}
                    />
                  </div>
                </div>
              )}

              <div className="grid grid-cols-2 gap-x-3 gap-y-1.5 pt-1">
                {Boolean(cubature?.cubature_code || cubature?.description) && (
                  <div>
                    <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                      Cubature
                    </span>
                    <span className="font-mono text-slate-200">
                      {String(cubature?.cubature_code ?? cubature?.description)}
                    </span>
                  </div>
                )}
                {cubature?.max_weight_kg != null && (
                  <div>
                    <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                      Max Weight
                    </span>
                    <span className="font-mono text-slate-200">
                      {Number(cubature.max_weight_kg).toFixed(1)} kg
                    </span>
                  </div>
                )}
                {curLoadVol != null && (
                  <div>
                    <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                      Current Volume
                    </span>
                    <span className="font-mono text-slate-200">
                      {curLoadVol.toFixed(3)} m³
                    </span>
                  </div>
                )}
                {maxLoadVol != null && (
                  <div>
                    <span className="text-slate-400 block text-[10px] uppercase tracking-wider">
                      Max Volume
                    </span>
                    <span className="font-mono text-slate-200">
                      {maxLoadVol.toFixed(3)} m³
                    </span>
                  </div>
                )}
              </div>
            </section>
          )}

          {/* Order Lineage & Schedule Card */}
          {(Boolean(lineage) || hasTimestamps) && (
            <section
              data-testid="section-order-lineage"
              className="p-3 rounded bg-slate-800/50 border border-slate-700/80 space-y-2.5"
            >
              <div className="flex items-center gap-1.5 text-slate-300 font-semibold">
                <Calendar className="w-3.5 h-3.5 text-teal-400" />
                Order Lineage & Schedule
              </div>

              {/* Active / Parent Order Link */}
              {Boolean(
                lineage &&
                  (lineage.order_id ||
                    lineage.order_number ||
                    lineage.rpo_number ||
                    lineage.pio_number)
              ) && (
                <div className="p-2 rounded bg-slate-900/80 border border-slate-800 flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 overflow-hidden">
                    {Boolean(lineage?.order_type) && (
                      <span
                        className={`px-1.5 py-0.5 text-[10px] font-mono rounded border ${getEntityTypeBadgeClass(
                          lineage!.order_type as EntityType
                        )}`}
                      >
                        {String(lineage!.order_type)}
                      </span>
                    )}
                    <span className="font-mono font-medium text-slate-200 truncate">
                      {String(
                        lineage?.order_number ||
                          lineage?.rpo_number ||
                          lineage?.pio_number ||
                          lineage?.order_id
                      )}
                    </span>
                  </div>
                  <button
                    data-testid="btn-inspect-lineage-order"
                    onClick={() =>
                      selectEntity(
                        String(
                          lineage?.order_id ||
                            lineage?.order_number ||
                            lineage?.rpo_number ||
                            lineage?.pio_number
                        ),
                        (lineage?.order_type as EntityType) || 'PIO'
                      )
                    }
                    className="px-2 py-1 rounded bg-teal-950 hover:bg-teal-900 border border-teal-800 text-teal-300 font-mono text-[11px] flex items-center gap-1 shrink-0 transition"
                  >
                    <ExternalLink className="w-3 h-3" />
                    Inspect
                  </button>
                </div>
              )}

              {/* Station Active Order Drill-Down */}
              {Boolean(
                lineage && (lineage.active_order_id || lineage.active_order_number)
              ) && (
                <div className="p-2 rounded bg-slate-900/80 border border-slate-800 flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 overflow-hidden">
                    {Boolean(lineage?.active_order_type) && (
                      <span
                        className={`px-1.5 py-0.5 text-[10px] font-mono rounded border ${getEntityTypeBadgeClass(
                          lineage!.active_order_type as EntityType
                        )}`}
                      >
                        {String(lineage!.active_order_type)}
                      </span>
                    )}
                    <span className="font-mono font-medium text-slate-200 truncate">
                      {String(
                        lineage?.active_order_number || lineage?.active_order_id
                      )}
                    </span>
                  </div>
                  <button
                    data-testid="btn-inspect-active-order"
                    onClick={() =>
                      selectEntity(
                        String(
                          lineage?.active_order_id ||
                            lineage?.active_order_number
                        ),
                        (lineage?.active_order_type as EntityType) || 'RPO'
                      )
                    }
                    className="px-2 py-1 rounded bg-amber-950 hover:bg-amber-900 border border-amber-800 text-amber-300 font-mono text-[11px] flex items-center gap-1 shrink-0 transition"
                  >
                    <ExternalLink className="w-3 h-3" />
                    Inspect Order
                  </button>
                </div>
              )}

              {/* Current LU Link in Station */}
              {Boolean(
                lineage && (lineage.current_lu_barcode || lineage.current_lu_id)
              ) && (
                <button
                  data-testid="btn-inspect-current-lu"
                  onClick={() =>
                    selectEntity(
                      String(lineage!.current_lu_barcode || lineage!.current_lu_id),
                      'LU'
                    )
                  }
                  className="w-full px-2.5 py-1.5 rounded bg-sky-950/80 hover:bg-sky-900 border border-sky-800 text-sky-300 font-mono text-[11px] flex items-center justify-between transition"
                >
                  <span className="flex items-center gap-1.5">
                    <Warehouse className="w-3 h-3 text-sky-400" />
                    Current LU: {String(lineage!.current_lu_barcode || lineage!.current_lu_id)}
                  </span>
                  <ExternalLink className="w-3 h-3" />
                </button>
              )}

              {/* Timings Grid */}
              {hasTimestamps && (
                <div className="grid grid-cols-2 gap-x-3 gap-y-1.5 pt-1 border-t border-slate-800/80">
                  {plannedStart != null && (
                    <div>
                      <span className="text-slate-400 block text-[10px] uppercase tracking-wider flex items-center gap-1">
                        <Clock className="w-2.5 h-2.5" /> Planned Start
                      </span>
                      <span className="font-mono text-slate-200">
                        {formatSimTime(plannedStart)}
                      </span>
                    </div>
                  )}
                  {plannedFinish != null && (
                    <div>
                      <span className="text-slate-400 block text-[10px] uppercase tracking-wider flex items-center gap-1">
                        <Clock className="w-2.5 h-2.5" /> Planned Finish
                      </span>
                      <span className="font-mono text-slate-200">
                        {formatSimTime(plannedFinish)}
                      </span>
                    </div>
                  )}
                  {latestFinish != null && (
                    <div>
                      <span className="text-slate-400 block text-[10px] uppercase tracking-wider flex items-center gap-1">
                        <Clock className="w-2.5 h-2.5" /> Latest Finish
                      </span>
                      <span className="font-mono text-slate-200">
                        {formatSimTime(latestFinish)}
                      </span>
                    </div>
                  )}
                  {actualStart != null && (
                    <div>
                      <span className="text-slate-400 block text-[10px] uppercase tracking-wider flex items-center gap-1">
                        <Clock className="w-2.5 h-2.5" /> Actual Start
                      </span>
                      <span className="font-mono text-slate-200">
                        {formatSimTime(actualStart)}
                      </span>
                    </div>
                  )}
                  {actualFinish != null && (
                    <div>
                      <span className="text-slate-400 block text-[10px] uppercase tracking-wider flex items-center gap-1">
                        <Clock className="w-2.5 h-2.5" /> Actual Finish
                      </span>
                      <span className="font-mono text-slate-200">
                        {formatSimTime(actualFinish)}
                      </span>
                    </div>
                  )}
                </div>
              )}

              {/* PIO Stage Instances: Linked RPOs & Shipping TPOs */}
              {(linkedRpos.length > 0 || shippingTpos.length > 0) && (
                <div
                  data-testid="section-pio-stage-instances"
                  className="pt-2 border-t border-slate-800/80 space-y-2"
                >
                  {linkedRpos.length > 0 && (
                    <div className="space-y-1.5">
                      <div className="text-[10px] font-semibold uppercase tracking-wider text-amber-300/90">
                        Linked RPOs ({linkedRpos.length})
                      </div>
                      {linkedRpos.map((rpo, idx) => {
                        const rpoCode = String(
                          rpo.rpo_number ?? rpo.entity_id ?? `RPO-${idx + 1}`
                        );
                        const rpoStatus =
                          rpo.status != null ? String(rpo.status) : null;
                        const stationPart =
                          rpo.target_station_code != null
                            ? String(rpo.target_station_code)
                            : 'Unassigned';
                        const casesPart =
                          rpo.cases_to_yield != null &&
                          Number.isFinite(Number(rpo.cases_to_yield))
                            ? `${Number(rpo.cases_to_yield)} cases`
                            : null;
                        const subtitle = casesPart
                          ? `${stationPart} · ${casesPart}`
                          : stationPart;
                        const timeRange = `${formatOptionalSimTime(
                          rpo.actual_start_time
                        )} → ${formatOptionalSimTime(rpo.actual_finish_time)}`;

                        return (
                          <StageInstanceRow
                            key={`rpo-${String(
                              rpo.entity_id ?? rpo.rpo_number ?? idx
                            )}`}
                            code={rpoCode}
                            status={rpoStatus}
                            subtitle={subtitle}
                            timeRange={timeRange}
                            testId={`btn-inspect-pio-rpo-${rpoCode}`}
                            buttonClassName="bg-amber-950 hover:bg-amber-900 border-amber-800 text-amber-300"
                            onInspect={() =>
                              selectEntity(
                                String(rpo.entity_id ?? rpo.rpo_number),
                                'RPO'
                              )
                            }
                          />
                        );
                      })}
                    </div>
                  )}

                  {shippingTpos.length > 0 && (
                    <div className="space-y-1.5">
                      <div className="text-[10px] font-semibold uppercase tracking-wider text-indigo-300/90">
                        Shipping TPOs ({shippingTpos.length})
                      </div>
                      {shippingTpos.map((tpo, idx) => {
                        const tpoCode = String(
                          tpo.tpo_number ?? tpo.entity_id ?? `TPO-${idx + 1}`
                        );
                        const tpoStatus =
                          tpo.status != null ? String(tpo.status) : null;
                        const sourceZone =
                          tpo.source_zone != null
                            ? String(tpo.source_zone)
                            : '--';
                        const targetZone =
                          tpo.target_zone != null
                            ? String(tpo.target_zone)
                            : '--';
                        const subtitle = `${sourceZone} → ${targetZone}`;
                        const timeRange = `${formatOptionalSimTime(
                          tpo.start_time
                        )} → ${formatOptionalSimTime(tpo.arrival_time)}`;

                        return (
                          <StageInstanceRow
                            key={`tpo-${String(
                              tpo.entity_id ?? tpo.tpo_number ?? idx
                            )}`}
                            code={tpoCode}
                            status={tpoStatus}
                            subtitle={subtitle}
                            timeRange={timeRange}
                            testId={`btn-inspect-pio-tpo-${tpoCode}`}
                            buttonClassName="bg-indigo-950 hover:bg-indigo-900 border-indigo-800 text-indigo-300"
                            onInspect={() =>
                              selectEntity(
                                String(tpo.entity_id ?? tpo.tpo_number),
                                'TPO'
                              )
                            }
                          />
                        );
                      })}
                    </div>
                  )}
                </div>
              )}
            </section>
          )}

          {/* Item SKUs / Order Lines Card */}
          {items && items.length > 0 && (
            <section
              data-testid="section-items"
              className="p-3 rounded bg-slate-800/50 border border-slate-700/80 space-y-2.5"
            >
              <div className="flex items-center justify-between text-slate-300 font-semibold">
                <span className="flex items-center gap-1.5">
                  <Layers className="w-3.5 h-3.5 text-indigo-400" />
                  Item SKUs / Lines ({items.length})
                </span>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left font-mono text-[11px] border-collapse">
                  <thead>
                    <tr className="border-b border-slate-700/80 text-slate-400 text-[10px] uppercase tracking-wider">
                      {items[0]?.cases_required !== undefined ? (
                        <>
                          <th className="py-1 px-1.5">Seq</th>
                          <th className="py-1 px-1.5">Item #</th>
                          <th className="py-1 px-1.5 text-right">Req</th>
                          <th className="py-1 px-1.5 text-right">Alloc</th>
                          <th className="py-1 px-1.5 text-right">Picked</th>
                        </>
                      ) : (
                        <>
                          <th className="py-1 px-1.5">Item #</th>
                          <th className="py-1 px-1.5">PKV</th>
                          <th className="py-1 px-1.5 text-right">Cases</th>
                          <th className="py-1 px-1.5 text-right">Layers</th>
                        </>
                      )}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {items.map((it, idx) => (
                      <tr key={idx} className="hover:bg-slate-800/40 text-slate-200">
                        {it.cases_required !== undefined ? (
                          <>
                            <td className="py-1.5 px-1.5 text-slate-400">
                              {String(it.line_sequence ?? idx + 1)}
                            </td>
                            <td className="py-1.5 px-1.5 font-medium text-sky-300">
                              {String(it.item_number ?? 'UNKNOWN')}
                            </td>
                            <td className="py-1.5 px-1.5 text-right font-medium">
                              {String(it.cases_required)}
                            </td>
                            <td className="py-1.5 px-1.5 text-right text-slate-400">
                              {String(it.cases_allocated_in_reserve ?? '-')}
                            </td>
                            <td className="py-1.5 px-1.5 text-right text-emerald-400 font-semibold">
                              {String(it.cases_picked ?? 0)}
                            </td>
                          </>
                        ) : (
                          <>
                            <td className="py-1.5 px-1.5 font-medium text-sky-300">
                              {String(it.item_number ?? 'UNKNOWN')}
                            </td>
                            <td className="py-1.5 px-1.5 text-slate-400">
                              {String(it.pkv_code ?? '-')}
                            </td>
                            <td className="py-1.5 px-1.5 text-right font-medium">
                              {String(it.case_quantity ?? it.quantity_cases ?? '-')}
                            </td>
                            <td className="py-1.5 px-1.5 text-right text-slate-400">
                              {String(it.layer_quantity ?? it.quantity_layers ?? '-')}
                            </td>
                          </>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {/* Raw Data Inspector */}
          <details
            data-testid="details-raw-data"
            className="group border border-slate-800 rounded bg-slate-950/60 p-2.5 transition"
          >
            <summary className="cursor-pointer text-xs font-semibold text-slate-400 hover:text-slate-200 flex items-center justify-between select-none">
              <span>Raw Data</span>
              <ChevronDown className="w-3.5 h-3.5 text-slate-500 transition-transform group-open:rotate-180" />
            </summary>
            <pre
              data-testid="raw-data-content"
              className="text-[10px] font-mono text-slate-400 bg-slate-950 p-2 rounded overflow-x-auto mt-2 border border-slate-800/80"
            >
              {JSON.stringify(
                selectedEntityDetail?.raw_data ?? selectedEntityDetail,
                null,
                2
              )}
            </pre>
          </details>
        </div>
      )}
    </aside>
  );
};

export default EntityInspector;
