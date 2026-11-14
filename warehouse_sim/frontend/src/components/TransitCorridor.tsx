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

  const midX = (startX + endX) / 2;
  const midY = (startY + endY) / 2;
  const corridorLabel = getCorridorLabel(corridor.corridor_id);
  const inTransitLUs = corridor.in_transit_lus || [];
  const activeCount = corridor.active_transit_count ?? inTransitLUs.length;

  return (
    <g
      data-testid={`corridor-${corridor.corridor_id}`}
      className={`transit-corridor select-none ${className}`}
    >
      {/* Background Conveyor Belt Track */}
      <line
        x1={startX}
        y1={startY}
        x2={endX}
        y2={endY}
        stroke="#1E293B"
        strokeWidth="28"
        strokeLinecap="round"
        className="opacity-90"
      />

      {/* Guide Rails */}
      <line
        x1={startX}
        y1={startY - 14}
        x2={endX}
        y2={endY - 14}
        stroke="#334155"
        strokeWidth="2"
      />
      <line
        x1={startX}
        y1={startY + 14}
        x2={endX}
        y2={endY + 14}
        stroke="#334155"
        strokeWidth="2"
      />

      {/* Center Track Line */}
      {isHighSpeed ? (
        <line
          data-testid="high-speed-conveyor-stream"
          x1={startX}
          y1={startY}
          x2={endX}
          y2={endY}
          stroke="#06B6D4"
          strokeWidth="6"
          strokeDasharray="8 8"
          className="animate-pulse"
        />
      ) : (
        <line
          data-testid="normal-conveyor-track"
          x1={startX}
          y1={startY}
          x2={endX}
          y2={endY}
          stroke="#475569"
          strokeWidth="2"
          strokeDasharray="6 6"
        />
      )}

      {/* Corridor Header / Label & Directional Chevrons */}
      <text
        x={midX}
        y={midY - 18}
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
            Flow: {corridor.flow_rate_lus_per_min.toFixed(0)} LUs/min | In Transit: {corridor.active_transit_count}
          </div>
        </foreignObject>
      ) : activeCount === 0 ? (
        /* Empty State Label */
        <text
          x={midX}
          y={midY + 4}
          textAnchor="middle"
          dominantBaseline="middle"
          data-testid="corridor-empty-state"
          className="text-[10px] font-mono fill-slate-500 italic select-none"
        >
          0 in transit
        </text>
      ) : (
        /* Normal Speed Individual In-Transit Tokens */
        inTransitLUs.map((lu: InTransitLU) => {
          const progress = Math.max(0, Math.min(1, lu.progress ?? 0));
          const currentX = startX + progress * (endX - startX);
          const currentY = startY + progress * (endY - startY);
          const isPallet = lu.loading_aid_type === 'PALLET';

          if (isPallet) {
            const width = 24;
            const height = 24;
            const isInhomogeneous = !lu.is_homogeneous;
            const isPartial = !lu.is_full_pallet;

            return (
              <foreignObject
                key={lu.lu_id}
                x={currentX - width / 2}
                y={currentY - height / 2}
                width={width}
                height={height}
                data-testid={`transit-pallet-wrapper-${lu.lu_id}`}
                data-x={currentX}
                data-y={currentY}
                data-progress={progress}
                className="overflow-visible"
                style={{
                  transition: 'transform 33ms linear',
                }}
              >
                <div
                  role="button"
                  tabIndex={0}
                  onClick={() => onSelectEntity?.(lu.lu_id, 'LU')}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      onSelectEntity?.(lu.lu_id, 'LU');
                    }
                  }}
                  data-testid={`pallet-token-${lu.lu_id}`}
                  data-x={currentX}
                  data-y={currentY}
                  data-progress={progress}
                  title={`In-Transit Pallet: ${lu.lu_barcode} (${lu.item_number}) - L:${lu.quantity_layers}`}
                  className={`w-6 h-6 rounded-sm bg-amber-950 flex items-center justify-center cursor-pointer shadow-md select-none transition-transform hover:scale-110 ${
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
                </div>
              </foreignObject>
            );
          }

          // Tray Token
          const width = 14;
          const height = 10;
          const dotColor = getSkuDotColor(lu.item_number);

          return (
            <foreignObject
              key={lu.lu_id}
              x={currentX - width / 2}
              y={currentY - height / 2}
              width={width}
              height={height}
              data-testid={`transit-tray-wrapper-${lu.lu_id}`}
              data-x={currentX}
              data-y={currentY}
              data-progress={progress}
              className="overflow-visible"
              style={{
                transition: 'transform 33ms linear',
              }}
            >
              <div
                role="button"
                tabIndex={0}
                onClick={() => onSelectEntity?.(lu.lu_id, 'LU')}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    onSelectEntity?.(lu.lu_id, 'LU');
                  }
                }}
                data-testid={`tray-token-${lu.lu_id}`}
                data-x={currentX}
                data-y={currentY}
                data-progress={progress}
                title={`In-Transit Tray: ${lu.lu_barcode} (${lu.item_number})`}
                className="w-3.5 h-2.5 rounded-xs bg-emerald-950/90 border border-emerald-400 flex items-center justify-center cursor-pointer shadow-sm select-none transition-transform hover:scale-110"
              >
                <span
                  data-testid={`tray-sku-dot-${lu.lu_id}`}
                  className="w-1.5 h-1.5 rounded-full"
                  style={{ backgroundColor: dotColor }}
                />
              </div>
            </foreignObject>
          );
        })
      )}
    </g>
  );
}

export default TransitCorridor;
