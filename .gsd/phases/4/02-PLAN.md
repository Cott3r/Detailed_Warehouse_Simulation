---
phase: 4
plan: 2
wave: 2
depends_on:
  - "01"
files_modified:
  - warehouse_sim/frontend/src/components/statistics/StatisticsLineChart.tsx
  - warehouse_sim/frontend/src/components/statistics/SkuFilterBar.tsx
  - warehouse_sim/frontend/src/components/statistics/__tests__/StatisticsLineChart.test.tsx
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "StatisticsLineChart renders pure React + SVG multi-series time-series charts with crisp HTML Y-axis integer ticks and HH:MM:SS X-axis ticks, gradient area support, interactive legend toggles, event/checkpoint markers, LIVE vs REPLAY time cursor, single-point t=0 dot markers, empty-state display, and pointer-driven crosshair + floating tooltip readout."
    - "SkuFilterBar renders interactive per-item SKU filter pills with color swatches, current value badges, and All / Non-Zero / Top 5 / Clear / Total quick controls, supporting both 8-SKU and 18+ SKU warehouse profiles without layout overflow."
    - "Behavioral Vitest tests verify rendering, series toggling, SKU filter presets, hover tooltip values at exact sim_time, LIVE vs REPLAY markers, and edge cases (empty series, single-point t=0, all-zero Y axis)."
  artifacts:
    - "warehouse_sim/frontend/src/components/statistics/StatisticsLineChart.tsx created as a reusable pure-SVG multi-series chart component."
    - "warehouse_sim/frontend/src/components/statistics/SkuFilterBar.tsx created for interactive per-item SKU filtering on High Bay Pallets and SCP Reserve Cases charts."
    - "warehouse_sim/frontend/src/components/statistics/__tests__/StatisticsLineChart.test.tsx created with behavioral and edge-case tests."
---

# Plan 4.2: Interactive Pure-SVG Statistics Chart & SKU Filter Pill Components

## Objective
Build the pure React + SVG multi-series chart component (`StatisticsLineChart.tsx`) and interactive per-item SKU filter bar (`SkuFilterBar.tsx`) using the utilities from Plan 4.1, delivering clear industrial dark-theme visualization with zero third-party charting dependencies.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/4/RESEARCH.md`
- `warehouse_sim/frontend/src/types/warehouse.ts`
- `warehouse_sim/frontend/src/utils/statistics.ts`
- `warehouse_sim/frontend/src/utils/orderTimeline.ts`
- `warehouse_sim/frontend/src/components/orders/OrderTimelineChart.tsx`
- `warehouse_sim/frontend/src/components/ReplayTimeline.tsx` (lines 830-995 for SVG dark-theme pattern)

## Tasks

<task type="auto">
  <name>Build pure React+SVG multi-series StatisticsLineChart component</name>
  <files>
    warehouse_sim/frontend/src/components/statistics/StatisticsLineChart.tsx
  </files>
  <action>
    Create `warehouse_sim/frontend/src/components/statistics/StatisticsLineChart.tsx` rendering responsive multi-series time-series charts with crisp HTML axes, interactive series legend toggles, LIVE/REPLAY cursors, event markers, and hover crosshair/tooltip inspection.

    Steps:
    1. Define clear props interface:
       - `testId: string`
       - `title: string`
       - `subtitle?: string`
       - `unitLabel: string`
       - `series: TimelinePoint[]`
       - `minSimTime: number`
       - `maxSimTime: number`
       - `activeTime: number`
       - `mode: SimMode`
       - `seriesConfigs: Array<{ id: string; label: string; color: string; visible: boolean; areaFill?: boolean; dashed?: boolean; strokeWidth?: number; currentValue?: number; getValue: (point: TimelinePoint) => number }>`
       - `markers?: TimelineEventMarker[]`
       - `onToggleSeries?: (id: string) => void`
       - `onScrubTime?: (simTime: number) => void`
       - `headerExtra?: React.ReactNode` (slot where `StatisticsPage` can mount `SkuFilterBar`)
       - `emptyMessage?: string`
       - `heightPx?: number` (default `220`)
    2. Compute domains & coordinates via `useMemo` using helpers from `../../utils/statistics`:
       - `timeDomain = computeStatisticsTimeDomain(series, minSimTime, maxSimTime, activeTime)`
       - Gather all values across `series` for visible `seriesConfigs` (or all `seriesConfigs` if none are visible so the Y-axis never collapses), and compute `yDomain = computeCountYDomain(values)`.
       - Map coordinates into normalized SVG plot space `width = 1000`, `height = 200`, `padY = 12` (`plotH = 176`):
         - `toSvgX(t)` and `toPctX(t)` (`0..100%`)
         - `toSvgY(v)` and `toPctY(v)` (`0..100%`)
       - Compute `linePath` and optional `areaPath` (`<defs><linearGradient>`) for each visible series config.
    3. Render layout without stretching text or dots:
       - Header row: `title`, `subtitle`, active cursor badge (`REPLAY HH:MM:SS` in violet when `mode === 'REPLAY'`, `LIVE HH:MM:SS` in sky when `mode === 'LIVE'`).
       - Optional `headerExtra` slot.
       - Legend strip: clickable toggle buttons (`type="button"`, `data-testid={`${testId}-legend-${cfg.id}`}`, `aria-pressed={cfg.visible}`) showing color swatch, `cfg.label`, and formatted `cfg.currentValue` when provided (if >10 SKUs exist and `onToggleSeries` is handled externally by `SkuFilterBar`, allow keeping legend compact or showing active/non-total items cleanly).
       - Empty state (`series.length === 0`): render `data-testid={`${testId}-empty`}` box showing `emptyMessage ?? 'No telemetry samples recorded yet for this state.'` while keeping KPI/header visible.
       - Non-empty plot grid:
         - Left HTML Y-axis rail (`w-14`) displaying `yDomain.ticks` top-to-bottom at exact percentage heights (`tabular-nums font-mono text-[10px] text-slate-400`).
         - Plot surface (`relative flex-1`, `style={{ height: heightPx }}`, `data-testid={`${testId}-plot`}`):
           - Horizontal dashed/subtle HTML gridlines aligned to `yDomain.ticks`.
           - `<svg viewBox="0 0 1000 200" preserveAspectRatio="none" className="w-full h-full block" data-testid={`${testId}-svg`}>` containing `<defs>` gradients, area `<path>`s, and `<path vectorEffect="non-scaling-stroke" ...>` lines.
           - Event/Checkpoint vertical marker lines (`CHECKPOINT` sky, `PIO_WAVE` emerald, `CAPACITY_BOTTLENECK` rose) rendered as crisp percentage-positioned overlays with `title={marker.label}`.
           - Single-point `t = 0` (or `series.length === 1`) circular dot overlays (`data-testid={`${testId}-single-point-${cfg.id}`}`) positioned with CSS `left: ${pctX}%` / `top: ${pctY}%` (`transform: translate(-50%, -50%)`) so dots stay perfectly circular!
           - Active time cursor (`data-testid={`${testId}-cursor`}`): solid `bg-sky-400/80` in `LIVE`, dashed `border-l-2 border-dashed border-violet-400/90` in `REPLAY`.
           - Interactive hover crosshair + circular focus dots + floating HTML tooltip (`data-testid={`${testId}-tooltip`}`):
             - Track `hoveredIndex: number | null` via `onMouseMove` on the plot surface (`ratio = clamp((e.clientX - rect.left) / rect.width, 0, 1)`, `targetTime = timeDomain.minTime + ratio * timeDomain.span`, `findNearestPointIndex(series, targetTime)`), and clear on `onMouseLeave`.
             - When `rect.width === 0` (e.g., jsdom tests without layout bounds unless mocked or simulated), guard against division by zero (`rect.width > 0 ? ... : 0`) so jsdom `fireEvent.mouseMove` never produces `NaN`!
             - Tooltip displays `formatTimelineTime(hoveredPoint.sim_time)` and rows for every visible series (`label`, color dot, `cfg.getValue(hoveredPoint)` + `unitLabel`). Flip horizontally (`right` vs `left`) when `hoverPct > 65` so tooltip stays inside container.
             - If `onScrubTime` is provided, `onClick` on the plot calls `onScrubTime(nearestPoint.sim_time)`.
         - Bottom HTML X-axis rail aligned beneath plot displaying `timeDomain.ticks` via `formatTimelineTime(tick)`.

    AVOID: Putting `<text>` or non-uniformly-scaled `<circle>` inside `<svg preserveAspectRatio="none">`, because horizontal stretching distorts text and ellipses.
    AVOID: Using `rect.width` directly without checking `rect.width > 0`, because jsdom defaults `getBoundingClientRect()` to `{ width: 0, left: 0 }` unless mocked and would produce `NaN`.
    USE: HTML percentage overlays for axes, circular point dots, cursors, and hover tooltips combined with `vectorEffect="non-scaling-stroke"` on SVG `<path>` elements.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit
  </verify>
  <done>
    `StatisticsLineChart.tsx` compiles cleanly under strict TypeScript with zero errors.
  </done>
</task>

<task type="auto">
  <name>Build interactive SkuFilterBar component for per-item inventory filtering</name>
  <files>
    warehouse_sim/frontend/src/components/statistics/SkuFilterBar.tsx
  </files>
  <action>
    Create `warehouse_sim/frontend/src/components/statistics/SkuFilterBar.tsx` implementing the ROADMAP Nice-to-Have interactive item filter pills for the High Bay Reserve Pallets and SCP Picking Reserve Cases charts.

    Steps:
    1. Define clear props:
       - `testId: string`
       - `itemKeys: string[]`
       - `selectedKeys: Set<string>`
       - `showTotal: boolean`
       - `currentByItem: Record<string, number>`
       - `unitLabel: string` (e.g., `'plt'` or `'cs'`)
       - `totalValue: number`
       - `getColorForKey: (key: string, index: number) => string`
       - `onToggleTotal: () => void`
       - `onToggleItem: (key: string) => void`
       - `onSelectAll: () => void`
       - `onSelectNonZero: () => void`
       - `onSelectTop5: () => void`
       - `onClearItems: () => void`
    2. Render compact toolbar + wrap/scroll pill container (`data-testid={testId}`):
       - Header row with summary count (`{selectedKeys.size} / {itemKeys.length} SKUs shown`), Total aggregate toggle pill (`data-testid={`${testId}-total-toggle`}`, `aria-pressed={showTotal}`, displaying `Total: {totalValue} {unitLabel}`), and quick preset buttons:
         - `All` (`data-testid={`${testId}-preset-all`}`)
         - `Non-Zero` (`data-testid={`${testId}-preset-nonzero`}`)
         - `Top 5` (`data-testid={`${testId}-preset-top5`}`)
         - `Clear` (`data-testid={`${testId}-preset-clear`}`)
       - Responsive scrollable/wrapped SKU pill row (`max-h-24 overflow-y-auto flex flex-wrap gap-1.5`) so 8 SKUs or 18+ SKUs render cleanly without expanding card height excessively:
         - If `itemKeys.length === 0`, show subtle `"No per-item SKU records yet"` hint.
         - Otherwise render one `<button type="button">` per SKU (`data-testid={`${testId}-sku-${key}`}`, `aria-pressed={isSelected}`) with matching color dot, `key` label, and current count (`currentByItem[key] ?? 0`).

    AVOID: Hardcoding SKU IDs (e.g., `SKU-1001`) in the component, because profiles define varying SKU catalogs (`SKU-1001..`, `SKU-HT-101..`, or custom test SKUs).
    USE: Dynamic `itemKeys` passed from `extractSortedSkuKeys` and `aria-pressed` semantics matching `OrderTimelinePage.tsx` chips.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit
  </verify>
  <done>
    `SkuFilterBar.tsx` compiles cleanly under strict TypeScript with zero errors.
  </done>
</task>

<task type="auto">
  <name>Add behavioral Vitest tests for StatisticsLineChart and SkuFilterBar</name>
  <files>
    warehouse_sim/frontend/src/components/statistics/__tests__/StatisticsLineChart.test.tsx
  </files>
  <action>
    Write comprehensive behavioral tests in `warehouse_sim/frontend/src/components/statistics/__tests__/StatisticsLineChart.test.tsx` exercising real DOM rendering, pointer interactions, edge cases, and filter pill interactions.

    Steps:
    1. Test `StatisticsLineChart`:
       - Multi-series rendering: renders title, Y-axis integer ticks, X-axis `HH:MM:SS` ticks, SVG paths for visible series, and LIVE cursor (`LIVE 00:02:00`).
       - Legend toggling: clicking a series legend button calls `onToggleSeries(id)` and updates `aria-pressed` / hides path when `visible: false`.
       - Hover crosshair & tooltip: mock `getBoundingClientRect()` on the plot element (`{ left: 0, width: 400, top: 0, height: 220, right: 400, bottom: 220 }`), fire `mouseMove` at `clientX: 200`, assert `tooltip` appears with nearest point's `HH:MM:SS` timestamp and exact numeric values for visible series (omitting hidden series!), and disappears on `mouseLeave`.
       - Click-to-scrub: when `onScrubTime` is passed and `mouse` clicks on plot, asserts `onScrubTime` receives the nearest `sim_time`.
       - `REPLAY` cursor rendering: renders `REPLAY` badge and dashed cursor styling when `mode === 'REPLAY'`.
       - Edge case — empty `series`: renders empty message without throwing or producing `NaN`.
       - Edge case — single-point `t = 0` (`series = [{ sim_time: 0, ... }]`, `minSimTime = 0`, `maxSimTime = 0`): renders single-point dot marker (`single-point-...`) and valid SVG path with zero `NaN` attributes.
       - Edge case — all-zero Y values: Y-axis displays clean integer ticks (`0` and `1`, never `0.5` or `0.25`).
    2. Test `SkuFilterBar`:
       - Renders `Total` toggle, `All`, `Non-Zero`, `Top 5`, `Clear` buttons, and dynamic SKU pills (`SKU-1001`, `SKU-HT-101`, etc.) with `aria-pressed` reflecting `selectedKeys` and live count badges.
       - Clicking `Total`, individual SKU pills, and each preset button invokes the exact corresponding handler.
       - Renders cleanly with 18 SKUs without crashing and displays empty hint when `itemKeys` is `[]`.

    AVOID: Snapshot-only tests or asserting mocked helper return values without testing actual rendered DOM, SVG attributes, and pointer/click handlers.
    USE: `@testing-library/react` `render`, `screen`, `fireEvent`, and `within` assertions on real rendered output.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit && npx vitest run src/components/statistics/__tests__/StatisticsLineChart.test.tsx
  </verify>
  <done>
    All tests in `StatisticsLineChart.test.tsx` pass completely and `tsc --noEmit` exits 0.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `StatisticsLineChart.tsx` renders multi-series pure-SVG charts with HTML integer Y-ticks, `HH:MM:SS` X-ticks, LIVE/REPLAY cursor, markers, single-point `t = 0` dot markers, empty states, legend toggles, and hover crosshair/tooltip.
- [ ] `SkuFilterBar.tsx` renders interactive `Total` and per-SKU pills plus `All`/`Non-Zero`/`Top 5`/`Clear` presets for arbitrary dynamic SKU sets.
- [ ] `cd warehouse_sim/frontend && npx tsc --noEmit && npx vitest run src/components/statistics/__tests__/StatisticsLineChart.test.tsx` passes with zero errors.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero new npm packages added
