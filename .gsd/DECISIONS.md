# DECISIONS.md — Architecture Decision Records

| ID | Date | Decision | Rationale |
|----|------|----------|-----------|
| ADR-01 | 2026-11-13 | Scope v1.0 to Simulation Core + CLI + PIO Generator (Docs 01–05); defer FastAPI backend & React frontend (Docs 06–07) to v2.0 | Keeps v1.0 focused on deterministic simulation core and CLI verification |
| ADR-02 | 2026-11-13 | Place all v1.0 code under `warehouse_sim/` (`src/`, `config/`, `tests/`, `data/`, `main.py`, `.venv/`) | Clean separation for future `warehouse_sim/backend/` and `warehouse_sim/frontend/` |
| ADR-03 | 2026-11-13 | Defer `MovementLog`, `TelemetrySample`, and `MovementRecorder` to v2.0 | Avoids unused replay tables in v1.0 schema |
| ADR-04 | 2026-11-13 | Treat `10,000x` speed as a performance goal rather than a hard pass/fail limit | Ensures determinism and SQLite durability are never compromised for wall-clock timing |
| ADR-05 | 2026-11-13 | On `HIGH_BAY_STOCKOUT`, transition `PIO` to `OrderStatus.BLOCKED`; skip auto-replenishment in v1.0 | Simplifies v1.0 inventory boundary while preserving explicit stockout state |
| ADR-06 | 2026-11-13 | Default SQLite database path to `warehouse_sim/data/warehouse_sim.db` | Consistent persistence location for CLI and tests |

## Phase 1 Decisions

**Date:** 2026-11-13

### Scope
- Include v1.0 domain models in `models.py` (omitting `MovementLog` and `TelemetrySample` until v2.0).
- Rename `Station` in `models.py` to `RepackingStation` (representing stations where storage gets filled with items from High Bay pallets; supports `station_type` for `REPACKING` / `PICKING`).
- Populate `default_warehouse.yaml` (5–10 sample SKUs) and `high_throughput_warehouse.yaml` (15–20 sample SKUs) matching `02_Configuration_and_Profiles.md` profile parameters.

### Approach
- **Chose:** Option A — SQLModel/ORM-driven cloning in `StateRepository` for `create_checkpoint()` and `restore_checkpoint_into_active()` with deterministic `uuid5` remapping inside atomic `BEGIN IMMEDIATE` transactions.
- **Reason:** Cleanly preserves exact original `active_state_id` UUIDs on restore and keeps foreign-key ordering explicit.
- **State Digest:** `compute_state_digest(state_id)` hashes a canonical, deterministically sorted JSON serialization (SHA-256) of `sim_time`, `rng_state_json`, sequence counters, and all persistent simulation entities/events.

### Constraints
- `DatabaseManager` must enable `PRAGMA foreign_keys=ON`, `PRAGMA journal_mode=WAL`, and `PRAGMA busy_timeout=5000` on every SQLite connection so `ON DELETE CASCADE` works reliably.
- `warehouse_sim/.venv` on Python 3.13 with `pytest` and compatible modern package versions (`numpy>=2.1`, `sqlmodel`, `sqlalchemy>=2.0`, `pydantic>=2.6`, `pyyaml`, `rich`).

## Phase 2 Decisions

**Date:** 2026-11-13

### Scope
- Built-in strategy names follow the YAML configuration profiles: `"statistical_multi_sku"` (`StatisticalMultiSKUStrategy`) and `"abc_velocity_weighted"` (`ABCVelocityWeightedStrategy`).

### Approach
- **Cubature Overflow Default (Option A — Split):** When a sampled order exceeds the target outbound `LoadingUnitCubature` (`max_load_volume_m3` or `max_weight_kg`), default to splitting overflow cases into companion pallet `PIO`s so all sampled case demand is preserved (configurable via `custom_options.cubature_overflow_mode = "split" | "cap"`).
- **Pack-Pattern Line Sorting & Sequence Indexing:** Keep `sequence_index` (`0..k-1`) as the DB column on `PickingOrderLine`, expose a 1-based `@property line_sequence` (`sequence_index + 1`), and use `(-round(density, 6), -round(layer_weight, 6), -round(case_volume_m3, 6), item_number)` as the canonical pack-pattern sort key.
- **Wave Sizing from `simultaneous_items_picked` (Option B):** When `generate_orders(context, batch_size=None)` is called without an explicit `batch_size`, compute `batch_size = max(1, round(config.simultaneous_items_picked / config.avg_items_needed_per_order))`.

### Constraints
- All PRNG draws must use `numpy.random.Generator(numpy.random.PCG64(seed))` after canonically sorting `available_items` by `item_number ASC` and `PackagingVersion`s by `version_code ASC`.

## Phase 3 Decisions

**Date:** 2026-11-13

### Scope
- Include a reusable `StateBootstrapper` (`warehouse_sim/src/simulation/bootstrap.py` / `initialize_state_from_config()`) in Phase 3 to seed `StorageArea`s, `RepackingStation`s, `LoadingAid`s, `LoadingUnitCubature`s, `Item`s, `PackagingVersion`s, initial `HIGH_BAY_RESERVE` pallets, initial `PICKING_RESERVE` trays, initial scheduled events, and the `t = 0.0` `GENESIS` checkpoint from `WarehouseConfig`. Phase 4 `SimulationManager.create_state()` will delegate to it.

### Approach
- **Pallet Robot-Compatibility Assignment:** When seeding `HIGH_BAY_RESERVE` pallets, treat `pkv.robot_depalletizable is False` as `is_robot_compatible = False`, `pkv.robot_depalletizable is True` as `is_robot_compatible = True`, and `pkv.robot_depalletizable is None` as sampled deterministically via `PCG64` (`rng.random() < config.stations.global_robot_compatibility_rate`).
- **Busy ROBOT vs. Idle WORKER Station Exclusivity:** Enforce strict `<= 1` active order per station (`is_busy == False` and no inbound assigned order). When a robot-compatible `RPO` is ready and all `ROBOT` repacking stations are busy while a `WORKER` station is idle, `select_repacking_station()` returns `None` (holding the `RPO` in `PLANNED` for the `ROBOT`) as long as the earliest busy `ROBOT`'s projected completion satisfies `rpo.latest_finish_time`; it falls back to an idle `WORKER` only if waiting for the `ROBOT` would violate `rpo.latest_finish_time`.
- **Automatic PIO Wave Arrivals & EDD Deadlock Prevention:** `SCPEngine` schedules recurring `PIO_WAVE_ARRIVAL` events every `order_arrival_interval_s` by default (toggleable via `custom_options["auto_generate_pios"]` or engine constructor flag). `SCPScheduler` scans `PIO`s in EDD order `(planned_start_time, latest_finish_time, pio_number)` and reserves the head-of-line `PIO`'s remaining unallocated deficit `D_head` in `PICKING_RESERVE` capacity (`C_free`) so subsequent `PIO`s cannot consume the final tray slots and deadlock the earliest-due `PIO`.

### Constraints
- All `SimEvent` timestamps must be quantized with `round(sim_time, 6)` and ordered strictly by `(sim_time, priority, sequence_id)` using monotonic `SimulationState.next_event_seq`.
- Pending heap events must be persisted in `SimulationEventRecord` on checkpoints, `pause()`, `run_slice()` batch commits, and restored identically on `rewind_to_time()` and `restart_from_genesis()`.


