---
phase: 4
plan: 2
wave: 2
depends_on:
  - "01"
files_modified:
  - warehouse_sim/frontend/src/components/ExportRepackingModal.tsx
  - warehouse_sim/frontend/src/components/ControlHeader.tsx
  - warehouse_sim/frontend/src/components/ReplayTimeline.tsx
  - warehouse_sim/frontend/src/App.tsx
  - warehouse_sim/frontend/src/components/__tests__/ExportRepackingModal.test.tsx
  - warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx
  - warehouse_sim/frontend/src/components/__tests__/ReplayTimeline.test.tsx
  - warehouse_sim/frontend/src/__tests__/App.test.tsx
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "`ExportRepackingModal.tsx` renders nothing (`null`) when `isExportModalOpen` is `false`, and when open renders an accessible modal dialog (`role='dialog'`, `aria-modal='true'`) displaying the active profile, state, `LIVE` or `REPLAY` mode badge, target simulation timestamp, live Zone 3 capacity ($S$) & Zone 2 station count ($A$), and controls for `t_bucket_duration`, `t_max`, `demand_time_basis`, `only_active_items`, `include_derived_fields`, `safety_limit_s_lim`, `max_station_spread_z_delta`, `solver_strategy`, `time_limit_seconds`, `run_id`, objective weights `w1..w4`, penalties `alpha_1`/`alpha_2`, and `strict_deadline_mode`."
    - "Submitting `ExportRepackingModal` performs client-side validation (horizon bounds, weight normalization $\\sum w_k = 1.0$, penalty convexity $\\alpha_2 > \\alpha_1 > 0$, capacity $1 \\le S_{\\text{lim}} < S$, spread $0 \\le Z_\\Delta \\le A$), calls `exportRepackingYaml`, triggers browser `.yaml` download via `triggerYamlFileDownload`, and surfaces inline error or success banners."
    - "`ControlHeader.tsx` (`data-testid='open-export-yaml-modal-btn'`) and `ReplayTimeline.tsx` (`data-testid='timeline-export-yaml-btn'`) expose Export YAML trigger buttons calling `setExportModalOpen?.(true)`, and `App.tsx` mounts `<ExportRepackingModal />` alongside `<OrderGeneratorModal />` without breaking any existing component tests."
  artifacts:
    - "warehouse_sim/frontend/src/components/ExportRepackingModal.tsx created."
    - "warehouse_sim/frontend/src/components/ControlHeader.tsx, ReplayTimeline.tsx, and App.tsx updated to trigger and mount `ExportRepackingModal`."
    - "warehouse_sim/frontend/src/components/__tests__/ExportRepackingModal.test.tsx created and ControlHeader.test.tsx, ReplayTimeline.test.tsx, and App.test.tsx updated with export trigger & modal integration tests."
  key_links:
    - "`ControlHeader.tsx` and `ReplayTimeline.tsx` invoke `setExportModalOpen?.(true)` on click, opening `ExportRepackingModal` bound to the store's current `mode` (`LIVE` or `REPLAY`) and `replaySimTime`."
    - "`ExportRepackingModal.tsx` calls `useSimStore.getState().exportRepackingYaml(...)` and `triggerYamlFileDownload(result.yamlContent, result.filename)` from `services/api.ts`."
---

# Plan 4.2: React UI `ExportRepackingModal`, Header/Timeline Triggers & Component Vitest Coverage

## Objective
Build the `ExportRepackingModal.tsx` component supporting all Section 5.1 horizon, capacity, policy, and scope parameters in both `LIVE` and `REPLAY` modes, wire Export YAML trigger buttons into `ControlHeader.tsx` and `ReplayTimeline.tsx`, mount `<ExportRepackingModal />` in `App.tsx`, and add comprehensive Vitest component tests.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/phases/4/RESEARCH.md`
- `warehouse_sim/frontend/src/types/warehouse.ts`
- `warehouse_sim/frontend/src/services/api.ts`
- `warehouse_sim/frontend/src/store/useSimStore.ts`
- `warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx`
- `warehouse_sim/frontend/src/components/ControlHeader.tsx`
- `warehouse_sim/frontend/src/components/ReplayTimeline.tsx`
- `warehouse_sim/frontend/src/App.tsx`
- `warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx`
- `warehouse_sim/frontend/src/components/__tests__/ReplayTimeline.test.tsx`
- `warehouse_sim/frontend/src/__tests__/App.test.tsx`

## Tasks

<task type="auto">
  <name>Create `ExportRepackingModal.tsx` with horizon, capacity, policy, and scope controls for LIVE and REPLAY exports</name>
  <files>
    warehouse_sim/frontend/src/components/ExportRepackingModal.tsx
  </files>
  <action>
    Create `warehouse_sim/frontend/src/components/ExportRepackingModal.tsx` following the industrial dark-slate styling and accessibility conventions of `OrderGeneratorModal.tsx`.

    Steps:
    1. Read state and actions from `useSimStore()`:
       - `isExportModalOpen`, `setExportModalOpen`, `isExportingYaml`, `exportRepackingYaml`, `activeProfileId`, `snapshot`, `mode`, `replaySimTime`, `catalogTotalCount`.
    2. Guard at the top of the component: `if (!isExportModalOpen) return null;`.
    3. Compute live warehouse context values from `snapshot`:
       - `totalCapacityS = Math.max(2, snapshot?.scp_reserve_zone?.max_trays ?? 360, snapshot?.scp_reserve_zone?.current_trays ?? 0)`
       - `defaultSafetyLimit = Math.min(totalCapacityS - 1, Math.max(1, Math.round(0.85 * totalCapacityS)))`
       - `maxStationsA = Math.max(1, snapshot?.repacking_stations?.length ?? 5)`
       - `defaultStationSpread = Math.max(0, maxStationsA - 1)`
       - `targetSimTimeSeconds = mode === 'REPLAY' && replaySimTime !== null ? replaySimTime : (snapshot?.sim_time ?? 0)`
       - Format target timestamp as `HH:MM:SS` (`formatSimTime(targetSimTimeSeconds)`), and show a `LIVE` (emerald) or `REPLAY` (amber) mode badge (`data-testid="export-modal-mode-badge"`) and target timestamp (`data-testid="export-modal-sim-time"`).
    4. Manage controlled form state (with a "Reset Defaults" button `data-testid="export-reset-defaults-btn"`):
       - Primary Horizon & Scope section:
         - `tBucketDuration` (`data-testid="export-t-bucket-duration-input"`, number input, default `'15'`, `> 0` minutes)
         - `tMax` (`data-testid="export-t-max-input"`, integer input, default `'4'`, `1..200` buckets)
         - Display computed planning horizon summary (`t_max * t_bucket_duration` minutes, e.g., `60.0 min total horizon across 4 buckets`).
         - `demandTimeBasis` (`data-testid="export-demand-time-basis-select"`, `<select>` with `'planned_start_time'`, `'latest_finish_time'`, `'planned_finish_time'`, default `'planned_start_time'`).
         - `onlyActiveItems` (`data-testid="export-only-active-items-checkbox"`, checkbox, default `false` — label explaining it filters out idle SKUs with zero inventory and zero demand in the horizon).
         - `includeDerivedFields` (`data-testid="export-include-derived-fields-checkbox"`, checkbox, default `false` — label explaining it includes $LPP_i$, $CO_{i,t}$, and $NS_{i,t}^{\text{pre}}$).
       - Capacity, Policy & Solver section (toggleable via `data-testid="export-advanced-toggle-btn"`, or expanded with clear field testids; default expanded or auto-expanded so all inputs are accessible, or provide a toggle that defaults to open/expandable — make `showAdvanced` default to `true` or toggleable so both direct input access and collapsing work cleanly):
         - Wait: making `showAdvanced` default to `true` (with a collapse toggle button `data-testid="export-advanced-toggle-btn"`) ensures every input (`safety_limit_s_lim`, `max_station_spread_z_delta`, `solver_strategy`, `time_limit_seconds`, `run_id`, `w1..w4`, `alpha_1`, `alpha_2`, `strict_deadline_mode`) is immediately visible in the DOM without extra clicks while still allowing users to collapse it!
         - `safetyLimitSLim` (`data-testid="export-safety-limit-input"`, optional integer input, default `''`, placeholder `Auto (${defaultSafetyLimit} trays, 85% of S=${totalCapacityS})`).
         - `maxStationSpreadZDelta` (`data-testid="export-station-spread-input"`, optional integer input, default `''`, placeholder `Auto (${defaultStationSpread}, A=${maxStationsA} stations)`).
         - `solverStrategy` (`data-testid="export-solver-strategy-input"`, text input or preset, default `'MILP'`).
         - `timeLimitSeconds` (`data-testid="export-time-limit-input"`, number input, default `'60'`, `> 0`).
         - `runId` (`data-testid="export-run-id-input"`, optional text input, default `''`, placeholder `'Auto (<profile>_<state>_t<sec>s)'`).
         - Objective weights `w1`, `w2`, `w3`, `w4` (`data-testid="export-w1-input"`, `"export-w2-input"`, `"export-w3-input"`, `"export-w4-input"`, defaults `'0.4'`, `'0.3'`, `'0.2'`, `'0.1'`, showing live sum $\sum w_k$).
         - Reserve penalties `alpha1NormalPenalty` (`data-testid="export-alpha1-input"`, default `'0.1'`) and `alpha2SafetyPenalty` (`data-testid="export-alpha2-input"`, default `'5.0'`).
         - `strictDeadlineMode` (`data-testid="export-strict-deadline-checkbox"`, checkbox, default `false`).
    5. Client-side validation on submit before calling `exportRepackingYaml`:
       - Verify `tBucketDuration > 0` and finite.
       - Verify `tMax` is an integer between `1` and `200`.
       - If `safetyLimitSLim.trim() !== ''`: verify it is an integer with `1 <= sLim < totalCapacityS` (if `snapshot` is loaded), otherwise display an error mentioning `safety_limit_s_lim` must be between `1` and `total_capacity_s - 1` (`ERR_CAPACITY_CONSISTENCY`).
       - If `maxStationSpreadZDelta.trim() !== ''`: verify it is an integer with `0 <= zDelta <= maxStationsA`.
       - Verify `solverStrategy.trim().length > 0` and `timeLimitSeconds > 0`.
       - Verify `w1, w2, w3, w4` are finite numbers `>= 0` and `Math.abs(w1 + w2 + w3 + w4 - 1.0) <= 1e-4` (`ERR_WEIGHT_NORMALIZATION`).
       - Verify `alpha1NormalPenalty > 0`, `alpha2SafetyPenalty > 0`, and `alpha2SafetyPenalty > alpha1NormalPenalty` (`ERR_CONVEX_PENALTY`).
       - On validation error, set `errorMessage` and render `data-testid="export-modal-error-banner"`.
    6. On valid submit:
       - Clear `errorMessage` and `successMessage`.
       - Call `const res = await exportRepackingYaml(options)` and `triggerYamlFileDownload(res.yamlContent, res.filename)`.
       - Set `successMessage` (`Downloaded ${res.filename}`) rendered in `data-testid="export-modal-success-banner"`.
       - On API rejection (`422` / `404`), catch the error and display `err.message` in `data-testid="export-modal-error-banner"`.

    AVOID: Rendering the modal DOM when `isExportModalOpen` is `false`, because `App.test.tsx` queries `screen.getByRole('dialog')` when `isOrderModalOpen` is `true` and expects a single dialog element.
    USE: `role="dialog"` and `aria-modal="true"` with `data-testid="export-repacking-modal"` only when `isExportModalOpen` is `true`.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend exec tsc -- --noEmit
  </verify>
  <done>
    `ExportRepackingModal.tsx` compiles cleanly and supports all Section 5.1 export parameters, client/server validation feedback, and browser YAML download triggering.
  </done>
</task>

<task type="auto">
  <name>Wire Export YAML trigger buttons into `ControlHeader.tsx` and `ReplayTimeline.tsx` and mount `ExportRepackingModal` in `App.tsx`</name>
  <files>
    warehouse_sim/frontend/src/components/ControlHeader.tsx
    warehouse_sim/frontend/src/components/ReplayTimeline.tsx
    warehouse_sim/frontend/src/App.tsx
  </files>
  <action>
    Add Export YAML trigger buttons to `ControlHeader.tsx` and `ReplayTimeline.tsx`, and mount `<ExportRepackingModal />` in `App.tsx`.

    Steps:
    1. In `warehouse_sim/frontend/src/components/ControlHeader.tsx`:
       - Import `Download` from `'lucide-react'`.
       - Read `setExportModalOpen` from `useSimStore()`.
       - Next to the `"Generate Orders"` button (around line 471), add an `"Export YAML"` button:
         - `type="button"`
         - `data-testid="open-export-yaml-modal-btn"`
         - `title="Export Section 5.1 Repacking Optimization YAML"`
         - `disabled={!activeProfileId && !snapshot}`
         - `onClick={() => setExportModalOpen?.(true)}`
         - Label: `<Download className="w-3.5 h-3.5 text-amber-400" /><span>Export YAML</span>`
    2. In `warehouse_sim/frontend/src/components/ReplayTimeline.tsx`:
       - Import `Download` from `'lucide-react'`.
       - Read `setExportModalOpen` from `useSimStore()`.
       - In the top-right action bar next to `timeline-save-checkpoint-btn` (around line 690, visible in both `LIVE` and `REPLAY` modes when `activeActionPanel === null`), add an `"Export YAML"` button:
         - `type="button"`
         - `data-testid="timeline-export-yaml-btn"`
         - `title="Export Section 5.1 Repacking Optimization YAML at current timeline timestamp"`
         - `onClick={() => setExportModalOpen?.(true)}`
         - Label: `<Download className="w-3 h-3 text-amber-400" /><span>Export YAML</span>`
    3. In `warehouse_sim/frontend/src/App.tsx`:
       - Import `ExportRepackingModal` from `'./components/ExportRepackingModal'`.
       - Mount `<ExportRepackingModal />` right after `<OrderGeneratorModal />` at the bottom of the root container.

    AVOID: Calling `setExportModalOpen(true)` without optional chaining `setExportModalOpen?.(true)`, or using button labels that collide with existing `/switch to/i`, `/Generate Orders/i`, `/Save Checkpoint/i`, or `/Step Forward/i` queries in `ControlHeader.test.tsx` and `ReplayTimeline.test.tsx`.
    USE: `setExportModalOpen?.(true)` and explicit `data-testid="open-export-yaml-modal-btn"` / `data-testid="timeline-export-yaml-btn"`.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend exec vitest -- run src/components/__tests__/ControlHeader.test.tsx src/components/__tests__/ReplayTimeline.test.tsx src/__tests__/App.test.tsx
  </verify>
  <done>
    `ControlHeader.tsx`, `ReplayTimeline.tsx`, and `App.tsx` wire and mount the export modal while all existing tests in `ControlHeader.test.tsx`, `ReplayTimeline.test.tsx`, and `App.test.tsx` pass.
  </done>
</task>

<task type="auto">
  <name>Add Vitest component tests for `ExportRepackingModal`, `ControlHeader`, `ReplayTimeline`, and `App`</name>
  <files>
    warehouse_sim/frontend/src/components/__tests__/ExportRepackingModal.test.tsx
    warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx
    warehouse_sim/frontend/src/components/__tests__/ReplayTimeline.test.tsx
    warehouse_sim/frontend/src/__tests__/App.test.tsx
  </files>
  <action>
    Create `warehouse_sim/frontend/src/components/__tests__/ExportRepackingModal.test.tsx` and extend `ControlHeader.test.tsx`, `ReplayTimeline.test.tsx`, and `App.test.tsx` to verify the complete UI export workflow in both `LIVE` and `REPLAY` modes.

    Steps:
    1. Create `warehouse_sim/frontend/src/components/__tests__/ExportRepackingModal.test.tsx` testing:
       - Returns `null` when `isExportModalOpen` is `false`.
       - Renders dialog in `LIVE` mode showing profile name, state name, `LIVE` badge, current `snapshot.sim_time_formatted`, Zone 3 max trays ($S$), and Zone 2 station count ($A$).
       - Renders dialog in `REPLAY` mode (`mode: 'REPLAY', replaySimTime: 185`) showing `REPLAY` badge and scrubbed timestamp `00:03:05` (and `00:00:00` when `replaySimTime: 0`).
       - Default submission calls `exportRepackingYaml` with `{ tBucketDuration: 15, tMax: 4, solverStrategy: 'MILP', timeLimitSeconds: 60, w1: 0.4, w2: 0.3, w3: 0.2, w4: 0.1, alpha1NormalPenalty: 0.1, alpha2SafetyPenalty: 5.0, strictDeadlineMode: false, demandTimeBasis: 'planned_start_time', includeDerivedFields: false, onlyActiveItems: false }`, triggers `triggerYamlFileDownload`, and shows `export-modal-success-banner` with the filename.
       - Custom submission with edited `t_bucket_duration`, `t_max`, `safety_limit_s_lim`, `max_station_spread_z_delta`, `solver_strategy`, `time_limit_seconds`, `run_id`, `w1..w4`, `alpha_1`, `alpha_2`, `strict_deadline_mode`, `demand_time_basis`, `only_active_items`, and `include_derived_fields` forwards all parsed values accurately.
       - Client-side validation blocks submission and displays `export-modal-error-banner` when:
         - Objective weights `w1..w4` do not sum to `1.0` (`ERR_WEIGHT_NORMALIZATION`).
         - `alpha_1_normal_penalty >= alpha_2_safety_penalty` (`ERR_CONVEX_PENALTY`).
         - `safety_limit_s_lim >= totalCapacityS` (`ERR_CAPACITY_CONSISTENCY`).
         - `max_station_spread_z_delta > maxStationsA`.
       - Server-side `422` rejection (e.g., `ERR_STRICT_DEADLINE_INFEASIBLE: ...`) displays the error in `export-modal-error-banner`.
       - Clicking close button or backdrop calls `setExportModalOpen(false)`.
    2. In `warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx`:
       - Add a test verifying `open-export-yaml-modal-btn` is rendered, disabled when `!activeProfileId && !snapshot`, and calls `setExportModalOpen(true)` when clicked.
    3. In `warehouse_sim/frontend/src/components/__tests__/ReplayTimeline.test.tsx`:
       - Add a test verifying `timeline-export-yaml-btn` is rendered in both `LIVE` and `REPLAY` modes and calls `setExportModalOpen(true)` when clicked.
    4. In `warehouse_sim/frontend/src/__tests__/App.test.tsx`:
       - Add a test verifying that clicking `open-export-yaml-modal-btn` in `ControlHeader` opens `ExportRepackingModal` (`data-testid="export-repacking-modal"`), and when `mode === 'REPLAY'` with `replaySimTime: 100`, displays the `REPLAY` mode badge and `00:01:40` target timestamp.

    AVOID: Leaving open modals or un-restored spies between test cases.
    USE: `useSimStore.setState(...)` in `beforeEach` and `vi.restoreAllMocks()` in `afterEach`.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend exec vitest -- run src/components/__tests__/ExportRepackingModal.test.tsx src/components/__tests__/ControlHeader.test.tsx src/components/__tests__/ReplayTimeline.test.tsx src/__tests__/App.test.tsx
  </verify>
  <done>
    All tests in `ExportRepackingModal.test.tsx`, `ControlHeader.test.tsx`, `ReplayTimeline.test.tsx`, and `App.test.tsx` pass.
  </done>
</task>

## Must-Haves
- [ ] `ExportRepackingModal.tsx` allows configuring `t_bucket_duration`, `t_max`, `demand_time_basis`, `only_active_items`, `include_derived_fields`, and optional capacity/policy/solver parameters (`safety_limit_s_lim`, `max_station_spread_z_delta`, `solver_strategy`, `time_limit_seconds`, `run_id`, `w1..w4`, `alpha_1`, `alpha_2`, `strict_deadline_mode`) in both `LIVE` and `REPLAY` modes.
- [ ] `ControlHeader.tsx` and `ReplayTimeline.tsx` provide Export YAML trigger buttons and `App.tsx` mounts `<ExportRepackingModal />`.
- [ ] Component Vitest suites (`ExportRepackingModal.test.tsx`, `ControlHeader.test.tsx`, `ReplayTimeline.test.tsx`, `App.test.tsx`) pass with zero regressions.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero regressions in existing frontend component tests
