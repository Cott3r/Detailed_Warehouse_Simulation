---
phase: 4
plan: 3
wave: 1
depends_on: []
files_modified:
  - Documentation/README.md
  - Documentation/01_Domain_Models_and_Persistence.md
  - Documentation/02_Configuration_and_Profiles.md
  - Documentation/03_Picking_Order_Generator.md
  - Documentation/04_Simulation_Clock_and_Engine.md
  - Documentation/05_Service_Layer_and_CLI.md
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Documentation/README.md accurately reflects the warehouse_sim/ directory layout (backend/, frontend/src/components/orders/, run.sh) and v5.0 modifiable/exact PIO capabilities."
    - "Documentation/01_Domain_Models_and_Persistence.md documents SimulationState.pio_config_json, SimulationState.exact_wave_cursor, DatabaseManager legacy ALTER TABLE migration, and canonical state digest inclusion."
    - "Documentation/02_Configuration_and_Profiles.md and 03_Picking_Order_Generator.md document ExactOrderLineSpec, ExactOrderSpec, PIOGeneratorConfig v5.0 fields, custom_options['auto_generate_pios'] sync, Rule 5 exact-order SKU/cubature validation, ExactOrderStrategy ('exact_orders'/'exact'), auto_wave_batch_size, generate_exact_orders(), and generate_wave()."
    - "Documentation/04_Simulation_Clock_and_Engine.md and 05_Service_Layer_and_CLI.md document SCPEngine.update_pio_config(), live single-PIO_WAVE_ARRIVAL rescheduling, exact_queue exhaustion stop/fallback, SimulationManager.get_pio_config()/update_pio_config()/PIOConfigSnapshot, and extended trigger_pio_batch()."
  artifacts:
    - "Documentation/README.md updated for warehouse_sim/ layout and v5.0 overview"
    - "Documentation/01_Domain_Models_and_Persistence.md updated with pio_config_json, exact_wave_cursor, ALTER TABLE migration, and digest"
    - "Documentation/02_Configuration_and_Profiles.md updated with ExactOrderLineSpec, ExactOrderSpec, PIOGeneratorConfig v5.0 schema, and YAML examples"
    - "Documentation/03_Picking_Order_Generator.md updated with ExactOrderStrategy, generate_exact_orders(), generate_wave(), and auto_wave_batch_size"
    - "Documentation/04_Simulation_Clock_and_Engine.md updated with SCPEngine.update_pio_config(), live wave rescheduling, and queue exhaustion semantics"
    - "Documentation/05_Service_Layer_and_CLI.md updated with PIOConfigSnapshot, Catalog/Cubature DTOs, get_pio_config(), update_pio_config(), and extended trigger_pio_batch()"
  key_links:
    - "Documentation/01..05 cross-reference accurate symbol names, field types, and behaviors directly matching warehouse_sim/src/"
---

# Plan 4.3: Architecture & Core Specification Documentation Sync (`Documentation/README.md`, `01`–`05`)

## Objective
Update `Documentation/README.md` and specification documents `01` through `05` so they accurately document the actual `warehouse_sim/` directory layout and every `v5.0` capability implemented across persistence, configuration schemas, `PickingOrderGenerator`, `SCPEngine`, and `SimulationManager`.

Purpose: Eliminate stale pre-`v5.0` (`scp_warehouse_sim/` / statistical-only) documentation gaps identified in `.gsd/phases/4/RESEARCH.md` (Section 1.2) while preserving all valid existing architectural specifications (`v1.0`–`v3.0`).
Output: Updated `Documentation/README.md` and `Documentation/01_Domain_Models_and_Persistence.md` through `Documentation/05_Service_Layer_and_CLI.md`.

## Context
Load these files for context:
- `.gsd/phases/4/RESEARCH.md`
- `Documentation/README.md`
- `Documentation/01_Domain_Models_and_Persistence.md`
- `Documentation/02_Configuration_and_Profiles.md`
- `Documentation/03_Picking_Order_Generator.md`
- `Documentation/04_Simulation_Clock_and_Engine.md`
- `Documentation/05_Service_Layer_and_CLI.md`
- `warehouse_sim/src/models.py`
- `warehouse_sim/src/database.py`
- `warehouse_sim/src/config_schema.py`
- `warehouse_sim/src/generators/pio_generator.py`
- `warehouse_sim/src/simulation/engine.py`
- `warehouse_sim/src/services/sim_service.py`

## Tasks

<task type="auto">
  <name>Update Documentation/README.md and 01_Domain_Models_and_Persistence.md for warehouse_sim layout and v5.0 persistence</name>
  <files>
    Documentation/README.md
    Documentation/01_Domain_Models_and_Persistence.md
  </files>
  <action>
    Update `Documentation/README.md` and `Documentation/01_Domain_Models_and_Persistence.md` while preserving existing formatting, Mermaid diagrams, and valid `v1.0`–`v3.0` architectural content.

    Steps:
    1. In `Documentation/README.md`:
       - Replace legacy `scp_warehouse_sim/` and `src/api/` path references with the actual `warehouse_sim/` layout (`warehouse_sim/config/`, `warehouse_sim/src/`, `warehouse_sim/backend/{main.py,routes.py,runtime.py,schemas.py,websocket.py}`, `warehouse_sim/frontend/src/components/orders/{ExactOrdersEditor.tsx,AutoWaveConfigPanel.tsx}`, `warehouse_sim/frontend/src/utils/{orderBuilder.ts,orderTimeline.ts}`, `warehouse_sim/main.py`, `warehouse_sim/run.sh`, `warehouse_sim/tests/`).
       - Update Overview, Demand Generation flow, and Determinism/Rewind sections to reflect modifiable automatic PIO waves (`statistical`, `exact_repeat`, `exact_queue` with `stop`/`fallback_statistical`), live `auto_generate_pios` & `order_arrival_interval_s` modification, manual exact/statistical batch generation, and checkpoint/rewind parity across `pio_config_json` and `exact_wave_cursor`.
       - Update Python dependency/version baseline (`>=3.11` / `3.13`, `fastapi`, `uvicorn[standard]`, `websockets`, `httpx`, `pytest`).
    2. In `Documentation/01_Domain_Models_and_Persistence.md`:
       - Update `SimulationState` fields in the Entity Specifications table to include `pio_config_json: str` (`default "{}"`) and `exact_wave_cursor: int` (`default 0, >= 0`).
       - Update `StateRepository.compute_state_digest()` and deterministic checkpoint/rewind rules (`clone_state_as_checkpoint`, `restore_checkpoint_into_active`, `reset_to_genesis`) to document canonical JSON inclusion of `pio_config_json` (`"pio_config"`) and `exact_wave_cursor` so any live config or queue cursor mutation changes the state digest and is faithfully restored on rewind/restart.
       - Document the idempotent legacy SQLite `ALTER TABLE simulationstate` migration inside `DatabaseManager.create_db_and_tables()` (checking `PRAGMA table_info(simulationstate)` and adding `pio_config_json` / `exact_wave_cursor` if absent).

    AVOID: Deleting existing `v1.0`–`v3.0` rules, Mermaid ER diagrams, or acceptance criteria from `README.md` or `01_Domain_Models_and_Persistence.md`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from pathlib import Path; r = Path('Documentation/README.md').read_text(); d1 = Path('Documentation/01_Domain_Models_and_Persistence.md').read_text(); assert 'warehouse_sim/' in r and 'scp_warehouse_sim/' not in r; assert 'exact_queue' in r; assert 'pio_config_json' in d1 and 'exact_wave_cursor' in d1 and 'ALTER TABLE' in d1; print('DOC_00_01_OK')"
  </verify>
  <done>
    `Documentation/README.md` and `01_Domain_Models_and_Persistence.md` reflect the real `warehouse_sim/` tree, `v5.0` capabilities, and `SimulationState` persistence/digest/migration contracts.
  </done>
</task>

<task type="auto">
  <name>Update Documentation/02_Configuration_and_Profiles.md and 03_Picking_Order_Generator.md for exact specs and wave modes</name>
  <files>
    Documentation/02_Configuration_and_Profiles.md
    Documentation/03_Picking_Order_Generator.md
  </files>
  <action>
    Update `Documentation/02_Configuration_and_Profiles.md` and `Documentation/03_Picking_Order_Generator.md` to match `warehouse_sim/src/config_schema.py` and `warehouse_sim/src/generators/pio_generator.py`.

    Steps:
    1. In `Documentation/02_Configuration_and_Profiles.md`:
       - Add `ExactOrderLineSpec` (`item_number`, `cases_needed >= 1`, whitespace-stripping non-blank validator) and `ExactOrderSpec` (`lines` min_length 1, optional `simultaneous_items_picked >= 1`, `planned_start_lead_time_s >= 0.0`, `staging_slack_time_s > 0.0`) to the Pydantic hierarchy.
       - Update `PIOGeneratorConfig` block with all `v5.0` fields: `auto_generate_pios: bool = True`, `auto_wave_batch_size: Optional[int] = Field(default=None, ge=1)`, `auto_mode: Literal["statistical", "exact_repeat", "exact_queue"] = "statistical"`, `exact_orders: list[ExactOrderSpec] = []`, `exact_wave_queue: list[list[ExactOrderSpec]] = []`, `queue_exhausted_behavior: Literal["stop", "fallback_statistical"] = "stop"`.
       - Document `validate_and_sync_pio_options()` (`TypeAdapter(bool)` parsing of legacy `custom_options['auto_generate_pios']` and bidirectional sync), `effective_auto_generate_pios()`, empty inner wave rejection in `exact_wave_queue`, active-mode non-empty list enforcement when `auto_generate_pios` is True, and `WarehouseConfig` Rule 5 (exact-order SKU existence and single-case weight/volume fit against `target_outbound_cubature`), plus YAML snippet examples for `exact_repeat` and `exact_queue` (and note `TransportDurationsConfig.corridor_c_paths`).
    2. In `Documentation/03_Picking_Order_Generator.md`:
       - Document `@PIOStrategyRegistry.register("exact_orders", "exact")` (`ExactOrderStrategy`) including `generate_from_specs()`, duplicate SKU aggregation within an order, default PKV resolution, single-case cubature validation, pack-pattern density sorting, pallet split/cap partitioning (`cubature_overflow_mode`), per-order timing overrides (`planned_start_lead_time_s`, `staging_slack_time_s`), and the **zero-PRNG-consumption invariant** (does not call or mutate `PCG64`).
       - Document `auto_wave_batch_size` vs legacy `round(simultaneous_items_picked / avg_items_needed_per_order)` wave sizing in `StatisticalMultiSKUStrategy` and `ABCVelocityWeightedStrategy`.
       - Document `PickingOrderGenerator.generate_exact_orders()` and `PickingOrderGenerator.generate_wave()` (`statistical`, `exact_repeat`, and `exact_queue` advancing `state.exact_wave_cursor` with `stop` vs `fallback_statistical` exhaustion handling, plus `PIO_BATCH_GENERATED` event logs).

    AVOID: Changing existing statistical formulas, distribution definitions (`POISSON`/`NORMAL`/`UNIFORM`/`FIXED`), or pack-pattern tie-breaker formulas.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from pathlib import Path; d2 = Path('Documentation/02_Configuration_and_Profiles.md').read_text(); d3 = Path('Documentation/03_Picking_Order_Generator.md').read_text(); assert all(k in d2 for k in ['ExactOrderLineSpec', 'ExactOrderSpec', 'auto_wave_batch_size', 'exact_wave_queue', 'effective_auto_generate_pios']); assert all(k in d3 for k in ['ExactOrderStrategy', 'generate_exact_orders', 'generate_wave', 'fallback_statistical', 'auto_wave_batch_size']); print('DOC_02_03_OK')"
  </verify>
  <done>
    `Documentation/02_Configuration_and_Profiles.md` and `03_Picking_Order_Generator.md` thoroughly and accurately document every `v5.0` schema, validator, strategy, and generator contract.
  </done>
</task>

<task type="auto">
  <name>Update Documentation/04_Simulation_Clock_and_Engine.md and 05_Service_Layer_and_CLI.md for live config updates and service contracts</name>
  <files>
    Documentation/04_Simulation_Clock_and_Engine.md
    Documentation/05_Service_Layer_and_CLI.md
  </files>
  <action>
    Update `Documentation/04_Simulation_Clock_and_Engine.md` and `Documentation/05_Service_Layer_and_CLI.md` to reflect `SCPEngine` and `SimulationManager` `v5.0` capabilities.

    Steps:
    1. In `Documentation/04_Simulation_Clock_and_Engine.md`:
       - Add `SCPEngine.update_pio_config(new_pio_config, reset_queue_cursor=None, reschedule_pending_wave=True)` to the `SCPEngine` interface block and System Flow.
       - Document live single-`PIO_WAVE_ARRIVAL` event-heap & SQLite reconciliation (no duplicate `PIO_WAVE_ARRIVAL` events on repeated ON/OFF toggles or interval changes; rescheduling `chosen.sim_time > now` to `now + order_arrival_interval_s` when `reschedule_pending_wave=True`; leaving due `t == 0.0` waves unshifted).
       - Document `SCPEngine._handle_pio_wave_arrival()` dispatching via `generator.generate_wave()`, persisting `auto_generate_pios=False` into `state.pio_config_json` and stripping pending `PIO_WAVE_ARRIVAL` events upon `exact_queue` `stop` exhaustion, and `SCPEngine._rebuild_in_memory_state()` reconstructing `self.config.pio_generator`, `self.auto_generate_pios`, and `self.generator` from `state.pio_config_json` on checkpoint revert, `rewind_to_time`, and `restart_from_genesis`.
    2. In `Documentation/05_Service_Layer_and_CLI.md`:
       - Add `TargetCubatureSummaryDTO`, `AvailableCatalogItemDTO`, and `PIOConfigSnapshot` to Service Response DTOs.
       - Add `get_pio_config() -> PIOConfigSnapshot` and `update_pio_config(updates=..., ..., reset_exact_wave_cursor=None, reschedule_pending_wave=True) -> PIOConfigSnapshot` (including `_UNSET` sentinel semantics for clearing `auto_wave_batch_size=None`, `hours_of_supply` recalculation, `TelemetrySample` recording, and cached metrics/snapshot refresh) to `SimulationManager`.
       - Update `trigger_pio_batch(...)` signature & docstring to cover `mode: Optional[Literal["statistical", "exact"]]`, `strategy_name`, `sku_count_distribution`, `cases_per_item_distribution`, `planned_start_lead_time_s`, `staging_slack_time_s`, and `exact_orders` (preserving `PCG64` PRNG invariance in exact mode and legacy positional/keyword compatibility).
       - Document `_sync_config_from_engine()` keeping `SimulationManager._config` synchronized across `create_state()`, `resume_state()`, `revert_to_checkpoint()`, `rewind_to_time()`, `restart_state()`, `step()`, `_run_loop()`, and `update_pio_config()`.
       - Fix `main.py` default DB path note (`warehouse_sim/data/warehouse_sim.db`) and `config/default_warehouse.yaml` -> `warehouse_sim/config/default_warehouse.yaml` where applicable.

    AVOID: Removing existing `SimulationClock`, `SCPScheduler`, `Hours of Supply`, or `--demo-multi-state` documentation sections.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from pathlib import Path; d4 = Path('Documentation/04_Simulation_Clock_and_Engine.md').read_text(); d5 = Path('Documentation/05_Service_Layer_and_CLI.md').read_text(); assert all(k in d4 for k in ['update_pio_config', 'PIO_WAVE_ARRIVAL', 'pio_config_json', '_rebuild_in_memory_state']); assert all(k in d5 for k in ['PIOConfigSnapshot', 'AvailableCatalogItemDTO', 'TargetCubatureSummaryDTO', 'get_pio_config', 'update_pio_config', '_sync_config_from_engine']); print('DOC_04_05_OK')"
  </verify>
  <done>
    `Documentation/04_Simulation_Clock_and_Engine.md` and `05_Service_Layer_and_CLI.md` accurately document all live config update, wave rescheduling, config sync, and service DTO/method contracts.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `Documentation/README.md` matches the actual `warehouse_sim/` directory structure and `v5.0` scope.
- [ ] `Documentation/01` through `05` cover `pio_config_json`, `exact_wave_cursor`, `ALTER TABLE` migration, `ExactOrderLineSpec`/`ExactOrderSpec`, `ExactOrderStrategy`, `generate_wave()`, `SCPEngine.update_pio_config()`, and `SimulationManager` `v5.0` methods/DTOs.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No broken markdown links or conflicting legacy signatures
