# Extensible Picking Order (PIO) Generator (`warehouse_sim/src/generators/pio_generator.py`)

## 1. Overview & Objective
- **Summary:** Specifies the modular, pluggable **Picking Order (`PIO`) Generator** subsystem using the Strategy/Plugin pattern. It supports both statistical demand generation (`StatisticalMultiSKUStrategy`, `ABCVelocityWeightedStrategy`) governed by configurable distributions (`avg_items_needed_per_order`, `auto_wave_batch_size`, `simultaneous_items_picked`, arrival intervals, and scheduling offsets) and deterministic exact-order generation (`ExactOrderStrategy`, `generate_exact_orders()`, `generate_wave()` with `"statistical"`, `"exact_repeat"`, and `"exact_queue"` wave modes) while respecting outbound target cubature constraints and preserving zero-PRNG invariance for exact orders.
- **Scope:**
  - **Included:** `BasePIOGenerationStrategy` abstract interface, strategy registry (`PIOStrategyRegistry`), `StatisticalMultiSKUStrategy`, `ABCVelocityWeightedStrategy`, `ExactOrderStrategy` (`"exact_orders"` / `"exact"`), `PickingOrderGenerator` (`generate_and_persist()`, `generate_exact_orders()`, `generate_wave()`), pack-pattern sequence sorting, cubature volume/weight bounding (`split` / `cap`), and schedule timestamp calculation (`planned_start_time`, `estimated_duration`, `planned_finish_time`, `latest_finish_time`).
  - **Out of Scope:** Order execution and station assignment (covered in [04_Simulation_Clock_and_Engine.md](./04_Simulation_Clock_and_Engine.md)).
- **Related Docs:**
  - [README.md](./README.md)
  - [01_Domain_Models_and_Persistence.md](./01_Domain_Models_and_Persistence.md)
  - [02_Configuration_and_Profiles.md](./02_Configuration_and_Profiles.md)
  - [04_Simulation_Clock_and_Engine.md](./04_Simulation_Clock_and_Engine.md)

## 2. Architectural Impact & Integration
- **Affected Components:**
  - `warehouse_sim/src/generators/pio_generator.py`: Implements the strategy base class, registry, built-in statistical & exact strategies, and the `PickingOrderGenerator` coordinator.
  - `warehouse_sim/src/config_schema.py`: Supplies `PIOGeneratorConfig` (`auto_mode`, `auto_wave_batch_size`, `exact_orders`, `exact_wave_queue`, `queue_exhausted_behavior`, statistical distributions, and `custom_options`).
  - `warehouse_sim/src/simulation/engine.py` & `warehouse_sim/src/services/sim_service.py`: Invoke `PickingOrderGenerator.generate_wave()` during scheduled `PIO_WAVE_ARRIVAL` events and `generate_and_persist()` / `generate_exact_orders()` on manual `SimulationManager.trigger_pio_batch()` calls.
- **System Flow:**
  1. **Trigger Condition:** During scheduled `PIO_WAVE_ARRIVAL` events, `SCPEngine` invokes `PickingOrderGenerator.generate_wave(uow, state_id, config)` (or manual API calls invoke `generate_and_persist()` / `generate_exact_orders()`).
  2. **Mode & Wave Dispatch (`generate_wave()`):**
     - `auto_mode == "statistical"`: runs the active registered strategy (`generate_and_persist()`), sizing the wave by explicit `batch_size`, else `config.auto_wave_batch_size`, else `max(1, round(simultaneous_items_picked / avg_items_needed_per_order))`.
     - `auto_mode == "exact_repeat"`: invokes `ExactOrderStrategy.generate_from_specs()` on `config.exact_orders` without mutating `PCG64`.
     - `auto_mode == "exact_queue"`: inspects `state.exact_wave_cursor` against `config.exact_wave_queue`: generates wave `queue[cursor]` and increments `state.exact_wave_cursor`; once exhausted, either returns `should_continue=False` (`queue_exhausted_behavior == "stop"`) or falls back to statistical generation (`queue_exhausted_behavior == "fallback_statistical"`).
  3. **SKU & Case Resolution:** Statistical strategies sample SKU counts and case quantities from `PCG64`; `ExactOrderStrategy` aggregates duplicate `item_number` lines per order, resolves each SKU's default PKV, validates single-case cubature fit, and consumes zero `PCG64` draws.
  4. **Cubature & Pack-Pattern Sequencing:** If the requested cases exceed the target outbound `LoadingUnitCubature` (`max_load_volume_m3` or `max_weight_kg`), `_partition_candidates_into_pallets()` either splits overflow across companion `PIO`s (`"split"`, default) or caps at capacity (`"cap"`). Lines within each `PIO` are ordered by `sequence_index` using `_pack_pattern_key()` (densest/heaviest cases at the bottom, tie-broken lexically by `item_number`).
  5. **Schedule Calculation & Persistence:** `_build_picking_order_from_pallet()` computes `planned_start_time` (honoring per-order `ExactOrderSpec` timing overrides when present), `estimated_duration`, `planned_finish_time`, and `latest_finish_time`, and `_persist_generated_orders()` persists `PickingOrder` / `PickingOrderLine` rows (`OrderStatus.PLANNED`), records a `PIO_BATCH_GENERATED` `SimulationEventRecord`, and updates `state.rng_state_json` only when `advance_rng=True`.

```mermaid
flowchart TD
    A["PIO Generation Trigger (PIO_WAVE_ARRIVAL or trigger_pio_batch)"] --> B{"Mode Dispatch"}
    B -- "statistical / fallback_statistical" --> C["Resolve Strategy via PIOStrategyRegistry & Sample SKUs/Cases (PCG64)"]
    B -- "exact / exact_repeat / exact_queue" --> D["ExactOrderStrategy.generate_from_specs() (Zero PCG64 Draws)"]
    C --> E{"Total Volume/Weight > Target Outbound Cubature?"}
    D --> E
    E -- Yes --> F["Partition via cubature_overflow_mode (split or cap)"]
    E -- No --> G["Sort Lines by Pack Pattern (_pack_pattern_key)"]
    F --> G
    G --> H["Compute Schedule Fields (with per-order lead/slack overrides if exact)"]
    H --> I["Persist PIO + Lines + PIO_BATCH_GENERATED (+ advance cursor if exact_queue)"]
```

## 3. Technical Design
- **Data Models & Schemas:**
  - **`PIOGenerationContext` (`src/generators/pio_generator.py`):**
    Read-only snapshot passed to strategies so generation is deterministic and decoupled from live ORM sessions:
    ```python
    @dataclass(frozen=True)
    class PIOGenerationContext:
        state_id: UUID
        current_sim_time: float
        config: PIOGeneratorConfig
        available_items: list[Item]
        pkvs_by_item_id: dict[UUID, list[PackagingVersion]]
        target_cubature: LoadingUnitCubature
        target_loading_aid: LoadingAid
        fastest_picking_case_time_s: float
        picking_reserve_to_station_transit_s: float
    ```
- **Interfaces & Contracts:**
  - **Strategy Base Class & Registry (`warehouse_sim/src/generators/pio_generator.py`):**
    ```python
    class BasePIOGenerationStrategy(ABC):
        def __init__(self, config: PIOGeneratorConfig, rng: np.random.Generator) -> None:
            self.config = config
            self.rng = rng

        @abstractmethod
        def generate_orders(
            self,
            context: PIOGenerationContext,
            batch_size: Optional[int] = None,
            order_offset: int = 0,
        ) -> list[tuple[PickingOrder, list[PickingOrderLine]]]:
            """Generate one wave/batch of PickingOrders and their PickingOrderLines."""

        def export_rng_state(self) -> str:
            """Serializes the exact PCG64 bit-generator internal state to JSON for deterministic checkpointing."""
            return json.dumps(self.rng.bit_generator.state)

        def restore_rng_state(self, rng_state_json: str) -> None:
            """Restores the exact PCG64 bit-generator internal state during checkpoint rewind or genesis reset."""
            self.rng.bit_generator.state = json.loads(rng_state_json)

    class PIOStrategyRegistry:
        _strategies: ClassVar[dict[str, type[BasePIOGenerationStrategy]]] = {}

        @classmethod
        def register(cls, *names: str) -> Callable[[type[BasePIOGenerationStrategy]], type[BasePIOGenerationStrategy]]: ...

        @classmethod
        def get(cls, name: str) -> type[BasePIOGenerationStrategy]: ...

        @classmethod
        def create(
            cls, config: PIOGeneratorConfig, rng: Optional[np.random.Generator] = None
        ) -> BasePIOGenerationStrategy: ...
    ```
  - **Coordinator (`PickingOrderGenerator`):**
    ```python
    class PickingOrderGenerator:
        def __init__(self, config: PIOGeneratorConfig, rng: Optional[np.random.Generator] = None) -> None: ...
        def build_context(self, session: Session, state: SimulationState, config: WarehouseConfig) -> PIOGenerationContext: ...
        def generate_and_persist(
            self, uow: UnitOfWork, state_id: UUID, config: WarehouseConfig, batch_size: Optional[int] = None
        ) -> list[PickingOrder]: ...
        def generate_exact_orders(
            self, uow: UnitOfWork, state_id: UUID, config: WarehouseConfig, exact_orders: Sequence[ExactOrderSpec]
        ) -> list[PickingOrder]: ...
        def generate_wave(
            self, uow: UnitOfWork, state_id: UUID, config: WarehouseConfig, batch_size: Optional[int] = None
        ) -> tuple[list[PickingOrder], bool]: ...
    ```
  - **Built-in Strategies:**
    1. `"statistical_multi_sku"` (`StatisticalMultiSKUStrategy`): Samples SKU counts via Poisson/Normal/Fixed distribution around `avg_items_needed_per_order` (clamped to `[1, len(available_items)]`) and cases per SKU around `avg_cases_per_item`.
    2. `"abc_velocity_weighted"` (`ABCVelocityWeightedStrategy`): Extends `"statistical_multi_sku"` by reading `custom_options.get("abc_weights", {"A": 0.70, "B": 0.20, "C": 0.10})` to bias SKU selection toward high-velocity `A` items and optionally apply `custom_options.get("seasonal_multiplier", 1.0)`.
    3. `"exact_orders"` / `"exact"` (`ExactOrderStrategy`, registered via `@PIOStrategyRegistry.register("exact_orders", "exact")`): Generates explicit orders from `ExactOrderSpec` lists via `generate_from_specs(context, specs, order_offset=0)` (and `generate_orders()` reading `self.config.exact_orders`) while upholding the **zero-PRNG-consumption invariant** (never invokes or mutates `PCG64`).
       - **Duplicate SKU Aggregation:** Multiple `ExactOrderLineSpec` rows for the same `item_number` within a single `ExactOrderSpec` are summed (`aggregated_cases[item_number] += cases_needed`).
       - **Default PKV & Cubature Validation:** Resolves each SKU's `PackagingVersion` via `_resolve_default_pkv()` and verifies single-case weight/volume fit via `_validate_items_cubature()`.
       - **Pack-Pattern Density Sorting & Pallet Partitioning:** Candidates are sorted by `_pack_pattern_key()` and partitioned into cubature-feasible pallets via `_partition_candidates_into_pallets(..., overflow_mode=cubature_overflow_mode)` (`"split"` creates companion `PIO`s on overflow; `"cap"` truncates at target pallet capacity).
       - **Per-Order Timing Overrides:** Applies `spec.planned_start_lead_time_s` and `spec.staging_slack_time_s` when provided, falling back to `context.config.planned_start_lead_time_s` and `context.config.staging_slack_time_s`.

- **Core Logic & Rules:**
  - **Sampling Distributions:**
    - `POISSON`: $K = \max(1, \text{Poisson}(\lambda = \mu))$ where $\mu$ is `avg_items_needed_per_order` or `avg_cases_per_item`.
    - `NORMAL`: $K = \max(1, \text{round}(\mathcal{N}(\mu, \sigma = 0.35\mu)))$.
    - `FIXED`: $K = \max(1, \text{round}(\mu))$.
  - **Wave Sizing (`auto_wave_batch_size` vs. `simultaneous_items_picked`):**
    - In `StatisticalMultiSKUStrategy` and `ABCVelocityWeightedStrategy`, when `generate_orders(..., batch_size=None)` runs for an automatic wave, effective wave size precedence is:
      1. Explicit `batch_size` parameter (`max(1, int(batch_size))`) if provided.
      2. Configured `config.auto_wave_batch_size` (`max(1, int(self.config.auto_wave_batch_size))`) when non-`None`.
      3. Legacy concurrency heuristic `max(1, int(round(simultaneous_items_picked / avg_items_needed_per_order)))`.
  - **Zero-PRNG-Consumption Invariant & Wave Dispatch (`generate_exact_orders()` / `generate_wave()`):**
    - `ExactOrderStrategy`, `generate_exact_orders()`, and `"exact_repeat"` / `"exact_queue"` (prior to exhaustion) never draw from `self.rng` and pass `advance_rng=False` to `_persist_generated_orders()`, leaving `SimulationState.rng_state_json` untouched so interleaved statistical trajectories remain strictly invariant.
    - `generate_wave()` handles all three `auto_mode` values and returns `(persisted_orders, should_continue)`:
      - `"statistical"`: calls `generate_and_persist()` and returns `(orders, True)`.
      - `"exact_repeat"`: generates `pio_cfg.exact_orders` via `ExactOrderStrategy.generate_from_specs()`, logs `PIO_BATCH_GENERATED` (`{"mode": "exact_repeat", ...}`), and returns `(orders, True)`.
      - `"exact_queue"`: if `state.exact_wave_cursor < len(pio_cfg.exact_wave_queue)`, generates `queue[cursor]`, logs `PIO_BATCH_GENERATED` (`{"mode": "exact_queue", "wave_index": cursor, ...}`), increments `state.exact_wave_cursor = cursor + 1`, and sets `should_continue = not (state.exact_wave_cursor >= len(queue) and pio_cfg.queue_exhausted_behavior == "stop")`. Once `cursor >= len(queue)`:
        - `queue_exhausted_behavior == "fallback_statistical"`: generates a statistical wave (creating a `"statistical_multi_sku"` fallback `PickingOrderGenerator` sharing `self.rng` if `isinstance(self.strategy, ExactOrderStrategy)`) and returns `(orders, True)`.
        - `queue_exhausted_behavior == "stop"`: returns `([], False)`.
  - **Schedule Field Formulas:**
    For a generated `PIO` with $C_{\text{total}} = \sum \text{cases\_required}$ created at `current_sim_time` ($t_0$):
    - `planned_start_time` $= t_0 + \text{config.planned\_start\_lead\_time\_s}$
    - `estimated_duration` $= C_{\text{total}} \times \text{fastest\_picking\_case\_time\_s} + \text{picking\_reserve\_to\_station\_transit\_s}$
    - `planned_finish_time` $= \text{planned\_start\_time} + \text{estimated\_duration}$
    - `latest_finish_time` $= \text{planned\_finish\_time} + \text{config.staging\_slack\_time\_s}$
  - **Pack-Pattern Ordering & Deterministic Tie-Breaking Rule:**
    - Before any PRNG sampling (`self.rng.choice`), `context.available_items` is canonically sorted by `item_number ASC` and `pkvs_by_item_id[item_id]` by `version_code ASC` so database query order can never alter random selection.
    - `PickingOrderLine` entries within a `PIO` are sorted by `(-round(item.weight_kg_per_case / pkv.case_volume_m3, 6), -round(pkv.case_volume_m3, 6), item.item_number)` and assigned `sequence_index = 0, 1, ..., k-1` so picking robots always place dense/heavy base cases on the target pallet before lighter/fragile cases with a strict lexical tie-breaker.

## 4. Edge Cases & Error Handling
- **Boundary Conditions:**
  - **Single-Case Order Minimum:** Even if a statistical draw yields `0`, `sku_count` and `cases_required` are strictly clamped to `>= 1`.
  - **Requested SKUs Exceed Catalog Size:** When `sampled_sku_count > len(context.available_items)`, `sampled_sku_count` is clamped to `len(context.available_items)` (sampling without replacement across distinct SKUs within a single `PIO`, unless `custom_options.allow_duplicate_sku_lines == True`).
  - **Duplicate SKU Aggregation in Exact Orders:** Duplicate `ExactOrderLineSpec` entries sharing the same `item_number` within one `ExactOrderSpec` are aggregated into a single line before pack-pattern sorting and pallet partitioning.
  - **Multi-Pallet Splitting of Oversized Exact Orders:** When an exact order's total weight or volume exceeds `target_cubature`, `"split"` produces multiple sequential `PIO`s while keeping each `PIO` valid against target cubature.
- **Failure Modes:**
  - **Unknown Strategy Name:** Requesting an unregistered `strategy_name` in `PIOGeneratorConfig` raises `UnknownPIOStrategyError` listing all registered plugin names.
  - **Single Case Exceeds Target Cubature:** If an item's single case volume or weight exceeds `target_cubature.max_load_volume_m3` or `max_weight_kg`, the generator raises `IncompatibleCubatureError`.
  - **Unknown Exact SKU or Empty Exact Payload:** Passing an unknown `item_number` in `ExactOrderSpec` raises `ValueError`, and passing empty `exact_orders` to `generate_exact_orders()` raises `ValueError`.

## 5. Verification & Acceptance Criteria
- **Testable Conditions:**
  - Initializing `PickingOrderGenerator` with `random_seed=42` produces identical sequences of `PickingOrder` and `PickingOrderLine` records across repeated runs.
  - Exporting the generator's PRNG state at $t = 1800\text{s}$ via `export_rng_state()`, generating 50 additional orders, and then calling `restore_rng_state()` reproduces the exact same 50 orders with identical SKUs, case quantities, and UUIDs.
  - Generating exact orders via `ExactOrderStrategy` or `generate_exact_orders()` leaves `state.rng_state_json` and subsequent statistical draws bit-for-bit unchanged.
  - `generate_wave()` in `"exact_queue"` mode steps sequentially through `exact_wave_queue` via `state.exact_wave_cursor` and either returns `should_continue=False` (`"stop"`) or switches seamlessly to statistical waves (`"fallback_statistical"`) upon exhaustion.
  - Over 1,000 generated `PIO`s with `avg_items_needed_per_order=5.0` (`POISSON`), the sample mean of distinct lines per order falls within $5.0 \pm 0.25$ (unless capped by cubature).
  - Registering a custom strategy class via `@PIOStrategyRegistry.register("custom_test")` and setting `strategy_name: "custom_test"` in `config.yaml` invokes the custom class without modifying `PickingOrderGenerator`.

