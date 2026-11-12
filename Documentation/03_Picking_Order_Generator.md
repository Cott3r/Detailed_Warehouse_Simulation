# Extensible Picking Order (PIO) Generator (`generators/pio_generator.py`)

## 1. Overview & Objective
- **Summary:** Specifies the modular, pluggable **Picking Order (`PIO`) Generator** subsystem using the Strategy/Plugin pattern. It generates realistic single- and multi-SKU Picking Orders governed by configurable statistical distributions (`avg_items_needed_per_order`, `simultaneous_items_picked`, arrival intervals, and scheduling offsets) while respecting outbound target cubature constraints and offering an extensible hook (`custom_options`) for future strategies.
- **Scope:**
  - **Included:** `BasePIOGenerationStrategy` abstract interface, strategy registry (`PIOStrategyRegistry`), default `StatisticalMultiSKUStrategy`, `ABCVelocityWeightedStrategy`, pack-pattern sequence sorting, cubature volume/weight bounding, and schedule timestamp calculation (`planned_start_time`, `estimated_duration`, `planned_finish_time`, `latest_finish_time`).
  - **Out of Scope:** Order execution and station assignment (covered in [04_Simulation_Clock_and_Engine.md](./04_Simulation_Clock_and_Engine.md)).
- **Related Docs:**
  - [README.md](./README.md)
  - [01_Domain_Models_and_Persistence.md](./01_Domain_Models_and_Persistence.md)
  - [02_Configuration_and_Profiles.md](./02_Configuration_and_Profiles.md)
  - [04_Simulation_Clock_and_Engine.md](./04_Simulation_Clock_and_Engine.md)

## 2. Architectural Impact & Integration
- **Affected Components:**
  - `src/generators/pio_generator.py`: Implements the strategy base class, registry, built-in strategies, and the `PickingOrderGenerator` coordinator.
  - `src/config_schema.py`: Supplies `PIOGeneratorConfig` (`avg_items_needed_per_order`, `simultaneous_items_picked`, `custom_options`).
  - `src/simulation/engine.py` & `src/services/sim_service.py`: Invoke `PickingOrderGenerator` periodically during continuous simulation ticks or on-demand via `SimulationManager.trigger_pio_batch()`.
- **System Flow:**
  1. **Trigger Condition:** During each simulation step, `SCPEngine` checks whether `sim_time >= next_pio_generation_time` (or responds to an explicit `trigger_pio_batch(count)` service call).
  2. **Batch Sizing (`simultaneous_items_picked`):** The generator determines the batch concurrency using `simultaneous_items_picked` (releasing up to `simultaneous_items_picked` coordinated orders or concurrent item streams per wave).
  3. **SKU & Case Sampling:** The active `BasePIOGenerationStrategy` samples the number of distinct SKUs per order around `avg_items_needed_per_order`, selects specific `Item` and `PackagingVersion` records (weighted by ABC class or custom weights), and samples case counts per line.
  4. **Cubature & Pack-Pattern Sequencing:** If the sampled cases exceed the target outbound `LoadingUnitCubature` (`max_load_volume_m3` or `max_weight_kg`), the strategy either caps the order at 100% cubature capacity or splits the overflow into a companion `PIO`. Lines within each `PIO` are ordered by `sequence_index` (heaviest/largest cases at the bottom of the pack pattern, lightest on top).
  5. **Schedule Calculation & Persistence:** The generator computes `planned_start_time`, `estimated_duration`, `planned_finish_time`, and `latest_finish_time`, persists the `PickingOrder` and `PickingOrderLine` rows with `OrderStatus.PLANNED`, and notifies `SCPScheduler`.

```mermaid
flowchart TD
    A["PIO Generation Trigger (Scheduled Wave or Manual API Call)"] --> B["Resolve Active Strategy via PIOStrategyRegistry"]
    B --> C["Sample Distinct SKU Count (~ avg_items_needed_per_order)"]
    C --> D["Select SKUs (Uniform or ABC-Weighted) & Sample Cases per Line"]
    D --> E{"Total Volume/Weight > Target Outbound Cubature?"}
    E -- Yes --> F["Cap or Split into Multiple Outbound Pallet PIOs"]
    E -- No --> G["Sort Lines by Pack Pattern (Heaviest/Denser Cases First)"]
    F --> G
    G --> H["Compute Schedule Fields (planned_start_time, estimated_duration, latest_finish_time)"]
    H --> I["Persist PIO + PickingOrderLines in SQLite"]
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
  - **Strategy Base Class & Registry (`src/generators/pio_generator.py`):**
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
        def register(cls, name: str) -> Callable[[type[BasePIOGenerationStrategy]], type[BasePIOGenerationStrategy]]: ...

        @classmethod
        def create(cls, config: PIOGeneratorConfig) -> BasePIOGenerationStrategy: ...
    ```
  - **Built-in Strategies:**
    1. `"statistical_multi_sku"` (`StatisticalMultiSKUStrategy`): Samples SKU counts via Poisson/Normal distribution around `avg_items_needed_per_order` (clamped to `[1, len(available_items)]`) and cases per SKU around `avg_cases_per_item`.
    2. `"abc_velocity_weighted"` (`ABCVelocityWeightedStrategy`): Extends `"statistical_multi_sku"` by reading `custom_options.get("abc_weights", {"A": 0.70, "B": 0.20, "C": 0.10})` to bias SKU selection toward high-velocity `A` items and optionally apply `custom_options.get("seasonal_multiplier", 1.0)`.

- **Core Logic & Rules:**
  - **Sampling Distributions:**
    - `POISSON`: $K = \max(1, \text{Poisson}(\lambda = \mu))$ where $\mu$ is `avg_items_needed_per_order` or `avg_cases_per_item`.
    - `NORMAL`: $K = \max(1, \text{round}(\mathcal{N}(\mu, \sigma = 0.35\mu)))$.
    - `FIXED`: $K = \max(1, \text{round}(\mu))$.
  - **Concurrency & Wave Release (`simultaneous_items_picked`):**
    - When a scheduled arrival wave triggers, the generator releases `N_wave` orders or sizes order batches such that up to `simultaneous_items_picked` distinct item streams are scheduled concurrently across the picking station fleet.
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
- **Failure Modes:**
  - **Unknown Strategy Name:** Requesting an unregistered `strategy_name` in `PIOGeneratorConfig` raises `UnknownPIOStrategyError` listing all registered plugin names.
  - **Single Case Exceeds Target Cubature:** If an item's single case volume or weight exceeds `target_cubature.max_load_volume_m3` or `max_weight_kg`, the generator raises `IncompatibleCubatureError` during initialization.

## 5. Verification & Acceptance Criteria
- **Testable Conditions:**
  - Initializing `PickingOrderGenerator` with `random_seed=42` produces identical sequences of `PickingOrder` and `PickingOrderLine` records across repeated runs.
  - Exporting the generator's PRNG state at $t = 1800\text{s}$ via `export_rng_state()`, generating 50 additional orders, and then calling `restore_rng_state()` reproduces the exact same 50 orders with identical SKUs, case quantities, and UUIDs.
  - Over 1,000 generated `PIO`s with `avg_items_needed_per_order=5.0` (`POISSON`), the sample mean of distinct lines per order falls within $5.0 \pm 0.25$ (unless capped by cubature).
  - Registering a custom strategy class via `@PIOStrategyRegistry.register("custom_test")` and setting `strategy_name: "custom_test"` in `config.yaml` invokes the custom class without modifying `PickingOrderGenerator`.

