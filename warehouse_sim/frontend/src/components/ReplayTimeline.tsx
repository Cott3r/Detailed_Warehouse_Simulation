import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Play,
  Pause,
  RotateCw,
  Clock,
  Radio,
  RotateCcw,
  Check,
  X,
} from 'lucide-react';
import { useSimStore } from '../store/useSimStore';
import type { TimelineEventMarker } from '../types/warehouse';

const REPLAY_SPEEDS = [0.5, 1, 5, 10, 100] as const;

export function formatSimTime(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const hrs = Math.floor(s / 3600);
  const mins = Math.floor((s % 3600) / 60);
  const secs = s % 60;
  return `${hrs.toString().padStart(2, '0')}:${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
}

export const ReplayTimeline: React.FC = () => {
  const {
    mode,
    snapshot,
    replaySimTime,
    timelineData,
    isReplayPlaying,
    replaySpeed,
    setMode,
    scrubToTime,
    rewindToTime,
    fetchTimeline,
    setReplaySpeed,
    setReplayPlaying,
  } = useSimStore();

  const [isConfirmingRewind, setIsConfirmingRewind] = useState(false);
  const hasFetchedTimeline = useRef(false);

  // Lifecycle: fetch timeline data on mount if null
  useEffect(() => {
    if (timelineData === null && !hasFetchedTimeline.current) {
      hasFetchedTimeline.current = true;
      void fetchTimeline();
    }
  }, [timelineData, fetchTimeline]);

  // Derived time boundaries
  const minSimTime = timelineData?.min_sim_time ?? 0;
  const rawMaxSimTime = Math.max(
    timelineData?.max_sim_time ?? 0,
    snapshot?.sim_time ?? 0
  );
  const maxSimTime = Math.max(rawMaxSimTime, minSimTime + 1);
  const timeSpan = Math.max(maxSimTime - minSimTime, 1);

  const currentScrubTime =
    mode === 'REPLAY' && replaySimTime !== null
      ? replaySimTime
      : (snapshot?.sim_time ?? 0);

  // Historical Playback Loop Refs to avoid resetting interval on tick
  const replaySimTimeRef = useRef(replaySimTime);
  replaySimTimeRef.current = replaySimTime;
  const snapshotSimTimeRef = useRef(snapshot?.sim_time);
  snapshotSimTimeRef.current = snapshot?.sim_time;
  const maxSimTimeRef = useRef(maxSimTime);
  maxSimTimeRef.current = maxSimTime;
  const replaySpeedRef = useRef(replaySpeed);
  replaySpeedRef.current = replaySpeed;

  useEffect(() => {
    if (!isReplayPlaying || mode !== 'REPLAY') return;

    const intervalMs = 100;
    const timer = setInterval(() => {
      const current =
        replaySimTimeRef.current ?? snapshotSimTimeRef.current ?? 0;
      const step = replaySpeedRef.current * (intervalMs / 1000);
      const nextTime = current + step;
      const max = maxSimTimeRef.current;

      if (nextTime >= max) {
        setReplayPlaying(false);
        void scrubToTime(max);
      } else {
        void scrubToTime(nextTime);
      }
    }, intervalMs);

    return () => clearInterval(timer);
  }, [isReplayPlaying, mode, scrubToTime, setReplayPlaying]);

  // Memoized SVG curve and marker paths
  const {
    utilPath,
    utilAreaPath,
    hosPath,
    yTarget,
    markerCoords,
  } = useMemo(() => {
    const series = timelineData?.series ?? [];
    const markers = timelineData?.markers ?? [];
    const targetHos = timelineData?.target_hours_of_supply ?? 2.0;

    const paddingTop = 12;
    const paddingBottom = 12;
    const height = 100;
    const plotH = height - paddingTop - paddingBottom;
    const width = 1000;

    const maxHos = Math.max(
      targetHos * 1.5,
      ...series.map((s) => s.hours_of_supply || 0),
      1.0
    );

    const toX = (t: number) => {
      if (timeSpan <= 0) return 0;
      const ratio = (t - minSimTime) / timeSpan;
      return Math.max(0, Math.min(width, ratio * width));
    };

    const toYUtil = (pct: number) => {
      const clamped = Math.max(0, Math.min(100, pct));
      return paddingTop + (1 - clamped / 100) * plotH;
    };

    const toYHos = (hos: number) => {
      const clamped = Math.max(0, Math.min(maxHos, hos));
      return paddingTop + (1 - clamped / maxHos) * plotH;
    };

    let utilP = '';
    let utilAreaP = '';
    let hosP = '';

    if (series.length > 0) {
      const firstX = toX(series[0].sim_time);
      const firstYUtil = toYUtil(series[0].scp_reserve_utilization_pct);
      const firstYHos = toYHos(series[0].hours_of_supply);

      utilP = `M ${firstX.toFixed(1)} ${firstYUtil.toFixed(1)}`;
      hosP = `M ${firstX.toFixed(1)} ${firstYHos.toFixed(1)}`;

      for (let i = 1; i < series.length; i++) {
        const x = toX(series[i].sim_time);
        const yu = toYUtil(series[i].scp_reserve_utilization_pct);
        const yh = toYHos(series[i].hours_of_supply);
        utilP += ` L ${x.toFixed(1)} ${yu.toFixed(1)}`;
        hosP += ` L ${x.toFixed(1)} ${yh.toFixed(1)}`;
      }

      const lastX = toX(series[series.length - 1].sim_time);
      const bottomY = height - paddingBottom;
      utilAreaP = `${utilP} L ${lastX.toFixed(1)} ${bottomY} L ${firstX.toFixed(1)} ${bottomY} Z`;
    }

    const targetY = toYHos(targetHos);

    const mCoords = markers.map((m: TimelineEventMarker, idx: number) => {
      let color = '#38bdf8'; // Sky for CHECKPOINT
      if (m.marker_type === 'CAPACITY_BOTTLENECK') {
        color = '#fb7185'; // Rose
      } else if (m.marker_type === 'PIO_WAVE') {
        color = '#34d399'; // Emerald
      }
      return {
        marker: m,
        idx,
        x: toX(m.sim_time),
        color,
      };
    });

    return {
      utilPath: utilP,
      utilAreaPath: utilAreaP,
      hosPath: hosP,
      yTarget: targetY,
      markerCoords: mCoords,
    };
  }, [timelineData, minSimTime, timeSpan]);

  const playheadX = useMemo(() => {
    if (timeSpan <= 0) return 0;
    const ratio = (currentScrubTime - minSimTime) / timeSpan;
    return Math.max(0, Math.min(1000, ratio * 1000));
  }, [currentScrubTime, minSimTime, timeSpan]);

  const handleSvgClick = (e: React.MouseEvent<SVGSVGElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const clickX = e.clientX - rect.left;
    const ratio = Math.max(0, Math.min(1, clickX / rect.width));
    const targetTime = minSimTime + ratio * timeSpan;
    void scrubToTime(targetTime);
  };

  const handleConfirmRewind = async () => {
    setIsConfirmingRewind(false);
    await rewindToTime(currentScrubTime);
  };

  return (
    <div
      className="flex flex-col w-full bg-slate-900 text-slate-200 select-none border-t border-slate-800"
      data-testid="replay-timeline"
    >
      {/* 1. Top Control Bar */}
      <div className="flex items-center justify-between px-4 py-2 border-b border-slate-800/80 bg-slate-950/70 text-xs">
        {/* Left: Mode Status Indicator */}
        <div className="flex items-center gap-3">
          {mode === 'LIVE' ? (
            <div
              className="flex items-center gap-2"
              data-testid="mode-live-indicator"
            >
              <span className="relative flex h-2.5 w-2.5">
                <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
                <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-emerald-500" />
              </span>
              <span className="font-semibold text-emerald-400 tracking-wider">
                LIVE STREAM
              </span>
            </div>
          ) : (
            <div
              className="flex items-center gap-3"
              data-testid="mode-replay-indicator"
            >
              <div className="flex items-center gap-2">
                <span className="inline-flex rounded-full h-2.5 w-2.5 bg-amber-500 animate-pulse" />
                <span className="font-semibold text-amber-400 tracking-wider">
                  HISTORICAL REPLAY
                </span>
              </div>
              <button
                type="button"
                onClick={() => void setMode('LIVE')}
                data-testid="return-to-live-btn"
                className="flex items-center gap-1 px-2.5 py-1 bg-emerald-600/20 hover:bg-emerald-600/30 text-emerald-300 border border-emerald-500/40 rounded font-medium transition cursor-pointer"
              >
                <Radio className="w-3 h-3 text-emerald-400" />
                Return to LIVE
              </button>
            </div>
          )}
        </div>

        {/* Center: Playback Controls & Timestamp */}
        <div className="flex items-center gap-3">
          {/* Replay Play / Pause Toggle */}
          <button
            type="button"
            onClick={() => setReplayPlaying(!isReplayPlaying)}
            data-testid="replay-play-pause-btn"
            aria-label={isReplayPlaying ? 'Pause Replay' : 'Play Replay'}
            title={isReplayPlaying ? 'Pause Replay' : 'Play Replay'}
            className="p-1.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition cursor-pointer"
          >
            {isReplayPlaying ? (
              <Pause className="w-3.5 h-3.5 text-amber-400 fill-amber-400" />
            ) : (
              <Play className="w-3.5 h-3.5 text-slate-200 fill-slate-200" />
            )}
          </button>

          {/* Speed Multiplier Pills */}
          <div
            className="flex items-center gap-1 bg-slate-900 p-0.5 rounded border border-slate-800"
            role="group"
            aria-label="Replay Speed Multipliers"
          >
            {REPLAY_SPEEDS.map((spd) => {
              const isActive = replaySpeed === spd;
              return (
                <button
                  type="button"
                  key={spd}
                  onClick={() => setReplaySpeed(spd)}
                  data-testid={`replay-speed-${spd}x`}
                  className={`px-2 py-0.5 rounded font-mono text-[11px] transition cursor-pointer ${
                    isActive
                      ? 'bg-amber-500/25 border border-amber-500/50 text-amber-300 font-bold'
                      : 'bg-transparent hover:bg-slate-800 border border-transparent text-slate-400 hover:text-slate-200'
                  }`}
                >
                  {spd}x
                </button>
              );
            })}
          </div>

          {/* Clock Display */}
          <div
            data-testid="timeline-clock"
            className="flex items-center gap-1.5 font-mono text-xs px-2.5 py-1 bg-slate-950/80 rounded border border-slate-800"
          >
            <Clock className="w-3.5 h-3.5 text-slate-400" />
            <span
              data-testid="current-sim-time-text"
              className="text-amber-400 font-semibold"
            >
              {formatSimTime(currentScrubTime)}
            </span>
            <span className="text-slate-500">/</span>
            <span
              data-testid="max-sim-time-text"
              className="text-slate-400"
            >
              {formatSimTime(maxSimTime)}
            </span>
          </div>
        </div>

        {/* Right: Rewind Action & Timeline Refresh */}
        <div className="flex items-center gap-2">
          {mode === 'REPLAY' && (
            <>
              {!isConfirmingRewind ? (
                <button
                  type="button"
                  onClick={() => setIsConfirmingRewind(true)}
                  data-testid="rewind-here-btn"
                  className="flex items-center gap-1 px-2.5 py-1 bg-rose-600/20 hover:bg-rose-600/30 text-rose-300 border border-rose-500/40 rounded font-medium transition cursor-pointer"
                >
                  <RotateCcw className="w-3 h-3 text-rose-400" />
                  Rewind Here
                </button>
              ) : (
                <div
                  className="flex items-center gap-1.5 px-2 py-0.5 bg-rose-950/40 border border-rose-800/60 rounded"
                  data-testid="rewind-confirmation-panel"
                >
                  <span className="text-rose-300 text-[11px] font-mono">
                    Rollback to {formatSimTime(currentScrubTime)}?
                  </span>
                  <button
                    type="button"
                    onClick={() => void handleConfirmRewind()}
                    data-testid="confirm-rewind-btn"
                    className="flex items-center gap-1 px-2 py-0.5 bg-rose-600 hover:bg-rose-500 text-white text-[11px] rounded font-medium transition cursor-pointer"
                  >
                    <Check className="w-3 h-3" />
                    Confirm Rewind
                  </button>
                  <button
                    type="button"
                    onClick={() => setIsConfirmingRewind(false)}
                    data-testid="cancel-rewind-btn"
                    className="p-1 hover:bg-slate-800 text-slate-400 hover:text-slate-200 rounded transition cursor-pointer"
                    aria-label="Cancel rewind"
                  >
                    <X className="w-3 h-3" />
                  </button>
                </div>
              )}
            </>
          )}

          <button
            type="button"
            onClick={() => void fetchTimeline()}
            data-testid="refresh-timeline-btn"
            aria-label="Refresh Timeline"
            title="Refresh Timeline"
            className="p-1.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-400 hover:text-slate-200 border border-slate-700 transition cursor-pointer"
          >
            <RotateCw className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* 2. Sparkline Area & Legend */}
      <div className="relative px-4 pt-2">
        {/* Metric Legend & Marker Summary */}
        <div className="flex items-center justify-between text-[11px] font-mono text-slate-400 mb-1">
          <div className="flex items-center gap-3">
            <span className="flex items-center gap-1.5">
              <span className="inline-block w-2.5 h-0.5 bg-sky-400 rounded-full" />
              <span className="text-sky-300">SCP Reserve Util %</span>
            </span>
            <span className="flex items-center gap-1.5">
              <span className="inline-block w-2.5 h-0.5 bg-emerald-400 rounded-full" />
              <span className="text-emerald-300">Hours of Supply</span>
            </span>
            <span className="flex items-center gap-1.5 opacity-70">
              <span className="inline-block w-3 border-t border-dashed border-emerald-400" />
              <span>
                Target HoS: {timelineData?.target_hours_of_supply ?? 2.0}h
              </span>
            </span>
          </div>

          <div className="flex items-center gap-3 text-[10px] text-slate-500">
            <span className="flex items-center gap-1">
              <span className="w-2 h-2 rounded-full bg-sky-400" />
              <span>Checkpoint</span>
            </span>
            <span className="flex items-center gap-1">
              <span className="w-2 h-2 rounded-full bg-rose-400" />
              <span>Bottleneck</span>
            </span>
            <span className="flex items-center gap-1">
              <span className="w-2 h-2 rounded-full bg-emerald-400" />
              <span>PIO Wave</span>
            </span>
          </div>
        </div>

        {/* Responsive Dual-Metric SVG Sparkline */}
        <div className="relative w-full h-16">
          <svg
            className="w-full h-16 bg-slate-950/70 rounded border border-slate-800/90 cursor-crosshair overflow-visible"
            viewBox="0 0 1000 100"
            preserveAspectRatio="none"
            onClick={handleSvgClick}
            data-testid="timeline-sparkline-svg"
          >
            <defs>
              <linearGradient
                id="replay-util-gradient"
                x1="0"
                y1="0"
                x2="0"
                y2="1"
              >
                <stop offset="0%" stopColor="#38bdf8" stopOpacity="0.35" />
                <stop offset="100%" stopColor="#818cf8" stopOpacity="0.02" />
              </linearGradient>
            </defs>

            {/* Target Hours of Supply Reference Line */}
            <line
              x1="0"
              y1={yTarget}
              x2="1000"
              y2={yTarget}
              stroke="#34d399"
              strokeDasharray="4 4"
              strokeWidth="1.2"
              opacity="0.6"
              data-testid="target-hos-line"
            />

            {/* SCP Reserve Utilization Area & Stroke */}
            {utilAreaPath && (
              <path
                d={utilAreaPath}
                fill="url(#replay-util-gradient)"
                data-testid="utilization-area"
              />
            )}
            {utilPath && (
              <path
                d={utilPath}
                fill="none"
                stroke="#38bdf8"
                strokeWidth="1.5"
                strokeLinecap="round"
                strokeLinejoin="round"
                data-testid="utilization-curve"
              />
            )}

            {/* Hours of Supply Stroke */}
            {hosPath && (
              <path
                d={hosPath}
                fill="none"
                stroke="#10b981"
                strokeWidth="1.5"
                strokeLinecap="round"
                strokeLinejoin="round"
                data-testid="hos-curve"
              />
            )}

            {/* Event Markers */}
            {markerCoords.map(({ marker, idx, x, color }) => (
              <g
                key={`${marker.marker_type}-${marker.sim_time}-${idx}`}
                onClick={(e) => {
                  e.stopPropagation();
                  void scrubToTime(marker.sim_time);
                }}
                data-testid={`marker-${marker.marker_type.toLowerCase()}-${idx}`}
                className="cursor-pointer group"
              >
                <title>{`${marker.marker_type}: ${marker.label} (${formatSimTime(marker.sim_time)})`}</title>
                <line
                  x1={x}
                  y1="0"
                  x2={x}
                  y2="100"
                  stroke={color}
                  strokeWidth="1.5"
                  strokeDasharray="3 3"
                  className="opacity-70 group-hover:opacity-100 transition-opacity"
                />
                <circle
                  cx={x}
                  cy="12"
                  r="5"
                  fill={color}
                  stroke="#0f172a"
                  strokeWidth="1"
                  className="transition-transform group-hover:scale-125"
                />
              </g>
            ))}

            {/* Playhead Cursor */}
            <g data-testid="playhead-cursor">
              <line
                x1={playheadX}
                y1="0"
                x2={playheadX}
                y2="100"
                stroke="#f59e0b"
                strokeWidth="2"
              />
              <polygon
                points={`${playheadX - 5},0 ${playheadX + 5},0 ${playheadX},8`}
                fill="#f59e0b"
              />
            </g>
          </svg>
        </div>
      </div>

      {/* 3. Scrubber Range Input Slider */}
      <div className="px-4 pb-2 pt-1.5">
        <input
          type="range"
          min={minSimTime}
          max={maxSimTime}
          step={0.1}
          value={currentScrubTime}
          onChange={(e) => void scrubToTime(Number(e.target.value))}
          aria-label="Timeline Scrubber"
          data-testid="timeline-scrubber"
          className="w-full h-1.5 bg-slate-800 rounded-lg appearance-none cursor-pointer accent-sky-400 hover:accent-sky-300 transition-all"
        />
      </div>
    </div>
  );
};

export default ReplayTimeline;
