import React, { useEffect, useRef, useState } from 'react';
import { NavLink } from 'react-router-dom';
import {
  Boxes,
  Play,
  Pause,
  StepForward,
  PlusCircle,
  AlertTriangle,
  X,
  LayoutGrid,
  GanttChart,
  Repeat,
} from 'lucide-react';
import { useSimStore } from '../store/useSimStore';
import { ZONE_ROUTES, ORDER_TIMELINE_PATH } from '../constants/routes';
import { formatTimelineTime } from '../utils/orderTimeline';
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
    profiles,
    activeProfileId,
    activeStateId,
    snapshot,
    isConnected,
    isReconnecting,
    reconnectAttempt,
    lastError,
    speedMultiplier,
    ordersConfig,
    isUpdatingOrdersConfig,
    loadProfile,
    play,
    pause,
    step,
    setSpeed,
    setOrderModalOpen,
    fetchOrdersConfig,
    updateOrdersConfig,
  } = useSimStore();

  const [dismissedError, setDismissedError] = useState<string | null>(null);
  const lastRefreshedWaveTimeRef = useRef<number | null>(null);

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

  const handleProfileChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    const value = e.target.value;
    if (!value) return;

    if (value.includes('::')) {
      const [profileName, stateId] = value.split('::');
      void loadProfile(profileName, stateId);
    } else {
      void loadProfile(value);
    }
  };

  const getStatusBadgeClass = (status: SimulationRunStatus) => {
    switch (status) {
      case 'RUNNING':
        return 'bg-emerald-950 text-emerald-300 border-emerald-600/50';
      case 'PAUSED':
        return 'bg-amber-950 text-amber-300 border-amber-600/50';
      case 'SAVED':
        return 'bg-blue-950 text-blue-300 border-blue-600/50';
      case 'COMPLETED':
        return 'bg-purple-950 text-purple-300 border-purple-600/50';
      case 'INITIALIZED':
      default:
        return 'bg-slate-800 text-slate-300 border-slate-700';
    }
  };

  const currentSelectionValue = `${activeProfileId || snapshot?.profile_name || ''}${
    activeStateId ? `::${activeStateId}` : ''
  }`;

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

          {/* Profile Dropdown */}
          <div className="flex items-center gap-1.5">
            <label htmlFor="profile-select" className="text-xs text-slate-400 font-medium">
              Profile:
            </label>
            <select
              id="profile-select"
              aria-label="Profile and State Selector"
              className="bg-slate-950 border border-slate-700 text-slate-200 text-xs rounded px-2.5 py-1.5 focus:outline-none focus:ring-1 focus:ring-sky-500 font-mono"
              value={currentSelectionValue}
              onChange={handleProfileChange}
            >
              {profiles.length === 0 ? (
                <option value={snapshot?.profile_name || activeProfileId || 'default_warehouse'}>
                  {snapshot?.profile_name || activeProfileId || 'default_warehouse'}
                </option>
              ) : (
                profiles.map((p) => (
                  <optgroup key={p.profile_name} label={`Profile: ${p.profile_name}`}>
                    <option value={p.profile_name}>
                      {p.profile_name} (Latest / Genesis)
                    </option>
                    {p.saved_states?.map((s) => (
                      <option
                        key={s.state_id}
                        value={`${p.profile_name}::${s.state_id}`}
                      >
                        ↳ {s.state_name || s.state_id.slice(0, 8)} ({s.status})
                      </option>
                    ))}
                  </optgroup>
                ))
              )}
            </select>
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

          {/* Order Generator Modal Trigger */}
          <button
            onClick={() => setOrderModalOpen(true)}
            className="flex items-center gap-1.5 bg-slate-800 hover:bg-slate-750 border border-slate-700 text-slate-200 hover:text-white px-2.5 py-1.5 rounded text-xs transition"
            title="Generate Picking Orders (PIO Batch)"
          >
            <PlusCircle className="w-3.5 h-3.5 text-emerald-400" />
            <span>Generate Orders</span>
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
              className={`text-[11px] font-mono px-2 py-0.5 rounded border uppercase font-bold tracking-wider ${getStatusBadgeClass(
                currentStatus
              )}`}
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
