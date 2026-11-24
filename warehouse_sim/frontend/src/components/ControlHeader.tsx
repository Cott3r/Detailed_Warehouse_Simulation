import React, { useEffect, useRef, useState } from 'react';
import { NavLink } from 'react-router-dom';
import {
  Boxes,
  Play,
  Pause,
  StepForward,
  PlusCircle,
  BookmarkPlus,
  History,
  Check,
  AlertTriangle,
  X,
  LayoutGrid,
  GanttChart,
  BarChart3,
  Repeat,
  Download,
} from 'lucide-react';
import { useSimStore } from '../store/useSimStore';
import {
  ZONE_ROUTES,
  ORDER_TIMELINE_PATH,
  STATISTICS_PATH,
} from '../constants/routes';
import { formatTimelineTime } from '../utils/orderTimeline';
import {
  ProfileStateSelector,
  RUN_STATUS_BADGE_CLASSES,
} from './ProfileStateSelector';
import type { PIOConfigResponse, SimulationRunStatus } from '../types/warehouse';

const navLinkClass = ({ isActive }: { isActive: boolean }) =>
  `inline-flex items-center gap-1.5 px-2.5 py-1 rounded border text-xs transition whitespace-nowrap ${
    isActive
      ? 'bg-sky-600/20 text-sky-300 border-sky-500/60 font-semibold'
      : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/70 border-transparent'
  }`;

const SPEED_OPTIONS = [
  { label: '1x', value: 1 },
  { label: '10x', value: 10 },
  { label: '100x', value: 100 },
  { label: '1,000x', value: 1000 },
  { label: '10,000x', value: 10000 },
];

function getAutoModeLabel(config: PIOConfigResponse): string {
  switch (config.auto_mode) {
    case 'exact_repeat':
      return 'Repeat';
    case 'exact_queue':
      return `Queue ${config.remaining_exact_waves} left`;
    case 'statistical':
    default:
      return 'Stat';
  }
}

export const ControlHeader: React.FC = () => {
  const {
    activeProfileId,
    activeStateId,
    snapshot,
    isConnected,
    isReconnecting,
    reconnectAttempt,
    lastError,
    mode,
    replaySimTime,
    speedMultiplier,
    isSavingState,
    isReplayTimelineOpen,
    ordersConfig,
    isUpdatingOrdersConfig,
    play,
    pause,
    step,
    setSpeed,
    createCheckpoint,
    toggleReplayTimeline,
    setOrderModalOpen,
    setExportModalOpen,
    fetchOrdersConfig,
    updateOrdersConfig,
  } = useSimStore();

  const [dismissedError, setDismissedError] = useState<string | null>(null);
  const [isSaveCheckpointOpen, setIsSaveCheckpointOpen] = useState(false);
  const [checkpointName, setCheckpointName] = useState('');
  const [isSubmittingCheckpoint, setIsSubmittingCheckpoint] = useState(false);
  const saveCheckpointContainerRef = useRef<HTMLDivElement>(null);
  const lastRefreshedWaveTimeRef = useRef<number | null>(null);

  useEffect(() => {
    if (!isSaveCheckpointOpen) return;

    const handleMouseDown = (event: MouseEvent) => {
      if (
        saveCheckpointContainerRef.current &&
        !saveCheckpointContainerRef.current.contains(event.target as Node)
      ) {
        setIsSaveCheckpointOpen(false);
      }
    };

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setIsSaveCheckpointOpen(false);
      }
    };

    document.addEventListener('mousedown', handleMouseDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handleMouseDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [isSaveCheckpointOpen]);

  useEffect(() => {
    lastRefreshedWaveTimeRef.current = null;
  }, [activeProfileId, activeStateId, ordersConfig?.next_wave_sim_time]);

  useEffect(() => {
    if (
      !activeProfileId ||
      ordersConfig == null ||
      !ordersConfig.auto_generate_pios ||
      ordersConfig.next_wave_sim_time === null ||
      !snapshot ||
      snapshot.mode !== 'LIVE' ||
      snapshot.sim_time < ordersConfig.next_wave_sim_time
    ) {
      return;
    }

    if (lastRefreshedWaveTimeRef.current !== ordersConfig.next_wave_sim_time) {
      lastRefreshedWaveTimeRef.current = ordersConfig.next_wave_sim_time;
      void Promise.resolve(fetchOrdersConfig?.()).catch(() => undefined);
    }
  }, [activeProfileId, activeStateId, ordersConfig, snapshot, fetchOrdersConfig]);

  const effectiveSpeed = snapshot?.speed_multiplier ?? speedMultiplier;
  const currentStatus: SimulationRunStatus = snapshot?.run_status ?? 'INITIALIZED';
  const isRunning = currentStatus === 'RUNNING';

  const handleAutoToggleClick = () => {
    if (!ordersConfig) return;
    const nextEnabled = !ordersConfig.auto_generate_pios;
    const requiresExactConfiguration =
      nextEnabled &&
      ((ordersConfig.auto_mode === 'exact_repeat' &&
        (ordersConfig.exact_orders?.length ?? 0) === 0) ||
        (ordersConfig.auto_mode === 'exact_queue' &&
          (ordersConfig.exact_wave_queue?.length ?? 0) === 0));

    if (requiresExactConfiguration) {
      setOrderModalOpen(true, 'auto');
      return;
    }

    void Promise.resolve(
      updateOrdersConfig?.({ auto_generate_pios: nextEnabled })
    ).catch(() => undefined);
  };

  const handleSaveCheckpointSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!createCheckpoint) return;

    setIsSubmittingCheckpoint(true);
    try {
      await createCheckpoint({
        checkpointName: checkpointName.trim() || undefined,
        targetSimTime:
          mode === 'REPLAY' && replaySimTime !== null
            ? replaySimTime
            : undefined,
      });
      setCheckpointName('');
      setIsSaveCheckpointOpen(false);
    } catch {
      // Store sets lastError
    } finally {
      setIsSubmittingCheckpoint(false);
    }
  };

  const targetCheckpointTimeLabel =
    mode === 'REPLAY' && replaySimTime !== null
      ? formatTimelineTime(replaySimTime)
      : (snapshot?.sim_time_formatted ?? '00:00:00');
  const isTimelineButtonActive = Boolean(isReplayTimelineOpen || mode === 'REPLAY');

  return (
    <header className="flex flex-col bg-slate-900 border-b border-slate-800 text-slate-200 select-none shadow-md">
      {/* Main Control Strip */}
      <div className="px-4 py-2 flex flex-wrap items-center justify-between gap-3">
        {/* Brand & Profile Selector */}
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2 pr-2 border-r border-slate-800">
            <Boxes className="w-5 h-5 text-sky-400" />
            <div className="flex flex-col">
              <span className="font-bold text-xs tracking-wider text-slate-100 uppercase">
                WAREHOUSE DIGITAL TWIN
              </span>
              <span className="text-[10px] text-slate-400 font-mono leading-none">
                {snapshot?.profile_name || activeProfileId || 'SCP Engine'}
              </span>
            </div>
          </div>

          {/* Unified Hierarchical Profile / State / Checkpoint Selector */}
          <div className="flex items-center gap-1.5">
            <label htmlFor="profile-select" className="text-xs text-slate-400 font-medium">
              Profile:
            </label>
            <ProfileStateSelector />
          </div>
        </div>

        {/* Center: Connection Status & Playback Controls */}
        <div className="flex items-center gap-4">
          {/* Non-interactive Connection Status Pill */}
          <div
            data-testid="connection-status-pill"
            className={`flex items-center gap-2 px-3 py-1 rounded-full border text-xs font-medium select-none ${
              isConnected
                ? 'bg-emerald-950/60 border-emerald-600/60 text-emerald-300'
                : isReconnecting
                ? 'bg-amber-950/60 border-amber-600/60 text-amber-300'
                : 'bg-slate-800 border-slate-700 text-slate-400'
            }`}
          >
            {isConnected ? (
              <>
                <span className="relative flex h-2 w-2">
                  <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
                  <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500"></span>
                </span>
                <span className="font-semibold tracking-wide font-mono">WS LIVE</span>
              </>
            ) : isReconnecting ? (
              <>
                <span className="relative flex h-2 w-2">
                  <span className="relative inline-flex rounded-full h-2 w-2 bg-amber-500 animate-pulse"></span>
                </span>
                <span className="font-semibold tracking-wide font-mono">
                  RECONNECT{reconnectAttempt > 0 ? ` (#${reconnectAttempt})` : ''}
                </span>
              </>
            ) : (
              <>
                <span className="h-2 w-2 rounded-full bg-slate-500"></span>
                <span className="font-semibold tracking-wide font-mono">OFFLINE</span>
              </>
            )}
          </div>

          {/* Speed Selector Pills */}
          <div className="flex items-center bg-slate-950 rounded border border-slate-800 p-0.5">
            {SPEED_OPTIONS.map((opt) => {
              const isSelected = effectiveSpeed === opt.value;
              return (
                <button
                  key={opt.value}
                  onClick={() => void setSpeed(opt.value)}
                  className={`px-2 py-0.5 text-xs font-mono rounded transition ${
                    isSelected
                      ? 'bg-sky-600 text-white font-bold shadow-sm'
                      : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800'
                  }`}
                  title={`Set speed multiplier to ${opt.label}`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>

          {/* Playback Controls (Play / Pause / Step) */}
          <div className="flex items-center gap-1 bg-slate-950 rounded border border-slate-800 p-0.5">
            <button
              onClick={() => void play()}
              className={`p-1.5 rounded transition ${
                isRunning
                  ? 'text-slate-500 cursor-default'
                  : 'text-emerald-400 hover:bg-slate-800 hover:text-emerald-300'
              }`}
              title="Play simulation"
              aria-label="Play"
              disabled={isRunning}
            >
              <Play className="w-4 h-4 fill-current" />
            </button>
            <button
              onClick={() => void pause()}
              className={`p-1.5 rounded transition ${
                !isRunning
                  ? 'text-slate-500 cursor-default'
                  : 'text-amber-400 hover:bg-slate-800 hover:text-amber-300'
              }`}
              title="Pause simulation"
              aria-label="Pause"
              disabled={!isRunning}
            >
              <Pause className="w-4 h-4 fill-current" />
            </button>
            <button
              onClick={() => void step(10)}
              disabled={isRunning}
              className={`p-1.5 rounded transition ${
                isRunning
                  ? 'opacity-40 cursor-not-allowed text-slate-500'
                  : 'text-sky-400 hover:bg-slate-800 hover:text-sky-300'
              }`}
              title={
                isRunning
                  ? 'Cannot step while simulation is running'
                  : 'Step Forward (+10s)'
              }
              aria-label="Step Forward"
            >
              <StepForward className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Right: Actions & Telemetry Metrics */}
        <div className="flex flex-wrap items-center gap-3">
          {ordersConfig != null && (
            <div className="flex items-center gap-1.5 bg-slate-950/80 border border-slate-800 rounded px-1.5 py-1">
              <button
                type="button"
                data-testid="auto-wave-toggle-btn"
                aria-label="Toggle automatic order generation"
                title={
                  ordersConfig.auto_generate_pios
                    ? 'Disable automatic order waves'
                    : 'Enable automatic order waves'
                }
                disabled={Boolean(isUpdatingOrdersConfig)}
                onClick={handleAutoToggleClick}
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded border text-[11px] font-mono font-bold tracking-wide transition ${
                  ordersConfig.auto_generate_pios
                    ? 'bg-emerald-950/70 border-emerald-600/60 text-emerald-300 hover:bg-emerald-900/70'
                    : 'bg-amber-950/50 border-amber-600/50 text-amber-300 hover:bg-amber-900/50'
                } ${isUpdatingOrdersConfig ? 'opacity-50 cursor-wait' : ''}`}
              >
                <Repeat className="w-3 h-3" />
                <span>{ordersConfig.auto_generate_pios ? 'AUTO ON' : 'AUTO OFF'}</span>
              </button>

              <button
                type="button"
                data-testid="auto-wave-status-pill"
                aria-label="Configure automatic order waves"
                title="Open automatic wave configuration"
                onClick={() => setOrderModalOpen(true, 'auto')}
                className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[11px] font-mono text-slate-300 hover:text-white hover:bg-slate-800/80 transition"
              >
                <span className="font-semibold text-sky-300">
                  {getAutoModeLabel(ordersConfig)}
                </span>
                <span className="text-slate-500">·</span>
                <span>{ordersConfig.order_arrival_interval_s}s</span>
                {ordersConfig.auto_generate_pios &&
                  ordersConfig.next_wave_sim_time !== null && (
                    <>
                      <span className="text-slate-500">·</span>
                      <span className="text-emerald-300">
                        Next {formatTimelineTime(ordersConfig.next_wave_sim_time)}
                      </span>
                    </>
                  )}
              </button>
            </div>
          )}

          {/* Save Checkpoint Trigger & Popover */}
          <div ref={saveCheckpointContainerRef} className="relative">
            <button
              type="button"
              data-testid="save-checkpoint-btn"
              title="Save Checkpoint"
              aria-expanded={isSaveCheckpointOpen}
              disabled={!activeProfileId && !snapshot}
              onClick={() => {
                setIsSaveCheckpointOpen((prev) => !prev);
                if (!isSaveCheckpointOpen) {
                  setCheckpointName('');
                }
              }}
              className="flex items-center gap-1.5 bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 hover:text-white disabled:opacity-40 disabled:cursor-not-allowed px-2.5 py-1.5 rounded text-xs transition"
            >
              <BookmarkPlus className="w-3.5 h-3.5 text-sky-400" />
              <span>Save Checkpoint</span>
            </button>

            {isSaveCheckpointOpen && (
              <div
                data-testid="save-checkpoint-popover"
                className="absolute right-0 top-full mt-1.5 z-40 w-80 bg-slate-900 border border-slate-700 rounded-lg shadow-2xl p-3 space-y-2.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-slate-100">
                    Save Checkpoint
                  </span>
                  <div className="flex items-center gap-1.5">
                    <span className="font-mono text-[11px] text-sky-300">
                      {targetCheckpointTimeLabel}
                    </span>
                    <span
                      className={`px-1.5 py-0.5 rounded border text-[9px] font-mono font-bold uppercase ${
                        mode === 'REPLAY'
                          ? 'bg-amber-950/70 border-amber-500/50 text-amber-300'
                          : 'bg-emerald-950/70 border-emerald-500/50 text-emerald-300'
                      }`}
                    >
                      {mode === 'REPLAY' ? 'REPLAY' : 'LIVE'}
                    </span>
                  </div>
                </div>

                <form
                  onSubmit={(e) => void handleSaveCheckpointSubmit(e)}
                  className="space-y-2"
                >
                  <input
                    type="text"
                    value={checkpointName}
                    onChange={(e) => setCheckpointName(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Escape') {
                        e.stopPropagation();
                        setIsSaveCheckpointOpen(false);
                      }
                    }}
                    data-testid="checkpoint-name-input"
                    aria-label="Checkpoint name"
                    placeholder="Checkpoint name (optional)..."
                    className="w-full bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 text-xs font-mono text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-1 focus:ring-sky-500"
                  />
                  <div className="flex items-center justify-end gap-1.5">
                    <button
                      type="button"
                      data-testid="cancel-save-checkpoint-btn"
                      onClick={() => {
                        setCheckpointName('');
                        setIsSaveCheckpointOpen(false);
                      }}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs transition"
                    >
                      <X className="w-3 h-3" />
                      <span>Cancel</span>
                    </button>
                    <button
                      type="submit"
                      data-testid="confirm-save-checkpoint-btn"
                      disabled={Boolean(isSavingState || isSubmittingCheckpoint)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-sky-600 hover:bg-sky-500 disabled:opacity-50 text-white text-xs font-semibold transition"
                    >
                      <Check className="w-3 h-3" />
                      <span>Save</span>
                    </button>
                  </div>
                </form>
              </div>
            )}
          </div>

          {/* Order Generator Modal Trigger */}
          <button
            onClick={() => setOrderModalOpen(true)}
            className="flex items-center gap-1.5 bg-slate-800 hover:bg-slate-750 border border-slate-700 text-slate-200 hover:text-white px-2.5 py-1.5 rounded text-xs transition"
            title="Generate Picking Orders (PIO Batch)"
          >
            <PlusCircle className="w-3.5 h-3.5 text-emerald-400" />
            <span>Generate Orders</span>
          </button>

          {/* Section 5.1 YAML Export Modal Trigger */}
          <button
            type="button"
            data-testid="open-export-yaml-modal-btn"
            onClick={() => setExportModalOpen?.(true)}
            disabled={!activeProfileId && !snapshot}
            className="flex items-center gap-1.5 bg-slate-800 hover:bg-slate-750 border border-slate-700 text-slate-200 hover:text-white disabled:opacity-40 disabled:cursor-not-allowed px-2.5 py-1.5 rounded text-xs transition"
            title="Export Section 5.1 Repacking Optimization YAML"
          >
            <Download className="w-3.5 h-3.5 text-amber-400" />
            <span>Export YAML</span>
          </button>

          {/* Telemetry Clock & Status Badge */}
          <div className="flex items-center gap-2 pl-2 border-l border-slate-800">
            <div className="flex flex-col items-end">
              <span className="text-[10px] text-slate-400 uppercase tracking-wider font-semibold">
                Sim Time
              </span>
              <span className="font-mono text-xs text-sky-300 font-bold tracking-wider">
                {snapshot?.sim_time_formatted ?? '00:00:00'}
              </span>
            </div>
            <span
              className={`text-[11px] font-mono px-2 py-0.5 rounded border uppercase font-bold tracking-wider ${
                RUN_STATUS_BADGE_CLASSES[currentStatus] ??
                RUN_STATUS_BADGE_CLASSES.INITIALIZED
              }`}
            >
              {currentStatus}
            </span>
          </div>
        </div>
      </div>

      {/* Primary Route Navigation Strip */}
      <nav
        aria-label="Primary Navigation"
        data-testid="primary-nav"
        className="px-4 py-1.5 border-t border-slate-800/80 bg-slate-950/60 flex flex-wrap items-center gap-1.5"
      >
        <NavLink to="/" end className={navLinkClass} title="Warehouse Overview">
          <LayoutGrid className="w-3.5 h-3.5" />
          <span>Overview</span>
        </NavLink>

        <span className="h-4 w-px bg-slate-800 mx-1" aria-hidden="true" />

        {ZONE_ROUTES.map((zone) => (
          <NavLink
            key={zone.slug}
            to={zone.path}
            className={navLinkClass}
            title={zone.label}
          >
            <span>{zone.shortLabel}</span>
          </NavLink>
        ))}

        <span className="h-4 w-px bg-slate-800 mx-1" aria-hidden="true" />

        <NavLink
          to={ORDER_TIMELINE_PATH}
          className={navLinkClass}
          title="Order Processing Timeline"
        >
          <GanttChart className="w-3.5 h-3.5" />
          <span>Order Timeline</span>
        </NavLink>

        <NavLink
          to={STATISTICS_PATH}
          className={navLinkClass}
          title="Simulation Time-Series Statistics"
        >
          <BarChart3 className="w-3.5 h-3.5" />
          <span>Statistics</span>
        </NavLink>

        <button
          type="button"
          data-testid="toggle-replay-timeline-btn"
          aria-pressed={isTimelineButtonActive}
          title="Toggle Historical Replay & Checkpoint Timeline"
          onClick={() => toggleReplayTimeline?.()}
          className={`ml-auto inline-flex items-center gap-1.5 px-2.5 py-1 rounded border text-xs transition whitespace-nowrap ${
            mode === 'REPLAY'
              ? 'bg-amber-950/60 text-amber-200 border-amber-500/60 font-semibold'
              : isReplayTimelineOpen
              ? 'bg-sky-600/20 text-sky-300 border-sky-500/60 font-semibold'
              : 'text-slate-300 hover:text-white bg-slate-900/70 hover:bg-slate-800 border-slate-700'
          }`}
        >
          <History className="w-3.5 h-3.5" />
          <span>Timeline / Replay</span>
          {mode === 'REPLAY' && (
            <span className="px-1.5 py-0.5 rounded bg-amber-500/20 border border-amber-400/50 text-amber-300 text-[9px] font-mono font-bold uppercase">
              REPLAY
            </span>
          )}
        </button>
      </nav>

      {/* Amber Reconnecting Warning Banner */}
      {isReconnecting && snapshot !== null && (
        <div className="bg-amber-950/90 border-t border-amber-600/50 text-amber-200 px-4 py-1.5 text-xs flex items-center justify-between animate-pulse">
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />
            <span>
              ⚠ Reconnecting to simulation engine (attempt #{reconnectAttempt})... Last known state preserved.
            </span>
          </div>
          <span className="font-mono text-[10px] text-amber-400/80">
            Auto-retry in progress
          </span>
        </div>
      )}

      {/* Red Error Banner */}
      {lastError !== null && lastError !== dismissedError && (
        <div className="bg-rose-950/90 border-t border-rose-600/50 text-rose-200 px-4 py-1.5 text-xs flex items-center justify-between">
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0" />
            <span className="font-mono text-xs">Error: {lastError}</span>
          </div>
          <button
            onClick={() => setDismissedError(lastError)}
            className="text-rose-400 hover:text-rose-200 p-0.5 rounded"
            title="Dismiss error"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}
    </header>
  );
};

export default ControlHeader;
