import {
  Bot,
  User,
  Clock,
  Layers,
  Package,
  CheckCircle2,
} from 'lucide-react';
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
// Sub-components: Operator Badge & Status Pill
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
// Sub-components: Mini LU Token (Pallet & Tray)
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
// Zone 1: High Bay Reserve
// -----------------------------------------------------------------------------

function HighBayZoneView({
  data,
  onSelectEntity,
}: {
  data: HighBayZoneState;
  onSelectEntity?: (id: string, type: EntityType) => void;
}) {
  return (
    <div
      data-testid="zone-1-high-bay"
      className="flex flex-col h-full bg-slate-900/90 border border-slate-700 rounded-lg p-3 text-slate-100 shadow-lg text-xs"
    >
      {/* Header */}
      <div
        className="flex items-center justify-between pb-2 mb-2 border-b border-slate-800 cursor-pointer hover:bg-slate-800/40 rounded px-1 transition-colors"
        onClick={() => onSelectEntity?.(data.zone_id || 'ZONE_1_HIGH_BAY', 'ZONE')}
      >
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

      {/* Full vs Partial Pallets Pill Breakdown */}
      <div className="grid grid-cols-2 gap-2 mb-3">
        <div className="bg-slate-800/80 rounded px-2 py-1 border border-slate-700/60">
          <div className="text-[10px] text-slate-400">Full Pallets</div>
          <div className="text-xs font-mono font-bold text-slate-100">
            {data.full_pallets_count}
          </div>
        </div>
        <div className="bg-slate-800/80 rounded px-2 py-1 border border-slate-700/60">
          <div className="text-[10px] text-amber-400">Partial Pallets</div>
          <div className="text-xs font-mono font-bold text-amber-300">
            {data.partial_pallets_count}
          </div>
        </div>
      </div>

      {/* SKU Breakdown Table */}
      <div className="flex-1 min-h-0 flex flex-col mb-3">
        <span className="text-[10px] uppercase font-semibold text-slate-400 mb-1 flex items-center gap-1">
          <Package className="w-3 h-3 text-slate-400" />
          SKU Breakdown
        </span>
        <div className="flex-1 overflow-y-auto max-h-36 pr-1 space-y-1">
          {data.sku_breakdown && data.sku_breakdown.length > 0 ? (
            data.sku_breakdown.map((sku) => {
              const abcClass = sku.abc_class;
              let abcStyle =
                'bg-slate-800 text-slate-300 border-slate-600';
              if (abcClass === 'A') {
                abcStyle = 'bg-cyan-950/80 text-cyan-400 border-cyan-500/50';
              } else if (abcClass === 'B') {
                abcStyle = 'bg-amber-950/80 text-amber-400 border-amber-500/50';
              }

              return (
                <div
                  key={sku.item_id || sku.item_number}
                  className="flex items-center justify-between bg-slate-800/50 hover:bg-slate-800 px-2 py-1 rounded text-[11px] border border-slate-800 transition-colors"
                >
                  <div className="flex items-center gap-1.5 truncate">
                    <span
                      data-testid={`sku-abc-${sku.item_number}`}
                      className={`px-1 py-0.2 rounded text-[9px] font-bold border shrink-0 ${abcStyle}`}
                    >
                      {abcClass}
                    </span>
                    <span
                      className="font-mono text-slate-200 truncate"
                      title={sku.item_name || sku.item_number}
                    >
                      {sku.item_number}
                    </span>
                  </div>
                  <div className="font-mono text-slate-400 text-right whitespace-nowrap pl-2 shrink-0">
                    <span className="text-slate-200 font-semibold">
                      {sku.pallet_count}p
                    </span>
                    <span className="text-[10px] text-slate-500 ml-1">
                      ({sku.total_cases}c)
                    </span>
                  </div>
                </div>
              );
            })
          ) : (
            <div className="text-[10px] text-slate-500 italic py-2">
              No inventory recorded
            </div>
          )}
        </div>
      </div>

      {/* Sample LUs Mini Grid */}
      <div className="mt-auto pt-2 border-t border-slate-800">
        <span className="text-[10px] uppercase font-semibold text-slate-400 mb-1.5 block">
          Sample Pallets ({data.sample_lus?.length || 0})
        </span>
        <div className="flex flex-wrap gap-1.5 max-h-16 overflow-y-auto">
          {data.sample_lus && data.sample_lus.length > 0 ? (
            data.sample_lus.map((lu) => (
              <PalletMiniToken
                key={lu.lu_id}
                lu={lu}
                onClick={() => onSelectEntity?.(lu.lu_id, 'LU')}
              />
            ))
          ) : (
            <span className="text-[10px] text-slate-500 italic">Empty</span>
          )}
        </div>
      </div>
    </div>
  );
}

// -----------------------------------------------------------------------------
// Zone 2: Repacking Stations
// -----------------------------------------------------------------------------

function RepackingZoneView({
  stations,
  onSelectEntity,
}: {
  stations: StationCardState[];
  onSelectEntity?: (id: string, type: EntityType) => void;
}) {
  return (
    <div
      data-testid="zone-2-repacking"
      className="flex flex-col h-full bg-amber-950/40 border border-amber-800/80 rounded-lg p-3 text-amber-100 shadow-lg text-xs"
    >
      {/* Header */}
      <div className="flex items-center justify-between pb-2 mb-2 border-b border-amber-900/60">
        <div>
          <span className="text-[10px] uppercase tracking-wider text-amber-400 font-bold block">
            ZONE 2
          </span>
          <h3 className="text-sm font-bold tracking-tight text-amber-100">
            REPACKING STATIONS
          </h3>
        </div>
        <span className="text-xs font-mono font-semibold text-amber-300">
          {stations.length} Stations
        </span>
      </div>

      {/* Station Cards Grid / Stack */}
      <div className="flex-1 overflow-y-auto space-y-2.5 pr-0.5">
        {stations.map((st) => (
          <div
            key={st.station_id}
            data-testid={`repack-station-${st.station_code}`}
            className="bg-slate-900/80 border border-amber-900/50 rounded p-2.5 space-y-2 hover:border-amber-700/80 transition-colors"
          >
            {/* Station Header & Operator */}
            <div className="flex flex-wrap items-center justify-between gap-1.5">
              <button
                type="button"
                onClick={() => onSelectEntity?.(st.station_id, 'STATION')}
                className="font-mono font-bold text-slate-100 hover:text-amber-400 transition-colors cursor-pointer text-left shrink-0"
              >
                {st.station_code}
              </button>
              <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                <OperatorBadge operatorType={st.operator_type} />
                <StatusPill status={st.status} />
              </div>
            </div>

            {/* Order & Current LU Details */}
            <div className="grid grid-cols-2 gap-2 text-[11px] font-mono">
              <div className="min-w-0">
                <span className="text-slate-400 text-[10px] block">Order</span>
                {st.active_order_number ? (
                  <button
                    type="button"
                    onClick={() =>
                      st.active_order_id &&
                      onSelectEntity?.(st.active_order_id, 'RPO')
                    }
                    className="text-amber-400 hover:underline truncate block text-left w-full"
                  >
                    {st.active_order_number}
                  </button>
                ) : (
                  <span className="text-slate-500 italic block text-left">None</span>
                )}
              </div>
              <div className="min-w-0">
                <span className="text-slate-400 text-[10px] block">Pallet</span>
                {st.current_lu_barcode ? (
                  <button
                    type="button"
                    onClick={() =>
                      st.current_lu_id &&
                      onSelectEntity?.(st.current_lu_id, 'LU')
                    }
                    className="text-slate-200 hover:underline truncate block text-left w-full"
                  >
                    {st.current_lu_barcode}
                  </button>
                ) : (
                  <span className="text-slate-500 italic block text-left">Empty</span>
                )}
              </div>
            </div>

            {/* Layer Progress Bar */}
            <div className="space-y-1">
              <div className="flex justify-between text-[10px] font-mono text-slate-400">
                <span className="flex items-center gap-1">
                  <Layers className="w-3 h-3 text-amber-500" />
                  Layers: {st.progress_completed}/{st.progress_total}
                </span>
                <span className="font-bold text-amber-300">
                  {st.progress_pct.toFixed(0)}%
                </span>
              </div>
              <div className="w-full bg-slate-800 rounded-full h-1.5 overflow-hidden">
                <div
                  className="bg-amber-500 h-1.5 rounded-full transition-all duration-300"
                  style={{
                    width: `${Math.min(100, Math.max(0, st.progress_pct))}%`,
                  }}
                />
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

// -----------------------------------------------------------------------------
// Zone 3: SCP Reserve
// -----------------------------------------------------------------------------

function SCPReserveZoneView({
  data,
  onSelectEntity,
}: {
  data: SCPReserveZoneState;
  onSelectEntity?: (id: string, type: EntityType) => void;
}) {
  const health = data.health_level;
  let healthTheme = 'bg-emerald-950/40 border-emerald-500 text-emerald-100';
  let badgeTheme = 'bg-emerald-950 text-emerald-400 border-emerald-500';

  if (health === 'AMBER') {
    healthTheme = 'bg-amber-950/40 border-amber-500 text-amber-100';
    badgeTheme = 'bg-amber-950 text-amber-400 border-amber-500';
  } else if (health === 'CRIMSON') {
    healthTheme = 'bg-red-950/50 border-red-500 text-red-100 animate-pulse';
    badgeTheme = 'bg-red-950 text-red-400 border-red-500';
  }

  return (
    <div
      data-testid="zone-3-scp-reserve"
      className={`flex flex-col h-full border rounded-lg p-3 shadow-lg text-xs transition-colors duration-500 ${healthTheme}`}
    >
      {/* Header */}
      <div
        className="flex items-center justify-between pb-2 mb-2 border-b border-slate-700/60 cursor-pointer hover:bg-slate-800/40 rounded px-1 transition-colors"
        onClick={() => onSelectEntity?.(data.zone_id || 'ZONE_3_SCP_RESERVE', 'ZONE')}
      >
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
      <div className="bg-slate-900/80 rounded p-2.5 mb-2.5 border border-slate-800 space-y-2">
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

      {/* Sample Trays Grid */}
      <div className="mt-auto pt-2 border-t border-slate-800">
        <span className="text-[10px] uppercase font-semibold text-slate-400 mb-1.5 block">
          Sample Trays ({data.sample_trays?.length || 0})
        </span>
        <div className="flex flex-wrap gap-1 max-h-20 overflow-y-auto">
          {data.sample_trays && data.sample_trays.length > 0 ? (
            data.sample_trays.map((tray) => (
              <TrayMiniToken
                key={tray.lu_id}
                tray={tray}
                onClick={() => onSelectEntity?.(tray.lu_id, 'LU')}
              />
            ))
          ) : (
            <span className="text-[10px] text-slate-500 italic">
              No trays currently sampled
            </span>
          )}
        </div>
      </div>
    </div>
  );
}

// -----------------------------------------------------------------------------
// Zone 4: Picking Stations
// -----------------------------------------------------------------------------

function PickingZoneView({
  stations,
  onSelectEntity,
}: {
  stations: StationCardState[];
  onSelectEntity?: (id: string, type: EntityType) => void;
}) {
  return (
    <div
      data-testid="zone-4-picking"
      className="flex flex-col h-full bg-purple-950/40 border border-purple-800 text-purple-100 rounded-lg p-3 shadow-lg text-xs"
    >
      {/* Header */}
      <div className="flex items-center justify-between pb-2 mb-2 border-b border-purple-900/60">
        <div>
          <span className="text-[10px] uppercase tracking-wider text-purple-400 font-bold block">
            ZONE 4
          </span>
          <h3 className="text-sm font-bold tracking-tight text-purple-100">
            PICKING STATIONS
          </h3>
        </div>
        <span className="text-xs font-mono font-semibold text-purple-300">
          {stations.length} Stations
        </span>
      </div>

      {/* Picking Station Cards List */}
      <div className="flex-1 overflow-y-auto space-y-2.5 pr-0.5">
        {stations.map((st) => (
          <div
            key={st.station_id}
            data-testid={`pick-station-${st.station_code}`}
            className="bg-slate-900/80 border border-purple-900/50 rounded p-2.5 space-y-2 hover:border-purple-700/80 transition-colors"
          >
            {/* Header: Station & Badges */}
            <div className="flex flex-wrap items-center justify-between gap-1.5">
              <button
                type="button"
                onClick={() => onSelectEntity?.(st.station_id, 'STATION')}
                className="font-mono font-bold text-slate-100 hover:text-purple-400 transition-colors cursor-pointer text-left shrink-0"
              >
                {st.station_code}
              </button>
              <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                <OperatorBadge operatorType={st.operator_type || 'WORKER'} />
                <StatusPill status={st.status} />
              </div>
            </div>

            {/* Active PIO Order & Staging Countdown */}
            <div className="grid grid-cols-2 gap-2 text-[11px] font-mono">
              <div className="min-w-0">
                <span className="text-slate-400 text-[10px] block">Order</span>
                {st.active_order_number ? (
                  <button
                    type="button"
                    onClick={() =>
                      st.active_order_id &&
                      onSelectEntity?.(st.active_order_id, 'PIO')
                    }
                    className="text-purple-300 hover:underline truncate block text-left font-semibold w-full"
                  >
                    {st.active_order_number}
                  </button>
                ) : (
                  <span className="text-slate-500 italic block text-left">None</span>
                )}
              </div>
              <div className="min-w-0">
                <span className="text-slate-400 text-[10px] block flex items-center gap-1">
                  <Clock className="w-2.5 h-2.5 text-purple-400 shrink-0" />
                  Staging Due
                </span>
                <span
                  data-testid={`staging-countdown-${st.station_code}`}
                  className={`font-semibold truncate block text-left ${
                    st.staging_countdown_s !== null &&
                    st.staging_countdown_s !== undefined &&
                    st.staging_countdown_s <= 60
                      ? 'text-red-400 font-bold animate-pulse'
                      : 'text-slate-200'
                  }`}
                >
                  {formatCountdown(st.staging_countdown_s)}
                </span>
              </div>
            </div>

            {/* Case Progress Bar */}
            <div className="space-y-1">
              <div className="flex justify-between text-[10px] font-mono text-slate-400">
                <span className="flex items-center gap-1">
                  <Package className="w-3 h-3 text-purple-400" />
                  Cases: {st.progress_completed}/{st.progress_total}
                </span>
                <span className="font-bold text-purple-300">
                  {st.progress_pct.toFixed(0)}%
                </span>
              </div>
              <div className="w-full bg-slate-800 rounded-full h-1.5 overflow-hidden">
                <div
                  className="bg-purple-500 h-1.5 rounded-full transition-all duration-300"
                  style={{
                    width: `${Math.min(100, Math.max(0, st.progress_pct))}%`,
                  }}
                />
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

// -----------------------------------------------------------------------------
// Zone 5: Shipping Buffer
// -----------------------------------------------------------------------------

function ShippingBufferZoneView({
  data,
  onSelectEntity,
}: {
  data: ShippingBufferZoneState;
  onSelectEntity?: (id: string, type: EntityType) => void;
}) {
  return (
    <div
      data-testid="zone-5-shipping-buffer"
      className="flex flex-col h-full bg-teal-950/40 border border-teal-700 text-teal-100 rounded-lg p-3 shadow-lg text-xs"
    >
      {/* Header */}
      <div
        className="flex items-center justify-between pb-2 mb-2 border-b border-teal-900/60 cursor-pointer hover:bg-slate-800/40 rounded px-1 transition-colors"
        onClick={() => onSelectEntity?.(data.zone_id || 'ZONE_5_SHIPPING_BUFFER', 'ZONE')}
      >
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
          <span className="text-slate-400 text-[11px] font-medium">Completed Pallets</span>
          <span className="font-mono text-xs font-bold text-slate-100">
            {data.completed_pallets_count}
          </span>
        </div>
        <div className="bg-slate-900/80 rounded-md p-2.5 border border-teal-900/40 flex items-center justify-between">
          <span className="text-slate-400 text-[11px] font-medium">Shipped Cases</span>
          <span className="font-mono text-xs font-bold text-teal-300">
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
          <div className="w-full bg-slate-800 rounded-full h-1.5 overflow-hidden">
            <div
              className="bg-teal-500 h-1.5 rounded-full transition-all duration-300"
              style={{
                width: `${Math.min(100, Math.max(0, data.on_time_pct))}%`,
              }}
            />
          </div>
        </div>
      </div>

      {/* Outbound Pallets Grid */}
      <div className="mt-auto pt-2 border-t border-slate-800">
        <span className="text-[10px] uppercase font-semibold text-slate-400 mb-1.5 block">
          Outbound Pallets ({data.outbound_pallets?.length || 0})
        </span>
        <div className="flex flex-wrap gap-1.5 max-h-20 overflow-y-auto">
          {data.outbound_pallets && data.outbound_pallets.length > 0 ? (
            data.outbound_pallets.map((lu) => (
              <PalletMiniToken
                key={lu.lu_id}
                lu={lu}
                onClick={() => onSelectEntity?.(lu.lu_id, 'LU')}
              />
            ))
          ) : (
            <span className="text-[10px] text-slate-500 italic">None ready</span>
          )}
        </div>
      </div>
    </div>
  );
}

// -----------------------------------------------------------------------------
// Main ZoneCard Component
// -----------------------------------------------------------------------------

export function ZoneCard({
  zoneType,
  data,
  onSelectEntity,
  className = '',
}: ZoneCardProps) {
  return (
    <div className={`h-full w-full ${className}`}>
      {(zoneType === 'HIGH_BAY' ||
        zoneType === 'ZONE_1' ||
        zoneType === 'ZONE_1_HIGH_BAY') && (
        <HighBayZoneView
          data={data as HighBayZoneState}
          onSelectEntity={onSelectEntity}
        />
      )}

      {(zoneType === 'REPACKING' ||
        zoneType === 'ZONE_2' ||
        zoneType === 'ZONE_2_REPACKING') && (
        <RepackingZoneView
          stations={data as StationCardState[]}
          onSelectEntity={onSelectEntity}
        />
      )}

      {(zoneType === 'SCP_RESERVE' ||
        zoneType === 'ZONE_3' ||
        zoneType === 'ZONE_3_SCP_RESERVE') && (
        <SCPReserveZoneView
          data={data as SCPReserveZoneState}
          onSelectEntity={onSelectEntity}
        />
      )}

      {(zoneType === 'PICKING' ||
        zoneType === 'ZONE_4' ||
        zoneType === 'ZONE_4_PICKING') && (
        <PickingZoneView
          stations={data as StationCardState[]}
          onSelectEntity={onSelectEntity}
        />
      )}

      {(zoneType === 'SHIPPING_BUFFER' ||
        zoneType === 'ZONE_5' ||
        zoneType === 'ZONE_5_SHIPPING_BUFFER') && (
        <ShippingBufferZoneView
          data={data as ShippingBufferZoneState}
          onSelectEntity={onSelectEntity}
        />
      )}
    </div>
  );
}

export default ZoneCard;
