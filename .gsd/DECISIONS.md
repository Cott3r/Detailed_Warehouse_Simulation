# Decisions

> Previous milestone decisions archived in `.gsd/milestones/v3.0/DECISIONS.md` (and `.gsd/milestones/v2.0/DECISIONS.md`, `.gsd/milestones/v1.0/DECISIONS.md`)

---

## Milestone v4.0 (`simplified_warehouse_sim`)

### ADR-V4-01: Discrete Time-Bucket Simulation Model
- **Decision:** Model `./simplified_warehouse_sim` as a discrete time-bucket simulation matching the solver formulation ($t \in \{1..T_{max}\}$, homogeneous stations $A$, item-level case/layer/pallet state, bucketed PIO demand $O_{i,t}$, High Bay pull limits $K_i$).
- **Rationale:** Aligns directly with `warehouse_solver_interface_requirements.md`, keeps experiments fast, and avoids duplicating the continuous-time corridor mechanics already built in `warehouse_sim/`.

### ADR-V4-02: Shared External Python Optimizer via CLI Interface
- **Decision:** Do not implement MILP/GA/SA solvers inside `simplified_warehouse_sim`. Communicate with the external Python optimizer via a CLI subprocess interface exchanging Section 5.1 Inbound JSON and Section 5.2 Outbound JSON payloads, backed by static JSON / deterministic stub adapters for offline tests.
- **Rationale:** Ensures `simplified_warehouse_sim` and `warehouse_sim` can plug into the exact same external Python optimizer binary/script.

### ADR-V4-03: Single-Shot & Rolling-Horizon Execution with Full Constraint Verification
- **Decision:** Support both single-shot ($1..T_{max}$) and rolling-horizon ($M \le T_{max}$ buckets/step) execution, and strictly validate all returned Section 3 outbound schedules (capacity, spread, pull limits, pallet-layer coupling, work splitting, net stock balance, piecewise utilization, and objective $J$) before applying state transitions.
- **Rationale:** Guarantees physical validity and catches solver contract violations immediately during thesis experiments.
