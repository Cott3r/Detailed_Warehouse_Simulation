---
phase: 4
plan: 2
status: complete
tasks_completed: 3/3
commits:
  - 3bf356a
  - 677476d
  - 4805645
files_modified:
  - warehouse_sim/frontend/src/components/ExportRepackingModal.tsx
  - warehouse_sim/frontend/src/components/ControlHeader.tsx
  - warehouse_sim/frontend/src/components/ReplayTimeline.tsx
  - warehouse_sim/frontend/src/App.tsx
  - warehouse_sim/frontend/src/components/__tests__/ExportRepackingModal.test.tsx
  - warehouse_sim/frontend/src/components/__tests__/ControlHeader.test.tsx
  - warehouse_sim/frontend/src/components/__tests__/ReplayTimeline.test.tsx
  - warehouse_sim/frontend/src/__tests__/App.test.tsx
deviations: 1
---

# Summary — Plan 4.2: React UI `ExportRepackingModal`, Header/Timeline Triggers & Component Vitest Coverage

## What Was Built
1. **Section 5.1 Repacking Export Modal (`ExportRepackingModal.tsx`):**
   - Renders `null` when `isExportModalOpen` is `false` (preserving single-dialog queries in `App.test.tsx`), and renders an accessible modal dialog (`role="dialog"`, `aria-modal="true"`, `data-testid="export-repacking-modal"`) when open.
   - Displays active `profile_name`, `state_name`, `LIVE` (emerald) or `REPLAY` (amber) mode badge (`export-modal-mode-badge`), target simulation timestamp (`export-modal-sim-time`, using `formatTimelineTime(replaySimTime)` in `REPLAY` mode or `snapshot.sim_time_formatted` in `LIVE` mode), Zone 3 capacity $S$ (`export-modal-capacity-s`), Zone 2 repacking station count $A$ (`export-modal-stations-a`), and catalog SKU count.
   - Provides controlled inputs for horizon & scope (`t_bucket_duration`, `t_max`, live computed horizon summary, `demand_time_basis`, `only_active_items`, `include_derived_fields`) and collapsible capacity/policy/solver parameters (`safety_limit_s_lim`, `max_station_spread_z_delta`, `solver_strategy`, `time_limit_seconds`, `run_id`, objective weights `w1..w4` with live $\sum w_k$ preview, penalties `alpha_1` / `alpha_2`, and `strict_deadline_mode`), plus "Reset Defaults" (`export-reset-defaults-btn`), close button, backdrop click, and `Escape` key dismissal.
   - Enforces client-side validation (`t_bucket_duration > 0`, integer `1 <= t_max <= 200`, `1 <= safety_limit_s_lim < S` yielding `ERR_CAPACITY_CONSISTENCY`, `0 <= max_station_spread_z_delta <= A`, non-empty `solver_strategy`, `time_limit_seconds > 0`, non-negative weights summing to `1.0 ± 1e-4` yielding `ERR_WEIGHT_NORMALIZATION`, and `alpha_2 > alpha_1 > 0` yielding `ERR_CONVEX_PENALTY`), calls `exportRepackingYaml`, triggers `.yaml` file download via `api.triggerYamlFileDownload`, and renders inline `export-modal-success-banner` or `export-modal-error-banner` (including backend `422`/`404` rejections).

2. **Header & Timeline Triggers and Root Mounting (`ControlHeader.tsx`, `ReplayTimeline.tsx`, `App.tsx`):**
   - Added `Export YAML` trigger button (`data-testid="open-export-yaml-modal-btn"`, disabled when `!activeProfileId && !snapshot`) next to `Generate Orders` in `ControlHeader.tsx` calling `setExportModalOpen?.(true)`.
   - Added `Export YAML` trigger button (`data-testid="timeline-export-yaml-btn"`) next to `timeline-save-checkpoint-btn` in `ReplayTimeline.tsx` (visible in both `LIVE` and `REPLAY` modes) calling `setExportModalOpen?.(true)`.
   - Mounted `<ExportRepackingModal />` alongside `<OrderGeneratorModal />` in `App.tsx`.

3. **Component & Shell Vitest Coverage (`ExportRepackingModal.test.tsx`, `ControlHeader.test.tsx`, `ReplayTimeline.test.tsx`, `App.test.tsx`):**
   - Created `ExportRepackingModal.test.tsx` (`11` tests) covering hidden state, `LIVE` and `REPLAY` (including `replaySimTime: 0`) rendering, default & custom submissions, YAML download invocation, all client-side validation blocks, `422` error propagation, reset/collapse controls, and close/backdrop/Escape handling.
   - Extended `ControlHeader.test.tsx` (`+1` test -> `23` total), `ReplayTimeline.test.tsx` (`+1` test -> `18` total), and `App.test.tsx` (`+1` test -> `30` total) verifying trigger buttons, disabled states, and end-to-end modal launch in `REPLAY` mode.

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Create `ExportRepackingModal.tsx` with horizon, capacity, policy, and scope controls for LIVE and REPLAY exports | `3bf356a` | ✅ |
| 2 | Wire Export YAML trigger buttons into `ControlHeader.tsx` and `ReplayTimeline.tsx` and mount `ExportRepackingModal` in `App.tsx` | `677476d` | ✅ |
| 3 | Add Vitest component tests for `ExportRepackingModal`, `ControlHeader`, `ReplayTimeline`, and `App` | `4805645` | ✅ |

## Deviations Applied
- `[Rule 1 - Bug]` Added `noValidate` to `<form>` and `step="any"` on `alpha1NormalPenalty` / `alpha2SafetyPenalty` inputs in `warehouse_sim/frontend/src/components/ExportRepackingModal.tsx` (committed with `4805645`) because HTML5 native constraint validation (`min="0.001"` + `step="0.1"`) blocked `onSubmit` in jsdom and prevented custom client-side validation error banners from firing.
- Note on CLI invocation directory: `npm --prefix warehouse_sim/frontend exec` executes from the workspace root rather than `warehouse_sim/frontend`, so TypeScript and Vitest runs were verified via `./warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit`, `npm --prefix warehouse_sim/frontend test -- ...`, and `npm --prefix warehouse_sim/frontend run verify`.

## Verification
- `npm --prefix warehouse_sim/frontend test -- src/components/__tests__/ExportRepackingModal.test.tsx src/components/__tests__/ControlHeader.test.tsx src/components/__tests__/ReplayTimeline.test.tsx src/__tests__/App.test.tsx` -> `4 passed (4)` files, `82 passed (82)` tests (`11` `ExportRepackingModal.test.tsx`, `18` `ReplayTimeline.test.tsx`, `23` `ControlHeader.test.tsx`, `30` `App.test.tsx`)
- `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`) -> exited `0`; `28 passed (28)` files, `377 passed (377)` tests; `vite build` succeeded (`1527 modules transformed`, built in `2.01s`)
