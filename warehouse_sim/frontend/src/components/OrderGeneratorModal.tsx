import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  Boxes,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Download,
  ListOrdered,
  Loader2,
  PlusCircle,
  Repeat,
  RotateCcw,
  Sliders,
  X,
} from 'lucide-react';
import { useSimStore } from '../store/useSimStore';
import type {
  CasesPerItemDistribution,
  ExactOrderSpec,
  GenerateOrdersRequest,
  ManualOrderGenerationMode,
  OrderModalTab,
  PIOConfigResponse,
  SKUCountDistribution,
  UpdatePIOConfigRequest,
} from '../types/warehouse';
import {
  createEmptyExactOrder,
  sanitizeExactOrders,
  validateExactOrders,
} from '../utils/orderBuilder';
import { AutoWaveConfigPanel } from './orders/AutoWaveConfigPanel';
import { ExactOrdersEditor } from './orders/ExactOrdersEditor';

const DEFAULT_FORM_VALUES = {
  count: 5,
  avgItemsNeeded: 4.0,
  simultaneousItemsPicked: 2,
  avgCasesPerItem: 3.0,
};

const DEFAULT_ADVANCED_STATISTICAL = {
  strategyName: 'statistical_multi_sku',
  skuCountDistribution: 'POISSON' as SKUCountDistribution,
  casesPerItemDistribution: 'POISSON' as CasesPerItemDistribution,
  plannedStartLeadTimeS: '',
  stagingSlackTimeS: '',
};

const STRATEGY_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
  { value: 'statistical_multi_sku', label: 'Standard Multi-SKU (statistical_multi_sku)' },
  { value: 'abc_velocity_weighted', label: 'ABC Velocity Weighted (abc_velocity_weighted)' },
];

const SKU_DISTRIBUTION_OPTIONS: SKUCountDistribution[] = ['POISSON', 'NORMAL', 'FIXED'];

const CASES_DISTRIBUTION_OPTIONS: CasesPerItemDistribution[] = [
  'POISSON',
  'NORMAL',
  'UNIFORM',
  'FIXED',
];

function isExactStrategyName(strategyName: string | undefined): boolean {
  return strategyName === 'exact' || strategyName === 'exact_orders';
}

export const OrderGeneratorModal: React.FC = () => {
  const {
    isOrderModalOpen,
    setOrderModalOpen,
    generateOrders,
    activeProfileId,
    ordersConfig,
    isLoadingOrdersConfig,
    isUpdatingOrdersConfig,
    orderModalTab,
    fetchOrdersConfig,
    updateOrdersConfig,
  } = useSimStore();

  const [activeTab, setActiveTab] = useState<OrderModalTab>(orderModalTab ?? 'manual');
  const [manualMode, setManualMode] = useState<ManualOrderGenerationMode>('statistical');

  const [count, setCount] = useState<number>(DEFAULT_FORM_VALUES.count);
  const [avgItemsNeeded, setAvgItemsNeeded] = useState<number>(
    DEFAULT_FORM_VALUES.avgItemsNeeded,
  );
  const [simultaneousItemsPicked, setSimultaneousItemsPicked] = useState<number>(
    DEFAULT_FORM_VALUES.simultaneousItemsPicked,
  );
  const [avgCasesPerItem, setAvgCasesPerItem] = useState<number>(
    DEFAULT_FORM_VALUES.avgCasesPerItem,
  );

  const [showAdvancedStatistical, setShowAdvancedStatistical] = useState<boolean>(false);
  const [hasAdvancedOverrides, setHasAdvancedOverrides] = useState<boolean>(false);
  const [strategyName, setStrategyName] = useState<string>(
    DEFAULT_ADVANCED_STATISTICAL.strategyName,
  );
  const [skuCountDistribution, setSkuCountDistribution] = useState<SKUCountDistribution>(
    DEFAULT_ADVANCED_STATISTICAL.skuCountDistribution,
  );
  const [casesPerItemDistribution, setCasesPerItemDistribution] =
    useState<CasesPerItemDistribution>(
      DEFAULT_ADVANCED_STATISTICAL.casesPerItemDistribution,
    );
  const [plannedStartLeadTimeS, setPlannedStartLeadTimeS] = useState<string>(
    DEFAULT_ADVANCED_STATISTICAL.plannedStartLeadTimeS,
  );
  const [stagingSlackTimeS, setStagingSlackTimeS] = useState<string>(
    DEFAULT_ADVANCED_STATISTICAL.stagingSlackTimeS,
  );

  const [exactOrders, setExactOrders] = useState<ExactOrderSpec[]>(() => [
    createEmptyExactOrder(ordersConfig?.available_items ?? []),
  ]);

  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successResult, setSuccessResult] = useState<{
    count: number;
    pioNumbers: string[];
  } | null>(null);

  const prevProfileIdRef = useRef<string | null>(activeProfileId ?? null);

  const handleClose = useCallback(() => {
    setOrderModalOpen(false);
    setErrorMessage(null);
    setSuccessResult(null);
  }, [setOrderModalOpen]);

  const handleReset = () => {
    setCount(DEFAULT_FORM_VALUES.count);
    setAvgItemsNeeded(DEFAULT_FORM_VALUES.avgItemsNeeded);
    setSimultaneousItemsPicked(DEFAULT_FORM_VALUES.simultaneousItemsPicked);
    setAvgCasesPerItem(DEFAULT_FORM_VALUES.avgCasesPerItem);
    setStrategyName(DEFAULT_ADVANCED_STATISTICAL.strategyName);
    setSkuCountDistribution(DEFAULT_ADVANCED_STATISTICAL.skuCountDistribution);
    setCasesPerItemDistribution(DEFAULT_ADVANCED_STATISTICAL.casesPerItemDistribution);
    setPlannedStartLeadTimeS(DEFAULT_ADVANCED_STATISTICAL.plannedStartLeadTimeS);
    setStagingSlackTimeS(DEFAULT_ADVANCED_STATISTICAL.stagingSlackTimeS);
    setHasAdvancedOverrides(false);
    setShowAdvancedStatistical(false);
    setExactOrders([createEmptyExactOrder(ordersConfig?.available_items ?? [])]);
    setErrorMessage(null);
  };

  const handleLoadActiveConfigDefaults = () => {
    if (!ordersConfig) {
      return;
    }
    if (ordersConfig.auto_wave_batch_size != null) {
      setCount(ordersConfig.auto_wave_batch_size);
    }
    setAvgItemsNeeded(ordersConfig.avg_items_needed_per_order);
    setSimultaneousItemsPicked(ordersConfig.simultaneous_items_picked);
    setAvgCasesPerItem(ordersConfig.avg_cases_per_item);
    setStrategyName(
      isExactStrategyName(ordersConfig.strategy_name)
        ? DEFAULT_ADVANCED_STATISTICAL.strategyName
        : ordersConfig.strategy_name,
    );
    setSkuCountDistribution(ordersConfig.sku_count_distribution);
    setCasesPerItemDistribution(ordersConfig.cases_per_item_distribution);
    setPlannedStartLeadTimeS(String(ordersConfig.planned_start_lead_time_s));
    setStagingSlackTimeS(String(ordersConfig.staging_slack_time_s));
    setHasAdvancedOverrides(true);
    setErrorMessage(null);
  };

  useEffect(() => {
    if (!isOrderModalOpen) {
      setErrorMessage(null);
      setSuccessResult(null);
      return;
    }

    setActiveTab(orderModalTab ?? 'manual');
  }, [isOrderModalOpen, orderModalTab]);

  useEffect(() => {
    if (isOrderModalOpen && activeProfileId) {
      void fetchOrdersConfig?.();
    }
  }, [isOrderModalOpen, activeProfileId, fetchOrdersConfig]);

  useEffect(() => {
    const normalizedProfileId = activeProfileId ?? null;
    if (prevProfileIdRef.current !== normalizedProfileId) {
      prevProfileIdRef.current = normalizedProfileId;
      setExactOrders([createEmptyExactOrder(ordersConfig?.available_items ?? [])]);
    }
  }, [activeProfileId, ordersConfig?.available_items]);

  useEffect(() => {
    const availableItems = ordersConfig?.available_items;
    if (!availableItems || availableItems.length === 0) {
      return;
    }

    setExactOrders((prev) => {
      if (
        prev.length === 1 &&
        prev[0].lines.length === 1 &&
        prev[0].lines[0].item_number === '' &&
        prev[0].lines[0].cases_needed === 1 &&
        prev[0].simultaneous_items_picked == null &&
        prev[0].planned_start_lead_time_s == null &&
        prev[0].staging_slack_time_s == null
      ) {
        return [createEmptyExactOrder(availableItems)];
      }
      return prev;
    });
  }, [ordersConfig?.available_items]);

  useEffect(() => {
    if (!isOrderModalOpen) {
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
  }, [isOrderModalOpen, handleClose]);

  if (!isOrderModalOpen) {
    return null;
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);
    setSuccessResult(null);

    let payload: GenerateOrdersRequest;

    if (manualMode === 'exact') {
      const validationError = validateExactOrders(
        exactOrders,
        ordersConfig?.available_items,
      );
      if (validationError) {
        setErrorMessage(validationError);
        return;
      }

      payload = {
        mode: 'exact',
        exact_orders: sanitizeExactOrders(exactOrders),
      };
    } else {
      const numericCount = Number(count);
      const numericAvgItems = Number(avgItemsNeeded);
      const numericSimultaneous = Number(simultaneousItemsPicked);
      const numericAvgCases = Number(avgCasesPerItem);

      if (
        !Number.isFinite(numericCount) ||
        !Number.isInteger(numericCount) ||
        numericCount < 1
      ) {
        setErrorMessage('Order count must be an integer >= 1.');
        return;
      }
      if (!Number.isFinite(numericAvgItems) || numericAvgItems <= 0) {
        setErrorMessage('Avg SKUs per order must be greater than 0.');
        return;
      }
      if (
        !Number.isFinite(numericSimultaneous) ||
        !Number.isInteger(numericSimultaneous) ||
        numericSimultaneous < 1
      ) {
        setErrorMessage('Simultaneous items picked must be an integer >= 1.');
        return;
      }
      if (!Number.isFinite(numericAvgCases) || numericAvgCases <= 0) {
        setErrorMessage('Avg cases per SKU must be greater than 0.');
        return;
      }

      if (!hasAdvancedOverrides) {
        if (isExactStrategyName(ordersConfig?.strategy_name)) {
          payload = {
            count: numericCount,
            avg_items_needed: numericAvgItems,
            simultaneous_items_picked: numericSimultaneous,
            avg_cases_per_item: numericAvgCases,
            mode: 'statistical',
          };
        } else {
          payload = {
            count: numericCount,
            avg_items_needed: numericAvgItems,
            simultaneous_items_picked: numericSimultaneous,
            avg_cases_per_item: numericAvgCases,
          };
        }
      } else {
        let parsedLeadTime: number | undefined;
        if (plannedStartLeadTimeS.trim() !== '') {
          const val = Number(plannedStartLeadTimeS);
          if (!Number.isFinite(val) || val < 0) {
            setErrorMessage('Planned start lead time must be >= 0 seconds.');
            return;
          }
          parsedLeadTime = val;
        }

        let parsedSlackTime: number | undefined;
        if (stagingSlackTimeS.trim() !== '') {
          const val = Number(stagingSlackTimeS);
          if (!Number.isFinite(val) || val <= 0) {
            setErrorMessage('Staging slack time must be > 0 seconds.');
            return;
          }
          parsedSlackTime = val;
        }

        payload = {
          count: numericCount,
          avg_items_needed: numericAvgItems,
          simultaneous_items_picked: numericSimultaneous,
          avg_cases_per_item: numericAvgCases,
          mode: 'statistical',
          strategy_name: strategyName,
          sku_count_distribution: skuCountDistribution,
          cases_per_item_distribution: casesPerItemDistribution,
          ...(parsedLeadTime !== undefined
            ? { planned_start_lead_time_s: parsedLeadTime }
            : {}),
          ...(parsedSlackTime !== undefined
            ? { staging_slack_time_s: parsedSlackTime }
            : {}),
        };
      }
    }

    setIsSubmitting(true);
    try {
      const res = await generateOrders(payload);

      setSuccessResult({
        count: res.generated_count,
        pioNumbers: res.pio_numbers,
      });
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      setErrorMessage(message);
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSaveAutoConfig = async (
    req: UpdatePIOConfigRequest,
  ): Promise<PIOConfigResponse> => {
    if (!updateOrdersConfig) {
      throw new Error('Automatic wave configuration update is unavailable.');
    }
    return updateOrdersConfig(req);
  };

  const hasCustomStrategy = !STRATEGY_OPTIONS.some((opt) => opt.value === strategyName);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="order-generator-modal-title"
      data-testid="order-generator-modal-backdrop"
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
        {/* Header */}
        <div className="shrink-0 border-b border-slate-800 bg-slate-900/95">
          <div className="flex items-center justify-between px-6 py-4">
            <div className="flex items-center gap-3">
              <div className="p-2 bg-sky-950/60 border border-sky-500/30 rounded-lg text-sky-400">
                <Boxes className="w-5 h-5" />
              </div>
              <div>
                <h2
                  id="order-generator-modal-title"
                  className="text-sm font-semibold text-slate-100 tracking-wide"
                >
                  Generate Picking Orders (PIO Batch)
                </h2>
                <p className="text-xs text-slate-400 mt-0.5">
                  Configure stochastic arrival and line composition overrides for the next wave.
                </p>
              </div>
            </div>
            <button
              type="button"
              aria-label="Close modal"
              onClick={handleClose}
              className="p-1.5 rounded-lg text-slate-400 hover:text-slate-200 hover:bg-slate-800 transition"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          {/* Top-level Mode Tab Strip */}
          <div
            role="tablist"
            aria-label="Order generation tabs"
            className="flex items-center gap-2 px-6 pb-3"
          >
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'manual'}
              data-testid="tab-manual-batch"
              onClick={() => {
                setActiveTab('manual');
                setErrorMessage(null);
              }}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs transition ${
                activeTab === 'manual'
                  ? 'bg-sky-600/20 text-sky-300 border-sky-500/60 font-semibold'
                  : 'bg-slate-950/60 border-slate-800 text-slate-400 hover:text-slate-200 hover:bg-slate-800/70'
              }`}
            >
              <PlusCircle className="w-3.5 h-3.5" />
              <span>Manual Batch</span>
            </button>

            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'auto'}
              data-testid="tab-automatic-waves"
              onClick={() => {
                setActiveTab('auto');
                setErrorMessage(null);
              }}
              className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border text-xs transition ${
                activeTab === 'auto'
                  ? 'bg-sky-600/20 text-sky-300 border-sky-500/60 font-semibold'
                  : 'bg-slate-950/60 border-slate-800 text-slate-400 hover:text-slate-200 hover:bg-slate-800/70'
              }`}
            >
              <Repeat className="w-3.5 h-3.5" />
              <span>Automatic Waves</span>
              <span
                data-testid="auto-waves-status-dot"
                aria-hidden="true"
                className={`w-2 h-2 rounded-full ${
                  ordersConfig?.auto_generate_pios ? 'bg-emerald-400' : 'bg-amber-400'
                }`}
              />
            </button>
          </div>
        </div>

        {/* Scrollable Modal Body */}
        <div className="overflow-y-auto flex-1">
          {activeTab === 'auto' ? (
            <div className="p-6">
              <AutoWaveConfigPanel
                ordersConfig={ordersConfig ?? null}
                isLoading={Boolean(isLoadingOrdersConfig)}
                isSaving={Boolean(isUpdatingOrdersConfig)}
                onSave={handleSaveAutoConfig}
                onRefresh={() => {
                  if (activeProfileId) {
                    void fetchOrdersConfig?.();
                  }
                }}
                onCancel={handleClose}
              />
            </div>
          ) : successResult ? (
            <div className="p-6 flex flex-col gap-5">
              <div className="flex items-start gap-3 p-3.5 rounded-lg bg-emerald-950/40 border border-emerald-500/30">
                <CheckCircle2 className="w-5 h-5 text-emerald-400 shrink-0 mt-0.5" />
                <div className="flex-1">
                  <h3 className="text-sm font-semibold text-emerald-300">
                    Successfully Generated {successResult.count}{' '}
                    {successResult.count === 1 ? 'Picking Order' : 'Picking Orders'}
                  </h3>
                  <p className="text-xs text-slate-400 mt-0.5">
                    The order wave has been scheduled and staged in the simulation engine.
                  </p>
                </div>
              </div>

              <div className="space-y-2">
                <span className="text-xs font-semibold text-slate-300">
                  Generated PIO Numbers:
                </span>
                <div
                  data-testid="pio-badges"
                  className="flex flex-wrap gap-1.5 p-3 max-h-40 overflow-y-auto bg-slate-950/60 border border-slate-800 rounded-lg"
                >
                  {successResult.pioNumbers.map((pio) => (
                    <span
                      key={pio}
                      data-testid="pio-badge"
                      className="px-2.5 py-1 text-xs font-mono font-medium rounded bg-emerald-950/80 border border-emerald-500/40 text-emerald-300"
                    >
                      {pio}
                    </span>
                  ))}
                </div>
              </div>

              <div className="flex items-center justify-end gap-2.5 pt-3 border-t border-slate-800/80">
                <button
                  type="button"
                  onClick={() => setSuccessResult(null)}
                  className="px-3 py-1.5 text-xs text-slate-300 hover:text-slate-100 bg-slate-800 hover:bg-slate-700 border border-slate-700 rounded-lg transition"
                >
                  Generate More
                </button>
                <button
                  type="button"
                  onClick={handleClose}
                  className="px-4 py-1.5 text-xs font-semibold text-white bg-sky-600 hover:bg-sky-500 rounded-lg shadow-sm transition"
                >
                  Done
                </button>
              </div>
            </div>
          ) : (
            <form onSubmit={handleSubmit} className="p-6 flex flex-col gap-5">
              {/* Sub-mode Segmented Toggle */}
              <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-slate-800/80">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  Manual Wave Composition Mode
                </span>
                <div className="inline-flex items-center p-0.5 rounded-lg bg-slate-950 border border-slate-800">
                  <button
                    type="button"
                    data-testid="manual-mode-statistical"
                    aria-pressed={manualMode === 'statistical'}
                    onClick={() => {
                      setManualMode('statistical');
                      setErrorMessage(null);
                    }}
                    className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-md text-xs transition ${
                      manualMode === 'statistical'
                        ? 'bg-sky-600/20 text-sky-300 border border-sky-500/60 font-semibold'
                        : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/70 border border-transparent'
                    }`}
                  >
                    <Sliders className="w-3.5 h-3.5" />
                    <span>Statistical</span>
                  </button>
                  <button
                    type="button"
                    data-testid="manual-mode-exact"
                    aria-pressed={manualMode === 'exact'}
                    onClick={() => {
                      setManualMode('exact');
                      setErrorMessage(null);
                    }}
                    className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-md text-xs transition ${
                      manualMode === 'exact'
                        ? 'bg-sky-600/20 text-sky-300 border border-sky-500/60 font-semibold'
                        : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/70 border border-transparent'
                    }`}
                  >
                    <ListOrdered className="w-3.5 h-3.5" />
                    <span>Exact Orders</span>
                  </button>
                </div>
              </div>

              {/* Error Banner */}
              {errorMessage && (
                <div
                  role="alert"
                  data-testid="modal-error-banner"
                  className="flex items-start gap-2.5 p-3 rounded-lg bg-rose-950/60 border border-rose-500/40 text-rose-200 text-xs"
                >
                  <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
                  <div className="flex-1">
                    <span className="font-semibold block">Order Generation Failed</span>
                    <span className="text-rose-300/90">{errorMessage}</span>
                  </div>
                </div>
              )}

              {manualMode === 'statistical' ? (
                <>
                  {/* Field 1: count */}
                  <div className="space-y-2">
                    <div className="flex items-center justify-between">
                      <label
                        htmlFor="input-count"
                        className="text-xs font-semibold text-slate-300"
                      >
                        Order Count (PIOs)
                      </label>
                      <div className="flex items-center gap-1.5">
                        <input
                          id="input-count"
                          type="number"
                          min={1}
                          max={50}
                          step={1}
                          value={count}
                          onChange={(e) => setCount(Number(e.target.value))}
                          aria-label="Order Count (PIOs)"
                          className="w-16 px-2 py-1 text-right text-xs font-mono bg-slate-800 border border-slate-700 rounded text-slate-100 focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
                        />
                        <span className="text-xs text-slate-500 font-mono">orders</span>
                      </div>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="text-[10px] text-slate-500 font-mono">1</span>
                      <input
                        type="range"
                        min={1}
                        max={50}
                        step={1}
                        value={count}
                        onChange={(e) => setCount(Number(e.target.value))}
                        aria-label="Order Count slider"
                        className="flex-1 h-1.5 bg-slate-800 rounded-lg appearance-none cursor-pointer accent-sky-500"
                      />
                      <span className="text-[10px] text-slate-500 font-mono">50</span>
                    </div>
                  </div>

                  {/* Field 2: avg_items_needed */}
                  <div className="space-y-2">
                    <div className="flex items-center justify-between">
                      <label
                        htmlFor="input-avg-items-needed"
                        className="text-xs font-semibold text-slate-300"
                      >
                        Avg SKUs per Order
                      </label>
                      <div className="flex items-center gap-1.5">
                        <input
                          id="input-avg-items-needed"
                          type="number"
                          min={1.0}
                          max={20.0}
                          step={0.5}
                          value={avgItemsNeeded}
                          onChange={(e) => setAvgItemsNeeded(Number(e.target.value))}
                          aria-label="Avg SKUs per Order"
                          className="w-16 px-2 py-1 text-right text-xs font-mono bg-slate-800 border border-slate-700 rounded text-slate-100 focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
                        />
                        <span className="text-xs text-slate-500 font-mono">SKUs</span>
                      </div>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="text-[10px] text-slate-500 font-mono">1.0</span>
                      <input
                        type="range"
                        min={1.0}
                        max={20.0}
                        step={0.5}
                        value={avgItemsNeeded}
                        onChange={(e) => setAvgItemsNeeded(Number(e.target.value))}
                        aria-label="Avg SKUs per Order slider"
                        className="flex-1 h-1.5 bg-slate-800 rounded-lg appearance-none cursor-pointer accent-sky-500"
                      />
                      <span className="text-[10px] text-slate-500 font-mono">20.0</span>
                    </div>
                  </div>

                  {/* Field 3: simultaneous_items_picked */}
                  <div className="space-y-2">
                    <div className="flex items-center justify-between">
                      <label
                        htmlFor="input-simultaneous-items-picked"
                        className="text-xs font-semibold text-slate-300"
                      >
                        Simultaneous Items Picked
                      </label>
                      <div className="flex items-center gap-1.5">
                        <input
                          id="input-simultaneous-items-picked"
                          type="number"
                          min={1}
                          max={8}
                          step={1}
                          value={simultaneousItemsPicked}
                          onChange={(e) =>
                            setSimultaneousItemsPicked(Number(e.target.value))
                          }
                          aria-label="Simultaneous Items Picked"
                          className="w-16 px-2 py-1 text-right text-xs font-mono bg-slate-800 border border-slate-700 rounded text-slate-100 focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
                        />
                        <span className="text-xs text-slate-500 font-mono">items</span>
                      </div>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="text-[10px] text-slate-500 font-mono">1</span>
                      <input
                        type="range"
                        min={1}
                        max={8}
                        step={1}
                        value={simultaneousItemsPicked}
                        onChange={(e) =>
                          setSimultaneousItemsPicked(Number(e.target.value))
                        }
                        aria-label="Simultaneous Items Picked slider"
                        className="flex-1 h-1.5 bg-slate-800 rounded-lg appearance-none cursor-pointer accent-sky-500"
                      />
                      <span className="text-[10px] text-slate-500 font-mono">8</span>
                    </div>
                  </div>

                  {/* Field 4: avg_cases_per_item */}
                  <div className="space-y-2">
                    <div className="flex items-center justify-between">
                      <label
                        htmlFor="input-avg-cases-per-item"
                        className="text-xs font-semibold text-slate-300"
                      >
                        Avg Cases per SKU
                      </label>
                      <div className="flex items-center gap-1.5">
                        <input
                          id="input-avg-cases-per-item"
                          type="number"
                          min={1.0}
                          max={20.0}
                          step={0.5}
                          value={avgCasesPerItem}
                          onChange={(e) => setAvgCasesPerItem(Number(e.target.value))}
                          aria-label="Avg Cases per SKU"
                          className="w-16 px-2 py-1 text-right text-xs font-mono bg-slate-800 border border-slate-700 rounded text-slate-100 focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
                        />
                        <span className="text-xs text-slate-500 font-mono">cases</span>
                      </div>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="text-[10px] text-slate-500 font-mono">1.0</span>
                      <input
                        type="range"
                        min={1.0}
                        max={20.0}
                        step={0.5}
                        value={avgCasesPerItem}
                        onChange={(e) => setAvgCasesPerItem(Number(e.target.value))}
                        aria-label="Avg Cases per SKU slider"
                        className="flex-1 h-1.5 bg-slate-800 rounded-lg appearance-none cursor-pointer accent-sky-500"
                      />
                      <span className="text-[10px] text-slate-500 font-mono">20.0</span>
                    </div>
                  </div>

                  {/* Collapsible Advanced Strategy & Timing */}
                  <div className="pt-2 border-t border-slate-800/80 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <button
                        type="button"
                        aria-expanded={showAdvancedStatistical}
                        data-testid="toggle-advanced-statistical"
                        onClick={() => setShowAdvancedStatistical((prev) => !prev)}
                        className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-300 hover:text-slate-100 transition"
                      >
                        {showAdvancedStatistical ? (
                          <ChevronDown className="w-4 h-4 text-slate-400" />
                        ) : (
                          <ChevronRight className="w-4 h-4 text-slate-400" />
                        )}
                        <span>Advanced Strategy &amp; Timing</span>
                        {hasAdvancedOverrides && (
                          <span className="px-1.5 py-0.5 text-[10px] font-mono rounded bg-sky-950/70 border border-sky-500/30 text-sky-300">
                            Overrides Active
                          </span>
                        )}
                      </button>
                    </div>

                    {showAdvancedStatistical && (
                      <div
                        data-testid="advanced-statistical-panel"
                        className="p-3.5 rounded-lg bg-slate-950/60 border border-slate-800 space-y-3"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-800/80">
                          <span className="text-[11px] text-slate-400">
                            Override strategy, distribution family, or planning/slack windows for this batch.
                          </span>
                          <button
                            type="button"
                            data-testid="load-active-config-defaults-btn"
                            disabled={!ordersConfig}
                            onClick={handleLoadActiveConfigDefaults}
                            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] font-medium text-sky-300 hover:text-sky-200 transition disabled:opacity-40 disabled:cursor-not-allowed"
                          >
                            <Download className="w-3 h-3" />
                            <span>Load Active Config Defaults</span>
                          </button>
                        </div>

                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                          <div className="space-y-1 sm:col-span-2">
                            <label
                              htmlFor="manual-strategy-select"
                              className="block text-xs font-medium text-slate-300"
                            >
                              Strategy
                            </label>
                            <select
                              id="manual-strategy-select"
                              aria-label="Strategy"
                              value={strategyName}
                              onChange={(e) => {
                                setStrategyName(e.target.value);
                                setHasAdvancedOverrides(true);
                              }}
                              className="w-full px-2.5 py-1.5 bg-slate-800 border border-slate-700 rounded text-slate-100 text-xs font-mono focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
                            >
                              {STRATEGY_OPTIONS.map((opt) => (
                                <option key={opt.value} value={opt.value}>
                                  {opt.label}
                                </option>
                              ))}
                              {hasCustomStrategy && (
                                <option value={strategyName}>
                                  {strategyName} (Custom)
                                </option>
                              )}
                            </select>
                          </div>

                          <div className="space-y-1">
                            <label
                              htmlFor="manual-sku-count-dist"
                              className="block text-xs font-medium text-slate-300"
                            >
                              SKU Count Distribution
                            </label>
                            <select
                              id="manual-sku-count-dist"
                              aria-label="SKU Count Distribution"
                              value={skuCountDistribution}
                              onChange={(e) => {
                                setSkuCountDistribution(
                                  e.target.value as SKUCountDistribution,
                                );
                                setHasAdvancedOverrides(true);
                              }}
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
                              htmlFor="manual-cases-dist"
                              className="block text-xs font-medium text-slate-300"
                            >
                              Cases per SKU Distribution
                            </label>
                            <select
                              id="manual-cases-dist"
                              aria-label="Cases per SKU Distribution"
                              value={casesPerItemDistribution}
                              onChange={(e) => {
                                setCasesPerItemDistribution(
                                  e.target.value as CasesPerItemDistribution,
                                );
                                setHasAdvancedOverrides(true);
                              }}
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
                              htmlFor="manual-lead-time-input"
                              className="block text-xs font-medium text-slate-300"
                            >
                              Planned Start Lead Time (s)
                            </label>
                            <input
                              id="manual-lead-time-input"
                              type="number"
                              min={0}
                              step="any"
                              placeholder="Active config default"
                              aria-label="Planned Start Lead Time (s)"
                              value={plannedStartLeadTimeS}
                              onChange={(e) => {
                                setPlannedStartLeadTimeS(e.target.value);
                                setHasAdvancedOverrides(true);
                              }}
                              className="w-full px-2.5 py-1.5 bg-slate-800 border border-slate-700 rounded text-slate-100 text-xs font-mono focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
                            />
                          </div>

                          <div className="space-y-1">
                            <label
                              htmlFor="manual-slack-time-input"
                              className="block text-xs font-medium text-slate-300"
                            >
                              Staging Slack Time (s)
                            </label>
                            <input
                              id="manual-slack-time-input"
                              type="number"
                              min={1}
                              step="any"
                              placeholder="Active config default"
                              aria-label="Staging Slack Time (s)"
                              value={stagingSlackTimeS}
                              onChange={(e) => {
                                setStagingSlackTimeS(e.target.value);
                                setHasAdvancedOverrides(true);
                              }}
                              className="w-full px-2.5 py-1.5 bg-slate-800 border border-slate-700 rounded text-slate-100 text-xs font-mono focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
                            />
                          </div>
                        </div>
                      </div>
                    )}
                  </div>
                </>
              ) : (
                <div className="space-y-3">
                  {isLoadingOrdersConfig && !ordersConfig && (
                    <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-slate-950/60 border border-slate-800 text-xs text-slate-400">
                      <Loader2 className="w-3.5 h-3.5 animate-spin text-sky-400" />
                      <span>Loading profile SKU catalog and cubature constraints...</span>
                    </div>
                  )}
                  <ExactOrdersEditor
                    orders={exactOrders}
                    onChange={(nextOrders) => {
                      setExactOrders(nextOrders);
                      setErrorMessage(null);
                    }}
                    availableItems={ordersConfig?.available_items ?? []}
                    targetCubature={ordersConfig?.target_cubature ?? null}
                    minOrders={1}
                    testIdPrefix="manual-exact"
                  />
                </div>
              )}

              {/* Footer Buttons */}
              <div className="flex items-center justify-between pt-3 border-t border-slate-800/80 mt-2">
                <button
                  type="button"
                  onClick={handleReset}
                  className="flex items-center gap-1.5 text-xs text-slate-400 hover:text-slate-200 transition"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  <span>Reset to Defaults</span>
                </button>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={handleClose}
                    className="px-3 py-1.5 text-xs text-slate-300 hover:text-slate-100 bg-slate-800 hover:bg-slate-700 border border-slate-700 rounded-lg transition"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isSubmitting}
                    className="flex items-center gap-1.5 px-4 py-1.5 text-xs font-semibold text-white bg-sky-600 hover:bg-sky-500 disabled:opacity-50 disabled:cursor-not-allowed rounded-lg shadow transition"
                  >
                    {isSubmitting ? (
                      <>
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        <span>Generating...</span>
                      </>
                    ) : (
                      <>
                        <PlusCircle className="w-3.5 h-3.5" />
                        <span>Generate Wave</span>
                      </>
                    )}
                  </button>
                </div>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  );
};

export default OrderGeneratorModal;
