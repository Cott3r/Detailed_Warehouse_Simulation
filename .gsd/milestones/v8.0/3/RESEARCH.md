# Phase 3 Research: Section 5.1 Discrete Time-Bucket Repacking Optimization YAML Export (Backend & CLI)

**Phase:** 3  
**Discovery Level:** 2  
**Status:** Complete  

---

## 1. Exact Section 5.1 Inbound YAML/JSON Structure & Section 4 Pre-Flight Invariants

### 1.1 Root Structure (`inbound` Wrapper vs. Flat Section 5.1 Root)
- **Canonical Section 5.1 Root Keys (`warehouse_solver_interface_requirements.md:140-182`, `simplified_warehouse_sim/src/simplified_warehouse_sim/schemas.py:193-218`):**
  `InboundPayload` defines 5 required top-level keys and inherits from `_StrictSchema` (`ConfigDict(extra="forbid")` at `schemas.py:77-80`):
  1. `run_metadata` (`InboundRunMetadata`, `schemas.py:88-94`):
     - `run_id: NonEmptyStr` (stripped length $\ge 1$)
     - `solver_strategy: NonEmptyStr` (e.g., `"MILP"`, `"BASELINE"`)
     - `time_limit_seconds: FiniteFloat > 0.0`
  2. `horizon` (`HorizonConfig`, `schemas.py:96-101`):
     - `t_max: NonBoolInt > 0`
     - `t_bucket_duration: FiniteFloat > 0.0` (in **minutes**, e.g. `15.0`)
  3. `warehouse_config` (`WarehouseConfig`, `schemas.py:103-119`):
     - `total_capacity_s: NonBoolInt > 0` (Picking Reserve capacity $S$ in cases/trays)
     - `safety_limit_s_lim: NonBoolInt` (soft safety limit $S_{lim}$ in cases/trays)
     - `max_stations_a: NonBoolInt > 0` (physical repacking stations $A$)
     - `max_station_spread_z_delta: NonBoolInt >= 0` (must satisfy `max_station_spread_z_delta <= max_stations_a` at schema parse time, `schemas.py:111-118`)
  4. `policy` (`SolverPolicyConfig`, `schemas.py:121-133`):
     - `objective_weights: list[FiniteFloat]` (exact length `4`: $[w_1, w_2, w_3, w_4]$)
     - `alpha_1_normal_penalty: FiniteFloat`
     - `alpha_2_safety_penalty: FiniteFloat`
     - `strict_deadline_mode: bool`
  5. `items` (`dict[NonEmptyStr, InboundItemData]`, non-empty mapping `min_length=1`, `schemas.py:135-191, 200`):
     Each SKU entry `items[sku_id]` contains:
     - `layer_proc_time_l: FiniteFloat > 0.0` (in **minutes / layer**, matching `t_bucket_duration` units per `warehouse_solver_interface_requirements.md:46`)
     - `max_pallets_per_bucket_k: NonBoolInt >= 0` (High Bay source pallet availability $K_i$ for item $i$)
     - `cases_per_pallet_cpp: NonBoolInt > 0` ($CPP_i$)
     - `cases_per_layer_cpl: NonBoolInt > 0` ($CPL_i$)
     - `initial_inventory_i0: NonBoolInt >= 0` ($I_{i,0}$, current SCP Picking Reserve cases for item $i$)
     - `pio_demand_o: dict[str, NonBoolInt]` ($O_{i,t}$, contiguous 1-indexed string keys `"1" .. str(t_max)`, all values $\ge 0$)
     - Derived fields (`layers_per_pallet_lpp`, `cumulative_demand_co`, `pre_replenishment_net_stock_ns_pre`):
       - Automatically populated from `(cases_per_pallet_cpp, cases_per_layer_cpl, initial_inventory_i0, pio_demand_o)` when loaded via `enrich_inbound_payload`, `enrich_and_validate_inbound`, `load_scenario_dict`, `load_scenario_yaml`, or `load_scenario_file` (`simplified_warehouse_sim/src/simplified_warehouse_sim/preprocessing.py:114-187`).
       - Explicitly required if `InboundPayload.model_validate()` or `validate_inbound_preflight()` is called directly on an un-enriched mapping (`schemas.py:145-149`, `validation.py:304-308`).

- **Dual Compatibility of Flat Section 5.1 Root with `ScenarioConfig` (`simplified_warehouse_sim/src/simplified_warehouse_sim/scenarios.py:39-47, 207-212, 360-385`):**
  - `scenarios.py:_promote_flat_inbound` automatically wraps flat top-level `{"run_metadata", "horizon", "warehouse_config", "policy", "items"}` under `"inbound"` whenever `"inbound"` is absent!
  - Therefore, emitting the **flat Section 5.1 root structure** (`run_metadata`, `horizon`, `warehouse_config`, `policy`, `items` at the top level) satisfies **both**:
    1. Direct Section 5.1 inbound consumers (`enrich_and_validate_inbound(yaml_safe_load_fast(text))`, `enrich_inbound_payload(...)`, and external solver CLI adapters expecting Section 5.1 root keys), **and**
    2. `simplified_warehouse_sim` scenario loaders (`load_scenario_yaml(text)`, `load_scenario_file(path)`, `load_scenario_dict(data)`, and `simplified-warehouse-sim validate-inbound --scenario <file.yaml>`).
  - **Strict Extra-Key Prohibition (`schemas.py:77-80`, `scenarios.py:72-75`):**
    Both `_StrictSchema` and `_ScenarioModel` enforce `model_config = ConfigDict(extra="forbid")`. No extra or undocumented fields may be added to the root, `warehouse_config`, or `items[sku_id]`.

### 1.2 The 5 Section 4 Pre-Flight Validation Checks (`simplified_warehouse_sim/src/simplified_warehouse_sim/validation.py:33-41, 94-324`)
1. **Check 1 — Layer Divisibility (`ERR_LAYER_DIVISIBILITY`, `validation.py:94-138`):**
   - For every item $i \in \mathcal{I}$: `cases_per_layer_cpl > 0`, `cases_per_pallet_cpp % cases_per_layer_cpl == 0`, and `layers_per_pallet_lpp == cases_per_pallet_cpp // cases_per_layer_cpl >= 1`.
   - When `layers_per_pallet_lpp == 1`, records `PartialPalletFixingRule` metadata fixing $P_{i,t}^{part} = 0$ and $N_{i,t}^{part} = 0$.
2. **Check 2 — Capacity Consistency (`ERR_CAPACITY_CONSISTENCY`, `validation.py:140-183`):**
   - Enforces `0 < safety_limit_s_lim < total_capacity_s` **and** $\sum_{i \in \mathcal{I}} I_{i,0} \le S$ (`sum(item.initial_inventory_i0 for item in inbound.items.values()) <= total_capacity_s`).
3. **Check 3 — Weight Normalization (`ERR_WEIGHT_NORMALIZATION`, `validation.py:185-229`):**
   - Enforces `w_k >= 0.0` for all $k \in \{1, 2, 3, 4\}$ and $\left|\sum_{k=1}^{4} w_k - 1.0\right| \le 10^{-6}$ (`WEIGHT_SUM_TOL = 1e-6`).
4. **Check 4 — Convex Piecewise Penalty (`ERR_CONVEX_PENALTY`, `validation.py:231-253`):**
   - Enforces `0.0 < alpha_1_normal_penalty < alpha_2_safety_penalty`.
5. **Check 5 — Strict Deadline Feasibility (`ERR_STRICT_DEADLINE_INFEASIBLE`, `validation.py:255-293`):**
   - Evaluated **only** when `policy.strict_deadline_mode is True`.
   - Enforces $I_{i,0} + t \cdot K_i \cdot CPP_i \ge CO_{i,t}$ for every item $i \in \mathcal{I}$ and bucket $t \in \{1, \dots, T_{max}\}$.

---

## 2. Domain State Mapping (`warehouse_sim` $\rightarrow$ Section 5.1 Export Fields)

### 2.1 Snapshot Timestamp $T$ & Mode Resolution
- Given `state_id` (defaulting to `self._active_state_id`) and optional `sim_time`:
  - Reject `sim_time < 0.0` with `ValueError` / `InvalidRewindTargetError` (`recorder.py:1237-1238`, `routes.py:371-375`).
  - Resolve `T = float(state.sim_time) if sim_time is None else min(float(sim_time), float(state.sim_time))` (`recorder.py:1245`).
  - Use `mode = "LIVE"` when `sim_time is None or float(sim_time) >= float(state.sim_time) - 1e-9`, and `mode = "REPLAY"` when `T < float(state.sim_time) - 1e-9`.

### 2.2 (a) High Bay Pallet Inventory per Item (`max_pallets_per_bucket_k`)
- Because `InboundItemData` enforces `extra="forbid"` (`schemas.py:80, 135`), High Bay pallet inventory per item maps directly to `max_pallets_per_bucket_k` ($K_i \in \mathbb{Z}_{\ge 0}$, `warehouse_solver_interface_requirements.md:58`).
- **LIVE Mode (`sim_service.py:1785-1803`):**
  Query physical High Bay pallets per SKU (along with robot-compatible pallet count for $L_i$ computation) via a single SQL `GROUP BY`:
  ```python
  select(
      Item.item_number,
      func.count(func.distinct(LoadingUnit.id)),
      func.coalesce(
          func.sum(case((LoadingUnit.is_robot_compatible == True, 1), else_=0)),  # noqa: E712
          0,
      ),
  )
  .select_from(LoadingUnit)
  .join(LoadingUnitItem, LoadingUnitItem.lu_id == LoadingUnit.id)
  .join(Item, Item.id == LoadingUnitItem.item_id)
  .where(
      LoadingUnit.state_id == state_id,
      LoadingUnit.current_area_type == StorageAreaType.HIGH_BAY_RESERVE,
  )
  .group_by(Item.item_number)
  ```
  (Falls back to `_load_active_movement_rows(uow, state_id, T)` only when the state has no `LoadingUnitItem` rows and no `RepackingStation` rows in synthetic unit tests, matching `sim_service.py:1874-1885`).
- **REPLAY Mode (`sim_service.py:1704-1756, 1909-1921`):**
  From deduplicated active `MovementLog` rows at timestamp `T` (`enter_sim_time <= T` and `(exit_sim_time IS NULL OR exit_sim_time >= T)`), filter rows where `state_type == LUStateType.IN_STORAGE` and `location_or_source == StorageAreaType.HIGH_BAY_RESERVE.value`, counting pallets per `item_number` (and tracking `is_robot_compatible` count per `item_number`).
- For each catalog SKU `item_number`, `max_pallets_per_bucket_k = int(hb_pallets_by_item.get(item_number, 0))`.

### 2.3 (b) Number of Repacking Stations (`max_stations_a` & `max_station_spread_z_delta`)
- `max_stations_a` ($A \in \mathbb{Z}_{>0}$):
  - `config.stations.total_repacking_stations` (`config_schema.py:90-92`, i.e., `config.stations.repacking_robot.count + config.stations.repacking_worker.count`, guaranteed $\ge 1$ by `config_schema.py:406-408`).
- `max_station_spread_z_delta` ($0 \le Z_\Delta \le A$):
  - Defaults to `min(1, max_stations_a)` (matching `warehouse_solver_interface_requirements.md:155` and `section_5_example.yaml:20`), with optional caller override validated against `0 <= max_station_spread_z_delta <= max_stations_a`.

### 2.4 (c) Planned Picking Orders Bucketed into `"1".."T_max"` (`pio_demand_o`)
- **Bucket Window Mapping (`warehouse_solver_interface_requirements.md:28-29, 57`):**
  - `t_bucket_duration` is in **minutes**, while `warehouse_sim` timestamps (`sim_time`, `planned_start_time`, `latest_finish_time`) are in **seconds**.
  - Let `bucket_duration_s = float(t_bucket_duration) * 60.0`.
  - For each active/unfulfilled `PickingOrder` at snapshot time `T`, let `due_time_s` be the order's target picking timestamp (`float(pio.planned_start_time)` by default, or configurable via `demand_time_basis: Literal["planned_start_time", "latest_finish_time", "planned_finish_time"] = "planned_start_time"`).
  - Compute offset `delta_s = due_time_s - T`:
    - If `delta_s <= bucket_duration_s`: `bucket_idx = 1` (assigns orders due within bucket 1 as well as any already-due/overdue unfulfilled orders with `due_time_s <= T` to bucket `"1"`).
    - Else: `bucket_idx = int(math.ceil(delta_s / bucket_duration_s))`.
    - If `1 <= bucket_idx <= t_max`: accumulate the line's remaining case demand into `pio_demand_o[item_number][str(bucket_idx)]`.
- **Active PIO & Remaining Case Demand Reconstruction at Live vs. Replay `T`:**
  - **Creation Time Filtering (Replay Causality):**
    - Load `PIO_BATCH_GENERATED` events from `SimulationEventRecord` (`pio_generator.py:930-938`, `sim_service.py:3617-3624, 3647-3660`) to build `creation_time_map: dict[str, float]` (`pio_number -> float(evt.sim_time)`).
    - If `pio.pio_number in creation_time_map`: order existed at `T` iff `creation_time_map[pio.pio_number] <= T + 1e-9`.
    - If `pio.pio_number not in creation_time_map` (e.g., direct DB insertion in unit tests): infer creation time as `0.0` (or `max(0.0, float(pio.planned_start_time) - float(config.pio_generator.planned_start_lead_time_s))`) so synthetic test orders are included when `created_at <= T + 1e-9`.
  - **Completion & Picking Status at Timestamp `T`:**
    - Exclude orders with `pio.status == OrderStatus.CANCELLED`.
    - In **LIVE mode**: exclude `pio.status == OrderStatus.COMPLETED`.
      - For `PLANNED`, `RELEASED`, or `BLOCKED` orders (`pio.actual_start_time is None`): `0` trays have departed `PICKING_RESERVE`, so remaining demand for each `PickingOrderLine` is `int(line.cases_required)` (note: `line.cases_allocated_in_reserve` must **not** be subtracted because allocated trays are still physically in `PICKING_RESERVE` and counted in `initial_inventory_i0`).
      - For `IN_PROGRESS` orders: trays that have already departed `PICKING_RESERVE` on Corridor C are no longer in `initial_inventory_i0`; trays still physically in `PICKING_RESERVE` allocated to `pio.id` (`LoadingUnit.current_area_type == StorageAreaType.PICKING_RESERVE` and `LoadingUnit.allocated_to_order_id == pio.id`, or `max(0, line.cases_required - line.cases_picked - in_flight_corridor_c_cases)`) represent the remaining cases still to be pulled from `PICKING_RESERVE`.
    - In **REPLAY mode (`T < state.sim_time`)**:
      - Exclude orders that had already finished picking by `T`: `pio.actual_finish_time is not None and float(pio.actual_finish_time) <= T + 1e-9` (or `pio.status == OrderStatus.COMPLETED and pio.actual_finish_time is None`).
      - If `pio.actual_start_time is None or float(pio.actual_start_time) > T + 1e-9`: the order had not started picking at `T` (it was `PLANNED`, `RELEASED`, or `BLOCKED` at `T`), so 100% of `int(line.cases_required)` was unpicked at `T`.
      - If `pio.actual_start_time is not None and float(pio.actual_start_time) <= T + 1e-9`: the order was `IN_PROGRESS` at `T`. Any tray that departed `PICKING_RESERVE` for `pio.id` at or before `T` has a `TransportOrder` with `related_pio_id == pio.id`, `source_zone == StorageAreaType.PICKING_RESERVE.value`, and `start_time is not None and float(start_time) <= T + 1e-9`. Subtracting departed tray counts per `(pio.id, item_id)` from `line.cases_required` yields the exact number of cases still demanded from `PICKING_RESERVE` at time `T`.

### 2.5 (d) SCP Reserve Inventory per Item (`initial_inventory_i0`)
- Represents current cases of item $i$ physically present in `PICKING_RESERVE` at snapshot time `T` (`warehouse_solver_interface_requirements.md:56`).
- **LIVE Mode (`sim_service.py:1805-1823`):**
  Single SQL `GROUP BY` query:
  ```python
  select(
      Item.item_number,
      func.coalesce(func.sum(LoadingUnitItem.case_quantity), 0),
  )
  .select_from(LoadingUnit)
  .join(LoadingUnitItem, LoadingUnitItem.lu_id == LoadingUnit.id)
  .join(Item, Item.id == LoadingUnitItem.item_id)
  .where(
      LoadingUnit.state_id == state_id,
      LoadingUnit.current_area_type == StorageAreaType.PICKING_RESERVE,
  )
  .group_by(Item.item_number)
  ```
- **REPLAY Mode (`sim_service.py:1909-1923`):**
  Sum `int(quantity_cases or 0)` per `item_number` across deduplicated active `MovementLog` rows at `T` where `state_type == LUStateType.IN_STORAGE` and `location_or_source == StorageAreaType.PICKING_RESERVE.value`.

### 2.6 (e) SCP Reserve Size (`total_capacity_s` & `safety_limit_s_lim`)
- `total_capacity_s` ($S$):
  - Resolved from `StorageArea` (`area_type == StorageAreaType.PICKING_RESERVE`).`max_capacity_units` (`models.py:258`), falling back to `config.storage.picking_reserve_max_trays` (`config_schema.py:58`).
  - Guarded with `total_capacity_s = max(2, int(raw_max_trays), sum(initial_inventory_i0.values()))` so Section 4 Check 2 ($\sum_i I_{i,0} \le S$ and $S \ge 2$) always holds.
- `safety_limit_s_lim` ($S_{lim}$):
  - If explicitly provided by the caller, validated to satisfy `0 < safety_limit_s_lim < total_capacity_s`.
  - If omitted (`None`), defaults to `min(total_capacity_s - 1, max(1, int(round(0.80 * total_capacity_s))))` (matching the 80% AMBER reserve utilization threshold in `recorder.py:1557` and strictly satisfying $0 < S_{lim} < S$).

### 2.7 (f) Average Time to Repackage Each Item Combining Travel Time & Station Repacking Time (`layer_proc_time_l`)
- **Physical Components in `warehouse_sim` (`config_schema.py:72-100`, `scheduler.py:462-474`, `bootstrap.py:317-322`):**
  1. **Expected Station Repacking Time per Layer ($T_{\text{station}, i}$ in seconds):**
     - Each item's default `PKVConfig` / `PackagingVersion` has `layers_per_pallet` ($LPP_i$), `cases_per_layer` ($CPL_i$), and `robot_depalletizable` (`True`, `False`, or `None` in config).
     - Let $N_{\text{robot}} = \text{config.stations.repacking\_robot.count}$, $T_{\text{robot}} = \text{config.stations.repacking\_robot.time\_per\_layer\_s}$, $N_{\text{worker}} = \text{config.stations.repacking\_worker.count}$, and $T_{\text{worker}} = \text{config.stations.repacking\_worker.time\_per\_layer\_s}$.
     - Resolve the item's robot-compatible fraction $r_i \in [0.0, 1.0]$:
       - If $N_{\text{robot}} == 0$ or `pkv_cfg.robot_depalletizable is False`: $r_i = 0.0$.
       - Else if $N_{\text{worker}} == 0$: $r_i = 1.0$.
       - Else if the item currently has pallets in High Bay at timestamp $T$ (`hb_pallets_count > 0`): use the item's actual High Bay robot-compatible pallet share $r_i = \text{hb\_robot\_compat\_count} / \text{hb\_pallets\_count}$ (which reflects whether `pkv_cfg.robot_depalletizable` was `True` $\to 1.0$, `False` $\to 0.0$, or `None` $\to$ sampled with `global_robot_compatibility_rate` at bootstrap!).
       - Else (0 pallets currently in High Bay): $r_i = 1.0$ if `pkv_cfg.robot_depalletizable is True` else `float(config.stations.global_robot_compatibility_rate)`.
     - Then expected station processing time per layer in seconds is:
       $$T_{\text{station}, i} = r_i \cdot T_{\text{robot}} + (1.0 - r_i) \cdot T_{\text{worker}}$$
  2. **Travel Time per Layer ($T_{\text{travel}, i}$ in seconds):**
     - Source pallet travel from High Bay Reserve to Repacking Station (`config.transport.high_bay_to_repacking_s`) carries a pallet of $LPP_i = \text{layers\_per\_pallet}$ layers, contributing $\frac{\text{high\_bay\_to\_repacking\_s}}{LPP_i}$ seconds per layer.
     - Repacked layer trays travel on Corridor B from Repacking Station to SCP Picking Reserve (`config.transport.repacking_to_picking_reserve_s`), contributing $\frac{\text{repacking\_to\_picking\_reserve\_s}}{LPP_i}$ (amortized pallet-cycle travel) or $\text{repacking\_to\_picking\_reserve\_s}$ seconds per layer:
       $$T_{\text{travel}, i} = \frac{\text{high\_bay\_to\_repacking\_s} + \text{repacking\_to\_picking\_reserve\_s}}{LPP_i}$$
       (Using $(\text{high\_bay\_to\_repacking\_s} + \text{repacking\_to\_picking\_reserve\_s}) / LPP_i$ amortizes the complete High-Bay $\to$ Repacking $\to$ Picking-Reserve transport overhead across the pallet's $LPP_i$ layers, making $L_i$ item-specific via both $LPP_i$ and $r_i$ while keeping $L_i$ realistic relative to $T_{bucket}$ so station capacity $\sum_i L_i W_{i,t} \le T_{bucket} Z_t$ does not artificially bottleneck single-bucket throughput).
  3. **Unit Conversion to Minutes (`layer_proc_time_l`):**
     - Convert combined seconds per layer to minutes (matching `t_bucket_duration` in minutes):
       $$L_i = \max\left(10^{-4},\; \text{round}\left(\frac{T_{\text{station}, i} + T_{\text{travel}, i}}{60.0},\; 4\right)\right)$$

### 2.8 Section 4 Divisibility & Unit Consistency
- `cases_per_pallet_cpp = pkv.layers_per_pallet * pkv.cases_per_layer` and `cases_per_layer_cpl = pkv.cases_per_layer`, so `cases_per_pallet_cpp % cases_per_layer_cpl == 0` and `layers_per_pallet_lpp = pkv.layers_per_pallet >= 1` for every item in `warehouse_sim` (`models.py:219-227`, `item_catalog.py:44-53`).
- `initial_inventory_i0` and `pio_demand_o` are exported as exact integer **case** counts (`NonBoolInt >= 0`); neither Section 4 nor `simplified_warehouse_sim` requires `initial_inventory_i0` or `pio_demand_o` to be multiples of `cases_per_layer_cpl` (`baseline_solver.py:48-51` computes `needed_layers = (unmet_cases + cpl - 1) // cpl`).

---

## 3. 10,000-SKU Scalability & Replay Reconstruction Performance

### 3.1 Empirical 10,000-SKU Benchmark Results
Executed against `warehouse_sim/.venv/bin/python` with `yaml_safe_dump_fast` (`libyaml` `CDumper`), `yaml_safe_load_fast` (`CSafeLoader`), and `simplified_warehouse_sim`:
- **Python payload construction (`10,000` SKUs, `t_max = 4`):** `0.008s` (`8 ms`)
- **`yaml_safe_dump_fast(payload, sort_keys=False)` (`10,000` SKUs):** `0.576s` (`2,217.2 KB` YAML output)
- **`yaml_safe_load_fast(yaml_str)` (`10,000` SKUs):** `0.773s`
- **`enrich_and_validate_inbound(parsed)` (`10,000` SKUs):** `0.206s` (`preflight.is_valid == True`)
- **`load_scenario_dict(yaml_safe_load_fast(yaml_str))` (`10,000` SKUs):** `1.262s`
- **Note for 10,000-SKU Tests:** When validating a 10,000-SKU YAML in tests, parsing with `yaml_safe_load_fast(yaml_text)` before calling `enrich_and_validate_inbound(parsed)` or `load_scenario_dict(parsed)` uses libyaml's C parser (`0.77s`) instead of PyYAML's pure-Python `yaml.safe_load` inside `load_scenario_yaml`.

### 3.2 SQL Query Scaling (Zero N+1 Queries)
- **Catalog Master Data:** Read directly from `WarehouseConfig.items` (cached in `self._config` when `target_state_id == self._active_state_id`, or loaded via `_load_non_snapshot_state_and_config(uow, target_state_id)` at `sim_service.py:420-430`), plus a single column-tuple query `select(Item.id, Item.item_number).where(Item.state_id == target_state_id)` to map `PickingOrderLine.item_id -> item_number`.
- **LIVE Inventory:** 2 indexed `GROUP BY` queries (`ix_lu_state_area`, `ix_lui_state_item`) for High Bay pallets/robot-compatibility and SCP Picking Reserve cases.
- **REPLAY Inventory:** 1 indexed column-tuple query via `_load_active_movement_rows(uow, target_state_id, T)` (`ix_movement_state_time` at `sim_service.py:1704-1756`).
- **PIO Demand:** 1 query for `PickingOrder` rows (`ix_pio_state_status`), chunked `IN` query (or single state query) for `PickingOrderLine` rows of candidate PIOs, and in REPLAY mode 1 query on `SimulationEventRecord` (`event_type == "PIO_BATCH_GENERATED"`) plus Corridor C `TransportOrder` rows for any `IN_PROGRESS` PIOs.

---

## 4. Service, Runtime, FastAPI & CLI Exposure Design

### 4.1 `SimulationManager` (`warehouse_sim/src/services/sim_service.py`)
Add thread-safe methods (acquiring `self._lock` and opening `self.db.unit_of_work()`):
- `build_repacking_optimization_inbound(...) -> dict[str, Any]`
- `export_repacking_optimization_yaml(...) -> str`
- Configurable parameters:
  - `state_id: Optional[UUID] = None`
  - `sim_time: Optional[float] = None`
  - `t_bucket_duration: float = 15.0` (minutes, `> 0.0`)
  - `t_max: int = 4` (`>= 1`)
  - `safety_limit_s_lim: Optional[int] = None` (`0 < s_lim < total_capacity_s`)
  - `max_station_spread_z_delta: Optional[int] = None` (`0 <= z_delta <= max_stations_a`, default `min(1, max_stations_a)`)
  - `solver_strategy: str = "MILP"`
  - `time_limit_seconds: float = 60.0` (`> 0.0`)
  - `run_id: Optional[str] = None`
  - `objective_weights: Optional[Sequence[float]] = None` (default `[0.05, 0.65, 0.15, 0.15]`)
  - `alpha_1_normal_penalty: float = 0.1`
  - `alpha_2_safety_penalty: float = 5.0`
  - `strict_deadline_mode: bool = False`
  - `demand_time_basis: Literal["planned_start_time", "latest_finish_time", "planned_finish_time"] = "planned_start_time"`
  - `include_derived_fields: bool = False`
  - `only_active_items: bool = False`
- Run `enrich_and_validate_inbound` (or equivalent Section 4 validation checks) before returning so invalid parameter combinations (e.g. `alpha_1 >= alpha_2`, weights not summing to `1.0`, `safety_limit_s_lim >= total_capacity_s`, or infeasible `strict_deadline_mode=True`) raise `ValueError` immediately.

### 4.2 `ProfileRunner` (`warehouse_sim/backend/runtime.py`)
- Add `async def export_repacking_yaml(self, ...) -> tuple[str, str]` (returning `(yaml_content, filename)`):
  - Validates `state_id` belongs to the runner's profile if `state_id is not None` (`self.validate_state_belongs_to_profile`).
  - Delegates to `await asyncio.to_thread(self.manager.export_repacking_optimization_yaml, ...)`.
  - Constructs a clean deterministic download filename, e.g. `f"{self.profile_name}_repacking_t{int(round(resolved_sim_time))}s.yaml"`.

### 4.3 FastAPI Endpoint (`warehouse_sim/backend/routes.py` & `warehouse_sim/backend/schemas.py`)
- Expose `GET /api/simulation/{profile_id}/export` (and/or alias `GET /api/simulation/{profile_id}/export/repacking.yaml`):
  - Query parameters: `state_id`, `sim_time`, `t_bucket_duration` (default `15.0`), `t_max` (default `4`), `safety_limit_s_lim`, `max_station_spread_z_delta`, `solver_strategy` (default `"MILP"`), `time_limit_seconds` (default `60.0`), `objective_weights` (or `w1`, `w2`, `w3`, `w4`), `alpha_1_normal_penalty` (default `0.1`), `alpha_2_safety_penalty` (default `5.0`), `strict_deadline_mode` (default `False`), `demand_time_basis` (default `"planned_start_time"`), `include_derived_fields` (default `False`), `only_active_items` (default `False`).
  - Returns `fastapi.Response(content=yaml_content, media_type="application/x-yaml", headers={"Content-Disposition": f'attachment; filename="{filename}"'})`.
  - Maps `StateNotFoundError` / `ProfileNotFoundError` to `HTTP 404` and `ValueError` / `InvalidRewindTargetError` to `HTTP 422` via `_raise_http_for_domain_error`.

### 4.4 CLI (`warehouse_sim/main.py`)
- Extend `build_parser()` (`main.py:311-348`) with optional export flags:
  - `--export-yaml <PATH>`: file path to write the exported Section 5.1 `.yaml` file.
  - `--export-sim-time <FLOAT>`: optional simulation timestamp $T$ (in seconds) to export (enables historical replay export after running `--duration`, or live export when omitted).
  - `--t-bucket-duration <FLOAT>`: bucket duration in minutes (default `15.0`).
  - `--t-max <INT>`: number of discrete planning time buckets (default `4`).
  - `--safety-limit <INT>`: optional Picking Reserve soft safety limit $S_{lim}$.
  - `--max-station-spread <INT>`: optional station spread $Z_\Delta$.
  - `--solver-strategy <STR>`: solver strategy metadata string (default `"MILP"`).
  - `--time-limit-seconds <FLOAT>`: solver time limit metadata in seconds (default `60.0`).
  - `--strict-deadline-mode`: flag to enable `strict_deadline_mode: true`.
- Allow `--duration 0` when `--export-yaml` is provided so users can export the initial $t = 0$ state directly without advancing the clock, or advance `--duration > 0` seconds and then export (at live `sim_time` or at `--export-sim-time`).
