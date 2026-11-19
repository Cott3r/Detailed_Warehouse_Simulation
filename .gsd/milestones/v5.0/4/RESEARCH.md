# Phase 4 Research: End-to-End Verification & Documentation (`v5.0`)

**Researched:** 2026-11-19  
**Phase Goal:** Verify backward compatibility with existing profiles, run the full `warehouse_sim` `pytest` suite and frontend `tsc`/`vitest`/`vite build` checks, validate checkpoint/rewind determinism under dynamic config updates, and document the new capabilities (`.gsd/ROADMAP.md:32-34`, `.gsd/REQUIREMENTS.md:45-53`).

---

## 1. Existing Documentation Inventory & Section Mapping

### 1.1 `warehouse_sim/` Internal Docs
- `warehouse_sim/` contains **no** Markdown documentation files (`find warehouse_sim -maxdepth 3 -name "*.md"` returned 0 `.md` files).
- Operational documentation inside `warehouse_sim/` is limited to CLI help/runner usage in `warehouse_sim/run.sh:17-47` and Python/TypeScript source docstrings.

### 1.2 `Documentation/` Specification Suite (8 Files)
All architectural and specification documentation lives in `Documentation/` and currently reflects **pre-`v5.0`** (`v1.0`–`v3.0`) contracts:

| File | Relevant Sections | Current Coverage vs. `v5.0` Gaps |
| :--- | :--- | :--- |
| `Documentation/README.md` | Overview & component map (`:1-42`), directory layout (`:43-95`), determinism/rewind rules (`:101-118`) | Lists legacy `scp_warehouse_sim/` and `src/api/` paths (`:47-61`); mentions only statistical `PickingOrderGenerator` (`:21, 27`). Needs updated `warehouse_sim/backend/` / `frontend/src/components/orders/` structure and `v5.0` modifiable/exact PIO capabilities. |
| `Documentation/01_Domain_Models_and_Persistence.md` | `SimulationState` schema (`:67`), `StateRepository.compute_state_digest()` (`:132-134`), PRNG/checkpoint rules (`:136-160`) | `SimulationState` table (`:67`) omits `pio_config_json` and `exact_wave_cursor` (`warehouse_sim/src/models.py:136-137`) and legacy `ALTER TABLE` migration + canonical digest inclusion (`warehouse_sim/src/database.py:100-110, 538-539, 654-655, 964-993`). |
| `Documentation/02_Configuration_and_Profiles.md` | `PIOGeneratorConfig` schema (`:108-121`), reference profile table (`:136-154`), cross-field validation (`:155-158`) | `PIOGeneratorConfig` (`:108-121`) lacks `ExactOrderLineSpec`, `ExactOrderSpec`, `auto_generate_pios`, `auto_wave_batch_size`, `auto_mode`, `exact_orders`, `exact_wave_queue`, `queue_exhausted_behavior`, legacy `custom_options['auto_generate_pios']` sync, and Rule 5 exact-order SKU/cubature validation (`warehouse_sim/src/config_schema.py:138-221, 314-349`). |
| `Documentation/03_Picking_Order_Generator.md` | Strategy registry & `StatisticalMultiSKUStrategy` / `ABCVelocityWeightedStrategy` (`:1-124`) | Dedicated PIO spec; omits `ExactOrderStrategy` (`exact_orders` / `exact` aliases), zero-PRNG-consumption invariant, `generate_exact_orders()`, `generate_wave()` (`exact_repeat`, `exact_queue` with `stop` / `fallback_statistical`), and explicit `auto_wave_batch_size` (`warehouse_sim/src/generators/pio_generator.py:395-404, 549-899`). |
| `Documentation/04_Simulation_Clock_and_Engine.md` | Event types (`:57-62`), virtual-time scheduling (`:126`), HoS demand (`:153-155`) | Does not document `SCPEngine.update_pio_config()`, live single-`PIO_WAVE_ARRIVAL` rescheduling, queue exhaustion disabling `auto_generate_pios`, or `pio_config_json` / `exact_wave_cursor` checkpoint & rewind rebuild (`warehouse_sim/src/simulation/engine.py:286-347, 1148-1261`). |
| `Documentation/05_Service_Layer_and_CLI.md` | `SimulationManager` facade (`:123-193`, specifically `trigger_pio_batch` at `:186-189`) | Pre-`v5.0`: lacks `PIOConfigSnapshot`, `AvailableCatalogItemDTO`, `TargetCubatureSummaryDTO`, `get_pio_config()`, `update_pio_config()`, `_sync_config_from_engine()`, and extended `trigger_pio_batch()` parameters (`warehouse_sim/src/services/sim_service.py:185-212, 878-1287`). |
| `Documentation/06_Historical_Replay_and_FastAPI_Backend.md` | REST API table (`:243-254`, `POST /orders/generate` at `:250`), WebSocket (`:255-263`) | Pre-`v5.0`: lacks `GET /api/simulation/{profile_id}/orders/config`, `PUT /api/simulation/{profile_id}/orders/config`, `PIOConfigResponse`, `UpdatePIOConfigRequest`, extended `GenerateOrdersRequest`, HTTP `404`/`422` mappings (`warehouse_sim/backend/routes.py:159-286`, `warehouse_sim/backend/schemas.py:70-318`), and WS snapshot broadcast on `PUT /orders/config` and `POST /orders/generate` (`warehouse_sim/backend/runtime.py:241-299`). |
| `Documentation/07_React_Frontend_and_Visualization.md` | `useSimStore` (`:200-216`), `ControlHeader` (`:221-227`), `OrderGeneratorModal.tsx` (`:268-270`) | `OrderGeneratorModal` (`:268-270`) describes only the 4-input statistical modal; `ControlHeader` (`:221-227`) omits the Auto-Wave status pill/toggle/wave-crossing refresh; `useSimStore` (`:214-215`) omits `ordersConfig`, `orderModalTab`, `fetchOrdersConfig()`, and `updateOrdersConfig()` (`warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx:69-1019`, `AutoWaveConfigPanel.tsx`, `ExactOrdersEditor.tsx`, `ControlHeader.tsx:65-118`, `useSimStore.ts`). |

---

## 2. YAML Profiles, Config Loaders & Backward-Compatibility Coverage

### 2.1 Existing YAML Profiles & Config Loaders
- **YAML Profiles (`warehouse_sim/config/`):**
  - `warehouse_sim/config/default_warehouse.yaml:1-215` — Baseline 8-SKU profile (`default_warehouse`), `pio_generator` (`:203-215`) specifies `strategy_name: statistical_multi_sku`, `random_seed: 42`, `avg_items_needed_per_order: 4.0`, `sku_count_distribution: POISSON`, `avg_cases_per_item: 3.0`, `cases_per_item_distribution: POISSON`, `simultaneous_items_picked: 2`, `order_arrival_interval_s: 180.0`, `planned_start_lead_time_s: 600.0`, `staging_slack_time_s: 1800.0`, `target_outbound_cubature: CUB-EURO-PALLET-STD`, `custom_options: {}`. Does **not** specify any `v5.0` fields (tests pure default backward compatibility).
  - `warehouse_sim/config/high_throughput_warehouse.yaml:1-385` — Stress-test 18-SKU profile (`high_throughput_warehouse`), `pio_generator` (`:373-385`) specifies `avg_items_needed_per_order: 8.0`, `avg_cases_per_item: 5.0`, `simultaneous_items_picked: 6`, `order_arrival_interval_s: 30.0`, `custom_options: {}`.
- **Config Loaders:**
  - `load_warehouse_config(yaml_path)` in `warehouse_sim/src/config_schema.py:383-395` reads YAML with `yaml.safe_load` and validates via `WarehouseConfig.model_validate(data)`.
  - `SimulationManager.load_config(yaml_path)` in `warehouse_sim/src/services/sim_service.py:484-509` calls `load_warehouse_config()`, stores `raw_yaml` + SHA-256 hash into `SimulationProfile`, and `create_state()` / `resume_state()` (`:527, 597`) re-parse `WarehouseConfig.model_validate(yaml.safe_load(profile.config_yaml))`.
  - `RunnerRegistry` in `warehouse_sim/backend/runtime.py` discovers `*.yaml` in `config_dir` (`warehouse_sim/config/`) and loads via `SimulationManager.load_config()`.

### 2.2 What Is Already Tested vs. Untested
- **Tested:**
  - `warehouse_sim/tests/test_config_schema.py:206-233` (`test_reference_profiles_default_warehouse`, `test_reference_profiles_high_throughput_warehouse`) verify both reference YAML files load cleanly via `load_warehouse_config()`.
  - `test_config_schema.py:264-328` verify `PIOGeneratorConfig` backward-compatibility defaults (on `default_warehouse.yaml`) and `custom_options['auto_generate_pios']` sync (`bool` and string `"false"`).
  - `test_config_schema.py:330-488` verify `ExactOrderLineSpec`, `ExactOrderSpec`, `auto_mode` (`exact_repeat`/`exact_queue`), empty inner wave rejection, unknown SKU, and single-case weight/volume cubature overflow using **in-memory Python dicts** (`make_valid_config_dict()`).
  - `warehouse_sim/tests/test_simulation_bootstrap.py:31-251, 309-350` verify bootstrapping `default_warehouse.yaml`, `high_throughput_warehouse.yaml`, and `auto_generate_pios=False` (`direct_field` and `custom_options`).
  - `warehouse_sim/tests/test_e2e_determinism.py:31-279` verify multi-profile isolation, `10x` vs `10000x` determinism, rewind/genesis restart, and `high_throughput_warehouse` 1-hour run (using statistical defaults).
- **Untested / Gaps:**
  1. **Actual YAML file loading of `v5.0` exact/queued PIO profiles:** No test writes a YAML file containing `auto_mode: exact_repeat` + `exact_orders` or `auto_mode: exact_queue` + `exact_wave_queue` + `auto_wave_batch_size` / `auto_generate_pios: false` and loads it end-to-end through `load_warehouse_config()` -> `SimulationManager.load_config()` -> `create_state()` -> `SCPEngine` / FastAPI `create_app(config_dir=...)` (`POST /api/profiles/load` + `GET /api/simulation/{profile_id}/orders/config` + stepping through waves). Note that `test_config_schema.py:426-488` uses `WarehouseConfig.model_validate(dict)` directly rather than `yaml.safe_load` / `load_warehouse_config(tmp_path / "*.yaml")`.
  2. **Legacy `custom_options['auto_generate_pios']: false` in YAML -> FastAPI `/orders/config`:** Tested in `test_simulation_bootstrap.py:310` at the bootstrap layer, but not via YAML profile -> `SimulationManager.load_config()` -> `POST /api/profiles/load` -> `GET /orders/config`.
  3. **Cross-milestone regression check on untouched profiles:** Existing `default_warehouse.yaml` and `high_throughput_warehouse.yaml` deterministic digest parity under `v5.0` hasn't yet been executed in a **single full `pytest` run** in Phase 4 (Phase 1 ran 15 files = 231 tests; Phase 2 ran 12 files = 245 tests; neither ran all 22 test files together in one pass — e.g., `test_e2e_determinism.py` and `test_recorder.py` were not in Phase 2's 12-file run, and `test_cli.py` took 453s in Phase 1 before Phase 2).

---

## 3. Existing `pytest` Test Files & Cross-Layer / Edge-Case Gaps

### 3.1 Existing `pytest` Inventory (`warehouse_sim/tests/` — 22 Test Files)
| Category | Files | Highlights |
| :--- | :--- | :--- |
| **Core / Persistence** | `test_config_schema.py`, `test_models.py`, `test_replay_models.py`, `test_state_repository.py` | Schema validation, SQLite WAL/cascades, `pio_config_json` & `exact_wave_cursor` clone/restore/digest/ALTER migration (`test_state_repository.py:488-548`). |
| **Generator / Clock / Scheduler / Engine** | `test_pio_generator.py`, `test_simulation_clock.py`, `test_simulation_scheduler.py`, `test_simulation_bootstrap.py`, `test_simulation_engine.py`, `test_corridor_lanes.py` | Statistical & `ExactOrderStrategy`, `auto_wave_batch_size`, `generate_wave()` (`exact_repeat`, `exact_queue` stop/fallback), live `update_pio_config()` wave rescheduling without duplicates (`test_simulation_engine.py:915-1170`). |
| **Determinism & Replay** | `test_engine_rewind_determinism.py`, `test_recorder.py`, `test_engine_recorder_integration.py`, `test_e2e_determinism.py` | `test_checkpoint_revert_determinism_after_live_pio_update` (`:1050`), `test_rewind_to_time_determinism_under_exact_queue_and_interval_change` (`:1127`), `test_restart_from_genesis_restores_initial_pio_config_and_cursor` (`:1190`). |
| **Service Layer & CLI** | `test_sim_service.py`, `test_sim_service_recorder.py`, `test_sim_service_pio_config.py`, `test_cli.py` | `get_pio_config()`, `update_pio_config()`, extended `trigger_pio_batch()`, `_config` sync across `revert_to_checkpoint` / `rewind_to_time` / `restart_state` (`test_sim_service_pio_config.py:588-759`). |
| **FastAPI Backend & E2E** | `test_backend_schemas.py`, `test_api_routes.py`, `test_api_websocket.py`, `test_api_pio_orders.py`, `test_e2e_digital_twin.py` | `GET`/`PUT /orders/config`, `POST /orders/generate` (statistical + exact), `exact_queue` exhaustion/reset, WS broadcast while paused/initialized (`test_api_pio_orders.py:1-692`). |

### 3.2 Identified Cross-Layer & Edge-Case Test Gaps
Inspection of `test_e2e_*.py`, `test_cli.py`, `test_api_pio_orders.py`, and `test_sim_service_pio_config.py` reveals the following gaps:

1. **FastAPI E2E `checkpoint + rewind_to_time(> 0) + restart_state` under dynamic PIO config updates (`test_api_pio_orders.py` / `test_e2e_digital_twin.py`):**
   - `grep -rn "orders/config\|exact_orders\|exact_wave_queue" warehouse_sim/tests/test_e2e_*.py warehouse_sim/tests/test_cli.py` returned **0 matches**.
   - `test_api_pio_orders.py:293-351` (`test_put_orders_config_rewind_and_restart_parity`) only calls `POST /control` `rewind` to `target_sim_time: 0.0` (which hits the `t == 0.0` GENESIS shortcut rather than restoring a mid-run checkpoint and replaying events forward!).
   - `test_sim_service_pio_config.py:681-759` calls `rewind_to_time(25.0)` *before* the `t=50s` config change, whereas `test_engine_rewind_determinism.py:1127` tests mid-run replay *after* a live `exact_queue` + interval update only at the `SCPEngine` layer.
   - **Gap:** No `SimulationManager` or FastAPI E2E test saves a `MANUAL` checkpoint *after* a live `PUT /orders/config` (e.g., `exact_queue` mid-cursor + changed `order_arrival_interval_s`), advances across another wave/exhaustion and further `PUT /orders/config` mutation, calls `rewind` to an intermediate `target_sim_time > ckpt_time` (forcing checkpoint restore + deterministic event replay of exact waves under the checkpointed `pio_config_json` and `exact_wave_cursor`), verifies `GET /orders/config`, `GET /orders/timeline`, `GET /state`, and `state_digest` match a clean forward run, and then verifies `restart` restores GENESIS `pio_config_json` + `cursor=0`.
2. **YAML `exact_orders` / `exact_wave_queue` / `auto_generate_pios: false` End-to-End Loading:**
   - **Gap:** No test loads a temporary `.yaml` profile containing `pio_generator.auto_mode: exact_repeat` or `exact_queue` (with `exact_orders` / `exact_wave_queue`, `auto_wave_batch_size`, or `custom_options: {auto_generate_pios: false}`) via `load_warehouse_config()` and FastAPI `create_app(config_dir=...)` -> `POST /api/profiles/load` -> `GET /orders/config` -> stepping & verifying generated PIO lines and entity details.
3. **Cross-Layer Multi-Layer Flow & Physical Execution of Exact / Manual Orders:**
   - Existing `test_api_pio_orders.py` checks `orders/timeline` count and `entities/{pio_number}` lines right after generation, and `test_e2e_digital_twin.py` checks full physical flow (`RPO` -> `Corridor B` -> `Picking Reserve` -> `Corridor C` -> `Picking Station` -> `Shipping Buffer`) only for default statistical orders.
   - **Gap:** No FastAPI E2E test runs an exact-mode `PUT /orders/config` or `POST /orders/generate` (`mode: "exact"`) batch through full physical material execution (repacking -> reserve -> picking -> shipping buffer) alongside `LIVE` WebSocket streaming / `REPLAY` scrubbing (`GET /state?sim_time=...`) and `GET /orders/timeline` to confirm zero scheduler/recorder regressions for exact orders.
4. **Live Browser / Full-Stack Interactive Smoke Verification:**
   - Noted in `.gsd/phases/3/VERIFICATION.md:70-75`: browser visual/interactive verification of `ControlHeader` Auto-Wave pill + `OrderGeneratorModal` against a running FastAPI + Vite dev server is deferred to Phase 4 (can be automated or smoke-checked if Playwright/browser or curl+uvicorn+vite verification is used, or documented clearly).

---

## 4. Exact Verification Commands & `AGENTS.md` Runtime Constraints

### 4.1 `AGENTS.md` Rules
From `AGENTS.md:1-6`:
- **Never poll background tasks:** When a command/test suite runs in the background, do **not** repeatedly call `manage_task(Action="status")`; end the turn and wait for the automatic completion notification.
- **Full `pytest` runtime:** Running the full `warehouse_sim/.venv/bin/pytest` suite takes **more than 15 minutes** (observed `test_cli.py` + `test_sim_service_recorder.py` alone took `453.22s` in `.gsd/phases/1/VERIFICATION.md:72`). Prefer targeted test files during iterative development, and when running the full suite in the background, wait for the completion notification without polling, timing out, or killing it prematurely.

### 4.2 Exact Stack Verification Commands
1. **Full Backend & Core `pytest` Suite (`warehouse_sim/run.sh:9, 190-192`):**
   ```bash
   warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v
   ```
   *(Or via `./warehouse_sim/run.sh test backend`, which invokes `warehouse_sim/.venv/bin/pytest warehouse_sim/tests`.)*
2. **Frontend TypeScript, Vitest & Vite Production Build (`warehouse_sim/frontend/package.json:6-14`, `.gsd/phases/3/VERIFICATION.md:66-68`):**
   - Combined gate (`tsc --noEmit && vitest run && vite build`):
     ```bash
     npm --prefix warehouse_sim/frontend run verify
     ```
   - Individual commands:
     - TypeScript check: `./warehouse_sim/frontend/node_modules/.bin/tsc -p warehouse_sim/frontend/tsconfig.json --noEmit`
     - Vitest suite: `npm --prefix warehouse_sim/frontend test` (`vitest run`)
     - Vite production build: `npm --prefix warehouse_sim/frontend run build` (`tsc && vite build`)
3. **CLI Multi-State Demo Smoke Check (`warehouse_sim/run.sh:178-181`):**
   ```bash
   warehouse_sim/.venv/bin/python warehouse_sim/main.py --demo-multi-state --db sqlite:///:memory:
   ```

---

## 5. Recommendations for Phase 4 Planning

1. **Add Targeted E2E & YAML Parity Tests (before full suite run):**
   - Add a YAML-backed exact/queued profile loading test (`load_warehouse_config()` + FastAPI `create_app(config_dir=tmp_path)` + `POST /api/profiles/load` + `GET /orders/config` + wave stepping, plus `custom_options: {auto_generate_pios: false}` YAML backward compatibility).
   - Add a FastAPI E2E test covering: live `PUT /orders/config` (`exact_queue` + changed `order_arrival_interval_s`) -> `save_state` checkpoint -> step past waves/exhaustion + second `PUT /orders/config` -> `rewind` to mid-checkpoint timestamp (`target_sim_time > ckpt_time`) asserting bit-for-bit `state_digest` parity with a fresh forward run, `exact_wave_cursor`, `next_wave_sim_time`, and `orders/timeline`, followed by `restart` back to GENESIS -> and physical completion (`RPO`/`PIO`/`TPO`) + `REPLAY` scrub consistency.
   - Verify `default_warehouse.yaml` and `high_throughput_warehouse.yaml` backward compatibility (zero regressions in schema parsing, bootstrap, and determinism).
2. **Update Documentation (`Documentation/` and optionally `warehouse_sim/README.md`):**
   - Update `Documentation/01` through `07` + `Documentation/README.md` (specifically `01` `SimulationState` columns/digest, `02` `PIOGeneratorConfig` + `ExactOrderSpec` + YAML examples, `03` `ExactOrderStrategy` + `generate_wave()` + `auto_wave_batch_size`, `04` `SCPEngine.update_pio_config()`, `05` `SimulationManager` new methods/DTOs, `06` `GET`/`PUT /orders/config` + extended `POST /orders/generate` + WS broadcasts, `07` `OrderGeneratorModal` + `AutoWaveConfigPanel` + `ExactOrdersEditor` + `ControlHeader` auto-wave controls + `useSimStore`).
   - Consider adding a concise `warehouse_sim/README.md` summarizing how to run (`./warehouse_sim/run.sh`), configure YAML profiles (`statistical`, `exact_repeat`, `exact_queue`), use the REST API, and run tests.
3. **Final Full-Stack Verification Gate:**
   - Run `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`).
   - Run the full `warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v` suite in the background (without polling, per `AGENTS.md`) and verify 100% pass with 0 failures/skips.
   - Check `git status` to ensure no unintended runtime DB artifacts are committed.
