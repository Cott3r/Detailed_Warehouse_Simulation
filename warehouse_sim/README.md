# `warehouse_sim` — Detailed Warehouse Digital Twin & SCP Simulator

`warehouse_sim` is a continuous/discrete-event **Automated Case Picking (SCP) Warehouse Digital Twin** modeling pallet and tray material flows across five warehouse zones and four transport corridors:

1. **Zone 1 (`HIGH_BAY_RESERVE`)** — Homogeneous full and partial pallets.
2. **Zone 2 (`REPACKING`)** — Robot and worker depalletizing stations (`RPO`), connected via **Corridor A** (bi-directional pallets) and **Corridor B** (single-case trays).
3. **Zone 3 (`PICKING_RESERVE`)** — Finite-capacity single-case tray miniload buffer with live **Hours of Supply** (`HoS`) and `EMERALD`/`AMBER`/`CRIMSON` health monitoring.
4. **Zone 4 (`PICKING`)** — Robot picking/palletizing stations (`PIO`), connected via **Corridor C** (sequenced single-case trays).
5. **Zone 5 (`SHIPPING_BUFFER`)** — Completed multi-SKU outbound pallets via **Corridor D**, with SLA on-time tracking.

All simulation states persist to **SQLite (WAL mode)**, use deterministic `PCG64` PRNG streams and `uuid5` entity IDs across `1x`–`10,000x` speed multipliers, and support checkpointing, point-in-time rewind/replay, live FastAPI REST/WebSocket control (`warehouse_sim/backend/`), and a React/TypeScript Digital Twin HMI (`warehouse_sim/frontend/`).

---

## Quick Start (`./warehouse_sim/run.sh`)

### 1. First-Time Setup

From the repository root:

```bash
python3 -m venv warehouse_sim/.venv
warehouse_sim/.venv/bin/pip install -r warehouse_sim/requirements.txt
npm --prefix warehouse_sim/frontend install
```

### 2. Running the Stack

All launcher commands are exposed through `./warehouse_sim/run.sh` (executed from the repository root):

| Command | Description |
| :--- | :--- |
| `./warehouse_sim/run.sh` (or `ui`, `web`, `dev`) | Starts both the FastAPI backend and the React Vite frontend dev server together (stops both cleanly on `Ctrl+C`). |
| `./warehouse_sim/run.sh backend [UVICORN_ARGS...]` | Starts only the FastAPI backend (`uvicorn warehouse_sim.backend.main:app`). |
| `./warehouse_sim/run.sh frontend [VITE_ARGS...]` | Starts only the React Vite dev server (`npm --prefix warehouse_sim/frontend run dev`). |
| `./warehouse_sim/run.sh cli [MAIN_ARGS...]` | Runs the headless CLI (`warehouse_sim/main.py`). Supported flags: `--config`, `--speed` (`0.1`–`10000.0`), `--duration`, `--db`, `--demo-multi-state`, plus Section 5.1 export flags (`--export-yaml`, `--export-sim-time`, `--t-bucket-duration`, `--t-max`, `--safety-limit`, `--max-station-spread`, `--solver-strategy`, `--time-limit-seconds`, `--strict-deadline-mode`). |
| `./warehouse_sim/run.sh demo [MAIN_ARGS...]` | Runs `warehouse_sim/main.py --demo-multi-state` multi-profile isolation and rewind verification. |
| `./warehouse_sim/run.sh test [all\|backend\|frontend] [ARGS...]` | Runs backend `pytest`, frontend `vitest`, or both. |

**Environment Variables (`ui` / `backend` / `frontend`):**

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `BACKEND_HOST` | `127.0.0.1` | FastAPI Uvicorn bind host |
| `BACKEND_PORT` | `8000` | FastAPI Uvicorn port (`http://127.0.0.1:8000/docs`) |
| `FRONTEND_HOST` | `127.0.0.1` | Vite dev server bind host |
| `FRONTEND_PORT` | `3000` | Vite dev server port (`http://127.0.0.1:3000`) |

Examples:

```bash
./warehouse_sim/run.sh
./warehouse_sim/run.sh backend --reload
./warehouse_sim/run.sh cli --config warehouse_sim/config/default_warehouse.yaml --duration 3600 --speed 1000
./warehouse_sim/run.sh cli --config warehouse_sim/config/warehouse_10000_skus.yaml --duration 120 --export-yaml /tmp/repacking_t120.yaml --t-bucket-duration 15 --t-max 4
./warehouse_sim/run.sh demo --db sqlite:///:memory:
```

---

## Picking Order (PIO) Generation Modes (`v5.0`)

Profiles in `warehouse_sim/config/` (`default_warehouse.yaml`, `high_throughput_warehouse.yaml`) support both **statistical** and **exact** automatic wave generation under `pio_generator`, plus live runtime overrides from the UI and REST API.

### 1. Statistical Mode (Default & Backward Compatible)

Existing profiles without `v5.0` fields default to `auto_generate_pios: true`, `auto_mode: statistical`, and `auto_wave_batch_size: null` (auto-derived wave size). You can optionally fix wave batch sizes or disable auto-waves via `auto_generate_pios: false` (or legacy `custom_options.auto_generate_pios: false`):

```yaml
pio_generator:
  strategy_name: statistical_multi_sku   # or abc_velocity_weighted
  random_seed: 42
  avg_items_needed_per_order: 4.0
  sku_count_distribution: POISSON        # POISSON | NORMAL | FIXED
  avg_cases_per_item: 3.0
  cases_per_item_distribution: POISSON   # POISSON | NORMAL | UNIFORM | FIXED
  simultaneous_items_picked: 2
  order_arrival_interval_s: 180.0
  planned_start_lead_time_s: 600.0
  staging_slack_time_s: 1800.0
  target_outbound_cubature: CUB-EURO-PALLET-STD
  auto_generate_pios: true
  auto_wave_batch_size: 4                # optional explicit wave count (omit/null for auto)
  auto_mode: statistical
  custom_options: {}                     # legacy custom_options.auto_generate_pios also supported
```

### 2. Exact Repeat Mode (`exact_repeat`)

Repeats the configured `exact_orders` template batch on every `order_arrival_interval_s` tick (zero PRNG consumption):

```yaml
pio_generator:
  strategy_name: statistical_multi_sku
  avg_items_needed_per_order: 2.0
  order_arrival_interval_s: 120.0
  target_outbound_cubature: CUB-EURO-PALLET-STD
  auto_generate_pios: true
  auto_mode: exact_repeat
  exact_orders:
    - lines:
        - item_number: SKU-1001
          cases_needed: 4
        - item_number: SKU-1002
          cases_needed: 6
      simultaneous_items_picked: 2
      planned_start_lead_time_s: 300.0
      staging_slack_time_s: 900.0
```

### 3. Exact Wave Queue Mode (`exact_queue`)

Consumes a finite sequence of exact waves (`exact_wave_queue`) tracked by `exact_wave_cursor`. When the queue exhausts, `queue_exhausted_behavior` either halts automatic waves (`stop`, disabling `auto_generate_pios`) or switches to statistical waves (`fallback_statistical`):

```yaml
pio_generator:
  strategy_name: statistical_multi_sku
  avg_items_needed_per_order: 2.0
  order_arrival_interval_s: 120.0
  target_outbound_cubature: CUB-EURO-PALLET-STD
  auto_generate_pios: true
  auto_mode: exact_queue
  queue_exhausted_behavior: stop         # stop | fallback_statistical
  exact_wave_queue:
    - - lines:                           # Wave 1
          - item_number: SKU-1001
            cases_needed: 5
    - - lines:                           # Wave 2
          - item_number: SKU-1002
            cases_needed: 4
          - item_number: SKU-1003
            cases_needed: 2
```

### 4. Live REST, WebSocket & UI Controls

- **REST Endpoints (`warehouse_sim/backend/routes.py`):**
  - `GET /api/profiles` & `POST /api/profiles/load` — List profiles/saved states and initialize or resume a `SimulationState`.
  - `POST /api/simulation/{profile_id}/control` — `start`, `pause`, `resume`, `step`, `save_state`, `set_speed`, `rewind`, `restart`.
  - `GET /api/simulation/{profile_id}/orders/config` — Returns live `PIOGeneratorConfig`, `exact_wave_cursor`, `remaining_exact_waves`, `next_wave_sim_time`, `target_cubature`, and `available_items`.
  - `PUT /api/simulation/{profile_id}/orders/config` — Partial live update (`UpdatePIOConfigRequest` with `reschedule_pending_wave` / `reset_exact_wave_cursor`), persisted across checkpoints/rewinds and broadcast over WebSocket even while paused.
  - `POST /api/simulation/{profile_id}/orders/generate` — Immediate manual batch in `mode: "statistical"` (with optional strategy/distribution/timing overrides) or `mode: "exact"` (`exact_orders`).
  - `GET /api/simulation/{profile_id}/state`, `/timeline`, `/zones/{zone_id}`, `/orders/timeline`, `/entities/{entity_id}`.
- **WebSocket (`WS /ws/simulation/{profile_id}`):** Streams `~30 Hz` `WarehouseSnapshotPayload` updates while running, accepts `set_speed` / `pause` / `resume` / `start` / `step` / `scrub` / `live` frames, and immediately receives refreshed snapshots after `PUT /orders/config` or `POST /orders/generate` even while `PAUSED` or `INITIALIZED`.
- **React Digital Twin UI:** `ControlHeader` displays the `AUTO ON`/`AUTO OFF` toggle and live Auto-Wave status pill; `OrderGeneratorModal` provides both **Manual Batch** (`Statistical` with collapsible advanced overrides + `Exact Orders` builder) and **Automatic Waves** (`statistical`, `exact_repeat`, and `exact_queue` scheduling).

---

## External & Procedural SKU Catalogs (`v8.0`)

Warehouse profiles in `warehouse_sim/config/` decouple SKU definitions into external catalog files under `warehouse_sim/config/catalogs/` while preserving full backward compatibility for legacy profiles using inline `items:`.

- **External Catalog Reference (`item_catalog_file`):** Profiles point to a catalog file relative to the profile directory (or repository root), e.g.:
  - `warehouse_sim/config/default_warehouse.yaml` & `default_warehouse_zero_reserve.yaml` → `item_catalog_file: catalogs/default_warehouse_catalog.yaml`
  - `warehouse_sim/config/high_throughput_warehouse.yaml` → `item_catalog_file: catalogs/high_throughput_warehouse_catalog.yaml`
  - `warehouse_sim/config/warehouse_10000_skus.yaml` → `item_catalog_file: catalogs/warehouse_10000_skus_catalog.yaml`
- **Deterministic Procedural Generation (`procedural:`):** External catalog files support either an explicit `items:` list or a `procedural:` generator block (with `seed`, `total_skus`, `sku_prefix`, `start_index`, `sku_zero_pad`, `pkv_prefix`, `max_total_initial_reserve_cases`, and weighted/count-based `archetypes` specifying `[min, max]` cubature, pallet-layer, High Bay pallet, Picking Reserve, and robot-compatibility ranges). Isolated `PCG64` streams and Hamilton largest-remainder apportionment deterministically scale to `10,000+` valid SKUs without per-item YAML boilerplate, while persisted database `config_yaml` retains compact `procedural_catalog:` specs.
- **Scalable API & UI Endpoints (`10,000+` SKUs):**
  - `GET /api/simulation/{profile_id}/catalog` — Server-side SKU catalog search and pagination (`?q=`, `?abc_class=A|B|C`, `?limit=50`, `?offset=0`).
  - `GET /api/simulation/{profile_id}/statistics` — Bounded point-in-time and time-series statistics supporting `?skus=` (repeated or comma-separated arbitrary SKU lookup) and `?top_n=` (capped Top-N per-SKU breakdowns for large catalogs).

---

## Section 5.1 Repacking Optimization YAML Export (`v8.0`)

`warehouse_sim` exports live or historical replay warehouse state into `.yaml` files directly compatible with `./simplified_warehouse_sim` (`warehouse_solver_interface_requirements.md` Section 5.1 inbound format).

- **Section 5.1 Domain Mapping:**
  - `run_metadata` (`run_id`, `solver_strategy`, `time_limit_seconds`)
  - `horizon` (`t_bucket_duration` in minutes, `t_max` discrete buckets `1..200`)
  - `warehouse_config` (`total_capacity_s`, `safety_limit_s_lim`, `max_stations_a`, `max_station_spread_z_delta`)
  - `policy` (`objective_weights` `[w1, w2, w3, w4]`, `alpha_1_normal_penalty`, `alpha_2_safety_penalty`, `strict_deadline_mode`)
  - Per-item `items` (`max_pallets_per_bucket_k` from High Bay pallet inventory, `cases_per_pallet_cpp`, `cases_per_layer_cpl`, `initial_inventory_i0` from Zone 3 SCP reserve cases, bucketed unfulfilled `pio_demand_o`, and combined station repacking + amortized High Bay/Picking Reserve travel time `layer_proc_time_l` in minutes; optional derived fields `layers_per_pallet_lpp`, `cumulative_demand_co`, and `pre_replenishment_net_stock_ns_pre` when `include_derived_fields=true`)
- **Headless CLI (`warehouse_sim/main.py`):**
  - `--export-yaml PATH`, `--export-sim-time SECONDS` (omit for live `sim_time`, set for historical replay), `--t-bucket-duration MINUTES`, `--t-max BUCKETS`, `--safety-limit TRAYS`, `--max-station-spread STATIONS`, `--solver-strategy NAME`, `--time-limit-seconds SECONDS`, `--strict-deadline-mode`, and `--duration 0` (immediate genesis export when `--export-yaml` is provided).
  - Programmatic Python access via `SimulationManager.build_repacking_optimization_inbound(...)` and `SimulationManager.export_repacking_optimization_yaml(...)` additionally supports `demand_time_basis`, `include_derived_fields`, `only_active_items`, `objective_weights`, `alpha_1_normal_penalty`, `alpha_2_safety_penalty`, and `run_id`.
- **FastAPI REST Download Endpoints (`warehouse_sim/backend/routes.py`):**
  - `GET /api/simulation/{profile_id}/export` and `GET /api/simulation/{profile_id}/export/repacking.yaml` return downloadable `application/x-yaml` attachments (`Content-Disposition: attachment; filename="..."`) supporting `state_id`, historical `?sim_time=`, `t_bucket_duration`, `t_max`, `safety_limit_s_lim`, `max_station_spread_z_delta`, `solver_strategy`, `time_limit_seconds`, `run_id`, `objective_weights` or `w1`..`w4`, `alpha_1_normal_penalty`, `alpha_2_safety_penalty`, `strict_deadline_mode`, `demand_time_basis` (`planned_start_time` | `latest_finish_time` | `planned_finish_time`), `include_derived_fields`, and `only_active_items`.
- **React Digital Twin UI (`ExportRepackingModal`):**
  - Accessible from the **`Export YAML`** button in both `ControlHeader` and `ReplayTimeline` (automatically targeting live state in `LIVE` mode or the scrubbed timestamp in `REPLAY` mode) with interactive horizon, capacity/spread, objective weight/penalty, `demand_time_basis`, `only_active_items`, and `include_derived_fields` controls plus instant `.yaml` browser download.

---

## Verification Commands

- **Backend & Core `pytest` Suite** *(note: running the full `warehouse_sim/tests` suite takes >15 minutes; use targeted test files during fast iteration)*:
  ```bash
  warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v
  ```
  Targeted fast examples:
  ```bash
  warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_api_pio_orders.py -v
  warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_item_catalog.py warehouse_sim/tests/test_repacking_export_service.py warehouse_sim/tests/test_repacking_export_api.py warehouse_sim/tests/test_repacking_export_cli.py -v
  ```
- **Frontend TypeScript, Vitest & Vite Build Gate** (`tsc --noEmit && vitest run && vite build`):
  ```bash
  npm --prefix warehouse_sim/frontend run verify
  ```
- **CLI Multi-State Isolation & Determinism Smoke Check:**
  ```bash
  warehouse_sim/.venv/bin/python warehouse_sim/main.py --demo-multi-state --db sqlite:///:memory:
  ```

---

## Architecture & Specification Documentation

Full system specifications live in `../Documentation/`:

- [Master Specification Overview](../Documentation/README.md)
- [01 — Domain Models & SQLite Persistence](../Documentation/01_Domain_Models_and_Persistence.md)
- [02 — Configuration & YAML Profiles](../Documentation/02_Configuration_and_Profiles.md)
- [03 — Picking Order (PIO) Generator](../Documentation/03_Picking_Order_Generator.md)
- [04 — Simulation Clock, Scheduler & Engine](../Documentation/04_Simulation_Clock_and_Engine.md)
- [05 — Service Layer (`SimulationManager`) & CLI](../Documentation/05_Service_Layer_and_CLI.md)
- [06 — Historical Replay Recorder & FastAPI Backend](../Documentation/06_Historical_Replay_and_FastAPI_Backend.md)
- [07 — React Frontend & Visualization](../Documentation/07_React_Frontend_and_Visualization.md)
