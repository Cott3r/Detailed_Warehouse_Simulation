import { useSimStore } from '../store/useSimStore';
import { ZoneCard } from './ZoneCard';
import { TransitCorridor } from './TransitCorridor';
import type {
  WarehouseSnapshotPayload,
  CorridorTelemetry,
  EntityType,
} from '../types/warehouse';
import { Activity, Clock, Layers, Zap } from 'lucide-react';

export const MAP_LAYOUT = {
  paddingX: 24,
  zone1Width: 280, // High Bay Reserve
  corridorAWidth: 160, // High Bay <-> Repacking
  zone2Width: 340, // Repacking Stations
  corridorBWidth: 160, // Repacking -> SCP Reserve
  zone3Width: 280, // SCP Reserve
  corridorCWidth: 160, // SCP Reserve -> Picking
  zone4Width: 340, // Picking Stations
  corridorDWidth: 160, // Picking -> Shipping Buffer
  zone5Width: 260, // Shipping Buffer
  paddingRight: 24,
  canvasHeight: 700,
  zoneY: 40,
  zoneHeight: 620,
};

export const TOTAL_WIDTH =
  MAP_LAYOUT.paddingX +
  MAP_LAYOUT.zone1Width +
  MAP_LAYOUT.corridorAWidth +
  MAP_LAYOUT.zone2Width +
  MAP_LAYOUT.corridorBWidth +
  MAP_LAYOUT.zone3Width +
  MAP_LAYOUT.corridorCWidth +
  MAP_LAYOUT.zone4Width +
  MAP_LAYOUT.corridorDWidth +
  MAP_LAYOUT.zone5Width +
  MAP_LAYOUT.paddingRight; // 2188

export const ZONE_COORDINATES = {
  zone1: {
    x: MAP_LAYOUT.paddingX, // 24
    width: MAP_LAYOUT.zone1Width, // 280
    y: MAP_LAYOUT.zoneY, // 40
    height: MAP_LAYOUT.zoneHeight, // 620
  },
  corridorA: {
    startX: MAP_LAYOUT.paddingX + MAP_LAYOUT.zone1Width, // 304
    endX:
      MAP_LAYOUT.paddingX +
      MAP_LAYOUT.zone1Width +
      MAP_LAYOUT.corridorAWidth, // 464
    forwardY: 200,
    returnY: 480,
  },
  zone2: {
    x:
      MAP_LAYOUT.paddingX +
      MAP_LAYOUT.zone1Width +
      MAP_LAYOUT.corridorAWidth, // 464
    width: MAP_LAYOUT.zone2Width, // 340
    y: MAP_LAYOUT.zoneY, // 40
    height: MAP_LAYOUT.zoneHeight, // 620
  },
  corridorB: {
    startX:
      MAP_LAYOUT.paddingX +
      MAP_LAYOUT.zone1Width +
      MAP_LAYOUT.corridorAWidth +
      MAP_LAYOUT.zone2Width, // 804
    endX:
      MAP_LAYOUT.paddingX +
      MAP_LAYOUT.zone1Width +
      MAP_LAYOUT.corridorAWidth +
      MAP_LAYOUT.zone2Width +
      MAP_LAYOUT.corridorBWidth, // 964
    y: 340,
  },
  zone3: {
    x:
      MAP_LAYOUT.paddingX +
      MAP_LAYOUT.zone1Width +
      MAP_LAYOUT.corridorAWidth +
      MAP_LAYOUT.zone2Width +
      MAP_LAYOUT.corridorBWidth, // 964
    width: MAP_LAYOUT.zone3Width, // 280
    y: MAP_LAYOUT.zoneY, // 40
    height: MAP_LAYOUT.zoneHeight, // 620
  },
  corridorC: {
    startX:
      MAP_LAYOUT.paddingX +
      MAP_LAYOUT.zone1Width +
      MAP_LAYOUT.corridorAWidth +
      MAP_LAYOUT.zone2Width +
      MAP_LAYOUT.corridorBWidth +
      MAP_LAYOUT.zone3Width, // 1244
    endX:
      MAP_LAYOUT.paddingX +
      MAP_LAYOUT.zone1Width +
      MAP_LAYOUT.corridorAWidth +
      MAP_LAYOUT.zone2Width +
      MAP_LAYOUT.corridorBWidth +
      MAP_LAYOUT.zone3Width +
      MAP_LAYOUT.corridorCWidth, // 1404
    y: 340,
  },
  zone4: {
    x:
      MAP_LAYOUT.paddingX +
      MAP_LAYOUT.zone1Width +
      MAP_LAYOUT.corridorAWidth +
      MAP_LAYOUT.zone2Width +
      MAP_LAYOUT.corridorBWidth +
      MAP_LAYOUT.zone3Width +
      MAP_LAYOUT.corridorCWidth, // 1404
    width: MAP_LAYOUT.zone4Width, // 340
    y: MAP_LAYOUT.zoneY, // 40
    height: MAP_LAYOUT.zoneHeight, // 620
  },
  corridorD: {
    startX:
      MAP_LAYOUT.paddingX +
      MAP_LAYOUT.zone1Width +
      MAP_LAYOUT.corridorAWidth +
      MAP_LAYOUT.zone2Width +
      MAP_LAYOUT.corridorBWidth +
      MAP_LAYOUT.zone3Width +
      MAP_LAYOUT.corridorCWidth +
      MAP_LAYOUT.zone4Width, // 1744
    endX:
      MAP_LAYOUT.paddingX +
      MAP_LAYOUT.zone1Width +
      MAP_LAYOUT.corridorAWidth +
      MAP_LAYOUT.zone2Width +
      MAP_LAYOUT.corridorBWidth +
      MAP_LAYOUT.zone3Width +
      MAP_LAYOUT.corridorCWidth +
      MAP_LAYOUT.zone4Width +
      MAP_LAYOUT.corridorDWidth, // 1904
    y: 340,
  },
  zone5: {
    x:
      MAP_LAYOUT.paddingX +
      MAP_LAYOUT.zone1Width +
      MAP_LAYOUT.corridorAWidth +
      MAP_LAYOUT.zone2Width +
      MAP_LAYOUT.corridorBWidth +
      MAP_LAYOUT.zone3Width +
      MAP_LAYOUT.corridorCWidth +
      MAP_LAYOUT.zone4Width +
      MAP_LAYOUT.corridorDWidth, // 1904
    width: MAP_LAYOUT.zone5Width, // 260
    y: MAP_LAYOUT.zoneY, // 40
    height: MAP_LAYOUT.zoneHeight, // 620
  },
};

export interface WarehouseMapProps {
  snapshot?: WarehouseSnapshotPayload | null;
  speedMultiplier?: number;
  onSelectEntity?: (id: string, type: EntityType) => void;
  className?: string;
}

/**
 * Responsive Warehouse Digital Twin Map Canvas (2188px x 700px coordinate space).
 *
 * Coordinates 5 color-coded Warehouse Zones and 4 Transport Corridors (5 directional lanes)
 * flowing from left to right:
 * - Zone 1: High Bay Reserve (x: 24..304, w: 280)
 * - Corridor A: Forward (y: 200) & Return (y: 480) lanes (x: 304..464, w: 160)
 * - Zone 2: Repacking Stations (x: 464..804, w: 340)
 * - Corridor B: Repack -> Reserve lane (y: 340, x: 804..964, w: 160)
 * - Zone 3: SCP Reserve (x: 964..1244, w: 280)
 * - Corridor C: Reserve -> Pick lane (y: 340, x: 1244..1404, w: 160)
 * - Zone 4: Picking Stations (x: 1404..1744, w: 340)
 * - Corridor D: Pick -> Ship lane (y: 340, x: 1744..1904, w: 160)
 * - Zone 5: Shipping Buffer (x: 1904..2164, w: 260)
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
        className={`relative w-full h-full bg-[#0B1120] overflow-hidden ${className}`}
      >
        <div
          data-testid="warehouse-skeleton-scroll-container"
          className="w-full h-full overflow-auto"
        >
          <svg
            viewBox={`0 0 ${TOTAL_WIDTH} ${MAP_LAYOUT.canvasHeight}`}
            width={TOTAL_WIDTH}
            height={MAP_LAYOUT.canvasHeight}
            className="block select-none shrink-0"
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
            <rect
              width={TOTAL_WIDTH}
              height={MAP_LAYOUT.canvasHeight}
              fill="#0B1120"
            />
            <rect
              width={TOTAL_WIDTH}
              height={MAP_LAYOUT.canvasHeight}
              fill="url(#skeleton-grid)"
            />

            {/* Skeleton Zone Outlines */}
            <rect
              x={ZONE_COORDINATES.zone1.x}
              y={ZONE_COORDINATES.zone1.y}
              width={ZONE_COORDINATES.zone1.width}
              height={ZONE_COORDINATES.zone1.height}
              rx="8"
              fill="#0F172A"
              stroke="#1E293B"
              strokeWidth="2"
              strokeDasharray="6 6"
              className="animate-pulse"
            />
            <rect
              x={ZONE_COORDINATES.zone2.x}
              y={ZONE_COORDINATES.zone2.y}
              width={ZONE_COORDINATES.zone2.width}
              height={ZONE_COORDINATES.zone2.height}
              rx="8"
              fill="#0F172A"
              stroke="#1E293B"
              strokeWidth="2"
              strokeDasharray="6 6"
              className="animate-pulse"
            />
            <rect
              x={ZONE_COORDINATES.zone3.x}
              y={ZONE_COORDINATES.zone3.y}
              width={ZONE_COORDINATES.zone3.width}
              height={ZONE_COORDINATES.zone3.height}
              rx="8"
              fill="#0F172A"
              stroke="#1E293B"
              strokeWidth="2"
              strokeDasharray="6 6"
              className="animate-pulse"
            />
            <rect
              x={ZONE_COORDINATES.zone4.x}
              y={ZONE_COORDINATES.zone4.y}
              width={ZONE_COORDINATES.zone4.width}
              height={ZONE_COORDINATES.zone4.height}
              rx="8"
              fill="#0F172A"
              stroke="#1E293B"
              strokeWidth="2"
              strokeDasharray="6 6"
              className="animate-pulse"
            />
            <rect
              x={ZONE_COORDINATES.zone5.x}
              y={ZONE_COORDINATES.zone5.y}
              width={ZONE_COORDINATES.zone5.width}
              height={ZONE_COORDINATES.zone5.height}
              rx="8"
              fill="#0F172A"
              stroke="#1E293B"
              strokeWidth="2"
              strokeDasharray="6 6"
              className="animate-pulse"
            />

            {/* Skeleton Conveyor Guides */}
            <line
              x1={ZONE_COORDINATES.corridorA.startX}
              y1={ZONE_COORDINATES.corridorA.forwardY}
              x2={ZONE_COORDINATES.corridorA.endX}
              y2={ZONE_COORDINATES.corridorA.forwardY}
              stroke="#1E293B"
              strokeWidth="8"
              strokeDasharray="4 4"
            />
            <line
              x1={ZONE_COORDINATES.corridorA.endX}
              y1={ZONE_COORDINATES.corridorA.returnY}
              x2={ZONE_COORDINATES.corridorA.startX}
              y2={ZONE_COORDINATES.corridorA.returnY}
              stroke="#1E293B"
              strokeWidth="8"
              strokeDasharray="4 4"
            />
            <line
              x1={ZONE_COORDINATES.corridorB.startX}
              y1={ZONE_COORDINATES.corridorB.y}
              x2={ZONE_COORDINATES.corridorB.endX}
              y2={ZONE_COORDINATES.corridorB.y}
              stroke="#1E293B"
              strokeWidth="8"
              strokeDasharray="4 4"
            />
            <line
              x1={ZONE_COORDINATES.corridorC.startX}
              y1={ZONE_COORDINATES.corridorC.y}
              x2={ZONE_COORDINATES.corridorC.endX}
              y2={ZONE_COORDINATES.corridorC.y}
              stroke="#1E293B"
              strokeWidth="8"
              strokeDasharray="4 4"
            />
            <line
              x1={ZONE_COORDINATES.corridorD.startX}
              y1={ZONE_COORDINATES.corridorD.y}
              x2={ZONE_COORDINATES.corridorD.endX}
              y2={ZONE_COORDINATES.corridorD.y}
              stroke="#1E293B"
              strokeWidth="8"
              strokeDasharray="4 4"
            />

            <text
              x={TOTAL_WIDTH / 2}
              y={MAP_LAYOUT.canvasHeight / 2}
              textAnchor="middle"
              dominantBaseline="middle"
              fill="#64748B"
              className="text-sm font-mono"
            >
              Awaiting simulation telemetry stream...
            </text>
          </svg>
        </div>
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
      className={`relative w-full h-full bg-[#0B1120] overflow-hidden ${className}`}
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
            <Zap
              className={`w-3.5 h-3.5 ${isHighSpeed ? 'text-cyan-400' : 'text-slate-500'}`}
            />
            <span>
              {isHighSpeed
                ? 'HIGH-SPEED AGGREGATION ACTIVE'
                : 'DISCRETE TOKENS (30Hz)'}
            </span>
          </div>
        </div>
      </div>

      {/* Full ViewBox Scroll Container */}
      <div
        data-testid="warehouse-map-scroll-container"
        className="w-full h-full overflow-auto pt-10"
      >
        {/* Main SVG Coordinate Canvas */}
        <svg
          viewBox={`0 0 ${TOTAL_WIDTH} ${MAP_LAYOUT.canvasHeight}`}
          width={TOTAL_WIDTH}
          height={MAP_LAYOUT.canvasHeight}
          className="block select-none shrink-0"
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
          <rect
            width={TOTAL_WIDTH}
            height={MAP_LAYOUT.canvasHeight}
            fill="#0B1120"
          />
          <rect
            width={TOTAL_WIDTH}
            height={MAP_LAYOUT.canvasHeight}
            fill="url(#warehouse-grid)"
          />

          {/* =================================================================== */}
          {/* Corridors (Conveyor Tracks & Moving Tokens)                         */}
          {/* =================================================================== */}

          {/* Corridor A Forward (High Bay -> Repacking, y: 200) */}
          <TransitCorridor
            key="CORRIDOR_A_FORWARD"
            corridor={corridorAForward}
            startX={ZONE_COORDINATES.corridorA.startX}
            startY={ZONE_COORDINATES.corridorA.forwardY}
            endX={ZONE_COORDINATES.corridorA.endX}
            endY={ZONE_COORDINATES.corridorA.forwardY}
            onSelectEntity={selectEntity}
            speedMultiplier={speedMultiplier}
          />

          {/* Corridor A Return (Repacking -> High Bay, y: 480) */}
          <TransitCorridor
            key="CORRIDOR_A_RETURN"
            corridor={corridorAReturn}
            startX={ZONE_COORDINATES.corridorA.endX}
            startY={ZONE_COORDINATES.corridorA.returnY}
            endX={ZONE_COORDINATES.corridorA.startX}
            endY={ZONE_COORDINATES.corridorA.returnY}
            onSelectEntity={selectEntity}
            speedMultiplier={speedMultiplier}
          />

          {/* Corridor B (Repacking -> SCP Reserve, y: 340) */}
          <TransitCorridor
            key="CORRIDOR_B"
            corridor={corridorB}
            startX={ZONE_COORDINATES.corridorB.startX}
            startY={ZONE_COORDINATES.corridorB.y}
            endX={ZONE_COORDINATES.corridorB.endX}
            endY={ZONE_COORDINATES.corridorB.y}
            onSelectEntity={selectEntity}
            speedMultiplier={speedMultiplier}
          />

          {/* Corridor C (SCP Reserve -> Picking, y: 340) */}
          <TransitCorridor
            key="CORRIDOR_C"
            corridor={corridorC}
            startX={ZONE_COORDINATES.corridorC.startX}
            startY={ZONE_COORDINATES.corridorC.y}
            endX={ZONE_COORDINATES.corridorC.endX}
            endY={ZONE_COORDINATES.corridorC.y}
            onSelectEntity={selectEntity}
            speedMultiplier={speedMultiplier}
          />

          {/* Corridor D (Picking -> Shipping Buffer, y: 340) */}
          <TransitCorridor
            key="CORRIDOR_D"
            corridor={corridorD}
            startX={ZONE_COORDINATES.corridorD.startX}
            startY={ZONE_COORDINATES.corridorD.y}
            endX={ZONE_COORDINATES.corridorD.endX}
            endY={ZONE_COORDINATES.corridorD.y}
            onSelectEntity={selectEntity}
            speedMultiplier={speedMultiplier}
          />

          {/* =================================================================== */}
          {/* Zones (HTML Cards Rendered via SVG ForeignObjects)                  */}
          {/* =================================================================== */}

          {/* Zone 1: High Bay Reserve */}
          <foreignObject
            data-testid="zone-container-ZONE_1_HIGH_BAY"
            x={ZONE_COORDINATES.zone1.x}
            y={ZONE_COORDINATES.zone1.y}
            width={ZONE_COORDINATES.zone1.width}
            height={ZONE_COORDINATES.zone1.height}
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

          {/* Zone 2: Repacking Stations */}
          <foreignObject
            data-testid="zone-container-ZONE_2_REPACKING"
            x={ZONE_COORDINATES.zone2.x}
            y={ZONE_COORDINATES.zone2.y}
            width={ZONE_COORDINATES.zone2.width}
            height={ZONE_COORDINATES.zone2.height}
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

          {/* Zone 3: SCP Reserve */}
          <foreignObject
            data-testid="zone-container-ZONE_3_SCP_RESERVE"
            x={ZONE_COORDINATES.zone3.x}
            y={ZONE_COORDINATES.zone3.y}
            width={ZONE_COORDINATES.zone3.width}
            height={ZONE_COORDINATES.zone3.height}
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

          {/* Zone 4: Picking Stations */}
          <foreignObject
            data-testid="zone-container-ZONE_4_PICKING"
            x={ZONE_COORDINATES.zone4.x}
            y={ZONE_COORDINATES.zone4.y}
            width={ZONE_COORDINATES.zone4.width}
            height={ZONE_COORDINATES.zone4.height}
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

          {/* Zone 5: Shipping Buffer */}
          <foreignObject
            data-testid="zone-container-ZONE_5_SHIPPING_BUFFER"
            x={ZONE_COORDINATES.zone5.x}
            y={ZONE_COORDINATES.zone5.y}
            width={ZONE_COORDINATES.zone5.width}
            height={ZONE_COORDINATES.zone5.height}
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
    </div>
  );
}

export default WarehouseMap;
