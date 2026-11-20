# ROADMAP.md

> **Current Milestone**: `v6.0` — Multi-Lane & Multi-Instance Order Timeline (`warehouse_sim`)
> **Goal**: Upgrade the `/orders` Order Timeline backend emission and frontend chart rendering so that every stage type (`PLANNED`, `REPACKING`, `PICKING`, `SHIPPING`/`SHIPPED`, and `BLOCKED`) renders on its own vertical sub-lane within each Picking Order (PIO) row, and multiple instances of the same stage on a single PIO are emitted and displayed separately rather than collapsed into a single `[min(start), max(end)]` span.

## Must-Haves
- [ ] **Multi-Instance Stage Emission (`sim_service.py` & `schemas.py`)**: Emit separate `OrderTimelineStage` spans with instance metadata (e.g., `instance_id`, `label`) for each linked `RepackingOrder` (`REPACKING`) and each distinct picking/shipping/transport segment on a single PIO rather than collapsing them into `[min(start), max(end)]`.
- [ ] **Separate Vertical Lane per Stage Type (`OrderTimelineChart.tsx` & `orderTimeline.ts`)**: Render `PLANNED`, `REPACKING`, `PICKING`, `SHIPPING`/`SHIPPED`, and `BLOCKED` (if present) on distinct vertical sub-lanes within each PIO row instead of overlapping on a single centered track (`top-1/2 -translate-y-1/2`), keeping overlapping/concurrent stages completely visible.
- [ ] **Separate Sub-Lanes for Multiple Stage Instances**: Render multiple instances of the same stage type on a single PIO on separate sub-lanes/rows with unique React keys, tooltips/labels, and `data-testid` attributes, keeping the sticky left order-info column, SLA markers, and full-height playhead aligned.
- [ ] **Tests & Build Verification**: Backend `pytest` coverage, frontend Vitest (`orderTimeline.test.ts`, `OrderTimelinePage.test.tsx`, `warehouse.test.ts`), `tsc --noEmit`, `vite build`, and live `/orders` visual verification pass without regressions.

## Nice-to-Haves
- [ ] Compact sub-lane labels (e.g., RPO/TPO tags) inside multi-lane rows and updated order detail inspection output on `/orders` listing individual stage instances cleanly.

## Phases

### Phase 1: Multi-Lane & Multi-Instance Order Timeline
**Status**: ⬜ Not Started
**Objective**: Extend `OrderTimelineStage` schemas/types and `SimulationManager.get_order_timeline` to emit individual per-instance stage spans (linked RPOs and distinct transport/picking/shipping segments) without `[min(start), max(end)]` collapsing; implement vertical sub-lane layout calculation in `orderTimeline.ts` and multi-lane rendering in `OrderTimelineChart.tsx` so every stage type and every stage instance occupies its own non-overlapping vertical sub-lane; and verify with backend `pytest`, frontend Vitest, TypeScript/Vite builds, and live `/orders` checks.

## Archived Milestones
- **`v1.0`** — Simulation Core, PIO Generator, Service Facade & CLI (`Phases 1–4`, `67/67` must-haves verified). See [.gsd/milestones/v1.0-SUMMARY.md](milestones/v1.0-SUMMARY.md).
- **`v2.0`** — Historical Replay Recorder, FastAPI Backend & React Digital Twin Webpage (`Phases 1–5`, `81/81` must-haves verified). See [.gsd/milestones/v2.0-SUMMARY.md](milestones/v2.0-SUMMARY.md).
- **`v3.0`** — Parallel Corridor Lanes, Simplified Zone Overview, Zone Detail Routes & Order Timeline (`Phases 1–5`, `66/66` must-haves verified). See [.gsd/milestones/v3.0-SUMMARY.md](milestones/v3.0-SUMMARY.md).
- **`v4.0`** — Simplified Discrete-Bucket Warehouse Simulator (`./simplified_warehouse_sim`, `Phases 1–4`, `37/37` must-haves verified). See [.gsd/milestones/v4.0-SUMMARY.md](milestones/v4.0-SUMMARY.md).
- **`v5.0`** — Modifiable & Exact Picking Order (PIO) Generation (`warehouse_sim`, `Phases 1–4`, `54/54` must-haves verified). See [.gsd/milestones/v5.0-SUMMARY.md](milestones/v5.0-SUMMARY.md).
