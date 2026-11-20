---
phase: 4
plan: 5
wave: 5
depends_on:
  - "04"
files_modified: []
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Full frontend verification (`npm --prefix warehouse_sim/frontend run verify` executing `tsc --noEmit && vitest run && vite build`) passes with zero TypeScript, Vitest, or Vite build errors across all test files."
    - "Live FastAPI backend (using an isolated temporary SQLite database in /tmp) + Vite preview SPA smoke test verifies /api/health, /api/profiles, t=0 genesis creation, PIO generation, simulation stepping, checkpoint creation, checkpoint branching, /statistics LIVE and REPLAY parity, /timeline, WebSocket extended_statistics frames, and proxied /statistics SPA serving without mutating warehouse_sim/src/data/warehouse_sim.db*."
    - "Full backend pytest suite (`warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v`) completes cleanly with zero failures or regressions across all backend test modules."
  artifacts:
    - "All frontend production bundle artifacts compile cleanly (`warehouse_sim/frontend/dist`)."
    - "Live end-to-end API + WebSocket + Vite proxy smoke check confirmed green on isolated temp DB while `git status --short warehouse_sim/src/data/` confirms tracked/live SQLite DB files untouched."
    - "Full backend pytest run passes 100%."
---

# Plan 4.5: Full Frontend Build, Isolated Live Stack Smoke Test & Backend `pytest` Verification

## Objective
Run the complete end-to-end Milestone `v7.0` verification suite: full frontend typecheck/Vitest/Vite production build, isolated live FastAPI + WebSocket + Vite SPA smoke verification (strictly isolated to a `/tmp` SQLite DB so `warehouse_sim/src/data/warehouse_sim.db*` is never touched), and full backend `pytest` suite verification.

## Context
Load these files for context:
- `.gsd/SPEC.md`
- `.gsd/ROADMAP.md`
- `.gsd/phases/4/RESEARCH.md`
- `AGENTS.md`
- `warehouse_sim/frontend/package.json`
- `warehouse_sim/frontend/vite.config.ts`
- `warehouse_sim/backend/main.py`
- `warehouse_sim/backend/routes.py`

## Tasks

<task type="auto">
  <name>Run complete frontend verify pipeline (tsc --noEmit, full Vitest suite, vite build)</name>
  <files>
    warehouse_sim/frontend/dist/index.html
  </files>
  <action>
    Execute the full frontend verification pipeline across all TypeScript files, all Vitest test files, and the Vite production bundler (read-only check; produces `warehouse_sim/frontend/dist` build output).

    Steps:
    1. Run `cd warehouse_sim/frontend && npm run verify`.
    2. Inspect exact test file counts, passing test counts, TypeScript exit code, and Vite build bundle output.
    3. If any failure or type warning appears, diagnose and fix cleanly before proceeding to live smoke verification.

    AVOID: Running only a filtered single test file and assuming the rest of the frontend passes.
    USE: `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`).
  </action>
  <verify>
    cd warehouse_sim/frontend && npm run verify
  </verify>
  <done>
    `tsc --noEmit`, complete `vitest run` across all frontend test files, and `vite build` all exit `0` with zero failures.
  </done>
</task>

<task type="auto">
  <name>Execute isolated live FastAPI + WebSocket + Vite preview SPA smoke verification without touching production DB</name>
  <files>
    warehouse_sim/src/data/warehouse_sim.db
  </files>
  <action>
    Run a self-contained read-only live integration smoke script (without modifying `warehouse_sim/src/data/warehouse_sim.db*` or any source files) booting FastAPI via `create_app(db_url=f"sqlite:///{tmp_dir}/smoke.db", config_dir=Path("warehouse_sim/config").resolve())` on `127.0.0.1:8000` and `npm --prefix warehouse_sim/frontend run preview -- --port 4173 --host 127.0.0.1`, exercising the entire Milestone `v7.0` REST/WebSocket/SPA proxy flow and tearing down cleanly.

    Steps:
    1. Record `git status --short warehouse_sim/src/data/` before starting.
    2. Start FastAPI in-process with `uvicorn` serving `create_app(db_url=f"sqlite:///{tmp_dir}/smoke.db", config_dir=Path("warehouse_sim/config").resolve())` on `127.0.0.1:8000` (using `warehouse_sim/.venv/bin/python`) and start Vite preview (`npm --prefix warehouse_sim/frontend run preview -- --port 4173 --host 127.0.0.1`), using a `try ... finally` block so both child processes and `/tmp` directory are always terminated/cleaned up.
    3. Verify via the Vite proxy (`http://127.0.0.1:4173`) using `httpx` and `websockets` (both installed in `warehouse_sim/requirements.txt`):
       - `GET /` and `GET /statistics` return HTTP 200 HTML containing the built SPA shell.
       - `GET /api/health` returns `{"status": "ok", ...}`.
       - `GET /api/profiles` includes `default_warehouse`, `default_warehouse_zero_reserve`, and `high_throughput_warehouse`.
       - `POST /api/profiles/load` with `{"profile_name": "default_warehouse", "create_new": true, "new_state_name": "Smoke Genesis"}` returns `sim_time == 0` with `extended_statistics` populated (`high_bay_pallets_total`, `high_bay_pallets_by_item`, `scp_reserve_cases_total`, `scp_reserve_cases_by_item`, `active_repacking_stations`, `active_tpos`, `active_picking_stations`).
       - `POST /api/simulation/default_warehouse/orders/generate` with `{"count": 2}` succeeds, followed by 3 calls to `POST /api/simulation/default_warehouse/control` (`{"action": "step", "step_seconds": 30}`) advancing `sim_time` to `90.0`.
       - `POST /api/simulation/default_warehouse/checkpoints` saves checkpoint `Mid Smoke` and returns `checkpoint.checkpoint_id`.
       - `GET /api/simulation/default_warehouse/statistics` returns `mode == "LIVE"`, non-empty `series` where points include the 5 extended statistics fields, and `GET /api/simulation/default_warehouse/statistics?sim_time=30` returns `mode == "REPLAY"` matching `GET /api/simulation/default_warehouse/state?sim_time=30` `extended_statistics`!
       - `GET /api/simulation/default_warehouse/timeline` returns `series` and `CHECKPOINT` markers including `Mid Smoke`.
       - `POST /api/simulation/default_warehouse/checkpoints/{checkpoint_id}/branch` with `{"new_state_name": "Smoke Branch", "activate": true}` creates a branched state (`parent_state_id` and `parent_checkpoint_id` set) and preserves the parent state intact in `GET /api/profiles`.
       - Connect via WebSocket (`ws://127.0.0.1:4173/ws/simulation/default_warehouse`) and verify initial frame parses JSON containing `extended_statistics`.
    4. Run `git status --short warehouse_sim/src/data/` after cleanup and assert zero changes to `warehouse_sim/src/data/warehouse_sim.db*` vs step 1.

    AVOID: Launching `./warehouse_sim/run.sh` or `uvicorn warehouse_sim.backend.main:app` directly, because `main.py:66` defaults `db_url=None` which opens and mutates `warehouse_sim/src/data/warehouse_sim.db`.
    USE: In-process `create_app(db_url=f"sqlite:///{tmp_dir}/smoke.db", ...)` in `/tmp` and clean `finally:` teardown.
  </action>
  <verify>
```bash
PYTHONPATH=. warehouse_sim/.venv/bin/python - <<'EOF'
import asyncio, json, os, subprocess, tempfile, time
from pathlib import Path
import httpx, websockets

before_status = subprocess.check_output(["git", "status", "--short", "warehouse_sim/src/data/"], text=True)
env = {**os.environ, "PYTHONPATH": str(Path.cwd())}
with tempfile.TemporaryDirectory() as tmp:
    backend_cmd = [
        "warehouse_sim/.venv/bin/python", "-c",
        f"import uvicorn; from pathlib import Path; from warehouse_sim.backend.main import create_app; "
        f"app = create_app(db_url='sqlite:///{tmp}/smoke.db', config_dir=Path('warehouse_sim/config').resolve()); "
        f"uvicorn.run(app, host='127.0.0.1', port=8000, log_level='warning')",
    ]
    preview_cmd = ["npm", "--prefix", "warehouse_sim/frontend", "run", "preview", "--", "--port", "4173", "--host", "127.0.0.1"]
    be = subprocess.Popen(backend_cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    fe = subprocess.Popen(preview_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        with httpx.Client(base_url="http://127.0.0.1:4173", timeout=15.0) as client:
            for _ in range(40):
                try:
                    if client.get("/api/health").status_code == 200 and client.get("/").status_code == 200:
                        break
                except Exception:
                    pass
                time.sleep(0.25)
            assert client.get("/api/health").json()["status"] == "ok"
            assert '<div id="root">' in client.get("/statistics").text
            profs = {p["profile_name"] for p in client.get("/api/profiles").json()}
            assert {"default_warehouse", "default_warehouse_zero_reserve", "high_throughput_warehouse"} <= profs
            load_res = client.post("/api/profiles/load", json={"profile_name": "default_warehouse", "create_new": True, "new_state_name": "Smoke Genesis"}).json()
            assert load_res["sim_time"] == 0.0 and "extended_statistics" in load_res
            assert client.post("/api/simulation/default_warehouse/orders/generate", json={"count": 2}).status_code == 200
            for _ in range(3):
                assert client.post("/api/simulation/default_warehouse/control", json={"action": "step", "step_seconds": 30}).status_code == 200
            ckpt = client.post("/api/simulation/default_warehouse/checkpoints", json={"checkpoint_name": "Mid Smoke"}).json()["checkpoint"]
            stats_live = client.get("/api/simulation/default_warehouse/statistics").json()
            assert stats_live["mode"] == "LIVE" and len(stats_live["series"]) > 0
            stats_rep = client.get("/api/simulation/default_warehouse/statistics", params={"sim_time": 30}).json()
            snap_rep = client.get("/api/simulation/default_warehouse/state", params={"sim_time": 30}).json()
            assert stats_rep["mode"] == "REPLAY" and stats_rep["current"] == snap_rep["extended_statistics"]
            tl = client.get("/api/simulation/default_warehouse/timeline").json()
            assert any(m["label"] == "Mid Smoke" for m in tl["markers"])
            br = client.post(f"/api/simulation/default_warehouse/checkpoints/{ckpt['checkpoint_id']}/branch", json={"new_state_name": "Smoke Branch", "activate": True}).json()
            assert br["state"]["parent_checkpoint_id"] == ckpt["checkpoint_id"]
            async def ws_check():
                async with websockets.connect("ws://127.0.0.1:4173/ws/simulation/default_warehouse") as ws:
                    msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=5.0))
                    assert "extended_statistics" in msg
            asyncio.run(ws_check())
    finally:
        fe.terminate()
        be.terminate()
        fe.wait(timeout=5)
        be.wait(timeout=5)
after_status = subprocess.check_output(["git", "status", "--short", "warehouse_sim/src/data/"], text=True)
assert before_status == after_status, f"DB files changed: {before_status!r} -> {after_status!r}"
print("LIVE_SMOKE_OK")
EOF
```
  </verify>
  <done>
    Live FastAPI + Vite preview proxy smoke test passes every REST/WebSocket/SPA check on an isolated `/tmp` SQLite DB, both processes tear down cleanly, and `warehouse_sim/src/data/warehouse_sim.db*` remains completely untouched.
  </done>
</task>

<task type="auto">
  <name>Run complete backend pytest suite cleanly (honoring AGENTS.md runtime rules)</name>
  <files>
    warehouse_sim/tests
  </files>
  <action>
    Run the entire backend test suite (`warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v`) to verify zero regressions across all 27 backend test files (read-only verification task).

    Steps:
    1. Start `warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v` cleanly (note `AGENTS.md`: full pytest suite runs >15 minutes; if executed as a background command, do NOT repeatedly poll `manage_task(Action="status")` and NEVER kill or time it out prematurely — simply end turn if waiting, or let the single run finish cleanly and receive the automatic completion notification).
    2. Inspect exact pass/fail/skip counts from the final pytest summary once completed.
    3. Check `git status --short` to ensure no stray temporary files (`smoke.db`, logs, etc.) remain in the repository.

    AVOID: Polling background task status in a loop or cancelling `pytest` prematurely after a few minutes (`AGENTS.md` rule).
    USE: Clean full `warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v` execution waiting patiently for completion.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v
  </verify>
  <done>
    All tests across all 27 files in `warehouse_sim/tests/` pass with zero failures and zero unexpected skips, and working tree has zero untracked temporary artifacts.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `cd warehouse_sim/frontend && npm run verify` (`tsc --noEmit && vitest run && vite build`) passes completely.
- [ ] Live FastAPI + Vite preview smoke verification passes across `/statistics`, `/api/profiles`, branching checkpoints, `/api/simulation/{id}/statistics` LIVE & REPLAY parity, `/timeline`, and WebSocket frames without touching `warehouse_sim/src/data/warehouse_sim.db*`.
- [ ] Full `warehouse_sim/.venv/bin/pytest warehouse_sim/tests -v` passes 100%.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Full Milestone v7.0 backend + frontend verification complete
