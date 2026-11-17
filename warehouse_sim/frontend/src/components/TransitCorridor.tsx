import {
  CorridorTelemetry,
  EntityType,
  InTransitLU,
} from '../types/warehouse';
import { getSkuDotColor } from './ZoneCard';

export interface TransitCorridorProps {
  corridor: CorridorTelemetry;
  startX: number;
  startY: number;
  endX: number;
  endY: number;
  onSelectEntity?: (id: string, type: EntityType) => void;
  speedMultiplier: number;
  className?: string;
}

const MAX_MULTI_LANE_SPAN_PX = 480;
const DEFAULT_MULTI_LANE_PITCH_PX = 26;
const SINGLE_LANE_TRACK_WIDTH_PX = 28;

/**
 * Resolve an in-transit LU's 0-indexed corridor lane, clamping out-of-range
 * indices and falling back deterministically across lanes when lane_index is absent.
 */
function resolveLaneIndex(
  laneIndex: number | null | undefined,
  fallbackIndex: number,
  laneCount: number
): number {
  if (laneIndex !== null && laneIndex !== undefined && Number.isFinite(laneIndex)) {
    return Math.max(0, Math.min(laneCount - 1, Math.trunc(laneIndex)));
  }
  return fallbackIndex % laneCount;
}

export function getCorridorLabel(corridorId: string): string {
  switch (corridorId) {
    case 'CORRIDOR_A_FORWARD':
      return 'Corridor A (Forward)';
    case 'CORRIDOR_A_RETURN':
      return 'Corridor A (Return)';
    case 'CORRIDOR_B':
      return 'Corridor B (Repack → Reserve)';
    case 'CORRIDOR_C':
      return 'Corridor C (Reserve → Pick)';
    case 'CORRIDOR_D':
      return 'Corridor D (Pick → Ship)';
    default:
      return corridorId;
  }
}

interface TransitTokenProps {
  lu: InTransitLU;
  resolvedLane: number;
  currentX: number;
  currentY: number;
  progress: number;
  onSelectEntity?: (id: string, type: EntityType) => void;
}

/**
 * Render an interactive Pallet or Tray token positioned at its interpolated
 * corridor coordinates and assigned lane.
 */
function TransitLUToken({
  lu,
  resolvedLane,
  currentX,
  currentY,
  progress,
  onSelectEntity,
}: TransitTokenProps) {
  const isPallet = lu.loading_aid_type === 'PALLET';
  const width = isPallet ? 24 : 14;
  const height = isPallet ? 24 : 10;
  const wrapperTestId = isPallet
    ? `transit-pallet-wrapper-${lu.lu_id}`
    : `transit-tray-wrapper-${lu.lu_id}`;
  const tokenTestId = isPallet
    ? `pallet-token-${lu.lu_id}`
    : `tray-token-${lu.lu_id}`;
  const rawLaneAttr = lu.lane_index ?? '';

  const handleSelect = () => onSelectEntity?.(lu.lu_id, 'LU');
  const handleKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key === 'Enter' || e.key === ' ') {
      handleSelect();
    }
  };

  const tokenClassName = isPallet
    ? `w-6 h-6 rounded-sm bg-amber-950 flex items-center justify-center cursor-pointer shadow-md select-none transition-transform hover:scale-110 ${
        !lu.is_homogeneous
          ? 'border-2 border-dashed border-cyan-400'
          : 'border-2 border-amber-600'
      }`
    : 'w-3.5 h-2.5 rounded-xs bg-emerald-950/90 border border-emerald-400 flex items-center justify-center cursor-pointer shadow-sm select-none transition-transform hover:scale-110';

  const tokenTitle = isPallet
    ? `In-Transit Pallet: ${lu.lu_barcode} (${lu.item_number}) - L:${lu.quantity_layers}`
    : `In-Transit Tray: ${lu.lu_barcode} (${lu.item_number})`;

  return (
    <foreignObject
      x={currentX - width / 2}
      y={currentY - height / 2}
      width={width}
      height={height}
      data-testid={wrapperTestId}
      data-x={currentX}
      data-y={currentY}
      data-progress={progress}
      data-lane-index={rawLaneAttr}
      data-resolved-lane={resolvedLane}
      className="overflow-visible"
      style={{
        transition: 'transform 33ms linear',
      }}
    >
      <div
        role="button"
        tabIndex={0}
        onClick={handleSelect}
        onKeyDown={handleKeyDown}
        data-testid={tokenTestId}
        data-x={currentX}
        data-y={currentY}
        data-progress={progress}
        data-lane-index={rawLaneAttr}
        data-resolved-lane={resolvedLane}
        title={tokenTitle}
        className={tokenClassName}
      >
        {isPallet ? (
          !lu.is_full_pallet ? (
            <span className="text-[9px] font-bold text-amber-300 leading-none">
              L:{lu.quantity_layers}
            </span>
          ) : (
            <span className="text-[9px] font-bold text-amber-400 leading-none">
              P
            </span>
          )
        ) : (
          <span
            data-testid={`tray-sku-dot-${lu.lu_id}`}
            className="w-1.5 h-1.5 rounded-full"
            style={{ backgroundColor: getSkuDotColor(lu.item_number) }}
          />
        )}
      </div>
    </foreignObject>
  );
}

/**
 * SVG transport corridor supporting single-lane and adaptive parallel multi-lane
 * tracks, lane-indexed LU positioning, high-speed stream aggregation, and queue badges.
 */
export function TransitCorridor({
  corridor,
  startX,
  startY,
  endX,
  endY,
  onSelectEntity,
  speedMultiplier,
  className = '',
}: TransitCorridorProps) {
  const isHighSpeed =
    speedMultiplier >= 1000 || Boolean(corridor.high_speed_aggregated_mode);

  const laneCount = Math.max(1, Math.floor(corridor.lane_count ?? 1));
  const isMultiLane = laneCount > 1;
  // Cap total vertical spread at 480px so large lane counts stay inside the 700px map bounds.
  const pitch = isMultiLane
    ? Math.min(
        DEFAULT_MULTI_LANE_PITCH_PX,
        MAX_MULTI_LANE_SPAN_PX / Math.max(1, laneCount - 1)
      )
    : 0;
  const trackWidth = isMultiLane
    ? Math.min(18, Math.max(8, pitch - 4))
    : SINGLE_LANE_TRACK_WIDTH_PX;
  const railOffset = trackWidth / 2;

  const laneCenterY = (laneIdx: number, baseY: number): number =>
    isMultiLane ? baseY + (laneIdx - (laneCount - 1) / 2) * pitch : baseY;

  const midX = (startX + endX) / 2;
  const midY = (startY + endY) / 2;
  const topEdgeY = laneCenterY(0, midY) - railOffset;
  const bottomEdgeY = laneCenterY(laneCount - 1, midY) + railOffset;

  const corridorLabel = getCorridorLabel(corridor.corridor_id);
  const inTransitLUs = corridor.in_transit_lus || [];
  const activeCount = corridor.active_transit_count ?? inTransitLUs.length;
  const queuedCount = corridor.queued_count ?? 0;
  const isSaturated = activeCount >= laneCount;
  const laneIndices = Array.from({ length: laneCount }, (_, idx) => idx);

  return (
    <g
      data-testid={`corridor-${corridor.corridor_id}`}
      data-lane-count={laneCount}
      className={`transit-corridor select-none ${className}`}
    >
      {/* Background Conveyor Belt Tracks & Guide Rails */}
      {laneIndices.map((laneIdx) => {
        const laneStartY = laneCenterY(laneIdx, startY);
        const laneEndY = laneCenterY(laneIdx, endY);
        return (
          <g key={`lane-bed-${laneIdx}`}>
            <line
              x1={startX}
              y1={laneStartY}
              x2={endX}
              y2={laneEndY}
              stroke="#1E293B"
              strokeWidth={trackWidth}
              strokeLinecap="round"
              className="opacity-90"
            />
            <line
              x1={startX}
              y1={laneStartY - railOffset}
              x2={endX}
              y2={laneEndY - railOffset}
              stroke="#334155"
              strokeWidth={isMultiLane ? 1.5 : 2}
            />
            <line
              x1={startX}
              y1={laneStartY + railOffset}
              x2={endX}
              y2={laneEndY + railOffset}
              stroke="#334155"
              strokeWidth={isMultiLane ? 1.5 : 2}
            />
          </g>
        );
      })}

      {/* Center Track Lines (single wrapper preserves unique testid across multi-lane tracks) */}
      <g
        data-testid={
          isHighSpeed ? 'high-speed-conveyor-stream' : 'normal-conveyor-track'
        }
      >
        {laneIndices.map((laneIdx) => {
          const laneStartY = laneCenterY(laneIdx, startY);
          const laneEndY = laneCenterY(laneIdx, endY);
          return isHighSpeed ? (
            <line
              key={`lane-track-${laneIdx}`}
              data-testid={`corridor-lane-track-${laneIdx}`}
              data-lane-index={laneIdx}
              x1={startX}
              y1={laneStartY}
              x2={endX}
              y2={laneEndY}
              stroke="#06B6D4"
              strokeWidth={
                isMultiLane ? Math.max(2, Math.min(4, trackWidth * 0.3)) : 6
              }
              strokeDasharray="8 8"
              className="animate-pulse"
            />
          ) : (
            <line
              key={`lane-track-${laneIdx}`}
              data-testid={`corridor-lane-track-${laneIdx}`}
              data-lane-index={laneIdx}
              x1={startX}
              y1={laneStartY}
              x2={endX}
              y2={laneEndY}
              stroke="#475569"
              strokeWidth={isMultiLane ? 1.5 : 2}
              strokeDasharray="6 6"
            />
          );
        })}
      </g>

      {/* Multi-Lane Capacity Tag */}
      {isMultiLane && (
        <text
          x={midX}
          y={topEdgeY - 16}
          textAnchor="middle"
          data-testid="corridor-lane-badge"
          className="text-[9px] font-mono fill-cyan-400/90 font-semibold select-none"
        >
          {laneCount} lanes
        </text>
      )}

      {/* Corridor Header / Label & Directional Chevrons */}
      <text
        x={midX}
        y={topEdgeY - 4}
        textAnchor="middle"
        data-testid="corridor-label"
        className="text-[10px] font-mono fill-slate-400 font-semibold select-none"
      >
        {corridorLabel} ›››
      </text>

      {/* High-Speed Aggregation Mode: Flow Rate Badge Pill */}
      {isHighSpeed ? (
        <foreignObject
          x={midX - 110}
          y={midY - 14}
          width={220}
          height={28}
          className="overflow-visible"
        >
          <div
            data-testid="high-speed-flow-pill"
            className="flex items-center justify-center px-2.5 py-1 rounded-full bg-cyan-950/90 border border-cyan-400 text-cyan-300 text-[10px] font-mono font-bold shadow-lg shadow-cyan-950/50 whitespace-nowrap animate-pulse"
          >
            Flow: {(corridor.flow_rate_lus_per_min ?? 0).toFixed(0)} LUs/min | In Transit: {activeCount}
          </div>
        </foreignObject>
      ) : activeCount === 0 ? (
        /* Empty State Label */
        <g>
          {isMultiLane && (
            <rect
              x={midX - 45}
              y={midY - 6}
              width={90}
              height={20}
              rx={10}
              fill="#0F172A"
              fillOpacity={0.92}
              stroke="#334155"
              strokeWidth={1}
            />
          )}
          <text
            x={midX}
            y={midY + 4}
            textAnchor="middle"
            dominantBaseline="middle"
            data-testid="corridor-empty-state"
            className={`text-[10px] font-mono italic select-none ${
              isMultiLane ? 'fill-slate-400' : 'fill-slate-500'
            }`}
          >
            0 in transit
          </text>
        </g>
      ) : (
        /* Normal Speed Individual In-Transit Tokens */
        inTransitLUs.map((lu: InTransitLU, idx: number) => {
          const progress = Math.max(0, Math.min(1, lu.progress ?? 0));
          const resolvedLane = resolveLaneIndex(lu.lane_index, idx, laneCount);
          const laneStartY = laneCenterY(resolvedLane, startY);
          const laneEndY = laneCenterY(resolvedLane, endY);
          const currentX = startX + progress * (endX - startX);
          const currentY = laneStartY + progress * (laneEndY - laneStartY);

          return (
            <TransitLUToken
              key={lu.lu_id}
              lu={lu}
              resolvedLane={resolvedLane}
              currentX={currentX}
              currentY={currentY}
              progress={progress}
              onSelectEntity={onSelectEntity}
            />
          );
        })
      )}

      {/* Queued LU Indicator Badge */}
      {queuedCount > 0 && (
        <foreignObject
          x={midX - 65}
          y={bottomEdgeY + 6}
          width={130}
          height={22}
          className="overflow-visible"
        >
          <div className="w-full h-full flex items-center justify-center">
            <div
              data-testid="corridor-queue-badge"
              data-queued-count={queuedCount}
              title={`Queued LUs waiting for free corridor lane: ${queuedCount}`}
              className={`inline-flex items-center justify-center px-2 py-0.5 rounded-full border text-[10px] font-mono font-semibold whitespace-nowrap shadow-md ${
                isSaturated
                  ? 'bg-rose-950/90 border-rose-500 text-rose-300 animate-pulse'
                  : 'bg-amber-950/90 border-amber-500/80 text-amber-300'
              }`}
            >
              Queued: {queuedCount}
            </div>
          </div>
        </foreignObject>
      )}
    </g>
  );
}

export default TransitCorridor;
