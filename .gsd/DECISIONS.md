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

---

## Phase 1 Decisions (Milestone v4.0)

**Date:** 2026-11-18

### Scope
- Require all derived Section 2 and Section 3 fields (`layers_per_pallet_lpp` in inbound item data; `total_pallets_retrieved`, `cumulative_cases_cr`, `cumulative_workload_cw`, and `net_stock_ns` in outbound `item_schedules`, plus Section 2.5 pre-computed `cumulative_demand_co` / $CO_{i,t}$ and `pre_replenishment_net_stock_ns_pre` / $NS_{i,t}^{pre}$) to be explicitly present in validated Inbound/Outbound JSON payloads.

### Approach
- **ADR-V4-04 (Explicit Derived Fields in Inbound/Outbound JSON Payloads):** Require derived fields to be explicitly present in validated JSON payloads and verify mathematical consistency against their base fields, while providing a builder/preprocessor helper to populate them from raw Section 5.1/5.2 fixtures when constructing payloads.
- **ADR-V4-05 (Single-Pass Structured Pre-Flight Validation):** Collect all violations across all 5 Section 4 checks in a single pass and return a structured `PreFlightValidationResult` containing canonical error codes (`ERR_LAYER_DIVISIBILITY`, `ERR_CAPACITY_CONSISTENCY`, `ERR_WEIGHT_NORMALIZATION`, `ERR_CONVEX_PENALTY`, `ERR_STRICT_DEADLINE_INFEASIBLE`), detailed per-item/per-bucket messages, and `LPP_i == 1` partial-pallet zero-fixing metadata (`P_{i,t}^{part} = 0`, `N_{i,t}^{part} = 0`).
- **ADR-V4-06 (Dedicated Virtual Environment):** Create and use a dedicated Python virtual environment at `./simplified_warehouse_sim/.venv` with `pyproject.toml` and `requirements.txt` inside `./simplified_warehouse_sim/`.

### Constraints
- All `simplified_warehouse_sim` dependencies, CLI runs, and `pytest` runs execute inside `./simplified_warehouse_sim/.venv`, completely isolated from `warehouse_sim/.venv`.
