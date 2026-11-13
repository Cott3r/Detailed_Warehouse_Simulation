---
phase: 4
plan: "01"
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/src/services/__init__.py
  - warehouse_sim/src/services/sim_service.py
  - warehouse_sim/tests/test_sim_service.py
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "StateSummaryDTO, CheckpointSummaryDTO, PickingReserveTelemetry, StationGroupTelemetry, OrderCountsTelemetry, and WarehouseMetricsSnapshot are Pydantic v2 BaseModels"
    - "Custom domain and service exceptions StateNotFoundError, CheckpointNotFoundError, SimulationStateConflictError, and ProfileNotFoundError are defined and inherit from DomainError"
    - "SimulationManager resolves default warehouse_sim/data/warehouse_sim.db cleanly regardless of CWD, and handles both filesystem paths, sqlite:/// URLs, and :memory:"
    - "SimulationManager.start() spawns a daemon background thread acquiring threading.RLock per run_slice batch, updating an immutable cached WarehouseMetricsSnapshot, and sleeping remaining wall-clock budget outside the lock"
    - "SimulationManager.get_metrics() returns cached snapshot in O(1) time without acquiring DB locks or waiting for the background thread"
    - "SimulationManager.step() synchronously advances sim_time and raises SimulationStateConflictError if background loop is RUNNING"
    - "Calling rewind_to_time(), revert_to_checkpoint(), or restart_state() while RUNNING automatically pauses the background loop before restoring state"
    - "sla_on_time_pct is 100.0 when 0 PIOs completed, and computed from actual_finish_time <= latest_finish_time otherwise"
    - "sim_time_formatted outputs HH:MM:SS (<24h) and Xd HH:MM:SS (>=24h)"
  artifacts:
    - warehouse_sim/src/services/__init__.py
    - warehouse_sim/src/services/sim_service.py
    - warehouse_sim/tests/test_sim_service.py
  key_links:
    - "SimulationManager wraps SCPEngine, StateBootstrapper, UnitOfWork, and PickingOrderGenerator"
    - "SimulationManager syncs clock.speed_multiplier, state.status, state.speed_multiplier, and state.state_digest on lifecycle and step calls"
---

# Plan 4.01: Service Layer Facade (`SimulationManager`) and Unit/Concurrency Tests

## Objective
Implement the decoupled application service layer facade in `warehouse_sim/src/services/sim_service.py` (`SimulationManager`) along with its Pydantic v2 DTOs, service exceptions, background daemon execution thread, fine-grained `threading.RLock` concurrency control, lock-free $O(1)$ telemetry caching, and determinism state syncing. Validate all 16 public methods, exception translations, concurrency lifecycles, and telemetry calculations with a comprehensive test suite in `warehouse_sim/tests/test_sim_service.py`.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/DECISIONS.md (ADR-06 and Phase 4 Decisions)
- .gsd/phases/4/RESEARCH.md
- Documentation/05_Service_Layer_and_CLI.md
- warehouse_sim/src/models.py
- warehouse_sim/src/config_schema.py
- warehouse_sim/src/database.py
- warehouse_sim/src/simulation/clock.py
- warehouse_sim/src/simulation/bootstrap.py
- warehouse_sim/src/simulation/scheduler.py
- warehouse_sim/src/simulation/engine.py
- warehouse_sim/src/generators/pio_generator.py

## Tasks

<task type="auto">
  <name>Implement Pydantic DTOs, domain exceptions, and SimulationManager in sim_service.py</name>
  <files>
    warehouse_sim/src/services/__init__.py
    warehouse_sim/src/services/sim_service.py
  </files>
  <action>
    1. Create `warehouse_sim/src/services/__init__.py` and `warehouse_sim/src/services/sim_service.py`.
    2. Define domain and service exceptions inheriting from `DomainError` in `sim_service.py`:
       - `StateNotFoundError(DomainError)`: Raised when requested `state_id` does not exist or no active state is loaded.
       - `CheckpointNotFoundError(DomainError)`: Raised when `checkpoint_id` does not exist or does not belong to the active state.
       - `SimulationStateConflictError(DomainError)`: Raised when `step()` is called while the background loop is `RUNNING` ("Cannot manually step while continuous loop is RUNNING; call pause() first."), or conflicting lifecycle states occur.
       - `ProfileNotFoundError(DomainError)`: Raised when `create_state` is called with an unknown `profile_name`.
       - Re-export `DomainError` and `InvalidRewindTargetError` from `warehouse_sim.src.models`.
    3. Define Pydantic v2 DTOs in `sim_service.py` (matching `Documentation/05_Service_Layer_and_CLI.md:55-121`):
       - `StateSummaryDTO`: `state_id: UUID`, `profile_name: str`, `state_name: str`, `sim_time: float`, `speed_multiplier: float`, `status: SimulationRunStatus`, `hours_of_supply: float`, `master_seed: int`, `state_digest: str`, `created_at: datetime`, `updated_at: datetime`.
       - `CheckpointSummaryDTO`: `checkpoint_id: UUID`, `active_state_id: UUID`, `snapshot_state_id: UUID`, `checkpoint_name: str`, `checkpoint_type: CheckpointType`, `sim_time: float`, `event_seq_at_snapshot: int`, `state_digest: str`, `created_at: datetime`.
       - `PickingReserveTelemetry`: `current_trays: int`, `inbound_reserved_trays: int`, `max_trays: int`, `utilization_pct: float`, `hours_of_supply: float`, `distinct_skus_in_reserve: int`.
       - `StationGroupTelemetry`: `total_stations: int`, `busy_stations: int`, `idle_stations: int`, `utilization_pct: float`.
       - `OrderCountsTelemetry`: `planned: int`, `released: int`, `waiting_for_transport: int`, `in_progress: int`, `completed: int`, `blocked: int`.
       - `WarehouseMetricsSnapshot`: `state_id: UUID`, `profile_name: str`, `state_name: str`, `sim_time_s: float`, `sim_time_formatted: str`, `speed_multiplier: float`, `run_status: SimulationRunStatus`, `state_digest: str`, `high_bay_pallets_count: int`, `picking_reserve: PickingReserveTelemetry`, `shipping_buffer_pallets_count: int`, `repacking_robot_stations: StationGroupTelemetry`, `repacking_worker_stations: StationGroupTelemetry`, `picking_robot_stations: StationGroupTelemetry`, `rpo_counts: OrderCountsTelemetry`, `pio_counts: OrderCountsTelemetry`, `tpo_counts: OrderCountsTelemetry`, `sla_on_time_pct: float`.
    4. Implement helper formatting and calculations:
       - `format_sim_time(sim_time_s: float) -> str`: If `int(sim_time_s) < 86400`, format as `HH:MM:SS` (e.g. `01:30:00`). If `>= 86400`, format as `Xd HH:MM:SS` where `X = int(sim_time_s // 86400)` and `HH:MM:SS` from `int(sim_time_s % 86400)` (e.g. `1d 02:30:00`).
       - `normalize_db_url(db_url: str | Path | None) -> str`: Resolve default `warehouse_sim/data/warehouse_sim.db` cleanly regardless of current working directory:
         - If `db_url` is `None` or empty, resolve default path relative to package root (`Path(__file__).resolve().parent.parent.parent / "warehouse_sim" / "data" / "warehouse_sim.db"` or `Path(__file__).resolve().parent.parent / "data" / "warehouse_sim.db"`).
         - If `db_url == ":memory:"` or `db_url == "sqlite:///:memory:"`, return `"sqlite:///:memory:"`.
         - If `db_url.startswith("sqlite:///")`, preserve URL structure (resolve relative filesystem path after `sqlite:///` if relative).
         - If passed a filesystem path (e.g. `"my_data.db"` or `Path(...)`), convert to absolute path and format as `f"sqlite:///{Path(p).resolve()}"`.
    5. Implement `SimulationManager` class:
       - `__init__(self, db_url: str | Path | None = None) -> None`:
         - Normalizes `db_url` and initializes `self.db = DatabaseManager(self.db_url)`.
         - Calls `self.db.create_db_and_tables()`.
         - Concurrency primitives: `self._lock = threading.RLock()`, `self._bg_thread: Optional[threading.Thread] = None`, `self._stop_event = threading.Event()`.
         - State tracking: `self._active_state_id: Optional[UUID] = None`, `self._active_profile_name: Optional[str] = None`, `self._config: Optional[WarehouseConfig] = None`, `self._engine: Optional[SCPEngine] = None`, `self._cached_metrics: Optional[WarehouseMetricsSnapshot] = None`.
       - Private snapshot builder `_build_metrics_snapshot_in_uow(self, uow: UnitOfWork, state: SimulationState, config: WarehouseConfig, clock_status: Optional[SimulationRunStatus] = None, speed_mult: Optional[float] = None) -> WarehouseMetricsSnapshot`:
         - Reads `high_bay_pallets_count` from `HIGH_BAY_RESERVE` `StorageArea.current_units_count`.
         - Reads `shipping_buffer_pallets_count` from `SHIPPING_BUFFER` `StorageArea.current_units_count`.
         - Reads `picking_reserve`: `current_units_count`, `reserved_inbound_count`, `max_capacity_units` (fallback `config.storage.picking_reserve_max_trays`), `utilization_pct = round(100.0 * current / max, 2)` if `max > 0` else `0.0`, `hours_of_supply = round(state.hours_of_supply, 2)`.
         - `distinct_skus_in_reserve`: SQL aggregate `SELECT COUNT(DISTINCT LoadingUnitItem.item_id) FROM LoadingUnitItem JOIN LoadingUnit ON LoadingUnitItem.loading_unit_id == LoadingUnit.id WHERE LoadingUnit.state_id == state.id AND LoadingUnit.current_area_type == StorageAreaType.PICKING_RESERVE AND LoadingUnit.in_transit_tpo_id.is_(None)`.
         - Station groups: For each `(REPACKING, ROBOT)`, `(REPACKING, WORKER)`, `(PICKING, ROBOT)` query `RepackingStation` rows where `station_type` and `operator_type` match; count `total`, `busy = sum(s.is_busy)`, `idle = total - busy`, `utilization_pct = round(100.0 * busy / total, 2)` if `total > 0` else `0.0`.
         - Order counts: For `RepackingOrder`, `PickingOrder`, `TransportOrder` query counts grouped by status for `PLANNED`, `RELEASED`, `WAITING_FOR_TRANSPORT`, `IN_PROGRESS`, `COMPLETED`, `BLOCKED`.
         - `sla_on_time_pct`: Count completed PIOs (`completed = pio_counts.completed`). If `completed == 0`, return `100.0`. Else count PIOs with `status == OrderStatus.COMPLETED` and `actual_finish_time is not None` and `actual_finish_time <= latest_finish_time`. Return `round(100.0 * on_time / completed, 2)`.
         - `state_digest`: Compute `uow.states.compute_state_digest(state.id)`. Sync `state.state_digest = computed_digest`.
       - Implement 16 public methods:
         1. `load_config(self, yaml_path: str | Path) -> WarehouseConfig`: Loads YAML, persists `SimulationProfile` in `uow.profiles`, caches config, returns `WarehouseConfig`.
         2. `create_state(self, profile_name: str, state_name: str) -> StateSummaryDTO`: Acquires lock; verifies profile exists (raises `ProfileNotFoundError`), calls `StateBootstrapper.initialize_state_from_config(uow, profile_name, state_name, config)`, constructs `SCPEngine`, syncs state/clock, builds and sets `self._cached_metrics`, returns `StateSummaryDTO`.
         3. `save_state(self, checkpoint_name: Optional[str] = None) -> CheckpointSummaryDTO`: Acquires lock; ensures active state loaded; pauses/syncs if running; creates manual checkpoint with name `checkpoint_name or f"MANUAL-{int(engine.clock.sim_time)}"`; returns `CheckpointSummaryDTO`.
         4. `resume_state(self, state_id: UUID) -> StateSummaryDTO`: Acquires lock; loads `SimulationState` (raises `StateNotFoundError` if missing); loads profile config; initializes `SCPEngine`; syncs `engine.clock.set_speed(state.speed_multiplier)`; builds and sets `self._cached_metrics`; returns `StateSummaryDTO`.
         5. `list_states(self, profile_name: Optional[str] = None) -> list[StateSummaryDTO]`: Acquires lock; queries states; returns list of `StateSummaryDTO`.
         6. `list_checkpoints(self, state_id: Optional[UUID] = None) -> list[CheckpointSummaryDTO]`: Acquires lock; verifies state exists; returns list of `CheckpointSummaryDTO`.
         7. `revert_to_checkpoint(self, checkpoint_id: UUID, prune_future_checkpoints: bool = True) -> WarehouseMetricsSnapshot`: If running, auto-pauses; acquires lock; validates checkpoint exists and belongs to active state (raises `CheckpointNotFoundError`); calls `engine.revert_to_checkpoint(checkpoint_id, prune_future_checkpoints)`; syncs clock speed from restored state; updates `self._cached_metrics`; returns snapshot.
         8. `rewind_to_time(self, target_sim_time: float, prune_future_checkpoints: bool = True) -> WarehouseMetricsSnapshot`: If running, auto-pauses; acquires lock; calls `engine.rewind_to_time(target_sim_time, prune_future_checkpoints)`; syncs clock speed; updates `self._cached_metrics`; returns snapshot.
         9. `restart_state(self, state_id: Optional[UUID] = None) -> WarehouseMetricsSnapshot`: If running, auto-pauses; acquires lock; calls `engine.restart_from_genesis()`; syncs clock speed; updates `self._cached_metrics`; returns snapshot.
         10. `set_speed(self, multiplier: float) -> StateSummaryDTO`: Acquires lock; validates `0.1 <= multiplier <= 10000.0` (raises `ValueError` otherwise); updates `engine.clock.set_speed(multiplier)`; persists `state.speed_multiplier = multiplier` in DB; updates `self._cached_metrics`; returns `StateSummaryDTO`.
         11. `start(self) -> StateSummaryDTO`: Acquires lock; if already running (`self._bg_thread is not None and self._bg_thread.is_alive()`), returns current `StateSummaryDTO` (idempotent); sets `engine.clock.start()`; sets `state.status = SimulationRunStatus.RUNNING`; clears `self._stop_event`; starts daemon thread `_run_loop()`; returns `StateSummaryDTO`.
         12. `pause(self) -> StateSummaryDTO`: Acquires lock; sets `self._stop_event.set()`; if `self._bg_thread`, joins with timeout 2.0s; sets `engine.clock.pause()`; updates `state.status = SimulationRunStatus.PAUSED` in DB; refreshes `self._cached_metrics`; returns `StateSummaryDTO`.
         13. `resume(self) -> StateSummaryDTO`: Acquires lock; ensures active state; calls `self.start()`.
         14. `step(self, delta_sim_seconds: float) -> WarehouseMetricsSnapshot`: If `self._bg_thread is not None and self._bg_thread.is_alive()`, raises `SimulationStateConflictError("Cannot manually step while continuous loop is RUNNING; call pause() first.")`; acquires lock; computes `target_sim_time = engine.clock.sim_time + delta_sim_seconds`; executes `engine.run_slice(target_sim_time)`; syncs state in DB; refreshes and returns `_cached_metrics`.
         15. `trigger_pio_batch(self, count: Optional[int] = None) -> list[PickingOrder]`: Acquires lock; ensures active state; syncs `state.sim_time = engine.clock.sim_time`; invokes `PickingOrderGenerator(self._config.pio_generator).generate_and_persist(uow, self._active_state_id, self._config, batch_size=count)`; refreshes `engine.rng` and `engine.generator` from `state.rng_state_json`; refreshes `_cached_metrics`; returns generated `list[PickingOrder]`.
         16. `get_metrics(self, state_id: Optional[UUID] = None) -> WarehouseMetricsSnapshot`:
             - If `state_id is None` or `state_id == self._active_state_id`: if `self._cached_metrics is None`, raise `StateNotFoundError("No active state initialized.")`; return `self._cached_metrics` directly in $O(1)$ without locking or DB queries.
             - Else: open read-only `uow`, check state exists (raise `StateNotFoundError` if missing), build and return fresh `WarehouseMetricsSnapshot`.
       - Background thread `_run_loop(self)`:
         - Runs in daemon thread until `self._stop_event.is_set()`.
         - Each loop iteration:
           - Record `wall_start = time.perf_counter()`.
           - With `self._lock`:
             - If `self._stop_event.is_set()` or engine is None: break.
             - Calculate virtual advance delta based on `engine.clock.speed_multiplier` and wall slice (e.g. 0.05s * speed_multiplier).
             - Run `engine.run_slice(engine.clock.sim_time + sim_delta)`.
             - Sync `state.status = SimulationRunStatus.RUNNING`, `state.speed_multiplier = engine.clock.speed_multiplier`.
             - Rebuild and atomically assign `self._cached_metrics = snapshot`.
           - Outside lock:
             - Sleep remaining wall budget (`time.sleep(max(0.005, 0.05 - (time.perf_counter() - wall_start)))`).
    6. Re-export public classes in `warehouse_sim/src/services/__init__.py`:
       `SimulationManager`, `StateSummaryDTO`, `CheckpointSummaryDTO`, `PickingReserveTelemetry`, `StationGroupTelemetry`, `OrderCountsTelemetry`, `WarehouseMetricsSnapshot`, `StateNotFoundError`, `CheckpointNotFoundError`, `SimulationStateConflictError`, `ProfileNotFoundError`.
    
    AVOID: Holding `self._lock` during `time.sleep()` in `_run_loop()`. That would freeze all CLI interactions and metric requests.
    USE: Fine-grained locking around `run_slice()` and snapshot cache replacement, sleeping outside the lock.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from warehouse_sim.src.services.sim_service import SimulationManager, WarehouseMetricsSnapshot, StateSummaryDTO, StateNotFoundError; print('SimService imports successful')"
  </verify>
  <done>
    All DTOs, custom exceptions, and SimulationManager methods are implemented and importable without syntax or attribute errors.
  </done>
</task>

<task type="auto">
  <name>Implement comprehensive unit and concurrency test suite in test_sim_service.py</name>
  <files>
    warehouse_sim/tests/test_sim_service.py
  </files>
  <action>
    1. Create `warehouse_sim/tests/test_sim_service.py`.
    2. Write tests covering:
       - **DB Path / URL Normalization:** Verify `SimulationManager` correctly resolves filesystem paths, `sqlite:///` absolute and relative URLs, `:memory:`, and default `warehouse_sim/data/warehouse_sim.db`.
       - **All 16 Public Methods:**
         - `load_config()` loads YAML, persists profile, returns `WarehouseConfig`.
         - `create_state()` initializes state, seeds inventory, records GENESIS checkpoint, returns valid `StateSummaryDTO`.
         - `save_state()` creates MANUAL checkpoint, returns valid `CheckpointSummaryDTO`.
         - `resume_state()` re-attaches engine, restores PRNG, returns `StateSummaryDTO`.
         - `list_states()` lists created states, supports filtering by profile name.
         - `list_checkpoints()` lists GENESIS and MANUAL checkpoints.
         - `revert_to_checkpoint()` rolls state back, updates metrics snapshot.
         - `rewind_to_time()` rewinds simulation time to target, fast-forwards deterministically.
         - `restart_state()` resets active state back to `t = 0.0` GENESIS.
         - `set_speed()` sets speed multiplier from `0.1x` to `10000.0x`.
         - `step()` advances simulation time by `delta_sim_seconds`, returns `WarehouseMetricsSnapshot`.
         - `trigger_pio_batch()` immediately generates batch of PIOs, advances PRNG state, returns `list[PickingOrder]`.
         - `get_metrics()` returns complete `WarehouseMetricsSnapshot`.
       - **DTO JSON Round-Trip Serializability:**
         - Assert `.model_dump_json()` on `StateSummaryDTO`, `CheckpointSummaryDTO`, and `WarehouseMetricsSnapshot` serializes cleanly to valid JSON and deserializes back identically.
       - **Exception Handling & Mapping:**
         - `StateNotFoundError` on invalid `state_id` in `resume_state`, `list_checkpoints`, `get_metrics`.
         - `CheckpointNotFoundError` on non-existent checkpoint ID in `revert_to_checkpoint`.
         - `SimulationStateConflictError` when `step()` is called while the background thread is running.
         - `InvalidRewindTargetError` on negative target time or target time > current time.
         - `ValueError` when passing speed `<= 0` or `> 10000.0`.
       - **Telemetry & Formula Verification:**
         - `sla_on_time_pct == 100.0` when 0 PIOs are completed; correct percentage when on-time vs late orders exist.
         - `sim_time_formatted` formats `<24h` as `HH:MM:SS` and `>=24h` as `Xd HH:MM:SS`.
         - `distinct_skus_in_reserve` accurately reflects distinct SKU count in `PICKING_RESERVE`.
         - Station group utilizations and order status counts are accurate.
       - **Concurrency & Background Loop Lifecycle:**
         - `start()` is idempotent when already running.
         - Background thread advances `engine.clock.sim_time` continuously.
         - `get_metrics()` executes non-blocking in $O(1)$ while background thread runs.
         - Dynamic `set_speed()` changes rate while running.
         - `pause()` cleanly halts loop, joins thread, updates state status to `PAUSED`.
         - `resume()` restarts background loop.
         - Calling `rewind_to_time()`, `revert_to_checkpoint()`, or `restart_state()` while `RUNNING` automatically pauses the thread before restoring state.
    
    AVOID: Leaving background threads running across tests.
    USE: `pytest` fixtures with `try...finally: manager.pause()` to ensure clean thread termination and temporary DB cleanup.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_sim_service.py -v
  </verify>
  <done>
    All unit and concurrency tests in test_sim_service.py pass with 100% green status.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `SimulationManager` provides all 16 public methods specified in Doc 05 with pure Pydantic v2 return models or `list[PickingOrder]`
- [ ] Concurrency control uses `threading.RLock`, background daemon loop sleeps outside the lock, and active `get_metrics()` is $O(1)$ lock-free
- [ ] Calling `step()` while running raises `SimulationStateConflictError`
- [ ] Calling `rewind_to_time()`, `revert_to_checkpoint()`, or `restart_state()` while running auto-pauses cleanly
- [ ] `sla_on_time_pct` is 100.0 when 0 completed PIOs, and computed from `actual_finish_time <= latest_finish_time` otherwise
- [ ] `sim_time_formatted` handles `<24h` and `>=24h` properly
- [ ] `pytest warehouse_sim/tests/test_sim_service.py` passes without errors

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in existing Phase 1-3 tests
