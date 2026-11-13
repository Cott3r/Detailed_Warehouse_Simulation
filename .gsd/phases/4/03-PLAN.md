---
phase: 4
plan: "03"
wave: 3
depends_on: ["01", "02"]
files_modified:
  - warehouse_sim/tests/test_e2e_determinism.py
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "Multi-profile execution in a shared SQLite database maintains absolute data isolation with zero cross-talk between simulation states"
    - "Running identical profile and seed to t=3600.0 at 10x vs 10,000x yields bit-for-bit identical state_digest, entity UUIDs, and inventory locations"
    - "Advancing to t=3600.0, rewinding to t=1800.0, and restarting from genesis reproduces bit-for-bit identical state_digest values at t=1800.0, t=0.0 (GENESIS), and replayed t=3600.0"
    - "Entire test suite across all unit, integration, and E2E test files passes with 100% green status"
    - "warehouse_sim/main.py --demo-multi-state completes end-to-end with 0 exit code"
  artifacts:
    - warehouse_sim/tests/test_e2e_determinism.py
  key_links:
    - "Validates REQ-09, REQ-10, and SPEC Success Criteria 31, 32, 33, 34, and 35"
---

# Plan 4.03: End-to-End Determinism, Cross-Speed Scaling & Full Verification

## Objective
Implement rigorous end-to-end determinism tests in `warehouse_sim/tests/test_e2e_determinism.py` verifying multi-profile SQLite isolation without cross-talk, cross-speed bit-for-bit determinism at `t = 3600.0` between `10x` and `10,000x` speed scaling, and arbitrary timestamp rewind / genesis restart reproducibility (`SPEC.md:31-35`, `REQ-10`). Execute the entire regression test suite across all 12 test modules and verify that `main.py --demo-multi-state` runs cleanly end-to-end.

## Context
Load these files for context:
- .gsd/SPEC.md (Success Criteria 31-35)
- .gsd/REQUIREMENTS.md (REQ-09, REQ-10)
- .gsd/DECISIONS.md (ADRs 01-06 and Phase 1-4 decisions)
- .gsd/phases/4/RESEARCH.md
- warehouse_sim/src/services/sim_service.py
- warehouse_sim/main.py
- warehouse_sim/config/default_warehouse.yaml
- warehouse_sim/config/high_throughput_warehouse.yaml

## Tasks

<task type="auto">
  <name>Implement comprehensive end-to-end determinism tests in test_e2e_determinism.py</name>
  <files>
    warehouse_sim/tests/test_e2e_determinism.py
  </files>
  <action>
    1. Create `warehouse_sim/tests/test_e2e_determinism.py`.
    2. Test 1: **Multi-Profile SQLite Isolation (`SPEC.md:32`)**:
       - Create a shared temporary SQLite database (`temp_db`).
       - Load `default_warehouse.yaml` and `high_throughput_warehouse.yaml` into the same database.
       - Create State A (`"state_default"`) from `default_warehouse` and State B (`"state_high_tp"`) from `high_throughput_warehouse`.
       - Step State A for 1,800 simulated seconds; step State B for 3,600 simulated seconds.
       - Trigger 5 PIOs in State A via `sim_manager.trigger_pio_batch(5)`.
       - Query State B metrics: assert State B's order counts, tray counts, and simulation time are completely untouched by State A's actions.
       - Assert no foreign-key leaks or shared loading units between State A and State B.
    3. Test 2: **Cross-Speed Bit-for-Bit Determinism (`REQ-10`, `SPEC.md:33`)**:
       - In an isolated SQLite DB, instantiate Run 1 using `default_warehouse.yaml` and a fixed master seed (e.g. `42`).
       - Set speed multiplier to `10.0x`. Step or run simulation to `t = 3600.0` (1 simulated hour).
       - Record:
         - `digest_10x = sim_manager.get_metrics().state_digest`
         - Active entities summary (sorted list of `(lu.id, lu.current_area_type)` and `(order.id, order.status)`).
       - In a second isolated SQLite DB, instantiate Run 2 using identical `default_warehouse.yaml` and identical master seed (`42`).
       - Set speed multiplier to `10000.0x`. Step or run simulation to `t = 3600.0`.
       - Record:
         - `digest_10000x = sim_manager.get_metrics().state_digest`
         - Active entities summary for Run 2.
       - Assertions:
         - `digest_10x == digest_10000x` (exact bit-for-bit SHA-256 match).
         - Active entity UUIDs, counts, and inventory locations match 100% identically between the two runs.
    4. Test 3: **Arbitrary Timestamp Rewind & Genesis Restart Determinism (`SPEC.md:34`)**:
       - Instantiate state using `default_warehouse.yaml`, `master_seed = 999`.
       - Record `genesis_digest` at `t = 0.0` from `sim_manager.get_metrics().state_digest`.
       - Advance state to `t = 1800.0`. Record `digest_1800`.
       - Call `sim_manager.save_state("ckpt_1800")`.
       - Advance state to `t = 3600.0`. Record `digest_3600`.
       - Call `sim_manager.rewind_to_time(1800.0)`.
       - Fetch metrics: assert `sim_time_s == 1800.0` and `metrics.state_digest == digest_1800`.
       - Call `sim_manager.restart_state()`.
       - Fetch metrics: assert `sim_time_s == 0.0` and `metrics.state_digest == genesis_digest`.
       - Replay forward to `t = 3600.0` via `sim_manager.step(3600.0)`.
       - Fetch metrics: assert `sim_time_s == 3600.0` and `metrics.state_digest == digest_3600`.
    5. Test 4: **High-Throughput Profile Scaling & Resilience**:
       - Load `high_throughput_warehouse.yaml` with 20 stations and accelerated arrival rates.
       - Step for 3,600 simulated seconds at `10,000x`.
       - Assert no deadlocks occur, `hours_of_supply > 0`, and `sla_on_time_pct` is computed and valid.
    
    AVOID: Using nondeterministic seeds or random time.time() seeds for determinism comparison tests.
    USE: Explicit integer `master_seed` parameter to guarantee reproducible PCG64 PRNG execution.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_e2e_determinism.py -v
  </verify>
  <done>
    All tests in test_e2e_determinism.py pass with 100% green status, proving cross-speed determinism, arbitrary rewind, genesis restart, and multi-profile isolation.
  </done>
</task>

<task type="auto">
  <name>Run full regression test suite and execute CLI demo-multi-state verification</name>
  <files>
    warehouse_sim/tests/test_e2e_determinism.py
  </files>
  <action>
    1. Run the complete pytest test suite across the entire project:
       `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/ -v`
       Verify all test files pass cleanly:
       - `test_config_schema.py`
       - `test_models.py`
       - `test_state_repository.py`
       - `test_pio_generator.py`
       - `test_simulation_clock.py`
       - `test_simulation_bootstrap.py`
       - `test_simulation_scheduler.py`
       - `test_simulation_engine.py`
       - `test_engine_rewind_determinism.py`
       - `test_sim_service.py`
       - `test_cli.py`
       - `test_e2e_determinism.py`
    2. Run the executable CLI verification command:
       `warehouse_sim/.venv/bin/python warehouse_sim/main.py --demo-multi-state`
       Verify that:
       - Exit code is 0.
       - Rich telemetry tables and step verification summary are displayed cleanly without tracebacks.
       - All 5 steps pass.
    3. Verify that test runs leave no orphan SQLite test database files.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/ -v && warehouse_sim/.venv/bin/python warehouse_sim/main.py --demo-multi-state
  </verify>
  <done>
    Full regression test suite passes with 0 failures, and main.py --demo-multi-state runs end-to-end with exit code 0.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] Running identical seed to `t = 3600.0` at `10x` vs `10,000x` produces bit-for-bit identical `state_digest`, UUIDs, and inventory positions
- [ ] Rewind to `t = 1800.0`, genesis restart to `t = 0.0`, and replaying to `t = 3600.0` produces bit-for-bit identical `state_digest` values
- [ ] Multi-profile execution in a shared SQLite database maintains absolute state isolation
- [ ] `pytest warehouse_sim/tests/` passes 100% across all 12 test modules
- [ ] `python main.py --demo-multi-state` completes end-to-end with 0 exit code

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in any tests
