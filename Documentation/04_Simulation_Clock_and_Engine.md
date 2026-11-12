# Continuous-Time Simulation Clock, SCP Engine & Scheduler (`simulation/*.py`)

## 1. Overview & Objective
- **Summary:** Specifies the core simulation execution triad: `SimulationClock` (`src/simulation/clock.py`) for continuous virtual time scaling (`1x` to `10,000x` real-time), `SCPScheduler` (`src/simulation/scheduler.py`) for demand-driven replenishment (`RPO`), robot-preferred station assignment, finite Picking Reserve capacity gating, and **Hours of Supply** calculation, and `SCPEngine` (`src/simulation/engine.py`) for executing deterministic end-to-end logistics flows (`High Bay Reserve -> Repacking Station -> Picking Reserve -> Picking Station -> Shipping Buffer`), **time-travel state rewind (`rewind_to_time`, `revert_to_checkpoint`)**, and **genesis restart (`restart_from_genesis`)**.
- **Scope:**
  - **Included:** Speed-invariant hybrid wall-clock/event-driven time loop (`1x`–`10,000x`), batched SQLite commit scheduling, `RPO`/`PIO`/`TPO` state machine transitions, robot vs. worker repacking station selection with deterministic tie-breakers, partial pallet return logic, sequential single-case tray picking, continuous Picking Reserve Hours of Supply tracking, checkpoint-assisted state rewind, and restart to `sim_time = 0.0`.
  - **Out of Scope:** Service-level API wrappers and CLI arguments (covered in [05_Service_Layer_and_CLI.md](./05_Service_Layer_and_CLI.md)).
- **Related Docs:**
  - [README.md](./README.md)
  - [01_Domain_Models_and_Persistence.md](./01_Domain_Models_and_Persistence.md)
  - [02_Configuration_and_Profiles.md](./02_Configuration_and_Profiles.md)
  - [03_Picking_Order_Generator.md](./03_Picking_Order_Generator.md)
  - [05_Service_Layer_and_CLI.md](./05_Service_Layer_and_CLI.md)

## 2. Architectural Impact & Integration
- **Affected Components:**
  - `src/simulation/clock.py`: Implements `SimulationClock` with thread-safe dynamic speed scaling (`1x`, `10x`, `100x`, `1000x`, `10000x`), pause/resume barriers, and discrete event priority queue integration.
  - `src/simulation/scheduler.py`: Implements `SCPScheduler` responsible for `PIO` readiness verification, deficit calculation, layer-quantized `RPO` generation, `ROBOT`-preferred station binding, `TPO` priority assignment, and `Hours of Supply` computation.
  - `src/simulation/engine.py`: Implements `SCPEngine`, orchestrating the event heap, station completions, transport arrivals, and transactional DB flushing.
- **System Flow:**
  1. **Clock Progression (`SimulationClock`):**
     - **Low-to-Moderate Speeds (`<= 100x`):** The loop sleeps in wall-clock increments of $\Delta t_{\text{wall}} \approx 10\text{ ms}$–$25\text{ ms}$ and advances virtual time by $\Delta t_{\text{sim}} = \Delta t_{\text{wall}} \times \text{speed\_multiplier}$, processing all discrete events scheduled at $t_{\text{event}} \le t_{\text{sim}}$.
     - **Ultra-High Speeds (`> 100x` up to `10,000x`):** To prevent OS timer resolution (`1ms`–`15ms`) from capping throughput, the loop runs in **Batched Event-Stride Mode** over a wall-clock budget window ($W_{\text{wall}} = 25\text{ ms}$, corresponding to $\Delta t_{\text{sim\_target}} = 0.025 \times 10,000 = 250\text{ s}$ per window). Within that window, the engine pops and processes discrete events directly from a min-heap in strict chronological order without per-event `sleep()` calls, commits all mutated ORM states in a **single SQLite transaction** at the end of the $25\text{ ms}$ window, and sleeps only for any remaining wall-clock budget if the CPU finished early.
  2. **Demand Analysis & Replenishment (`SCPScheduler`):**
     - Scans `PLANNED` and `RELEASED` `PickingOrder` records ordered by `(planned_start_time, latest_finish_time)`.
     - Allocates existing unallocated single-case `TRAY` LUs in `PICKING_RESERVE` to `PickingOrderLine` requirements.
     - For any remaining case deficit $D_{\text{item}}$, calculates the required layers $L_{\text{req}} = \lceil D_{\text{item}} / M \rceil$ (bounded by available source pallet layers in `HIGH_BAY_RESERVE` and remaining free capacity in `PICKING_RESERVE`).
     - Creates `RepackingOrder` (`RPO`) records and dispatches high-priority `TransportOrder` (`TPO`) movements from `HIGH_BAY_RESERVE` to an assigned Repacking Station.
  3. **Depalletizing & Partial Return (`SCPEngine`):**
     - When a source `PALLET` LU arrives at its assigned Repacking Station, the station status becomes `is_busy = True` and processes $L_{\text{req}}$ layers over duration $L_{\text{req}} \times \text{time\_per\_layer\_s}$.
     - As each layer completes (or at `RPO` completion), $L_{\text{req}} \times M$ single-case `TRAY` LUs are created and dispatched via `TPO` to `PICKING_RESERVE`.
     - If the source pallet still has remaining layers ($L_{\text{rem}} > 0$), a return `TPO` sends the partial `PALLET` LU back to `HIGH_BAY_RESERVE`.
  4. **Order Picking & Shipping (`SCPEngine`):**
     - Once all cases for a `PIO` are physically present in `PICKING_RESERVE` (`cases_allocated_in_reserve == cases_required` for all lines) and `sim_time >= pio.planned_start_time`, `SCPScheduler` assigns the `PIO` to an idle `PICKING` station (`ROBOT`).
     - Single-case `TRAY` LUs are transported in `sequence_index` order via `TPO` from `PICKING_RESERVE` to the Picking Station, decrementing `StorageArea.current_units_count` in the Picking Reserve (immediately freeing capacity for new `RPO` trays).
     - The robot stacks each case onto the target inhomogeneous outbound `PALLET` LU (`time_per_case_s` per case). Once `total_cases_picked == total_cases_required`, a final `TPO` moves the outbound pallet to `SHIPPING_BUFFER` and marks the `PIO` `COMPLETED`.
  5. **Deterministic Rewind & Genesis Restart (`SCPEngine`):**
     - **Rewind to Prior Timestamp (`rewind_to_time(target_sim_time)`):** Queries `StateRepository.find_nearest_checkpoint_before(state_id, target_sim_time)` to locate the closest `SimulationCheckpoint` at $t_{\text{ckpt}} \le t_{\text{target}}$ (at worst the `GENESIS` checkpoint at $t = 0.0$). It restores that checkpoint snapshot into the active state (including its serialized `PCG64` PRNG state, sequence counters, and pending `SimulationEventRecord` heap) and, if $t_{\text{ckpt}} < t_{\text{target}}$, executes an unthrottled deterministic event replay up to $t_{\text{target}}$.
     - **Restart from Start (`restart_from_genesis()`):** Restores the permanent `GENESIS` checkpoint (`sim_time = 0.0`), resetting all inventory, stations, PRNG state, and counters to their exact initial post-seed state at $t = 0.0$.

```mermaid
stateDiagram-v2
    [*] --> PLANNED : PIO / RPO Created
    PLANNED --> RELEASED : Capacity & Source Verified
    RELEASED --> WAITING_FOR_TRANSPORT : Inbound TPO Dispatched
    WAITING_FOR_TRANSPORT --> IN_PROGRESS : LU Arrives at Station (1 Order/Station Limit)
    IN_PROGRESS --> COMPLETED : All Layers Repacked / All Cases Picked & Outbound TPO Sent
    PLANNED --> BLOCKED : Picking Reserve Full or High Bay Stockout
    BLOCKED --> RELEASED : Picking Reserve Frees Capacity / Stock Replenished
```

## 3. Technical Design
- **Data Models & Schemas:**
  - **Discrete Event Structure (`src/simulation/clock.py`):**
    ```python
    class EventType(str, Enum):
        PIO_WAVE_ARRIVAL = "PIO_WAVE_ARRIVAL"
        TPO_ARRIVAL = "TPO_ARRIVAL"
        RPO_LAYER_COMPLETE = "RPO_LAYER_COMPLETE"
        RPO_COMPLETE = "RPO_COMPLETE"
        PIO_CASE_PICKED = "PIO_CASE_PICKED"
        PIO_COMPLETE = "PIO_COMPLETE"
        SCHEDULER_TICK = "SCHEDULER_TICK"
        AUTO_SAVE_CHECKPOINT = "AUTO_SAVE_CHECKPOINT"

    @dataclass(order=True)
    class SimEvent:
        sim_time: float
        priority: int
        sequence_id: int = field(compare=True)
        event_type: EventType = field(compare=False)
        entity_id: Optional[UUID] = field(default=None, compare=False)
        payload: dict[str, Any] = field(default_factory=dict, compare=False)
    ```

- **Interfaces & Contracts:**
  - **`SimulationClock` (`src/simulation/clock.py`):**
    ```python
    class SimulationClock:
        sim_time: float
        speed_multiplier: float
        status: SimulationRunStatus

        def set_speed(self, multiplier: float) -> None:
            """Dynamically adjusts speed between 1.0x and 10,000.0x without resetting state."""
        def start(self) -> None: ...
        def pause(self) -> None: ...
        def resume(self) -> None: ...
        def step_delta(self, delta_sim_seconds: float) -> int:
            """Advances simulation by exact delta_sim_seconds and returns processed event count."""
    ```
  - **`SCPScheduler` (`src/simulation/scheduler.py`):**
    ```python
    class SCPScheduler:
        def schedule_tick(self, uow: UnitOfWork, sim_time: float) -> SchedulerTickReport: ...
        def select_repacking_station(
            self, lu: LoadingUnit, pkv: PackagingVersion, stations: list[Station]
        ) -> Optional[Station]: ...
        def calculate_hours_of_supply(
            self, uow: UnitOfWork, sim_time: float, rolling_window_s: float = 3600.0
        ) -> float: ...
    ```
  - **`SCPEngine` (`src/simulation/engine.py`):**
    ```python
    class SCPEngine:
        def __init__(self, state_id: UUID, config: WarehouseConfig, db: DatabaseManager) -> None: ...
        def run_slice(self, target_sim_time: float) -> EngineBatchSummary: ...
        def handle_event(self, event: SimEvent, uow: UnitOfWork) -> None: ...
        def create_checkpoint(
            self, checkpoint_name: str, checkpoint_type: CheckpointType = CheckpointType.MANUAL
        ) -> SimulationCheckpoint: ...
        def revert_to_checkpoint(
            self, checkpoint_id: UUID, prune_future_checkpoints: bool = True
        ) -> SimulationState: ...
        def rewind_to_time(
            self, target_sim_time: float, prune_future_checkpoints: bool = True
        ) -> SimulationState:
            """Reverses the simulation to any prior target_sim_time (0.0 <= target_sim_time <= current_sim_time)
            by restoring the nearest checkpoint <= target_sim_time and deterministically replaying events to target_sim_time."""
        def restart_from_genesis(self) -> SimulationState:
            """Resets the simulation state back to its initial t=0.0 GENESIS snapshot."""
    ```

- **Core Logic & Rules:**
  - **Strict Determinism & Speed-Multiplier Invariance (`1x` vs. `10,000x`):**
    - **Wall-Clock Decoupling:** `SimulationClock` determines only the *upper bound* `target_sim_time` to which `SCPEngine.run_slice(target_sim_time)` advances during a wall-clock batch window. All simulation state mutations—including `PIO_WAVE_ARRIVAL`, `SCHEDULER_TICK`, `TPO_ARRIVAL`, `RPO_COMPLETE`, `PIO_COMPLETE`, and `AUTO_SAVE_CHECKPOINT`—are scheduled exclusively at deterministic virtual timestamps on the `SimEvent` priority queue.
    - **Microsecond Timestamp Quantization:** Every scheduled event timestamp is quantized via `round(sim_time, 6)` (microsecond precision) to eliminate IEEE-754 floating-point drift across different step sizes.
    - **Total Event Ordering & Tie-Breaking:** The `SimEvent` min-heap orders events by `(sim_time, priority, sequence_id)` where `sequence_id` is strictly monotonic (`state.next_event_seq`). Furthermore, all entity queries inside `SCPScheduler` enforce explicit lexical tie-breakers:
      - Candidate `PIO`s: `ORDER BY planned_start_time ASC, latest_finish_time ASC, pio_number ASC`
      - Candidate `Station`s: `ORDER BY available_at_sim_time ASC, station_code ASC`
      - Candidate Source Pallets in High Bay: `ORDER BY case_quantity ASC, lu_barcode ASC` (consuming partially depalletized pallets first to minimize partial stock fragmentation, tied by barcode)
      - Candidate Trays in Picking Reserve: `ORDER BY lu_barcode ASC` (FIFO tray consumption)
  - **Robot Station Preference Algorithm (`select_repacking_station`):**
    1. Determine compatibility: `compatible_with_robot = lu.is_robot_compatible and pkv.robot_depalletizable`.
    2. Filter all Repacking Stations (`station_type == StationType.REPACKING`).
    3. If `compatible_with_robot == True`:
       - Partition idle stations (`is_busy == False` and no inbound assigned `RPO`) into `idle_robots` (`operator_type == ROBOT`) and `idle_workers` (`operator_type == WORKER`).
       - If `idle_robots` is non-empty, return the `ROBOT` station with the lowest `(available_at_sim_time, station_code)` (strict preference).
       - If all `ROBOT` stations are busy, compare the earliest finish time of busy `ROBOT` stations ($t_{\text{robot\_free}} + L_{\text{req}} \times t_{\text{layer\_robot}}$) against an idle `WORKER` station ($t_{\text{now}} + L_{\text{req}} \times t_{\text{layer\_worker}}$); prefer `ROBOT` whenever an idle `ROBOT` exists or when its projected completion time does not violate `rpo.latest_finish_time`.
    4. If `compatible_with_robot == False`:
       - Restrict candidate stations strictly to `operator_type == OperatorType.WORKER`, sorted by `(available_at_sim_time, station_code)`.
  - **Picking Reserve Capacity Gate Formula:**
    Let:
    - $U_{\text{current}} =$ number of single-case `TRAY` LUs physically stored in `PICKING_RESERVE`.
    - $U_{\text{inbound}} =$ sum of unstored cases from all `RELEASED`, `WAITING_FOR_TRANSPORT`, and `IN_PROGRESS` `RPO`s plus in-transit `TPO`s headed to `PICKING_RESERVE`.
    - $C_{\text{max}} =$ `storage.picking_reserve_max_trays`.
    - Free reservable capacity is $C_{\text{free}} = C_{\text{max}} - (U_{\text{current}} + U_{\text{inbound}})$.
    - An `RPO` yielding $Y = L_{\text{req}} \times M$ trays can be released **only if** $Y \le C_{\text{free}}$. If $L_{\text{req}} \times M > C_{\text{free}} \ge M$, `L_req` is scaled down to $\lfloor C_{\text{free}} / M \rfloor$ layers so replenishment still progresses without breaching $C_{\text{max}}$.
  - **Hours of Supply (`HoS`) Calculation (`calculate_hours_of_supply`):**
    At every scheduler tick, the Picking Reserve **Hours of Supply** is computed as:
    $$\text{Hours of Supply (HoS)} = \frac{U_{\text{current}}}{R_{\text{demand\_cases\_per\_hour}}}$$
    where the hourly case demand rate $R_{\text{demand\_cases\_per\_hour}}$ is determined by the maximum of:
    1. **Pending Scheduled Demand Rate:** Total unpicked cases across all active/planned `PIO`s due within the scheduling horizon $H$ (in hours, default $\max(1.0\text{ h}, \text{horizon})$) divided by $H$:
       $$R_{\text{pending}} = \frac{\sum_{p \in \text{ActivePIOs}} (p.\text{total\_cases\_required} - p.\text{total\_cases\_picked})}{H}$$
    2. **Configured / Empirical Rolling Demand Rate:** Expected hourly case consumption from `PIOGeneratorConfig` ($\frac{3600}{\text{order\_arrival\_interval\_s}} \times \text{avg\_items\_needed\_per\_order} \times \text{avg\_cases\_per\_item}$) or rolling 1-hour picked cases.
    If $U_{\text{current}} == 0$, $\text{HoS} = 0.0$.
  - **RPO & PIO Schedule Field Calculation:**
    - When `SCPScheduler` creates an `RPO` to feed a `PIO` whose `planned_start_time` is $T_{\text{pio\_start}}$:
      - `rpo.latest_finish_time` $= T_{\text{pio\_start}} - \text{transport.repacking\_to\_picking\_reserve\_s}$ (staging deadline so all trays arrive in the Picking Reserve by `pio.planned_start_time`).
      - `rpo.estimated_duration` $= \text{transport.high\_bay\_to\_repacking\_s} + (L_{\text{req}} \times \text{station.processing\_time\_per\_unit\_s})$.
      - `rpo.planned_start_time` $= \max(\text{sim\_time}, \text{rpo.latest\_finish\_time} - \text{rpo.estimated\_duration})$.
      - `rpo.planned_finish_time` $= \text{rpo.planned\_start\_time} + \text{rpo.estimated\_duration}$.

## 4. Edge Cases & Error Handling
- **Boundary Conditions:**
  - **Layer Rounding vs. Picking Reserve Capacity (`M > C_free`):** When $C_{\text{free}} < M$ (fewer free tray slots in the Picking Reserve than a single layer of the required SKU), no `RPO` for that SKU can be released until ongoing `PIO` picking removes at least $M - C_{\text{free}}$ trays from the Picking Reserve.
  - **Deadlock Prevention in Picking Reserve:** To prevent the Picking Reserve from filling up 100% with trays for future `PIO`s while starving the earliest due `PIO`, `SCPScheduler` strictly allocates and releases `RPO`s in Earliest-Due-Date (`PIO.planned_start_time`, then `PIO.latest_finish_time`) order and reserves at least `1` full order's tray capacity for the head-of-line `PIO`.
  - **Rewind to Exact Current Time (`target_sim_time == current_sim_time`):** Returns the current `SimulationState` immediately as a no-op without modifying checkpoints.
  - **Rewind to `target_sim_time == 0.0`:** Automatically delegates to `restart_from_genesis()`, restoring the `GENESIS` checkpoint directly without event replay.
- **Failure Modes:**
  - **High Bay Stockout:** If a `PIO` requires an `Item` whose total cases across `HIGH_BAY_RESERVE`, `PICKING_RESERVE`, and active `RPO`s is insufficient, the `PIO` transitions to `OrderStatus.BLOCKED` with reason `"HIGH_BAY_STOCKOUT"` or triggers automatic High Bay replenishment if configured in `custom_options`.
  - **Mid-Transit State Serialization & Checkpoint Recovery:** Whenever `pause()`, `save_state()`, or an `AUTO_SAVE_CHECKPOINT` event executes, all pending `SimEvent` items on the min-heap are persisted to `SimulationEventRecord` alongside `rng_state_json`, `next_entity_seq`, and `next_event_seq`. On `resume_state()` or `revert_to_checkpoint()`, the min-heap is restored directly from `SimulationEventRecord` rows, guaranteeing zero event loss or timing drift.
  - **Invalid Rewind Timestamp (`target_sim_time < 0.0` or `target_sim_time > current_sim_time`):** Raises `InvalidRewindTargetError`.

## 5. Verification & Acceptance Criteria
- **Testable Conditions:**
  - Given 1 idle `ROBOT` Repacking Station, 1 idle `WORKER` Repacking Station, and a robot-compatible source pallet (`is_robot_compatible=True`), `SCPScheduler.select_repacking_station()` assigns the `RPO` to the `ROBOT` station 100% of the time.
  - Given a non-robot-compatible source pallet (`is_robot_compatible=False`), `SCPScheduler.select_repacking_station()` never assigns the `RPO` to a `ROBOT` station, queuing it for a `WORKER` station instead.
  - When a 4-layer pallet (`24` cases) undergoes a 1-layer `RPO` (`6` cases), `SCPEngine` generates exactly `6` single-case `TRAY` LUs sent to `PICKING_RESERVE` and `1` return `TPO` returning the `18`-case partial pallet to `HIGH_BAY_RESERVE`.
  - Throughout a 24-hour simulated stress test, `PICKING_RESERVE` `current_units_count` never exceeds `picking_reserve_max_trays`, and no station ever has more than `1` `IN_PROGRESS` order simultaneously.
  - **Cross-Speed Determinism Verification:** Running the simulation from $t = 0.0$ to $t = 3600.0$ in 1-second steps (`1x`) vs. a single 3,600-second slice (`10,000x`) produces identical `state_digest` hashes at $t = 3600.0$.
  - **Arbitrary Timestamp Rewind & Genesis Restart Verification:** Advancing a state to $t = 2500.0$ (with automatic checkpoints every $300.0\text{s}$), calling `rewind_to_time(1425.5)` restores the $t = 1200.0$ checkpoint and replays to $t = 1425.5$, producing the exact same `state_digest` observed when the simulation originally passed $t = 1425.5$. Calling `restart_from_genesis()` restores $t = 0.0$ with the exact `GENESIS` `state_digest`.

