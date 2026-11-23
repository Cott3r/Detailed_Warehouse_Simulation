---
phase: 3
plan: 1
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/src/services/sim_service.py
  - warehouse_sim/tests/test_repacking_export_service.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "`SimulationManager.build_repacking_optimization_inbound()` and `export_repacking_optimization_yaml()` build a canonical Section 5.1 discrete time-bucket payload (`run_metadata`, `horizon`, `warehouse_config`, `policy`, `items` at root) from either live `sim_time` or scrubbed historical replay timestamp `t`, strictly satisfying `simplified_warehouse_sim` `InboundPayload` (`extra='forbid'`), `ScenarioConfig`, and all 5 Section 4 pre-flight validation checks."
    - "Every required domain mapping is accurately resolved in both LIVE and REPLAY modes: High Bay pallet inventory per item (`max_pallets_per_bucket_k`), repacking station count (`max_stations_a`) and spread (`max_station_spread_z_delta`), planned picking orders bucketed into contiguous 1-indexed string keys `\"1\"..str(t_max)` (`pio_demand_o`), SCP reserve case inventory per item (`initial_inventory_i0`), SCP reserve size (`total_capacity_s` and `safety_limit_s_lim`), and combined travel + station repacking time per layer in minutes (`layer_proc_time_l`)."
    - "10,000-SKU catalog export executes via bulk SQL `GROUP BY` / column-tuple queries and `yaml_safe_dump_fast` (`libyaml` C dumper) with zero N+1 ORM queries, and round-trips through `simplified_warehouse_sim` `enrich_and_validate_inbound` and `load_scenario_dict`."
  artifacts:
    - "warehouse_sim/src/services/sim_service.py updated with `build_repacking_optimization_inbound()` and `export_repacking_optimization_yaml()` (plus internal Section 4 pre-flight validation and helper methods)."
    - "warehouse_sim/tests/test_repacking_export_service.py created with unit, live vs. replay causality, Section 4 validation error, `simplified_warehouse_sim` round-trip, and 10,000-SKU scalability tests."
  key_links:
    - "`SimulationManager.export_repacking_optimization_yaml()` serializes the dict from `build_repacking_optimization_inbound()` via `yaml_safe_dump_fast(payload, sort_keys=False)` from `warehouse_sim.src.item_catalog`."
    - "`build_repacking_optimization_inbound()` enforces all 5 Section 4 pre-flight invariants (Layer Divisibility, Capacity Consistency, Weight Normalization, Convex Piecewise Penalty, Strict Deadline Feasibility) and raises `ValueError` on invalid parameters."
---

# Plan 3.1: Section 5.1 Discrete Time-Bucket YAML Export Builder in `SimulationManager`

## Objective
Implement the core Section 5.1 discrete time-bucket repacking optimization state export builder on `SimulationManager` (`warehouse_sim/src/services/sim_service.py`) supporting both live simulation states and historical replay timestamps `sim_time`, mapping High Bay pallet inventory, repacking station count, bucketed planned picking orders (`"1".."T_max"`), SCP reserve inventory & capacity, and combined travel + repacking time per layer (`layer_proc_time_l` in minutes), and verify full schema/pre-flight round-trip compatibility with `simplified_warehouse_sim` and 10,000-SKU catalogs.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/DECISIONS.md`
- `.gsd/phases/3/RESEARCH.md`
- `warehouse_solver_interface_requirements.md`
- `warehouse_sim/src/services/sim_service.py`
- `warehouse_sim/src/config_schema.py`
- `warehouse_sim/src/item_catalog.py`
- `simplified_warehouse_sim/src/simplified_warehouse_sim/schemas.py`
- `simplified_warehouse_sim/src/simplified_warehouse_sim/preprocessing.py`
- `simplified_warehouse_sim/src/simplified_warehouse_sim/validation.py`
- `simplified_warehouse_sim/src/simplified_warehouse_sim/scenarios.py`

## Tasks

<task type="auto">
  <name>Implement LIVE and REPLAY inventory, combined travel+repacking time, and bucketed PIO demand helpers on `SimulationManager`</name>
  <files>
    warehouse_sim/src/services/sim_service.py
  </files>
  <action>
    Add internal UoW helper methods on `SimulationManager` in `warehouse_sim/src/services/sim_service.py` that extract per-SKU High Bay pallet counts + robot-compatible pallet counts, SCP Picking Reserve case counts, combined travel + station repacking time per layer ($L_i$ in minutes), and bucketed remaining Picking Order case demand $O_{i,t}$ across $t \in \{1, \dots, T_{max}\}$ at any live or replay timestamp $T$ without N+1 queries.

    Steps:
    1. Import `yaml_safe_dump_fast` from `warehouse_sim.src.item_catalog` (or `warehouse_sim.src.config_schema`) and `case` from `sqlalchemy` in `warehouse_sim/src/services/sim_service.py`.
    2. Implement `_collect_repacking_export_inventory_in_uow(self, uow: UnitOfWork, state_id: UUID, target_sim_time: float, mode: Literal["LIVE", "REPLAY"]) -> tuple[dict[str, int], dict[str, int], dict[str, int]]` returning `(hb_pallets_by_item, hb_robot_pallets_by_item, scp_cases_by_item)`:
       - In `LIVE` mode:
         - Execute one SQL `GROUP BY` query on `LoadingUnit` joined with `LoadingUnitItem` and `Item` where `LoadingUnit.state_id == state_id` and `LoadingUnit.current_area_type == StorageAreaType.HIGH_BAY_RESERVE`, selecting `Item.item_number`, `func.count(func.distinct(LoadingUnit.id))`, and `func.coalesce(func.sum(case((LoadingUnit.is_robot_compatible == True, 1), else_=0)), 0)`.
         - Execute one SQL `GROUP BY` query where `LoadingUnit.state_id == state_id` and `LoadingUnit.current_area_type == StorageAreaType.PICKING_RESERVE`, selecting `Item.item_number` and `func.coalesce(func.sum(LoadingUnitItem.case_quantity), 0)`.
         - If the state has zero `LoadingUnitItem` rows and zero `RepackingStation` rows (synthetic MovementLog-only unit test states), fall back to `self._load_active_movement_rows(uow, state_id, target_sim_time)`.
       - In `REPLAY` mode:
         - Call `active_rows = self._load_active_movement_rows(uow, state_id, target_sim_time)`.
         - For rows with `row[13] == LUStateType.IN_STORAGE`:
           - If `row[14] == StorageAreaType.HIGH_BAY_RESERVE.value`: increment `hb_pallets_by_item[item_number]` by `1`, and if `bool(row[5])` (`is_robot_compatible`) increment `hb_robot_pallets_by_item[item_number]` by `1`.
           - If `row[14] == StorageAreaType.PICKING_RESERVE.value`: add `int(row[9] or 0)` (`quantity_cases`) to `scp_cases_by_item[item_number]`.
    3. Implement `_compute_item_layer_proc_time_minutes(config: WarehouseConfig, default_pkv_cfg: PKVConfig, hb_pallets: int, hb_robot_pallets: int) -> float`:
       - Compute expected station processing time per layer $T_{\text{station}, i}$ in seconds:
         - Let `n_robot = config.stations.repacking_robot.count`, `t_robot = float(config.stations.repacking_robot.time_per_layer_s)`, `n_worker = config.stations.repacking_worker.count`, `t_worker = float(config.stations.repacking_worker.time_per_layer_s)`.
         - Resolve robot-compatible fraction $r_i \in [0.0, 1.0]$:
           - If `n_robot == 0` or `default_pkv_cfg.robot_depalletizable is False`: `r_i = 0.0`
           - Else if `n_worker == 0`: `r_i = 1.0`
           - Else if `hb_pallets > 0`: `r_i = max(0.0, min(1.0, float(hb_robot_pallets) / float(hb_pallets)))`
           - Else: `r_i = 1.0 if default_pkv_cfg.robot_depalletizable is True else float(config.stations.global_robot_compatibility_rate)`
         - `t_station_s = r_i * t_robot + (1.0 - r_i) * t_worker`
       - Compute amortized pallet-cycle travel time per layer $T_{\text{travel}, i}$ in seconds:
         - `lpp = max(1, int(default_pkv_cfg.layers_per_pallet))`
         - `t_travel_s = (float(config.transport.high_bay_to_repacking_s) + float(config.transport.repacking_to_picking_reserve_s)) / float(lpp)`
       - Convert to minutes and clamp to $> 0.0$:
         - `return max(1e-4, round((t_station_s + t_travel_s) / 60.0, 4))`
    4. Implement `_collect_bucketed_pio_demand_in_uow(self, uow: UnitOfWork, state_id: UUID, config: WarehouseConfig, target_sim_time: float, mode: Literal["LIVE", "REPLAY"], t_bucket_duration: float, t_max: int, demand_time_basis: Literal["planned_start_time", "latest_finish_time", "planned_finish_time"]) -> dict[str, dict[str, int]]`:
       - Let `bucket_duration_s = float(t_bucket_duration) * 60.0`.
       - Map `Item.id -> Item.item_number` with a single column-tuple query `select(Item.id, Item.item_number).where(Item.state_id == state_id)`.
       - Query `PickingOrder` rows for `state_id` (`uow.orders.get_picking_orders(state_id)`), excluding `OrderStatus.CANCELLED`.
       - In `REPLAY` mode, build `creation_time_map: dict[str, float]` from `SimulationEventRecord` where `state_id == state_id` and `event_type == "PIO_BATCH_GENERATED"` (parsing `payload_json["order_numbers"] -> float(evt.sim_time)`). Filter out PIOs created after `target_sim_time + 1e-9` (for PIOs not in `creation_time_map`, treat creation time as `0.0` if `float(pio.planned_start_time) - float(config.pio_generator.planned_start_lead_time_s) <= target_sim_time + 1e-9` or if `pio.actual_start_time is not None and float(pio.actual_start_time) <= target_sim_time + 1e-9`). Also filter out PIOs that already completed at or before `target_sim_time` (`pio.actual_finish_time is not None and float(pio.actual_finish_time) <= target_sim_time + 1e-9`, or `pio.status == OrderStatus.COMPLETED and pio.actual_finish_time is None`).
       - In `LIVE` mode, filter out `pio.status == OrderStatus.COMPLETED`.
       - For candidate active/unfulfilled PIOs, load their `PickingOrderLine` rows in bulk (`select(PickingOrderLine).where(PickingOrderLine.state_id == state_id)`).
       - For each candidate PIO:
         - Resolve `due_time_s = float(getattr(pio, demand_time_basis))`.
         - Compute `delta_s = due_time_s - target_sim_time`.
         - `bucket_idx = 1 if delta_s <= bucket_duration_s else int(math.ceil(delta_s / bucket_duration_s))`
         - If `1 <= bucket_idx <= t_max`:
           - If the order had not started picking at `target_sim_time` (`mode == "LIVE" and pio.actual_start_time is None` or `mode == "REPLAY" and (pio.actual_start_time is None or float(pio.actual_start_time) > target_sim_time + 1e-9)`): remaining demand for each line is `max(0, int(line.cases_required))` (do NOT subtract `cases_allocated_in_reserve` because allocated trays are still physically in `PICKING_RESERVE` and included in `initial_inventory_i0`).
           - If the order was `IN_PROGRESS` at `target_sim_time`: compute remaining cases for each line that have NOT yet departed `PICKING_RESERVE` by `target_sim_time` (in LIVE mode, count cases on `LoadingUnit`s still in `PICKING_RESERVE` allocated to `pio.id` or `max(0, int(line.cases_required) - departed_cases)`; in REPLAY mode, count departed cases from `TransportOrder` rows with `related_pio_id == pio.id`, `source_zone == StorageAreaType.PICKING_RESERVE.value`, and `start_time is not None and float(start_time) <= target_sim_time + 1e-9` joined to `LoadingUnitItem`, and set `remaining_cases = max(0, int(line.cases_required) - departed_cases)`).
           - Add `remaining_cases` into `demand_by_item[item_number][str(bucket_idx)]`.

    AVOID: Subtracting `line.cases_allocated_in_reserve` from unpicked orders, because those trays are still sitting in `PICKING_RESERVE` and are counted in `initial_inventory_i0` ($I_{i,0}$); subtracting them would double-count reserve inventory and under-report demand $O_{i,t}$. Also avoid per-SKU SQL queries in a 10,000-SKU loop.
    USE: Bulk SQL `GROUP BY` and column-tuple queries so 10,000-SKU export executes in a single UoW pass.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_scalability_telemetry.py -v
  </verify>
  <done>
    Internal inventory, combined travel+repacking time, and bucketed PIO demand helpers are implemented on `SimulationManager` without breaking existing telemetry tests.
  </done>
</task>

<task type="auto">
  <name>Implement `build_repacking_optimization_inbound()`, Section 4 validation, and `export_repacking_optimization_yaml()` on `SimulationManager`</name>
  <files>
    warehouse_sim/src/services/sim_service.py
  </files>
  <action>
    Add `build_repacking_optimization_inbound()` and `export_repacking_optimization_yaml()` to `SimulationManager` in `warehouse_sim/src/services/sim_service.py`, enforcing all Section 5.1 schema rules and Section 4 pre-flight invariants.

    Steps:
    1. Implement `build_repacking_optimization_inbound(self, *, state_id: Optional[UUID] = None, sim_time: Optional[float] = None, t_bucket_duration: float = 15.0, t_max: int = 4, safety_limit_s_lim: Optional[int] = None, max_station_spread_z_delta: Optional[int] = None, solver_strategy: str = "MILP", time_limit_seconds: float = 60.0, run_id: Optional[str] = None, objective_weights: Optional[Sequence[float]] = None, alpha_1_normal_penalty: float = 0.1, alpha_2_safety_penalty: float = 5.0, strict_deadline_mode: bool = False, demand_time_basis: Literal["planned_start_time", "latest_finish_time", "planned_finish_time"] = "planned_start_time", include_derived_fields: bool = False, only_active_items: bool = False) -> dict[str, Any]`:
       - Validate arguments upfront (`ValueError` on invalid inputs):
         - `sim_time is not None and (not math.isfinite(sim_time) or sim_time < 0.0)` -> raise `ValueError("sim_time must be >= 0.0")`
         - `isinstance(t_max, bool) or int(t_max) <= 0` -> raise `ValueError("t_max must be a positive integer >= 1")`
         - `not math.isfinite(t_bucket_duration) or float(t_bucket_duration) <= 0.0` -> raise `ValueError("t_bucket_duration must be > 0.0")`
         - `not isinstance(solver_strategy, str) or not solver_strategy.strip()` -> raise `ValueError("solver_strategy must be a non-empty string")`
         - `not math.isfinite(time_limit_seconds) or float(time_limit_seconds) <= 0.0` -> raise `ValueError("time_limit_seconds must be > 0.0")`
         - `demand_time_basis not in ("planned_start_time", "latest_finish_time", "planned_finish_time")` -> raise `ValueError(...)`
         - Resolve `weights = [float(w) for w in (objective_weights if objective_weights is not None else (0.05, 0.65, 0.15, 0.15))]`: must have `len(weights) == 4`, all finite and `>= 0.0`, and `abs(sum(weights) - 1.0) <= 1e-6` (Section 4 Check 3).
         - Validate `0.0 < float(alpha_1_normal_penalty) < float(alpha_2_safety_penalty)` (Section 4 Check 4).
       - Acquire `self._lock` and open `with self.db.unit_of_work() as uow:`:
         - Resolve `target_state_id = state_id or self._active_state_id` (raising `StateNotFoundError` if `None`).
         - Load `(st, profile_name, config)`: if `target_state_id == self._active_state_id and self._config is not None`, use `self._require_non_snapshot_state(uow, target_state_id)`, `self._active_profile_name or st.state_name`, and `self._config`; otherwise call `self._load_non_snapshot_state_and_config(uow, target_state_id)`.
         - Resolve `resolved_sim_time = float(st.sim_time) if sim_time is None else min(float(sim_time), float(st.sim_time))` and `mode: Literal["LIVE", "REPLAY"] = "LIVE" if (sim_time is None or float(sim_time) >= float(st.sim_time) - 1e-9) else "REPLAY"`.
         - Collect `(hb_by_item, hb_robot_by_item, scp_by_item)` via `self._collect_repacking_export_inventory_in_uow(...)` and `demand_by_item` via `self._collect_bucketed_pio_demand_in_uow(...)`.
         - Resolve `max_stations_a = int(config.stations.total_repacking_stations)` (`>= 1`).
         - Resolve `z_delta = min(1, max_stations_a) if max_station_spread_z_delta is None else int(max_station_spread_z_delta)`. Validate `not isinstance(max_station_spread_z_delta, bool)` and `0 <= z_delta <= max_stations_a`.
         - Resolve `pr_area = uow.inventory.get_storage_area_by_type(target_state_id, StorageAreaType.PICKING_RESERVE)` and `raw_cap = int(pr_area.max_capacity_units if pr_area and pr_area.max_capacity_units else config.storage.picking_reserve_max_trays)`.
         - Build per-item dictionary iterating `sorted(config.items, key=lambda it: it.item_number)`:
           - Resolve default PKV config (`next((v for v in item_cfg.packaging_versions if v.is_default), item_cfg.packaging_versions[0])`).
           - `cpl = int(pkv_cfg.cases_per_layer)`, `lpp = int(pkv_cfg.layers_per_pallet)`, `cpp = int(cpl * lpp)` (satisfies Section 4 Check 1: `cpp % cpl == 0`).
           - `k_i = int(hb_by_item.get(item_num, 0))`
           - `i0 = int(scp_by_item.get(item_num, 0))`
           - `bucket_keys = [str(b) for b in range(1, int(t_max) + 1)]`
           - `item_demand_map = demand_by_item.get(item_num, {})`
           - `pio_demand_o = {k: int(item_demand_map.get(k, 0)) for k in bucket_keys}`
           - If `only_active_items` is `True` and `k_i == 0 and i0 == 0 and sum(pio_demand_o.values()) == 0`, skip unless all items would be skipped (Section 5.1 requires `len(items) >= 1`).
           - Compute `layer_proc_time_l = self._compute_item_layer_proc_time_minutes(config, pkv_cfg, k_i, int(hb_robot_by_item.get(item_num, 0)))`.
           - If `strict_deadline_mode` is `True`, verify Section 4 Check 5 (`i0 + t_idx * k_i * cpp >= cum_demand` for every `t_idx in 1..t_max`), raising `ValueError` with a descriptive `ERR_STRICT_DEADLINE_INFEASIBLE` message if violated.
           - If `include_derived_fields` is `True`, also include `"layers_per_pallet_lpp": lpp`, `"cumulative_demand_co"`, and `"pre_replenishment_net_stock_ns_pre"`.
         - Compute `total_i0 = sum(int(it["initial_inventory_i0"]) for it in items_dict.values())` and `total_capacity_s = max(2, raw_cap, total_i0)`.
         - Resolve `s_lim = min(total_capacity_s - 1, max(1, int(round(0.80 * total_capacity_s)))) if safety_limit_s_lim is None else int(safety_limit_s_lim)`. Validate `not isinstance(safety_limit_s_lim, bool)` and `0 < s_lim < total_capacity_s` (Section 4 Check 2).
         - Resolve `resolved_run_id = (run_id.strip() if isinstance(run_id, str) and run_id.strip() else f"{profile_name}_{st.state_name}_t{int(round(resolved_sim_time))}s")`.
         - Return the flat Section 5.1 dictionary with top-level keys `"run_metadata"`, `"horizon"`, `"warehouse_config"`, `"policy"`, `"items"`.
    2. Implement `export_repacking_optimization_yaml(self, **kwargs: Any) -> str`:
       - Call `payload = self.build_repacking_optimization_inbound(**kwargs)` and return `yaml_safe_dump_fast(payload, sort_keys=False)`.

    AVOID: Emitting extra keys not in Section 5.1 (such as `sim_time`, `state_id`, or `mode` inside `run_metadata` or `warehouse_config`), because `simplified_warehouse_sim` `InboundPayload` sets `ConfigDict(extra="forbid")` on every Section 5.1 model and rejects any unstandardized field.
    USE: `yaml_safe_dump_fast(payload, sort_keys=False)` so 10,000-SKU serialization uses `libyaml` `CDumper` (~0.5s) and preserves canonical Section 5.1 key ordering.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from warehouse_sim.src.services.sim_service import SimulationManager; m = SimulationManager('sqlite:///:memory:'); cfg = m.load_config('warehouse_sim/config/default_warehouse.yaml'); m.create_state(cfg.profile_name, 's1'); y = m.export_repacking_optimization_yaml(); print(len(y))"
  </verify>
  <done>
    `SimulationManager.build_repacking_optimization_inbound()` and `export_repacking_optimization_yaml()` return valid Section 5.1 dicts/YAML strings with full Section 4 pre-flight validation.
  </done>
</task>

<task type="auto">
  <name>Create comprehensive service & `simplified_warehouse_sim` round-trip unit test suite (`test_repacking_export_service.py`)</name>
  <files>
    warehouse_sim/tests/test_repacking_export_service.py
  </files>
  <action>
    Create `warehouse_sim/tests/test_repacking_export_service.py` testing all 6 required domain mappings, live vs. scrubbed replay reconstruction, Section 4 pre-flight validation errors, `simplified_warehouse_sim` round-trip compatibility, and 10,000-SKU procedural catalog performance.

    Steps:
    1. Write test `test_live_export_round_trip_with_simplified_warehouse_sim(tmp_path)`:
       - Initialize `SimulationManager` on `tmp_path`, load `default_warehouse.yaml`, create state, trigger a PIO batch (or step `300.0` seconds), and call `yaml_text = manager.export_repacking_optimization_yaml(t_bucket_duration=15.0, t_max=4)`.
       - Parse `parsed = yaml_safe_load_fast(yaml_text)` and run `inbound, preflight = enrich_and_validate_inbound(parsed)` and `scenario = load_scenario_yaml(yaml_text)` from `simplified_warehouse_sim`.
       - Assert `preflight.is_valid is True`, `preflight.errors == ()`, `scenario.inbound.horizon.t_max == 4`, `scenario.inbound.horizon.t_bucket_duration == 15.0`, `scenario.inbound.warehouse_config.max_stations_a == 5` (3 robot + 2 worker in `default_warehouse.yaml`), `scenario.inbound.warehouse_config.total_capacity_s == 360`, `0 < scenario.inbound.warehouse_config.safety_limit_s_lim < 360`, and all 8 catalog items exist with `layer_proc_time_l > 0.0`, `max_pallets_per_bucket_k >= 0`, `initial_inventory_i0 >= 0`, and `pio_demand_o` keys `["1", "2", "3", "4"]`.
    2. Write test `test_combined_travel_and_repacking_time_and_pio_bucketing(tmp_path)`:
       - Load `default_warehouse.yaml`, verify exact `layer_proc_time_l` math for a robot-depalletizable item vs. a manual-only (`robot_depalletizable=False`, e.g., `SKU-005`) item:
         - For `SKU-005` (`robot_depalletizable: false`, `layers_per_pallet: 4`), `T_station = 75.0s` (worker), `T_travel = (45.0 + 30.0) / 4 = 18.75s`, `L_i = round((75.0 + 18.75) / 60.0, 4) = 1.5625` minutes.
         - For a 100% robot-compatible item (`robot_depalletizable: true`, `layers_per_pallet: 5`), `T_station = 35.0s` (robot), `T_travel = (45.0 + 30.0) / 5 = 15.0s`, `L_i = round((35.0 + 15.0) / 60.0, 4) = 0.8333` minutes.
       - Trigger exact orders (`trigger_pio_batch(mode="exact", exact_orders=[...])`) with distinct `planned_start_lead_time_s` values placing orders into Bucket `"1"` (`lead_time = 300s <= 900s`), Bucket `"2"` (`lead_time = 1200s in (900s, 1800s]`), and Bucket `"4"` (`lead_time = 3000s in (2700s, 3600s]`), plus an out-of-horizon order (`lead_time = 5000s > 3600s`), and assert `pio_demand_o` buckets `"1"`, `"2"`, `"3"`, `"4"` match the exact case demands.
    3. Write test `test_replay_export_matches_historical_state(tmp_path)`:
       - Load `default_warehouse.yaml`, create state at `t = 0.0`, capture `export_t0_live = manager.build_repacking_optimization_inbound(t_bucket_duration=15.0, t_max=4)`.
       - Advance simulation to `t = 600.0` (where orders are generated and inventory moves), capture `export_t600_live = manager.build_repacking_optimization_inbound(t_bucket_duration=15.0, t_max=4)`.
       - Export historical replay at `sim_time = 0.0` (`export_t0_replay = manager.build_repacking_optimization_inbound(sim_time=0.0, t_bucket_duration=15.0, t_max=4)`): assert `export_t0_replay["items"] == export_t0_live["items"]` (same `initial_inventory_i0`, `max_pallets_per_bucket_k`, and `pio_demand_o` at `t=0`).
    4. Write test `test_section_4_validation_errors(tmp_path)`:
       - Verify `ValueError` is raised for invalid `sim_time < 0`, `t_max <= 0`, `t_bucket_duration <= 0`, `safety_limit_s_lim <= 0` or `>= total_capacity_s`, `max_station_spread_z_delta > max_stations_a`, `objective_weights` not summing to `1.0`, `alpha_1_normal_penalty >= alpha_2_safety_penalty`, and infeasible `strict_deadline_mode=True` when demand exceeds `I_{i,0} + t * K_i * CPP_i`.
    5. Write test `test_10000_sku_export_scalability_and_round_trip(tmp_path)`:
       - Load `warehouse_sim/config/warehouse_10000_skus.yaml` into an isolated `tmp_path` DB, create state, and call `yaml_text = manager.export_repacking_optimization_yaml(t_bucket_duration=15.0, t_max=4)`.
       - Parse via `parsed = yaml_safe_load_fast(yaml_text)` and validate with `inbound, preflight = enrich_and_validate_inbound(parsed)` and `scenario = load_scenario_dict(parsed)`.
       - Assert `preflight.is_valid is True`, `len(inbound.items) == 10_000`, `inbound.warehouse_config.total_capacity_s == 5000`, and total export + validation completes in `< 10s`.

    AVOID: Calling `load_scenario_yaml(yaml_text)` directly on the 2.2 MB 10,000-SKU string (because `load_scenario_yaml` uses pure-Python `yaml.safe_load` taking ~11s); instead parse the 10,000-SKU YAML string with `yaml_safe_load_fast(yaml_text)` (`libyaml` `CSafeLoader`, ~0.7s) and pass the dict to `enrich_and_validate_inbound(parsed)` and `load_scenario_dict(parsed)`. Never touch `warehouse_sim/src/data/warehouse_sim.db*`.
    USE: Isolated `tmp_path` SQLite DBs for every test.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_repacking_export_service.py -v
  </verify>
  <done>
    All tests in `warehouse_sim/tests/test_repacking_export_service.py` pass, proving exact domain mappings, live/replay causality, Section 4 validation, `simplified_warehouse_sim` round-trip compatibility, and 10,000-SKU performance.
  </done>
</task>

## Must-Haves
- [ ] `SimulationManager.build_repacking_optimization_inbound()` and `export_repacking_optimization_yaml()` build a valid Section 5.1 YAML/dict at live or replay `sim_time` containing High Bay pallet inventory, repacking station count, bucketed planned picking orders (`"1".."T_max"`), SCP reserve inventory & capacity, and combined travel + repacking time per layer.
- [ ] Exported YAML passes `simplified_warehouse_sim` `enrich_and_validate_inbound` and `load_scenario_yaml` / `load_scenario_dict` with `preflight.is_valid == True`.
- [ ] 10,000-SKU export completes cleanly with zero N+1 queries and passes `test_repacking_export_service.py`.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero regressions in existing simulation service tests
