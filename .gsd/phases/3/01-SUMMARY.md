---
phase: 3
plan: 01
completed_at: 2026-11-17T21:58:30+01:00
---

# Plan 3.01: Dependencies, TypeScript Contracts, API Client & Store Sync Summary

## Objective
Install `react-router-dom@^6` and synchronize the frontend TypeScript contracts (`warehouse.ts`), REST API client (`api.ts`), and Zustand simulation store (`useSimStore.ts`) with the Phase 2 backend schemas and endpoints (`CorridorTelemetry` lane/queue fields, `InTransitLU.lane_index`, Zone Detail API, and Order Timeline API), verified with unit tests.

## Tasks Completed

| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Install `react-router-dom@^6` and sync `src/types/warehouse.ts` with Phase 2 backend schemas | `048881e` | ✅ |
| 2 | Add `getZoneDetail` and `getOrderTimeline` to `api.ts` and wire Zustand store state/actions | `d6c7a06` | ✅ |
| 3 | Add unit tests for Phase 2 type contracts, API client methods, and Zustand store actions | `bd9f935` | ✅ |

## Key Changes
1. **Dependencies (`warehouse_sim/frontend/package.json`, `package-lock.json`)**:
   - Installed `react-router-dom@^6` (`^6.30.6`) compatible with React `^18.3.1` and Vitest `^1.4.0`.
2. **TypeScript Contracts (`warehouse_sim/frontend/src/types/warehouse.ts`)**:
   - Added routing/order union types: `CanonicalZoneId`, `ZoneSlug`, `OrderStatus`, `OrderLifecycleStage`, and `OrderStageStatus`.
   - Extended `InTransitLU` with optional `lane_index?: number | null`.
   - Added `QueuedLU` matching `warehouse_sim/src/simulation/recorder.py`.
   - Extended `CorridorTelemetry` with optional `lane_count?: number | null`, `queued_count?: number`, and `queued_lus?: QueuedLU[]` so existing snapshot fixtures remain valid.
   - Added `ZoneStationDetail`, `ZoneQueueSummary`, `ZoneDetailResponse`, `OrderTimelineStage`, `OrderTimelineItem`, and `OrderTimelineResponse` matching `warehouse_sim/backend/schemas.py`.
3. **REST API Client (`warehouse_sim/frontend/src/services/api.ts`)**:
   - Added `getZoneDetail(profileId, zoneId, options?)` calling `GET /api/simulation/{profile_id}/zones/{zone_id}` with optional `sim_time` and `state_id` query parameters and URI encoding.
   - Added `getOrderTimeline(profileId, options?)` calling `GET /api/simulation/{profile_id}/orders/timeline` with optional `state_id`, `status`, `stage`, `limit`, and `offset` query parameters and URI encoding.
   - Exported both functions directly and on the `api` object.
4. **Zustand Store (`warehouse_sim/frontend/src/store/useSimStore.ts`)**:
   - Added `zoneDetail`, `isLoadingZoneDetail`, `orderTimeline`, and `isLoadingOrderTimeline` to `SimState` and `initialState`.
   - Added `fetchZoneDetail(zoneId, simTime?)` and `fetchOrderTimeline(filters?)` to `SimActions` with `activeProfileId`/`activeStateId` guards, loading state management, and error handling (`lastError`).
   - Cleared cached `zoneDetail`, `isLoadingZoneDetail`, `orderTimeline`, and `isLoadingOrderTimeline` inside `loadProfile` (and via `reset`) without unconditionally fetching zone details on `/`.
5. **Unit Tests (`warehouse.test.ts`, `api.test.ts`, `useSimStore.test.ts`)**:
   - Added contract assertions in `warehouse.test.ts` for `InTransitLU.lane_index`, `QueuedLU`, multi-lane `CorridorTelemetry`, `ZoneDetailResponse`, and `OrderTimelineResponse`.
   - Added REST client tests in `api.test.ts` for `getZoneDetail` and `getOrderTimeline` (plain calls, query parameter serialization including `offset: 0`, and URI encoding).
   - Added store tests in `useSimStore.test.ts` covering `fetchZoneDetail`, `fetchOrderTimeline`, error handling, stale-response suppression, and cleanup on `loadProfile` and `reset`.

## Deviations Applied
None — executed as planned.

(Note on verification command invocation: from the repository root, `npm --prefix warehouse_sim/frontend exec tsc -- --noEmit` executes `tsc` without changing into `warehouse_sim/frontend`, so Tasks 1 and 2 were verified directly via `./warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit`, and Task 3 ran the full `npm --prefix warehouse_sim/frontend run verify` script which executes `tsc --noEmit && vitest run && vite build` inside `warehouse_sim/frontend`.)

## Must-Haves Verification

| Must-Have | Verified | Proof |
|-----------|----------|-------|
| `react-router-dom@^6` installed in `package.json` | YES | `"react-router-dom": "^6.30.6"` in `warehouse_sim/frontend/package.json` |
| `warehouse.ts` mirrors Phase 2 corridor lane/queue, zone detail, and order timeline schemas without breaking existing fixtures | YES | `tsc --noEmit` and `warehouse.test.ts` (7/7 passed) |
| `api.ts` exposes `getZoneDetail` and `getOrderTimeline` | YES | `api.test.ts` (12/12 passed) |
| `useSimStore.ts` provides `zoneDetail`/`orderTimeline` state, fetch actions, and `loadProfile`/`reset` cleanup | YES | `useSimStore.test.ts` (15/15 passed) |
| Full frontend verification passes (`tsc --noEmit && vitest run && vite build`) | YES | `npm --prefix warehouse_sim/frontend run verify` passed (`12/12` files, `105/105` tests, `vite build` 1505 modules) |

## Verification
```bash
npm --prefix warehouse_sim/frontend run verify
# tsc --noEmit && vitest run && vite build
# Test Files  12 passed (12)
#      Tests  105 passed (105)
# ✓ 1505 modules transformed.
# ✓ built in 2.16s
```
