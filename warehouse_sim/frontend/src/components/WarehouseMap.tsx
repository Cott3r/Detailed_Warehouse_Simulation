import { useSimStore } from '../store/useSimStore';
import { ZoneCard } from './ZoneCard';
import { TransitCorridor } from './TransitCorridor';
import type {
  WarehouseSnapshotPayload,
  CorridorTelemetry,
  EntityType,
} from '../types/warehouse';
import { Activity, Clock, Layers, Zap } from 'lucide-react';

export interface WarehouseMapProps {
  snapshot?: WarehouseSnapshotPayload | null;
  speedMultiplier?: number;
  onSelectEntity?: (id: string, type: EntityType) => void;
  className?: string;
}

/**
 * Responsive Warehouse Digital Twin Map Canvas (1400px x 700px coordinate space).
 *
 * Coordinates 5 color-coded Warehouse Zones and 4 Transport Corridors (5 directional lanes)
 * flowing from left to right:
 * - Zone 1: High Bay Reserve (x: 20..220)
 * - Corridor A: Forward (y: 200) & Return (y: 480) lanes (x: 220..340)
 * - Zone 2: Repacking Stations (x: 340..540)
 * - Corridor B: Repack → Reserve lane (y: 340, x: 540..660)
 * - Zone 3: SCP Reserve (x: 660..860)
 * - Corridor C: Reserve → Pick lane (y: 340, x: 860..980)
 * - Zone 4: Picking Stations (x: 980..1180)
 * - Corridor D: Pick → Ship lane (y: 340, x: 1180..1290)
 * - Zone 5: Shipping Buffer (x: 1290..1380)
 */
export function WarehouseMap({
  snapshot: propSnapshot,
  speedMultiplier: propSpeedMultiplier,
  onSelectEntity: propOnSelectEntity,
  className = '',
}: WarehouseMapProps) {
  const store = useSimStore();
  const snapshot = propSnapshot !== undefined ? propSnapshot : store.snapshot;
  const speedMultiplier =
    propSpeedMultiplier !== undefined
      ? propSpeedMultiplier
      : store.speedMultiplier;
  const selectEntity = propOnSelectEntity ?? store.selectEntity;
  const activeProfileId = store.activeProfileId;

  // Placeholder Skeleton when telemetry snapshot has not yet loaded
  if (!snapshot) {
    return (
      <div
        data-testid="warehouse-map-skeleton"
        className={`relative w-full h-full flex items-center justify-center bg-[#0B1120] overflow-hidden ${className}`}
      >
        <svg
          viewBox="0 0 1400 700"
          className="w-full h-full max-h-full max-w-full select-none"
          preserveAspectRatio="xMidYMid meet"
          data-testid="warehouse-skeleton-svg"
        >
          <defs>
            <pattern
              id="skeleton-grid"
              width="40"
              height="40"
              patternUnits="userSpaceOnUse"
            >
              <path
                d="M 40 0 L 0 0 0 40"
                fill="none"
                stroke="#1E293B"
                strokeWidth="0.75"
                strokeOpacity="0.4"
              />
            </pattern>
          </defs>
          <rect width="1400" height="700" fill="#0B1120" />
          <rect width="1400" height="700" fill="url(#skeleton-grid)" />

          {/* Skeleton Zone Outlines */}
          <rect
            x="20"
            y="40"
            width="200"
            height="620"
            rx="8"
            fill="#0F172A"
            stroke="#1E293B"
            strokeWidth="2"
            strokeDasharray="6 6"
            className="animate-pulse"
          />
          <rect
            x="340"
            y="40"
            width="200"
            height="620"
            rx="8"
            fill="#0F172A"
            stroke="#1E293B"
            strokeWidth="2"
            strokeDasharray="6 6"
            className="animate-pulse"
          />
          <rect
            x="660"
            y="40"
            width="200"
            height="620"
            rx="8"
            fill="#0F172A"
            stroke="#1E293B"
            strokeWidth="2"
            strokeDasharray="6 6"
            className="animate-pulse"
          />
          <rect
            x="980"
            y="40"
            width="200"
            height="620"
            rx="8"
            fill="#0F172A"
            stroke="#1E293B"
            strokeWidth="2"
            strokeDasharray="6 6"
            className="animate-pulse"
          />
          <rect
            x="1290"
            y="40"
            width="90"
            height="620"
            rx="8"
            fill="#0F172A"
            stroke="#1E293B"
            strokeWidth="2"
            strokeDasharray="6 6"
            className="animate-pulse"
          />

          {/* Skeleton Conveyor Guides */}
          <line
            x1="220"
            y1="200"
            x2="340"
            y2="200"
            stroke="#1E293B"
            strokeWidth="8"
            strokeDasharray="4 4"
          />
          <line
            x1="340"
            y1="480"
            x2="220"
            y2="480"
            stroke="#1E293B"
            strokeWidth="8"
            strokeDasharray="4 4"
          />
          <line
            x1="540"
            y1="340"
            x2="660"
            y2="340"
            stroke="#1E293B"
            strokeWidth="8"
            strokeDasharray="4 4"
          />
          <line
            x1="860"
            y1="340"
            x2="980"
            y2="340"
            stroke="#1E293B"
            strokeWidth="8"
            strokeDasharray="4 4"
          />
          <line
            x1="1180"
            y1="340"
            x2="1290"
            y2="340"
            stroke="#1E293B"
            strokeWidth="8"
            strokeDasharray="4 4"
          />

          <text
            x="700"
            y="350"
            textAnchor="middle"
            dominantBaseline="middle"
            fill="#64748B"
            className="text-sm font-mono"
          >
            Awaiting simulation telemetry stream...
          </text>
        </svg>
      </div>
    );
  }

  // Active Map Telemetry & High-Speed Evaluation
  const isHighSpeed = Boolean(
    snapshot.high_speed_aggregation_active || speedMultiplier >= 1000
  );

  const totalInTransit = Object.values(snapshot.corridors || {}).reduce(
    (acc, c) => acc + (c?.active_transit_count ?? c?.in_transit_lus?.length ?? 0),
    0
  );

  // Corridor Telemetry Fallbacks (guarantees rendering if backend omits a corridor)
  const corridorAForward: CorridorTelemetry = snapshot.corridors?.[
    'CORRIDOR_A_FORWARD'
  ] ?? {
    corridor_id: 'CORRIDOR_A_FORWARD',
    source_zone: 'ZONE_1_HIGH_BAY',
    target_zone: 'ZONE_2_REPACKING',
    direction: 'FORWARD',
    loading_aid_type: 'PALLET',
    active_transit_count: 0,
    flow_rate_lus_per_min: 0,
    high_speed_aggregated_mode: isHighSpeed,
    in_transit_lus: [],
  };

  const corridorAReturn: CorridorTelemetry = snapshot.corridors?.[
    'CORRIDOR_A_RETURN'
  ] ?? {
    corridor_id: 'CORRIDOR_A_RETURN',
    source_zone: 'ZONE_2_REPACKING',
    target_zone: 'ZONE_1_HIGH_BAY',
    direction: 'RETURN',
    loading_aid_type: 'PALLET',
    active_transit_count: 0,
    flow_rate_lus_per_min: 0,
    high_speed_aggregated_mode: isHighSpeed,
    in_transit_lus: [],
  };

  const corridorB: CorridorTelemetry = snapshot.corridors?.[
    'CORRIDOR_B'
  ] ?? {
    corridor_id: 'CORRIDOR_B',
    source_zone: 'ZONE_2_REPACKING',
    target_zone: 'ZONE_3_SCP_RESERVE',
    direction: 'UNIDIRECTIONAL',
    loading_aid_type: 'TRAY',
    active_transit_count: 0,
    flow_rate_lus_per_min: 0,
    high_speed_aggregated_mode: isHighSpeed,
    in_transit_lus: [],
  };

  const corridorC: CorridorTelemetry = snapshot.corridors?.[
    'CORRIDOR_C'
  ] ?? {
    corridor_id: 'CORRIDOR_C',
    source_zone: 'ZONE_3_SCP_RESERVE',
    target_zone: 'ZONE_4_PICKING',
    direction: 'UNIDIRECTIONAL',
    loading_aid_type: 'TRAY',
    active_transit_count: 0,
    flow_rate_lus_per_min: 0,
    high_speed_aggregated_mode: isHighSpeed,
    in_transit_lus: [],
  };

  const corridorD: CorridorTelemetry = snapshot.corridors?.[
    'CORRIDOR_D'
  ] ?? {
    corridor_id: 'CORRIDOR_D',
    source_zone: 'ZONE_4_PICKING',
    target_zone: 'ZONE_5_SHIPPING_BUFFER',
    direction: 'UNIDIRECTIONAL',
    loading_aid_type: 'PALLET',
    active_transit_count: 0,
    flow_rate_lus_per_min: 0,
    high_speed_aggregated_mode: isHighSpeed,
    in_transit_lus: [],
  };

  return (
    <div
      data-testid="warehouse-map-canvas"
      className={`relative w-full h-full flex items-center justify-center bg-[#0B1120] overflow-hidden ${className}`}
    >
      {/* Warehouse Status HUD Overlay */}
      <div
        data-testid="warehouse-status-hud"
        className="absolute top-2 left-4 right-4 flex items-center justify-between pointer-events-none z-10 font-mono text-[11px]"
      >
        <div className="flex items-center gap-2 pointer-events-auto">
          <div
            data-testid="hud-profile-badge"
            className="flex items-center gap-1.5 px-2.5 py-1 rounded bg-slate-900/90 border border-slate-700/80 text-slate-300 font-semibold shadow-md backdrop-blur-xs"
          >
            <Layers className="w-3.5 h-3.5 text-sky-400" />
            <span>PROFILE:</span>
            <span className="text-sky-400">
              {snapshot.profile_name || activeProfileId || 'default_warehouse'}
            </span>
          </div>

          <div
            data-testid="hud-sim-time"
            className="flex items-center gap-1.5 px-2.5 py-1 rounded bg-slate-900/90 border border-slate-700/80 text-slate-300 shadow-md backdrop-blur-xs"
          >
            <Clock className="w-3.5 h-3.5 text-amber-400" />
            <span>SIM TIME:</span>
            <span className="text-amber-400 font-bold">
              {snapshot.sim_time_formatted || `${snapshot.sim_time}s`}
            </span>
          </div>

          <div
            data-testid="hud-in-transit-count"
            className="flex items-center gap-1.5 px-2.5 py-1 rounded bg-slate-900/90 border border-slate-700/80 text-slate-300 shadow-md backdrop-blur-xs"
          >
            <Activity className="w-3.5 h-3.5 text-emerald-400" />
            <span>IN TRANSIT:</span>
            <span className="text-emerald-400 font-bold">
              {totalInTransit} LUs
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2 pointer-events-auto">
          <div
            data-testid="hud-aggregation-status"
            className={`flex items-center gap-1.5 px-2.5 py-1 rounded border font-semibold shadow-md backdrop-blur-xs ${
              isHighSpeed
                ? 'bg-cyan-950/90 border-cyan-400 text-cyan-300 animate-pulse'
                : 'bg-slate-900/90 border-slate-700/80 text-slate-400'
            }`}
          >
            <Zap className={`w-3.5 h-3.5 ${isHighSpeed ? 'text-cyan-400' : 'text-slate-500'}`} />
            <span>
              {isHighSpeed
                ? 'HIGH-SPEED AGGREGATION ACTIVE'
                : 'DISCRETE TOKENS (30Hz)'}
            </span>
          </div>
        </div>
      </div>

      {/* Main SVG Coordinate Canvas */}
      <svg
        viewBox="0 0 1400 700"
        className="w-full h-full max-h-full max-w-full select-none"
        preserveAspectRatio="xMidYMid meet"
        data-testid="warehouse-map-svg"
      >
        <defs>
          <pattern
            id="warehouse-grid"
            width="40"
            height="40"
            patternUnits="userSpaceOnUse"
          >
            <path
              d="M 40 0 L 0 0 0 40"
              fill="none"
              stroke="#1E293B"
              strokeWidth="0.75"
              strokeOpacity="0.4"
            />
          </pattern>
        </defs>

        {/* Canvas Background and Grid */}
        <rect width="1400" height="700" fill="#0B1120" />
        <rect width="1400" height="700" fill="url(#warehouse-grid)" />

        {/* =================================================================== */}
        {/* Corridors (Conveyor Tracks & Moving Tokens)                         */}
        {/* =================================================================== */}

        {/* Corridor A Forward (High Bay -> Repacking, y: 200) */}
        <TransitCorridor
          key="CORRIDOR_A_FORWARD"
          corridor={corridorAForward}
          startX={220}
          startY={200}
          endX={340}
          endY={200}
          onSelectEntity={selectEntity}
          speedMultiplier={speedMultiplier}
        />

        {/* Corridor A Return (Repacking -> High Bay, y: 480) */}
        <TransitCorridor
          key="CORRIDOR_A_RETURN"
          corridor={corridorAReturn}
          startX={340}
          startY={480}
          endX={220}
          endY={480}
          onSelectEntity={selectEntity}
          speedMultiplier={speedMultiplier}
        />

        {/* Corridor B (Repacking -> SCP Reserve, y: 340) */}
        <TransitCorridor
          key="CORRIDOR_B"
          corridor={corridorB}
          startX={540}
          startY={340}
          endX={660}
          endY={340}
          onSelectEntity={selectEntity}
          speedMultiplier={speedMultiplier}
        />

        {/* Corridor C (SCP Reserve -> Picking, y: 340) */}
        <TransitCorridor
          key="CORRIDOR_C"
          corridor={corridorC}
          startX={860}
          startY={340}
          endX={980}
          endY={340}
          onSelectEntity={selectEntity}
          speedMultiplier={speedMultiplier}
        />

        {/* Corridor D (Picking -> Shipping Buffer, y: 340) */}
        <TransitCorridor
          key="CORRIDOR_D"
          corridor={corridorD}
          startX={1180}
          startY={340}
          endX={1290}
          endY={340}
          onSelectEntity={selectEntity}
          speedMultiplier={speedMultiplier}
        />

        {/* =================================================================== */}
        {/* Zones (HTML Cards Rendered via SVG ForeignObjects)                  */}
        {/* =================================================================== */}

        {/* Zone 1: High Bay Reserve (x: 20, y: 40, w: 200, h: 620) */}
        <foreignObject
          data-testid="zone-container-ZONE_1_HIGH_BAY"
          x={20}
          y={40}
          width={200}
          height={620}
          className="overflow-visible"
        >
          <div className="w-full h-full">
            <ZoneCard
              zoneType="ZONE_1_HIGH_BAY"
              data={snapshot.high_bay_zone}
              onSelectEntity={selectEntity}
            />
          </div>
        </foreignObject>

        {/* Zone 2: Repacking Stations (x: 340, y: 40, w: 200, h: 620) */}
        <foreignObject
          data-testid="zone-container-ZONE_2_REPACKING"
          x={340}
          y={40}
          width={200}
          height={620}
          className="overflow-visible"
        >
          <div className="w-full h-full">
            <ZoneCard
              zoneType="ZONE_2_REPACKING"
              data={snapshot.repacking_stations}
              onSelectEntity={selectEntity}
            />
          </div>
        </foreignObject>

        {/* Zone 3: SCP Reserve (x: 660, y: 40, w: 200, h: 620) */}
        <foreignObject
          data-testid="zone-container-ZONE_3_SCP_RESERVE"
          x={660}
          y={40}
          width={200}
          height={620}
          className="overflow-visible"
        >
          <div className="w-full h-full">
            <ZoneCard
              zoneType="ZONE_3_SCP_RESERVE"
              data={snapshot.scp_reserve_zone}
              onSelectEntity={selectEntity}
            />
          </div>
        </foreignObject>

        {/* Zone 4: Picking Stations (x: 980, y: 40, w: 200, h: 620) */}
        <foreignObject
          data-testid="zone-container-ZONE_4_PICKING"
          x={980}
          y={40}
          width={200}
          height={620}
          className="overflow-visible"
        >
          <div className="w-full h-full">
            <ZoneCard
              zoneType="ZONE_4_PICKING"
              data={snapshot.picking_stations}
              onSelectEntity={selectEntity}
            />
          </div>
        </foreignObject>

        {/* Zone 5: Shipping Buffer (x: 1290, y: 40, w: 90, h: 620) */}
        <foreignObject
          data-testid="zone-container-ZONE_5_SHIPPING_BUFFER"
          x={1290}
          y={40}
          width={90}
          height={620}
          className="overflow-visible"
        >
          <div className="w-full h-full">
            <ZoneCard
              zoneType="ZONE_5_SHIPPING_BUFFER"
              data={snapshot.shipping_buffer_zone}
              onSelectEntity={selectEntity}
            />
          </div>
        </foreignObject>
      </svg>
    </div>
  );
}

export default WarehouseMap;
