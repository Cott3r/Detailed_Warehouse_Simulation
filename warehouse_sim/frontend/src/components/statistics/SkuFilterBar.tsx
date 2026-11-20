import React from 'react';

export interface SkuFilterBarProps {
  testId: string;
  itemKeys: string[];
  selectedKeys: Set<string>;
  showTotal: boolean;
  currentByItem: Record<string, number>;
  unitLabel: string;
  totalValue: number;
  getColorForKey: (key: string, index: number) => string;
  onToggleTotal: () => void;
  onToggleItem: (key: string) => void;
  onSelectAll: () => void;
  onSelectNonZero: () => void;
  onSelectTop5: () => void;
  onClearItems: () => void;
}

/**
 * Interactive per-SKU filter pill bar with Total aggregate toggle and
 * All / Non-Zero / Top 5 / Clear quick presets supporting arbitrary dynamic SKU catalogs.
 */
export const SkuFilterBar: React.FC<SkuFilterBarProps> = ({
  testId,
  itemKeys,
  selectedKeys,
  showTotal,
  currentByItem,
  unitLabel,
  totalValue,
  getColorForKey,
  onToggleTotal,
  onToggleItem,
  onSelectAll,
  onSelectNonZero,
  onSelectTop5,
  onClearItems,
}) => {
  const safeTotal = Number.isFinite(totalValue) ? totalValue : 0;
  const trimmedUnit = unitLabel.trim();
  const totalText =
    trimmedUnit.length > 0
      ? `Total: ${safeTotal} ${trimmedUnit}`
      : `Total: ${safeTotal}`;

  const shownCount = itemKeys.reduce(
    (count, key) => (selectedKeys.has(key) ? count + 1 : count),
    0,
  );

  return (
    <div data-testid={testId} className="flex flex-col gap-2">
      {/* Toolbar: Total toggle, SKU count summary, and quick presets */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            data-testid={`${testId}-total-toggle`}
            aria-pressed={showTotal}
            onClick={onToggleTotal}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded border text-[11px] font-semibold transition-colors cursor-pointer ${
              showTotal
                ? 'border-sky-500/60 bg-sky-950/50 text-sky-200 hover:bg-sky-950/70'
                : 'border-slate-800 bg-slate-950/70 text-slate-400 hover:text-slate-200 hover:border-slate-700'
            }`}
          >
            <span
              className={`w-2 h-2 rounded-full shrink-0 ${
                showTotal ? 'bg-sky-400' : 'bg-slate-600'
              }`}
            />
            <span className="font-mono tabular-nums">{totalText}</span>
          </button>

          <span
            data-testid={`${testId}-summary`}
            className="font-mono tabular-nums text-[11px] text-slate-400"
          >
            {shownCount} / {itemKeys.length} SKUs shown
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-1">
          <button
            type="button"
            data-testid={`${testId}-preset-all`}
            onClick={onSelectAll}
            className="px-2 py-0.5 rounded border border-slate-700/80 bg-slate-900 hover:bg-slate-800 text-[10px] font-medium text-slate-300 transition-colors cursor-pointer"
          >
            All
          </button>
          <button
            type="button"
            data-testid={`${testId}-preset-nonzero`}
            onClick={onSelectNonZero}
            className="px-2 py-0.5 rounded border border-slate-700/80 bg-slate-900 hover:bg-slate-800 text-[10px] font-medium text-slate-300 transition-colors cursor-pointer"
          >
            Non-Zero
          </button>
          <button
            type="button"
            data-testid={`${testId}-preset-top5`}
            onClick={onSelectTop5}
            className="px-2 py-0.5 rounded border border-slate-700/80 bg-slate-900 hover:bg-slate-800 text-[10px] font-medium text-slate-300 transition-colors cursor-pointer"
          >
            Top 5
          </button>
          <button
            type="button"
            data-testid={`${testId}-preset-clear`}
            onClick={onClearItems}
            className="px-2 py-0.5 rounded border border-slate-800 bg-slate-950 hover:bg-slate-800 text-[10px] font-medium text-slate-400 hover:text-slate-200 transition-colors cursor-pointer"
          >
            Clear
          </button>
        </div>
      </div>

      {/* Responsive Scrollable / Wrapped SKU Pill Row */}
      <div
        data-testid={`${testId}-pills`}
        className="max-h-24 overflow-y-auto flex flex-wrap gap-1.5"
      >
        {itemKeys.length === 0 ? (
          <span
            data-testid={`${testId}-empty`}
            className="text-[11px] text-slate-500 italic py-0.5"
          >
            No per-item SKU records yet
          </span>
        ) : (
          itemKeys.map((key, index) => {
            const isSelected = selectedKeys.has(key);
            const color = getColorForKey(key, index);
            const rawCount = currentByItem[key];
            const count =
              typeof rawCount === 'number' && Number.isFinite(rawCount)
                ? rawCount
                : 0;

            return (
              <button
                key={key}
                type="button"
                data-testid={`${testId}-sku-${key}`}
                aria-pressed={isSelected}
                onClick={() => onToggleItem(key)}
                className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded border text-[11px] transition-colors cursor-pointer ${
                  isSelected
                    ? 'border-slate-600 bg-slate-800/90 text-slate-100 hover:border-slate-500'
                    : 'border-slate-800/90 bg-slate-950/60 text-slate-500 hover:text-slate-300 hover:border-slate-700'
                }`}
              >
                <span
                  className="w-2 h-2 rounded-full shrink-0"
                  style={{
                    backgroundColor: color,
                    opacity: isSelected ? 1 : 0.35,
                  }}
                />
                <span className="font-mono">{key}</span>
                <span className="font-mono tabular-nums text-[10px] px-1 rounded bg-slate-950/80 text-slate-300">
                  {count}
                </span>
              </button>
            );
          })
        )}
      </div>
    </div>
  );
};

export default SkuFilterBar;
