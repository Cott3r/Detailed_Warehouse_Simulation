---
phase: 1
plan: 4
wave: 3
depends_on:
  - "1"
  - "2"
  - "3"
files_modified:
  - warehouse_sim/src/simulation/bootstrap.py
  - warehouse_sim/src/simulation/engine.py
  - warehouse_sim/tests/test_simulation_bootstrap.py
  - warehouse_sim/tests/test_simulation_engine.py
  - warehouse_sim/tests/test_engine_rewind_determinism.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "StateBootstrapper persists initial pio_config_json and exact_wave_cursor=0 into SimulationState and GENESIS checkpoint while respecting both auto_generate_pios and legacy custom_options['auto_generate_pios']."
    - "SCPEngine._handle_pio_wave_arrival dispatches through generator.generate_wave(), disables auto_generate_pios cleanly on exact_queue stop exhaustion, and schedules the next wave using current order_arrival_interval_s."
    - "SCPEngine.update_pio_config() validates and persists live PIOGeneratorConfig changes, toggles auto_generate_pios, reschedules pending PIO_WAVE_ARRIVAL without duplicates, and preserves 100% deterministic checkpoint, revert_to_checkpoint, rewind_to_time, and restart_from_genesis parity."
  artifacts:
    - "warehouse_sim/src/simulation/bootstrap.py initializes pio_config_json and exact_wave_cursor"
    - "warehouse_sim/src/simulation/engine.py implements update_pio_config(), synchronized _rebuild_in_memory_state(), and mode-aware _handle_pio_wave_arrival()"
    - "warehouse_sim/tests/test_simulation_bootstrap.py, test_simulation_engine.py, and test_engine_rewind_determinism.py verify live updates, no-duplicate rescheduling, queue exhaustion, and rewind determinism"
  key_links:
    - "StateBootstrapper -> SimulationState.pio_config_json -> GENESIS checkpoint -> SCPEngine._rebuild_in_memory_state"
    - "SCPEngine.update_pio_config -> candidate_cfg.validate_cross_field_rules() -> state.pio_config_json / exact_wave_cursor -> single PIO_WAVE_ARRIVAL heap reconciliation -> _sync_heap_to_db"
    - "SCPEngine._handle_pio_wave_arrival -> PickingOrderGenerator.generate_wave -> state.pio_config_json stop update on exact_queue exhaustion"
---

# Plan 1.4: `StateBootstrapper` & `SCPEngine` Live Config, Wave Dispatch, and Rewind Determinism

## Objective
Integrate the extended `PIOGeneratorConfig`, `SimulationState.pio_config_json` / `exact_wave_cursor`, and `PickingOrderGenerator.generate_wave()` into `StateBootstrapper` and `SCPEngine`, adding `SCPEngine.update_pio_config(...)` for live `auto_generate_pios` toggling, live `order_arrival_interval_s` rescheduling without duplicate `PIO_WAVE_ARRIVAL` events, exact wave execution, and deterministic checkpoint/rewind/genesis reset.

Purpose: Complete Phase 1 end-to-end in `warehouse_sim/src/` so live PIO configuration changes are safely persisted, executed on the discrete event heap, and faithfully restored across any checkpoint or rewind operation.
Output: Updated `bootstrap.py`, `engine.py`, and integration/determinism tests in `test_simulation_bootstrap.py`, `test_simulation_engine.py`, and `test_engine_rewind_determinism.py`.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/REQUIREMENTS.md`
- `warehouse_sim/src/config_schema.py`
- `warehouse_sim/src/models.py`
- `warehouse_sim/src/database.py`
- `warehouse_sim/src/generators/pio_generator.py`
- `warehouse_sim/src/simulation/bootstrap.py`
- `warehouse_sim/src/simulation/engine.py`
- `warehouse_sim/tests/test_simulation_bootstrap.py`
- `warehouse_sim/tests/test_simulation_engine.py`
- `warehouse_sim/tests/test_engine_rewind_determinism.py`

## Tasks

<task type="auto">
  <name>Update StateBootstrapper to persist pio_config_json, exact_wave_cursor, and unified auto_generate_pios</name>
  <files>
    warehouse_sim/src/simulation/bootstrap.py
    warehouse_sim/tests/test_simulation_bootstrap.py
  </files>
  <action>
    Update `StateBootstrapper.initialize_state_from_config()` in `warehouse_sim/src/simulation/bootstrap.py` and add corresponding bootstrap tests.

    Steps:
    1. Call `effective_auto = config.pio_generator.effective_auto_generate_pios()` (shared helper defined on `PIOGeneratorConfig` in Plan 1.1, which handles both first-class `auto_generate_pios` and post-load legacy `custom_options["auto_generate_pios"]` mutations without duplicating logic).
    2. Normalize `effective_pio_cfg = config.pio_generator` (if `effective_auto != config.pio_generator.auto_generate_pios`, update `auto_generate_pios=effective_auto` via `model_copy`) and serialize `pio_config_json = json.dumps(effective_pio_cfg.model_dump(mode="json"), sort_keys=True)`.
    3. Pass `pio_config_json=pio_config_json` and `exact_wave_cursor=0` when creating `SimulationState(**state_kwargs)` so they are stored on the active state BEFORE the `GENESIS` checkpoint is created.
    4. Replace `config.pio_generator.custom_options.get("auto_generate_pios", True)` at line 374 with `effective_auto` when deciding whether to schedule the initial `t = 0.0` `PIO_WAVE_ARRIVAL` event.
    5. In `warehouse_sim/tests/test_simulation_bootstrap.py`, add tests verifying:
       - `state.pio_config_json` and `state.exact_wave_cursor == 0` are persisted on bootstrap and preserved in the `GENESIS` checkpoint.
       - Setting `auto_generate_pios=False` (directly OR via `custom_options["auto_generate_pios"] = False`) omits initial `PIO_WAVE_ARRIVAL` from `SimulationEventRecord`.

    AVOID: Skipping `pio_config_json` initialization before `create_checkpoint(..., CheckpointType.GENESIS)`, because `GENESIS` must snapshot the initial `PIOGeneratorConfig`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_bootstrap.py -v
  </verify>
  <done>
    StateBootstrapper persists pio_config_json and exact_wave_cursor=0 on active state and GENESIS checkpoint, honors both auto_generate_pios forms, and all bootstrap tests pass.
  </done>
</task>

<task type="auto">
  <name>Implement live update_pio_config(), state-synced rebuild, and mode-aware wave handling in SCPEngine</name>
  <files>
    warehouse_sim/src/simulation/engine.py
  </files>
  <action>
    Update `warehouse_sim/src/simulation/engine.py` so `SCPEngine` synchronizes `PIOGeneratorConfig` from/to `SimulationState.pio_config_json`, dispatches waves via `PickingOrderGenerator.generate_wave()`, and safely handles live config updates without duplicate `PIO_WAVE_ARRIVAL` events.

    Steps:
    1. In `SCPEngine.__init__(state_id, config, db, auto_generate_pios=None)`:
       - Store `self._explicit_auto_generate_override: Optional[bool] = bool(auto_generate_pios) if auto_generate_pios is not None else None` before calling `self._rebuild_in_memory_state(state, uow)`.
       - Resolve `self.auto_generate_pios` cleanly inside `_rebuild_in_memory_state` instead of reading `custom_options` directly in `__init__`.
    2. In `SCPEngine._rebuild_in_memory_state(self, state, uow)`:
       - If `state.pio_config_json` is non-empty and `!= "{}"`:
         - Parse `loaded_pio_cfg = PIOGeneratorConfig.model_validate_json(state.pio_config_json)`.
         - Update `self.config = self.config.model_copy(update={"pio_generator": loaded_pio_cfg})`.
         - `effective_auto = loaded_pio_cfg.auto_generate_pios`.
       - Else (bare `SimulationState` test fixture with `pio_config_json == "{}"`):
         - `effective_auto = self.config.pio_generator.effective_auto_generate_pios()`.
       - Set `self.auto_generate_pios = self._explicit_auto_generate_override if self._explicit_auto_generate_override is not None else bool(effective_auto)`.
       - Recreate `self.generator = PickingOrderGenerator(self.config.pio_generator, self.rng)` and rebuild `self.events` heap.
    3. In `SCPEngine._handle_pio_wave_arrival(self, event, uow)`:
       - Update `state.sim_time = event.sim_time` and save.
       - Guard: if `not self.auto_generate_pios`: return early.
       - Call `_, should_continue = self.generator.generate_wave(uow, self.state_id, self.config)`.
       - Refresh `state = uow.states.get_by_id(self.state_id)`; sync `self.rng` from `state.rng_state_json` if present and keep `self.generator = PickingOrderGenerator(self.config.pio_generator, self.rng)`.
       - If `not should_continue`:
         - Queue exhausted with `queue_exhausted_behavior == "stop"`:
           - Set `self.auto_generate_pios = False` and `self._explicit_auto_generate_override = None`.
           - Build `updated_pio_cfg` (`model_copy(update={"auto_generate_pios": False})`, also updating `custom_options["auto_generate_pios"] = False` only if `"auto_generate_pios"` key already existed in `custom_options`).
           - Update `self.config = self.config.model_copy(update={"pio_generator": updated_pio_cfg})`, `self.generator = PickingOrderGenerator(updated_pio_cfg, self.rng)`, persist `state.pio_config_json = json.dumps(updated_pio_cfg.model_dump(mode="json"), sort_keys=True)`, save `state`.
           - Ensure no pending `PIO_WAVE_ARRIVAL` remains in `self.events`.
       - Else if `self.auto_generate_pios`:
         - Schedule next `PIO_WAVE_ARRIVAL` at `round(event.sim_time + self.config.pio_generator.order_arrival_interval_s, 6)`, `priority=10`, `sequence_id=uow.states.next_event_sequence_id(state)`.
    4. Implement `SCPEngine.update_pio_config(self, new_pio_config: PIOGeneratorConfig, reset_queue_cursor: Optional[bool] = None, reschedule_pending_wave: bool = True) -> SimulationState`:
       - Validate `validated_pio = PIOGeneratorConfig.model_validate(new_pio_config.model_dump(mode="python"))`, verify `PIOStrategyRegistry.get(validated_pio.strategy_name)`, build `candidate_cfg = self.config.model_copy(update={"pio_generator": validated_pio})`, and invoke `candidate_cfg.validate_cross_field_rules()`.
       - Inside `with self.db.unit_of_work() as uow:`:
         - Load `state = uow.states.get_by_id(self.state_id)` (`ValueError` if None) and capture `old_pio = self.config.pio_generator`.
         - Update `state.exact_wave_cursor`: if `reset_queue_cursor is True` OR (`reset_queue_cursor is None` and `validated_pio.exact_wave_queue != old_pio.exact_wave_queue`), set `state.exact_wave_cursor = 0`.
         - Clear `self._explicit_auto_generate_override = None`, update `self.config = candidate_cfg`, `self.auto_generate_pios = bool(validated_pio.auto_generate_pios)`, `self.generator = PickingOrderGenerator(validated_pio, self.rng)`.
         - Persist `state.pio_config_json = json.dumps(validated_pio.model_dump(mode="json"), sort_keys=True)`.
         - Reconcile `PIO_WAVE_ARRIVAL` events in `self.events` without duplicates:
           - Extract `pending_waves = [ev for ev in self.events if ev.event_type == EventType.PIO_WAVE_ARRIVAL]` and remove all `PIO_WAVE_ARRIVAL` from `self.events`.
           - If `self.auto_generate_pios`:
             - `now = round(self.clock.sim_time, 6)`
             - If `pending_waves`:
               - Pick earliest `chosen = min(pending_waves, key=lambda ev: (ev.sim_time, ev.priority, ev.sequence_id))`.
               - If `reschedule_pending_wave` and `abs(validated_pio.order_arrival_interval_s - old_pio.order_arrival_interval_s) > 1e-9` and `chosen.sim_time > now`:
                 replace `chosen.sim_time` with `round(now + validated_pio.order_arrival_interval_s, 6)` (creating an updated `SimEvent`).
               - Append `chosen` (exactly one `PIO_WAVE_ARRIVAL`) back to `self.events`.
             - Else (toggled OFF -> ON):
               - Allocate `seq = uow.states.next_event_sequence_id(state)` and append `SimEvent(sim_time=round(now + validated_pio.order_arrival_interval_s, 6), priority=10, sequence_id=seq, event_type=EventType.PIO_WAVE_ARRIVAL)`.
           - `heapq.heapify(self.events)`.
         - Update `state.sim_time = round(self.clock.sim_time, 6)` and `state.hours_of_supply = self.scheduler.calculate_hours_of_supply(uow, self.state_id, self.config, state.sim_time)`.
         - `uow.states.save(state)` and `self._sync_heap_to_db(uow)`.
         - Return `state`.

    AVOID: Leaving multiple `PIO_WAVE_ARRIVAL` events in `self.events` when toggling `auto_generate_pios` or rescheduling `order_arrival_interval_s`.
    AVOID: Mutating `self.config` in place without `model_copy`, or breaking `SCPEngine(..., auto_generate_pios=False)` in existing tests.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_engine.py -v
  </verify>
  <done>
    SCPEngine executes statistical, exact_repeat, and exact_queue waves, cleanly updates live PIOGeneratorConfig without duplicate heap events, and passes all existing engine tests.
  </done>
</task>

<task type="auto">
  <name>Add SCPEngine live-config, auto-wave mode, and checkpoint/rewind/genesis determinism tests</name>
  <files>
    warehouse_sim/tests/test_simulation_engine.py
    warehouse_sim/tests/test_engine_rewind_determinism.py
  </files>
  <action>
    Add targeted integration and determinism tests across `warehouse_sim/tests/test_simulation_engine.py` and `warehouse_sim/tests/test_engine_rewind_determinism.py`.

    Steps:
    1. In `warehouse_sim/tests/test_simulation_engine.py`, add tests for:
       - Live `update_pio_config`: toggling `auto_generate_pios` ON -> OFF removes pending `PIO_WAVE_ARRIVAL` from both `engine.events` and DB; toggling OFF -> ON schedules exactly 1 `PIO_WAVE_ARRIVAL` at `sim_time + order_arrival_interval_s` with zero duplicates across repeated toggles.
       - Live `order_arrival_interval_s` rescheduling: changing interval from `180.0` to `45.0` at `sim_time=30.0` reschedules the single pending wave to `75.0` (and leaves a `t=0.0` due wave at `0.0` when updated at `t=0.0`), updating DB `SimulationEventRecord` and `hours_of_supply`.
       - `auto_mode="exact_repeat"` runs end-to-end across multiple waves generating identical SKU/case `PickingOrder`s each wave.
       - `auto_mode="exact_queue"` with `queue_exhausted_behavior="stop"` consumes each queued wave, advances `exact_wave_cursor`, sets `auto_generate_pios=False` in `state.pio_config_json` upon consuming the final wave, and emits no further waves.
       - `auto_mode="exact_queue"` with `queue_exhausted_behavior="fallback_statistical"` transitions smoothly to statistical orders once the queue finishes.
    2. In `warehouse_sim/tests/test_engine_rewind_determinism.py`, add tests for:
       - Checkpoint & `revert_to_checkpoint` determinism across live `update_pio_config` (`exact_queue` mid-consumption + interval change): create checkpoint at `t=50` with active `exact_queue`, advance to `t=200`, record `state_digest`, revert to `t=50` checkpoint, verify `pio_config_json`, `exact_wave_cursor`, `engine.config.pio_generator`, and pending `PIO_WAVE_ARRIVAL` match `t=50`, then re-advance to `t=200` and assert bit-for-bit identical `state_digest`.
       - `rewind_to_time` replay determinism under `exact_queue` and modified `order_arrival_interval_s` (checkpoint at `t=40` -> advance to `t=200` -> `rewind_to_time(120)` matches a fresh forward run at `t=120`).
       - `restart_from_genesis` restores original `GENESIS` `pio_config_json` (`auto_mode="statistical"`, initial `order_arrival_interval_s`) and `exact_wave_cursor == 0` even after mid-run `update_pio_config` mutations.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_bootstrap.py warehouse_sim/tests/test_simulation_engine.py warehouse_sim/tests/test_engine_rewind_determinism.py -v
  </verify>
  <done>
    All bootstrap, engine, and rewind determinism tests pass with zero failures or skipped tests.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `StateBootstrapper` persists `pio_config_json` and `exact_wave_cursor=0` into active state and `GENESIS` checkpoint.
- [ ] `SCPEngine.update_pio_config()` handles live `auto_generate_pios` toggling and `order_arrival_interval_s` rescheduling with at most one `PIO_WAVE_ARRIVAL` event on the heap and DB.
- [ ] `SCPEngine` executes `statistical`, `exact_repeat`, and `exact_queue` (`stop` / `fallback_statistical`) waves cleanly with 100% deterministic checkpoint, `revert_to_checkpoint`, `rewind_to_time`, and `restart_from_genesis`.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero regressions across `test_config_schema.py`, `test_state_repository.py`, `test_pio_generator.py`, `test_simulation_bootstrap.py`, `test_simulation_engine.py`, and `test_engine_rewind_determinism.py`
