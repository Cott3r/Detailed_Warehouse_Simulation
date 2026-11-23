# Decisions

> Previous milestone decisions archived in `.gsd/milestones/v5.0/DECISIONS.md` (and `.gsd/milestones/v4.0/DECISIONS.md`, `.gsd/milestones/v3.0/DECISIONS.md`, `.gsd/milestones/v2.0/DECISIONS.md`, `.gsd/milestones/v1.0/DECISIONS.md`)

---

## Milestone v7.0 Decisions (2026-11-20)

1. **Non-Destructive Branching Tree for Checkpoints & Savestates**:
   - Loading/branching from any checkpoint (or saving/branching at a scrubbed historical replay timestamp `t`) creates or activates a branched `SimulationState` (`parent_state_id`, `parent_checkpoint_id`) that clones entity state, event queue, PRNG state, `MovementLog` history (truncated/reopened at `t`), and `TelemetrySample` rows up to `t`, keeping the parent branch and all its checkpoints intact in the selector hierarchy.
2. **Full-Stack Extended Time-Series Statistics**:
   - Persist all 5 statistics in SQLite (`TelemetrySample`), expose via FastAPI endpoints (`/timeline` & state/statistics endpoints), and visualize in the React Digital Twin UI:
     1. High Bay Reserve pallets per item (`item_number`) and total sum
     2. SCP Picking Reserve cases per item (`item_number`) and total sum
     3. Active repacking stations count at any time
     4. Active transport orders (TPOs) count at any given time
     5. Active picking stations count at any given time

---

## Phase 5 Decisions

**Date:** 2026-11-23

### Scope
- Applies to **Manual Batch Picking Order generation** (`POST /api/simulation/{profile_id}/orders/generate`, `GenerateOrdersRequest`, and `OrderGeneratorModal` Manual tab) for **both Statistical and Exact Orders** modes.
- For **Exact Orders**: if an individual `ExactOrderSpec` specifies an explicit per-order `planned_start_lead_time_s`, preserve that explicit override; orders without an explicit per-order lead time participate in the concurrency-lane stagger schedule.
- **Automatic Waves** (`AutoWaveConfigPanel` / `PIOGeneratorConfig` periodic waves) remain unchanged in Phase 5.
- Default behavior when staggering/concurrency is disabled or omitted remains 100% backward-compatible with all existing tests and API callers.

### Approach
- **Chose**: **Duration-packed slot scheduling** (`max_concurrent_orders` virtual concurrency lanes + optional inter-order `stagger_gap_s >= 0`, default `0.0`), applied purely to **planned schedule timestamps** (`planned_start_time`, `planned_finish_time`, `latest_finish_time`).
- **Scheduling Rule**:
  - Maintain `C = max_concurrent_orders` virtual lanes initialized to `base_start = current_sim_time + planned_start_lead_time_s`.
  - Assign each generated PIO pallet in deterministic order to the earliest-available lane `(avail_t, lane_idx)` (breaking ties by lowest `lane_idx`).
  - The first order placed in a lane starts at `base_start`; subsequent orders in that lane start at `round(avail_t + stagger_gap_s, 6)`.
  - Compute `planned_finish_time = round(planned_start_time + estimated_duration, 6)` and `latest_finish_time = round(planned_finish_time + staging_slack_time_s, 6)` so deadlines shift proportionally with staggered finishes, then update the lane's availability to `planned_finish_time`.
- **Runtime Execution**: Rely on `SCPScheduler`'s existing `sim_time >= pio.planned_start_time` picking gate, upstream RPO backward scheduling (`rpo_latest_finish = pio.planned_start_time - transit_s`), and physical picking stations — no hard runtime concurrency cap added in `SCPScheduler`.
- **Frontend UI (`OrderGeneratorModal`)**: Expose controls to toggle/configure `max_concurrent_orders` and optional `stagger_gap_s` in the Manual Batch tab (Statistical & Exact modes), plus a compact **live schedule preview summary** showing concurrency lanes, estimated wave/slot depth, and estimated start/finish time span (and a non-blocking informational hint if `max_concurrent_orders` exceeds physical picking station count when available).

### Constraints
- Keep `PCG64` determinism and `cubature_overflow_mode="split"` handling intact (each generated PIO pallet occupies a concurrency slot deterministically).
- Preserve full backward compatibility when `max_concurrent_orders` is unset/`None`.
