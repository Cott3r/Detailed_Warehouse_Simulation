import React, { useEffect, useId, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  Copy,
  Loader2,
  Package,
  Plus,
  Search,
  Trash2,
} from 'lucide-react';
import type {
  AvailableCatalogItem,
  ExactOrderLineSpec,
  ExactOrderSpec,
  TargetCubatureSummary,
} from '../../types/warehouse';
import {
  cloneExactOrder,
  createEmptyExactOrder,
  createEmptyOrderLine,
  estimateExactOrderCubature,
  validateExactOrders,
} from '../../utils/orderBuilder';

const COMBOBOX_MAX_OPTIONS = 50;
const COMBOBOX_THRESHOLD = 100;

export interface ExactOrdersEditorProps {
  orders: ExactOrderSpec[];
  onChange: (nextOrders: ExactOrderSpec[]) => void;
  availableItems: AvailableCatalogItem[];
  targetCubature: TargetCubatureSummary | null;
  minOrders?: number;
  testIdPrefix?: string;
  addOrderLabel?: string;
  catalogTotalCount?: number;
  catalogIsTruncated?: boolean;
  knownCatalogItems?: Record<string, AvailableCatalogItem>;
  onSearchCatalog?: (query: string) => Promise<AvailableCatalogItem[]>;
}

type OptionalOverrideField =
  | 'simultaneous_items_picked'
  | 'planned_start_lead_time_s'
  | 'staging_slack_time_s';

function formatCatalogOptionLabel(item: AvailableCatalogItem): string {
  return `${item.item_number} — ${item.name} (${item.abc_class} · ${item.cases_per_layer}/lyr · ${item.weight_kg_per_case}kg)`;
}

interface SearchableSkuComboboxProps {
  ariaLabel: string;
  value: string;
  onChange: (nextSku: string, resolvedItem?: AvailableCatalogItem) => void;
  availableItems: AvailableCatalogItem[];
  knownCatalogMap: Record<string, AvailableCatalogItem>;
  catalogIsTruncated: boolean;
  onSearchCatalog?: (query: string) => Promise<AvailableCatalogItem[]>;
}

const SearchableSkuCombobox: React.FC<SearchableSkuComboboxProps> = ({
  ariaLabel,
  value,
  onChange,
  availableItems,
  knownCatalogMap,
  catalogIsTruncated,
  onSearchCatalog,
}) => {
  const listboxId = useId();
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [isOpen, setIsOpen] = useState(false);
  const [queryText, setQueryText] = useState(value);
  const [isTyping, setIsTyping] = useState(false);
  const [serverHits, setServerHits] = useState<AvailableCatalogItem[]>([]);
  const [isSearching, setIsSearching] = useState(false);
  const searchSeqRef = useRef(0);

  useEffect(() => {
    if (!isTyping) {
      setQueryText(value);
    }
  }, [value, isTyping]);

  useEffect(() => {
    if (!isOpen) return;
    const handlePointerDownOutside = (event: MouseEvent) => {
      if (
        containerRef.current &&
        !containerRef.current.contains(event.target as Node)
      ) {
        setIsOpen(false);
        setIsTyping(false);
      }
    };
    document.addEventListener('mousedown', handlePointerDownOutside);
    return () => {
      document.removeEventListener('mousedown', handlePointerDownOutside);
    };
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen || !isTyping || !catalogIsTruncated || !onSearchCatalog) {
      return;
    }
    const trimmed = queryText.trim();
    const seq = ++searchSeqRef.current;
    setIsSearching(true);
    const timer = window.setTimeout(() => {
      void Promise.resolve(onSearchCatalog(trimmed))
        .then((items) => {
          if (seq === searchSeqRef.current && Array.isArray(items)) {
            setServerHits(items);
          }
        })
        .catch(() => {
          // Ignore transient lookup errors
        })
        .finally(() => {
          if (seq === searchSeqRef.current) {
            setIsSearching(false);
          }
        });
    }, 200);

    return () => {
      window.clearTimeout(timer);
    };
  }, [isOpen, isTyping, queryText, catalogIsTruncated, onSearchCatalog]);

  const combinedPool = useMemo(() => {
    const bySku = new Map<string, AvailableCatalogItem>();
    for (const item of availableItems) {
      bySku.set(item.item_number, item);
    }
    for (const item of Object.values(knownCatalogMap)) {
      if (item && typeof item.item_number === 'string') {
        bySku.set(item.item_number, item);
      }
    }
    for (const item of serverHits) {
      if (item && typeof item.item_number === 'string') {
        bySku.set(item.item_number, item);
      }
    }
    return Array.from(bySku.values());
  }, [availableItems, knownCatalogMap, serverHits]);

  const visibleOptions = useMemo(() => {
    const q = isTyping ? queryText.trim().toLowerCase() : '';
    if (!q) {
      return combinedPool.slice(0, COMBOBOX_MAX_OPTIONS);
    }

    const filtered: AvailableCatalogItem[] = [];
    for (const item of serverHits) {
      if (
        item.item_number.toLowerCase().includes(q) ||
        item.name.toLowerCase().includes(q)
      ) {
        filtered.push(item);
        if (filtered.length >= COMBOBOX_MAX_OPTIONS) {
          return filtered;
        }
      }
    }
    const seen = new Set(filtered.map((item) => item.item_number));
    for (const item of combinedPool) {
      if (seen.has(item.item_number)) continue;
      if (
        item.item_number.toLowerCase().includes(q) ||
        item.name.toLowerCase().includes(q)
      ) {
        filtered.push(item);
        if (filtered.length >= COMBOBOX_MAX_OPTIONS) {
          break;
        }
      }
    }
    return filtered;
  }, [isTyping, queryText, combinedPool, serverHits]);

  const resolvedSelected = knownCatalogMap[value] ??
    availableItems.find((item) => item.item_number === value);

  const handleSelectOption = (item: AvailableCatalogItem) => {
    setQueryText(item.item_number);
    setIsTyping(false);
    setIsOpen(false);
    onChange(item.item_number, item);
  };

  return (
    <div ref={containerRef} className="relative w-full">
      <div className="relative">
        <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
        <input
          type="text"
          role="combobox"
          aria-label={ariaLabel}
          aria-expanded={isOpen}
          aria-controls={listboxId}
          aria-autocomplete="list"
          value={queryText}
          placeholder="Search SKU or item name..."
          onFocus={() => setIsOpen(true)}
          onChange={(e) => {
            const nextVal = e.target.value;
            setQueryText(nextVal);
            setIsTyping(true);
            setIsOpen(true);
            const exactMatch = combinedPool.find(
              (item) => item.item_number === nextVal.trim(),
            );
            onChange(nextVal, exactMatch);
          }}
          onKeyDown={(e) => {
            if (e.key === 'Escape') {
              setIsOpen(false);
              setIsTyping(false);
            } else if (e.key === 'Enter' && isOpen && visibleOptions.length > 0) {
              e.preventDefault();
              handleSelectOption(visibleOptions[0]);
            }
          }}
          className="w-full pl-8 pr-7 py-1.5 bg-slate-800 border border-slate-700 rounded text-slate-100 text-xs font-mono focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
        />
        {isSearching ? (
          <Loader2 className="w-3.5 h-3.5 text-sky-400 animate-spin absolute right-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
        ) : (
          <ChevronDown className="w-3.5 h-3.5 text-slate-400 absolute right-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
        )}
      </div>

      {!isOpen && resolvedSelected && (
        <div className="mt-0.5 text-[10px] font-mono text-slate-400 truncate">
          {resolvedSelected.name} ({resolvedSelected.abc_class} ·{' '}
          {resolvedSelected.cases_per_layer}/lyr ·{' '}
          {resolvedSelected.weight_kg_per_case}kg)
        </div>
      )}

      {isOpen && (
        <ul
          id={listboxId}
          role="listbox"
          aria-label={`${ariaLabel} options`}
          className="absolute z-40 mt-1 w-full max-h-52 overflow-y-auto rounded-md border border-slate-700 bg-slate-900 shadow-xl divide-y divide-slate-800/80"
        >
          {visibleOptions.length === 0 ? (
            <li className="px-3 py-2 text-[11px] font-mono text-slate-400">
              {isSearching
                ? 'Searching catalog...'
                : 'No matching SKUs found'}
            </li>
          ) : (
            visibleOptions.map((item) => {
              const isSelected = item.item_number === value;
              return (
                <li
                  key={item.item_number}
                  role="option"
                  aria-selected={isSelected}
                  onMouseDown={(e) => {
                    e.preventDefault();
                    handleSelectOption(item);
                  }}
                  onClick={() => handleSelectOption(item)}
                  className={`px-2.5 py-1.5 text-xs font-mono cursor-pointer transition-colors ${
                    isSelected
                      ? 'bg-sky-950/80 text-sky-200 font-semibold'
                      : 'text-slate-200 hover:bg-slate-800'
                  }`}
                >
                  {formatCatalogOptionLabel(item)}
                </li>
              );
            })
          )}
        </ul>
      )}
    </div>
  );
};

export const ExactOrdersEditor: React.FC<ExactOrdersEditorProps> = ({
  orders,
  onChange,
  availableItems,
  targetCubature,
  minOrders = 1,
  testIdPrefix = 'exact-editor',
  addOrderLabel = 'Add Order',
  catalogTotalCount,
  catalogIsTruncated = false,
  knownCatalogItems,
  onSearchCatalog,
}) => {
  const [expandedOverrides, setExpandedOverrides] = useState<Record<number, boolean>>(
    {},
  );
  const [localKnownItems, setLocalKnownItems] = useState<
    Record<string, AvailableCatalogItem>
  >({});

  const mergedKnownCatalogItems = useMemo(() => {
    const merged: Record<string, AvailableCatalogItem> = {
      ...localKnownItems,
      ...(knownCatalogItems ?? {}),
    };
    for (const item of availableItems) {
      merged[item.item_number] = item;
    }
    return merged;
  }, [availableItems, knownCatalogItems, localKnownItems]);

  const catalogOptions = useMemo(
    () => ({
      knownCatalogItems: mergedKnownCatalogItems,
      catalogIsTruncated,
    }),
    [mergedKnownCatalogItems, catalogIsTruncated],
  );

  const useSearchableCombobox =
    Boolean(catalogIsTruncated) ||
    availableItems.length > COMBOBOX_THRESHOLD ||
    (typeof catalogTotalCount === 'number' &&
      catalogTotalCount > COMBOBOX_THRESHOLD);

  const catalogSet = useMemo(
    () =>
      new Set([
        ...availableItems.map((item) => item.item_number),
        ...Object.keys(mergedKnownCatalogItems),
      ]),
    [availableItems, mergedKnownCatalogItems],
  );

  const handleSearchCatalogWithCache = useMemo(() => {
    if (!onSearchCatalog) return undefined;
    return async (query: string): Promise<AvailableCatalogItem[]> => {
      const results = await onSearchCatalog(query);
      if (Array.isArray(results) && results.length > 0) {
        setLocalKnownItems((prev) => {
          const next = { ...prev };
          for (const item of results) {
            if (item && typeof item.item_number === 'string') {
              next[item.item_number] = item;
            }
          }
          return next;
        });
      }
      return results;
    };
  }, [onSearchCatalog]);

  const isOverridesExpanded = (orderIndex: number, order: ExactOrderSpec): boolean => {
    if (expandedOverrides[orderIndex] !== undefined) {
      return expandedOverrides[orderIndex];
    }
    return (
      order.simultaneous_items_picked != null ||
      order.planned_start_lead_time_s != null ||
      order.staging_slack_time_s != null
    );
  };

  const toggleOverrides = (orderIndex: number, order: ExactOrderSpec) => {
    const currentlyExpanded = isOverridesExpanded(orderIndex, order);
    setExpandedOverrides((prev) => ({
      ...prev,
      [orderIndex]: !currentlyExpanded,
    }));
  };

  const handleAddOrder = () => {
    onChange([...orders, createEmptyExactOrder(availableItems)]);
  };

  const handleDuplicateOrder = (orderIndex: number) => {
    const duplicate = cloneExactOrder(orders[orderIndex]);
    const nextOrders = [
      ...orders.slice(0, orderIndex + 1),
      duplicate,
      ...orders.slice(orderIndex + 1),
    ];
    setExpandedOverrides((prev) => {
      const nextExpanded: Record<number, boolean> = {};
      for (const [key, val] of Object.entries(prev)) {
        const idx = Number(key);
        if (idx <= orderIndex) {
          nextExpanded[idx] = val;
        } else {
          nextExpanded[idx + 1] = val;
        }
      }
      if (prev[orderIndex] !== undefined) {
        nextExpanded[orderIndex + 1] = prev[orderIndex];
      }
      return nextExpanded;
    });
    onChange(nextOrders);
  };

  const handleRemoveOrder = (orderIndex: number) => {
    if (orders.length <= minOrders) {
      return;
    }
    const nextOrders = orders.filter((_, idx) => idx !== orderIndex);
    setExpandedOverrides((prev) => {
      const nextExpanded: Record<number, boolean> = {};
      for (const [key, val] of Object.entries(prev)) {
        const idx = Number(key);
        if (idx < orderIndex) {
          nextExpanded[idx] = val;
        } else if (idx > orderIndex) {
          nextExpanded[idx - 1] = val;
        }
      }
      return nextExpanded;
    });
    onChange(nextOrders);
  };

  const handleUpdateLine = (
    orderIndex: number,
    lineIndex: number,
    patch: Partial<ExactOrderLineSpec>,
  ) => {
    const nextOrders = orders.map((order, idx) => {
      if (idx !== orderIndex) {
        return order;
      }
      return {
        ...order,
        lines: order.lines.map((line, lIdx) =>
          lIdx === lineIndex ? { ...line, ...patch } : line,
        ),
      };
    });
    onChange(nextOrders);
  };

  const handleCasesChange = (
    orderIndex: number,
    lineIndex: number,
    rawValue: string,
  ) => {
    if (rawValue === '') {
      handleUpdateLine(orderIndex, lineIndex, { cases_needed: 0 });
      return;
    }
    const parsed = Number.parseInt(rawValue, 10);
    handleUpdateLine(orderIndex, lineIndex, {
      cases_needed: Number.isFinite(parsed) ? Math.max(0, parsed) : 0,
    });
  };

  const handleAddLine = (orderIndex: number) => {
    const nextOrders = orders.map((order, idx) => {
      if (idx !== orderIndex) {
        return order;
      }
      return {
        ...order,
        lines: [...order.lines, createEmptyOrderLine(availableItems)],
      };
    });
    onChange(nextOrders);
  };

  const handleRemoveLine = (orderIndex: number, lineIndex: number) => {
    const targetOrder = orders[orderIndex];
    if (!targetOrder || targetOrder.lines.length <= 1) {
      return;
    }
    const nextOrders = orders.map((order, idx) => {
      if (idx !== orderIndex) {
        return order;
      }
      return {
        ...order,
        lines: order.lines.filter((_, lIdx) => lIdx !== lineIndex),
      };
    });
    onChange(nextOrders);
  };

  const handleOverrideChange = (
    orderIndex: number,
    field: OptionalOverrideField,
    rawValue: string,
    integerOnly: boolean,
  ) => {
    const nextOrders = orders.map((order, idx) => {
      if (idx !== orderIndex) {
        return order;
      }
      const nextOrder = cloneExactOrder(order);
      if (rawValue.trim() === '') {
        delete nextOrder[field];
        return nextOrder;
      }
      const parsed = integerOnly ? Number.parseInt(rawValue, 10) : Number(rawValue);
      if (!Number.isFinite(parsed)) {
        delete nextOrder[field];
        return nextOrder;
      }
      nextOrder[field] = parsed;
      return nextOrder;
    });
    onChange(nextOrders);
  };

  return (
    <div data-testid={testIdPrefix} className="space-y-3">
      {orders.length === 0 ? (
        <div className="p-4 rounded-lg bg-slate-950/60 border border-dashed border-slate-700 text-center space-y-2">
          <p className="text-xs text-slate-400">
            No exact picking orders defined yet. Click &ldquo;{addOrderLabel}&rdquo; to build one.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {orders.map((order, orderIndex) => {
            const cubature = estimateExactOrderCubature(
              order,
              availableItems,
              targetCubature,
              catalogOptions,
            );
            const orderValidationError = validateExactOrders(
              [order],
              availableItems,
              catalogOptions,
            );
            const hasOverflow = cubature.exceedsVolume || cubature.exceedsWeight;
            const overridesOpen = isOverridesExpanded(orderIndex, order);
            const hasActiveOverrides =
              order.simultaneous_items_picked != null ||
              order.planned_start_lead_time_s != null ||
              order.staging_slack_time_s != null;

            return (
              <div
                key={orderIndex}
                data-testid={`${testIdPrefix}-order-${orderIndex}`}
                className="p-3.5 rounded-lg bg-slate-950/60 border border-slate-800 space-y-3"
              >
                {/* Order Card Header */}
                <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-800/80">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded bg-sky-950/70 border border-sky-500/30 text-sky-300 text-[11px] font-mono font-semibold">
                      <Package className="w-3 h-3" />
                      Order #{orderIndex + 1}
                    </span>

                    <span className="text-[11px] font-mono text-slate-300">
                      {cubature.totalCases} {cubature.totalCases === 1 ? 'case' : 'cases'}
                    </span>

                    <span
                      data-testid={`${testIdPrefix}-order-${orderIndex}-cubature`}
                      className={`px-2 py-0.5 rounded border text-[11px] font-mono ${
                        hasOverflow
                          ? 'bg-amber-950/60 border-amber-500/40 text-amber-300'
                          : 'bg-slate-900 border-slate-700/80 text-slate-300'
                      }`}
                    >
                      {targetCubature
                        ? `Vol: ${cubature.totalVolumeM3.toFixed(2)}/${targetCubature.max_load_volume_m3.toFixed(2)} m³ · Wt: ${cubature.totalWeightKg.toFixed(1)}/${targetCubature.max_weight_kg.toFixed(1)} kg`
                        : `Vol: ${cubature.totalVolumeM3.toFixed(2)} m³ · Wt: ${cubature.totalWeightKg.toFixed(1)} kg`}
                    </span>
                  </div>

                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      aria-label={`Duplicate order ${orderIndex + 1}`}
                      onClick={() => handleDuplicateOrder(orderIndex)}
                      title="Duplicate order"
                      className="p-1.5 rounded text-slate-400 hover:text-sky-300 hover:bg-slate-800 border border-transparent hover:border-slate-700 transition"
                    >
                      <Copy className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      aria-label={`Remove order ${orderIndex + 1}`}
                      disabled={orders.length <= minOrders}
                      onClick={() => handleRemoveOrder(orderIndex)}
                      title="Remove order"
                      className="p-1.5 rounded text-slate-400 hover:text-rose-300 hover:bg-rose-950/50 border border-transparent hover:border-rose-500/30 transition disabled:opacity-35 disabled:pointer-events-none"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>

                {/* Cubature Overflow Warning */}
                {hasOverflow && (
                  <div
                    role="status"
                    data-testid={`${testIdPrefix}-order-${orderIndex}-overflow-warning`}
                    className="flex items-center gap-2 px-2.5 py-1.5 rounded bg-amber-950/50 border border-amber-500/40 text-amber-200 text-[11px]"
                  >
                    <AlertTriangle className="w-3.5 h-3.5 text-amber-400 shrink-0" />
                    <span>
                      Exceeds single pallet ({cubature.estimatedPallets} pallets est.) — backend
                      splits unless overflow rejected
                    </span>
                  </div>
                )}

                {/* Unknown SKU Warning when catalog exists */}
                {(availableItems.length > 0 ||
                  Object.keys(mergedKnownCatalogItems).length > 0) &&
                  (cubature.unknownSkus.length > 0 ||
                    (orderValidationError !== null &&
                      orderValidationError.includes('Unknown SKU'))) && (
                    <div className="flex items-center gap-2 px-2.5 py-1.5 rounded bg-rose-950/50 border border-rose-500/40 text-rose-200 text-[11px]">
                      <AlertTriangle className="w-3.5 h-3.5 text-rose-400 shrink-0" />
                      <span>
                        Unlisted SKU(s) not in profile catalog:{' '}
                        {cubature.unknownSkus.join(', ')}
                      </span>
                    </div>
                  )}

                {/* SKU Lines */}
                <div className="space-y-2">
                  <div className="grid grid-cols-[minmax(0,1fr)_5.5rem_2rem] gap-2 text-[10px] font-semibold uppercase tracking-wider text-slate-400 px-0.5">
                    <span>
                      SKU Item
                      {typeof catalogTotalCount === 'number' &&
                      catalogTotalCount > COMBOBOX_THRESHOLD
                        ? ` (${catalogTotalCount.toLocaleString()} catalog SKUs)`
                        : ''}
                    </span>
                    <span className="text-right">Cases</span>
                    <span className="sr-only">Actions</span>
                  </div>

                  {order.lines.map((line, lineIndex) => {
                    const hasUnlistedSelection =
                      !catalogIsTruncated &&
                      availableItems.length > 0 &&
                      line.item_number.trim() !== '' &&
                      !catalogSet.has(line.item_number);

                    return (
                      <div
                        key={lineIndex}
                        className="grid grid-cols-[minmax(0,1fr)_5.5rem_2rem] gap-2 items-center"
                      >
                        {useSearchableCombobox ? (
                          <SearchableSkuCombobox
                            ariaLabel={`Order ${orderIndex + 1} Line ${lineIndex + 1} SKU`}
                            value={line.item_number}
                            onChange={(nextSku, resolvedItem) => {
                              if (resolvedItem) {
                                setLocalKnownItems((prev) => ({
                                  ...prev,
                                  [resolvedItem.item_number]: resolvedItem,
                                }));
                              }
                              handleUpdateLine(orderIndex, lineIndex, {
                                item_number: nextSku,
                              });
                            }}
                            availableItems={availableItems}
                            knownCatalogMap={mergedKnownCatalogItems}
                            catalogIsTruncated={Boolean(catalogIsTruncated)}
                            onSearchCatalog={handleSearchCatalogWithCache}
                          />
                        ) : availableItems.length > 0 ? (
                          <select
                            aria-label={`Order ${orderIndex + 1} Line ${lineIndex + 1} SKU`}
                            value={line.item_number}
                            onChange={(e) =>
                              handleUpdateLine(orderIndex, lineIndex, {
                                item_number: e.target.value,
                              })
                            }
                            className="w-full px-2.5 py-1.5 bg-slate-800 border border-slate-700 rounded text-slate-100 text-xs font-mono focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
                          >
                            {line.item_number === '' && (
                              <option value="">Select SKU...</option>
                            )}
                            {hasUnlistedSelection && (
                              <option value={line.item_number}>
                                {line.item_number} (unlisted SKU)
                              </option>
                            )}
                            {availableItems.map((item) => (
                              <option key={item.item_number} value={item.item_number}>
                                {formatCatalogOptionLabel(item)}
                              </option>
                            ))}
                          </select>
                        ) : (
                          <input
                            type="text"
                            aria-label={`Order ${orderIndex + 1} Line ${lineIndex + 1} SKU`}
                            placeholder="e.g. SKU-1001"
                            value={line.item_number}
                            onChange={(e) =>
                              handleUpdateLine(orderIndex, lineIndex, {
                                item_number: e.target.value,
                              })
                            }
                            className="w-full px-2.5 py-1.5 bg-slate-800 border border-slate-700 rounded text-slate-100 text-xs font-mono focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
                          />
                        )}

                        <input
                          type="number"
                          min={1}
                          step={1}
                          aria-label={`Order ${orderIndex + 1} Line ${lineIndex + 1} Cases`}
                          value={line.cases_needed > 0 ? line.cases_needed : ''}
                          onChange={(e) =>
                            handleCasesChange(orderIndex, lineIndex, e.target.value)
                          }
                          className="w-full px-2 py-1.5 text-right bg-slate-800 border border-slate-700 rounded text-slate-100 text-xs font-mono focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
                        />

                        <button
                          type="button"
                          aria-label={`Remove line ${lineIndex + 1} from order ${orderIndex + 1}`}
                          disabled={order.lines.length <= 1}
                          onClick={() => handleRemoveLine(orderIndex, lineIndex)}
                          title="Remove SKU line"
                          className="p-1.5 rounded text-slate-400 hover:text-rose-300 hover:bg-rose-950/50 border border-transparent hover:border-rose-500/30 transition disabled:opacity-35 disabled:pointer-events-none flex items-center justify-center"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    );
                  })}

                  <button
                    type="button"
                    onClick={() => handleAddLine(orderIndex)}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 text-[11px] font-medium text-sky-300 hover:text-sky-200 bg-sky-950/40 hover:bg-sky-950/70 border border-sky-500/30 rounded transition"
                  >
                    <Plus className="w-3 h-3" />
                    Add SKU Line
                  </button>
                </div>

                {/* Collapsible Timing & Concurrency Overrides */}
                <div className="pt-2 border-t border-slate-800/80 space-y-2">
                  <button
                    type="button"
                    aria-expanded={overridesOpen}
                    data-testid={`${testIdPrefix}-order-${orderIndex}-overrides-toggle`}
                    onClick={() => toggleOverrides(orderIndex, order)}
                    className="flex items-center gap-1.5 text-[11px] font-medium text-slate-300 hover:text-slate-100 transition"
                  >
                    {overridesOpen ? (
                      <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
                    ) : (
                      <ChevronRight className="w-3.5 h-3.5 text-slate-400" />
                    )}
                    <span>Timing &amp; Concurrency Overrides (Optional)</span>
                    {hasActiveOverrides && !overridesOpen && (
                      <span className="px-1.5 py-0.5 text-[10px] font-mono rounded bg-sky-950/70 border border-sky-500/30 text-sky-300">
                        Custom
                      </span>
                    )}
                  </button>

                  {overridesOpen && (
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 p-2.5 rounded bg-slate-900/70 border border-slate-800">
                      <div className="space-y-1">
                        <span className="block text-[10px] font-semibold text-slate-400">
                          Simultaneous Items
                        </span>
                        <input
                          type="number"
                          min={1}
                          step={1}
                          placeholder="Default"
                          aria-label={`Order ${orderIndex + 1} Simultaneous Items`}
                          value={
                            order.simultaneous_items_picked != null
                              ? order.simultaneous_items_picked
                              : ''
                          }
                          onChange={(e) =>
                            handleOverrideChange(
                              orderIndex,
                              'simultaneous_items_picked',
                              e.target.value,
                              true,
                            )
                          }
                          className="w-full px-2 py-1 bg-slate-800 border border-slate-700 rounded text-slate-100 text-xs font-mono focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
                        />
                      </div>

                      <div className="space-y-1">
                        <span className="block text-[10px] font-semibold text-slate-400">
                          Lead Time (s)
                        </span>
                        <input
                          type="number"
                          min={0}
                          step={10}
                          placeholder="Default"
                          aria-label={`Order ${orderIndex + 1} Lead Time (s)`}
                          value={
                            order.planned_start_lead_time_s != null
                              ? order.planned_start_lead_time_s
                              : ''
                          }
                          onChange={(e) =>
                            handleOverrideChange(
                              orderIndex,
                              'planned_start_lead_time_s',
                              e.target.value,
                              false,
                            )
                          }
                          className="w-full px-2 py-1 bg-slate-800 border border-slate-700 rounded text-slate-100 text-xs font-mono focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
                        />
                      </div>

                      <div className="space-y-1">
                        <span className="block text-[10px] font-semibold text-slate-400">
                          Slack Time (s)
                        </span>
                        <input
                          type="number"
                          min={1}
                          step={60}
                          placeholder="Default"
                          aria-label={`Order ${orderIndex + 1} Slack Time (s)`}
                          value={
                            order.staging_slack_time_s != null
                              ? order.staging_slack_time_s
                              : ''
                          }
                          onChange={(e) =>
                            handleOverrideChange(
                              orderIndex,
                              'staging_slack_time_s',
                              e.target.value,
                              false,
                            )
                          }
                          className="w-full px-2 py-1 bg-slate-800 border border-slate-700 rounded text-slate-100 text-xs font-mono focus:outline-none focus:border-sky-500 focus:ring-1 focus:ring-sky-500"
                        />
                      </div>
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      <button
        type="button"
        data-testid={`${testIdPrefix}-add-order`}
        onClick={handleAddOrder}
        className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-semibold text-sky-300 hover:text-sky-200 bg-slate-900 hover:bg-slate-800/80 border border-dashed border-sky-500/40 hover:border-sky-400/60 rounded-lg transition"
      >
        <Plus className="w-3.5 h-3.5" />
        {addOrderLabel}
      </button>
    </div>
  );
};
