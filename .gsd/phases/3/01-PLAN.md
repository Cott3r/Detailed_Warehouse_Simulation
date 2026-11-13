---
phase: 3
plan: "01"
wave: 1
depends_on: []
files_modified:
  - warehouse_sim/src/models.py
  - warehouse_sim/src/simulation/clock.py
  - warehouse_sim/src/simulation/bootstrap.py
  - warehouse_sim/tests/test_simulation_clock.py
  - warehouse_sim/tests/test_simulation_bootstrap.py
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "InvalidRewindTargetError domain exception is defined in models.py and inherits from DomainError"
    - "SimEvent orders discrete events strictly by (sim_time, priority, sequence_id) with microsecond-quantized sim_time"
    - "SimulationClock supports dynamic speed scaling from 0.1x to 10,000x with pause/resume state tracking"
    - "StateBootstrapper seeds StorageAreas, LoadingAids, Cubatures, RepackingStations, Items, and PackagingVersions deterministically"
    - "Pallet robot compatibility deterministically samples global_robot_compatibility_rate via PCG64 when PackagingVersion.robot_depalletizable is None and coerces PackagingVersion column to True"
    - "StateBootstrapper initializes HIGH_BAY_RESERVE full pallets and PICKING_RESERVE single-case trays with exact unit counts and creates t=0.0 GENESIS checkpoint"
  artifacts:
    - warehouse_sim/src/simulation/clock.py
    - warehouse_sim/src/simulation/bootstrap.py
    - warehouse_sim/tests/test_simulation_clock.py
    - warehouse_sim/tests/test_simulation_bootstrap.py
  key_links:
    - "StateBootstrapper initializes initial events (SCHEDULER_TICK, AUTO_SAVE_CHECKPOINT, PIO_WAVE_ARRIVAL) as SimulationEventRecord rows"
    - "StateBootstrapper saves GENESIS checkpoint via StateRepository.create_checkpoint"
---

# Plan 3.01: Simulation Clock, Event Ordering & State Bootstrapper

## Objective
Implement the continuous-time discrete-event scheduling foundations in `warehouse_sim/src/simulation/clock.py` and the reusable `StateBootstrapper` in `warehouse_sim/src/simulation/bootstrap.py`. This plan defines the `InvalidRewindTargetError` domain exception, the `EventType` enumeration and `@dataclass(order=True) SimEvent` with microsecond timestamp quantization `round(sim_time, 6)` and monotonic `(sim_time, priority, sequence_id)` total ordering, the thread-safe `SimulationClock` supporting `0.1x` to `10,000x` speed scaling, and the complete warehouse initialization engine `initialize_state_from_config()` that seeds storage areas, loading aids, cubatures, stations, items, packaging versions, initial inventory, initial scheduled events, and the permanent `t = 0.0` `GENESIS` checkpoint.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/REQUIREMENTS.md (REQ-04, REQ-06)
- .gsd/DECISIONS.md (Phase 3 decisions 1 & 2)
- Documentation/01_Domain_Models_and_Persistence.md
- Documentation/04_Simulation_Clock_and_Engine.md
- warehouse_sim/src/models.py
- warehouse_sim/src/config_schema.py
- warehouse_sim/src/database.py

## Tasks

<task type="auto">
  <name>Add InvalidRewindTargetError to models.py and implement EventType, SimEvent, and SimulationClock in clock.py</name>
  <files>
    warehouse_sim/src/models.py
    warehouse_sim/src/simulation/clock.py
    warehouse_sim/tests/test_simulation_clock.py
  </files>
  <action>
    1. In `warehouse_sim/src/models.py`:
       - Define `InvalidRewindTargetError(DomainError)`:
         ```python
         class InvalidRewindTargetError(DomainError):
             """Raised when a rewind target timestamp is invalid (negative, in the future, or before genesis)."""
         ```
       - Export `InvalidRewindTargetError` in `__all__` if used, and ensure it can be imported from `warehouse_sim.src.models`.

    2. In `warehouse_sim/src/simulation/clock.py`:
       - Define `EventType(str, Enum)` with members:
         - `PIO_WAVE_ARRIVAL = "PIO_WAVE_ARRIVAL"`
         - `TPO_ARRIVAL = "TPO_ARRIVAL"`
         - `RPO_LAYER_COMPLETE = "RPO_LAYER_COMPLETE"`
         - `RPO_COMPLETE = "RPO_COMPLETE"`
         - `PIO_CASE_PICKED = "PIO_CASE_PICKED"`
         - `PIO_COMPLETE = "PIO_COMPLETE"`
         - `SCHEDULER_TICK = "SCHEDULER_TICK"`
         - `AUTO_SAVE_CHECKPOINT = "AUTO_SAVE_CHECKPOINT"`
       - Define `@dataclass(order=True) class SimEvent`:
         - Comparison fields (in order):
           - `sim_time: float` (quantized to 6 decimals via `__post_init__`: `self.sim_time = round(self.sim_time, 6)`)
           - `priority: int`
           - `sequence_id: int = field(compare=True)`
         - Non-comparison fields:
           - `event_type: EventType = field(compare=False)`
           - `entity_id: Optional[UUID] = field(default=None, compare=False)`
           - `payload: dict[str, Any] = field(default_factory=dict, compare=False)`
       - Define `SimulationClock`:
         - Attributes: `sim_time: float = 0.0`, `speed_multiplier: float = 1.0`, `status: SimulationRunStatus = SimulationRunStatus.INITIALIZED`, `_last_wall_time: Optional[float] = None`.
         - Validation: validate `0.1 <= speed_multiplier <= 10000.0`.
         - Methods:
           - `set_speed(multiplier: float) -> None`: validates speed in `[0.1, 10000.0]`, updates `self.speed_multiplier`.
           - `start() -> None`: transitions status to `SimulationRunStatus.RUNNING`, captures wall timestamp.
           - `pause() -> None`: transitions status to `SimulationRunStatus.PAUSED`, clears wall timestamp.
           - `resume() -> None`: transitions status to `SimulationRunStatus.RUNNING`, captures wall timestamp.
           - `stop() -> None`: transitions status to `SimulationRunStatus.COMPLETED`.
           - `advance_to(target_sim_time: float) -> None`: sets `self.sim_time = round(target_sim_time, 6)`.
           - `step_delta(delta_sim_seconds: float) -> float`: advances `self.sim_time = round(self.sim_time + delta_sim_seconds, 6)` and returns new `sim_time`.
           - `calculate_wall_batch_budget_ms(max_batch_window_wall_ms: float = 50.0) -> float`: returns wall budget in ms.

    3. In `warehouse_sim/tests/test_simulation_clock.py`:
       - Unit tests verifying:
         - `SimEvent` total ordering: compares events by `sim_time`, then `priority`, then `sequence_id`; verifies non-comparison fields do not affect ordering.
         - `sim_time` microsecond quantization: `SimEvent(sim_time=1.0000004, ...).sim_time == 1.0`.
         - `SimulationClock` lifecycle: `start()`, `pause()`, `resume()`, `stop()`.
         - `set_speed()` boundary validation: rejects `< 0.1` and `> 10000.0` with `ValueError`, accepts `1.0`, `10.0`, `100.0`, `10000.0`.
         - `step_delta()` and `advance_to()` time progression and 6-decimal rounding.
         - `InvalidRewindTargetError` inheritance from `DomainError`.

    AVOID: Unquantized floating-point math on event timestamps because IEEE-754 rounding differences cause priority queue inversion across different execution step sizes.
    USE: `round(sim_time, 6)` on all `SimEvent.sim_time` values.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_clock.py -v
  </verify>
  <done>
    All unit tests in `test_simulation_clock.py` pass; `SimEvent` enforces total ordering on `(sim_time, priority, sequence_id)`; `SimulationClock` validates `0.1x` to `10,000x` speed scaling.
  </done>
</task>

<task type="auto">
  <name>Implement StateBootstrapper and initialize_state_from_config in bootstrap.py with unit tests</name>
  <files>
    warehouse_sim/src/simulation/bootstrap.py
    warehouse_sim/tests/test_simulation_bootstrap.py
  </files>
  <action>
    1. In `warehouse_sim/src/simulation/bootstrap.py`:
       - Create `StateBootstrapper`:
         - Helper method `initialize_state_from_config(uow: UnitOfWork, profile_name: str, state_name: str, config: WarehouseConfig, master_seed: Optional[int] = None) -> SimulationState`:
           a. Profile management: find `SimulationProfile` by `name=profile_name` or create one with `config_yaml` serialization.
           b. Master seed: `seed = master_seed if master_seed is not None else config.master_seed`.
           c. PRNG initialization: create seeded generator `rng = create_seeded_rng(seed)`.
           d. SimulationState creation:
              - `profile_id=profile.id`
              - `state_name=state_name`
              - `sim_time=0.0`
              - `speed_multiplier=config.clock.initial_speed_multiplier`
              - `status=SimulationRunStatus.INITIALIZED`
              - `master_seed=seed`
              - `rng_state_json=export_rng_state(rng)`
              - `next_entity_seq=1`
              - `next_event_seq=1`
              - `hours_of_supply=0.0`
              Save state via `uow.states.save(state)` and flush.
           e. Seed StorageAreas:
              - `HIGH_BAY_RESERVE`: `area_type=StorageAreaType.HIGH_BAY_RESERVE`, `code="HIGH_BAY_RESERVE"`, `name="High Bay Pallet Reserve"`, `max_capacity_units=None`, `current_units_count=0`, `reserved_inbound_count=0`.
              - `PICKING_RESERVE`: `area_type=StorageAreaType.PICKING_RESERVE`, `code="PICKING_RESERVE"`, `name="Picking Reserve Tray Storage"`, `max_capacity_units=config.storage.picking_reserve_max_trays`, `current_units_count=0`, `reserved_inbound_count=0`.
              - `SHIPPING_BUFFER`: `area_type=StorageAreaType.SHIPPING_BUFFER`, `code="SHIPPING_BUFFER"`, `name="Shipping Pallet Buffer"`, `max_capacity_units=None`, `current_units_count=0`, `reserved_inbound_count=0`.
              Generate deterministic IDs using `uow.states.generate_deterministic_id(state, "AREA")`.
           f. Seed LoadingAids:
              - Pallet loading aid from `config.loading_aids.pallet` (e.g. `PALLET-EURO`, `type=PALLET`, dimensions and weight).
              - Tray loading aid from `config.loading_aids.tray` (e.g. `TRAY-STD`, `type=TRAY`, dimensions and weight).
              Generate deterministic IDs with prefix `"LA"`.
           g. Seed LoadingUnitCubatures:
              - Pallet cubature from `config.cubatures.pallet` (linked to pallet loading aid).
              - Tray cubature from `config.cubatures.tray` (linked to tray loading aid).
              Generate deterministic IDs with prefix `"CUB"`.
           h. Seed RepackingStations:
              - Repacking robots: `config.stations.repacking_robot.count` stations, `station_code=f"RS-ROBOT-{i+1:02d}"`, `operator_type=OperatorType.ROBOT`, `station_type=StationType.REPACKING`, `processing_time_per_unit_s=config.stations.repacking_robot.time_per_layer_s`.
              - Repacking workers: `config.stations.repacking_worker.count` stations, `station_code=f"RS-WORKER-{i+1:02d}"`, `operator_type=OperatorType.WORKER`, `station_type=StationType.REPACKING`, `processing_time_per_unit_s=config.stations.repacking_worker.time_per_layer_s`.
              - Picking robots: `config.stations.picking_robot.count` stations, `station_code=f"PS-ROBOT-{i+1:02d}"`, `operator_type=OperatorType.ROBOT`, `station_type=StationType.PICKING`, `processing_time_per_unit_s=config.stations.picking_robot.time_per_case_s`.
              All stations set `is_busy=False`, `available_at_sim_time=0.0`. Deterministic IDs with prefix `"STA"`.
           i. Seed Items & PackagingVersions:
              - Sort `config.items` canonically by `item_number ASC`.
              - For each item config:
                - Sort packaging versions canonically by `version_code ASC`.
                - For each version config:
                  - Pallet robot compatibility rule (Phase 3 Decision 2):
                    if `version_cfg.robot_depalletizable is None`:
                      coerced to `True` on the `PackagingVersion` model (`robot_depalletizable=True`).
                    else:
                      set `robot_depalletizable=version_cfg.robot_depalletizable`.
                  - Save `PackagingVersion` with prefix `"PKV"`.
                - Save `Item` with `default_pkv_id` linked to the version matching `item_cfg.default_pkv_code`, prefix `"ITM"`.
           j. Seed Initial Inventory:
              - HIGH_BAY_RESERVE:
                For each item (in canonical `item_number ASC` order):
                  default_pkv = item's default packaging version
                  For `p = 0` to `item_cfg.initial_high_bay_pallets - 1`:
                    - Pallet robot compatibility (Phase 3 Decision 2):
                      if `item_cfg.packaging_versions[0].robot_depalletizable is False`:
                        is_robot_compatible = False
                      elif `item_cfg.packaging_versions[0].robot_depalletizable is True`:
                        is_robot_compatible = True
                      else:
                        is_robot_compatible = bool(rng.random() < config.stations.global_robot_compatibility_rate)
                    - Generate deterministic ID and barcode `PAL-{seq:06d}` with prefix `"PAL"`.
                    - Create `LoadingUnit(loading_aid_id=pallet_aid.id, cubature_id=pallet_cubature.id, current_area_type=StorageAreaType.HIGH_BAY_RESERVE, barcode=barcode, is_robot_compatible=is_robot_compatible)`.
                    - Create `LoadingUnitItem(loading_unit_id=lu.id, item_id=item.id, packaging_version_id=default_pkv.id, case_quantity=default_pkv.cases_per_pallet)`.
              - PICKING_RESERVE:
                For each item (in canonical `item_number ASC` order):
                  default_pkv = item's default packaging version
                  For `c = 0` to `item_cfg.initial_picking_reserve_cases - 1`:
                    - Generate deterministic ID and barcode `TRY-{seq:06d}` with prefix `"TRY"`.
                    - Create `LoadingUnit(loading_aid_id=tray_aid.id, cubature_id=tray_cubature.id, current_area_type=StorageAreaType.PICKING_RESERVE, barcode=barcode, is_robot_compatible=True)`.
                    - Create `LoadingUnitItem(loading_unit_id=lu.id, item_id=item.id, packaging_version_id=default_pkv.id, case_quantity=1)`.
           k. Update `StorageArea.current_units_count`:
              - `high_bay_area.current_units_count = total_initial_pallets`.
              - `picking_reserve_area.current_units_count = total_initial_trays`.
              - `picking_reserve_area.reserved_inbound_count = 0`.
           l. Initial Scheduled Events persisted in `SimulationEventRecord`:
              - `SCHEDULER_TICK`: `sim_time=round(config.clock.scheduler_tick_interval_sim_s, 6)`, `priority=50`.
              - `AUTO_SAVE_CHECKPOINT`: `sim_time=round(config.clock.checkpoint_interval_sim_s, 6)`, `priority=90`.
              - If `config.pio_generator.custom_options.get("auto_generate_pios", True)`:
                `PIO_WAVE_ARRIVAL`: `sim_time=0.0`, `priority=10`.
              Each event record saved using `uow.states.save_event()` with monotonic `sequence_id = uow.states.next_event_sequence_id(state)`.
           m. Update state RNG & initial Hours of Supply:
              - `state.rng_state_json = export_rng_state(rng)`
              - Compute initial Hours of Supply: `state.hours_of_supply = picking_reserve_trays / max(1.0, hourly_demand)`
              - Flush session.
           n. Create `t = 0.0` `GENESIS` Checkpoint:
              - `uow.states.create_checkpoint(state.id, "GENESIS", CheckpointType.GENESIS)`.
           o. Return initialized `SimulationState`.

    2. In `warehouse_sim/tests/test_simulation_bootstrap.py`:
       - Unit tests for:
         - Bootstrapping `default_warehouse.yaml`:
           - Correct counts for storage areas (3), loading aids (2), cubatures (2), stations (2 robots + 1 worker + 2 picking = 5), items (8).
           - High Bay initial pallets: sum = 40 (5 per SKU x 8 SKUs).
           - Picking Reserve initial trays: sum = 140 (validated <= 500 capacity).
           - `StorageArea.current_units_count` matches seeded quantities.
           - `PackagingVersion.robot_depalletizable` coercion for SKU-3001 (`null` in YAML -> `True` on entity).
           - High Bay pallet `is_robot_compatible` sampling: SKU-3002 (`false` in YAML) has `is_robot_compatible=False` on 100% of pallets; SKU-3001 has stochastic assignment matching seed.
           - Initial events in `SimulationEventRecord`: `SCHEDULER_TICK`, `AUTO_SAVE_CHECKPOINT`, `PIO_WAVE_ARRIVAL`.
           - `GENESIS` checkpoint exists at `sim_time = 0.0`, `checkpoint_type = CheckpointType.GENESIS`, and `state.genesis_checkpoint_id` is set.
         - Determinism test: bootstrapping twice with identical seed produces identical entity counts, barcodes, sequence numbers, and identical `compute_state_digest(state.id)`.
         - Bootstrapping `high_throughput_warehouse.yaml`:
           - Correct counts for stations (8 robots + 3 workers + 10 picking = 21) and items (18).

    AVOID: Persisting `PackagingVersion.robot_depalletizable = False` when YAML has `null`, because that prevents robot depalletization entirely rather than allowing the per-pallet sampling decision.
    USE: Deterministic canonical ordering (`item_number ASC`, `version_code ASC`) so PRNG draws for pallets remain 100% reproducible across machines and databases.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_bootstrap.py -v
  </verify>
  <done>
    All unit tests in `test_simulation_bootstrap.py` pass; both `default_warehouse.yaml` and `high_throughput_warehouse.yaml` bootstrap with exact unit counts and matching deterministic state digests.
  </done>
</task>

## Verification
After all tasks complete, verify:
- [ ] `warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_simulation_clock.py warehouse_sim/tests/test_simulation_bootstrap.py -v` passes with 0 failures
- [ ] `InvalidRewindTargetError` is exported and raises as expected
- [ ] `GENESIS` checkpoint is created at `sim_time = 0.0` with matching state digest

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in existing test suite (`pytest warehouse_sim/tests/`)
