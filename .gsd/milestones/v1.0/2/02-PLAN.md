---
phase: 2
plan: "02"
wave: 2
depends_on:
  - "01"
files_modified:
  - warehouse_sim/src/generators/pio_generator.py
  - warehouse_sim/tests/test_pio_generator.py
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "ABCVelocityWeightedStrategy biases SKU selection towards high-velocity A items according to configured weights"
    - "PickingOrderGenerator computes accurate schedule timestamps (planned_start_time, estimated_duration, planned_finish_time, latest_finish_time)"
    - "Orders exceeding outbound cubature limits are capped or split across companion PIOs without exceeding max_load_volume_m3 or max_weight_kg"
    - "PickingOrderGenerator.generate_and_persist() integrates with UnitOfWork to generate deterministic entity IDs, persist orders and lines, and update SimulationState.rng_state_json"
    - "PRNG export and restore allows reproducing exact identical future picking orders and lines across repeated runs with seed 42"
  artifacts:
    - warehouse_sim/src/generators/pio_generator.py
    - warehouse_sim/tests/test_pio_generator.py
  key_links:
    - "PickingOrderGenerator uses UnitOfWork and StateRepository to query inventory and persist PickingOrder/PickingOrderLine entities"
    - "SimulationState.rng_state_json is updated on order generation to guarantee persistence of generator PRNG state"
---

# Plan 2.02: PickingOrderGenerator Coordinator, Cubature Capping/Splitting & Persistence

## Objective
Implement `ABCVelocityWeightedStrategy`, cubature volume/weight capping and splitting, schedule calculation formulas, and the `PickingOrderGenerator` coordinator in `warehouse_sim/src/generators/pio_generator.py`. Wire `PickingOrderGenerator` to `UnitOfWork` and `StateRepository` for database-backed generation, deterministic entity UUID assignment, `SimulationState.rng_state_json` state synchronization, and comprehensive integration testing in `warehouse_sim/tests/test_pio_generator.py`.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/REQUIREMENTS.md (REQ-04, REQ-05)
- Documentation/03_Picking_Order_Generator.md
- warehouse_sim/src/config_schema.py
- warehouse_sim/src/models.py
- warehouse_sim/src/database.py
- warehouse_sim/src/generators/pio_generator.py

## Tasks

<task type="auto">
  <name>Implement ABCVelocityWeightedStrategy and Cubature Capping/Splitting</name>
  <files>
    warehouse_sim/src/generators/pio_generator.py
  </files>
  <action>
    1. In `warehouse_sim/src/generators/pio_generator.py`, implement `ABCVelocityWeightedStrategy(BasePIOGenerationStrategy)`:
       - Registered under `"abc_velocity_weighted"`.
       - Reads weights from `config.custom_options.get("abc_weights", {"A": 0.70, "B": 0.20, "C": 0.10})`.
       - Reads optional `config.custom_options.get("seasonal_multiplier", 1.0)`.
       - Weights available items by their `abc_class`. If an ABC class has no available items, normalize weights across available classes.
       - Samples $K$ distinct SKUs without replacement using normalized item probabilities.
       - Applies canonical sorting, PKV lookup, case sampling, and pack-pattern sorting.
    2. Implement cubature validation, capping, and companion pallet splitting:
       - For each generated order, compute cumulative load volume $\sum \text{cases} \times \text{case\_volume\_m3}$ and cumulative load weight $\sum \text{cases} \times \text{weight\_kg\_per\_case}$.
       - Support `overflow_mode = config.custom_options.get("cubature_overflow_mode", "split")` (`"split"` or `"cap"`):
         - In `"cap"` mode: if adding a line's cases exceeds `max_load_volume_m3` or `max_weight_kg`, cap `cases_required` to the maximum whole number of cases that fit within both limits. If 0 fit, omit line.
         - In `"split"` mode: if an order exceeds capacity, partition items across multiple outbound pallet `PickingOrder`s, ensuring every pallet respects `max_load_volume_m3` and `max_weight_kg` and has lines pack-pattern sorted.
    3. Implement schedule timestamp formulas on each `PickingOrder`:
       - `planned_start_time = round(context.current_sim_time + config.planned_start_lead_time_s, 6)`
       - `estimated_duration = round(total_cases * context.fastest_picking_case_time_s + context.picking_reserve_to_station_transit_s, 6)`
       - `planned_finish_time = round(planned_start_time + estimated_duration, 6)`
       - `latest_finish_time = round(planned_finish_time + config.staging_slack_time_s, 6)`
       - `status = OrderStatus.PLANNED`
    
    AVOID: Exceeding pallet volume/weight without capping or splitting.
    USE: Exact formulas from Documentation/03 Section 3 with strict floating-point tolerance checks (`1e-6`).
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from warehouse_sim.src.generators.pio_generator import PIOStrategyRegistry; strat_cls = PIOStrategyRegistry.get('abc_velocity_weighted'); print(strat_cls.__name__)"
  </verify>
  <done>
    `ABCVelocityWeightedStrategy` is registered and functional; cubature capping/splitting and schedule formulas calculate correctly.
  </done>
</task>

<task type="auto">
  <name>Implement PickingOrderGenerator Coordinator with Database Persistence</name>
  <files>
    warehouse_sim/src/generators/pio_generator.py
  </files>
  <action>
    1. Implement `PickingOrderGenerator` class in `warehouse_sim/src/generators/pio_generator.py`:
       - `__init__(self, config: PIOGeneratorConfig, rng: Optional[np.random.Generator] = None)`:
         Creates active strategy via `PIOStrategyRegistry.create(config, rng)`.
       - `export_rng_state(self) -> str`: delegates to active strategy.
       - `restore_rng_state(self, rng_state_json: str) -> None`: delegates to active strategy.
       - `build_context(self, session: Session, state: SimulationState, config: WarehouseConfig) -> PIOGenerationContext`:
         - Loads all `Item` records for `state.id`.
         - Loads all `PackagingVersion` records for `state.id` and maps them by `item_id`.
         - Finds target `LoadingUnitCubature` matching `config.pio_generator.target_outbound_cubature`.
         - Finds `LoadingAid` for that cubature.
         - Computes `fastest_picking_case_time_s = config.stations.picking_robot.time_per_case_s`.
         - Computes `picking_reserve_to_station_transit_s = config.transport.picking_reserve_to_picking_s`.
         - Returns frozen `PIOGenerationContext`.
       - `generate_and_persist(self, uow: UnitOfWork, state_id: UUID, config: WarehouseConfig, batch_size: Optional[int] = None) -> list[PickingOrder]`:
         - Retrieves `SimulationState` via `uow.states.get_by_id(state_id)`.
         - If `state.rng_state_json` is not empty, calls `self.restore_rng_state(state.rng_state_json)`.
         - Builds `context` via `self.build_context(uow.session, state, config)`.
         - Calls `self.strategy.generate_orders(context, batch_size=batch_size)`.
         - For each generated `(order, lines)`:
           - Generates deterministic `order.id, pio_seq = uow.states.generate_deterministic_id(state, "PIO")`.
           - Sets `order.pio_number = f"PIO-{pio_seq:06d}"` and `order.state_id = state.id`.
           - For each line:
             - Generates deterministic `line.id, pol_seq = uow.states.generate_deterministic_id(state, "POL")`.
             - Sets `line.state_id = state.id`, `line.pio_id = order.id`.
             - Persists via `uow.orders.save_picking_order_line(line)`.
           - Persists via `uow.orders.save_picking_order(order)`.
         - Updates `state.rng_state_json = self.export_rng_state()`.
         - Records `SimulationEventRecord` with `event_type="PIO_BATCH_GENERATED"`, `sequence_id=uow.states.next_event_sequence_id(state)`.
         - Flushes session and returns list of created `PickingOrder` entities.
    
    AVOID: Direct raw SQL inserts that bypass repository methods and foreign key checks.
    USE: `UnitOfWork` repositories, `StateRepository.generate_deterministic_id`, and `export_rng_state()`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from warehouse_sim.src.generators.pio_generator import PickingOrderGenerator; from warehouse_sim.src.config_schema import PIOGeneratorConfig; gen = PickingOrderGenerator(PIOGeneratorConfig(avg_items_needed_per_order=3.0)); print(gen.strategy.__class__.__name__)"
  </verify>
  <done>
    `PickingOrderGenerator` coordinator implements context building, schedule calculation, deterministic entity ID generation, and database persistence.
  </done>
</task>

<task type="auto">
  <name>Integration tests for ABC velocity, cubature splitting, DB persistence, and determinism</name>
  <files>
    warehouse_sim/tests/test_pio_generator.py
  </files>
  <action>
    Expand `warehouse_sim/tests/test_pio_generator.py` with comprehensive integration tests:
    1. `test_abc_velocity_weighting_distribution`: Over 1,000 orders generated using `ABCVelocityWeightedStrategy`, verify that A items are sampled significantly more frequently than C items, matching configured proportions (70% vs 10%).
    2. `test_cubature_overflow_capping`: Set a small cubature limit (e.g. 0.05 m3 or 20 kg); verify that when `cubature_overflow_mode="cap"`, generated orders are capped to not exceed `max_load_volume_m3` or `max_weight_kg`.
    3. `test_cubature_overflow_splitting`: Set a small cubature limit; verify that when `cubature_overflow_mode="split"`, excess cases split into companion `PickingOrder`s, each strictly within cubature bounds.
    4. `test_schedule_calculations`: Verify `planned_start_time`, `estimated_duration`, `planned_finish_time`, and `latest_finish_time` match formula values based on case count and transit durations.
    5. `test_database_generate_and_persist`: Create in-memory SQLite database via `DatabaseManager("sqlite:///:memory:")`, populate state from `default_warehouse.yaml`, call `generate_and_persist()`, and verify:
       - `PickingOrder` and `PickingOrderLine` rows are stored in SQLite with `OrderStatus.PLANNED`.
       - Deterministic `pio_number` format (`PIO-000001`, etc.) and `sequence_index` 0..k-1.
       - `SimulationState.rng_state_json` is updated and differs from initial state.
       - `SimulationEventRecord` with `PIO_BATCH_GENERATED` is recorded.
    6. `test_cross_run_determinism_and_state_restore`: Run `generate_and_persist()` for 5 orders, export state / checkpoint; run 5 more; restore checkpoint / generator RNG state; re-run 5 orders. Confirm generated entities, UUIDs, and lines are 100% bit-for-bit identical.
    
    AVOID: Loose tolerance checks that mask non-determinism.
    USE: `UnitOfWork`, `default_warehouse.yaml`, and `warehouse_sim/.venv/bin/pytest`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_pio_generator.py -v
  </verify>
  <done>
    All tests in `test_pio_generator.py` pass cleanly, verifying ABC weighting, cubature capping/splitting, schedule fields, database persistence, and cross-run determinism.
  </done>
</task>

</tasks>

## Must-Haves
After all tasks complete, verify:
- [ ] `ABCVelocityWeightedStrategy` biases SKU selection towards high-velocity A items according to configured weights
- [ ] `PickingOrderGenerator` computes accurate schedule timestamps (`planned_start_time`, `estimated_duration`, `planned_finish_time`, `latest_finish_time`)
- [ ] Orders exceeding outbound cubature limits are capped or split across companion PIOs without exceeding `max_load_volume_m3` or `max_weight_kg`
- [ ] `PickingOrderGenerator.generate_and_persist()` integrates with `UnitOfWork` to generate deterministic entity IDs, persist orders and lines, and update `SimulationState.rng_state_json`
- [ ] PRNG export and restore allows reproducing exact identical future picking orders and lines across repeated runs with seed 42

## Success Criteria
- [ ] All 3 tasks verified passing
- [ ] Must-haves confirmed
- [ ] Full test suite passes without regressions (`warehouse_sim/.venv/bin/pytest`)
