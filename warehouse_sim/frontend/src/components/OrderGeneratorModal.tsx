import React, { useState, useEffect } from 'react';
import {
  Boxes,
  X,
  AlertTriangle,
  CheckCircle2,
  Loader2,
  RotateCcw,
  PlusCircle,
} from 'lucide-react';
import { useSimStore } from '../store/useSimStore';

const DEFAULT_FORM_VALUES = {
  count: 5,
  avgItemsNeeded: 4.0,
  simultaneousItemsPicked: 2,
  avgCasesPerItem: 3.0,
};

export const OrderGeneratorModal: React.FC = () => {
  const { isOrderModalOpen, setOrderModalOpen, generateOrders } = useSimStore();

  const [count, setCount] = useState<number>(DEFAULT_FORM_VALUES.count);
  const [avgItemsNeeded, setAvgItemsNeeded] = useState<number>(
    DEFAULT_FORM_VALUES.avgItemsNeeded
  );
  const [simultaneousItemsPicked, setSimultaneousItemsPicked] = useState<number>(
    DEFAULT_FORM_VALUES.simultaneousItemsPicked
  );
  const [avgCasesPerItem, setAvgCasesPerItem] = useState<number>(
    DEFAULT_FORM_VALUES.avgCasesPerItem
  );

  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successResult, setSuccessResult] = useState<{
    count: number;
    pioNumbers: string[];
  } | null>(null);

  const handleClose = () => {
    setOrderModalOpen(false);
    setErrorMessage(null);
    setSuccessResult(null);
  };

  const handleReset = () => {
    setCount(DEFAULT_FORM_VALUES.count);
    setAvgItemsNeeded(DEFAULT_FORM_VALUES.avgItemsNeeded);
    setSimultaneousItemsPicked(DEFAULT_FORM_VALUES.simultaneousItemsPicked);
    setAvgCasesPerItem(DEFAULT_FORM_VALUES.avgCasesPerItem);
    setErrorMessage(null);
  };

  useEffect(() => {
    if (!isOrderModalOpen) {
      setErrorMessage(null);
      setSuccessResult(null);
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
  }, [isOrderModalOpen]);

  if (!isOrderModalOpen) {
    return null;
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);
    setSuccessResult(null);
    setIsSubmitting(true);

    try {
      const res = await generateOrders({
        count: Number(count),
        avg_items_needed: Number(avgItemsNeeded),
        simultaneous_items_picked: Number(simultaneousItemsPicked),
        avg_cases_per_item: Number(avgCasesPerItem),
      });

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
        className="bg-slate-900 border border-slate-700/80 rounded-xl shadow-2xl max-w-lg w-full flex flex-col overflow-hidden text-slate-100"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-800 bg-slate-900/90">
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

        {/* Modal Body / Views */}
        {successResult ? (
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
                    onChange={(e) => setSimultaneousItemsPicked(Number(e.target.value))}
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
                  onChange={(e) => setSimultaneousItemsPicked(Number(e.target.value))}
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
  );
};

export default OrderGeneratorModal;
