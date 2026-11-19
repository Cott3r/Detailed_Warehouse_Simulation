---
phase: 4
plan: 5
wave: 2
depends_on:
  - "1"
  - "2"
  - "3"
  - "4"
files_modified:
  - .gsd/REQUIREMENTS.md
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Frontend strict TypeScript check (tsc --noEmit), all Vitest suites, and Vite production build pass cleanly via npm --prefix warehouse_sim/frontend run verify."
    - "CLI multi-state demo (warehouse_sim/main.py --demo-multi-state --db sqlite:///:memory:) and a live Uvicorn + Vite proxy smoke test against an isolated temporary SQLite database succeed end-to-end (HTML serving, /api/health, /api/profiles/load, GET/PUT /orders/config, POST /orders/generate, and WebSocket snapshot stream)."
    - "The complete warehouse_sim pytest suite (all 22 test files under warehouse_sim/tests) passes 100% with 0 failures and 0 skipped tests after all Wave 1 code, test, and documentation edits."
    - ".gsd/REQUIREMENTS.md marks REQ-V5-06 complete only after empirical full-suite verification passes, and git status contains no stray temporary DB or build artifacts introduced during verification."
  artifacts:
    - ".gsd/REQUIREMENTS.md updated with REQ-V5-06 complete status and empirical test counts"
  key_links:
    - "Vite dev proxy (:3000 -> :8000) + Uvicorn FastAPI app (isolated tmp SQLite DB) -> /api/profiles/load, GET/PUT /orders/config, POST /orders/generate, WS /ws/simulation/default_warehouse"
    - "Full warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v -> 100% pass across all 22 test suites -> REQ-V5-06 complete"
---

# Plan 4.5: Full-Stack Verification Gate, Live Stack Smoke Check & Requirements Sign-Off

## Objective
Execute the final end-to-end verification gate across the entire `warehouse_sim` stack after all Wave 1 test and documentation plans complete: run `npm --prefix warehouse_sim/frontend run verify`, run `main.py --demo-multi-state`, execute a live Uvicorn + Vite proxy HTTP/WebSocket smoke test using an isolated temporary SQLite database, run the complete `warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v` suite in the background per `AGENTS.md`, and mark `REQ-V5-06` Complete in `.gsd/REQUIREMENTS.md`.

Purpose: Provide empirical proof across every layer (`warehouse_sim/src`, `warehouse_sim/backend`, `warehouse_sim/frontend`, CLI, and live Uvicorn+Vite integration) with zero regressions before Milestone `v5.0` closure.
Output: Verified green frontend build/tests, verified CLI & live proxy smoke test, verified full 22-file `pytest` pass, and updated `.gsd/REQUIREMENTS.md`.

## Context
Load these files for context:
- `AGENTS.md`
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/REQUIREMENTS.md`
- `.gsd/phases/4/RESEARCH.md`
- `warehouse_sim/run.sh`
- `warehouse_sim/frontend/package.json`
- `warehouse_sim/frontend/vite.config.ts`

## Tasks

<task type="auto">
  <name>Run frontend verify gate, CLI multi-state demo, and isolated live Uvicorn + Vite proxy smoke test</name>
  <files>
    warehouse_sim/frontend/package.json
    warehouse_sim/frontend/vite.config.ts
    warehouse_sim/main.py
    warehouse_sim/backend/main.py
  </files>
  <action>
    Execute all fast end-to-end verification gates without mutating `warehouse_sim/src/data/warehouse_sim.db` or leaving background processes running.

    Steps:
    1. Run frontend verification gate:
       - `npm --prefix warehouse_sim/frontend run verify` (runs `tsc --noEmit && vitest run && vite build`).
       - Record exact test file count, test pass count, and production build status; confirm 0 errors and 0 skipped tests.
    2. Run CLI multi-state demo against in-memory SQLite:
       - `warehouse_sim/.venv/bin/python warehouse_sim/main.py --demo-multi-state --db sqlite:///:memory:`
       - Confirm exit code `0` and bit-for-bit rewind/genesis verification output.
    3. Run an isolated live Uvicorn + Vite dev proxy end-to-end smoke script (using Python `tempfile.TemporaryDirectory()`, `subprocess.Popen`, `urllib`/`httpx`, and `websockets` from `warehouse_sim/.venv/bin/python`):
       - Launch `uvicorn` serving `create_app(db_url=f"sqlite:///{tmpdir}/smoke.db", config_dir=Path("warehouse_sim/config").resolve())` on `127.0.0.1:8000` (check port availability first or skip/use isolated `create_app` helper script via `-c` so `warehouse_sim/src/data/warehouse_sim.db` is never touched!).
       - Wait for `http://127.0.0.1:8000/api/health` (`200 OK`), launch `npm --prefix warehouse_sim/frontend run dev -- --host 127.0.0.1 --port 3000`, wait for `http://127.0.0.1:3000/` (`200 OK` HTML).
       - Through the Vite proxy at `http://127.0.0.1:3000` (`api/` and `ws/`):
         - `GET /api/profiles` -> `200`, contains `default_warehouse`
         - `POST /api/profiles/load` (`{"profile_name": "default_warehouse"}`) -> `200`
         - `GET /api/simulation/default_warehouse/orders/config` -> `200` (`auto_mode == "statistical"`, 8 `available_items`)
         - `PUT /api/simulation/default_warehouse/orders/config` (`{"order_arrival_interval_s": 45.0, "auto_mode": "exact_repeat", "exact_orders": [{"lines": [{"item_number": "SKU-1001", "cases_needed": 2}]}]}`) -> `200` (with updated `snapshot` and `next_wave_sim_time`)
         - `POST /api/simulation/default_warehouse/orders/generate` (`{"mode": "exact", "exact_orders": [{"lines": [{"item_number": "SKU-1002", "cases_needed": 3}]}]}`) -> `200` (`generated_count == 1`)
         - Connect `ws://127.0.0.1:3000/ws/simulation/default_warehouse`, receive initial `WarehouseSnapshotPayload`, send `{"action": "step", "step_seconds": 5.0}`, receive updated `WarehouseSnapshotPayload` (`sim_time >= 5.0`).
       - Always terminate both Vite and Uvicorn processes cleanly in `finally:` and verify temporary DB directory is cleaned up.

    AVOID: Launching `./warehouse_sim/run.sh` directly for the smoke test without an isolated DB URL, because `warehouse_sim.backend.main:app` uses the default disk SQLite path and would mutate `warehouse_sim/src/data/warehouse_sim.db`.
    AVOID: Leaving any Vite or Uvicorn background process alive after the smoke check finishes.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend run verify && warehouse_sim/.venv/bin/python warehouse_sim/main.py --demo-multi-state --db sqlite:///:memory: && warehouse_sim/.venv/bin/python - <<'PY'
import asyncio, json, os, signal, subprocess, tempfile, time, urllib.request
from pathlib import Path
import httpx, websockets

with tempfile.TemporaryDirectory() as tmpdir:
    db_file = Path(tmpdir) / "smoke.db"
    backend_code = (
        f"import uvicorn; from pathlib import Path; "
        f"from warehouse_sim.backend.main import create_app; "
        f"app = create_app(db_url='sqlite:///{db_file}', config_dir=Path('warehouse_sim/config').resolve()); "
        f"uvicorn.run(app, host='127.0.0.1', port=8000, log_level='warning')"
    )
    be = subprocess.Popen(["warehouse_sim/.venv/bin/python", "-c", backend_code], start_new_session=True)
    fe = None
    try:
        for _ in range(40):
            try:
                if urllib.request.urlopen("http://127.0.0.1:8000/api/health", timeout=1).status == 200:
                    break
            except Exception:
                time.sleep(0.25)
        else:
            raise RuntimeError("Backend health check failed")

        fe = subprocess.Popen(
            ["npm", "--prefix", "warehouse_sim/frontend", "run", "dev", "--", "--host", "127.0.0.1", "--port", "3000"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        for _ in range(40):
            try:
                if urllib.request.urlopen("http://127.0.0.1:3000/", timeout=1).status == 200:
                    break
            except Exception:
                time.sleep(0.25)
        else:
            raise RuntimeError("Vite frontend check failed")

        with httpx.Client(base_url="http://127.0.0.1:3000", timeout=15.0) as client:
            assert client.get("/api/profiles").status_code == 200
            assert client.post("/api/profiles/load", json={"profile_name": "default_warehouse"}).status_code == 200
            cfg = client.get("/api/simulation/default_warehouse/orders/config")
            assert cfg.status_code == 200 and len(cfg.json()["available_items"]) == 8
            put = client.put(
                "/api/simulation/default_warehouse/orders/config",
                json={"order_arrival_interval_s": 45.0, "auto_mode": "exact_repeat", "exact_orders": [{"lines": [{"item_number": "SKU-1001", "cases_needed": 2}]}]},
            )
            assert put.status_code == 200 and put.json()["order_arrival_interval_s"] == 45.0
            gen = client.post(
                "/api/simulation/default_warehouse/orders/generate",
                json={"mode": "exact", "exact_orders": [{"lines": [{"item_number": "SKU-1002", "cases_needed": 3}]}]},
            )
            assert gen.status_code == 200 and gen.json()["generated_count"] == 1

        async def check_ws():
            async with websockets.connect("ws://127.0.0.1:3000/ws/simulation/default_warehouse", open_timeout=10) as ws:
                init_frame = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
                assert init_frame["profile_name"] == "default_warehouse"
                await ws.send(json.dumps({"action": "step", "step_seconds": 5.0}))
                stepped = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
                for _ in range(5):
                    if stepped["sim_time"] >= 5.0:
                        break
                    stepped = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
                assert stepped["sim_time"] >= 5.0

        asyncio.run(check_ws())
        print("LIVE_PROXY_SMOKE_OK")
    finally:
        for p in (fe, be):
            if p is not None and p.poll() is None:
                try:
                    os.killpg(os.getpgid(p.pid), signal.SIGTERM)
                    p.wait(timeout=5)
                except Exception:
                    try:
                        os.killpg(os.getpgid(p.pid), signal.SIGKILL)
                    except Exception:
                        pass
PY
  </verify>
  <done>
    `npm run verify` exits 0, `main.py --demo-multi-state` exits 0, and the live Vite-proxied Uvicorn HTTP + WebSocket E2E smoke test completes cleanly with both servers shut down.
  </done>
</task>

<task type="auto">
  <name>Run complete 22-file pytest suite in background (no polling) and mark REQ-V5-06 complete</name>
  <files>
    .gsd/REQUIREMENTS.md
  </files>
  <action>
    Execute the complete `warehouse_sim` `pytest` suite across all test files under `warehouse_sim/tests` following `AGENTS.md` background execution rules strictly, then finalize `REQ-V5-06` in `.gsd/REQUIREMENTS.md`.

    Steps:
    1. Launch `warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v` as a single background command (`WaitMsBeforeAsync` / background execution).
    2. **CRITICAL `AGENTS.md` RULE:** Because the full `pytest` suite takes >15 minutes (due to `test_cli.py` and long-running E2E/recorder tests), **DO NOT** poll `manage_task(Action="status")` repeatedly in a loop, **DO NOT** set a short timeout, and **DO NOT** kill it prematurely. End your turn and wait for the system's automatic completion notification!
    3. Once the completion notification arrives, read the full output and confirm `0 failed`, `0 errors`, `0 skipped`, and record the exact total passed count and duration. (If any test fails, diagnose and report immediately without updating `REQ-V5-06`.)
    4. Upon 100% full-suite pass, update `.gsd/REQUIREMENTS.md` line 53 (`REQ-V5-06`) status from `In Progress (...)` to `Complete (Verified full pytest suite, Vitest/tsc/vite build, CLI demo, and live proxy smoke check in Phase 4)` with the exact observed test counts.
    5. Run `git status` and verify no untracked temporary `.db`, `.yaml`, or test artifacts remain (noting pre-existing `warehouse_sim/src/data/warehouse_sim.db-{shm,wal}` if unchanged).

    AVOID: Polling `manage_task(Action="status")` in a loop or killing the background `pytest` run before it completes, which directly violates `AGENTS.md`.
    AVOID: Running a filtered subset instead of `warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v`, because Phase 4 requires a full-suite zero-regression proof across all 22 test files.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python -c "from pathlib import Path; req = Path('.gsd/REQUIREMENTS.md').read_text(); assert 'REQ-V5-06' in req and 'Complete' in req.split('REQ-V5-06')[1].splitlines()[0]; print('REQ_V5_06_UPDATED_OK')" && git status -s
  </verify>
  <done>
    Full `warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v` passes 100% (0 failed, 0 skipped), `.gsd/REQUIREMENTS.md` marks `REQ-V5-06` Complete with observed evidence, and `git status` shows no stray verification artifacts.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`) passes with 0 errors.
- [ ] `warehouse_sim/main.py --demo-multi-state --db sqlite:///:memory:` passes.
- [ ] Live Uvicorn + Vite proxy smoke test passes end-to-end over HTTP and WebSocket with isolated temporary SQLite DB and clean server shutdown.
- [ ] Full `warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v` passes 100% with 0 failures and 0 skipped tests.
- [ ] `.gsd/REQUIREMENTS.md` marks `REQ-V5-06` Complete.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero regressions across backend Python, FastAPI, WebSocket, CLI, and React frontend
