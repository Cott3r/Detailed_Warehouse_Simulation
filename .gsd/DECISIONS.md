# Decisions

> Previous milestone decisions archived in `.gsd/milestones/v7.0/DECISIONS.md` (and `.gsd/milestones/v5.0/DECISIONS.md`, `.gsd/milestones/v4.0/DECISIONS.md`, `.gsd/milestones/v3.0/DECISIONS.md`, `.gsd/milestones/v2.0/DECISIONS.md`, `.gsd/milestones/v1.0/DECISIONS.md`)

---

## Milestone v8.0 Decisions (2026-11-23)

1. **Section 5.1 Discrete Time-Bucket YAML Export Format:**
   - The repacking planning optimization YAML export targets the **`simplified_warehouse_sim` Section 5.1 inbound schema** (`warehouse_solver_interface_requirements.md` Section 5.1), serialized as YAML (`run_metadata`, `horizon` with configurable `t_bucket_duration` & `t_max`, `warehouse_config` with `total_capacity_s`, `safety_limit_s_lim`, `max_stations_a`, `policy`, and per-item `items` mapping High Bay pallet inventory, `cases_per_pallet_cpp`, `cases_per_layer_cpl`, current SCP reserve `initial_inventory_i0`, bucketed planned picking order demands `pio_demand_o`, and combined travel + repacking time `layer_proc_time_l`).
2. **Full-Stack Export Exposure:**
   - Expose the Section 5.1 YAML state export across `SimulationManager` (Python service), a FastAPI `.yaml` download endpoint (supporting live and scrubbed replay `sim_time`), the `warehouse_sim` CLI, and a React UI Export control/dialog allowing the user to configure `t_bucket_duration`, `t_max`, and optional safety/policy parameters.
