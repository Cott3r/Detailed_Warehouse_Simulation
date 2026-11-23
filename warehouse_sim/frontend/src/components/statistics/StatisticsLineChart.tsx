import React, { useId, useMemo, useState } from 'react';
import type {
  SimMode,
  TimelineEventMarker,
  TimelinePoint,
} from '../../types/warehouse';
import {
  buildAreaPath,
  buildPolylinePath,
  computeCountYDomain,
  computeStatisticsTimeDomain,
  findNearestPointIndex,
  formatTimelineTime,
} from '../../utils/statistics';

export interface StatisticsSeriesConfig {
  id: string;
  label: string;
  color: string;
  visible: boolean;
  areaFill?: boolean;
  dashed?: boolean;
  strokeWidth?: number;
  currentValue?: number;
  getValue: (point: TimelinePoint) => number;
}

export interface StatisticsLineChartProps {
  testId: string;
  title: string;
  subtitle?: string;
  unitLabel: string;
  series: TimelinePoint[];
  minSimTime: number;
  maxSimTime: number;
  activeTime: number;
  mode: SimMode;
  seriesConfigs: StatisticsSeriesConfig[];
  markers?: TimelineEventMarker[];
  onToggleSeries?: (id: string) => void;
  onScrubTime?: (simTime: number) => void;
  headerExtra?: React.ReactNode;
  emptyMessage?: string;
  heightPx?: number;
}

const SVG_WIDTH = 1000;
const SVG_HEIGHT = 200;
const PLOT_PAD_Y = 12;
const PLOT_HEIGHT = SVG_HEIGHT - PLOT_PAD_Y * 2;
const BASELINE_Y = PLOT_PAD_Y + PLOT_HEIGHT;

const MARKER_STYLE_META: Record<
  TimelineEventMarker['marker_type'],
  { borderClass: string; dotClass: string }
> = {
  CHECKPOINT: {
    borderClass: 'border-sky-400/70',
    dotClass: 'bg-sky-400',
  },
  PIO_WAVE: {
    borderClass: 'border-emerald-400/70',
    dotClass: 'bg-emerald-400',
  },
  CAPACITY_BOTTLENECK: {
    borderClass: 'border-rose-400/80',
    dotClass: 'bg-rose-400',
  },
};

function clamp01(value: number): number {
  if (!Number.isFinite(value)) {
    return 0;
  }
  return Math.max(0, Math.min(1, value));
}

function safeMetricValue(
  cfg: StatisticsSeriesConfig,
  point: TimelinePoint,
): number {
  const raw = cfg.getValue(point);
  return typeof raw === 'number' && Number.isFinite(raw) ? raw : 0;
}

function getTickTransform(pct: number): string {
  if (pct <= 2) return 'translateX(0%)';
  if (pct >= 98) return 'translateX(-100%)';
  return 'translateX(-50%)';
}

function formatMetricWithUnit(value: number, unitLabel: string): string {
  const safeVal = Number.isFinite(value) ? value : 0;
  const trimmedUnit = unitLabel.trim();
  return trimmedUnit.length > 0 ? `${safeVal} ${trimmedUnit}` : `${safeVal}`;
}

/**
 * Pure React + SVG multi-series time-series chart with crisp HTML integer
 * Y-axis and HH:MM:SS X-axis rails, interactive series legend toggles,
 * event/checkpoint markers, LIVE vs REPLAY time cursors, and pointer-driven
 * crosshair + floating tooltip inspection.
 */
export const StatisticsLineChart: React.FC<StatisticsLineChartProps> = ({
  testId,
  title,
  subtitle,
  unitLabel,
  series,
  minSimTime,
  maxSimTime,
  activeTime,
  mode,
  seriesConfigs,
  markers = [],
  onToggleSeries,
  onScrubTime,
  headerExtra,
  emptyMessage = 'No telemetry samples recorded yet for this state.',
  heightPx = 220,
}) => {
  const rawReactId = useId();
  const gradientPrefix = rawReactId.replace(/[^a-zA-Z0-9_-]/g, '');
  const [hoveredIndex, setHoveredIndex] = useState<number | null>(null);

  const visibleSeries = useMemo(
    () => seriesConfigs.filter((cfg) => cfg.visible),
    [seriesConfigs],
  );

  const timeDomain = useMemo(
    () =>
      computeStatisticsTimeDomain(series, minSimTime, maxSimTime, activeTime),
    [series, minSimTime, maxSimTime, activeTime],
  );

  const yDomain = useMemo(() => {
    const domainConfigs =
      visibleSeries.length > 0 ? visibleSeries : seriesConfigs.slice(0, 1);
    const values: number[] = [];
    for (const point of series) {
      for (const cfg of domainConfigs) {
        values.push(safeMetricValue(cfg, point));
      }
    }
    return computeCountYDomain(values);
  }, [series, visibleSeries, seriesConfigs]);

  const toPctX = (simTime: number): number => {
    const ratio = clamp01((simTime - timeDomain.minTime) / timeDomain.span);
    return ratio * 100;
  };

  const toSvgX = (simTime: number): number => {
    const ratio = clamp01((simTime - timeDomain.minTime) / timeDomain.span);
    return ratio * SVG_WIDTH;
  };

  const ySpan = Math.max(yDomain.max - yDomain.min, 1);

  const toSvgY = (value: number): number => {
    const safeV = Number.isFinite(value)
      ? Math.max(yDomain.min, value)
      : yDomain.min;
    const yNorm = clamp01((safeV - yDomain.min) / ySpan);
    return PLOT_PAD_Y + (1 - yNorm) * PLOT_HEIGHT;
  };

  const toPctY = (value: number): number => {
    return (toSvgY(value) / SVG_HEIGHT) * 100;
  };

  const seriesPaths = useMemo(() => {
    return visibleSeries.map((cfg) => {
      const coords = series.map((point) => ({
        x: toSvgX(point.sim_time),
        y: toSvgY(safeMetricValue(cfg, point)),
      }));
      return {
        cfg,
        linePath: buildPolylinePath(coords),
        areaPath: cfg.areaFill ? buildAreaPath(coords, BASELINE_Y) : '',
      };
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visibleSeries, series, timeDomain, yDomain]);

  const resolvedHoveredIndex =
    hoveredIndex !== null && hoveredIndex >= 0 && hoveredIndex < series.length
      ? hoveredIndex
      : null;
  const hoveredPoint =
    resolvedHoveredIndex !== null ? series[resolvedHoveredIndex] : null;

  const resolveNearestIndexFromClientX = (
    clientX: number,
    target: HTMLDivElement,
  ): number => {
    if (series.length === 0) {
      return -1;
    }
    const rect = target.getBoundingClientRect();
    const ratio =
      rect.width > 0 ? clamp01((clientX - rect.left) / rect.width) : 0;
    const targetTime = timeDomain.minTime + ratio * timeDomain.span;
    return findNearestPointIndex(series, targetTime);
  };

  const handlePlotMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    const idx = resolveNearestIndexFromClientX(e.clientX, e.currentTarget);
    setHoveredIndex(idx >= 0 ? idx : null);
  };

  const handlePlotMouseLeave = () => {
    setHoveredIndex(null);
  };

  const handlePlotClick = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!onScrubTime || series.length === 0) {
      return;
    }
    const idx = resolveNearestIndexFromClientX(e.clientX, e.currentTarget);
    if (idx >= 0 && idx < series.length) {
      onScrubTime(series[idx].sim_time);
    }
  };

  const compactLegendMode =
    seriesConfigs.length > 10 && Boolean(headerExtra);
  const legendConfigs = compactLegendMode ? visibleSeries : seriesConfigs;
  const hiddenLegendCount = compactLegendMode
    ? Math.max(0, seriesConfigs.length - visibleSeries.length)
    : 0;

  const activeCursorPct = toPctX(activeTime);
  const safeActiveTime = Number.isFinite(activeTime) ? activeTime : 0;
  const hoverPct = hoveredPoint ? toPctX(hoveredPoint.sim_time) : 0;

  return (
    <section
      data-testid={testId}
      className="rounded-lg border border-slate-800 bg-slate-900/75 shadow-sm overflow-hidden flex flex-col"
    >
      {/* Card Header */}
      <div className="flex flex-wrap items-start justify-between gap-3 px-4 py-3 border-b border-slate-800 bg-slate-950/60">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <h2 className="text-sm font-semibold text-slate-100 tracking-wide">
              {title}
            </h2>
            {unitLabel.trim().length > 0 && (
              <span className="px-1.5 py-0.5 rounded bg-slate-800/80 border border-slate-700/70 font-mono text-[10px] text-slate-300">
                {unitLabel}
              </span>
            )}
          </div>
          {subtitle && (
            <p className="text-xs text-slate-400 mt-0.5">{subtitle}</p>
          )}
        </div>

        <span
          data-testid={`${testId}-mode-badge`}
          className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded border font-mono text-[11px] font-semibold whitespace-nowrap ${
            mode === 'REPLAY'
              ? 'bg-violet-950/50 border-violet-500/50 text-violet-200'
              : 'bg-sky-950/50 border-sky-500/50 text-sky-200'
          }`}
        >
          <span
            className={`w-1.5 h-1.5 rounded-full ${
              mode === 'REPLAY' ? 'bg-violet-400' : 'bg-sky-400'
            }`}
          />
          <span>
            {mode === 'REPLAY' ? 'REPLAY' : 'LIVE'}{' '}
            {formatTimelineTime(safeActiveTime)}
          </span>
        </span>
      </div>

      {/* Optional External Filter / Slot */}
      {headerExtra && (
        <div className="px-4 py-2.5 border-b border-slate-800/80 bg-slate-950/35">
          {headerExtra}
        </div>
      )}

      {/* Interactive Series Legend Strip */}
      <div
        data-testid={`${testId}-legend`}
        className="px-4 py-2 border-b border-slate-800/70 bg-slate-950/30 flex flex-wrap items-center gap-1.5 max-h-24 overflow-y-auto"
      >
        {legendConfigs.length === 0 ? (
          <span className="text-[11px] text-slate-500 italic">
            All series hidden — enable Total or SKUs above to inspect trends.
          </span>
        ) : (
          legendConfigs.map((cfg) => (
            <button
              key={cfg.id}
              type="button"
              data-testid={`${testId}-legend-${cfg.id}`}
              aria-pressed={cfg.visible}
              onClick={() => onToggleSeries?.(cfg.id)}
              className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded border text-[11px] transition-colors ${
                cfg.visible
                  ? 'border-slate-700 bg-slate-800/90 text-slate-100 hover:border-slate-600'
                  : 'border-slate-800 bg-slate-950/60 text-slate-500 hover:text-slate-300'
              } ${onToggleSeries ? 'cursor-pointer' : 'cursor-default'}`}
            >
              <span
                className="w-2.5 h-2.5 rounded-sm shrink-0"
                style={{
                  backgroundColor: cfg.color,
                  opacity: cfg.visible ? 1 : 0.35,
                }}
              />
              <span className="font-medium truncate max-w-[160px]">
                {cfg.label}
              </span>
              {cfg.currentValue !== undefined &&
                Number.isFinite(cfg.currentValue) && (
                  <span className="font-mono tabular-nums text-[10px] text-slate-300">
                    {cfg.currentValue}
                  </span>
                )}
            </button>
          ))
        )}
        {hiddenLegendCount > 0 && (
          <span className="text-[10px] font-mono text-slate-500 ml-1">
            +{hiddenLegendCount} hidden
          </span>
        )}
      </div>

      {/* Chart Plot or Empty State */}
      <div className="p-4">
        {series.length === 0 ? (
          <div
            data-testid={`${testId}-empty`}
            style={{ height: `${heightPx}px` }}
            className="rounded border border-dashed border-slate-800 bg-slate-950/50 flex items-center justify-center px-4 text-center text-xs text-slate-400"
          >
            {emptyMessage}
          </div>
        ) : (
          <div className="flex flex-col">
            {/* Y-Axis Rail + Plot Surface */}
            <div className="flex items-stretch">
              {/* Left HTML Y-Axis Rail */}
              <div
                data-testid={`${testId}-y-axis`}
                style={{ height: `${heightPx}px` }}
                className="relative w-14 shrink-0 pr-2 select-none"
              >
                {[...yDomain.ticks].reverse().map((tick) => (
                  <span
                    key={tick}
                    style={{
                      top: `${toPctY(tick)}%`,
                      transform: 'translateY(-50%)',
                    }}
                    className="absolute right-2 tabular-nums font-mono text-[10px] text-slate-400 leading-none"
                  >
                    {tick}
                  </span>
                ))}
              </div>

              {/* Interactive Plot Surface */}
              <div
                data-testid={`${testId}-plot`}
                style={{ height: `${heightPx}px` }}
                onMouseMove={handlePlotMouseMove}
                onMouseLeave={handlePlotMouseLeave}
                onClick={handlePlotClick}
                className={`relative flex-1 min-w-0 rounded border border-slate-800/90 bg-slate-950/75 overflow-visible ${
                  onScrubTime ? 'cursor-crosshair' : 'cursor-default'
                }`}
              >
                {/* Horizontal HTML Gridlines aligned to Y ticks */}
                <div className="pointer-events-none absolute inset-0">
                  {yDomain.ticks.map((tick) => (
                    <div
                      key={`grid-y-${tick}`}
                      style={{ top: `${toPctY(tick)}%` }}
                      className="absolute left-0 right-0 border-t border-dashed border-slate-800/75"
                    />
                  ))}
                </div>

                {/* Pure SVG Geometry Layer */}
                <svg
                  viewBox={`0 0 ${SVG_WIDTH} ${SVG_HEIGHT}`}
                  preserveAspectRatio="none"
                  className="w-full h-full block"
                  data-testid={`${testId}-svg`}
                >
                  <defs>
                    {visibleSeries.map((cfg) =>
                      cfg.areaFill ? (
                        <linearGradient
                          key={`grad-${cfg.id}`}
                          id={`${gradientPrefix}-${cfg.id}-grad`}
                          x1="0"
                          y1="0"
                          x2="0"
                          y2="1"
                        >
                          <stop
                            offset="0%"
                            stopColor={cfg.color}
                            stopOpacity="0.30"
                          />
                          <stop
                            offset="100%"
                            stopColor={cfg.color}
                            stopOpacity="0.02"
                          />
                        </linearGradient>
                      ) : null,
                    )}
                  </defs>

                  {seriesPaths.map(({ cfg, areaPath }) =>
                    areaPath ? (
                      <path
                        key={`area-${cfg.id}`}
                        d={areaPath}
                        fill={`url(#${gradientPrefix}-${cfg.id}-grad)`}
                        data-testid={`${testId}-area-${cfg.id}`}
                      />
                    ) : null,
                  )}

                  {seriesPaths.map(({ cfg, linePath }) =>
                    linePath ? (
                      <path
                        key={`line-${cfg.id}`}
                        d={linePath}
                        fill="none"
                        stroke={cfg.color}
                        strokeWidth={cfg.strokeWidth ?? 2}
                        strokeDasharray={cfg.dashed ? '5 4' : undefined}
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        vectorEffect="non-scaling-stroke"
                        data-testid={`${testId}-line-${cfg.id}`}
                      />
                    ) : null,
                  )}
                </svg>

                {/* Event / Checkpoint Vertical Marker Overlays */}
                {markers.map((marker, idx) => {
                  const markerStyle =
                    MARKER_STYLE_META[marker.marker_type] ??
                    MARKER_STYLE_META.CHECKPOINT;
                  const markerPct = toPctX(marker.sim_time);
                  return (
                    <div
                      key={`${marker.marker_type}-${marker.sim_time}-${idx}`}
                      data-testid={`${testId}-marker-${marker.marker_type.toLowerCase()}-${idx}`}
                      title={marker.label}
                      style={{
                        left: `${markerPct}%`,
                        transform: 'translateX(-50%)',
                      }}
                      className="absolute top-0 bottom-0 w-2 flex flex-col items-center z-10"
                    >
                      <span
                        className={`w-1.5 h-1.5 rounded-full mt-1 shrink-0 ${markerStyle.dotClass}`}
                      />
                      <span
                        className={`flex-1 w-0 border-l border-dashed ${markerStyle.borderClass}`}
                      />
                    </div>
                  );
                })}

                {/* Single-Point (e.g. t = 0) Circular HTML Dot Markers */}
                {series.length === 1 &&
                  visibleSeries.map((cfg) => {
                    const pt = series[0];
                    const val = safeMetricValue(cfg, pt);
                    return (
                      <span
                        key={`single-${cfg.id}`}
                        data-testid={`${testId}-single-point-${cfg.id}`}
                        style={{
                          left: `${toPctX(pt.sim_time)}%`,
                          top: `${toPctY(val)}%`,
                          transform: 'translate(-50%, -50%)',
                          backgroundColor: cfg.color,
                        }}
                        className="pointer-events-none absolute w-2.5 h-2.5 rounded-full border border-slate-950 shadow-sm z-20"
                      />
                    );
                  })}

                {/* Active LIVE / REPLAY Time Cursor */}
                <div
                  data-testid={`${testId}-cursor`}
                  data-mode={mode}
                  style={{ left: `${activeCursorPct}%` }}
                  className={`pointer-events-none absolute top-0 bottom-0 z-20 ${
                    mode === 'REPLAY'
                      ? 'w-0 border-l-2 border-dashed border-violet-400/90'
                      : 'w-0.5 bg-sky-400/80 shadow-[0_0_8px_rgba(56,189,248,0.4)]'
                  }`}
                />

                {/* Pointer Hover Crosshair, Focus Dots & Floating Tooltip */}
                {hoveredPoint && (
                  <>
                    <div
                      data-testid={`${testId}-crosshair`}
                      style={{ left: `${hoverPct}%` }}
                      className="pointer-events-none absolute top-0 bottom-0 w-px bg-slate-300/70 z-20"
                    />

                    {visibleSeries.map((cfg) => {
                      const val = safeMetricValue(cfg, hoveredPoint);
                      return (
                        <span
                          key={`hover-dot-${cfg.id}`}
                          data-testid={`${testId}-hover-dot-${cfg.id}`}
                          style={{
                            left: `${hoverPct}%`,
                            top: `${toPctY(val)}%`,
                            transform: 'translate(-50%, -50%)',
                            backgroundColor: cfg.color,
                          }}
                          className="pointer-events-none absolute w-2.5 h-2.5 rounded-full border-2 border-slate-950 shadow z-30"
                        />
                      );
                    })}

                    <div
                      data-testid={`${testId}-tooltip`}
                      style={
                        hoverPct > 65
                          ? {
                              right: `calc(${Math.max(0, 100 - hoverPct)}% + 10px)`,
                              top: '8px',
                            }
                          : {
                              left: `calc(${hoverPct}% + 10px)`,
                              top: '8px',
                            }
                      }
                      className="pointer-events-none absolute z-30 min-w-[175px] max-w-[260px] rounded-md border border-slate-700 bg-slate-950/95 px-2.5 py-2 shadow-xl text-[11px]"
                    >
                      <div className="font-mono text-[10px] font-semibold text-sky-300 border-b border-slate-800 pb-1 mb-1.5">
                        {formatTimelineTime(hoveredPoint.sim_time)}
                      </div>
                      {visibleSeries.length === 0 ? (
                        <div className="text-[10px] text-slate-500">
                          No visible series
                        </div>
                      ) : (
                        <div className="flex flex-col gap-1 max-h-40 overflow-y-auto">
                          {visibleSeries.map((cfg) => {
                            const val = safeMetricValue(cfg, hoveredPoint);
                            return (
                              <div
                                key={`tt-${cfg.id}`}
                                className="flex items-center justify-between gap-3"
                              >
                                <span className="inline-flex items-center gap-1.5 text-slate-300 min-w-0">
                                  <span
                                    className="w-2 h-2 rounded-full shrink-0"
                                    style={{ backgroundColor: cfg.color }}
                                  />
                                  <span className="truncate">{cfg.label}</span>
                                </span>
                                <span className="font-mono tabular-nums font-semibold text-slate-100 whitespace-nowrap">
                                  {formatMetricWithUnit(val, unitLabel)}
                                </span>
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  </>
                )}
              </div>
            </div>

            {/* Bottom HTML X-Axis Rail */}
            <div className="flex items-stretch mt-1">
              <div className="w-14 shrink-0" />
              <div
                data-testid={`${testId}-x-axis`}
                className="relative flex-1 min-w-0 h-5 select-none"
              >
                {timeDomain.ticks.map((tick) => {
                  const tickPct = toPctX(tick);
                  return (
                    <div
                      key={`tick-x-${tick}`}
                      style={{
                        left: `${tickPct}%`,
                        transform: getTickTransform(tickPct),
                      }}
                      className="absolute top-0 flex flex-col items-center pointer-events-none"
                    >
                      <span className="w-px h-1 bg-slate-700" />
                      <span className="font-mono tabular-nums text-[10px] text-slate-400 whitespace-nowrap">
                        {formatTimelineTime(tick)}
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        )}
      </div>
    </section>
  );
};

export default StatisticsLineChart;
