import type React from 'react';
import {
  Bot,
  User,
  Clock,
  Layers,
  Package,
  CheckCircle2,
} from 'lucide-react';
import { getZoneRouteMetaByType } from '../constants/routes';
import {
  EntityType,
  HighBayZoneState,
  SCPReserveZoneState,
  ShippingBufferZoneState,
  StationCardState,
  StationaryLUSummary,
  StationVisualStatus,
  OperatorType,
} from '../types/warehouse';

export type ZoneType =
  | 'HIGH_BAY'
  | 'ZONE_1'
  | 'ZONE_1_HIGH_BAY'
  | 'REPACKING'
  | 'ZONE_2'
  | 'ZONE_2_REPACKING'
  | 'SCP_RESERVE'
  | 'ZONE_3'
  | 'ZONE_3_SCP_RESERVE'
  | 'PICKING'
  | 'ZONE_4'
  | 'ZONE_4_PICKING'
  | 'SHIPPING_BUFFER'
  | 'ZONE_5'
  | 'ZONE_5_SHIPPING_BUFFER';

export interface ZoneCardProps {
  zoneType: ZoneType;
  data:
    | HighBayZoneState
    | StationCardState[]
    | SCPReserveZoneState
    | ShippingBufferZoneState;
  onSelectEntity?: (id: string, type: EntityType) => void;
  onNavigate?: (route: string) => void;
  className?: string;
}

export function getSkuDotColor(itemNumber: string): string {
  let hash = 0;
  for (let i = 0; i < itemNumber.length; i++) {
    hash = itemNumber.charCodeAt(i) + ((hash << 5) - hash);
  }
  const colors = [
    '#38BDF8', // sky-400
    '#34D399', // emerald-400
    '#FBBF24', // amber-400
    '#A78BFA', // violet-400
    '#F472B6', // pink-400
    '#FB923C', // orange-400
    '#2DD4BF', // teal-400
    '#818CF8', // indigo-400
  ];
  return colors[Math.abs(hash) % colors.length];
}

export function formatCountdown(seconds?: number | null): string {
  if (seconds === undefined || seconds === null) return '--:--';
  const isNegative = seconds < 0;
  const abs = Math.abs(Math.floor(seconds));
  const mins = Math.floor(abs / 60);
  const secs = abs % 60;
  const formatted = `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
  return isNegative ? `-${formatted}` : formatted;
}

// -----------------------------------------------------------------------------
// Shared Sub-components (Reused by TransitCorridor & Zone Detail Views)
// -----------------------------------------------------------------------------

export function OperatorBadge({ operatorType }: { operatorType: OperatorType }) {
  if (operatorType === 'ROBOT') {
    return (
      <span
        data-testid="operator-badge-robot"
        className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-xs font-semibold bg-cyan-950/80 border border-cyan-500 text-cyan-400 shrink-0"
        title="Robot Operator"
      >
        <Bot className="w-3.5 h-3.5 text-cyan-400" />
        <span>ROBOT</span>
      </span>
    );
  }
  return (
    <span
      data-testid="operator-badge-worker"
      className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-xs font-semibold bg-orange-950/80 border border-orange-500 text-orange-400 shrink-0"
      title="Manual Worker"
    >
      <User className="w-3.5 h-3.5 text-orange-400" />
      <span>WORKER</span>
    </span>
  );
}

export function StatusPill({ status }: { status: StationVisualStatus }) {
  let style = 'bg-slate-800 text-slate-300 border-slate-600';
  if (status === 'REPACKING' || status === 'PICKING') {
    style = 'bg-emerald-950/80 text-emerald-400 border-emerald-500';
  } else if (status === 'WAITING_FOR_LU') {
    style = 'bg-amber-950/80 text-amber-400 border-amber-500';
  } else if (status === 'BLOCKED_BY_RESERVE_CAPACITY') {
    style = 'bg-red-950/80 text-red-400 border-red-500 animate-pulse';
  }

  return (
    <span
      data-testid={`status-pill-${status}`}
      className={`inline-block px-1.5 py-0.5 text-[10px] font-mono font-medium rounded border shrink-0 ${style}`}
    >
      {status}
    </span>
  );
}

// -----------------------------------------------------------------------------
// Shared Sub-components: Mini LU Token (Pallet & Tray)
// -----------------------------------------------------------------------------

export function PalletMiniToken({
  lu,
  onClick,
}: {
  lu: StationaryLUSummary;
  onClick?: () => void;
}) {
  const isInhomogeneous = !lu.is_homogeneous;
  const isPartial = !lu.is_full_pallet;

  return (
    <button
      type="button"
      onClick={onClick}
      title={`Pallet: ${lu.lu_barcode} (${lu.item_number}) - ${lu.quantity_cases} cases`}
      data-testid={`pallet-token-${lu.lu_id}`}
      className={`relative w-6 h-6 flex items-center justify-center rounded-sm bg-amber-950 text-amber-200 transition-transform hover:scale-110 cursor-pointer ${
        isInhomogeneous
          ? 'border-2 border-dashed border-cyan-400'
          : 'border-2 border-amber-600'
      }`}
    >
      {isPartial ? (
        <span className="text-[9px] font-bold text-amber-300 leading-none">
          L:{lu.quantity_layers}
        </span>
      ) : (
        <span className="text-[9px] font-bold text-amber-400 leading-none">
          P
        </span>
      )}
    </button>
  );
}

export function TrayMiniToken({
  tray,
  onClick,
}: {
  tray: StationaryLUSummary;
  onClick?: () => void;
}) {
  const dotColor = getSkuDotColor(tray.item_number);

  return (
    <button
      type="button"
      onClick={onClick}
      title={`Tray: ${tray.lu_barcode} (${tray.item_number}) - ${tray.quantity_cases} cases`}
      data-testid={`tray-token-${tray.lu_id}`}
      className="relative w-4 h-3 flex items-center justify-center rounded-xs bg-emerald-950/90 border border-emerald-400 transition-transform hover:scale-110 cursor-pointer shadow-xs"
    >
      <span
        className="w-1.5 h-1.5 rounded-full"
        style={{ backgroundColor: dotColor }}
      />
    </button>
  );
}

// -----------------------------------------------------------------------------
// Shared Overview Summary Helpers
// -----------------------------------------------------------------------------

function ZoneFooterCta({
  borderClass,
  textClass,
}: {
  borderClass: string;
  textClass: string;
}) {
  return (
    <div
      className={`mt-auto pt-2.5 border-t ${borderClass} flex items-center justify-between text-[11px] font-mono font-semibold ${textClass}`}
    >
      <span className="text-[10px] uppercase tracking-wider text-slate-400">
        Zone Overview
      </span>
      <span className="group-hover:translate-x-0.5 transition-transform">
        View Details →
      </span>
    </div>
  );
}

interface StationAggregateSummary {
  totalStations: number;
  robotCount: number;
  workerCount: number;
  activeCount: number;
  waitingCount: number;
  blockedCount: number;
  idleCount: number;
  activeOrderCount: number;
  totalCompleted: number;
  totalTarget: number;
  avgProgressPct: number;
  caseProgressPct: number;
  minCountdown: number | null;
}

function aggregateStationSummary(
  stations: StationCardState[],
  activeStatus: StationVisualStatus
): StationAggregateSummary {
  const totalStations = stations.length;
  let robotCount = 0;
  let workerCount = 0;
  let activeCount = 0;
  let waitingCount = 0;
  let blockedCount = 0;
  let idleCount = 0;
  let activeOrderCount = 0;
  let totalCompleted = 0;
  let totalTarget = 0;
  let progressSum = 0;
  const activeCountdowns: number[] = [];
  const allCountdowns: number[] = [];

  for (const st of stations) {
    if (st.operator_type === 'ROBOT') {
      robotCount += 1;
    } else {
      workerCount += 1;
    }

    if (st.status === activeStatus) {
      activeCount += 1;
    } else if (st.status === 'WAITING_FOR_LU') {
      waitingCount += 1;
    } else if (st.status === 'BLOCKED_BY_RESERVE_CAPACITY') {
      blockedCount += 1;
    } else {
      idleCount += 1;
    }

    const hasActiveOrder = Boolean(st.active_order_id || st.active_order_number);
    if (hasActiveOrder) {
      activeOrderCount += 1;
    }

    totalCompleted += st.progress_completed ?? 0;
    totalTarget += st.progress_total ?? 0;
    progressSum += st.progress_pct ?? 0;

    if (st.staging_countdown_s !== null && st.staging_countdown_s !== undefined) {
      allCountdowns.push(st.staging_countdown_s);
      if (hasActiveOrder || st.status !== 'IDLE') {
        activeCountdowns.push(st.staging_countdown_s);
      }
    }
  }

  const avgProgressPct = totalStations > 0 ? progressSum / totalStations : 0;
  const caseProgressPct =
    totalTarget > 0 ? (totalCompleted / totalTarget) * 100 : avgProgressPct;
  const countdownPool =
    activeCountdowns.length > 0 ? activeCountdowns : allCountdowns;
  const minCountdown =
    countdownPool.length > 0 ? Math.min(...countdownPool) : null;

  return {
    totalStations,
    robotCount,
    workerCount,
    activeCount,
    waitingCount,
    blockedCount,
    idleCount,
    activeOrderCount,
    totalCompleted,
    totalTarget,
    avgProgressPct,
    caseProgressPct,
    minCountdown,
  };
}

function StationStatusSummaryGrid({
  activeLabel,
  summary,
  cardBgClass,
}: {
  activeLabel: string;
  summary: StationAggregateSummary;
  cardBgClass: string;
}) {
  const items = [
    { label: activeLabel, count: summary.activeCount, color: 'text-emerald-400' },
    { label: 'Waiting', count: summary.waitingCount, color: 'text-amber-400' },
    {
      label: 'Blocked',
      count: summary.blockedCount,
      color: summary.blockedCount > 0 ? 'text-red-400' : 'text-slate-300',
    },
    { label: 'Idle', count: summary.idleCount, color: 'text-slate-300' },
  ];

  return (
    <div className="grid grid-cols-2 gap-2">
      {items.map((item) => (
        <div
          key={item.label}
          className={`rounded px-2.5 py-2 border ${cardBgClass} flex items-center justify-between`}
        >
          <span className="text-[10px] text-slate-400 uppercase font-semibold">
            {item.label}
          </span>
          <span className={`text-sm font-mono font-bold ${item.color}`}>
            {item.count}
          </span>
        </div>
      ))}
    </div>
  );
}

// -----------------------------------------------------------------------------
// Zone 1: High Bay Reserve (Operational Summary)
// -----------------------------------------------------------------------------

function HighBayZoneView({ data }: { data: HighBayZoneState }) {
  const activeSkuCount =
    data.active_sku_count ?? data.sku_breakdown?.length ?? 0;
  const isReady = data.total_pallets > 0;

  return (
    <div
      data-testid="zone-1-high-bay"
      className="flex flex-col h-full bg-slate-900/90 border border-slate-700 hover:border-cyan-500/70 rounded-lg p-3 text-slate-100 shadow-lg text-xs transition-colors"
    >
      {/* Header */}
      <div className="flex items-center justify-between pb-2 mb-3 border-b border-slate-800 px-1">
        <div>
          <span className="text-[10px] uppercase tracking-wider text-slate-400 font-bold block">
            ZONE 1
          </span>
          <h3 className="text-sm font-bold tracking-tight text-slate-100">
            HIGH BAY RESERVE
          </h3>
        </div>
        <div className="text-right">
          <div className="font-mono text-xs font-semibold text-cyan-400">
            {data.total_pallets} Pallets
          </div>
          <div className="text-[10px] text-slate-400 font-mono">
            {data.total_cases.toLocaleString()} Cases
          </div>
        </div>
      </div>

      {/* Full vs Partial Pallets Breakdown */}
      <div className="grid grid-cols-2 gap-2 mb-3">
        <div className="bg-slate-800/80 rounded px-2.5 py-2 border border-slate-700/60">
          <div className="text-[10px] text-slate-400">Full Pallets</div>
          <div className="text-sm font-mono font-bold text-slate-100">
            {data.full_pallets_count}
          </div>
        </div>
        <div className="bg-slate-800/80 rounded px-2.5 py-2 border border-slate-700/60">
          <div className="text-[10px] text-amber-400">Partial Pallets</div>
          <div className="text-sm font-mono font-bold text-amber-300">
            {data.partial_pallets_count}
          </div>
        </div>
      </div>

      {/* Aggregate Active SKU Count */}
      <div className="bg-slate-800/60 rounded-md p-2.5 mb-3 border border-slate-700/60 flex items-center justify-between">
        <span className="flex items-center gap-1.5 text-[11px] text-slate-300 font-medium">
          <Package className="w-3.5 h-3.5 text-cyan-400" />
          Active SKUs
        </span>
        <span
          data-testid="high-bay-active-sku-count"
          className="font-mono text-sm font-bold text-cyan-300"
        >
          {activeSkuCount.toLocaleString()}
        </span>
      </div>

      {/* Operational Status Summary */}
      <div className="bg-slate-800/60 rounded-md p-2.5 border border-slate-700/60 space-y-1">
        <span className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold block">
          Reserve Status
        </span>
        <div className="flex items-center gap-2">
          <span
            className={`w-2 h-2 rounded-full ${
              isReady ? 'bg-emerald-400' : 'bg-slate-500'
            }`}
          />
          <span
            className={`font-mono text-xs font-semibold ${
              isReady ? 'text-emerald-300' : 'text-slate-400'
            }`}
          >
            {isReady ? 'Ready for Retrieval' : 'Empty Reserve'}
          </span>
        </div>
      </div>

      <ZoneFooterCta borderClass="border-slate-800" textClass="text-cyan-400" />
    </div>
  );
}

// -----------------------------------------------------------------------------
// Zone 2: Repacking Stations (Operational Summary)
// -----------------------------------------------------------------------------

function RepackingZoneView({ stations }: { stations: StationCardState[] }) {
  const summary = aggregateStationSummary(stations, 'REPACKING');

  return (
    <div
      data-testid="zone-2-repacking"
      className="flex flex-col h-full bg-amber-950/40 border border-amber-800/80 hover:border-amber-500/80 rounded-lg p-3 text-amber-100 shadow-lg text-xs transition-colors"
    >
      {/* Header */}
      <div className="flex items-center justify-between pb-2 mb-3 border-b border-amber-900/60">
        <div>
          <span className="text-[10px] uppercase tracking-wider text-amber-400 font-bold block">
            ZONE 2
          </span>
          <h3 className="text-sm font-bold tracking-tight text-amber-100">
            REPACKING STATIONS
          </h3>
        </div>
        <span className="text-xs font-mono font-semibold text-amber-300">
          {summary.totalStations} Stations
        </span>
      </div>

      {/* Fleet Mix & Active RPO Count */}
      <div className="bg-slate-900/80 rounded-md p-2.5 mb-3 border border-amber-900/50 space-y-1.5">
        <div className="flex items-center justify-between text-[11px] font-mono">
          <span className="text-slate-400">Fleet Mix</span>
          <span className="font-semibold text-slate-100">
            {summary.robotCount} Robots · {summary.workerCount} Workers
          </span>
        </div>
        <div className="flex items-center justify-between text-[11px] font-mono">
          <span className="text-slate-400">Workload</span>
          <span className="font-semibold text-amber-300">
            {summary.activeOrderCount} Active RPOs
          </span>
        </div>
      </div>

      {/* Status Breakdown */}
      <div className="mb-3">
        <StationStatusSummaryGrid
          activeLabel="Active"
          summary={summary}
          cardBgClass="bg-slate-900/80 border-amber-900/50"
        />
      </div>

      {/* Aggregate Average Layer Progress */}
      <div className="bg-slate-900/80 rounded-md p-2.5 border border-amber-900/50 space-y-1.5">
        <div className="flex justify-between text-[11px] font-mono text-slate-300">
          <span className="flex items-center gap-1">
            <Layers className="w-3.5 h-3.5 text-amber-400" />
            Avg Layer Progress
          </span>
          <span className="font-bold text-amber-300">
            {summary.avgProgressPct.toFixed(0)}%
          </span>
        </div>
        <div className="w-full bg-slate-800 rounded-full h-2 overflow-hidden">
          <div
            className="bg-amber-500 h-2 rounded-full transition-all duration-300"
            style={{
              width: `${Math.min(100, Math.max(0, summary.avgProgressPct))}%`,
            }}
          />
        </div>
      </div>

      <ZoneFooterCta
        borderClass="border-amber-900/60"
        textClass="text-amber-300"
      />
    </div>
  );
}

// -----------------------------------------------------------------------------
// Zone 3: SCP Reserve (Operational Summary)
// -----------------------------------------------------------------------------

function SCPReserveZoneView({ data }: { data: SCPReserveZoneState }) {
  const health = data.health_level;
  let healthTheme =
    'bg-emerald-950/40 border-emerald-500 hover:border-emerald-400 text-emerald-100';
  let badgeTheme = 'bg-emerald-950 text-emerald-400 border-emerald-500';

  if (health === 'AMBER') {
    healthTheme =
      'bg-amber-950/40 border-amber-500 hover:border-amber-400 text-amber-100';
    badgeTheme = 'bg-amber-950 text-amber-400 border-amber-500';
  } else if (health === 'CRIMSON') {
    healthTheme =
      'bg-red-950/50 border-red-500 hover:border-red-400 text-red-100 animate-pulse';
    badgeTheme = 'bg-red-950 text-red-400 border-red-500';
  }

  const stockedSkuCount =
    data.stocked_sku_count ?? Object.keys(data.sku_tray_counts || {}).length;

  return (
    <div
      data-testid="zone-3-scp-reserve"
      className={`flex flex-col h-full border rounded-lg p-3 shadow-lg text-xs transition-colors duration-500 ${healthTheme}`}
    >
      {/* Header */}
      <div className="flex items-center justify-between pb-2 mb-3 border-b border-slate-700/60 px-1">
        <div>
          <span className="text-[10px] uppercase tracking-wider text-slate-400 font-bold block">
            ZONE 3
          </span>
          <h3 className="text-sm font-bold tracking-tight text-slate-100">
            SCP RESERVE
          </h3>
        </div>
        <span
          data-testid={`health-badge-${health}`}
          className={`px-2 py-0.5 rounded text-[10px] font-mono font-bold uppercase border ${badgeTheme}`}
        >
          {health}
        </span>
      </div>

      {/* Capacity & Trays Gauge */}
      <div className="bg-slate-900/80 rounded p-2.5 mb-3 border border-slate-800 space-y-2">
        <div className="flex items-center justify-between">
          <span className="text-[11px] text-slate-300 font-medium">
            Tray Capacity
          </span>
          <span className="font-mono text-xs font-bold text-emerald-400">
            {data.current_trays} / {data.max_trays}
          </span>
        </div>
        <div className="w-full bg-slate-800 rounded-full h-2 overflow-hidden">
          <div
            className={`h-2 rounded-full transition-all duration-300 ${
              health === 'CRIMSON'
                ? 'bg-red-500'
                : health === 'AMBER'
                ? 'bg-amber-500'
                : 'bg-emerald-500'
            }`}
            style={{
              width: `${Math.min(100, Math.max(0, data.utilization_pct))}%`,
            }}
          />
        </div>
        <div className="flex justify-between text-[10px] font-mono text-slate-400">
          <span>{data.utilization_pct.toFixed(1)}% Utilized</span>
          <span>Inbound Res: {data.inbound_reserved_trays}</span>
        </div>
      </div>

      {/* Hours of Supply Display */}
      <div className="bg-slate-900/80 rounded p-2.5 mb-3 border border-slate-800 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Clock className="w-4 h-4 text-emerald-400" />
          <div>
            <div className="text-[10px] text-slate-400 uppercase font-semibold">
              Hours of Supply
            </div>
            <div className="text-lg font-mono font-bold text-slate-100 leading-none">
              {data.hours_of_supply.toFixed(1)}h
            </div>
          </div>
        </div>
        <div className="text-right">
          <span className="text-[10px] text-slate-400 block">Target</span>
          <span className="text-xs font-mono text-emerald-400 font-semibold">
            {data.target_hours_of_supply.toFixed(1)}h
          </span>
        </div>
      </div>

      {/* Aggregate Stocked SKUs Count */}
      <div className="bg-slate-900/80 rounded p-2.5 border border-slate-800 flex items-center justify-between">
        <span className="text-[11px] text-slate-300 font-medium">
          Stocked SKUs
        </span>
        <span
          data-testid="scp-stocked-sku-count"
          className="font-mono text-sm font-bold text-emerald-300"
        >
          {stockedSkuCount.toLocaleString()}
        </span>
      </div>

      <ZoneFooterCta
        borderClass="border-slate-800"
        textClass="text-emerald-300"
      />
    </div>
  );
}

// -----------------------------------------------------------------------------
// Zone 4: Picking Stations (Operational Summary)
// -----------------------------------------------------------------------------

function PickingZoneView({ stations }: { stations: StationCardState[] }) {
  const summary = aggregateStationSummary(stations, 'PICKING');
  const isUrgent =
    summary.minCountdown !== null && summary.minCountdown <= 60;

  return (
    <div
      data-testid="zone-4-picking"
      className="flex flex-col h-full bg-purple-950/40 border border-purple-800 hover:border-purple-500 text-purple-100 rounded-lg p-3 shadow-lg text-xs transition-colors"
    >
      {/* Header */}
      <div className="flex items-center justify-between pb-2 mb-3 border-b border-purple-900/60">
        <div>
          <span className="text-[10px] uppercase tracking-wider text-purple-400 font-bold block">
            ZONE 4
          </span>
          <h3 className="text-sm font-bold tracking-tight text-purple-100">
            PICKING STATIONS
          </h3>
        </div>
        <span className="text-xs font-mono font-semibold text-purple-300">
          {summary.totalStations} Stations
        </span>
      </div>

      {/* Fleet Mix & Active PIO Count */}
      <div className="bg-slate-900/80 rounded-md p-2.5 mb-3 border border-purple-900/50 space-y-1.5">
        <div className="flex items-center justify-between text-[11px] font-mono">
          <span className="text-slate-400">Fleet Mix</span>
          <span className="font-semibold text-slate-100">
            {summary.robotCount} Robots · {summary.workerCount} Workers
          </span>
        </div>
        <div className="flex items-center justify-between text-[11px] font-mono">
          <span className="text-slate-400">Workload</span>
          <span className="font-semibold text-purple-300">
            {summary.activeOrderCount} Active PIOs
          </span>
        </div>
      </div>

      {/* Status Breakdown */}
      <div className="mb-3">
        <StationStatusSummaryGrid
          activeLabel="Picking"
          summary={summary}
          cardBgClass="bg-slate-900/80 border-purple-900/50"
        />
      </div>

      {/* Aggregate Case Progress Bar */}
      <div className="bg-slate-900/80 rounded-md p-2.5 mb-3 border border-purple-900/50 space-y-1.5">
        <div className="flex justify-between text-[11px] font-mono text-slate-300">
          <span className="flex items-center gap-1">
            <Package className="w-3.5 h-3.5 text-purple-400" />
            Cases: {summary.totalCompleted}/{summary.totalTarget}
          </span>
          <span className="font-bold text-purple-300">
            {summary.caseProgressPct.toFixed(0)}%
          </span>
        </div>
        <div className="w-full bg-slate-800 rounded-full h-2 overflow-hidden">
          <div
            className="bg-purple-500 h-2 rounded-full transition-all duration-300"
            style={{
              width: `${Math.min(100, Math.max(0, summary.caseProgressPct))}%`,
            }}
          />
        </div>
      </div>

      {/* Earliest Active Staging Countdown Summary */}
      <div className="bg-slate-900/80 rounded-md p-2.5 border border-purple-900/50 flex items-center justify-between">
        <span className="flex items-center gap-1.5 text-[11px] text-slate-300 font-medium">
          <Clock className="w-3.5 h-3.5 text-purple-400 shrink-0" />
          Next Staging Due
        </span>
        <span
          data-testid="picking-next-staging-countdown"
          className={`font-mono text-sm font-semibold ${
            isUrgent ? 'text-red-400 font-bold animate-pulse' : 'text-slate-100'
          }`}
        >
          {formatCountdown(summary.minCountdown)}
        </span>
      </div>

      <ZoneFooterCta
        borderClass="border-purple-900/60"
        textClass="text-purple-300"
      />
    </div>
  );
}

// -----------------------------------------------------------------------------
// Zone 5: Shipping Buffer (Operational Summary)
// -----------------------------------------------------------------------------

function ShippingBufferZoneView({ data }: { data: ShippingBufferZoneState }) {
  return (
    <div
      data-testid="zone-5-shipping-buffer"
      className="flex flex-col h-full bg-teal-950/40 border border-teal-700 hover:border-teal-500 text-teal-100 rounded-lg p-3 shadow-lg text-xs transition-colors"
    >
      {/* Header */}
      <div className="flex items-center justify-between pb-2 mb-3 border-b border-teal-900/60 px-1">
        <div>
          <span className="text-[10px] uppercase tracking-wider text-teal-400 font-bold block">
            ZONE 5
          </span>
          <h3 className="text-sm font-bold tracking-tight text-teal-100">
            SHIPPING BUFFER
          </h3>
        </div>
        <CheckCircle2 className="w-4 h-4 text-teal-400 shrink-0" />
      </div>

      {/* Metrics Container */}
      <div className="space-y-2.5 mb-3">
        <div className="bg-slate-900/80 rounded-md p-2.5 border border-teal-900/40 flex items-center justify-between">
          <span className="text-slate-400 text-[11px] font-medium">
            Completed Pallets
          </span>
          <span className="font-mono text-sm font-bold text-slate-100">
            {data.completed_pallets_count}
          </span>
        </div>
        <div className="bg-slate-900/80 rounded-md p-2.5 border border-teal-900/40 flex items-center justify-between">
          <span className="text-slate-400 text-[11px] font-medium">
            Shipped Cases
          </span>
          <span className="font-mono text-sm font-bold text-teal-300">
            {data.total_cases_shipped.toLocaleString()}
          </span>
        </div>

        {/* On-Time SLA Gauge */}
        <div className="bg-slate-900/80 rounded-md p-2.5 border border-teal-900/40 space-y-1.5">
          <div className="flex justify-between items-center text-[11px]">
            <span className="text-slate-300 font-medium">On-Time SLA</span>
            <span className="font-mono font-bold text-teal-400 text-xs">
              {data.on_time_pct.toFixed(1)}%
            </span>
          </div>
          <div className="w-full bg-slate-800 rounded-full h-2 overflow-hidden">
            <div
              className="bg-teal-500 h-2 rounded-full transition-all duration-300"
              style={{
                width: `${Math.min(100, Math.max(0, data.on_time_pct))}%`,
              }}
            />
          </div>
        </div>
      </div>

      <ZoneFooterCta
        borderClass="border-teal-900/60"
        textClass="text-teal-300"
      />
    </div>
  );
}

// -----------------------------------------------------------------------------
// Main ZoneCard Component
// -----------------------------------------------------------------------------

export function ZoneCard({
  zoneType,
  data,
  onNavigate,
  className = '',
}: ZoneCardProps) {
  const routeMeta = getZoneRouteMetaByType(zoneType);

  const handleNavigate = () => {
    onNavigate?.(routeMeta.path);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      handleNavigate();
    }
  };

  return (
    <div
      role="button"
      tabIndex={0}
      data-testid={`zone-card-${routeMeta.slug}`}
      aria-label={`Open ${routeMeta.label} details`}
      onClick={handleNavigate}
      onKeyDown={handleKeyDown}
      className={`h-full w-full cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 rounded-lg group ${className}`}
    >
      {(zoneType === 'HIGH_BAY' ||
        zoneType === 'ZONE_1' ||
        zoneType === 'ZONE_1_HIGH_BAY') && (
        <HighBayZoneView data={data as HighBayZoneState} />
      )}

      {(zoneType === 'REPACKING' ||
        zoneType === 'ZONE_2' ||
        zoneType === 'ZONE_2_REPACKING') && (
        <RepackingZoneView
          stations={Array.isArray(data) ? (data as StationCardState[]) : []}
        />
      )}

      {(zoneType === 'SCP_RESERVE' ||
        zoneType === 'ZONE_3' ||
        zoneType === 'ZONE_3_SCP_RESERVE') && (
        <SCPReserveZoneView data={data as SCPReserveZoneState} />
      )}

      {(zoneType === 'PICKING' ||
        zoneType === 'ZONE_4' ||
        zoneType === 'ZONE_4_PICKING') && (
        <PickingZoneView
          stations={Array.isArray(data) ? (data as StationCardState[]) : []}
        />
      )}

      {(zoneType === 'SHIPPING_BUFFER' ||
        zoneType === 'ZONE_5' ||
        zoneType === 'ZONE_5_SHIPPING_BUFFER') && (
        <ShippingBufferZoneView data={data as ShippingBufferZoneState} />
      )}
    </div>
  );
}

export default ZoneCard;
