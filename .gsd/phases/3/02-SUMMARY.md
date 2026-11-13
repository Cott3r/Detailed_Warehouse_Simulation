# Plan 3.02 Summary: SCP Scheduler, Demand Replenishment & Capacity Gating

**Status:** Completed
**Phase:** 3 (Wave 2)
**Plan:** 02
**Tasks Completed:** 2/2

## Overview
Implemented the complete `SCPScheduler` in `warehouse_sim/src/simulation/scheduler.py` along with a comprehensive test suite in `warehouse_sim/tests/test_simulation_scheduler.py`. This component handles demand scanning in Earliest-Due-Date (EDD) order, Picking Reserve FIFO tray allocation, finite Picking Reserve capacity gating ($C_{\text{free}}$), layer quantization ($L_{\text{req}}$), head-of-line deficit reservation ($D_{\text{head}}$), deadline-aware repacking station selection with strict station exclusivity and robot preference, `HIGH_BAY_STOCKOUT` blocking (ADR-05), and dynamic Hours of Supply (HoS) telemetry calculation.

## Changes Completed

### Task 1: `select_repacking_station`, Lexical Tie-Breaker, and `calculate_hours_of_supply`
- **Source:** `warehouse_sim/src/simulation/scheduler.py`
  - Defined `SchedulerTickReport` dataclass with fields `sim_time`, `hours_of_supply`, `allocated_trays`, `created_rpos`, `released_rpos`, `blocked_pios`, `assigned_pios`, and `dispatched_tpos`.
  - Implemented `SCPScheduler.select_repacking_station()`:
    - Enforces station exclusivity: candidate must satisfy `not s.is_busy and s.active_order_id is None and getattr(s, 'current_lu_id', None) is None`.
    - Restricts non-robot-compatible pallets (`lu.is_robot_compatible and pkv.robot_depalletizable`) strictly to WORKER stations.
    - Prefers idle ROBOT stations for robot-compatible pallets.
    - Implemented Phase 3 Decision 3 deadline check: when all ROBOT stations are busy, calculates `earliest_robot_finish = earliest_robot_free + (l_req * robot_time_per_layer)`. Falls back to an idle WORKER only if waiting for a ROBOT exceeds `rpo_latest_finish_time`; holds the order in `PLANNED` if the robot will finish in time.
    - Tie-breaks multiple idle stations deterministically by `(s.available_at_sim_time ASC, s.station_code ASC)`.
  - Implemented `SCPScheduler.calculate_hours_of_supply()`:
    - Returns `0.0` when Picking Reserve is empty.
    - Computes hourly pending demand rate $R_{\text{pending}}$ across active/planned orders within scheduling horizon $H$.
    - Computes configured hourly demand rate $R_{\text{configured}}$ from `PIOGeneratorConfig`.
    - Returns `round(U_current / max(R_pending, R_configured), 4)`.
- **Tests:** `warehouse_sim/tests/test_simulation_scheduler.py`
  - 8 unit tests validating robot preference, worker restriction, deadline-aware fallback, station exclusivity, lexical tie-breaking, empty reserve handling, and dual-rate Hours of Supply calculation.
- **Commit:** `2aecea8 feat(phase-3): implement select_repacking_station and calculate_hours_of_supply`

### Task 2: `SCPScheduler.schedule_tick` (Capacity Gate, EDD Reservation, Stockout Blocking, and Order Generation)
- **Source:** `warehouse_sim/src/simulation/scheduler.py`
  - Implemented `schedule_tick()`:
    - Updates simulation state time and dynamic `hours_of_supply`.
    - Computes free capacity $C_{\text{free}} = \max(0, C_{\text{max}} - (U_{\text{current}} + U_{\text{inbound}}))$.
    - Scans candidate PIOs strictly in EDD order `(planned_start_time, latest_finish_time, pio_number)`.
    - Allocates existing unallocated Picking Reserve trays FIFO by `lu_barcode ASC`.
    - Computes head-of-line deficit $D_{\text{head}}$ and gates reservable capacity for non-head PIOs by $\max(0, C_{\text{free}} - D_{\text{head}})$, preventing downstream orders from deadlocking the earliest due order.
    - Enforces High Bay stockout check (ADR-05): transitions PIO to `OrderStatus.BLOCKED` when High Bay stock is insufficient.
    - Enforces layer quantization $L_{\text{req}} = \min(\lceil D_{\text{item}} / M \rceil, \text{avail\_pallet\_layers}, C_{\text{avail}} // M)$, withholding release when $C_{\text{avail}} < M$.
    - Dispatches `RepackingOrder` and inbound `TransportOrder`, incrementing `StorageArea.reserved_inbound_count` by $L_{\text{req}} \times M$.
    - Selects partial pallets first `(case_quantity ASC, lu_barcode ASC)`.
    - Assigns PIOs with all cases allocated in reserve to idle picking robot stations, transitioning to `OrderStatus.IN_PROGRESS` and dispatching the first tray via `TransportOrder`.
- **Tests:** `warehouse_sim/tests/test_simulation_scheduler.py`
  - 7 additional integration tests covering capacity gate withholding ($C_{\text{free}} < M$), head-of-line reservation blocking downstream starvation, stockout blocking, layer quantization rounding and capacity capping, station exclusivity under stress, FIFO tray allocation, and picking robot assignment.
- **Commit:** `6ee3663 feat(phase-3): implement schedule_tick with capacity gate and EDD reservation`

## Verification Evidence
- `pytest warehouse_sim/tests/test_simulation_scheduler.py`: 15 passed in 2.43s.
- `pytest warehouse_sim/tests/`: 63 passed in 5.10s (0 failures, 0 regressions across entire test suite).

## Decisions Applied
- **Strict Station Exclusivity:** Stations enforce `<= 1` active order (`is_busy == False`, `active_order_id is None`, `getattr(s, 'current_lu_id', None) is None`).
- **Deadline-Aware Robot Fallback (Phase 3 Decision 3):** Holds RPO for busy ROBOT when `earliest_robot_finish <= rpo_latest_finish_time`; falls back to idle WORKER when deadline would be violated.
- **EDD Head-of-Line Deficit Reservation (Phase 3 Decision 4):** Reserved $D_{\text{head}}$ prevents subsequent orders from exhausting $C_{\text{free}}$.
- **Stockout Blocking (ADR-05):** Insufficient High Bay stock immediately marks PIO as `OrderStatus.BLOCKED`.
- **Inbound Reserved Counter:** Synchronized `StorageArea.reserved_inbound_count` for Picking Reserve.

