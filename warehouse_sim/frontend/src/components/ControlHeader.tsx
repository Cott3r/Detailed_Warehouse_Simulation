import React, { useState } from 'react';
import {
  Boxes,
  BookmarkPlus,
  Play,
  Pause,
  StepForward,
  Film,
  PlusCircle,
  AlertTriangle,
  X,
  Check,
} from 'lucide-react';
import { useSimStore } from '../store/useSimStore';
import type { SimulationRunStatus, SimMode } from '../types/warehouse';

const SPEED_OPTIONS = [
  { label: '1x', value: 1 },
  { label: '10x', value: 10 },
  { label: '100x', value: 100 },
  { label: '1,000x', value: 1000 },
  { label: '10,000x', value: 10000 },
];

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
    mode,
    speedMultiplier,
    isSavingState,
    loadProfile,
    play,
    pause,
    step,
    setSpeed,
    saveState,
    setMode,
    setOrderModalOpen,
  } = useSimStore();

  const [showSaveInput, setShowSaveInput] = useState(false);
  const [checkpointName, setCheckpointName] = useState('');
  const [dismissedError, setDismissedError] = useState<string | null>(null);

  const effectiveSpeed = snapshot?.speed_multiplier ?? speedMultiplier;
  const currentStatus: SimulationRunStatus = snapshot?.run_status ?? 'INITIALIZED';
  const isRunning = currentStatus === 'RUNNING';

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

  const handleSaveSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const name = checkpointName.trim() || `State-${new Date().toISOString().substring(11, 19)}`;
    try {
      await saveState(name);
      setCheckpointName('');
      setShowSaveInput(false);
    } catch {
      // Error handled by store
    }
  };

  const handleModeToggle = () => {
    const nextMode: SimMode = mode === 'LIVE' ? 'REPLAY' : 'LIVE';
    setMode(nextMode);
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
                Warehouse Digital Twin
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

          {/* Save State Action */}
          {showSaveInput ? (
            <form onSubmit={handleSaveSubmit} className="flex items-center gap-1.5 animate-fadeIn">
              <input
                type="text"
                autoFocus
                placeholder="Checkpoint name..."
                value={checkpointName}
                onChange={(e) => setCheckpointName(e.target.value)}
                className="bg-slate-950 border border-sky-500/80 text-xs rounded px-2 py-1 text-slate-100 focus:outline-none focus:ring-1 focus:ring-sky-400 w-36 font-mono"
              />
              <button
                type="submit"
                disabled={isSavingState}
                className="bg-sky-600 hover:bg-sky-500 disabled:opacity-50 text-white rounded p-1 text-xs transition"
                title="Save checkpoint"
              >
                <Check className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setShowSaveInput(false)}
                className="bg-slate-800 hover:bg-slate-700 text-slate-300 rounded p-1 text-xs transition"
                title="Cancel"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </form>
          ) : (
            <button
              onClick={() => setShowSaveInput(true)}
              disabled={isSavingState}
              className="flex items-center gap-1.5 bg-slate-800 hover:bg-slate-750 border border-slate-700 text-slate-300 hover:text-white px-2.5 py-1.5 rounded text-xs transition disabled:opacity-50"
              title="Save current simulation checkpoint"
            >
              <BookmarkPlus className="w-3.5 h-3.5 text-sky-400" />
              <span>{isSavingState ? 'Saving...' : 'Save State'}</span>
            </button>
          )}
        </div>

        {/* Center: Mode Toggle & Playback Controls */}
        <div className="flex items-center gap-4">
          {/* Mode Toggle Switch */}
          <button
            onClick={handleModeToggle}
            className={`flex items-center gap-2 px-3 py-1 rounded-full border text-xs font-medium transition cursor-pointer ${
              mode === 'LIVE'
                ? 'bg-emerald-950/60 border-emerald-600/60 text-emerald-300 hover:bg-emerald-900/60'
                : 'bg-amber-950/60 border-amber-600/60 text-amber-300 hover:bg-amber-900/60'
            }`}
            title={`Switch to ${mode === 'LIVE' ? 'REPLAY SCRUBBER' : 'LIVE STREAM'}`}
          >
            {mode === 'LIVE' ? (
              <>
                <span className="relative flex h-2 w-2">
                  <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
                  <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500"></span>
                </span>
                <span className="font-semibold tracking-wide">LIVE STREAM</span>
                <span className="text-[10px] text-slate-400 border-l border-slate-700 pl-1.5 font-mono">
                  {isConnected ? 'WS LIVE' : isReconnecting ? 'RECONNECT' : 'OFFLINE'}
                </span>
              </>
            ) : (
              <>
                <Film className="w-3.5 h-3.5 text-amber-400" />
                <span className="font-semibold tracking-wide">REPLAY SCRUBBER</span>
                <span className="text-[10px] text-amber-400/80 border-l border-slate-700 pl-1.5 font-mono">
                  HISTORICAL
                </span>
              </>
            )}
          </button>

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
        <div className="flex items-center gap-3">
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
