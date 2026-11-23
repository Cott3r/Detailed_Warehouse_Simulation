# Decisions

> Previous milestone decisions archived in `.gsd/milestones/v7.0/DECISIONS.md` (and `.gsd/milestones/v5.0/DECISIONS.md`, `.gsd/milestones/v4.0/DECISIONS.md`, `.gsd/milestones/v3.0/DECISIONS.md`, `.gsd/milestones/v2.0/DECISIONS.md`, `.gsd/milestones/v1.0/DECISIONS.md`)

---

## Milestone v8.0 Decisions (2026-11-23)

1. **Section 5.1 Discrete Time-Bucket YAML Export Format:**
   - The repacking planning optimization YAML export targets the **`simplified_warehouse_sim` Section 5.1 inbound schema** (`warehouse_solver_interface_requirements.md` Section 5.1), serialized as YAML (`run_metadata`, `horizon` with configurable `t_bucket_duration` & `t_max`, `warehouse_config` with `total_capacity_s`, `safety_limit_s_lim`, `max_stations_a`, `policy`, and per-item `items` mapping High Bay pallet inventory, `cases_per_pallet_cpp`, `cases_per_layer_cpl`, current SCP reserve `initial_inventory_i0`, bucketed planned picking order demands `pio_demand_o`, and combined travel + repacking time `layer_proc_time_l`).
2. **Full-Stack Export Exposure:**
   - Expose the Section 5.1 YAML state export across `SimulationManager` (Python service), a FastAPI `.yaml` download endpoint (supporting live and scrubbed replay `sim_time`), the `warehouse_sim` CLI, and a React UI Export control/dialog allowing the user to configure `t_bucket_duration`, `t_max`, and optional safety/policy parameters.

## Phase 1 Decisions

**Date:** 2026-11-23

### Scope
- Separate SKU catalogs live in `warehouse_sim/config/catalogs/*.yaml` (outside `warehouse_sim/config/` root so `RunnerRegistry.list_profiles_with_states()` does not treat catalogs as warehouse profiles).
- Each catalog YAML is strictly single-mode (`items:` XOR `procedural:`), while `WarehouseConfig` preserves backward compatibility for inline `items:` in legacy/test configs.
- `default_warehouse.yaml` and `default_warehouse_zero_reserve.yaml` share `warehouse_sim/config/catalogs/default_warehouse_catalog.yaml`; `default_warehouse_zero_reserve.yaml` sets `storage.zero_initial_picking_reserve: true` instead of duplicating the catalog file.

### Approach
- **Chose**: Range-based procedural item archetypes (`[min, max]` ranges + isolated `numpy.random.PCG64(seed)`) with Hamilton largest-remainder apportionment and `max_total_initial_reserve_cases` reserve capping.
- **Reason**: Produces 10,000+ realistic, diverse, cubature-compliant SKUs deterministically with zero per-item manual descriptions.
- **Chose**: Embed compact `procedural_catalog:` specs (~2–4 KB) in `SimulationProfile.config_yaml` via `config.to_persisted_yaml()` instead of materializing 10,000 expanded `items:` rows or relying on disk lookups at runtime.
- **Reason**: Keeps SQLite `config_yaml` self-contained for offline/portable replay while avoiding multi-second YAML parse/dump overhead and 4.44 MB payload bloat.

### Constraints
- `warehouse_10000_skus_catalog.yaml` uses moderate `2–5` High Bay pallets/SKU (~30,000 total High Bay pallets across 10,000 SKUs) and `max_total_initial_reserve_cases: 2500` (`<= storage.picking_reserve_max_trays: 5000`) to keep SQLite row counts and simulation runtime practical.
