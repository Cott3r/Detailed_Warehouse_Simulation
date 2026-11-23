import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  CheckCircle2,
  Copy,
  Layers,
  Loader2,
  Plus,
  RefreshCw,
  RotateCcw,
  Save,
  Sliders,
  Trash2,
} from 'lucide-react';
import type {
  AutoGenerationMode,
  AvailableCatalogItem,
  CasesPerItemDistribution,
  ExactOrderSpec,
  PIOConfigResponse,
  QueueExhaustedBehavior,
  SKUCountDistribution,
  UpdatePIOConfigRequest,
} from '../../types/warehouse';
import { formatTimelineTime } from '../../utils/orderTimeline';
import {
  cloneExactOrder,
  createEmptyExactOrder,
  sanitizeExactOrder,
  validateAutoWaveConfigDraft,
} from '../../utils/orderBuilder';
import { ExactOrdersEditor } from './ExactOrdersEditor';

export interface AutoWaveConfigPanelProps {
  ordersConfig: PIOConfigResponse | null;
  isLoading: boolean;
  isSaving: boolean;
  onSave: (req: UpdatePIOConfigRequest) => Promise<PIOConfigResponse>;
  onRefresh?: () => void;
  onCancel?: () => void;
  catalogTotalCount?: number;
  catalogIsTruncated?: boolean;
  knownCatalogItems?: Record<string, AvailableCatalogItem>;
  onSearchCatalog?: (query: string) => Promise<AvailableCatalogItem[]>;
}

interface AutoWavePanelDraft {
  autoGeneratePios: boolean;
  orderArrivalIntervalS: number;
  reschedulePendingWave: boolean;
  autoMode: AutoGenerationMode;
  strategyName: string;
  useExplicitBatchSize: boolean;
  autoWaveBatchSize: number;
  avgItemsNeededPerOrder: number;
  skuCountDistribution: SKUCountDistribution;
  avgCasesPerItem: number;
  casesPerItemDistribution: CasesPerItemDistribution;
  simultaneousItemsPicked: number;
  plannedStartLeadTimeS: number;
  stagingSlackTimeS: number;
  exactOrders: ExactOrderSpec[];
  exactWaveQueue: ExactOrderSpec[][];
  queueExhaustedBehavior: QueueExhaustedBehavior;
  resetCursor: boolean;
}

const INTERVAL_PRESETS = [30, 60, 120, 300] as const;

const AUTO_MODE_OPTIONS: ReadonlyArray<{
  value: AutoGenerationMode;
  label: string;
  description: string;
}> = [
  {
    value: 'statistical',
    label: 'Statistical',
    description: 'Sample wave orders from statistical SKU and case distributions.',
  },
  {
    value: 'exact_repeat',
    label: 'Exact Repeat',
    description: 'Repeat the exact template batch on every wave interval.',
  },
  {
    value: 'exact_queue',
    label: 'Exact Queue',
    description: 'Execute a pre-defined sequence of exact waves in order.',
  },
];

const STRATEGY_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
  { value: 'statistical_multi_sku', label: 'Standard Multi-SKU' },
  { value: 'abc_velocity_weighted', label: 'ABC Velocity Weighted' },
];

const SKU_DISTRIBUTION_OPTIONS: SKUCountDistribution[] = ['POISSON', 'NORMAL', 'FIXED'];

const CASES_DISTRIBUTION_OPTIONS: CasesPerItemDistribution[] = [
  'POISSON',
  'NORMAL',
  'UNIFORM',
  'FIXED',
];

const EXHAUSTED_BEHAVIOR_OPTIONS: ReadonlyArray<{
  value: QueueExhaustedBehavior;
  label: string;
}> = [
  { value: 'stop', label: 'Stop automatic generation' },
  { value: 'fallback_statistical', label: 'Fallback to statistical waves' },
];

function createDraftFromConfig(config: PIOConfigResponse): AutoWavePanelDraft {
  return {
    autoGeneratePios: config.auto_generate_pios,
    orderArrivalIntervalS: config.order_arrival_interval_s,
    reschedulePendingWave: true,
    autoMode: config.auto_mode,
    strategyName: config.strategy_name,
    useExplicitBatchSize: config.auto_wave_batch_size !== null,
    autoWaveBatchSize: config.auto_wave_batch_size ?? 5,
    avgItemsNeededPerOrder: config.avg_items_needed_per_order,
    skuCountDistribution: config.sku_count_distribution,
    avgCasesPerItem: config.avg_cases_per_item,
    casesPerItemDistribution: config.cases_per_item_distribution,
    simultaneousItemsPicked: config.simultaneous_items_picked,
    plannedStartLeadTimeS: config.planned_start_lead_time_s,
    stagingSlackTimeS: config.staging_slack_time_s,
    exactOrders: config.exact_orders.map(cloneExactOrder),
    exactWaveQueue: config.exact_wave_queue.map((wave) => wave.map(cloneExactOrder)),
    queueExhaustedBehavior: config.queue_exhausted_behavior,
    resetCursor: false,
  };
}

function parseNumberInput(rawValue: string): number {
  if (rawValue.trim() === '') {
    return Number.NaN;
  }
  return Number(rawValue);
}

function getWaveCursorBadge(
  waveIndex: number,
  cursor: number,
): { label: 'Completed' | 'Next Wave' | 'Queued'; className: string } {
  if (waveIndex < cursor) {
    return {
      label: 'Completed',
      className: 'bg-slate-800 border-slate-700 text-slate-400',
    };
  }
  if (waveIndex === cursor) {
    return {
      label: 'Next Wave',
      className: 'bg-emerald-950/70 border-emerald-500/40 text-emerald-300',
    };
  }
  return {
    label: 'Queued',
    className: 'bg-sky-950/70 border-sky-500/30 text-sky-300',
  };
}

export const AutoWaveConfigPanel: React.FC<AutoWaveConfigPanelProps> = ({
  ordersConfig,
  isLoading,
  isSaving,
  onSave,
  onRefresh,
  onCancel,
  catalogTotalCount,
  catalogIsTruncated,
  knownCatalogItems,
  onSearchCatalog,
}) => {
  const [draft, setDraft] = useState<AutoWavePanelDraft | null>(() =>
    ordersConfig ? createDraftFromConfig(ordersConfig) : null,
  );
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [saveSuccess, setSaveSuccess] = useState(false);

  useEffect(() => {
    if (ordersConfig) {
      setDraft(createDraftFromConfig(ordersConfig));
    } else {
      setDraft(null);
    }
  }, [ordersConfig]);

  if (!ordersConfig && isLoading) {
    return (
      <div
        data-testid="auto-config-loading"
        role="status"
        className="flex flex-col items-center justify-center py-12 px-4 text-center space-y-3"
      >
        <Loader2 className="w-6 h-6 text-sky-400 animate-spin" />
        <p className="text-xs font-medium text-slate-300">
          Loading automatic wave configuration...
        </p>
      </div>
    );
  }

  if (!ordersConfig || !draft) {
    return (
      <div
        data-testid="auto-config-empty"
        className="p-6 rounded-lg bg-slate-950/60 border border-slate-800 text-center space-y-3"
      >
        <p className="text-xs text-slate-400">
          Automatic wave configuration is unavailable. Load an active simulation profile
          to configure live wave scheduling.
        </p>
        {onRefresh && (
          <button
            type="button"
            onClick={onRefresh}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200 transition"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Retry
          </button>
        )}
      </div>
    );
  }

  const updateDraft = (updater: (prev: AutoWavePanelDraft) => AutoWavePanelDraft) => {
    setErrorMessage(null);
    setSaveSuccess(false);
    setDraft((prev) => (prev ? updater(prev) : prev));
  };

  const handleModeChange = (nextMode: AutoGenerationMode) => {
    updateDraft((prev) => {
      const next: AutoWavePanelDraft = {
        ...prev,
        autoMode: nextMode,
      };
      if (nextMode === 'exact_repeat' && prev.exactOrders.length === 0) {
        next.exactOrders = [createEmptyExactOrder(ordersConfig.available_items)];
      }
      if (nextMode === 'exact_queue' && prev.exactWaveQueue.length === 0) {
        next.exactWaveQueue = [[createEmptyExactOrder(ordersConfig.available_items)]];
      }
      return next;
    });
  };

  const handleAddQueueWave = () => {
    updateDraft((prev) => ({
      ...prev,
      exactWaveQueue: [
        ...prev.exactWaveQueue,
        [createEmptyExactOrder(ordersConfig.available_items)],
      ],
    }));
  };

  const handleMoveQueueWave = (waveIndex: number, direction: -1 | 1) => {
    const targetIndex = waveIndex + direction;
    updateDraft((prev) => {
      if (targetIndex < 0 || targetIndex >= prev.exactWaveQueue.length) {
        return prev;
      }
      const nextQueue = [...prev.exactWaveQueue];
      const temp = nextQueue[waveIndex];
      nextQueue[waveIndex] = nextQueue[targetIndex];
      nextQueue[targetIndex] = temp;
      return {
        ...prev,
        exactWaveQueue: nextQueue,
      };
    });
  };

  const handleDuplicateQueueWave = (waveIndex: number) => {
    updateDraft((prev) => {
      const duplicatedWave = prev.exactWaveQueue[waveIndex].map(cloneExactOrder);
      return {
        ...prev,
        exactWaveQueue: [
          ...prev.exactWaveQueue.slice(0, waveIndex + 1),
          duplicatedWave,
          ...prev.exactWaveQueue.slice(waveIndex + 1),
        ],
      };
    });
  };

  const handleRemoveQueueWave = (waveIndex: number) => {
    updateDraft((prev) => ({
      ...prev,
      exactWaveQueue: prev.exactWaveQueue.filter((_, idx) => idx !== waveIndex),
    }));
  };

  const handleUpdateQueueWave = (waveIndex: number, nextWaveOrders: ExactOrderSpec[]) => {
    updateDraft((prev) => ({
      ...prev,
      exactWaveQueue: prev.exactWaveQueue.map((wave, idx) =>
        idx === waveIndex ? nextWaveOrders : wave,
      ),
    }));
  };

  const handleDiscardChanges = () => {
    setErrorMessage(null);
    setSaveSuccess(false);
    setDraft(createDraftFromConfig(ordersConfig));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);
    setSaveSuccess(false);

    const resolvedCatalogIsTruncated = Boolean(
      catalogIsTruncated ?? ordersConfig.catalog_is_truncated,
    );

    const validationError = validateAutoWaveConfigDraft(
      {
        auto_generate_pios: draft.autoGeneratePios,
        auto_mode: draft.autoMode,
        auto_wave_batch_size: draft.useExplicitBatchSize
          ? draft.autoWaveBatchSize
          : null,
        order_arrival_interval_s: draft.orderArrivalIntervalS,
        strategy_name: draft.strategyName,
        avg_items_needed_per_order: draft.avgItemsNeededPerOrder,
        sku_count_distribution: draft.skuCountDistribution,
        avg_cases_per_item: draft.avgCasesPerItem,
        cases_per_item_distribution: draft.casesPerItemDistribution,
        simultaneous_items_picked: draft.simultaneousItemsPicked,
        planned_start_lead_time_s: draft.plannedStartLeadTimeS,
        staging_slack_time_s: draft.stagingSlackTimeS,
        exact_orders:
          draft.autoMode === 'exact_repeat'
            ? draft.exactOrders
            : ordersConfig.exact_orders,
        exact_wave_queue:
          draft.autoMode === 'exact_queue'
            ? draft.exactWaveQueue
            : ordersConfig.exact_wave_queue,
        queue_exhausted_behavior: draft.queueExhaustedBehavior,
      },
      ordersConfig.available_items,
      {
        knownCatalogItems,
        catalogIsTruncated: resolvedCatalogIsTruncated,
      },
    );

    if (validationError) {
      setErrorMessage(validationError);
      return;
    }

    const payload: UpdatePIOConfigRequest = {
      auto_generate_pios: draft.autoGeneratePios,
      order_arrival_interval_s: draft.orderArrivalIntervalS,
      reschedule_pending_wave: draft.reschedulePendingWave,
      auto_mode: draft.autoMode,
      strategy_name: draft.strategyName.trim(),
      auto_wave_batch_size: draft.useExplicitBatchSize
        ? draft.autoWaveBatchSize
        : null,
      avg_items_needed_per_order: draft.avgItemsNeededPerOrder,
      sku_count_distribution: draft.skuCountDistribution,
      avg_cases_per_item: draft.avgCasesPerItem,
      cases_per_item_distribution: draft.casesPerItemDistribution,
      simultaneous_items_picked: draft.simultaneousItemsPicked,
      planned_start_lead_time_s: draft.plannedStartLeadTimeS,
      staging_slack_time_s: draft.stagingSlackTimeS,
    };

    if (draft.autoMode === 'exact_repeat') {
      payload.exact_orders = draft.exactOrders.map(sanitizeExactOrder);
    } else if (draft.autoMode === 'exact_queue') {
      payload.exact_wave_queue = draft.exactWaveQueue.map((wave) =>
        wave.map(sanitizeExactOrder),
      );
      payload.queue_exhausted_behavior = draft.queueExhaustedBehavior;
      if (draft.resetCursor) {
        payload.reset_exact_wave_cursor = true;
      }
    }

    try {
      await onSave(payload);
      setSaveSuccess(true);
      setDraft((prev) => (prev ? { ...prev, resetCursor: false } : prev));
    } catch (err) {
      setErrorMessage(
        err instanceof Error
          ? err.message
          : 'Failed to save automatic wave configuration.',
      );
    }
  };

  const hasCustomStrategy = !STRATEGY_OPTIONS.some(
    (opt) => opt.value === draft.strategyName,
  );
  const effectiveCatalogTotalCount =
    catalogTotalCount ??
    ordersConfig.catalog_total_count ??
    ordersConfig.available_items.length;
  const effectiveCatalogIsTruncated = Boolean(
    catalogIsTruncated ?? ordersConfig.catalog_is_truncated,
  );

  return (
    <form onSubmit={handleSubmit} noValidate className="space-y-4">
      {/* Live Backend Status Summary */}
      <div
        data-testid="auto-config-live-status"
        className="p-3 rounded-lg bg-slate-950/70 border border-slate-800 flex flex-wrap items-center justify-between gap-2 text-xs font-mono"
      >
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`px-2 py-0.5 rounded border font-semibold ${
              ordersConfig.auto_generate_pios
                ? 'bg-emerald-950/70 border-emerald-500/40 text-emerald-300'
                : 'bg-amber-950/50 border-amber-500/40 text-amber-300'
            }`}
          >
            Auto-Gen: {ordersConfig.auto_generate_pios ? 'ON' : 'OFF'}
          </span>
          <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700/80 text-slate-300">
            Mode: {ordersConfig.auto_mode}
          </span>
          <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700/80 text-slate-300">
            Interval: {ordersConfig.order_arrival_interval_s}s
          </span>
          <span
            data-testid="auto-config-catalog-skus"
            className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700/80 text-slate-300"
          >
            Catalog: {effectiveCatalogTotalCount.toLocaleString()} SKUs
          </span>
          <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700/80 text-sky-300">
            Next Wave:{' '}
            {ordersConfig.next_wave_sim_time !== null
              ? formatTimelineTime(ordersConfig.next_wave_sim_time)
              : 'None'}
          </span>
          {ordersConfig.auto_mode === 'exact_queue' && (
            <span className="px-2 py-0.5 rounded bg-sky-950/60 border border-sky-500/30 text-sky-200">
              Queue Cursor: {ordersConfig.exact_wave_cursor} /{' '}
              {ordersConfig.exact_wave_queue.length} ({ordersConfig.remaining_exact_waves}{' '}
              remaining)
            </span>
          )}
        </div>

        {onRefresh && (
          <button
            type="button"
            onClick={onRefresh}
            disabled={isLoading || isSaving}
            title="Refresh live configuration"
            className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] text-slate-300 hover:text-white transition disabled:opacity-50"
          >
            <RefreshCw className={`w-3 h-3 ${isLoading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        )}
      </div>

      {/* Master Toggle & Wave Timing */}
      <div className="p-3.5 rounded-lg bg-slate-950/60 border border-slate-800 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <label className="flex items-center gap-2.5 cursor-pointer select-none">
            <input
              type="checkbox"
              aria-label="Enable automatic PIO generation"
              data-testid="auto-config-toggle"
              checked={draft.autoGeneratePios}
              onChange={(e) =>
                updateDraft((prev) => ({
                  ...prev,
                  autoGeneratePios: e.target.checked,
                }))
              }
              className="w-4 h-4 rounded border-slate-600 bg-slate-800 text-emerald-500 focus:ring-emerald-500 focus:ring-offset-slate-900"
            />
            <div>
              <span className="text-xs font-semibold text-slate-100 block">
                Enable Automatic Wave Generation
              </span>
              <span className="text-[11px] text-slate-400">
                Schedule recurring picking order waves automatically while simulation runs
              </span>
            </div>
          </label>

          <span
            className={`px-2 py-0.5 rounded text-[11px] font-mono font-semibold border ${
              draft.autoGeneratePios
                ? 'bg-emerald-950/70 border-emerald-500/40 text-emerald-300'
                : 'bg-slate-900 border-slate-700 text-slate-400'
            }`}
          >
            {draft.autoGeneratePios ? 'ENABLED' : 'DISABLED'}
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2 border-t border-slate-800/80">
          <div className="space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <label
                htmlFor="auto-wave-interval-input"
                className="text-xs font-medium text-slate-300"
              >
                Wave Interval (s)
              </label>
              <div className="flex items-center gap-1">
                {INTERVAL_PRESETS.map((preset) => (
                  <button
                    key={preset}
                    type="button"
                    onClick={() =>
                      updateDraft((prev) => ({
                        ...prev,
                        orderArrivalIntervalS: preset,
                      }))
                    }
                    className={`px-1.5 py-0.5 rounded text-[10px] font-mono border transition ${
                      draft.orderArrivalIntervalS === preset
                        ? 'bg-sky-600/20 border-sky-500/60 text-sky-300 font-semibold'
                        : 'bg-slate-900 border-slate-700 text-slate-400 hover:text-slate-200 hover:bg-slate-800'
                    }`}
                  >
                    {preset}s
                  </button>
                ))}
              </div>
            </div>
            <input
              id="auto-wave-interval-input"
              type="number"
              min={1}
              step="any"
              aria-label="Wave Interval (seconds)"
              value={
                Number.isFinite(draft.orderArrivalIntervalS)
                  ? draft.orderArrivalIntervalS
                  : ''
              }
              onChange={(e) => {
                const parsed = parseNumberInput(e.target.value);
                updateDraft((prev) => ({
                  ...prev,
                  orderArrivalIntervalS: parsed,
                }));
              }}
              className="w-full px-2.5 py-1.5 bg-slate-800 border border-slate-700 rounded text-slate-100 text-xs font-mono focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
            />
          </div>

          <div className="flex items-end pb-1">
            <label className="flex items-center gap-2 cursor-pointer select-none">
              <input
                type="checkbox"
                aria-label="Reschedule pending wave immediately"
                checked={draft.reschedulePendingWave}
                onChange={(e) =>
                  updateDraft((prev) => ({
                    ...prev,
                    reschedulePendingWave: e.target.checked,
                  }))
                }
                className="w-4 h-4 rounded border-slate-600 bg-slate-800 text-sky-500 focus:ring-sky-500 focus:ring-offset-slate-900"
              />
              <span className="text-xs text-slate-300">
                Reschedule pending wave immediately
              </span>
            </label>
          </div>
        </div>
      </div>

      {/* Auto Mode Selector */}
      <div className="space-y-2">
        <span className="block text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          Automatic Wave Mode
        </span>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
          {AUTO_MODE_OPTIONS.map((option) => {
            const active = draft.autoMode === option.value;
            return (
              <button
                key={option.value}
                type="button"
                aria-pressed={active}
                data-testid={`auto-mode-${option.value}`}
                onClick={() => handleModeChange(option.value)}
                className={`p-2.5 rounded-lg border text-left transition ${
                  active
                    ? 'bg-sky-600/20 border-sky-500/60 text-sky-200'
                    : 'bg-slate-950/60 border-slate-800 text-slate-400 hover:text-slate-200 hover:bg-slate-800/70'
                }`}
              >
                <div className="text-xs font-semibold">{option.label}</div>
                <div className="text-[11px] opacity-80 mt-0.5 leading-snug">
                  {option.description}
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Mode 1: Statistical Configuration */}
      {draft.autoMode === 'statistical' && (
        <div
          data-testid="auto-mode-panel-statistical"
          className="p-3.5 rounded-lg bg-slate-950/60 border border-slate-800 space-y-3"
        >
          <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-200 pb-2 border-b border-slate-800/80">
            <Sliders className="w-3.5 h-3.5 text-sky-400" />
            <span>Statistical Wave Generation Parameters</span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label
                htmlFor="auto-strategy-select"
                className="block text-xs font-medium text-slate-300"
              >
                Generation Strategy
              </label>
              <select
                id="auto-strategy-select"
                aria-label="Generation Strategy"
                value={draft.strategyName}
                onChange={(e) =>
                  updateDraft((prev) => ({
                    ...prev,
                    strategyName: e.target.value,
                  }))
                }
                className="w-full px-2.5 py-1.5 bg-slate-800 border border-slate-700 rounded text-slate-100 text-xs font-mono focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
              >
                {STRATEGY_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
                {hasCustomStrategy && (
                  <option value={draft.strategyName}>
                    {draft.strategyName} (Custom)
                  </option>
                )}
              </select>
            </div>

            <div className="space-y-1">
              <div className="flex items-center justify-between gap-2">
                <label className="flex items-center gap-1.5 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    aria-label="Fixed Wave Batch Size"
                    checked={draft.useExplicitBatchSize}
                    onChange={(e) =>
                      updateDraft((prev) => ({
                        ...prev,
                        useExplicitBatchSize: e.target.checked,
                        autoWaveBatchSize:
                          e.target.checked && !Number.isFinite(prev.autoWaveBatchSize)
                            ? (ordersConfig.auto_wave_batch_size ?? 5)
                            : prev.autoWaveBatchSize,
                      }))
                    }
                    className="w-3.5 h-3.5 rounded border-slate-600 bg-slate-800 text-sky-500 focus:ring-sky-500"
                  />
                  <span className="text-xs font-medium text-slate-300">
                    Fixed Wave Batch Size
                  </span>
                </label>
                {!draft.useExplicitBatchSize && (
                  <span className="text-[10px] font-mono text-sky-300">
                    Auto (derived)
                  </span>
                )}
              </div>
              <input
                type="number"
                min={1}
                step={1}
                aria-label="Auto Wave Batch Size"
                disabled={!draft.useExplicitBatchSize}
                placeholder="Auto"
                value={
                  draft.useExplicitBatchSize &&
                  Number.isFinite(draft.autoWaveBatchSize)
                    ? draft.autoWaveBatchSize
                    : ''
                }
                onChange={(e) => {
                  const parsed = parseNumberInput(e.target.value);
                  updateDraft((prev) => ({
                    ...prev,
                    autoWaveBatchSize: parsed,
                  }));
                }}
                className="w-full px-2.5 py-1.5 bg-slate-800 border border-slate-700 rounded text-slate-100 text-xs font-mono focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500 disabled:opacity-50"
              />
            </div>

            <div className="space-y-1">
              <label
                htmlFor="auto-avg-skus-input"
                className="block text-xs font-medium text-slate-300"
              >
                Avg SKUs per Order
              </label>
              <input
                id="auto-avg-skus-input"
                type="number"
                min={0.1}
                step="any"
                aria-label="Avg SKUs per Order"
                value={
                  Number.isFinite(draft.avgItemsNeededPerOrder)
                    ? draft.avgItemsNeededPerOrder
                    : ''
                }
                onChange={(e) => {
                  const parsed = parseNumberInput(e.target.value);
                  updateDraft((prev) => ({
                    ...prev,
                    avgItemsNeededPerOrder: parsed,
                  }));
                }}
                className="w-full px-2.5 py-1.5 bg-slate-800 border border-slate-700 rounded text-slate-100 text-xs font-mono focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
              />
            </div>

            <div className="space-y-1">
              <label
                htmlFor="auto-sku-dist-select"
                className="block text-xs font-medium text-slate-300"
              >
                SKU Count Distribution
              </label>
              <select
                id="auto-sku-dist-select"
                aria-label="SKU Count Distribution"
                value={draft.skuCountDistribution}
                onChange={(e) =>
                  updateDraft((prev) => ({
                    ...prev,
                    skuCountDistribution: e.target.value as SKUCountDistribution,
                  }))
                }
                className="w-full px-2.5 py-1.5 bg-slate-800 border border-slate-700 rounded text-slate-100 text-xs font-mono focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
              >
                {SKU_DISTRIBUTION_OPTIONS.map((dist) => (
                  <option key={dist} value={dist}>
                    {dist}
                  </option>
                ))}
              </select>
            </div>

            <div className="space-y-1">
              <label
                htmlFor="auto-avg-cases-input"
                className="block text-xs font-medium text-slate-300"
              >
                Avg Cases per SKU
              </label>
              <input
                id="auto-avg-cases-input"
                type="number"
                min={0.1}
                step="any"
                aria-label="Avg Cases per SKU"
                value={
                  Number.isFinite(draft.avgCasesPerItem) ? draft.avgCasesPerItem : ''
                }
                onChange={(e) => {
                  const parsed = parseNumberInput(e.target.value);
                  updateDraft((prev) => ({
                    ...prev,
                    avgCasesPerItem: parsed,
                  }));
                }}
                className="w-full px-2.5 py-1.5 bg-slate-800 border border-slate-700 rounded text-slate-100 text-xs font-mono focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
              />
            </div>

            <div className="space-y-1">
              <label
                htmlFor="auto-cases-dist-select"
                className="block text-xs font-medium text-slate-300"
              >
                Cases Distribution
              </label>
              <select
                id="auto-cases-dist-select"
                aria-label="Cases Distribution"
                value={draft.casesPerItemDistribution}
                onChange={(e) =>
                  updateDraft((prev) => ({
                    ...prev,
                    casesPerItemDistribution: e.target.value as CasesPerItemDistribution,
                  }))
                }
                className="w-full px-2.5 py-1.5 bg-slate-800 border border-slate-700 rounded text-slate-100 text-xs font-mono focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
              >
                {CASES_DISTRIBUTION_OPTIONS.map((dist) => (
                  <option key={dist} value={dist}>
                    {dist}
                  </option>
                ))}
              </select>
            </div>

            <div className="space-y-1">
              <label
                htmlFor="auto-simultaneous-input"
                className="block text-xs font-medium text-slate-300"
              >
                Simultaneous Items Picked
              </label>
              <input
                id="auto-simultaneous-input"
                type="number"
                min={1}
                step={1}
                aria-label="Simultaneous Items Picked"
                value={
                  Number.isFinite(draft.simultaneousItemsPicked)
                    ? draft.simultaneousItemsPicked
                    : ''
                }
                onChange={(e) => {
                  const parsed = parseNumberInput(e.target.value);
                  updateDraft((prev) => ({
                    ...prev,
                    simultaneousItemsPicked: parsed,
                  }));
                }}
                className="w-full px-2.5 py-1.5 bg-slate-800 border border-slate-700 rounded text-slate-100 text-xs font-mono focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
              />
            </div>

            <div className="space-y-1">
              <label
                htmlFor="auto-lead-time-input"
                className="block text-xs font-medium text-slate-300"
              >
                Planned Start Lead Time (s)
              </label>
              <input
                id="auto-lead-time-input"
                type="number"
                min={0}
                step="any"
                aria-label="Planned Start Lead Time (s)"
                value={
                  Number.isFinite(draft.plannedStartLeadTimeS)
                    ? draft.plannedStartLeadTimeS
                    : ''
                }
                onChange={(e) => {
                  const parsed = parseNumberInput(e.target.value);
                  updateDraft((prev) => ({
                    ...prev,
                    plannedStartLeadTimeS: parsed,
                  }));
                }}
                className="w-full px-2.5 py-1.5 bg-slate-800 border border-slate-700 rounded text-slate-100 text-xs font-mono focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
              />
            </div>

            <div className="space-y-1 sm:col-span-2">
              <label
                htmlFor="auto-slack-time-input"
                className="block text-xs font-medium text-slate-300"
              >
                Staging Slack Time (s)
              </label>
              <input
                id="auto-slack-time-input"
                type="number"
                min={1}
                step="any"
                aria-label="Staging Slack Time (s)"
                value={
                  Number.isFinite(draft.stagingSlackTimeS)
                    ? draft.stagingSlackTimeS
                    : ''
                }
                onChange={(e) => {
                  const parsed = parseNumberInput(e.target.value);
                  updateDraft((prev) => ({
                    ...prev,
                    stagingSlackTimeS: parsed,
                  }));
                }}
                className="w-full px-2.5 py-1.5 bg-slate-800 border border-slate-700 rounded text-slate-100 text-xs font-mono focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
              />
            </div>
          </div>
        </div>
      )}

      {/* Mode 2: Exact Repeat Template */}
      {draft.autoMode === 'exact_repeat' && (
        <div
          data-testid="auto-mode-panel-exact_repeat"
          className="p-3.5 rounded-lg bg-slate-950/60 border border-slate-800 space-y-3"
        >
          <div className="text-xs text-slate-300">
            Configure the exact order template repeated on every automatic wave arrival.
          </div>

          <ExactOrdersEditor
            orders={draft.exactOrders}
            onChange={(nextOrders) =>
              updateDraft((prev) => ({
                ...prev,
                exactOrders: nextOrders,
              }))
            }
            availableItems={ordersConfig.available_items}
            targetCubature={ordersConfig.target_cubature}
            minOrders={0}
            testIdPrefix="repeat-exact"
            catalogTotalCount={effectiveCatalogTotalCount}
            catalogIsTruncated={effectiveCatalogIsTruncated}
            knownCatalogItems={knownCatalogItems}
            onSearchCatalog={onSearchCatalog}
          />
        </div>
      )}

      {/* Mode 3: Exact Wave Queue */}
      {draft.autoMode === 'exact_queue' && (
        <div
          data-testid="auto-mode-panel-exact_queue"
          className="p-3.5 rounded-lg bg-slate-950/60 border border-slate-800 space-y-3"
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pb-3 border-b border-slate-800/80">
            <div className="space-y-1">
              <label
                htmlFor="queue-exhausted-select"
                className="block text-xs font-medium text-slate-300"
              >
                Queue Exhausted Behavior
              </label>
              <select
                id="queue-exhausted-select"
                aria-label="Queue Exhausted Behavior"
                value={draft.queueExhaustedBehavior}
                onChange={(e) =>
                  updateDraft((prev) => ({
                    ...prev,
                    queueExhaustedBehavior: e.target.value as QueueExhaustedBehavior,
                  }))
                }
                className="w-full px-2.5 py-1.5 bg-slate-800 border border-slate-700 rounded text-slate-100 text-xs font-mono focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
              >
                {EXHAUSTED_BEHAVIOR_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex items-end pb-1">
              <label className="flex items-center gap-2 cursor-pointer select-none">
                <input
                  type="checkbox"
                  aria-label="Reset wave queue cursor to Wave 1 on save"
                  checked={draft.resetCursor}
                  onChange={(e) =>
                    updateDraft((prev) => ({
                      ...prev,
                      resetCursor: e.target.checked,
                    }))
                  }
                  className="w-4 h-4 rounded border-slate-600 bg-slate-800 text-sky-500 focus:ring-sky-500 focus:ring-offset-slate-900"
                />
                <span className="text-xs text-slate-300">
                  Reset wave queue cursor to Wave 1 on save
                </span>
              </label>
            </div>
          </div>

          {draft.exactWaveQueue.length === 0 ? (
            <div className="p-4 rounded-lg bg-slate-900/60 border border-dashed border-slate-700 text-center">
              <p className="text-xs text-slate-400">
                No waves queued yet. Click &ldquo;Add Wave to Queue&rdquo; to create Wave
                #1.
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              {draft.exactWaveQueue.map((wave, waveIdx) => {
                const cursorBadge = getWaveCursorBadge(
                  waveIdx,
                  ordersConfig.exact_wave_cursor,
                );

                return (
                  <div
                    key={waveIdx}
                    data-testid={`queue-wave-card-${waveIdx}`}
                    className="p-3 rounded-lg bg-slate-900/70 border border-slate-700/80 space-y-2.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-800">
                      <div className="flex items-center gap-2">
                        <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-100 text-[11px] font-mono font-semibold">
                          <Layers className="w-3 h-3 text-sky-400" />
                          Wave #{waveIdx + 1}
                        </span>
                        <span
                          data-testid={`queue-wave-${waveIdx}-status`}
                          className={`px-2 py-0.5 rounded border text-[10px] font-mono font-semibold ${cursorBadge.className}`}
                        >
                          {cursorBadge.label}
                        </span>
                        <span className="text-[11px] font-mono text-slate-400">
                          {wave.length} {wave.length === 1 ? 'order' : 'orders'}
                        </span>
                      </div>

                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          aria-label={`Move wave ${waveIdx + 1} up`}
                          disabled={waveIdx === 0}
                          onClick={() => handleMoveQueueWave(waveIdx, -1)}
                          title="Move wave up"
                          className="p-1.5 rounded text-slate-400 hover:text-sky-300 hover:bg-slate-800 border border-transparent hover:border-slate-700 transition disabled:opacity-35 disabled:pointer-events-none"
                        >
                          <ArrowUp className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          aria-label={`Move wave ${waveIdx + 1} down`}
                          disabled={waveIdx === draft.exactWaveQueue.length - 1}
                          onClick={() => handleMoveQueueWave(waveIdx, 1)}
                          title="Move wave down"
                          className="p-1.5 rounded text-slate-400 hover:text-sky-300 hover:bg-slate-800 border border-transparent hover:border-slate-700 transition disabled:opacity-35 disabled:pointer-events-none"
                        >
                          <ArrowDown className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          aria-label={`Duplicate wave ${waveIdx + 1}`}
                          onClick={() => handleDuplicateQueueWave(waveIdx)}
                          title="Duplicate wave"
                          className="p-1.5 rounded text-slate-400 hover:text-sky-300 hover:bg-slate-800 border border-transparent hover:border-slate-700 transition"
                        >
                          <Copy className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          aria-label={`Remove wave ${waveIdx + 1}`}
                          onClick={() => handleRemoveQueueWave(waveIdx)}
                          title="Remove wave"
                          className="p-1.5 rounded text-slate-400 hover:text-rose-300 hover:bg-rose-950/50 border border-transparent hover:border-rose-500/30 transition"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>

                    <ExactOrdersEditor
                      orders={wave}
                      onChange={(nextWaveOrders) =>
                        handleUpdateQueueWave(waveIdx, nextWaveOrders)
                      }
                      availableItems={ordersConfig.available_items}
                      targetCubature={ordersConfig.target_cubature}
                      minOrders={1}
                      testIdPrefix={`queue-wave-${waveIdx}`}
                      catalogTotalCount={effectiveCatalogTotalCount}
                      catalogIsTruncated={effectiveCatalogIsTruncated}
                      knownCatalogItems={knownCatalogItems}
                      onSearchCatalog={onSearchCatalog}
                    />
                  </div>
                );
              })}
            </div>
          )}

          <button
            type="button"
            data-testid="add-queue-wave-btn"
            onClick={handleAddQueueWave}
            className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-semibold text-emerald-300 hover:text-emerald-200 bg-emerald-950/30 hover:bg-emerald-950/50 border border-dashed border-emerald-500/40 hover:border-emerald-400/60 rounded-lg transition"
          >
            <Plus className="w-3.5 h-3.5" />
            Add Wave to Queue
          </button>
        </div>
      )}

      {/* Inline Error Banner */}
      {errorMessage && (
        <div
          role="alert"
          data-testid="auto-config-error-banner"
          className="flex items-start gap-2.5 p-3 rounded-lg bg-rose-950/60 border border-rose-500/40 text-rose-200 text-xs"
        >
          <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
          <div className="space-y-0.5">
            <div className="font-semibold text-rose-300">
              Configuration Validation Failed
            </div>
            <div>{errorMessage}</div>
          </div>
        </div>
      )}

      {/* Save Success Banner */}
      {saveSuccess && (
        <div
          role="status"
          data-testid="auto-config-success-banner"
          className="flex items-center gap-2.5 p-3 rounded-lg bg-emerald-950/50 border border-emerald-500/40 text-emerald-200 text-xs"
        >
          <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
          <span className="font-medium">Automatic wave configuration saved</span>
        </div>
      )}

      {/* Footer Actions */}
      <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800">
        <button
          type="button"
          onClick={handleDiscardChanges}
          disabled={isSaving}
          className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-slate-400 hover:text-slate-200 bg-slate-800/60 hover:bg-slate-800 border border-slate-700 rounded-lg transition disabled:opacity-50"
        >
          <RotateCcw className="w-3.5 h-3.5" />
          Discard Changes
        </button>

        <div className="flex items-center gap-2">
          {onCancel && (
            <button
              type="button"
              onClick={onCancel}
              disabled={isSaving}
              className="px-4 py-2 text-xs font-medium text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-700 border border-slate-700 rounded-lg transition disabled:opacity-50"
            >
              Close
            </button>
          )}
          <button
            type="submit"
            disabled={isSaving}
            className="inline-flex items-center gap-2 px-4 py-2 text-xs font-semibold text-white bg-sky-600 hover:bg-sky-500 rounded-lg shadow-lg shadow-sky-900/30 transition disabled:opacity-60 disabled:cursor-not-allowed"
          >
            {isSaving ? (
              <>
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                Saving...
              </>
            ) : (
              <>
                <Save className="w-3.5 h-3.5" />
                Save Auto-Wave Config
              </>
            )}
          </button>
        </div>
      </div>
    </form>
  );
};
