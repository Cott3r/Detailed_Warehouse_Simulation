# Phase 2 Research — FastAPI REST + WebSocket Backend (Level 2)

Paths relative to `warehouse_sim/` unless stated. Line refs are `file:line`.

## Q1. Public APIs the backend must call

### SimulationManager (`src/services/sim_service.py`)
- **One manager = ONE active state** (`_active_state_id`, `_engine`, `_config`, single `_cached_snapshot`) (sim_service.py:252-258). Therefore "per-profile runner" = one `SimulationManager` instance per loaded profile/state. Sharing one manager across profiles would swap state on `create_state`/`resume_state` (:441-478, :504-540).
- `__init__(db_url: str|Path|None=None)` builds own `DatabaseManager` + `create_db_and_tables()`, `RLock`, `MovementRecorder` at `self.recorder` (:243-258). Pass the same file DB URL to each manager (multi-profile isolation by `state_id`); `:memory:` URLs would be isolated per manager (tests).
- Exceptions (all `DomainError`): `StateNotFoundError`, `CheckpointNotFoundError`, `SimulationStateConflictError`, `ProfileNotFoundError` (:51-63) → map to 404/404/409/404.

| Method | Signature → return | Notes |
|---|---|---|
| load_config | `(yaml_path) -> WarehouseConfig` (:406) | validates YAML, upserts `SimulationProfile` row by `profile_name` (sets `self._config`) |
| create_state | `(profile_name, state_name, master_seed=None, state_id=None) -> StateSummaryDTO` (:433) | pauses if running; seeds, GENESIS ckpt; builds engine + caches metrics/snapshot(LIVE). Requires profile row exist (load_config first) |
| resume_state | `(state_id: UUID) -> StateSummaryDTO` (:504) | pauses first; rebuilds engine |
| list_states | `(profile_name=None) -> list[StateSummaryDTO]` (:542) | excludes checkpoint snapshots |
| list_checkpoints | `(state_id=None) -> list[CheckpointSummaryDTO]` (:567) | |
| save_state | `(checkpoint_name=None) -> CheckpointSummaryDTO` (:480) | → control `save_state` |
| set_speed | `(multiplier) -> StateSummaryDTO` (:665) | ValueError outside [0.1, 10000] (→422); updates cached snapshot speed only (not `high_speed_aggregation_active` until next rebuild) |
| start / resume | `() -> StateSummaryDTO` (:689, :756) | spawns daemon thread `_run_loop`; no-op if running |
| pause | `() -> StateSummaryDTO` (:729) | sets stop event, joins thread (2 s), rebuilds cache. **Blocking** |
| step | `(delta_sim_seconds) -> WarehouseMetricsSnapshot` (:760) | raises `SimulationStateConflictError` if running (→409) |
| rewind_to_time | `(target_sim_time, prune_future_checkpoints=True) -> WarehouseMetricsSnapshot` (:614) | pauses first; engine rewind (calls recorder.prune); cache rebuilt |
| restart_state | `(state_id=None) -> WarehouseMetricsSnapshot` (:639) | back to GENESIS |
| revert_to_checkpoint | `(checkpoint_id, prune_future_checkpoints=True)` (:582) | |
| trigger_pio_batch | `(count=None, avg_items_needed=None, simultaneous_items_picked=None, avg_cases_per_item=None) -> list[PickingOrder]` (:790) | the PIO override method; takes `_lock`; records telemetry sample; refreshes cache. Returns ORM `PickingOrder` objects (use `.order_number`-style field — verify attr name in models.py) |
| get_metrics | `(state_id=None) -> WarehouseMetricsSnapshot` (:848) | cached for active state |
| get_snapshot | `(state_id=None, sim_time=None, mode="LIVE"\|"REPLAY") -> WarehouseSnapshotPayload` (:868) | **lock-free cached return** only if active state + sim_time None + mode LIVE; otherwise takes `_lock` and reconstructs from DB |
| get_timeline | `(state_id=None, max_points=500) -> TimelineResponse` (:899) | takes `_lock` |
| is_running | property (:261) | |

- `DEFAULT` wall-clock loop: `_run_loop` advances in 0.05 s wall slices (`sim_delta = 0.05*speed`), holds `_lock` during `run_slice` + DB write + snapshot reconstruct, sleeps `max(0.005, 0.05-elapsed)` (:917-952). So cache refreshes at ≈≤20 Hz max; at 10,000x each slice = 500 sim-s. **Any exception → silent `break`** (:946-947): status stays RUNNING in DB/cache while thread is dead — backend should check `is_running` vs `run_status` and surface/restart.
- `trigger_pio_batch` / `get_snapshot(non-cached)` / `get_timeline` contend with the loop on `_lock` → at high speed they wait up to one slice. Run them via `asyncio.to_thread`.
- `speed_multiplier` and `run_status` live in cached snapshot; `pause()` REPLACES cache with `mode="LIVE"`.

### MovementRecorder (`src/simulation/recorder.py`, accessible as `manager.recorder`)
- `reconstruct_snapshot_at(uow, state_id, target_sim_time, mode="REPLAY") -> WarehouseSnapshotPayload` (:652) — raises on negative time (:660); `uow` is positional, untyped (`any`).
- `get_timeline_response(uow, state_id, max_points=500) -> TimelineResponse` (:1221)
- `record_telemetry_sample(uow, state, sim_time) -> TelemetrySample` (:508); `prune_after_rewind(uow, state_id, target_sim_time)` (:601, raises `InvalidRewindTargetError`); `record_lu_*` hooks are engine-internal; `map_zones_to_corridor` (:334).
- Backend should use `SimulationManager.get_snapshot/get_timeline`, not the recorder directly (they own locking/UoW).
- **Aggregation already implemented in recorder**: `high_speed_aggregation = (mode=="LIVE" and state.speed_multiplier >= 1000.0)` (:1122); caps `in_transit_lus` to 50 per corridor while keeping `active_transit_count`/`flow_rate_lus_per_min` (:1183-1194); sets `high_speed_aggregation_active` (:1208). Phase 2 only needs to pass snapshots through; no new aggregation logic required beyond (optionally) a frame-size guard (<64 KB, SPEC.md:32).

### DTO types (all pydantic v2, defined in `recorder.py`, NOT in `backend/schemas.py` yet)
`SKUBreakdownItem`(:43) `StationaryLUSummary`(:56) `InTransitLU`(:76) `CorridorTelemetry`(:99) `StationCardState`(:113) `HighBayZoneState`(:133) `SCPReserveZoneState`(:145) `ShippingBufferZoneState`(:160) `WarehouseSnapshotPayload`(:170-188: profile_id:str, profile_name, state_id:UUID, state_name, mode, run_status, sim_time, sim_time_formatted, speed_multiplier, high_speed_aggregation_active, zones, stations, `corridors: Dict[CorridorId, CorridorTelemetry]`) `TimelinePoint`(:191) `TimelineEventMarker`(:200) `TimelineResponse`(:208). Services DTOs in sim_service.py:76-145 (`StateSummaryDTO`, `CheckpointSummaryDTO`, `WarehouseMetricsSnapshot`…). `backend/schemas.py` should re-export these and add only request/response models (`LoadProfileRequest`, `SimulationControlRequest`, `GenerateOrdersRequest/Response`, `ProfileWithStatesDTO`, `WSClientCommand`, `EntityInspectorDetail`) per Doc 06:245-253.
- Note `WarehouseSnapshotPayload.profile_id` is `str(state.profile_id)` (a UUID string; recorder.py:1288), not the YAML profile name. The URL `{profile_id}` in Doc 06 examples is `default_warehouse` (Doc 06:337) = **profile_name**. Decide and document: route key = `profile_name` (recommended), lookup via runner registry.

### Threading / DB constraints
- `DatabaseManager`: SQLite `check_same_thread=False`, WAL, busy_timeout 5 s, FK on; `Session(expire_on_commit=False)` per `unit_of_work()` (database.py:58-99). Each UoW is a fresh session → safe across threads; **never share a UoW/session across threads or hold ORM objects across awaits**. WAL permits concurrent readers with the single writer loop.
- `RLock` serializes manager mutations; `pause()` is not under lock for the join. Don't call manager methods directly on the event loop (blocking, up to 2 s join) → `await asyncio.to_thread(...)` or a per-runner single-thread executor.
- Cached snapshot attribute is replaced atomically (reference swap) → broadcaster may read `get_snapshot()` lock-free for LIVE.

## Q2. FastAPI/WebSocket structure & dependencies

**Dependencies (could not fully verify):** `requirements.txt` has only sqlmodel, sqlalchemy, pydantic, pyyaml, numpy, rich, pytest (requirements.txt:1-7). **No fastapi/uvicorn/httpx/websockets/pytest-asyncio listed.** `warehouse_sim/.venv` does NOT exist in this worktree (`ls` failed) — so installed packages unknowable here; SPEC.md:30 says extend `.venv` with `fastapi`, `uvicorn[standard]`, `websockets`, `httpx`. STACK.md:17 lists FastAPI/Uvicorn "Unpinned". `pip list` check was blocked by a permission prompt (not performed). Plan must add requirements: `fastapi`, `uvicorn[standard]`, `websockets`, `httpx`; for async tests prefer Starlette `TestClient` (sync, `websocket_connect`) which needs only httpx — **pytest-asyncio is not required** (use `anyio`, bundled with starlette, only if async tests wanted).

**Recommended structure** (`backend/`, layout per DECISIONS.md:10 / ROADMAP.md:27; need `backend/__init__.py`; tests under `tests/` like existing, importing `warehouse_sim.backend...` since repo root is on sys.path, cf. main.py:17-20):
- `main.py`: `create_app(db_url=..., config_dir=...) -> FastAPI` factory + module-level `app = create_app()`; `lifespan` creates `RunnerRegistry` on `app.state`, on shutdown pauses all managers + cancels broadcaster tasks; CORS for Vite (`http://localhost:5173`).
- `ProfileRunner` (in websocket.py or `runtime.py`): wraps one `SimulationManager`, `asyncio.Lock`, set of client sockets, per-client `mode` (LIVE/REPLAY) and `scrub_time`, `last_sent_sim_time/status/speed`, broadcaster `asyncio.Task` started lazily on first client / `start`, stopped when no clients.
- Broadcaster loop: `interval = 1/30` (≈33 ms; spec 33–50 ms); each tick `snap = manager.get_snapshot()` (lock-free cached, cheap); skip if `(sim_time, run_status, speed_multiplier)` unchanged; send `snap.model_dump_json()` once and reuse for all LIVE clients. Since the sim thread refreshes cache only every ≥50 ms, effective LIVE rate ≤20 Hz — to satisfy "20–30 Hz" test (Doc 06:337) either reduce `_run_loop` wall_slice to ≈0.033 (sim_service.py:925, 950) or re-send at tick regardless of change while RUNNING. **Flag for planner.** Use `send_text` with per-client `asyncio.wait_for(…, 0.1)`/latest-wins slot for backpressure (Doc 06:332).
- Scrub clients (REPLAY): `await asyncio.to_thread(manager.get_snapshot, sim_time=T, mode="REPLAY")`; clamp T to `[0, max_sim_time]` (Doc 06:328; `reconstruct_snapshot_at` raises for T<0). Use `timeline.max_sim_time` or `state.sim_time`.
- Command dispatch: `WSClientCommand` (pydantic discriminated by `action`): set_speed→`set_speed`; pause→`pause`; start/resume→`start`; step→`step` (409→ error frame); scrub→REPLAY; share one `execute_control(runner, req)` helper with REST `/control` (actions start|pause|resume|step|save_state|set_speed|rewind|restart; rewind→`rewind_to_time`, restart→`restart_state`) to avoid divergence. After any command push immediate snapshot. Invalid frames → `{"type":"error"}` frame, don't close. Unknown profile → close 1008 (Doc 06:333).
- Blocking calls all via `asyncio.to_thread`; serialize per-runner commands with an `asyncio.Lock`.
- Error mapping: `StateNotFoundError/ProfileNotFoundError/CheckpointNotFoundError`→404 `{"detail":"Profile or state not found"}`; `SimulationStateConflictError`→409; `ValueError`/pydantic→422 (Doc 06:249-253, 333).
- Endpoints `/entities/{entity_id}`: **no existing manager/recorder method for entity inspection** (grep of sim_service/recorder defs shows none). Must be implemented new (query LU/Station/RPO/PIO/TPO by id via `uow` repos: `get_loading_units`, `get_stations`, `get_repacking_orders/get_picking_orders/get_transport_orders` in database.py:1041-1139, 1151). `EntityInspectorDetail` schema is only named, not defined in Doc 06 → design needed (Unknown).
- Tests: Starlette `TestClient(create_app(db_url="sqlite:///<tmp>.db"))` (file DB, since `:memory:` per-connection engines can mis-share; check `normalize_db_url` sim_service.py:170 for behavior), fast `step`-based REST tests; WS cadence test: start at 10000x, count frames over ~1 s (assert 20–30 with tolerance), pause in `finally`/fixture teardown so daemon thread stops.

## Q3. Profile loading mapping
- Profiles = YAML files in `config/`: `default_warehouse.yaml` (`profile_name: default_warehouse`), `high_throughput_warehouse.yaml` (`profile_name: high_throughput_warehouse`) (yaml line 1 each). `profile_name` inside YAML is the key; filename stem equals it for both (convention, not enforced).
- `main.py` has `resolve_config_path(config_str)` (main.py:~34-52) — robust path resolution; reusable for `yaml_path` in `LoadProfileRequest` (but import of `main.py` pulls `rich`; prefer copying/moving to a helper). CLI flow: `SimulationManager(db_url).load_config(path)` → `create_state(profile_name, state_name)` → `set_speed` → `step` (main.py end). Default DB `warehouse_sim/data/warehouse_sim.db` (main.py `--db` default).
- `GET /api/profiles` → glob `config/*.yaml` through `load_warehouse_config(path)` (config_schema.py:241; raises `FileNotFoundError`/`ConfigValidationError`/pydantic ValidationError — skip/flag invalid files) + `manager.list_states(profile_name)` + `list_checkpoints(state_id)` for each state (list_states opens DB; use a throwaway read manager or the registry's manager). `ProfileWithStatesDTO` must be defined (not existing).
- `POST /api/profiles/load` → get/create `ProfileRunner(profile_name)`; `manager.load_config(yaml_path or config/{profile_name}.yaml)`; then `resume_state(state_id)` if given else `create_state(profile_name, new_state_name or f"{profile_name}_{ts}")`; return `manager.get_snapshot()`. 404 on missing file/`ProfileNotFoundError`/`StateNotFoundError`, 422 for invalid YAML. Guard yaml_path against path traversal (restrict to config dir) — not currently handled anywhere.
- `create_state` while that profile's runner is running pauses it first (sim_service.py:441-442).

## Unknowns / gaps
1. Installed packages: no `.venv` in worktree; couldn't run `pip list` (permission prompt timed out). Treat fastapi/uvicorn/httpx/websockets as NOT installed.
2. Whether 20–30 Hz achievable without changing `_run_loop` 50 ms slice (see Q2).
3. `EntityInspectorDetail` shape and entity lookup implementation absent.
4. `trigger_pio_batch` return attr names (`PickingOrder` in models.py) not inspected; `normalize_db_url` `:memory:` semantics not inspected.
5. `profile_id` route key semantic (profile_name vs UUID) — Doc 06 examples use name; snapshot field holds UUID string.
6. Phase 1 `*-SUMMARY.md` files and `.gsd/SPEC.md` beyond grep were not read in full (token economy); Phase 1 RESEARCH.md:107 confirms `get_snapshot` was intended as the Phase 2 broadcaster hook.
