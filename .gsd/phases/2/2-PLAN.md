---
phase: 2
plan: 2
wave: 2
depends_on:
  - "1"
files_modified:
  - warehouse_sim/tests/test_sim_service_pio_config.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "SimulationManager.get_pio_config() and update_pio_config() work end-to-end against real SQLite persistence for statistical fields, live interval rescheduling, auto-generation toggling, exact_repeat, and exact_queue."
    - "SimulationManager.trigger_pio_batch() executes both exact orders (including cubature splitting and untouched PCG64 PRNG stream) and statistical overrides while raising DomainError/ValueError cleanly on invalid inputs."
    - "SimulationManager._config and get_pio_config() remain strictly consistent after exact_queue exhaustion, resume_state() in a fresh SimulationManager, revert_to_checkpoint(), rewind_to_time(), and restart_state()."
  artifacts:
    - "warehouse_sim/tests/test_sim_service_pio_config.py covers get_pio_config(), update_pio_config(), extended trigger_pio_batch(), queue exhaustion, and rewind/resume/restart parity"
  key_links:
    - "Test suite verifies SimulationManager.update_pio_config() -> step() -> rewind_to_time() -> resume_state() round-trips via real SQLite files"
---

# Plan 2.2: `SimulationManager` PIO Config & Exact Order Integration Tests

## Objective
Create a dedicated, thorough `pytest` integration suite in `warehouse_sim/tests/test_sim_service_pio_config.py` verifying all Phase 2 `SimulationManager` capabilities (`get_pio_config`, `update_pio_config`, extended `trigger_pio_batch`, `_config` sync on `exact_queue` exhaustion, checkpoint/rewind/restart parity, and `resume_state()` against a real SQLite DB).

Purpose: Prove service-layer correctness, persistence parity, PRNG isolation, and error semantics before or alongside FastAPI API integration.
Output: `warehouse_sim/tests/test_sim_service_pio_config.py` passing cleanly via `warehouse_sim/.venv/bin/pytest`.

## Context
Load these files for context:
- `.gsd/phases/2/RESEARCH.md`
- `warehouse_sim/src/services/sim_service.py`
- `warehouse_sim/src/config_schema.py`
- `warehouse_sim/config/default_warehouse.yaml`
- `warehouse_sim/tests/test_sim_service.py`

## Tasks

<task type="auto">
  <name>Test SimulationManager.get_pio_config() and live update_pio_config() behaviors</name>
  <files>
    warehouse_sim/tests/test_sim_service_pio_config.py
  </files>
  <action>
    Create `warehouse_sim/tests/test_sim_service_pio_config.py` with fixtures using real SQLite databases in `tmp_path` and `warehouse_sim/config/default_warehouse.yaml`, and add comprehensive tests for `get_pio_config()` and `update_pio_config()`.

    Steps:
    1. Test uninitialized state: calling `get_pio_config()` or `update_pio_config(...)` before `create_state()` raises `StateNotFoundError`.
    2. Test `get_pio_config()` initial payload:
       - Assert `pio_config` matches `default_warehouse.yaml` (`auto_generate_pios=True`, `auto_mode="statistical"`, `order_arrival_interval_s=180.0`, `exact_wave_cursor=0`, `remaining_exact_waves=0`, `next_wave_sim_time == 180.0`).
       - Assert `target_cubature` exposes `name="CUB-EURO-PALLET-STD"`, `max_load_volume_m3=1.75`, `max_weight_kg=1000.0`.
       - Assert `available_items` contains all 8 SKUs sorted by `item_number` with populated `item_number`, `name`, `abc_class`, `weight_kg_per_case`, `cases_per_layer`, `layers_per_pallet`, `case_volume_m3`.
    3. Test live statistical & scheduling updates via `update_pio_config()`:
       - Update `order_arrival_interval_s=45.0`, `auto_wave_batch_size=3`, `avg_items_needed_per_order=2.0`, `sku_count_distribution="FIXED"`, `cases_per_item_distribution="FIXED"`, `avg_cases_per_item=2.0`, `planned_start_lead_time_s=300.0`, `staging_slack_time_s=900.0`, `simultaneous_items_picked=4`, `strategy_name="abc_velocity_weighted"`.
       - Verify `next_wave_sim_time` immediately reschedules to `sim_time + 45.0`, `hours_of_supply` in DB + `get_metrics()` + `get_snapshot()` updates immediately, and stepping `46.0` generates exactly `3` PIOs (honoring `auto_wave_batch_size=3`).
       - Test clearing `auto_wave_batch_size=None` explicitly restores automatic heuristic batch sizing.
       - Test toggling `auto_generate_pios=False` sets `next_wave_sim_time is None` and prevents waves when stepping `200.0`; toggling back to `True` schedules a single `PIO_WAVE_ARRIVAL` at `sim_time + order_arrival_interval_s`.
    4. Test `exact_repeat` and `exact_queue` updates + validation errors:
       - Configure `auto_mode="exact_repeat"` with `exact_orders`, step past two intervals, verify identical SKU/case orders per wave.
       - Configure `auto_mode="exact_queue"` with 2 queued waves (`queue_exhausted_behavior="stop"`), verify `remaining_exact_waves == 2`, step past 1st wave -> `exact_wave_cursor == 1`, `remaining_exact_waves == 1`; update `reset_exact_wave_cursor=True` -> cursor returns to `0`.
       - Verify invalid updates (unknown SKU in `exact_orders`, `UnknownPIOStrategyError` on invalid `strategy_name`, `auto_mode="exact_repeat"` with empty `exact_orders` while `auto_generate_pios=True`) raise `ConfigValidationError` / `UnknownPIOStrategyError` / `ValueError`.

    AVOID: Sharing mutable SQLite DB paths across tests or leaving background threads running on teardown.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service_pio_config.py -k "pio_config" -v
  </verify>
  <done>
    All `get_pio_config()` and `update_pio_config()` tests execute against real SQLite databases and pass cleanly.
  </done>
</task>

<task type="auto">
  <name>Test extended trigger_pio_batch() and _config sync across exhaustion, resume, rewind, and restart</name>
  <files>
    warehouse_sim/tests/test_sim_service_pio_config.py
  </files>
  <action>
    Expand `warehouse_sim/tests/test_sim_service_pio_config.py` to test extended `trigger_pio_batch()` (statistical + exact modes) and `self._config` synchronization across all lifecycle transitions.

    Steps:
    1. Test backward-compatible `trigger_pio_batch()` positional & keyword calls (`trigger_pio_batch(2, 2.0, 2, 1.0)`), plus new statistical overrides (`strategy_name="abc_velocity_weighted"`, `sku_count_distribution="FIXED"`, `cases_per_item_distribution="FIXED"`, `planned_start_lead_time_s=120.0`, `staging_slack_time_s=400.0`), verifying `PickingOrder` line counts and `planned_start_time` / `latest_finish_time` reflect the overrides while live `get_pio_config()` remains unchanged.
    2. Test `trigger_pio_batch(mode="statistical")` even when live `pio_config.strategy_name` was set to `"exact_orders"` (must automatically fall back to `"statistical_multi_sku"` rather than failing or generating empty orders).
    3. Test `trigger_pio_batch(mode="exact", exact_orders=[...])`:
       - Verify exact SKUs (`SKU-1001`, `SKU-3002`), aggregated duplicate SKU lines, pack-pattern sorting, cubature split when exceeding `CUB-EURO-PALLET-STD`, and timing overrides (`planned_start_lead_time_s`, `staging_slack_time_s`).
       - Verify `SimulationState.rng_state_json` is unchanged after exact batch generation (PRNG invariance) and that subsequent statistical generation produces the exact same sequence as a control manager that never called `mode="exact"`.
       - Verify errors: empty `exact_orders` with `mode="exact"` raises `ValueError`; `mode="statistical"` with `exact_orders` raises `ValueError`; unknown `strategy_name` raises `UnknownPIOStrategyError`; single-case cubature violation raises `IncompatibleCubatureError` (using a test YAML config with a tight outbound cubature).
    4. Test `self._config` synchronization across lifecycle transitions:
       - `exact_queue` exhaustion (`queue_exhausted_behavior="stop"`): after `step()` runs past the final queued wave, verify `mgr._config.pio_generator.auto_generate_pios is False`, `mgr.get_pio_config().pio_config.auto_generate_pios is False`, `mgr.get_pio_config().remaining_exact_waves == 0`, and `mgr.get_pio_config().next_wave_sim_time is None`.
       - `save_state()` + `resume_state()` on a **brand new** `SimulationManager(db_url=temp_db_path)`: verify `resumed_mgr.get_pio_config()` and `resumed_mgr._config.pio_generator` preserve the modified `order_arrival_interval_s`, `auto_mode`, `exact_wave_queue`, and `exact_wave_cursor` (not overwritten by profile YAML defaults).
       - `revert_to_checkpoint()`, `rewind_to_time()`, and `restart_state()`: verify changing PIO config at `t=50s`, stepping to `t=200s`, rewinding to `t=25s` (before the config change), and restarting to `t=0s` restores `mgr._config.pio_generator` and `get_pio_config()` identically to those historical timestamps.

    AVOID: Skipping PRNG invariance verification or failing to test `resume_state()` in a second `SimulationManager` instance (which catches in-memory-only vs SQLite persistence bugs).
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service_pio_config.py -v
  </verify>
  <done>
    Every test in `test_sim_service_pio_config.py` passes cleanly, proving exact/statistical `trigger_pio_batch()`, PRNG isolation, queue exhaustion sync, and `resume`/`revert`/`rewind`/`restart` parity.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `get_pio_config()`, `update_pio_config()`, and extended `trigger_pio_batch()` are verified against real SQLite persistence.
- [ ] Exact mode PRNG invariance, cubature validation/splitting, and error paths (`UnknownPIOStrategyError`, `IncompatibleCubatureError`, `ValueError`, `ConfigValidationError`) are tested.
- [ ] `self._config` synchronization is verified after `exact_queue` exhaustion, `resume_state()`, `revert_to_checkpoint()`, `rewind_to_time()`, and `restart_state()`.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in tests
