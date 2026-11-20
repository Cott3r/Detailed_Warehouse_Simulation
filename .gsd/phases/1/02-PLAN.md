---
phase: 1
plan: "02"
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/frontend/src/types/warehouse.ts
  - warehouse_sim/frontend/src/utils/orderTimeline.ts
  - warehouse_sim/frontend/src/types/__tests__/warehouse.test.ts
  - warehouse_sim/frontend/src/utils/__tests__/orderTimeline.test.ts
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Frontend OrderTimelineStage TypeScript interface includes optional nullable instance_id, label, entity_id, and entity_code fields, and EntityOrderLineage / PIO inspection types remain compatible."
    - "orderTimeline.ts computes deterministic per-row vertical sub-lane layouts (STAGE_LANE_ORDER, computeOrderRowLayout, getStageBarTestId) so every visible stage type and every instance of the same stage occupies its own non-overlapping vertical sub-lane."
    - "computeStageSegmentStyle, computeTimelineBounds, and filterOrdersForDisplay retain their exact signatures and backward-compatible outputs for legacy single-instance stage payloads."
  artifacts:
    - "warehouse_sim/frontend/src/types/warehouse.ts extends OrderTimelineStage"
    - "warehouse_sim/frontend/src/utils/orderTimeline.ts exports computeOrderRowLayout and sub-lane layout helpers"
    - "warehouse_sim/frontend/src/types/__tests__/warehouse.test.ts validates legacy and multi-instance stage contracts"
    - "warehouse_sim/frontend/src/utils/__tests__/orderTimeline.test.ts covers multi-stage and multi-instance sub-lane allocation"
  key_links:
    - "computeOrderRowLayout consumes OrderTimelineItem and computeStageSegmentStyle to produce OrderRowLaneLayout consumed by OrderTimelineChart"
---

# Plan 1.2: Frontend Types & Multi-Lane Sub-Lane Layout Engine

## Objective
Update the frontend TypeScript `OrderTimelineStage` contract and build a pure, deterministic vertical sub-lane layout engine in `orderTimeline.ts` that maps each visible stage type and each stage instance on a Picking Order (PIO) to non-overlapping vertical sub-lanes with unique React keys, `data-testid` values, and synchronized row heights.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/1/RESEARCH.md`
- `warehouse_sim/frontend/src/types/warehouse.ts`
- `warehouse_sim/frontend/src/utils/orderTimeline.ts`
- `warehouse_sim/frontend/src/types/__tests__/warehouse.test.ts`
- `warehouse_sim/frontend/src/utils/__tests__/orderTimeline.test.ts`

## Tasks

<task type="auto">
  <name>Extend OrderTimelineStage and PIO lineage types in warehouse.ts</name>
  <files>
    warehouse_sim/frontend/src/types/warehouse.ts
    warehouse_sim/frontend/src/types/__tests__/warehouse.test.ts
  </files>
  <action>
    Update `OrderTimelineStage` in `warehouse_sim/frontend/src/types/warehouse.ts` (lines 505-511) with optional nullable metadata matching the backend Pydantic schema:
    ```ts
    export interface OrderTimelineStage {
      stage: OrderLifecycleStage;
      status: OrderStageStatus;
      start_sim_time?: number | null;
      end_sim_time?: number | null;
      duration_s?: number | null;
      instance_id?: string | null;
      label?: string | null;
      entity_id?: string | null;
      entity_code?: string | null;
    }
    ```
    Also add optional exported helper interfaces (or keep `EntityInspectorDetail.order_lineage` compatible, e.g., `PIOStageRPOItem`, `PIOStageTPOItem` if helpful for `EntityInspector.tsx` consumption without breaking `Record<string, unknown>`).

    Update `warehouse_sim/frontend/src/types/__tests__/warehouse.test.ts` to verify both minimal 5-field `OrderTimelineStage` objects (backward compatibility) and multi-instance `OrderTimelineStage` objects carrying `instance_id`, `label`, `entity_id`, and `entity_code`.

    AVOID: Making any new field required on `OrderTimelineStage` or modifying `OrderTimelineItem` / `OrderTimelineResponse` required properties, because existing tests in `warehouse.test.ts`, `orderTimeline.test.ts`, `OrderTimelinePage.test.tsx`, and `App.test.tsx` construct mock stages with only the original fields.
    USE: Optional nullable (`?: string | null`) fields matching Python `Optional[...] = None`.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend run test -- src/types/__tests__/warehouse.test.ts
  </verify>
  <done>
    `warehouse.test.ts` passes and `tsc --noEmit` stays compatible with both legacy and multi-instance `OrderTimelineStage` shapes.
  </done>
</task>

<task type="auto">
  <name>Implement pure vertical sub-lane layout calculation in orderTimeline.ts</name>
  <files>
    warehouse_sim/frontend/src/utils/orderTimeline.ts
  </files>
  <action>
    Keep `STAGE_VISUAL_META`, `computeTimelineBounds`, `formatTimelineTime`, `formatDuration`, `timeToPercent`, `computeStageSegmentStyle`, and `filterOrdersForDisplay` intact with identical signatures and outputs.

    Add pure multi-lane layout constants, types, and functions to `warehouse_sim/frontend/src/utils/orderTimeline.ts`:
    1. `export const STAGE_LANE_ORDER: readonly OrderLifecycleStage[] = ['PLANNED', 'REPACKING', 'PICKING', 'SHIPPING', 'SHIPPED', 'BLOCKED'];`
    2. Layout constants:
       - `SUB_LANE_HEIGHT_PX = 24`
       - `SUB_LANE_GAP_PX = 4`
       - `ROW_VERTICAL_PADDING_PX = 8`
       - `MIN_ROW_HEIGHT_PX = 52`
    3. Interfaces:
       - `OrderTimelineStageLane`: `{ stage: OrderTimelineStage; segment: Extract<StageSegmentGeometry, { visible: true }>; laneIndex: number; topPx: number; heightPx: number; occurrenceIndex: number; stageInstanceCount: number; instanceKey: string; reactKey: string; testId: string; barLabel: string; }`
       - `OrderRowLaneLayout`: `{ lanes: OrderTimelineStageLane[]; laneCount: number; rowHeightPx: number; }`
    4. `getStageBarTestId(pioNumber: string, stage: OrderTimelineStage, occurrenceIndex: number, stageInstanceCount: number): string`:
       - When `stageInstanceCount <= 1`: return `order-stage-bar-${pioNumber}-${stage.stage}` (100% backward-compatible with all existing `OrderTimelinePage.test.tsx` `getByTestId` assertions!).
       - When `stageInstanceCount > 1`: return `order-stage-bar-${pioNumber}-${stage.stage}-${stage.instance_id ?? String(occurrenceIndex + 1)}` (guaranteeing unique deterministic `data-testid` per instance, whether `instance_id` is supplied by the backend or omitted in manual fixtures).
    5. `computeOrderRowLayout(order: OrderTimelineItem, bounds: TimelineBounds, currentSimTime: number): OrderRowLaneLayout`:
       - Evaluate `computeStageSegmentStyle(stage, bounds, currentSimTime)` for each `stage` in `order.stages`; keep only `visible === true` items.
       - Group/order visible items deterministically by `STAGE_LANE_ORDER.indexOf(stage.stage)` while preserving original array order among multiple instances of the same `stage.stage` (stable sort).
       - Count visible instances per `stage.stage` (`stageCounts`) and track per-stage `occurrenceIndex` (`0, 1, 2...`).
       - Compute `laneCount = visibleEntries.length`, `contentHeight = laneCount > 0 ? laneCount * SUB_LANE_HEIGHT_PX + (laneCount - 1) * SUB_LANE_GAP_PX : 0`, `rowHeightPx = Math.max(MIN_ROW_HEIGHT_PX, ROW_VERTICAL_PADDING_PX * 2 + contentHeight)`, and `startOffsetPx = laneCount > 0 ? Math.round((rowHeightPx - contentHeight) / 2) : ROW_VERTICAL_PADDING_PX`.
       - Assign each visible entry its own distinct `laneIndex = 0 .. laneCount - 1`, `topPx = startOffsetPx + laneIndex * (SUB_LANE_HEIGHT_PX + SUB_LANE_GAP_PX)`, `heightPx = SUB_LANE_HEIGHT_PX - 2` (22px bar centered cleanly inside 24px lane), `instanceKey = stage.instance_id ?? String(occurrenceIndex + 1)`, `reactKey = `${order.pio_id}-${stage.stage}-${stage.instance_id ?? occurrenceIndex}`` (if duplicate `instance_id` ever appeared in bad input, append `-${laneIndex}` so React keys can never collide), `testId = getStageBarTestId(...)`, and `barLabel = stage.label?.trim() || stage.entity_code?.trim() || STAGE_VISUAL_META[stage.stage]?.shortLabel || stage.stage`.

    AVOID: Modifying the return shape or behavior of `computeStageSegmentStyle` (existing tests assert `toEqual` on exact objects), and avoid collapsing multiple visible stages onto the same `topPx` or omitting `PLANNED`/`SHIPPED`/`BLOCKED` from `STAGE_LANE_ORDER`.
    USE: Pure deterministic helper functions in `orderTimeline.ts` so layout logic is testable independently of React/DOM.
  </action>
  <verify>
    npx --prefix warehouse_sim/frontend tsc --noEmit
  </verify>
  <done>
    `orderTimeline.ts` compiles cleanly with zero TypeScript errors and exports `STAGE_LANE_ORDER`, `computeOrderRowLayout`, and `getStageBarTestId`.
  </done>
</task>

<task type="auto">
  <name>Add unit tests for sub-lane layout engine in orderTimeline.test.ts</name>
  <files>
    warehouse_sim/frontend/src/utils/__tests__/orderTimeline.test.ts
  </files>
  <action>
    Add a `describe('computeOrderRowLayout', ...)` block in `warehouse_sim/frontend/src/utils/__tests__/orderTimeline.test.ts` testing:
    1. Canonical stage lane ordering (`PLANNED` < `REPACKING` < `PICKING` < `SHIPPING` < `SHIPPED` < `BLOCKED`) even when `order.stages` arrives out-of-order, with `PENDING` stages excluded and every visible stage assigned strictly increasing, non-overlapping `topPx` values (`next.topPx >= prev.topPx + prev.heightPx`).
    2. Multiple instances of `REPACKING` (e.g., 3 RPOs, two overlapping in time and one without `instance_id`) and multiple instances of `SHIPPING` / `PICKING`: each receives a distinct `laneIndex`, non-overlapping `topPx`, unique `reactKey`, unique `testId` (`order-stage-bar-PIO-001-REPACKING-RPO-000001`, etc., or `-1`/`-2` when `instance_id` is absent), and expected `barLabel`.
    3. Single-instance stages preserve exact legacy `data-testid` (`order-stage-bar-PIO-001-REPACKING`) even when `instance_id` is set.
    4. Row height scales monotonically with `laneCount` and respects `MIN_ROW_HEIGHT_PX` when `laneCount` is `0` or `1`.

    AVOID: Altering any existing `describe` assertions in `orderTimeline.test.ts`.
    USE: Pure input/output unit assertions against `computeOrderRowLayout`.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend run test -- src/utils/__tests__/orderTimeline.test.ts src/types/__tests__/warehouse.test.ts
  </verify>
  <done>
    All tests in `orderTimeline.test.ts` and `warehouse.test.ts` pass with 0 warnings/failures.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `OrderTimelineStage` in `warehouse.ts` supports optional `instance_id`, `label`, `entity_id`, `entity_code`.
- [ ] `computeOrderRowLayout` places every visible stage type and every stage instance on its own non-overlapping vertical sub-lane (`laneIndex`, `topPx`, `heightPx`, `rowHeightPx`).
- [ ] Single-instance stages keep `order-stage-bar-${pio_number}-${stage}` test IDs while multi-instance stages get unique deterministic test IDs and React keys.
- [ ] `warehouse.test.ts` and `orderTimeline.test.ts` pass and `tsc --noEmit` succeeds.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in tests
