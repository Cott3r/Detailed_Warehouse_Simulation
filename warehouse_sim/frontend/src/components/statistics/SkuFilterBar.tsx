import React, { useEffect, useMemo, useRef, useState } from 'react';
import type { AvailableCatalogItem } from '../../types/warehouse';

const MAX_VISIBLE_PILLS = 50;
const MAX_SERVER_RESULTS = 15;
const SERVER_SEARCH_DEBOUNCE_MS = 200;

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
  totalSkuCount?: number;
  isCatalogTruncated?: boolean;
  skuDescriptions?: Record<string, string>;
  onServerSearch?: (query: string) => Promise<AvailableCatalogItem[]> | void;
  serverResults?: AvailableCatalogItem[];
  onPinServerSku?: (sku: string) => void;
  isSearchingServer?: boolean;
}

/**
 * Interactive per-SKU filter pill bar with Total aggregate toggle and
 * All / Non-Zero / Top 5 / Clear quick presets supporting arbitrary dynamic SKU catalogs,
 * plus bounded pill search and server-side catalog lookup on large/truncated catalogs.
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
  totalSkuCount,
  isCatalogTruncated = false,
  skuDescriptions,
  onServerSearch,
  serverResults,
  onPinServerSku,
  isSearchingServer = false,
}) => {
  const [searchTerm, setSearchTerm] = useState('');
  const [internalServerResults, setInternalServerResults] = useState<
    AvailableCatalogItem[]
  >([]);
  const [internalSearching, setInternalSearching] = useState(false);
  const searchSeqRef = useRef(0);

  const isLargeOrTruncated =
    itemKeys.length > MAX_VISIBLE_PILLS ||
    Boolean(isCatalogTruncated) ||
    (totalSkuCount ?? 0) > MAX_VISIBLE_PILLS;

  const itemIndexMap = useMemo(() => {
    const map = new Map<string, number>();
    itemKeys.forEach((key, index) => map.set(key, index));
    return map;
  }, [itemKeys]);

  const itemKeysSet = useMemo(() => new Set(itemKeys), [itemKeys]);

  useEffect(() => {
    if (!isLargeOrTruncated || !onServerSearch) {
      searchSeqRef.current += 1;
      setInternalServerResults([]);
      setInternalSearching(false);
      return;
    }

    const trimmed = searchTerm.trim();
    if (trimmed.length < 2) {
      searchSeqRef.current += 1;
      setInternalServerResults([]);
      setInternalSearching(false);
      return;
    }

    const seq = ++searchSeqRef.current;
    const timer = window.setTimeout(() => {
      setInternalSearching(true);
      Promise.resolve(onServerSearch(trimmed))
        .then((res) => {
          if (seq === searchSeqRef.current) {
            if (Array.isArray(res)) {
              setInternalServerResults(res);
            }
            setInternalSearching(false);
          }
        })
        .catch(() => {
          if (seq === searchSeqRef.current) {
            setInternalServerResults([]);
            setInternalSearching(false);
          }
        });
    }, SERVER_SEARCH_DEBOUNCE_MS);

    return () => {
      window.clearTimeout(timer);
    };
  }, [isLargeOrTruncated, onServerSearch, searchTerm]);

  const visiblePills = useMemo(() => {
    if (!isLargeOrTruncated) {
      return itemKeys;
    }
    const q = searchTerm.trim().toLowerCase();
    const matching =
      q.length === 0
        ? itemKeys
        : itemKeys.filter((key) => {
            if (key.toLowerCase().includes(q)) {
              return true;
            }
            const desc = skuDescriptions?.[key];
            return typeof desc === 'string' && desc.toLowerCase().includes(q);
          });

    const selectedFirst: string[] = [];
    const unselectedRest: string[] = [];
    for (const key of matching) {
      if (selectedKeys.has(key)) {
        selectedFirst.push(key);
      } else {
        unselectedRest.push(key);
      }
    }
    return [...selectedFirst, ...unselectedRest].slice(0, MAX_VISIBLE_PILLS);
  }, [isLargeOrTruncated, itemKeys, searchTerm, selectedKeys, skuDescriptions]);

  const activeServerChips = useMemo(() => {
    if (!isLargeOrTruncated || searchTerm.trim().length < 2) {
      return [];
    }
    const raw = serverResults ?? internalServerResults;
    return raw
      .filter((item) => !itemKeysSet.has(item.item_number))
      .slice(0, MAX_SERVER_RESULTS);
  }, [
    isLargeOrTruncated,
    searchTerm,
    serverResults,
    internalServerResults,
    itemKeysSet,
  ]);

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
  const totalCatalogCount = totalSkuCount ?? itemKeys.length;
  const effectiveSearching = isSearchingServer || internalSearching;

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

      {/* Bounded Search Bar & Status Caption for >50 or Truncated Catalogs */}
      {isLargeOrTruncated && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 flex-1 min-w-[200px]">
            <input
              type="search"
              data-testid={`${testId}-search`}
              aria-label="Search SKU"
              placeholder="Search SKU..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="w-full max-w-xs px-2.5 py-1 rounded border border-slate-700 bg-slate-950 text-xs font-mono text-slate-200 placeholder:text-slate-500 focus:outline-none focus:border-sky-500"
            />
            {effectiveSearching && (
              <span
                data-testid={`${testId}-server-searching`}
                className="text-[11px] font-mono text-sky-300 whitespace-nowrap"
              >
                Searching catalog...
              </span>
            )}
          </div>
          <span
            data-testid={`${testId}-truncation-badge`}
            className="font-mono text-[11px] text-amber-300/90 bg-amber-950/30 border border-amber-800/40 px-2 py-0.5 rounded"
          >
            Showing {visiblePills.length} of {totalCatalogCount} SKUs — search to filter
          </span>
        </div>
      )}

      {/* Responsive Scrollable / Wrapped SKU Pill Row */}
      <div
        data-testid={`${testId}-pills`}
        className="max-h-24 overflow-y-auto flex flex-wrap gap-1.5"
      >
        {visiblePills.length === 0 ? (
          <span
            data-testid={`${testId}-empty`}
            className="text-[11px] text-slate-500 italic py-0.5"
          >
            {isLargeOrTruncated && searchTerm.trim().length > 0
              ? 'No loaded SKU pills match filter — select a catalog match below if available'
              : 'No per-item SKU records yet'}
          </span>
        ) : (
          visiblePills.map((key) => {
            const originalIndex = itemIndexMap.get(key) ?? 0;
            const isSelected = selectedKeys.has(key);
            const color = getColorForKey(key, originalIndex);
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

      {/* Server-Backed Quick-Add SKU Hits (for non-Top-N SKUs in Truncated Catalogs) */}
      {isLargeOrTruncated && activeServerChips.length > 0 && (
        <div
          data-testid={`${testId}-server-results`}
          className="flex flex-wrap items-center gap-1.5 pt-1 border-t border-slate-800/70"
        >
          <span className="text-[10px] font-mono uppercase tracking-wider text-slate-400">
            Catalog Matches:
          </span>
          {activeServerChips.map((item) => (
            <button
              key={`server-${item.item_number}`}
              type="button"
              data-testid={`${testId}-server-sku-${item.item_number}`}
              onClick={() => onPinServerSku?.(item.item_number)}
              className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded border border-sky-700/60 bg-sky-950/40 hover:bg-sky-900/50 text-[11px] text-sky-200 transition-colors cursor-pointer"
            >
              <span className="font-mono font-semibold">+ {item.item_number}</span>
              {item.name && (
                <span className="text-[10px] text-slate-300 truncate max-w-[140px]">
                  {item.name}
                </span>
              )}
              <span className="font-mono text-[9px] px-1 rounded bg-slate-900/90 text-slate-400">
                {item.abc_class}
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
};

export default SkuFilterBar;
