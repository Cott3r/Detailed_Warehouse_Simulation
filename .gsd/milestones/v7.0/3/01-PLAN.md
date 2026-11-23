---
phase: 3
plan: 1
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/frontend/src/types/warehouse.ts
  - warehouse_sim/frontend/src/types/__tests__/warehouse.test.ts
  - warehouse_sim/frontend/src/services/api.ts
  - warehouse_sim/frontend/src/services/__tests__/api.test.ts
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "TypeScript wire contracts in warehouse.ts mirror all Phase 2 backend DTOs (ExtendedSimulationStatistics, StateSummaryDTO, CreateCheckpointRequest, CheckpointResponse, BranchCheckpointRequest, BranchAtTimeRequest, BranchStateResponse, SimulationStatisticsResponse) and add backward-compatible optional fields on SCPReserveZoneState, WarehouseSnapshotPayload, TimelinePoint, CheckpointSummaryDTO, SavedStateItem, ProfileWithStatesDTO, LoadProfileRequest, and SimulationControlRequest."
    - "All 20 existing Vitest suites compile with zero TypeScript errors because newly added fields on shared snapshot, timeline, and profile fixtures remain optional."
    - "REST API client (src/services/api.ts) exposes listCheckpoints, createCheckpoint, branchFromCheckpoint, branchAtTime, and getStatistics matching FastAPI routes and Pydantic schemas, with proper URL/query encoding and ApiError propagation on 404/409/422."
  artifacts:
    - "warehouse_sim/frontend/src/types/warehouse.ts updated with extended statistics, lineage, checkpoint, and branching TypeScript interfaces."
    - "warehouse_sim/frontend/src/services/api.ts updated with 5 typed REST wrappers exported individually and on the api object."
    - "warehouse_sim/frontend/src/types/__tests__/warehouse.test.ts and warehouse_sim/frontend/src/services/__tests__/api.test.ts cover all new wire contracts and API methods."
---

# Plan 3.1: TypeScript Wire Contracts & REST API Client for Checkpoints, Branching & Extended Statistics

## Objective
Extend the frontend TypeScript contracts (`src/types/warehouse.ts`) and REST API client (`src/services/api.ts`) to match the Phase 2 backend schemas and endpoints for hierarchical profile/state/checkpoint trees, `t = 0` genesis state creation, live/historical checkpoint creation, non-destructive branching, and extended simulation statistics wire payloads, without breaking any existing test fixtures.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/3/RESEARCH.md`
- `warehouse_sim/backend/schemas.py`
- `warehouse_sim/backend/routes.py`
- `warehouse_sim/src/simulation/recorder.py` (lines 176-275)
- `warehouse_sim/src/services/sim_service.py` (lines 114-142)
- `warehouse_sim/frontend/src/types/warehouse.ts`
- `warehouse_sim/frontend/src/types/__tests__/warehouse.test.ts`
- `warehouse_sim/frontend/src/services/api.ts`
- `warehouse_sim/frontend/src/services/__tests__/api.test.ts`

## Tasks

<task type="auto">
  <name>Extend TypeScript wire contracts in warehouse.ts and add contract tests</name>
  <files>
    warehouse_sim/frontend/src/types/warehouse.ts
    warehouse_sim/frontend/src/types/__tests__/warehouse.test.ts
  </files>
  <action>
    Update `warehouse_sim/frontend/src/types/warehouse.ts` so every Phase 2 Pydantic schema in `warehouse_sim/backend/schemas.py`, `recorder.py`, and `sim_service.py` has an exact TypeScript interface, and verify compatibility and new contract behavior in `warehouse_sim/frontend/src/types/__tests__/warehouse.test.ts`.

    Steps:
    1. In `warehouse_sim/frontend/src/types/warehouse.ts`:
       - On `SCPReserveZoneState`, add optional backward-compatible fields:
         - `total_cases?: number;`
         - `sku_case_counts?: Record<string, number>;`
       - Add `ExtendedSimulationStatistics` right before `WarehouseSnapshotPayload`:
         - `high_bay_pallets_total: number;`
         - `high_bay_pallets_by_item: Record<string, number>;`
         - `scp_reserve_cases_total: number;`
         - `scp_reserve_cases_by_item: Record<string, number>;`
         - `active_repacking_stations: number;`
         - `active_tpos: number;`
         - `active_picking_stations: number;`
       - On `WarehouseSnapshotPayload`, add optional field:
         - `extended_statistics?: ExtendedSimulationStatistics;`
       - On `TimelinePoint`, add optional backward-compatible fields:
         - `high_bay_pallets_total?: number;`
         - `high_bay_pallets_by_item?: Record<string, number>;`
         - `scp_reserve_cases_total?: number;`
         - `scp_reserve_cases_by_item?: Record<string, number>;`
         - `active_repacking_stations?: number;`
         - `active_tpos?: number;`
         - `active_picking_stations?: number;`
       - On `CheckpointSummaryDTO`, add:
         - `parent_checkpoint_id?: string | null;`
       - Add `StateSummaryDTO` mirroring `sim_service.py:114-129`:
         - `state_id: string;`, `profile_name: string;`, `state_name: string;`, `sim_time: number;`, `speed_multiplier: number;`, `status: SimulationRunStatus;`, `hours_of_supply: number;`, `master_seed: number;`, `state_digest: string;`, `created_at: string;`, `updated_at: string;`, `parent_state_id?: string | null;`, `parent_checkpoint_id?: string | null;`, `genesis_checkpoint_id?: string | null;`
       - On `SavedStateItem`, add optional backward-compatible fields:
         - `parent_state_id?: string | null;`
         - `parent_checkpoint_id?: string | null;`
         - `genesis_checkpoint_id?: string | null;`
         - `speed_multiplier?: number;`
         - `master_seed?: number | null;`
       - On `ProfileWithStatesDTO`, add optional backward-compatible fields:
         - `profile_id?: string | null;`
         - `active_state_id?: string | null;`
       - On `LoadProfileRequest`, add:
         - `checkpoint_id?: string | null;`
         - `create_new?: boolean;`
         - `master_seed?: number | null;`
       - On `SimulationControlRequest`, extend `action` union with `'restart' | 'branch'` and add:
         - `checkpoint_id?: string | null;`
         - `new_state_name?: string | null;`
       - Add REST request/response interfaces:
         - `CreateCheckpointRequest` (`checkpoint_name?: string | null; target_sim_time?: number | null; state_id?: string | null;`)
         - `CheckpointResponse` (`checkpoint: CheckpointSummaryDTO; snapshot: WarehouseSnapshotPayload;`)
         - `BranchCheckpointRequest` (`new_state_name?: string | null; activate?: boolean;`)
         - `BranchAtTimeRequest` (`target_sim_time: number; new_state_name?: string | null; checkpoint_name?: string | null; state_id?: string | null; activate?: boolean;`)
         - `BranchStateResponse` (`state: StateSummaryDTO; source_checkpoint_id: string; snapshot: WarehouseSnapshotPayload;`)
         - `SimulationStatisticsResponse` (`profile_id: string; state_id: string; sim_time: number; mode: SimMode; current: ExtendedSimulationStatistics; min_sim_time: number; max_sim_time: number; series: TimelinePoint[]; markers: TimelineEventMarker[];`)
    2. In `warehouse_sim/frontend/src/types/__tests__/warehouse.test.ts`:
       - Keep all existing type tests intact.
       - Add tests validating:
         - `WarehouseSnapshotPayload` and `SCPReserveZoneState` with `extended_statistics`, `total_cases`, and `sku_case_counts`.
         - `TimelineResponse` / `TimelinePoint` with all 5 extended statistics fields.
         - `ProfileWithStatesDTO`, `SavedStateItem`, and `CheckpointSummaryDTO` with branch lineage (`parent_state_id`, `parent_checkpoint_id`, `genesis_checkpoint_id`, `master_seed`, `active_state_id`).
         - `LoadProfileRequest` (`create_new: true` + `master_seed`, `checkpoint_id`), `SimulationControlRequest` (`restart`, `branch`), `CreateCheckpointRequest`/`CheckpointResponse`, `BranchCheckpointRequest`/`BranchAtTimeRequest`/`BranchStateResponse`, and `SimulationStatisticsResponse`.

    AVOID: Making newly added properties on `WarehouseSnapshotPayload`, `SCPReserveZoneState`, `TimelinePoint`, `SavedStateItem`, `CheckpointSummaryDTO`, or `ProfileWithStatesDTO` required, because 11+ existing test files construct literal fixtures without those Phase 2 fields.
    USE: Exact snake_case wire field names from `warehouse_sim/backend/schemas.py` and `recorder.py` so JSON payloads deserialize without runtime mapping bugs.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit && npx vitest run src/types/__tests__/warehouse.test.ts
  </verify>
  <done>
    `warehouse.ts` exports all Phase 2 wire contracts with optional backward-compatible extensions on legacy interfaces, `npx tsc --noEmit` exits 0 across the entire project, and `warehouse.test.ts` passes all existing and new tests.
  </done>
</task>

<task type="auto">
  <name>Add checkpoint, branching, and extended statistics REST wrappers in api.ts and add unit tests</name>
  <files>
    warehouse_sim/frontend/src/services/api.ts
    warehouse_sim/frontend/src/services/__tests__/api.test.ts
  </files>
  <action>
    Extend `warehouse_sim/frontend/src/services/api.ts` with typed wrappers for all Phase 2 checkpoint, branching, and extended statistics endpoints, and cover all endpoints + error paths in `warehouse_sim/frontend/src/services/__tests__/api.test.ts`.

    Steps:
    1. In `warehouse_sim/frontend/src/services/api.ts`:
       - Import `BranchAtTimeRequest`, `BranchCheckpointRequest`, `BranchStateResponse`, `CheckpointResponse`, `CheckpointSummaryDTO`, `CreateCheckpointRequest`, and `SimulationStatisticsResponse` from `'../types/warehouse'`.
       - Update the top JSDoc header list to include `/checkpoints`, `/checkpoints/{checkpoint_id}/branch`, `/states/branch`, and `/statistics`.
       - Add and export 5 async wrapper functions using the existing `request<T>` helper and `encodeURIComponent(...)`:
         - `listCheckpoints(profileId: string, stateId?: string): Promise<CheckpointSummaryDTO[]>`: builds `URLSearchParams` with optional `state_id` and requests `GET /simulation/${encodeURIComponent(profileId)}/checkpoints${query}`.
         - `createCheckpoint(profileId: string, req: CreateCheckpointRequest = {}): Promise<CheckpointResponse>`: requests `POST /simulation/${encodeURIComponent(profileId)}/checkpoints` with `body: JSON.stringify(req)`.
         - `branchFromCheckpoint(profileId: string, checkpointId: string, req: BranchCheckpointRequest = {}): Promise<BranchStateResponse>`: requests `POST /simulation/${encodeURIComponent(profileId)}/checkpoints/${encodeURIComponent(checkpointId)}/branch` with `body: JSON.stringify(req)`.
         - `branchAtTime(profileId: string, req: BranchAtTimeRequest): Promise<BranchStateResponse>`: requests `POST /simulation/${encodeURIComponent(profileId)}/states/branch` with `body: JSON.stringify(req)`.
         - `getStatistics(profileId: string, options?: { stateId?: string; simTime?: number; maxPoints?: number }): Promise<SimulationStatisticsResponse>`: builds `URLSearchParams` with optional `state_id`, `sim_time` (checking `options?.simTime !== undefined && options?.simTime !== null` so `0` serializes as `'0'`), and `max_points`, requesting `GET /simulation/${encodeURIComponent(profileId)}/statistics${query}`.
       - Include `listCheckpoints`, `createCheckpoint`, `branchFromCheckpoint`, `branchAtTime`, and `getStatistics` on the exported `api` object.
    2. In `warehouse_sim/frontend/src/services/__tests__/api.test.ts`:
       - Keep all 16 existing tests intact.
       - Add tests verifying:
         - `loadProfile` sends `{ profile_name, create_new: true, new_state_name, master_seed }` and `{ profile_name, checkpoint_id, new_state_name }`.
         - `listCheckpoints` calls `/api/simulation/.../checkpoints` both without and with `?state_id=...` (plus URL encoding for special characters).
         - `createCheckpoint` posts `{}` by default or `{ checkpoint_name, target_sim_time, state_id }` (including `target_sim_time: 0`).
         - `branchFromCheckpoint` posts `{ new_state_name, activate }` to `/api/simulation/{profile}/checkpoints/{ckpt}/branch`.
         - `branchAtTime` posts `{ target_sim_time, new_state_name, checkpoint_name, activate }` to `/api/simulation/{profile}/states/branch`.
         - `getStatistics` fetches `/api/simulation/{profile}/statistics` with `state_id`, `sim_time=0`, and `max_points` and parses `ExtendedSimulationStatistics` + `series`.
         - `ApiError` surfaces HTTP 404/409/422 detail strings from backend error responses on the new endpoints (e.g., invalid `target_sim_time` or cross-profile `checkpoint_id`).

    AVOID: Truthiness checks like `if (options?.simTime)` when building query strings, because `sim_time = 0` (`t = 0`) is a valid historical timestamp that would be dropped.
    USE: The existing `request<T>` wrapper in `api.ts` so `Accept`/`Content-Type` headers, `VITE_API_BASE_URL` handling, and FastAPI 422/404/409 `ApiError` parsing stay uniform.
  </action>
  <verify>
    cd warehouse_sim/frontend && npx tsc --noEmit && npx vitest run src/types/__tests__/warehouse.test.ts src/services/__tests__/api.test.ts
  </verify>
  <done>
    All 5 new API methods are exported individually and on `api`, `npx tsc --noEmit` exits 0, and both `warehouse.test.ts` and `api.test.ts` pass completely.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `warehouse_sim/frontend/src/types/warehouse.ts` defines `ExtendedSimulationStatistics`, `StateSummaryDTO`, `CreateCheckpointRequest`, `CheckpointResponse`, `BranchCheckpointRequest`, `BranchAtTimeRequest`, `BranchStateResponse`, `SimulationStatisticsResponse`, and backward-compatible optional extensions on existing DTOs.
- [ ] `warehouse_sim/frontend/src/services/api.ts` exports `listCheckpoints`, `createCheckpoint`, `branchFromCheckpoint`, `branchAtTime`, and `getStatistics` individually and via `api`.
- [ ] `cd warehouse_sim/frontend && npx tsc --noEmit && npx vitest run src/types/__tests__/warehouse.test.ts src/services/__tests__/api.test.ts` passes with zero errors.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero regressions in existing type contracts or API client behavior
