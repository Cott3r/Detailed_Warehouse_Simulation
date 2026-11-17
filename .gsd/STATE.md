# STATE.md — Project Memory

> **Last Updated**: 2026-11-17 23:10
> **Milestone**: `v3.0` (In Progress)

## Current Position
- **Milestone**: `v3.0` — Parallel Corridor Lanes, Simplified Zone Overview, Zone Detail Routes & Order Timeline
- **Phase**: 4
- **Task**: Waves 1–3 executed (`01-PLAN.md`–`04-PLAN.md`); independent verification found gaps (`11/13` must-haves)
- **Status**: Gaps found — gap closure plan `05-PLAN.md` created

## Last Session Summary
- Executed **Phase 4** (`01-PLAN.md`–`04-PLAN.md`) across 3 waves and ran independent verification (`VERIFICATION.md`):
  - `4.01` (`530fcb9`, `8975991`, `d70ab9e`): Store `telemetryRevision` / `REPLAY` inspector sync, `useSimAutoRefresh`, and continuous `orderTimeline` geometry utilities.
  - `4.02` (`1cebd2b`, `1d383cc`, `418c5a2`): Shared Zone Detail modules (`ZoneDetailShared.tsx`) and specialized Zone 1–5 views (`ZoneSpecificViews.tsx`) + tests.
  - `4.03` (`3751505`, `6d8ba9f`, `3aa9b1b`): Continuous `sim_time` `OrderTimelineChart`, upgraded `/orders` `OrderTimelinePage`, and tests.
  - `4.04` (`bd791f7`, `9c87d55`, `0de29a2`): `ZoneDetailPage` integration across all 5 `/zones/*` routes, cross-route `EntityInspector` App tests, and frontend verify gate.
  - Verification (`11/13` must-haves): Frontend views passed; live backend `GET /zones/ZONE_2_REPACKING` and `GET /zones/ZONE_4_PICKING` hit HTTP 500 `AttributeError` when stations have active orders (`sim_service.py:1152` `rpo.cases_yielded`, `sim_service.py:1275` `pio.customer_number`). Gap plan `05-PLAN.md` created.

## Blockers
- Backend `sim_service.py` active-station serialization errors on `ZONE_2_REPACKING` and `ZONE_4_PICKING` (addressed by `05-PLAN.md`).

## Next Steps
1. /execute 4 --gaps-only
