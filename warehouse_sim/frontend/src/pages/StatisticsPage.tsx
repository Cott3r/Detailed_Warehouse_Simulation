import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  BarChart3,
  Boxes,
  Clock,
  GitBranch,
  Layers,
  Loader2,
  RefreshCw,
  Truck,
  Wrench,
} from 'lucide-react';
import {
  SkuFilterBar,
  type SkuFilterBarProps,
} from '../components/statistics/SkuFilterBar';
import {
  StatisticsLineChart,
  type StatisticsSeriesConfig,
} from '../components/statistics/StatisticsLineChart';
import { useSimAutoRefresh } from '../hooks/useSimAutoRefresh';
import { useSimStore } from '../store/useSimStore';
import type {
  AvailableCatalogItem,
  SimMode,
  TimelinePoint,
} from '../types/warehouse';
import {
  STATISTIC_SERIES_COLORS,
  extractSortedSkuKeys,
  formatTimelineTime,
  getPointItemCount,
  getPointStatisticNumber,
  getSkuColor,
  resolveCurrentStatistics,
  selectNonZeroSkuKeys,
  selectTopSkuKeys,
  type ItemSeriesField,
  type StatisticNumericField,
} from '../utils/statistics';

type MaxPointsOption = 200 | 500 | 1500;

interface SkuFilterState {
  hasCustomized: boolean;
  selected: Set<string>;
  showTotal: boolean;
}

interface ResourceVisibilityState {
  repacking: boolean;
  picking: boolean;
  tpos: boolean;
}

const MAX_POINTS_OPTIONS: readonly MaxPointsOption[] = [200, 500, 1500];
const LARGE_CATALOG_THRESHOLD = 50;

function createDefaultSkuFilterState(): SkuFilterState {
  return {
    hasCustomized: false,
    selected: new Set<string>(),
    showTotal: true,
  };
}

function toggleItemInFilter(
  setter: React.Dispatch<React.SetStateAction<SkuFilterState>>,
  defaultSelectedKeys: Iterable<string>,
  sku: string,
): void {
  setter((prev) => {
    const next = prev.hasCustomized
      ? new Set(prev.selected)
      : new Set(defaultSelectedKeys);
    if (next.has(sku)) {
      next.delete(sku);
    } else {
      next.add(sku);
    }
    return { ...prev, hasCustomized: true, selected: next };
  });
}

function countActiveSkus(byItem: Record<string, number>): number {
  return Object.values(byItem).filter(
    (v) => typeof v === 'number' && Number.isFinite(v) && v > 0,
  ).length;
}

function mergePinnedKeys(baseKeys: string[], pinnedKeys: string[]): string[] {
  if (pinnedKeys.length === 0) {
    return baseKeys;
  }
  const merged = new Set(baseKeys);
  for (const sku of pinnedKeys) {
    if (sku.length > 0) {
      merged.add(sku);
    }
  }
  return Array.from(merged).sort((a, b) => a.localeCompare(b));
}

function buildInventorySeriesConfigs(params: {
  totalLabel: string;
  totalColor: string;
  totalField: StatisticNumericField;
  totalValue: number;
  itemField: ItemSeriesField;
  itemKeys: string[];
  selectedKeys: Set<string>;
  showTotal: boolean;
  currentByItem: Record<string, number>;
  onlySelected?: boolean;
}): StatisticsSeriesConfig[] {
  const {
    totalLabel,
    totalColor,
    totalField,
    totalValue,
    itemField,
    itemKeys,
    selectedKeys,
    showTotal,
    currentByItem,
    onlySelected = false,
  } = params;

  const indexBySku = new Map<string, number>();
  itemKeys.forEach((sku, idx) => indexBySku.set(sku, idx));

  const targetKeys = onlySelected
    ? itemKeys.filter((sku) => selectedKeys.has(sku))
    : itemKeys;

  return [
    {
      id: 'total',
      label: totalLabel,
      color: totalColor,
      visible: showTotal,
      areaFill: true,
      strokeWidth: 2.5,
      currentValue: totalValue,
      getValue: (pt: TimelinePoint) => getPointStatisticNumber(pt, totalField),
    },
    ...targetKeys.map((sku) => {
      const idx = indexBySku.get(sku) ?? 0;
      return {
        id: `sku-${sku}`,
        label: sku,
        color: getSkuColor(idx + 2),
        visible: selectedKeys.has(sku),
        strokeWidth: 1.75,
        currentValue: currentByItem[sku] ?? 0,
        getValue: (pt: TimelinePoint) => getPointItemCount(pt, itemField, sku),
      };
    }),
  ];
}

function buildSkuFilterBarProps(params: {
  testId: string;
  unitLabel: string;
  itemField: ItemSeriesField;
  itemKeys: string[];
  selectedKeys: Set<string>;
  showTotal: boolean;
  setFilterState: React.Dispatch<React.SetStateAction<SkuFilterState>>;
  series: TimelinePoint[];
  currentByItem: Record<string, number>;
  totalValue: number;
  isLargeCatalog: boolean;
  totalSkuCount?: number;
  isCatalogTruncated?: boolean;
  skuDescriptions?: Record<string, string>;
  onServerSearch?: (query: string) => Promise<AvailableCatalogItem[]> | void;
  serverResults?: AvailableCatalogItem[];
  onPinServerSku?: (sku: string) => void;
  isSearchingServer?: boolean;
}): SkuFilterBarProps {
  const {
    testId,
    unitLabel,
    itemField,
    itemKeys,
    selectedKeys,
    showTotal,
    setFilterState,
    series,
    currentByItem,
    totalValue,
    isLargeCatalog,
    totalSkuCount,
    isCatalogTruncated,
    skuDescriptions,
    onServerSearch,
    serverResults,
    onPinServerSku,
    isSearchingServer,
  } = params;

  return {
    testId,
    itemKeys,
    selectedKeys,
    showTotal,
    currentByItem,
    unitLabel,
    totalValue,
    totalSkuCount,
    isCatalogTruncated,
    skuDescriptions,
    onServerSearch,
    serverResults,
    onPinServerSku,
    isSearchingServer,
    getColorForKey: (_, idx) => getSkuColor(idx + 2),
    onToggleTotal: () =>
      setFilterState((prev) => ({ ...prev, showTotal: !prev.showTotal })),
    onToggleItem: (sku) =>
      toggleItemInFilter(setFilterState, selectedKeys, sku),
    onSelectAll: () =>
      setFilterState((prev) =>
        isLargeCatalog
          ? {
              ...prev,
              hasCustomized: true,
              selected: new Set(itemKeys.slice(0, LARGE_CATALOG_THRESHOLD)),
            }
          : {
              ...prev,
              hasCustomized: false,
              selected: new Set<string>(),
            },
      ),
    onSelectNonZero: () =>
      setFilterState((prev) => {
        const nonZero = selectNonZeroSkuKeys(
          series,
          currentByItem,
          itemKeys,
          itemField,
        );
        return {
          ...prev,
          hasCustomized: true,
          selected: new Set(
            isLargeCatalog ? nonZero.slice(0, LARGE_CATALOG_THRESHOLD) : nonZero,
          ),
        };
      }),
    onSelectTop5: () =>
      setFilterState((prev) => ({
        ...prev,
        hasCustomized: true,
        selected: new Set(
          selectTopSkuKeys(series, currentByItem, itemKeys, itemField, 5),
        ),
      })),
    onClearItems: () =>
      setFilterState((prev) => ({
        ...prev,
        hasCustomized: true,
        selected: new Set<string>(),
      })),
  };
}

/**
 * Full-page time-series simulation statistics view mounted at /statistics.
 * Displays all 5 persisted metrics (High Bay pallets per SKU & total, SCP
 * Reserve cases per SKU & total, active repacking stations, active TPOs, and
 * active picking stations) with LIVE WS updates, REPLAY scrubbing sync,
 * interactive SKU filtering, and clean state/branch transitions.
 */
export const StatisticsPage: React.FC = () => {
  const snapshot = useSimStore((s) => s.snapshot);
  const profiles = useSimStore((s) => s.profiles);
  const activeProfileId = useSimStore((s) => s.activeProfileId);
  const activeStateId = useSimStore((s) => s.activeStateId);
  const mode = useSimStore((s) => s.mode);
  const replaySimTime = useSimStore((s) => s.replaySimTime);
  const dataRevision = useSimStore((s) => s.dataRevision ?? 0);
  const statistics = useSimStore((s) => s.statistics);
  const isLoadingStatistics = useSimStore((s) => s.isLoadingStatistics);
  const catalogTotalCount = useSimStore((s) => s.catalogTotalCount ?? 0);
  const knownCatalogItems = useSimStore((s) => s.knownCatalogItems);
  const fetchStatistics = useSimStore((s) => s.fetchStatistics);
  const searchCatalog = useSimStore((s) => s.searchCatalog);
  const scrubToTime = useSimStore((s) => s.scrubToTime);

  const [maxPoints, setMaxPoints] = useState<MaxPointsOption>(500);
  const [hbFilter, setHbFilter] = useState<SkuFilterState>(
    createDefaultSkuFilterState,
  );
  const [scpFilter, setScpFilter] = useState<SkuFilterState>(
    createDefaultSkuFilterState,
  );
  const [hbPinnedSkus, setHbPinnedSkus] = useState<string[]>([]);
  const [scpPinnedSkus, setScpPinnedSkus] = useState<string[]>([]);
  const [hbServerResults, setHbServerResults] = useState<AvailableCatalogItem[]>(
    [],
  );
  const [scpServerResults, setScpServerResults] = useState<
    AvailableCatalogItem[]
  >([]);
  const [isSearchingHbCatalog, setIsSearchingHbCatalog] = useState(false);
  const [isSearchingScpCatalog, setIsSearchingScpCatalog] = useState(false);
  const [resourceVisibility, setResourceVisibility] =
    useState<ResourceVisibilityState>({
      repacking: true,
      picking: true,
      tpos: true,
    });

  const isReplayMode = mode === 'REPLAY' || snapshot?.mode === 'REPLAY';
  const effectiveMode: SimMode = isReplayMode ? 'REPLAY' : 'LIVE';
  const effectiveReplayTime = isReplayMode
    ? (replaySimTime ?? snapshot?.sim_time ?? 0)
    : undefined;

  const allPinnedSkus = useMemo(() => {
    if (hbPinnedSkus.length === 0 && scpPinnedSkus.length === 0) {
      return [];
    }
    return Array.from(new Set([...hbPinnedSkus, ...scpPinnedSkus]));
  }, [hbPinnedSkus, scpPinnedSkus]);

  const triggerRefresh = useCallback(() => {
    if (!activeProfileId) return;
    const req: { simTime?: number; maxPoints?: number; skus?: string[] } = {
      simTime: effectiveReplayTime,
      maxPoints,
    };
    if (allPinnedSkus.length > 0) {
      req.skus = allPinnedSkus;
    }
    void fetchStatistics?.(req);
  }, [
    activeProfileId,
    fetchStatistics,
    effectiveReplayTime,
    maxPoints,
    allPinnedSkus,
  ]);

  // Pass simTime: null in REPLAY so 10 Hz playback scrubbing never spams HTTP /statistics.
  useSimAutoRefresh({
    enabled: Boolean(activeProfileId),
    scopeKey: `${activeProfileId ?? ''}|${activeStateId ?? ''}|${maxPoints}|${effectiveMode}`,
    simTime: isReplayMode ? null : snapshot?.sim_time,
    runStatus: snapshot?.run_status,
    mode: isReplayMode ? 'REPLAY' : snapshot?.mode,
    dataRevision,
    throttleMs: 750,
    onRefresh: triggerRefresh,
  });

  // Reset per-chart SKU filters and pinned SKUs whenever the active profile or state/branch changes.
  const stateScopeKey = `${activeProfileId ?? ''}|${activeStateId ?? ''}`;
  useEffect(() => {
    setHbFilter(createDefaultSkuFilterState());
    setScpFilter(createDefaultSkuFilterState());
    setHbPinnedSkus([]);
    setScpPinnedSkus([]);
    setHbServerResults([]);
    setScpServerResults([]);
    setIsSearchingHbCatalog(false);
    setIsSearchingScpCatalog(false);
  }, [stateScopeKey]);

  const currentProfileName = snapshot?.profile_name || activeProfileId || '';
  const activeProfile = useMemo(
    () =>
      (profiles ?? []).find(
        (p) =>
          p.profile_name === currentProfileName ||
          (activeProfileId != null && p.profile_id === activeProfileId),
      ),
    [profiles, currentProfileName, activeProfileId],
  );

  const currentStateId =
    activeStateId || snapshot?.state_id || activeProfile?.active_state_id || null;

  const activeState = useMemo(
    () =>
      currentStateId
        ? activeProfile?.saved_states.find((s) => s.state_id === currentStateId)
        : undefined,
    [activeProfile, currentStateId],
  );

  const parentState = useMemo(
    () =>
      activeState?.parent_state_id
        ? activeProfile?.saved_states.find(
            (s) => s.state_id === activeState.parent_state_id,
          )
        : undefined,
    [activeProfile, activeState],
  );

  const activeProfileLabel =
    activeProfile?.profile_name ||
    snapshot?.profile_name ||
    activeProfileId ||
    'No Profile';
  const activeStateName =
    activeState?.state_name ||
    snapshot?.state_name ||
    (currentStateId ? currentStateId.slice(0, 8) : 'No State');

  const resolvedStats = useMemo(
    () =>
      resolveCurrentStatistics({
        snapshot,
        statistics,
        mode: effectiveMode,
        replaySimTime,
      }),
    [snapshot, statistics, effectiveMode, replaySimTime],
  );

  const series = useMemo(() => statistics?.series ?? [], [statistics?.series]);
  const markers = useMemo(
    () => statistics?.markers ?? [],
    [statistics?.markers],
  );
  const minSimTime = statistics?.min_sim_time ?? 0;
  const maxSimTime = Math.max(
    statistics?.max_sim_time ?? 0,
    resolvedStats.effectiveSimTime,
    snapshot?.sim_time ?? 0,
  );

  const baseHbItemKeys = useMemo(
    () =>
      extractSortedSkuKeys(
        series,
        resolvedStats.stats.high_bay_pallets_by_item,
        'high_bay_pallets_by_item',
      ),
    [series, resolvedStats.stats.high_bay_pallets_by_item],
  );

  const baseScpItemKeys = useMemo(
    () =>
      extractSortedSkuKeys(
        series,
        resolvedStats.stats.scp_reserve_cases_by_item,
        'scp_reserve_cases_by_item',
      ),
    [series, resolvedStats.stats.scp_reserve_cases_by_item],
  );

  const hbItemKeys = useMemo(
    () => mergePinnedKeys(baseHbItemKeys, hbPinnedSkus),
    [baseHbItemKeys, hbPinnedSkus],
  );

  const scpItemKeys = useMemo(
    () => mergePinnedKeys(baseScpItemKeys, scpPinnedSkus),
    [baseScpItemKeys, scpPinnedSkus],
  );

  const resolvedCatalogSkuCount =
    statistics?.catalog_sku_count ??
    (catalogTotalCount > 0 ? catalogTotalCount : undefined);

  const isStatsTruncated = Boolean(
    statistics?.is_truncated ||
      snapshot?.high_bay_zone?.is_truncated ||
      snapshot?.scp_reserve_zone?.is_truncated,
  );

  const isLargeCatalog =
    hbItemKeys.length > LARGE_CATALOG_THRESHOLD ||
    scpItemKeys.length > LARGE_CATALOG_THRESHOLD ||
    isStatsTruncated ||
    (resolvedCatalogSkuCount ?? 0) > LARGE_CATALOG_THRESHOLD;

  const hbSelectedSkus = useMemo(() => {
    if (hbFilter.hasCustomized) {
      return new Set(hbItemKeys.filter((k) => hbFilter.selected.has(k)));
    }
    if (isLargeCatalog) {
      return new Set(
        selectTopSkuKeys(
          series,
          resolvedStats.stats.high_bay_pallets_by_item,
          hbItemKeys,
          'high_bay_pallets_by_item',
          5,
        ),
      );
    }
    return new Set(hbItemKeys);
  }, [
    hbFilter,
    hbItemKeys,
    isLargeCatalog,
    series,
    resolvedStats.stats.high_bay_pallets_by_item,
  ]);

  const scpSelectedSkus = useMemo(() => {
    if (scpFilter.hasCustomized) {
      return new Set(scpItemKeys.filter((k) => scpFilter.selected.has(k)));
    }
    if (isLargeCatalog) {
      return new Set(
        selectTopSkuKeys(
          series,
          resolvedStats.stats.scp_reserve_cases_by_item,
          scpItemKeys,
          'scp_reserve_cases_by_item',
          5,
        ),
      );
    }
    return new Set(scpItemKeys);
  }, [
    scpFilter,
    scpItemKeys,
    isLargeCatalog,
    series,
    resolvedStats.stats.scp_reserve_cases_by_item,
  ]);

  const hbActiveSkuCount = useMemo(() => {
    if (isStatsTruncated) {
      if (
        resolvedStats.source === 'snapshot' &&
        snapshot?.high_bay_zone?.active_sku_count != null
      ) {
        return snapshot.high_bay_zone.active_sku_count;
      }
      if (statistics?.hb_active_sku_count != null) {
        return statistics.hb_active_sku_count;
      }
      if (snapshot?.high_bay_zone?.active_sku_count != null) {
        return snapshot.high_bay_zone.active_sku_count;
      }
    }
    return countActiveSkus(resolvedStats.stats.high_bay_pallets_by_item);
  }, [
    isStatsTruncated,
    resolvedStats.source,
    resolvedStats.stats.high_bay_pallets_by_item,
    snapshot?.high_bay_zone?.active_sku_count,
    statistics?.hb_active_sku_count,
  ]);

  const scpActiveSkuCount = useMemo(() => {
    if (isStatsTruncated) {
      if (
        resolvedStats.source === 'snapshot' &&
        snapshot?.scp_reserve_zone?.stocked_sku_count != null
      ) {
        return snapshot.scp_reserve_zone.stocked_sku_count;
      }
      if (statistics?.scp_active_sku_count != null) {
        return statistics.scp_active_sku_count;
      }
      if (snapshot?.scp_reserve_zone?.stocked_sku_count != null) {
        return snapshot.scp_reserve_zone.stocked_sku_count;
      }
    }
    return countActiveSkus(resolvedStats.stats.scp_reserve_cases_by_item);
  }, [
    isStatsTruncated,
    resolvedStats.source,
    resolvedStats.stats.scp_reserve_cases_by_item,
    snapshot?.scp_reserve_zone?.stocked_sku_count,
    statistics?.scp_active_sku_count,
  ]);

  const skuDescriptions = useMemo(() => {
    const descriptions: Record<string, string> = {};
    for (const [key, item] of Object.entries(knownCatalogItems ?? {})) {
      if (item?.name) {
        descriptions[key] = item.name;
      }
    }
    return descriptions;
  }, [knownCatalogItems]);

  const runServerCatalogSearch = useCallback(
    async (
      query: string,
      setResults: React.Dispatch<React.SetStateAction<AvailableCatalogItem[]>>,
      setSearching: React.Dispatch<React.SetStateAction<boolean>>,
    ): Promise<AvailableCatalogItem[]> => {
      const trimmed = query.trim();
      if (!activeProfileId || trimmed.length < 2 || !searchCatalog) {
        setResults([]);
        setSearching(false);
        return [];
      }
      setSearching(true);
      try {
        const res = await searchCatalog({ q: trimmed, limit: 15, offset: 0 });
        const items = res?.items ?? [];
        setResults(items);
        return items;
      } finally {
        setSearching(false);
      }
    },
    [activeProfileId, searchCatalog],
  );

  const handlePinServerSku = useCallback(
    (
      sku: string,
      setChartPinned: React.Dispatch<React.SetStateAction<string[]>>,
      setChartFilter: React.Dispatch<React.SetStateAction<SkuFilterState>>,
      currentSelected: Set<string>,
    ) => {
      const nextAllPinned = allPinnedSkus.includes(sku)
        ? allPinnedSkus
        : [...allPinnedSkus, sku];

      setChartPinned((prev) => (prev.includes(sku) ? prev : [...prev, sku]));
      setChartFilter((prev) => {
        const next = prev.hasCustomized
          ? new Set(prev.selected)
          : new Set(currentSelected);
        next.add(sku);
        return { ...prev, hasCustomized: true, selected: next };
      });

      if (activeProfileId) {
        void fetchStatistics?.({
          simTime: effectiveReplayTime,
          maxPoints,
          skus: nextAllPinned,
        });
      }
    },
    [
      allPinnedSkus,
      activeProfileId,
      fetchStatistics,
      effectiveReplayTime,
      maxPoints,
    ],
  );

  const handleToggleChartSeries = (
    setter: React.Dispatch<React.SetStateAction<SkuFilterState>>,
    defaultSelected: Set<string>,
    seriesId: string,
  ) => {
    if (seriesId === 'total') {
      setter((prev) => ({ ...prev, showTotal: !prev.showTotal }));
      return;
    }
    if (seriesId.startsWith('sku-')) {
      toggleItemInFilter(setter, defaultSelected, seriesId.slice(4));
    }
  };

  const handleToggleResourceSeries = (seriesId: string) => {
    setResourceVisibility((prev) => {
      if (seriesId === 'active_repacking_stations') {
        return { ...prev, repacking: !prev.repacking };
      }
      if (seriesId === 'active_picking_stations') {
        return { ...prev, picking: !prev.picking };
      }
      if (seriesId === 'active_tpos') {
        return { ...prev, tpos: !prev.tpos };
      }
      return prev;
    });
  };

  const hbSeriesConfigs = useMemo(
    () =>
      buildInventorySeriesConfigs({
        totalLabel: 'Total High Bay Pallets',
        totalColor: STATISTIC_SERIES_COLORS.highBayTotal,
        totalField: 'high_bay_pallets_total',
        totalValue: resolvedStats.stats.high_bay_pallets_total,
        itemField: 'high_bay_pallets_by_item',
        itemKeys: hbItemKeys,
        selectedKeys: hbSelectedSkus,
        showTotal: hbFilter.showTotal,
        currentByItem: resolvedStats.stats.high_bay_pallets_by_item,
        onlySelected: isLargeCatalog,
      }),
    [
      hbFilter.showTotal,
      hbItemKeys,
      hbSelectedSkus,
      resolvedStats.stats,
      isLargeCatalog,
    ],
  );

  const scpSeriesConfigs = useMemo(
    () =>
      buildInventorySeriesConfigs({
        totalLabel: 'Total SCP Reserve Cases',
        totalColor: STATISTIC_SERIES_COLORS.scpCasesTotal,
        totalField: 'scp_reserve_cases_total',
        totalValue: resolvedStats.stats.scp_reserve_cases_total,
        itemField: 'scp_reserve_cases_by_item',
        itemKeys: scpItemKeys,
        selectedKeys: scpSelectedSkus,
        showTotal: scpFilter.showTotal,
        currentByItem: resolvedStats.stats.scp_reserve_cases_by_item,
        onlySelected: isLargeCatalog,
      }),
    [
      scpFilter.showTotal,
      scpItemKeys,
      scpSelectedSkus,
      resolvedStats.stats,
      isLargeCatalog,
    ],
  );

  const resourceSeriesConfigs: StatisticsSeriesConfig[] = useMemo(
    () => [
      {
        id: 'active_repacking_stations',
        label: 'Active Repacking Stations',
        color: STATISTIC_SERIES_COLORS.activeRepacking,
        visible: resourceVisibility.repacking,
        strokeWidth: 2.25,
        currentValue: resolvedStats.stats.active_repacking_stations,
        getValue: (pt: TimelinePoint) =>
          getPointStatisticNumber(pt, 'active_repacking_stations'),
      },
      {
        id: 'active_picking_stations',
        label: 'Active Picking Stations',
        color: STATISTIC_SERIES_COLORS.activePicking,
        visible: resourceVisibility.picking,
        strokeWidth: 2.25,
        currentValue: resolvedStats.stats.active_picking_stations,
        getValue: (pt: TimelinePoint) =>
          getPointStatisticNumber(pt, 'active_picking_stations'),
      },
      {
        id: 'active_tpos',
        label: 'Active TPOs',
        color: STATISTIC_SERIES_COLORS.activeTpos,
        visible: resourceVisibility.tpos,
        strokeWidth: 2.25,
        currentValue: resolvedStats.stats.active_tpos,
        getValue: (pt: TimelinePoint) =>
          getPointStatisticNumber(pt, 'active_tpos'),
      },
    ],
    [resourceVisibility, resolvedStats.stats],
  );

  const hbFilterBarProps = buildSkuFilterBarProps({
    testId: 'hb-sku-filter',
    unitLabel: 'plt',
    itemField: 'high_bay_pallets_by_item',
    itemKeys: hbItemKeys,
    selectedKeys: hbSelectedSkus,
    showTotal: hbFilter.showTotal,
    setFilterState: setHbFilter,
    series,
    currentByItem: resolvedStats.stats.high_bay_pallets_by_item,
    totalValue: resolvedStats.stats.high_bay_pallets_total,
    isLargeCatalog,
    totalSkuCount: resolvedCatalogSkuCount,
    isCatalogTruncated: isStatsTruncated,
    skuDescriptions,
    onServerSearch: isLargeCatalog
      ? (q) =>
          runServerCatalogSearch(
            q,
            setHbServerResults,
            setIsSearchingHbCatalog,
          )
      : undefined,
    serverResults: hbServerResults,
    onPinServerSku: (sku) =>
      handlePinServerSku(sku, setHbPinnedSkus, setHbFilter, hbSelectedSkus),
    isSearchingServer: isSearchingHbCatalog,
  });

  const scpFilterBarProps = buildSkuFilterBarProps({
    testId: 'scp-sku-filter',
    unitLabel: 'cs',
    itemField: 'scp_reserve_cases_by_item',
    itemKeys: scpItemKeys,
    selectedKeys: scpSelectedSkus,
    showTotal: scpFilter.showTotal,
    setFilterState: setScpFilter,
    series,
    currentByItem: resolvedStats.stats.scp_reserve_cases_by_item,
    totalValue: resolvedStats.stats.scp_reserve_cases_total,
    isLargeCatalog,
    totalSkuCount: resolvedCatalogSkuCount,
    isCatalogTruncated: isStatsTruncated,
    skuDescriptions,
    onServerSearch: isLargeCatalog
      ? (q) =>
          runServerCatalogSearch(
            q,
            setScpServerResults,
            setIsSearchingScpCatalog,
          )
      : undefined,
    serverResults: scpServerResults,
    onPinServerSku: (sku) =>
      handlePinServerSku(sku, setScpPinnedSkus, setScpFilter, scpSelectedSkus),
    isSearchingServer: isSearchingScpCatalog,
  });

  const handleScrubTime = isReplayMode
    ? (targetTime: number) => {
        void scrubToTime?.(targetTime);
      }
    : undefined;

  const showInitialLoading =
    isLoadingStatistics && !statistics && !snapshot?.extended_statistics;
  const isBackgroundRefreshing =
    isLoadingStatistics && statistics !== null;

  return (
    <div
      data-testid="statistics-page"
      className="flex-1 flex flex-col overflow-y-auto bg-[#090D16] p-6"
    >
      <div className="max-w-7xl w-full mx-auto flex flex-col gap-5">
        {/* Top Bar */}
        <div className="flex flex-wrap items-center justify-between gap-4 pb-4 border-b border-slate-800">
          <div className="flex flex-wrap items-center gap-3">
            <Link
              to="/"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-medium text-slate-200 transition"
            >
              ← Back to Overview
            </Link>

            <div className="flex items-center gap-2.5">
              <BarChart3 className="w-5 h-5 text-sky-400 shrink-0" />
              <h1 className="text-lg font-bold tracking-wide text-slate-100">
                Simulation Time-Series Statistics
              </h1>
            </div>

            <span
              data-testid="statistics-state-pill"
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded bg-slate-900 border border-slate-800 font-mono text-[11px] text-slate-300"
            >
              <span className="text-slate-400">{activeProfileLabel}</span>
              <span className="text-slate-600">/</span>
              <span className="text-slate-100 font-semibold">
                {activeStateName}
              </span>
            </span>

            {activeState?.parent_state_id && (
              <span
                data-testid="statistics-branch-badge"
                title={`Branched from ${parentState?.state_name ?? activeState.parent_state_id}`}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-sky-950/60 border border-sky-700/50 text-sky-300 text-[11px] font-mono"
              >
                <GitBranch className="w-3.5 h-3.5 shrink-0" />
                <span>
                  Branch &lt;-{' '}
                  {parentState?.state_name ??
                    activeState.parent_state_id.slice(0, 8)}
                </span>
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            {isReplayMode && (
              <div
                data-testid="statistics-replay-notice"
                className="inline-flex items-center gap-2 px-3 py-1.5 rounded bg-violet-950/40 border border-violet-500/40 text-xs text-violet-200"
              >
                <span className="w-2 h-2 rounded-full bg-violet-400 shrink-0" />
                <span>
                  REPLAY @{' '}
                  <span className="font-mono font-semibold">
                    {formatTimelineTime(resolvedStats.effectiveSimTime)}
                  </span>
                </span>
              </div>
            )}

            {isBackgroundRefreshing && (
              <div
                data-testid="statistics-refreshing"
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded bg-slate-900 border border-slate-800 text-xs font-mono text-sky-300"
              >
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                <span>Syncing...</span>
              </div>
            )}

            <div
              data-testid="statistics-sim-time-pill"
              className="flex items-center gap-2 px-3 py-1.5 rounded bg-slate-900 border border-slate-800"
            >
              <Clock className="w-3.5 h-3.5 text-slate-400" />
              <span className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
                Sim Time
              </span>
              <span className="font-mono text-xs font-bold text-sky-300 tabular-nums">
                {formatTimelineTime(resolvedStats.effectiveSimTime)}
              </span>
            </div>

            <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-400">
              <span className="uppercase tracking-wider font-semibold">
                Max Points
              </span>
              <select
                data-testid="statistics-max-points-select"
                aria-label="Max chart points"
                value={maxPoints}
                onChange={(e) =>
                  setMaxPoints(Number(e.target.value) as MaxPointsOption)
                }
                className="px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-xs font-mono font-medium text-slate-200 focus:outline-none focus:border-sky-500"
              >
                {MAX_POINTS_OPTIONS.map((opt) => (
                  <option key={opt} value={opt}>
                    {opt}
                  </option>
                ))}
              </select>
            </label>

            <button
              type="button"
              data-testid="statistics-refresh-btn"
              onClick={triggerRefresh}
              disabled={!activeProfileId}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-slate-800 hover:bg-slate-700 disabled:opacity-50 border border-slate-700 text-xs font-medium text-slate-200 transition cursor-pointer"
            >
              <RefreshCw
                className={`w-3.5 h-3.5 text-slate-300 ${
                  isBackgroundRefreshing ? 'animate-spin' : ''
                }`}
              />
              <span>Refresh</span>
            </button>
          </div>
        </div>

        {/* 5 KPI Summary Cards */}
        <section
          data-testid="statistics-kpi-grid"
          className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3"
        >
          <div
            data-testid="kpi-high-bay-pallets"
            className="rounded-lg border border-slate-800 bg-slate-900/75 p-4 flex flex-col gap-1.5 shadow-sm"
          >
            <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              <span>High Bay Pallets</span>
              <Layers className="w-4 h-4 text-sky-400" />
            </div>
            <div className="text-2xl font-mono font-bold tabular-nums text-sky-300">
              {resolvedStats.stats.high_bay_pallets_total}
            </div>
            <div className="text-xs text-slate-400 font-mono">
              {hbActiveSkuCount} active {hbActiveSkuCount === 1 ? 'SKU' : 'SKUs'}
            </div>
          </div>

          <div
            data-testid="kpi-scp-reserve-cases"
            className="rounded-lg border border-slate-800 bg-slate-900/75 p-4 flex flex-col gap-1.5 shadow-sm"
          >
            <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              <span>SCP Reserve Cases</span>
              <Boxes className="w-4 h-4 text-emerald-400" />
            </div>
            <div className="text-2xl font-mono font-bold tabular-nums text-emerald-300">
              {resolvedStats.stats.scp_reserve_cases_total}
            </div>
            <div className="text-xs text-slate-400 font-mono">
              {scpActiveSkuCount} active {scpActiveSkuCount === 1 ? 'SKU' : 'SKUs'}
            </div>
          </div>

          <div
            data-testid="kpi-active-repacking"
            className="rounded-lg border border-slate-800 bg-slate-900/75 p-4 flex flex-col gap-1.5 shadow-sm"
          >
            <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              <span>Active Repacking Stations</span>
              <Wrench className="w-4 h-4 text-amber-400" />
            </div>
            <div className="text-2xl font-mono font-bold tabular-nums text-amber-300">
              {resolvedStats.stats.active_repacking_stations}
            </div>
            <div className="text-xs text-slate-400 font-mono">
              / {snapshot?.repacking_stations?.length ?? 0} total
            </div>
          </div>

          <div
            data-testid="kpi-active-tpos"
            className="rounded-lg border border-slate-800 bg-slate-900/75 p-4 flex flex-col gap-1.5 shadow-sm"
          >
            <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              <span>Active TPOs</span>
              <Truck className="w-4 h-4 text-teal-400" />
            </div>
            <div className="text-2xl font-mono font-bold tabular-nums text-teal-300">
              {resolvedStats.stats.active_tpos}
            </div>
            <div className="text-xs text-slate-400 font-mono">
              In-flight / queued transport
            </div>
          </div>

          <div
            data-testid="kpi-active-picking"
            className="rounded-lg border border-slate-800 bg-slate-900/75 p-4 flex flex-col gap-1.5 shadow-sm"
          >
            <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              <span>Active Picking Stations</span>
              <Activity className="w-4 h-4 text-violet-400" />
            </div>
            <div className="text-2xl font-mono font-bold tabular-nums text-violet-300">
              {resolvedStats.stats.active_picking_stations}
            </div>
            <div className="text-xs text-slate-400 font-mono">
              / {snapshot?.picking_stations?.length ?? 0} total
            </div>
          </div>
        </section>

        {/* Charts Area */}
        {showInitialLoading ? (
          <section
            data-testid="statistics-loading"
            className="rounded-lg border border-slate-800 bg-slate-900/60 p-10 flex flex-col items-center justify-center gap-3 min-h-[260px]"
          >
            <Loader2 className="w-6 h-6 animate-spin text-sky-400" />
            <span className="text-xs font-mono text-slate-300">
              Loading simulation time-series statistics...
            </span>
          </section>
        ) : (
          <div className="flex flex-col gap-5">
            {/* 1. High Bay Reserve Pallets (Per Item & Total) */}
            <StatisticsLineChart
              testId="chart-high-bay-pallets"
              title="High Bay Reserve Pallets (Per Item & Total)"
              subtitle="Total High Bay pallets and per-SKU pallet inventory over simulation time"
              unitLabel="plt"
              series={series}
              minSimTime={minSimTime}
              maxSimTime={maxSimTime}
              activeTime={resolvedStats.effectiveSimTime}
              mode={effectiveMode}
              seriesConfigs={hbSeriesConfigs}
              markers={markers}
              onToggleSeries={(id) =>
                handleToggleChartSeries(setHbFilter, hbSelectedSkus, id)
              }
              onScrubTime={handleScrubTime}
              heightPx={230}
              headerExtra={<SkuFilterBar {...hbFilterBarProps} />}
            />

            {/* 2. SCP Picking Reserve Cases (Per Item & Total) */}
            <StatisticsLineChart
              testId="chart-scp-reserve-cases"
              title="SCP Picking Reserve Cases (Per Item & Total)"
              subtitle="Total SCP Reserve cases and per-SKU case stock over simulation time"
              unitLabel="cs"
              series={series}
              minSimTime={minSimTime}
              maxSimTime={maxSimTime}
              activeTime={resolvedStats.effectiveSimTime}
              mode={effectiveMode}
              seriesConfigs={scpSeriesConfigs}
              markers={markers}
              onToggleSeries={(id) =>
                handleToggleChartSeries(setScpFilter, scpSelectedSkus, id)
              }
              onScrubTime={handleScrubTime}
              heightPx={230}
              headerExtra={<SkuFilterBar {...scpFilterBarProps} />}
            />

            {/* 3. Active Stations & Transport Orders (TPOs) */}
            <StatisticsLineChart
              testId="chart-active-resources"
              title="Active Stations & Transport Orders (TPOs)"
              subtitle="Concurrent active repacking stations, picking stations, and in-flight/queued TPOs"
              unitLabel=""
              series={series}
              minSimTime={minSimTime}
              maxSimTime={maxSimTime}
              activeTime={resolvedStats.effectiveSimTime}
              mode={effectiveMode}
              seriesConfigs={resourceSeriesConfigs}
              markers={markers}
              onToggleSeries={handleToggleResourceSeries}
              onScrubTime={handleScrubTime}
              heightPx={220}
            />
          </div>
        )}
      </div>
    </div>
  );
};

export default StatisticsPage;
