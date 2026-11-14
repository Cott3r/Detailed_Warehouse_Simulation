---
phase: 5
verified: 2026-11-14T13:50:00Z
status: failed
score: 3/4 must-haves verified
is_re_verification: false
gap_plans:
  - .gsd/phases/5/05-PLAN.md
---

# Phase 5 Verification Report: UI Layout, ViewBox Scrolling & Checkpoint Resource Adjustment

## Executive Summary

Phase 5 aimed to refine the Warehouse Digital Twin web interface and optimize backend simulation resources by disabling automatic periodic checkpoints by default, removing Save State / Replay Scrubber toggle buttons from the UI, widening Zone cards and containers to eliminate text clipping, and dynamically calculating the SVG `viewBox` canvas size (2188x700) with a dedicated overflow scroll container.

Empirical verification confirms that 3 of the 4 must-haves passed completely, and the production frontend build and all 97 frontend Vitest tests pass cleanly. However, **Must-Have 1 failed** due to a regression in the backend test suite: `warehouse_sim/tests/test_engine_rewind_determinism.py::test_auto_save_retention_pruning` fails because it was written assuming auto-checkpoints were enabled by default and was not updated with `enable_auto_checkpoints = True`. Under GSD non-negotiable verification rules ("One FAIL fails the phase. Do not average, do not round up, do not soften the verdict"), the phase verdict is **FAIL**. A gap closure plan (`.gsd/phases/5/05-PLAN.md`) has been created to resolve this regression.

---

## Must-Haves Verification Table

| # | Must-Have Requirement | Status | Empirical Proof / Reason |
|---|------------------------|--------|---------------------------|
| 1 | Auto-checkpoints disabled by default in config and SCPEngine while keeping background checkpoint/replay/live-stream logic intact in the codebase | ❌ FAIL | `ClockConfig.enable_auto_checkpoints` defaults to `False`, bootstrap skips initial `AUTO_SAVE_CHECKPOINT`, and SCPEngine early-returns. However, `test_engine_rewind_determinism.py::test_auto_save_retention_pruning` fails with `AssertionError: assert 0 == 3` because the test does not set `enable_auto_checkpoints = True`. |
| 2 | Live Stream / Replay Scrubber toggle and Checkpoint ("Save State") UI removed from website interface (`ControlHeader.tsx`, `App.tsx`) | ✅ PASS | Save State form, mode toggle button, and ReplayTimeline footer removed from UI. Replaced by non-interactive status pill (`WS LIVE`, `RECONNECT`, `OFFLINE`). Store actions and WebSocket protocols remain intact. Verified via 16/16 tests in `ControlHeader.test.tsx` and `App.test.tsx`. |
| 3 | Zone containers (`ZoneCard.tsx`, `WarehouseMap.tsx` foreignObjects) widened so all elements fit cleanly without clipping/overflow | ✅ PASS | Repacking & Picking station headers use `flex-wrap gap-1.5` and `shrink-0` badges. Detail grids widened (`gap-2`, `min-w-0`). Shipping Buffer metrics cards expanded. All 5 foreignObject containers widened (Zone 1: 280px, Zone 2: 340px, Zone 3: 280px, Zone 4: 340px, Zone 5: 260px). Verified via 12/12 tests in `ZoneCard.test.tsx`. |
| 4 | `WarehouseMap` SVG `viewBox` size computed from the sum of all zone containers + corridors, with full scrolling across the entirety of the viewBox | ✅ PASS | `TOTAL_WIDTH` calculated dynamically: 24 (left) + 280 + 160 + 340 + 160 + 280 + 160 + 340 + 160 + 260 + 24 (right) = 2188px. SVG coordinates `0 0 2188 700` wrapped in `<div data-testid="warehouse-map-scroll-container" className="... overflow-auto ...">`. Pinned HUD overlay rendered above scroll canvas. Verified via 7/7 tests in `WarehouseMap.test.tsx`. |

---

## Detailed Empirical Validation by Requirement

### Requirement 1: Auto-Checkpoints Disabled by Default & Background Logic Intact

#### 1. Configuration & Engine Inspection
- `warehouse_sim/src/config_schema.py`:
  ```python
  enable_auto_checkpoints: bool = Field(
      default=False,
      description="Whether automatic periodic checkpoint snapshots are scheduled and created during simulation",
  )
  ```
- `warehouse_sim/src/simulation/bootstrap.py`:
  ```python
  if config.clock.enable_auto_checkpoints:
      seq = uow.states.next_event_sequence_id(state)
      ev = SimulationEventRecord(
          state_id=state.id,
          sequence_id=seq,
          sim_time=round(config.clock.checkpoint_interval_sim_s, 6),
          priority=90,
          event_type=EventType.AUTO_SAVE_CHECKPOINT.value,
          payload_json=json.dumps({"interval_s": config.clock.checkpoint_interval_sim_s}),
      )
      uow.states.save_event(ev)
  ```
- `warehouse_sim/src/simulation/engine.py`:
  ```python
  def _handle_auto_save_checkpoint(self, event: SimEvent, uow: UnitOfWork) -> None:
      if not self.config.clock.enable_auto_checkpoints:
          return
      ...
  ```

#### 2. Empirical Python Verification Command
```bash
/home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/python3 -c "
from warehouse_sim.src.config_schema import ClockConfig, load_warehouse_config
from warehouse_sim.src.database import DatabaseManager
from warehouse_sim.src.simulation.bootstrap import initialize_state_from_config
from warehouse_sim.src.simulation.engine import SCPEngine, SimEvent
from warehouse_sim.src.simulation.clock import EventType
from warehouse_sim.src.models import CheckpointType

c = ClockConfig()
assert c.enable_auto_checkpoints is False
cfg = load_warehouse_config('warehouse_sim/config/default_warehouse.yaml')
assert cfg.clock.enable_auto_checkpoints is False
print('ClockConfig defaults verified')

db = DatabaseManager('sqlite:///:memory:')
db.create_db_and_tables()
with db.unit_of_work() as uow:
    state = initialize_state_from_config(uow, 'default_warehouse', 'test_state', cfg, 42)
    events = uow.states.get_events(state.id)
    event_types = {e.event_type for e in events}
    assert 'AUTO_SAVE_CHECKPOINT' not in event_types
    genesis = uow.states.get_checkpoint(state.genesis_checkpoint_id)
    assert genesis is not None and genesis.checkpoint_type == CheckpointType.GENESIS
    print('Bootstrap defaults verified')

engine = SCPEngine(state.id, cfg, db)
with db.unit_of_work() as uow:
    ev = SimEvent(sim_time=300.0, priority=90, sequence_id=999, event_type=EventType.AUTO_SAVE_CHECKPOINT)
    engine._handle_auto_save_checkpoint(ev, uow)
    ckpts = uow.states.list_checkpoints(state.id)
    assert len(ckpts) == 1
    print('Engine early-return verified')

    manual_ckpt = engine.create_checkpoint('TEST_MANUAL', CheckpointType.MANUAL, uow)
    assert manual_ckpt is not None
    ckpts2 = uow.states.list_checkpoints(state.id)
    assert len(ckpts2) == 2
    print('Manual checkpoint verified')
"
```
**Output**:
```
ClockConfig defaults verified
Bootstrap defaults verified
Engine early-return verified
Manual checkpoint verified
```

#### 3. Test Failure Regression in `test_engine_rewind_determinism.py`
Running `warehouse_sim/tests/test_engine_rewind_determinism.py`:
```bash
warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_engine_rewind_determinism.py
```
**Output**:
```
=================================== FAILURES ===================================
_______________________ test_auto_save_retention_pruning _______________________
    ...
    # AUTO must be pruned to max_retained_auto_checkpoints (3)
>   assert len(auto_ckpts) == 3
E   assert 0 == 3
E    +  where 0 = len([])

warehouse_sim/tests/test_engine_rewind_determinism.py:121: AssertionError
=========================== short test summary info ============================
FAILED warehouse_sim/tests/test_engine_rewind_determinism.py::test_auto_save_retention_pruning
========================= 1 failed, 5 passed in 11.45s =========================
```
**Root Cause**: `test_auto_save_retention_pruning` in `test_engine_rewind_determinism.py` does not explicitly set `small_config.clock.enable_auto_checkpoints = True`. With the new default `False`, bootstrap does not schedule the initial auto-checkpoint event and SCPEngine does not generate auto-checkpoints during `engine.run_slice(105.0)`, causing `len(auto_ckpts)` to be 0 instead of 3.

---

### Requirement 2: Save State & Replay Scrubber Removed from UI

- In `ControlHeader.tsx`:
  - Removed `BookmarkPlus`, `Film`, `Check`, `SimMode`, `saveState`, `setMode`, `isSavingState`.
  - Removed "Save State" input form and button.
  - Removed interactive mode toggle button.
  - Added non-interactive connection status badge (`data-testid="connection-status-pill"`):
    - `WS LIVE` with emerald pulsing dot when connected.
    - `RECONNECT (#attempt)` when reconnecting.
    - `OFFLINE` when disconnected.
- In `App.tsx`:
  - Removed `<ReplayTimeline />` import and `<footer id="replay-timeline-slot">`.
  - Main viewport allocates full vertical height to the warehouse canvas.
- Preserved background capabilities:
  - `useSimStore.ts`: `saveState`, `setMode`, `rewindToTime`, `scrubToTime` all remain fully wired.
  - `services/api.ts` & `services/websocket.ts`: REST control endpoints and WebSocket message handlers intact.

#### Test Execution Evidence
```bash
npm --prefix warehouse_sim/frontend test src/components/__tests__/ControlHeader.test.tsx src/__tests__/App.test.tsx -- --run
```
**Output**:
```
 Test Files  2 passed (2)
      Tests  16 passed (16)
   Start at  14:47:46
   Duration  2.77s
```

---

### Requirement 3: Zone Containers Widening & Responsive Layout

- `ZoneCard.tsx`:
  - Station card headers in `RepackingZoneView` (lines 363-375) and `PickingZoneView` (lines 610-619) upgraded to `<div className="flex flex-wrap items-center justify-between gap-1.5">` with `shrink-0` on `OperatorBadge` and `StatusPill`.
  - Long statuses like `BLOCKED_BY_RESERVE_CAPACITY` and operator badges wrap cleanly without squishing or truncating text.
  - Order / Pallet detail grids upgraded to `grid-cols-2 gap-2` with `min-w-0` and `truncate`.
  - `ShippingBufferZoneView` (lines 700-755) upgraded with dedicated, spacious metric cards for `Completed Pallets`, `Shipped Cases`, and `On-Time SLA` gauge.
- `WarehouseMap.tsx`:
  - `zone-container-ZONE_1_HIGH_BAY`: width widened from 200 to 280px.
  - `zone-container-ZONE_2_REPACKING`: width widened from 240 to 340px.
  - `zone-container-ZONE_3_SCP_RESERVE`: width widened from 200 to 280px.
  - `zone-container-ZONE_4_PICKING`: width widened from 240 to 340px.
  - `zone-container-ZONE_5_SHIPPING_BUFFER`: width widened from 200 to 260px.
  - Corridors widened to 160px span.

#### Test Execution Evidence
```bash
npm --prefix warehouse_sim/frontend test src/components/__tests__/ZoneCard.test.tsx -- --run
```
**Output**:
```
 Test Files  1 passed (1)
      Tests  12 passed (12)
   Start at  14:47:54
   Duration  1.55s
```

---

### Requirement 4: Dynamic SVG ViewBox & Full ViewBox Scrolling

- `WarehouseMap.tsx`:
  - Layout constants:
    - `paddingX: 24`, `zone1Width: 280`, `corridorAWidth: 160`
    - `zone2Width: 340`, `corridorBWidth: 160`, `zone3Width: 280`
    - `corridorCWidth: 160`, `zone4Width: 340`, `corridorDWidth: 160`
    - `zone5Width: 260`, `paddingRight: 24`, `canvasHeight: 700`
  - Computed width: `TOTAL_WIDTH = 2188px`.
  - Dedicated scroll wrapper:
    ```tsx
    <div
      data-testid="warehouse-map-scroll-container"
      className="w-full h-full overflow-auto pt-10"
    >
      <svg
        viewBox={`0 0 ${TOTAL_WIDTH} ${MAP_LAYOUT.canvasHeight}`}
        width={TOTAL_WIDTH}
        height={MAP_LAYOUT.canvasHeight}
        className="block select-none shrink-0"
        data-testid="warehouse-map-svg"
      >
        ...
      </svg>
    </div>
    ```
  - Pinned HUD overlay:
    ```tsx
    <div
      data-testid="warehouse-status-hud"
      className="absolute top-2 left-4 right-4 flex items-center justify-between pointer-events-none z-10 font-mono text-[11px]"
    >
    ```

#### Test Execution Evidence
```bash
npm --prefix warehouse_sim/frontend test src/components/__tests__/WarehouseMap.test.tsx -- --run
```
**Output**:
```
 Test Files  1 passed (1)
      Tests  7 passed (7)
   Start at  14:48:00
   Duration  1.72s
```

#### Production Build Evidence
```bash
npm --prefix warehouse_sim/frontend run build
```
**Output**:
```
> warehouse-sim-frontend@0.1.0 build
> tsc && vite build

vite v5.4.21 building for production...
✓ 1505 modules transformed.
dist/index.html                   0.56 kB │ gzip:  0.37 kB
dist/assets/index--nk3kENr.css   30.65 kB │ gzip:  6.34 kB
dist/assets/index-C7qyFtyr.js   250.39 kB │ gzip: 67.75 kB
✓ built in 3.09s
```

---

## Full Regression Suite Summary

### Frontend Test Results
```bash
npm --prefix warehouse_sim/frontend test -- --run
```
- **Test Files**: 12 passed (12 total)
- **Tests**: 97 passed (97 total)
- **Duration**: 7.80s

### Backend Test Results
- `warehouse_sim/tests/test_simulation_bootstrap.py`: 4/4 passed
- `warehouse_sim/tests/test_simulation_engine.py`: 8/8 passed
- `warehouse_sim/tests/test_e2e_digital_twin.py`: 5/5 passed
- `warehouse_sim/tests/test_models.py` to `test_backend_schemas.py`: 98/98 passed
- `warehouse_sim/tests/test_recorder.py`, `test_sim_service.py`, etc.: 52/52 passed
- `warehouse_sim/tests/test_api_routes.py` & `test_api_websocket.py`: 16/16 passed
- `warehouse_sim/tests/test_cli.py` (unit/integration): 12/12 passed
- `warehouse_sim/tests/test_engine_rewind_determinism.py`: **1 failed (`test_auto_save_retention_pruning`), 5 passed**

---

## Gap Analysis & Remediation Plan

### Gap 1: Failing Auto-Checkpoint Retention Pruning Unit Test
- **File**: `warehouse_sim/tests/test_engine_rewind_determinism.py` (lines 83-88)
- **Problem**: `test_auto_save_retention_pruning` expects 3 auto checkpoints to be retained after running `engine.run_slice(105.0)`, but does not enable `small_config.clock.enable_auto_checkpoints = True`.
- **Fix**: In `warehouse_sim/tests/test_engine_rewind_determinism.py`, add `small_config.clock.enable_auto_checkpoints = True` in `test_auto_save_retention_pruning`.
- **Plan Created**: `.gsd/phases/5/05-PLAN.md` (`gap_closure: true`).

---

## Conclusion

Phase 5 has successfully implemented all frontend UI layout requirements, container widening, dynamic viewBox calculation, and scrolling. However, because `test_auto_save_retention_pruning` in `test_engine_rewind_determinism.py` regressed following the backend auto-checkpoint default change, the phase status is **FAIL** until Gap Closure Plan 5.5 is executed.
