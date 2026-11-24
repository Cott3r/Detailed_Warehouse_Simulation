import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Download,
  FileCode2,
  Loader2,
  RotateCcw,
  X,
} from 'lucide-react';
import { useSimStore } from '../store/useSimStore';
import { api } from '../services/api';
import { formatTimelineTime } from '../utils/orderTimeline';
import type { DemandTimeBasis, RepackingExportOptions } from '../types/warehouse';

const DEFAULT_T_BUCKET_DURATION = '15';
const DEFAULT_T_MAX = '4';
const DEFAULT_DEMAND_TIME_BASIS: DemandTimeBasis = 'planned_start_time';
const DEFAULT_SOLVER_STRATEGY = 'MILP';
const DEFAULT_TIME_LIMIT_SECONDS = '60';
const DEFAULT_W1 = '0.4';
const DEFAULT_W2 = '0.3';
const DEFAULT_W3 = '0.2';
const DEFAULT_W4 = '0.1';
const DEFAULT_ALPHA_1 = '0.1';
const DEFAULT_ALPHA_2 = '5.0';

function parseFiniteInput(raw: string): number | null {
  const trimmed = raw.trim();
  if (trimmed === '') {
    return null;
  }
  const parsed = Number(trimmed);
  return Number.isFinite(parsed) ? parsed : null;
}

export const ExportRepackingModal: React.FC = () => {
  const {
    isExportModalOpen,
    setExportModalOpen,
    isExportingYaml,
    exportRepackingYaml,
    activeProfileId,
    snapshot,
    mode,
    replaySimTime,
    catalogTotalCount,
  } = useSimStore();

  const [tBucketDuration, setTBucketDuration] = useState<string>(
    DEFAULT_T_BUCKET_DURATION,
  );
  const [tMax, setTMax] = useState<string>(DEFAULT_T_MAX);
  const [demandTimeBasis, setDemandTimeBasis] = useState<DemandTimeBasis>(
    DEFAULT_DEMAND_TIME_BASIS,
  );
  const [onlyActiveItems, setOnlyActiveItems] = useState<boolean>(false);
  const [includeDerivedFields, setIncludeDerivedFields] = useState<boolean>(false);

  const [showAdvanced, setShowAdvanced] = useState<boolean>(true);
  const [safetyLimitSLim, setSafetyLimitSLim] = useState<string>('');
  const [maxStationSpreadZDelta, setMaxStationSpreadZDelta] = useState<string>('');
  const [solverStrategy, setSolverStrategy] = useState<string>(DEFAULT_SOLVER_STRATEGY);
  const [timeLimitSeconds, setTimeLimitSeconds] = useState<string>(
    DEFAULT_TIME_LIMIT_SECONDS,
  );
  const [runId, setRunId] = useState<string>('');
  const [w1, setW1] = useState<string>(DEFAULT_W1);
  const [w2, setW2] = useState<string>(DEFAULT_W2);
  const [w3, setW3] = useState<string>(DEFAULT_W3);
  const [w4, setW4] = useState<string>(DEFAULT_W4);
  const [alpha1NormalPenalty, setAlpha1NormalPenalty] = useState<string>(DEFAULT_ALPHA_1);
  const [alpha2SafetyPenalty, setAlpha2SafetyPenalty] = useState<string>(DEFAULT_ALPHA_2);
  const [strictDeadlineMode, setStrictDeadlineMode] = useState<boolean>(false);

  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  const handleClose = useCallback(() => {
    setErrorMessage(null);
    setSuccessMessage(null);
    setExportModalOpen?.(false);
  }, [setExportModalOpen]);

  const handleResetDefaults = useCallback(() => {
    setTBucketDuration(DEFAULT_T_BUCKET_DURATION);
    setTMax(DEFAULT_T_MAX);
    setDemandTimeBasis(DEFAULT_DEMAND_TIME_BASIS);
    setOnlyActiveItems(false);
    setIncludeDerivedFields(false);
    setSafetyLimitSLim('');
    setMaxStationSpreadZDelta('');
    setSolverStrategy(DEFAULT_SOLVER_STRATEGY);
    setTimeLimitSeconds(DEFAULT_TIME_LIMIT_SECONDS);
    setRunId('');
    setW1(DEFAULT_W1);
    setW2(DEFAULT_W2);
    setW3(DEFAULT_W3);
    setW4(DEFAULT_W4);
    setAlpha1NormalPenalty(DEFAULT_ALPHA_1);
    setAlpha2SafetyPenalty(DEFAULT_ALPHA_2);
    setStrictDeadlineMode(false);
    setErrorMessage(null);
    setSuccessMessage(null);
  }, []);

  useEffect(() => {
    if (isExportModalOpen) {
      setErrorMessage(null);
      setSuccessMessage(null);
    }
  }, [isExportModalOpen]);

  useEffect(() => {
    if (!isExportModalOpen) {
      return;
    }

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        handleClose();
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => {
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [isExportModalOpen, handleClose]);

  if (!isExportModalOpen) {
    return null;
  }

  const totalCapacityS = Math.max(
    2,
    snapshot?.scp_reserve_zone?.max_trays ?? 360,
    snapshot?.scp_reserve_zone?.current_trays ?? 0,
  );
  const defaultSafetyLimit = Math.min(
    totalCapacityS - 1,
    Math.max(1, Math.round(0.85 * totalCapacityS)),
  );
  const maxStationsA = Math.max(1, snapshot?.repacking_stations?.length ?? 5);
  const defaultStationSpread = Math.max(0, maxStationsA - 1);
  const targetSimTimeSeconds =
    mode === 'REPLAY' && replaySimTime !== null
      ? replaySimTime
      : (snapshot?.sim_time ?? 0);
  const formattedTargetTime =
    mode === 'REPLAY' && replaySimTime !== null
      ? formatTimelineTime(replaySimTime)
      : (snapshot?.sim_time_formatted ?? formatTimelineTime(targetSimTimeSeconds));

  const profileLabel = snapshot?.profile_name || activeProfileId || 'No profile loaded';
  const stateLabel = snapshot?.state_name || 'Default State';
  const catalogSkuCount =
    catalogTotalCount > 0
      ? catalogTotalCount
      : (snapshot?.high_bay_zone?.active_sku_count ?? 0);

  const previewBucket = parseFiniteInput(tBucketDuration);
  const previewTMax = parseFiniteInput(tMax);
  const hasValidHorizonPreview =
    previewBucket !== null &&
    previewBucket > 0 &&
    previewTMax !== null &&
    Number.isInteger(previewTMax) &&
    previewTMax >= 1 &&
    previewTMax <= 200;

  const parsedWeights = [w1, w2, w3, w4].map(parseFiniteInput);
  const allWeightsValidNumbers = parsedWeights.every((val): val is number => val !== null);
  const weightsSum = allWeightsValidNumbers
    ? parsedWeights.reduce((acc, val) => acc + val, 0)
    : null;
  const weightsSumMatchesOne =
    weightsSum !== null &&
    parsedWeights.every((val) => val !== null && val >= 0) &&
    Math.abs(weightsSum - 1.0) <= 1e-4;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);
    setSuccessMessage(null);

    const parsedTBucket = parseFiniteInput(tBucketDuration);
    if (parsedTBucket === null || parsedTBucket <= 0) {
      setErrorMessage('t_bucket_duration must be a positive finite number (> 0 minutes).');
      return;
    }

    const parsedTMax = parseFiniteInput(tMax);
    if (
      parsedTMax === null ||
      !Number.isInteger(parsedTMax) ||
      parsedTMax < 1 ||
      parsedTMax > 200
    ) {
      setErrorMessage('t_max must be an integer between 1 and 200 buckets.');
      return;
    }

    let parsedSLim: number | undefined;
    if (safetyLimitSLim.trim() !== '') {
      const candidate = parseFiniteInput(safetyLimitSLim);
      if (
        candidate === null ||
        !Number.isInteger(candidate) ||
        candidate < 1 ||
        (snapshot !== null && candidate >= totalCapacityS)
      ) {
        setErrorMessage(
          `ERR_CAPACITY_CONSISTENCY: safety_limit_s_lim must be an integer between 1 and total_capacity_s - 1 (${totalCapacityS - 1}).`,
        );
        return;
      }
      parsedSLim = candidate;
    }

    let parsedZDelta: number | undefined;
    if (maxStationSpreadZDelta.trim() !== '') {
      const candidate = parseFiniteInput(maxStationSpreadZDelta);
      if (
        candidate === null ||
        !Number.isInteger(candidate) ||
        candidate < 0 ||
        (snapshot !== null && candidate > maxStationsA)
      ) {
        setErrorMessage(
          `max_station_spread_z_delta must be an integer between 0 and max_stations_a (${maxStationsA}).`,
        );
        return;
      }
      parsedZDelta = candidate;
    }

    const trimmedStrategy = solverStrategy.trim();
    if (trimmedStrategy.length === 0) {
      setErrorMessage('solver_strategy must not be empty.');
      return;
    }

    const parsedTimeLimit = parseFiniteInput(timeLimitSeconds);
    if (parsedTimeLimit === null || parsedTimeLimit <= 0) {
      setErrorMessage('time_limit_seconds must be > 0 seconds.');
      return;
    }

    const [parsedW1, parsedW2, parsedW3, parsedW4] = [w1, w2, w3, w4].map(parseFiniteInput);
    if (
      parsedW1 === null ||
      parsedW2 === null ||
      parsedW3 === null ||
      parsedW4 === null ||
      parsedW1 < 0 ||
      parsedW2 < 0 ||
      parsedW3 < 0 ||
      parsedW4 < 0
    ) {
      setErrorMessage(
        'ERR_WEIGHT_NORMALIZATION: All objective weights w1..w4 must be finite numbers >= 0.',
      );
      return;
    }
    const weightTotal = parsedW1 + parsedW2 + parsedW3 + parsedW4;
    if (Math.abs(weightTotal - 1.0) > 1e-4) {
      setErrorMessage(
        `ERR_WEIGHT_NORMALIZATION: Objective weights w1..w4 must sum to 1.0 (got ${weightTotal.toFixed(4)}).`,
      );
      return;
    }

    const parsedAlpha1 = parseFiniteInput(alpha1NormalPenalty);
    const parsedAlpha2 = parseFiniteInput(alpha2SafetyPenalty);
    if (
      parsedAlpha1 === null ||
      parsedAlpha2 === null ||
      parsedAlpha1 <= 0 ||
      parsedAlpha2 <= 0 ||
      parsedAlpha2 <= parsedAlpha1
    ) {
      setErrorMessage(
        'ERR_CONVEX_PENALTY: Reserve penalties must satisfy alpha_2_safety_penalty > alpha_1_normal_penalty > 0.',
      );
      return;
    }

    if (!activeProfileId || !exportRepackingYaml) {
      setErrorMessage('Cannot export repacking YAML: no active profile loaded.');
      return;
    }

    const options: RepackingExportOptions = {
      tBucketDuration: parsedTBucket,
      tMax: parsedTMax,
      solverStrategy: trimmedStrategy,
      timeLimitSeconds: parsedTimeLimit,
      w1: parsedW1,
      w2: parsedW2,
      w3: parsedW3,
      w4: parsedW4,
      alpha1NormalPenalty: parsedAlpha1,
      alpha2SafetyPenalty: parsedAlpha2,
      strictDeadlineMode,
      demandTimeBasis,
      includeDerivedFields,
      onlyActiveItems,
      ...(parsedSLim !== undefined ? { safetyLimitSLim: parsedSLim } : {}),
      ...(parsedZDelta !== undefined ? { maxStationSpreadZDelta: parsedZDelta } : {}),
      ...(runId.trim() !== '' ? { runId: runId.trim() } : {}),
    };

    try {
      const res = await exportRepackingYaml(options);
      api.triggerYamlFileDownload(res.yamlContent, res.filename);
      setSuccessMessage(`Downloaded ${res.filename}`);
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      setErrorMessage(message);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="export-repacking-modal-title"
      data-testid="export-repacking-modal"
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm"
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          handleClose();
        }
      }}
    >
      <div
        className="bg-slate-900 border border-slate-700/80 rounded-xl shadow-2xl max-w-3xl w-full max-h-[90vh] flex flex-col overflow-hidden text-slate-100"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Modal Header */}
        <div className="shrink-0 border-b border-slate-800 bg-slate-900/95 px-6 py-4">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <div className="p-2 bg-amber-950/60 border border-amber-500/30 rounded-lg text-amber-400 shrink-0">
                <FileCode2 className="w-5 h-5" />
              </div>
              <div className="min-w-0">
                <h2
                  id="export-repacking-modal-title"
                  className="text-sm font-semibold text-slate-100 tracking-wide truncate"
                >
                  Export Repacking Optimization State (Section 5.1 YAML)
                </h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  Serialize live or historical replay inventory, bucketed PIO demand, and policy constraints.
                </p>
              </div>
            </div>
            <button
              type="button"
              aria-label="Close modal"
              data-testid="export-modal-close-btn"
              onClick={handleClose}
              className="p-1.5 rounded-lg text-slate-400 hover:text-slate-200 hover:bg-slate-800 transition shrink-0"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          {/* Active Context Summary Banner */}
          <div className="mt-3 grid grid-cols-2 sm:grid-cols-4 gap-2 px-3 py-2.5 rounded-lg bg-slate-950/70 border border-slate-800 text-xs">
            <div className="min-w-0">
              <span className="block text-[10px] uppercase tracking-wider text-slate-400">
                Profile / State
              </span>
              <span
                data-testid="export-modal-profile"
                className="block font-mono text-slate-200 font-medium truncate"
              >
                {profileLabel}
              </span>
              <span
                data-testid="export-modal-state"
                className="block text-[11px] text-slate-400 truncate"
              >
                {stateLabel}
              </span>
            </div>

            <div>
              <span className="block text-[10px] uppercase tracking-wider text-slate-400">
                Mode &amp; Timestamp
              </span>
              <div className="flex items-center gap-1.5 mt-0.5">
                <span
                  data-testid="export-modal-mode-badge"
                  className={`px-1.5 py-0.5 rounded border text-[10px] font-mono font-bold uppercase tracking-wider ${
                    mode === 'REPLAY'
                      ? 'bg-amber-950/70 text-amber-300 border-amber-500/40'
                      : 'bg-emerald-950/70 text-emerald-300 border-emerald-500/40'
                  }`}
                >
                  {mode}
                </span>
                <span
                  data-testid="export-modal-sim-time"
                  className="font-mono text-sky-300 font-semibold"
                >
                  {formattedTargetTime}
                </span>
              </div>
            </div>

            <div>
              <span className="block text-[10px] uppercase tracking-wider text-slate-400">
                Zone 3 Capacity (S)
              </span>
              <span
                data-testid="export-modal-capacity-s"
                className="block font-mono text-slate-200 font-semibold mt-0.5"
              >
                {totalCapacityS} trays
              </span>
              <span className="block text-[10px] text-slate-400">
                Default S_lim = {defaultSafetyLimit}
              </span>
            </div>

            <div>
              <span className="block text-[10px] uppercase tracking-wider text-slate-400">
                Zone 2 Stations (A)
              </span>
              <span
                data-testid="export-modal-stations-a"
                className="block font-mono text-slate-200 font-semibold mt-0.5"
              >
                {maxStationsA} {maxStationsA === 1 ? 'station' : 'stations'}
              </span>
              <span className="block text-[10px] text-slate-400">
                {catalogSkuCount > 0 ? `${catalogSkuCount.toLocaleString()} catalog SKUs` : `Default Z_Δ = ${defaultStationSpread}`}
              </span>
            </div>
          </div>
        </div>

        {/* Scrollable Form Body */}
        <form
          noValidate
          onSubmit={(e) => void handleSubmit(e)}
          className="flex flex-col flex-1 overflow-hidden"
        >
          <div className="overflow-y-auto flex-1 p-6 space-y-5">
            {errorMessage && (
              <div
                role="alert"
                data-testid="export-modal-error-banner"
                className="flex items-start gap-2.5 p-3 rounded-lg bg-rose-950/50 border border-rose-500/40 text-xs text-rose-200"
              >
                <AlertCircle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
                <span className="font-mono break-words">{errorMessage}</span>
              </div>
            )}

            {successMessage && (
              <div
                role="status"
                data-testid="export-modal-success-banner"
                className="flex items-start gap-2.5 p-3 rounded-lg bg-emerald-950/50 border border-emerald-500/40 text-xs text-emerald-200"
              >
                <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                <span className="font-mono break-words">{successMessage}</span>
              </div>
            )}

            {/* Primary Horizon & Scope Controls */}
            <section className="space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                  Planning Horizon &amp; Scope
                </h3>
                <span
                  data-testid="export-horizon-summary"
                  className="text-xs font-mono text-sky-300"
                >
                  {hasValidHorizonPreview
                    ? `${(previewTMax * previewBucket).toFixed(1)} min total horizon across ${previewTMax} ${previewTMax === 1 ? 'bucket' : 'buckets'}`
                    : 'Enter valid horizon bounds'}
                </span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label
                    htmlFor="export-t-bucket-duration"
                    className="block text-xs text-slate-300 mb-1"
                  >
                    Bucket Duration (min)
                  </label>
                  <input
                    id="export-t-bucket-duration"
                    data-testid="export-t-bucket-duration-input"
                    type="number"
                    step="any"
                    min="0.1"
                    value={tBucketDuration}
                    onChange={(e) => setTBucketDuration(e.target.value)}
                    className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-100 focus:outline-none focus:ring-1 focus:ring-sky-500"
                  />
                </div>

                <div>
                  <label
                    htmlFor="export-t-max"
                    className="block text-xs text-slate-300 mb-1"
                  >
                    Bucket Count (T_max)
                  </label>
                  <input
                    id="export-t-max"
                    data-testid="export-t-max-input"
                    type="number"
                    step="1"
                    min="1"
                    max="200"
                    value={tMax}
                    onChange={(e) => setTMax(e.target.value)}
                    className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-100 focus:outline-none focus:ring-1 focus:ring-sky-500"
                  />
                </div>

                <div>
                  <label
                    htmlFor="export-demand-time-basis"
                    className="block text-xs text-slate-300 mb-1"
                  >
                    Demand Time Basis
                  </label>
                  <select
                    id="export-demand-time-basis"
                    data-testid="export-demand-time-basis-select"
                    value={demandTimeBasis}
                    onChange={(e) =>
                      setDemandTimeBasis(e.target.value as DemandTimeBasis)
                    }
                    className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-100 focus:outline-none focus:ring-1 focus:ring-sky-500"
                  >
                    <option value="planned_start_time">planned_start_time</option>
                    <option value="latest_finish_time">latest_finish_time</option>
                    <option value="planned_finish_time">planned_finish_time</option>
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
                <label
                  htmlFor="export-only-active-items"
                  className="flex items-start gap-2.5 p-3 rounded-lg bg-slate-950/60 border border-slate-800 hover:border-slate-700 cursor-pointer transition"
                >
                  <input
                    id="export-only-active-items"
                    data-testid="export-only-active-items-checkbox"
                    type="checkbox"
                    checked={onlyActiveItems}
                    onChange={(e) => setOnlyActiveItems(e.target.checked)}
                    className="mt-0.5 rounded border-slate-600 bg-slate-900 text-sky-500 focus:ring-sky-500"
                  />
                  <div>
                    <span className="block text-xs font-medium text-slate-200">
                      Only Active Items
                    </span>
                    <span className="block text-[11px] text-slate-400 mt-0.5">
                      Filter out idle SKUs with zero reserve inventory, zero High Bay pallets, and zero horizon demand.
                    </span>
                  </div>
                </label>

                <label
                  htmlFor="export-include-derived-fields"
                  className="flex items-start gap-2.5 p-3 rounded-lg bg-slate-950/60 border border-slate-800 hover:border-slate-700 cursor-pointer transition"
                >
                  <input
                    id="export-include-derived-fields"
                    data-testid="export-include-derived-fields-checkbox"
                    type="checkbox"
                    checked={includeDerivedFields}
                    onChange={(e) => setIncludeDerivedFields(e.target.checked)}
                    className="mt-0.5 rounded border-slate-600 bg-slate-900 text-sky-500 focus:ring-sky-500"
                  />
                  <div>
                    <span className="block text-xs font-medium text-slate-200">
                      Include Derived Section 2.5 Fields
                    </span>
                    <span className="block text-[11px] text-slate-400 mt-0.5">
                      Include layers per pallet (LPP_i), cumulative demand (CO_i,t), and pre-replenishment net stock (NS_i,t^pre).
                    </span>
                  </div>
                </label>
              </div>
            </section>

            {/* Capacity, Policy & Solver Parameters */}
            <section className="border border-slate-800 rounded-lg bg-slate-950/40 overflow-hidden">
              <button
                type="button"
                data-testid="export-advanced-toggle-btn"
                onClick={() => setShowAdvanced((prev) => !prev)}
                className="w-full flex items-center justify-between px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-slate-300 hover:bg-slate-800/50 transition"
              >
                <span>Capacity, Policy &amp; Solver Parameters</span>
                {showAdvanced ? (
                  <ChevronDown className="w-4 h-4 text-slate-400" />
                ) : (
                  <ChevronRight className="w-4 h-4 text-slate-400" />
                )}
              </button>

              {showAdvanced && (
                <div className="p-4 border-t border-slate-800 space-y-4">
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label
                        htmlFor="export-safety-limit"
                        className="block text-xs text-slate-300 mb-1"
                      >
                        Safety Limit (S_lim, trays)
                      </label>
                      <input
                        id="export-safety-limit"
                        data-testid="export-safety-limit-input"
                        type="number"
                        step="1"
                        min="1"
                        value={safetyLimitSLim}
                        onChange={(e) => setSafetyLimitSLim(e.target.value)}
                        placeholder={`Auto (${defaultSafetyLimit} trays, 85% of S=${totalCapacityS})`}
                        className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-1 focus:ring-sky-500"
                      />
                    </div>

                    <div>
                      <label
                        htmlFor="export-station-spread"
                        className="block text-xs text-slate-300 mb-1"
                      >
                        Max Station Spread (Z_Δ)
                      </label>
                      <input
                        id="export-station-spread"
                        data-testid="export-station-spread-input"
                        type="number"
                        step="1"
                        min="0"
                        value={maxStationSpreadZDelta}
                        onChange={(e) => setMaxStationSpreadZDelta(e.target.value)}
                        placeholder={`Auto (${defaultStationSpread}, A=${maxStationsA} stations)`}
                        className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-1 focus:ring-sky-500"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    <div>
                      <label
                        htmlFor="export-solver-strategy"
                        className="block text-xs text-slate-300 mb-1"
                      >
                        Solver Strategy
                      </label>
                      <input
                        id="export-solver-strategy"
                        data-testid="export-solver-strategy-input"
                        type="text"
                        value={solverStrategy}
                        onChange={(e) => setSolverStrategy(e.target.value)}
                        className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-100 focus:outline-none focus:ring-1 focus:ring-sky-500"
                      />
                    </div>

                    <div>
                      <label
                        htmlFor="export-time-limit"
                        className="block text-xs text-slate-300 mb-1"
                      >
                        Solver Time Limit (s)
                      </label>
                      <input
                        id="export-time-limit"
                        data-testid="export-time-limit-input"
                        type="number"
                        step="any"
                        min="0.1"
                        value={timeLimitSeconds}
                        onChange={(e) => setTimeLimitSeconds(e.target.value)}
                        className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-100 focus:outline-none focus:ring-1 focus:ring-sky-500"
                      />
                    </div>

                    <div>
                      <label
                        htmlFor="export-run-id"
                        className="block text-xs text-slate-300 mb-1"
                      >
                        Run ID Override (optional)
                      </label>
                      <input
                        id="export-run-id"
                        data-testid="export-run-id-input"
                        type="text"
                        value={runId}
                        onChange={(e) => setRunId(e.target.value)}
                        placeholder="Auto (<profile>_<state>_t<sec>s)"
                        className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-1 focus:ring-sky-500"
                      />
                    </div>
                  </div>

                  {/* Objective Weights */}
                  <div className="space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-medium text-slate-300">
                        Objective Weights (w1..w4)
                      </span>
                      <span
                        data-testid="export-weights-sum"
                        className={`text-[11px] font-mono ${
                          weightsSumMatchesOne ? 'text-emerald-400' : 'text-rose-400'
                        }`}
                      >
                        &Sigma; w_k = {weightsSum !== null ? weightsSum.toFixed(4) : 'NaN'} (target 1.0000)
                      </span>
                    </div>

                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                      <div>
                        <label htmlFor="export-w1" className="block text-[11px] text-slate-400 mb-1">
                          w1 (Demand / Backlog)
                        </label>
                        <input
                          id="export-w1"
                          data-testid="export-w1-input"
                          type="number"
                          step="0.05"
                          min="0"
                          max="1"
                          value={w1}
                          onChange={(e) => setW1(e.target.value)}
                          className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs font-mono text-slate-100 focus:outline-none focus:ring-1 focus:ring-sky-500"
                        />
                      </div>

                      <div>
                        <label htmlFor="export-w2" className="block text-[11px] text-slate-400 mb-1">
                          w2 (Reserve Penalty)
                        </label>
                        <input
                          id="export-w2"
                          data-testid="export-w2-input"
                          type="number"
                          step="0.05"
                          min="0"
                          max="1"
                          value={w2}
                          onChange={(e) => setW2(e.target.value)}
                          className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs font-mono text-slate-100 focus:outline-none focus:ring-1 focus:ring-sky-500"
                        />
                      </div>

                      <div>
                        <label htmlFor="export-w3" className="block text-[11px] text-slate-400 mb-1">
                          w3 (Station Hours)
                        </label>
                        <input
                          id="export-w3"
                          data-testid="export-w3-input"
                          type="number"
                          step="0.05"
                          min="0"
                          max="1"
                          value={w3}
                          onChange={(e) => setW3(e.target.value)}
                          className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs font-mono text-slate-100 focus:outline-none focus:ring-1 focus:ring-sky-500"
                        />
                      </div>

                      <div>
                        <label htmlFor="export-w4" className="block text-[11px] text-slate-400 mb-1">
                          w4 (Pallet Retrievals)
                        </label>
                        <input
                          id="export-w4"
                          data-testid="export-w4-input"
                          type="number"
                          step="0.05"
                          min="0"
                          max="1"
                          value={w4}
                          onChange={(e) => setW4(e.target.value)}
                          className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs font-mono text-slate-100 focus:outline-none focus:ring-1 focus:ring-sky-500"
                        />
                      </div>
                    </div>
                  </div>

                  {/* Reserve Penalties & Strict Deadline */}
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-end">
                    <div>
                      <label htmlFor="export-alpha1" className="block text-xs text-slate-300 mb-1">
                        Normal Penalty (&alpha;1)
                      </label>
                      <input
                        id="export-alpha1"
                        data-testid="export-alpha1-input"
                        type="number"
                        step="any"
                        min="0.001"
                        value={alpha1NormalPenalty}
                        onChange={(e) => setAlpha1NormalPenalty(e.target.value)}
                        className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-100 focus:outline-none focus:ring-1 focus:ring-sky-500"
                      />
                    </div>

                    <div>
                      <label htmlFor="export-alpha2" className="block text-xs text-slate-300 mb-1">
                        Safety Penalty (&alpha;2 &gt; &alpha;1)
                      </label>
                      <input
                        id="export-alpha2"
                        data-testid="export-alpha2-input"
                        type="number"
                        step="any"
                        min="0.001"
                        value={alpha2SafetyPenalty}
                        onChange={(e) => setAlpha2SafetyPenalty(e.target.value)}
                        className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-1.5 text-xs font-mono text-slate-100 focus:outline-none focus:ring-1 focus:ring-sky-500"
                      />
                    </div>

                    <label
                      htmlFor="export-strict-deadline"
                      className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 hover:border-slate-600 cursor-pointer h-[34px]"
                    >
                      <input
                        id="export-strict-deadline"
                        data-testid="export-strict-deadline-checkbox"
                        type="checkbox"
                        checked={strictDeadlineMode}
                        onChange={(e) => setStrictDeadlineMode(e.target.checked)}
                        className="rounded border-slate-600 bg-slate-900 text-sky-500 focus:ring-sky-500"
                      />
                      <span className="text-xs text-slate-200">Strict Deadline Mode</span>
                    </label>
                  </div>
                </div>
              )}
            </section>
          </div>

          {/* Sticky Footer */}
          <div className="shrink-0 flex items-center justify-between px-6 py-3.5 border-t border-slate-800 bg-slate-900/95">
            <button
              type="button"
              data-testid="export-reset-defaults-btn"
              onClick={handleResetDefaults}
              className="flex items-center gap-1.5 text-xs text-slate-400 hover:text-slate-200 transition"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              <span>Reset Defaults</span>
            </button>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleClose}
                className="px-3 py-1.5 text-xs text-slate-300 hover:text-slate-100 bg-slate-800 hover:bg-slate-700 border border-slate-700 rounded-lg transition"
              >
                Close
              </button>
              <button
                type="submit"
                data-testid="export-submit-btn"
                disabled={Boolean(isExportingYaml || !activeProfileId)}
                className="flex items-center gap-1.5 px-4 py-1.5 text-xs font-semibold text-white bg-amber-600 hover:bg-amber-500 disabled:opacity-50 disabled:cursor-not-allowed rounded-lg shadow transition"
              >
                {isExportingYaml ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    <span>Exporting YAML...</span>
                  </>
                ) : (
                  <>
                    <Download className="w-3.5 h-3.5" />
                    <span>Export Section 5.1 YAML</span>
                  </>
                )}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
};

export default ExportRepackingModal;
