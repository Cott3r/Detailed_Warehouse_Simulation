import React, { useMemo, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Boxes,
  CheckCircle2,
  Clock,
  Cpu,
  Layers,
  Package,
  Truck,
} from 'lucide-react';
import { formatCountdown, getSkuDotColor } from '../ZoneCard';
import {
  ZoneLUExplorer,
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

export interface ZoneDetailViewProps {
  detail: ZoneDetailResponse;
  onSelectEntity: (id: string, type: EntityType) => void;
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

// =============================================================================
// Zone 1: High Bay Reserve
// =============================================================================

/**
 * Full High Bay Reserve view: KPI strip, interactive SKU breakdown table,
 * uncapped Pallet Explorer, and Corridor A queues.
 */
export const HighBayDetailView: React.FC<ZoneDetailViewProps> = ({
  detail,
  onSelectEntity,
}) => {
  const [selectedSku, setSelectedSku] = useState<string | null>(null);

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

  const toggleSku = (itemNumber: string) => {
    setSelectedSku((prev) => (prev === itemNumber ? null : itemNumber));
  };

  return (
    <div data-testid="zone-view-high-bay" className="flex flex-col gap-5">
      {/* KPI Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <ZoneMetricTile
          label="Total Pallets"
          value={totalPallets}
          accentClass="text-sky-300"
          icon={<Boxes className="w-5 h-5 text-sky-400/80" />}
        />
        <ZoneMetricTile
          label="Full Pallets"
          value={fullPallets}
          accentClass="text-slate-100"
          icon={<Package className="w-5 h-5 text-emerald-400/80" />}
        />
        <ZoneMetricTile
          label="Partial Pallets"
          value={partialPallets}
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
            <span className="px-2 py-0.5 rounded bg-slate-800 text-[11px] font-mono text-slate-300">
              {detail.sku_breakdown.length} SKUs
            </span>
          </div>
          <span className="text-[11px] font-mono text-slate-400">
            Click a SKU row to filter pallets below
          </span>
        </div>

        {detail.sku_breakdown.length === 0 ? (
          <div className="rounded border border-dashed border-slate-800 bg-slate-950/50 p-5 text-center text-xs font-mono text-slate-400">
            No SKUs currently stored in High Bay Reserve.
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
                {detail.sku_breakdown.map((sku) => {
                  const isSelected = selectedSku === sku.item_number;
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
      </section>

      {/* Uncapped Pallet Inventory */}
      <ZoneLUExplorer
        title="Pallet Inventory"
        lus={detail.stationary_lus}
        mode="PALLET"
        skuFilter={selectedSku}
        onClearSkuFilter={() => setSelectedSku(null)}
        onSelectEntity={onSelectEntity}
        emptyMessage="No pallets currently stored in High Bay Reserve."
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
export const RepackingDetailView: React.FC<ZoneDetailViewProps> = ({
  detail,
  onSelectEntity,
}) => {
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
 * SKU distribution read from metrics.sku_tray_counts, uncapped Tray Explorer, and Corridor B/C queues.
 */
export const PickingReserveDetailView: React.FC<ZoneDetailViewProps> = ({
  detail,
  onSelectEntity,
}) => {
  const [selectedSku, setSelectedSku] = useState<string | null>(null);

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
    setSelectedSku((prev) => (prev === itemNumber ? null : itemNumber));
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
            <span className="px-2 py-0.5 rounded bg-slate-800 text-[11px] font-mono text-slate-300">
              {skuEntries.length} SKUs
            </span>
          </div>
          <span className="text-[11px] font-mono text-slate-400">
            Click a SKU row to filter trays below
          </span>
        </div>

        {skuEntries.length === 0 ? (
          <div className="rounded border border-dashed border-slate-800 bg-slate-950/50 p-5 text-center text-xs font-mono text-slate-400">
            No trays stocked in Picking Reserve.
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
                {skuEntries.map(([itemNumber, count]) => {
                  const sharePct =
                    totalSkuTrays > 0 ? (count / totalSkuTrays) * 100 : 0;
                  const isSelected = selectedSku === itemNumber;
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
      </section>

      {/* Individual Trays */}
      <ZoneLUExplorer
        title="Individual Trays"
        lus={detail.stationary_lus}
        mode="TRAY"
        skuFilter={selectedSku}
        onClearSkuFilter={() => setSelectedSku(null)}
        onSelectEntity={onSelectEntity}
        emptyMessage="No trays currently stored in Picking Reserve."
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
export const PickingDetailView: React.FC<ZoneDetailViewProps> = ({
  detail,
  onSelectEntity,
}) => {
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
export const ShippingBufferDetailView: React.FC<ZoneDetailViewProps> = ({
  detail,
  onSelectEntity,
}) => {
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
export const ZoneSpecificViewRouter: React.FC<ZoneDetailViewProps> = ({
  detail,
  onSelectEntity,
}) => {
  switch (detail.zone_id) {
    case 'ZONE_1_HIGH_BAY':
      return <HighBayDetailView detail={detail} onSelectEntity={onSelectEntity} />;
    case 'ZONE_2_REPACKING':
      return <RepackingDetailView detail={detail} onSelectEntity={onSelectEntity} />;
    case 'ZONE_3_SCP_RESERVE':
      return (
        <PickingReserveDetailView detail={detail} onSelectEntity={onSelectEntity} />
      );
    case 'ZONE_4_PICKING':
      return <PickingDetailView detail={detail} onSelectEntity={onSelectEntity} />;
    case 'ZONE_5_SHIPPING_BUFFER':
      return (
        <ShippingBufferDetailView detail={detail} onSelectEntity={onSelectEntity} />
      );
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
