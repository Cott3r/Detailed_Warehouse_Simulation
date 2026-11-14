---
phase: 1
plan: 5
wave: 5
gap_closure: true
depends_on:
  - "04-PLAN"
files_modified:
  - warehouse_sim/src/simulation/recorder.py
autonomous: true

must_haves:
  truths:
    - "MovementRecorder.reconstruct_snapshot_at accurately calculates progress_total using line.cases_required on PickingOrderLine without raising AttributeError"
    - "All 149 tests across the entire test suite (including test_cli.py and test_e2e_determinism.py) pass with 100% green assertions"
  artifacts:
    - "warehouse_sim/src/simulation/recorder.py"
---

# Plan 1.5: Fix `PickingOrderLine.cases_required` Attribute Access in Snapshot Reconstruction

<objective>
Fix the `AttributeError: 'PickingOrderLine' object has no attribute 'cases_needed'` bug in `warehouse_sim/src/simulation/recorder.py` line 1051 by replacing `line.cases_needed` with `line.cases_required`, and verify that the full 149-test suite (including `test_cli.py` and `test_e2e_determinism.py`) completes with 100% passing tests.
</objective>

<context>
Load for context:
- warehouse_sim/src/models.py (lines 396-417, definition of `PickingOrderLine`)
- warehouse_sim/src/simulation/recorder.py (lines 1045-1065, picking station card reconstruction)
- warehouse_sim/tests/test_cli.py
- warehouse_sim/tests/test_e2e_determinism.py
</context>

<tasks>

<task type="auto">
  <name>Correct attribute access on PickingOrderLine in recorder.py</name>
  <files>warehouse_sim/src/simulation/recorder.py</files>
  <action>
    In `warehouse_sim/src/simulation/recorder.py` around line 1051:
    Replace:
    ```python
    lines = uow.orders.get_picking_order_lines(pio.id)
    progress_completed = sum(line.cases_picked for line in lines)
    progress_total = max(1, sum(line.cases_needed for line in lines))
    ```
    With:
    ```python
    lines = uow.orders.get_picking_order_lines(pio.id)
    progress_completed = sum(line.cases_picked for line in lines)
    progress_total = max(1, sum(line.cases_required for line in lines))
    ```
    AVOID: Using `line.cases_needed` (which does not exist on `PickingOrderLine`).
    USE: `line.cases_required` as declared in `warehouse_sim/src/models.py`.
  </action>
  <verify>warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_cli.py -k test_demo_multi_state_execution</verify>
  <done>test_demo_multi_state_execution passes cleanly without AttributeError.</done>
</task>

<task type="auto">
  <name>Run full test suite to confirm complete regression-free operation</name>
  <files>warehouse_sim/src/simulation/recorder.py</files>
  <action>
    Run the full pytest suite across all 149 tests:
    `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/`
    Verify that all 149 tests pass with 0 failures.
  </action>
  <verify>warehouse_sim/.venv/bin/pytest warehouse_sim/tests/</verify>
  <done>All 149 tests in warehouse_sim/tests/ pass with 0 failures.</done>
</task>

</tasks>
