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
