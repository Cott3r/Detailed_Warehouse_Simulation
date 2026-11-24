---
phase: 4
plan: 1
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/frontend/src/types/warehouse.ts
  - warehouse_sim/frontend/src/services/api.ts
  - warehouse_sim/frontend/src/services/__tests__/api.test.ts
  - warehouse_sim/frontend/src/store/useSimStore.ts
  - warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "`warehouse.ts` exports strongly typed contracts `DemandTimeBasis`, `RepackingExportOptions`, and `RepackingExportResult` matching the backend `RepackingExportQueryParams` (`warehouse_sim/backend/schemas.py`) and `GET /api/simulation/{profile_id}/export/repacking.yaml` response."
    - "`api.ts` implements `exportRepackingYaml(profileId, options)` and `triggerYamlFileDownload(yamlContent, filename)`, serializing all query parameters (preserving `sim_time=0` when `simTime: 0` is passed), parsing `Content-Disposition` filenames, and formatting both string and Pydantic `query`/`body` 422 validation errors into `ApiError`."
    - "`useSimStore.ts` exposes `isExportModalOpen`, `isExportingYaml`, `setExportModalOpen`, and `exportRepackingYaml`, automatically supplying `stateId` (`activeStateId || snapshot?.state_id`) and `simTime` (`replaySimTime` when `mode === 'REPLAY' && replaySimTime !== null`, or `undefined` in `LIVE` mode) unless explicitly overridden."
  artifacts:
    - "warehouse_sim/frontend/src/types/warehouse.ts updated with `DemandTimeBasis`, `RepackingExportOptions`, and `RepackingExportResult`."
    - "warehouse_sim/frontend/src/services/api.ts updated with `exportRepackingYaml`, `triggerYamlFileDownload`, and `query`-aware `formatValidationDetail`."
    - "warehouse_sim/frontend/src/store/useSimStore.ts updated with `isExportModalOpen`, `isExportingYaml`, `setExportModalOpen`, and `exportRepackingYaml`."
    - "warehouse_sim/frontend/src/services/__tests__/api.test.ts and warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts updated with unit tests covering LIVE/REPLAY export, `simTime: 0`, filename parsing, download helper, and 404/422 error handling."
  key_links:
    - "`useSimStore.exportRepackingYaml` delegates to `api.exportRepackingYaml(activeProfileId, resolvedOptions)` and updates `isExportingYaml` and `lastError` cleanly."
    - "`api.exportRepackingYaml` targets `/api/simulation/${encodeURIComponent(profileId)}/export/repacking.yaml` and extracts the attachment filename from the `Content-Disposition` response header."
---

# Plan 4.1: Frontend TypeScript Contracts, API Client & Zustand Store Integration for Section 5.1 YAML Export

## Objective
Add TypeScript types (`DemandTimeBasis`, `RepackingExportOptions`, `RepackingExportResult`), the REST client method `exportRepackingYaml` + browser file download helper `triggerYamlFileDownload` (`warehouse_sim/frontend/src/services/api.ts`), and Zustand store state/actions (`isExportModalOpen`, `isExportingYaml`, `setExportModalOpen`, `exportRepackingYaml` in `warehouse_sim/frontend/src/store/useSimStore.ts`) with full Vitest unit test coverage.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/DECISIONS.md`
- `.gsd/phases/4/RESEARCH.md`
- `warehouse_sim/backend/routes.py`
- `warehouse_sim/backend/schemas.py`
- `warehouse_sim/frontend/src/types/warehouse.ts`
- `warehouse_sim/frontend/src/services/api.ts`
- `warehouse_sim/frontend/src/services/__tests__/api.test.ts`
- `warehouse_sim/frontend/src/store/useSimStore.ts`
- `warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts`

## Tasks

<task type="auto">
  <name>Add Section 5.1 YAML export TypeScript contracts and implement `exportRepackingYaml` & `triggerYamlFileDownload` in `api.ts`</name>
  <files>
    warehouse_sim/frontend/src/types/warehouse.ts
    warehouse_sim/frontend/src/services/api.ts
  </files>
  <action>
    Define the Section 5.1 export TypeScript types in `warehouse_sim/frontend/src/types/warehouse.ts` and implement `exportRepackingYaml`, `triggerYamlFileDownload`, and `query`-aware 422 validation error formatting in `warehouse_sim/frontend/src/services/api.ts`.

    Steps:
    1. In `warehouse_sim/frontend/src/types/warehouse.ts`, add and export:
       - `export type DemandTimeBasis = 'planned_start_time' | 'latest_finish_time' | 'planned_finish_time';`
       - `export interface RepackingExportOptions`:
         - `stateId?: string;`
         - `simTime?: number;`
         - `tBucketDuration?: number;`
         - `tMax?: number;`
         - `safetyLimitSLim?: number;`
         - `maxStationSpreadZDelta?: number;`
         - `solverStrategy?: string;`
         - `timeLimitSeconds?: number;`
         - `runId?: string;`
         - `objectiveWeights?: number[];`
         - `w1?: number;`
         - `w2?: number;`
         - `w3?: number;`
         - `w4?: number;`
         - `alpha1NormalPenalty?: number;`
         - `alpha2SafetyPenalty?: number;`
         - `strictDeadlineMode?: boolean;`
         - `demandTimeBasis?: DemandTimeBasis;`
         - `includeDerivedFields?: boolean;`
         - `onlyActiveItems?: boolean;`
       - `export interface RepackingExportResult`:
         - `yamlContent: string;`
         - `filename: string;`
    2. In `warehouse_sim/frontend/src/services/api.ts`:
       - Import `RepackingExportOptions` and `RepackingExportResult` from `'../types/warehouse'`.
       - Update `formatValidationDetail(detail: unknown[]): string` (around line 85) so it strips leading `'body'` or `'query'` from `loc`:
         `const filteredLoc = loc[0] === 'body' || loc[0] === 'query' ? loc.slice(1) : loc;`
       - Implement `export async function exportRepackingYaml(profileId: string, options?: RepackingExportOptions): Promise<RepackingExportResult>`:
         - Build `const params = new URLSearchParams();`:
           - If `options?.stateId`, set `'state_id'`.
           - If `options?.simTime !== undefined && options?.simTime !== null`, set `'sim_time', options.simTime.toString()` (critical for `REPLAY` at `simTime === 0`).
           - If `options?.tBucketDuration !== undefined && options?.tBucketDuration !== null`, set `'t_bucket_duration', options.tBucketDuration.toString()`.
           - If `options?.tMax !== undefined && options?.tMax !== null`, set `'t_max', options.tMax.toString()`.
           - If `options?.safetyLimitSLim !== undefined && options?.safetyLimitSLim !== null`, set `'safety_limit_s_lim', options.safetyLimitSLim.toString()`.
           - If `options?.maxStationSpreadZDelta !== undefined && options?.maxStationSpreadZDelta !== null`, set `'max_station_spread_z_delta', options.maxStationSpreadZDelta.toString()`.
           - If `options?.solverStrategy !== undefined && options?.solverStrategy.trim().length > 0`, set `'solver_strategy', options.solverStrategy.trim()`.
           - If `options?.timeLimitSeconds !== undefined && options?.timeLimitSeconds !== null`, set `'time_limit_seconds', options.timeLimitSeconds.toString()`.
           - If `options?.runId !== undefined && options?.runId.trim().length > 0`, set `'run_id', options.runId.trim()`.
           - If `options?.objectiveWeights && options.objectiveWeights.length > 0`, append each weight via `params.append('objective_weights', weight.toString())`.
           - For each of `w1`, `w2`, `w3`, `w4`: if `options?.[key] !== undefined && options?.[key] !== null`, set `key, options[key].toString()`.
           - If `options?.alpha1NormalPenalty !== undefined && options?.alpha1NormalPenalty !== null`, set `'alpha_1_normal_penalty', options.alpha1NormalPenalty.toString()`.
           - If `options?.alpha2SafetyPenalty !== undefined && options?.alpha2SafetyPenalty !== null`, set `'alpha_2_safety_penalty', options.alpha2SafetyPenalty.toString()`.
           - If `options?.strictDeadlineMode !== undefined && options?.strictDeadlineMode !== null`, set `'strict_deadline_mode', String(options.strictDeadlineMode)`.
           - If `options?.demandTimeBasis`, set `'demand_time_basis', options.demandTimeBasis`.
           - If `options?.includeDerivedFields !== undefined && options?.includeDerivedFields !== null`, set `'include_derived_fields', String(options.includeDerivedFields)`.
           - If `options?.onlyActiveItems !== undefined && options?.onlyActiveItems !== null`, set `'only_active_items', String(options.onlyActiveItems)`.
         - Fetch `${getBaseUrl()}/simulation/${encodeURIComponent(profileId)}/export/repacking.yaml${query}` with `headers: { Accept: 'application/x-yaml, text/yaml, application/json' }`.
         - If `!response.ok`, parse the response body with the exact same `ApiError` JSON/text error-extraction logic used in `request<T>` (`detail` string, `detail` validation array via `formatValidationDetail`, `message` string, or fallback text / `HTTP ${response.status}: ${response.statusText}`) and throw `new ApiError(response.status, errorMessage, errorDetails)`.
         - Read `const yamlContent = await response.text();`.
         - Extract `Content-Disposition` header via `response.headers?.get?.('content-disposition') ?? response.headers?.get?.('Content-Disposition') ?? null`, matching `/filename="?([^";\n]+)"?/i`, and fall back to `${profileId}_repacking.yaml`.
         - Return `{ yamlContent, filename }`.
       - Implement `export function triggerYamlFileDownload(yamlContent: string, filename: string): void`:
         - Create `const blob = new Blob([yamlContent], { type: 'application/x-yaml;charset=utf-8' });`.
         - Call `const url = URL.createObjectURL(blob);`.
         - Create an anchor `const link = document.createElement('a');`, set `link.href = url`, `link.download = filename || 'repacking_export.yaml'`, `link.style.display = 'none'`, append to `document.body`, call `link.click()`, remove from `document.body`, and call `URL.revokeObjectURL(url)`.
       - Add `exportRepackingYaml` and `triggerYamlFileDownload` to the exported `api` object in `api.ts`.

    AVOID: Truthy checks like `if (options?.simTime)` or `if (options?.maxStationSpreadZDelta)`, because `0` is a valid value for both `sim_time` (genesis replay at `t = 0.0`) and `max_station_spread_z_delta` (`Z_delta = 0`).
    USE: Explicit `!== undefined && !== null` checks on all numeric and boolean query options.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend exec tsc -- --noEmit
  </verify>
  <done>
    `warehouse.ts` and `api.ts` compile cleanly under `tsc --noEmit` and export `DemandTimeBasis`, `RepackingExportOptions`, `RepackingExportResult`, `exportRepackingYaml`, and `triggerYamlFileDownload`.
  </done>
</task>

<task type="auto">
  <name>Integrate Section 5.1 YAML export state and actions into `useSimStore.ts`</name>
  <files>
    warehouse_sim/frontend/src/store/useSimStore.ts
  </files>
  <action>
    Extend `useSimStore` in `warehouse_sim/frontend/src/store/useSimStore.ts` with modal state (`isExportModalOpen`), loading flag (`isExportingYaml`), and actions (`setExportModalOpen`, `exportRepackingYaml`) that automatically respect `LIVE` vs `REPLAY` mode.

    Steps:
    1. Import `RepackingExportOptions` and `RepackingExportResult` from `'../types/warehouse'` in `warehouse_sim/frontend/src/store/useSimStore.ts`.
    2. Add to `SimState` and `initialState`:
       - `isExportModalOpen: boolean;` (initial `false`)
       - `isExportingYaml: boolean;` (initial `false`)
    3. Add to `SimActions`:
       - `setExportModalOpen: (open: boolean) => void;`
       - `exportRepackingYaml: (options?: RepackingExportOptions) => Promise<RepackingExportResult>;`
    4. Implement `setExportModalOpen: (open: boolean) => { set({ isExportModalOpen: open }); }`.
    5. Implement `exportRepackingYaml: async (options?: RepackingExportOptions) =>`:
       - Read `const { activeProfileId, activeStateId, snapshot, mode, replaySimTime } = get();`.
       - If `!activeProfileId`, throw `new Error('Cannot export repacking YAML: no active profile.')`.
       - Resolve `stateId`: `options?.stateId ?? (activeStateId || snapshot?.state_id || undefined)`.
       - Resolve `simTime`: if `options && 'simTime' in options`, use `options.simTime`; otherwise if `mode === 'REPLAY' && replaySimTime !== null`, use `replaySimTime`; otherwise `undefined`.
       - Set `set({ isExportingYaml: true, lastError: null });`.
       - In `try`:
         - Call `const res = await api.exportRepackingYaml(activeProfileId, { ...options, stateId, simTime });`.
         - Set `set({ isExportingYaml: false, lastError: null });` and return `res`.
       - In `catch (err)`:
         - Extract `const message = err instanceof Error ? err.message : String(err);`.
         - Set `set({ isExportingYaml: false, lastError: message });` and rethrow `err`.

    AVOID: Resetting `isExportModalOpen` inside `createStateSwitchPatch` or `onSnapshot` so a user viewing the export modal while live telemetry frames stream over WebSocket does not have their modal closed mid-edit.
    USE: `mode === 'REPLAY' && replaySimTime !== null ? replaySimTime : undefined` so `REPLAY` exports at the scrubbed historical timestamp (including `0`) while `LIVE` omits `sim_time` to export the current live state.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend exec tsc -- --noEmit
  </verify>
  <done>
    `useSimStore.ts` compiles cleanly and provides `isExportModalOpen`, `isExportingYaml`, `setExportModalOpen`, and `exportRepackingYaml`.
  </done>
</task>

<task type="auto">
  <name>Add Vitest unit tests for `exportRepackingYaml`, `triggerYamlFileDownload`, and `useSimStore` export actions</name>
  <files>
    warehouse_sim/frontend/src/services/__tests__/api.test.ts
    warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts
  </files>
  <action>
    Add unit tests in `warehouse_sim/frontend/src/services/__tests__/api.test.ts` and `warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts` covering all query parameter combinations, `simTime: 0`, `Content-Disposition` filename extraction, browser Blob download helper, and `LIVE` vs `REPLAY` store behavior.

    Steps:
    1. In `warehouse_sim/frontend/src/services/__tests__/api.test.ts`:
       - Import `exportRepackingYaml` and `triggerYamlFileDownload` from `'../api'`.
       - Add a `describe('exportRepackingYaml & triggerYamlFileDownload', ...)` block testing:
         - Default export call `exportRepackingYaml('default_warehouse')` hits `/api/simulation/default_warehouse/export/repacking.yaml`, extracts `filename` from `Content-Disposition: attachment; filename="default_warehouse_Genesis_State_t120s.yaml"`, and returns `{ yamlContent, filename }`.
         - Custom options including `stateId`, `simTime: 0` (verifying `sim_time=0` is present in query string), `tBucketDuration: 30`, `tMax: 8`, `safetyLimitSLim: 150`, `maxStationSpreadZDelta: 0` (verifying `max_station_spread_z_delta=0` is present), `solverStrategy: 'BASELINE'`, `timeLimitSeconds: 45`, `runId: 'custom_run'`, `w1: 0.25, w2: 0.25, w3: 0.25, w4: 0.25`, `alpha1NormalPenalty: 0.2`, `alpha2SafetyPenalty: 6.0`, `strictDeadlineMode: true`, `demandTimeBasis: 'latest_finish_time'`, `includeDerivedFields: true`, and `onlyActiveItems: true`.
         - Fallback filename `${profileId}_repacking.yaml` when `Content-Disposition` header is absent.
         - HTTP 422 with Pydantic query validation array (`loc: ['query', 't_max']`) formats as `t_max: Input should be greater than or equal to 1` on `ApiError`, and HTTP 422 with string `detail` (`ERR_CAPACITY_CONSISTENCY: ...`) preserves the exact message.
         - `triggerYamlFileDownload('run_metadata: {}\n', 'test_export.yaml')` creates a `Blob`, calls `URL.createObjectURL`, clicks an `<a download="test_export.yaml">`, removes it, and calls `URL.revokeObjectURL`.
    2. In `warehouse_sim/frontend/src/store/__tests__/useSimStore.test.ts`:
       - Add a `describe('Section 5.1 Repacking YAML Export actions', ...)` block testing:
         - `setExportModalOpen(true)` and `setExportModalOpen(false)` toggle `isExportModalOpen`.
         - `exportRepackingYaml` in `LIVE` mode (`mode: 'LIVE', replaySimTime: null, activeProfileId: 'default_warehouse', activeStateId: 'state-uuid-1'`) calls `api.exportRepackingYaml('default_warehouse', expect.objectContaining({ stateId: 'state-uuid-1', simTime: undefined }))` and toggles `isExportingYaml`.
         - `exportRepackingYaml` in `REPLAY` mode (`mode: 'REPLAY', replaySimTime: 0`) calls `api.exportRepackingYaml('default_warehouse', expect.objectContaining({ stateId: 'state-uuid-1', simTime: 0 }))`.
         - `exportRepackingYaml` error handling sets `lastError`, resets `isExportingYaml: false`, and rethrows the error; calling without `activeProfileId` throws `'Cannot export repacking YAML: no active profile.'`.

    AVOID: Leaving uncleaned spies on `URL.createObjectURL` / `URL.revokeObjectURL` across tests.
    USE: `vi.spyOn` and `vi.restoreAllMocks()` in `afterEach`.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend exec vitest -- run src/services/__tests__/api.test.ts src/store/__tests__/useSimStore.test.ts
  </verify>
  <done>
    All tests in `api.test.ts` and `useSimStore.test.ts` pass with zero failures.
  </done>
</task>

## Must-Haves
- [ ] `DemandTimeBasis`, `RepackingExportOptions`, and `RepackingExportResult` are exported from `warehouse_sim/frontend/src/types/warehouse.ts`.
- [ ] `exportRepackingYaml` and `triggerYamlFileDownload` in `warehouse_sim/frontend/src/services/api.ts` handle all Section 5.1 export query params (including `simTime = 0` and `maxStationSpreadZDelta = 0`), `Content-Disposition` filename extraction, and 404/422 error formatting.
- [ ] `useSimStore` exposes `isExportModalOpen`, `isExportingYaml`, `setExportModalOpen`, and `exportRepackingYaml` with automatic `LIVE` vs `REPLAY` (`replaySimTime`) timestamp forwarding and passing Vitest tests.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero regressions in `api.test.ts` and `useSimStore.test.ts`
