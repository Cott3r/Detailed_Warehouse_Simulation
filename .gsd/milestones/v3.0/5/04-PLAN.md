---
phase: 5
plan: 04
wave: 3
depends_on:
  - "01"
  - "02"
  - "03"
files_modified:
  - warehouse_sim/frontend/vite.config.ts
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "Frontend verification gate (npm --prefix warehouse_sim/frontend run verify: tsc --noEmit, vitest run, vite build) passes with 0 errors and builds warehouse_sim/frontend/dist/."
    - "Live full-stack smoke test with uvicorn FastAPI backend (isolated temp SQLite DB) and Vite preview serving built dist/ passes over real TCP REST and WebSocket connections (/api/health, /api/profiles/load for default_warehouse & high_throughput_warehouse, all 5 /zones/*, /orders/timeline, /entities/*, and /ws/simulation/* live streaming & scrub/live)."
    - "Full backend test suite (warehouse_sim/.venv/bin/pytest) passes with 0 failures and 0 errors."
  artifacts:
    - "warehouse_sim/frontend/vite.config.ts"
    - "warehouse_sim/frontend/dist/index.html"
  key_links:
    - "warehouse_sim/frontend/vite.config.ts preview.proxy -> live uvicorn FastAPI REST (/api) & WebSocket (/ws) endpoints"
    - "Built frontend SPA bundle (dist/) -> Vite preview proxy -> uvicorn RunnerRegistry -> SCPEngine + SQLite"
---

# Plan 5.04: Vite Preview Proxy Parity, Live Full-Stack Smoke Test & Full Suite Gates

## Objective
Configure `vite preview` proxy parity in `warehouse_sim/frontend/vite.config.ts`, pass the full frontend verification pipeline (`tsc --noEmit && vitest run && vite build`), verify the live running full stack (`uvicorn` backend + `vite preview` built frontend over real TCP HTTP & WebSocket requests), and execute the complete `warehouse_sim/.venv/bin/pytest` suite to completion as the final Milestone v3.0 quality gate.

## Context
Load these files for context:
- [.gsd/SPEC.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/SPEC.md)
- [.gsd/ROADMAP.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/ROADMAP.md)
- [.gsd/phases/5/RESEARCH.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/.gsd/phases/5/RESEARCH.md)
- [AGENTS.md](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/AGENTS.md)
- [warehouse_sim/frontend/vite.config.ts](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/vite.config.ts)
- [warehouse_sim/frontend/package.json](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/frontend/package.json)
- [warehouse_sim/backend/main.py](file:///home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/backend/main.py)

## Tasks

<task type="auto">
  <name>Add Vite preview proxy parity and pass full frontend verify gate</name>
  <files>
    warehouse_sim/frontend/vite.config.ts
  </files>
  <action>
    1. Update `warehouse_sim/frontend/vite.config.ts`:
       - Extract the `/api` (`http://127.0.0.1:8000`, `changeOrigin: true`) and `/ws` (`ws://127.0.0.1:8000`, `ws: true`, `changeOrigin: true`) proxy map into a shared `apiProxy` constant.
       - Apply `proxy: apiProxy` to both `server: { port: 3000, proxy: apiProxy }` and `preview: { port: 4173, proxy: apiProxy }` so `npm run preview` on the production `dist/` build routes `/api` and `/ws` identically to `npm run dev`.
    2. Run `npm --prefix warehouse_sim/frontend run verify` (executes `tsc --noEmit && vitest run && vite build`) and confirm exit code `0` and `warehouse_sim/frontend/dist/index.html` generation.

    AVOID: Running `npm --prefix warehouse_sim/frontend exec tsc -- --noEmit` from the repo root without `-p`, because `RESEARCH.md` notes it fails to resolve `tsconfig.json`.
    USE: `npm --prefix warehouse_sim/frontend run verify` which runs inside `warehouse_sim/frontend/`.
  </action>
  <verify>
    npm --prefix warehouse_sim/frontend run verify
  </verify>
  <done>
    `vite.config.ts` proxies `/api` and `/ws` in both `server` and `preview`, and `npm --prefix warehouse_sim/frontend run verify` passes (`tsc --noEmit`, all Vitest suites, and `vite build`) with exit code `0`.
  </done>
</task>

<task type="auto">
  <name>Execute live full-stack end-to-end smoke verification (uvicorn + vite preview)</name>
  <files>
    warehouse_sim/backend/main.py
    warehouse_sim/frontend/vite.config.ts
    warehouse_sim/frontend/dist/index.html
  </files>
  <action>
    Execute the live full-stack verification script against real TCP `uvicorn` (port `8000`, isolated temp SQLite DB via `tempfile.TemporaryDirectory()`) and `vite preview` (port `4173`, serving built `dist/` and proxying `/api` & `/ws` to `127.0.0.1:8000`), verifying:
    1. All SPA routes (`/`, `/zones/high-bay`, `/zones/repacking`, `/zones/picking-reserve`, `/zones/picking`, `/zones/shipping-buffer`, `/orders`) serve HTTP 200 HTML with `<div id="root">` and valid built `/assets/*.js` bundle.
    2. Proxied REST endpoints through `http://127.0.0.1:4173/api/*`: `/health`, `/profiles`, `/profiles/load` (`default_warehouse` and `high_throughput_warehouse`), `/orders/generate`, `/control` (`step`), all 5 `/zones/{zone_id}`, `/orders/timeline`, and `/entities/{id}` (`ZONE_1_HIGH_BAY`, `RS-ROBOT-01`, `PIO`, `LU`).
    3. Real WebSocket connection through `ws://127.0.0.1:4173/ws/simulation/default_warehouse`: initial snapshot (`CORRIDOR_B.lane_count == 3`, `CORRIDOR_C.lane_count == 2`), `set_speed` (`10000.0`), `start`, live streaming (`>= 10` frames in ~0.5s with `high_speed_aggregation_active == True`), `pause`, `scrub` (`REPLAY`), and `live` (`LIVE`).
    4. Both subprocesses are terminated cleanly in `finally` with zero dangling processes and zero writes to `warehouse_sim/data/warehouse_sim.db`.

    AVOID: Pointing the live smoke server at the default `warehouse_sim/data/warehouse_sim.db` or leaving background `uvicorn`/`vite` processes dangling on ports `8000` / `4173`.
    USE: `tempfile.TemporaryDirectory()` for isolated SQLite DB and `try / finally` subprocess cleanup.
  </action>
  <verify>
    warehouse_sim/.venv/bin/python - <<'EOF'
import asyncio
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path
import httpx
import websockets

async def run_smoke() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        db_url = f"sqlite:///{Path(tmp_dir) / 'smoke.db'}"
        backend_code = (
            "import sys; sys.path.insert(0, '.'); "
            "import uvicorn; "
            "from warehouse_sim.backend.main import create_app; "
            f"app = create_app(db_url={db_url!r}); "
            "uvicorn.run(app, host='127.0.0.1', port=8000, log_level='warning')"
        )
        uv_proc = subprocess.Popen(["warehouse_sim/.venv/bin/python", "-c", backend_code])
        vite_proc = subprocess.Popen(
            ["./node_modules/.bin/vite", "preview", "--host", "127.0.0.1", "--port", "4173", "--strictPort"],
            cwd="warehouse_sim/frontend",
        )
        try:
            async with httpx.AsyncClient(base_url="http://127.0.0.1:4173", timeout=10.0) as client:
                for _ in range(40):
                    try:
                        r1 = await client.get("/api/health")
                        r2 = await client.get("/")
                        if r1.status_code == 200 and r2.status_code == 200:
                            break
                    except Exception:
                        pass
                    await asyncio.sleep(0.25)
                else:
                    raise RuntimeError("Live servers failed to become ready")

                # 1. Verify SPA routes & JS asset bundle
                for route in ["/", "/zones/high-bay", "/zones/repacking", "/zones/picking-reserve", "/zones/picking", "/zones/shipping-buffer", "/orders"]:
                    resp = await client.get(route)
                    assert resp.status_code == 200 and '<div id="root">' in resp.text, f"Route failed: {route}"
                html = (await client.get("/")).text
                m = re.search(r'src="(/assets/[^"]+\.js)"', html)
                assert m is not None, "Built JS bundle missing from index.html"
                assert (await client.get(m.group(1))).status_code == 200

                # 2. Verify proxied REST APIs
                assert (await client.get("/api/profiles")).status_code == 200
                load_def = (await client.post("/api/profiles/load", json={"profile_name": "default_warehouse"})).json()
                assert load_def["corridors"]["CORRIDOR_B"]["lane_count"] == 3
                assert load_def["corridors"]["CORRIDOR_C"]["lane_count"] == 2
                gen = (await client.post("/api/simulation/default_warehouse/orders/generate", json={"count": 3})).json()
                pio_num = gen["pio_numbers"][0]
                assert (await client.post("/api/simulation/default_warehouse/control", json={"action": "step", "step_seconds": 30.0})).status_code == 200

                for zid in ["ZONE_1_HIGH_BAY", "ZONE_2_REPACKING", "ZONE_3_SCP_RESERVE", "ZONE_4_PICKING", "ZONE_5_SHIPPING_BUFFER"]:
                    assert (await client.get(f"/api/simulation/default_warehouse/zones/{zid}")).status_code == 200
                assert (await client.get("/api/simulation/default_warehouse/orders/timeline")).status_code == 200
                lu_bc = load_def["high_bay_zone"]["sample_lus"][0]["lu_barcode"]
                for eid in ["ZONE_1_HIGH_BAY", "RS-ROBOT-01", pio_num, lu_bc]:
                    assert (await client.get(f"/api/simulation/default_warehouse/entities/{eid}")).status_code == 200

                load_ht = (await client.post("/api/profiles/load", json={"profile_name": "high_throughput_warehouse"})).json()
                assert load_ht["corridors"]["CORRIDOR_B"]["lane_count"] == 11
                assert load_ht["corridors"]["CORRIDOR_C"]["lane_count"] == 10

            # 3. Verify proxied WebSocket streaming & commands
            async def recv_until(ws, pred, timeout_s=5.0):
                end = time.perf_counter() + timeout_s
                while time.perf_counter() < end:
                    msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=max(0.2, end - time.perf_counter())))
                    if pred(msg):
                        return msg
                raise AssertionError("Timed out waiting for expected WebSocket snapshot")

            async with websockets.connect("ws://127.0.0.1:4173/ws/simulation/default_warehouse") as ws:
                init_snap = json.loads(await asyncio.wait_for(ws.recv(), timeout=5.0))
                assert init_snap["corridors"]["CORRIDOR_B"]["lane_count"] == 3
                await ws.send(json.dumps({"action": "set_speed", "speed": 10000.0}))
                await recv_until(ws, lambda m: m.get("speed_multiplier") == 10000.0)
                await ws.send(json.dumps({"action": "start"}))
                frames = []
                deadline = time.perf_counter() + 0.6
                while time.perf_counter() < deadline:
                    frames.append(json.loads(await asyncio.wait_for(ws.recv(), timeout=2.0)))
                assert len(frames) >= 10 and any(f.get("high_speed_aggregation_active") for f in frames)
                assert frames[-1]["sim_time"] > init_snap["sim_time"]
                await ws.send(json.dumps({"action": "pause"}))
                await recv_until(ws, lambda m: m.get("run_status") == "PAUSED")
                await ws.send(json.dumps({"action": "scrub", "sim_time": 0.0}))
                scrub_snap = await recv_until(ws, lambda m: m.get("mode") == "REPLAY")
                assert scrub_snap["sim_time"] == 0.0
                await ws.send(json.dumps({"action": "live"}))
                live_snap = await recv_until(ws, lambda m: m.get("mode") == "LIVE")
                assert live_snap["mode"] == "LIVE"
            print("LIVE FULL-STACK SMOKE PASS")
        finally:
            for proc in (vite_proc, uv_proc):
                proc.terminate()
            for proc in (vite_proc, uv_proc):
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()

asyncio.run(run_smoke())
EOF
  </verify>
  <done>
    Live `uvicorn` + `vite preview` full-stack smoke script prints `LIVE FULL-STACK SMOKE PASS`, exits `0`, and leaves no running background processes.
  </done>
</task>

<task type="auto">
  <name>Run complete backend pytest verification suite</name>
  <files>
    warehouse_sim/tests/
  </files>
  <action>
    Execute the complete backend verification suite across all test files in `warehouse_sim/tests/`:
    `warehouse_sim/.venv/bin/pytest`

    CRITICAL WORKSPACE RULE (`AGENTS.md`):
    - Running the full `warehouse_sim/.venv/bin/pytest` suite takes **more than 15 minutes** (due to multi-hour determinism simulations such as `t=3600.0` in `test_e2e_determinism.py`).
    - Run `warehouse_sim/.venv/bin/pytest` as a background command and **DO NOT poll `manage_task(Action="status")`** repeatedly; end your turn and wait for the system's automatic completion notification before verifying exit code `0` and all test counts.

    AVOID: Polling task status in a loop, setting short timeouts, killing the full `pytest` run prematurely, or claiming completion before observing final `pytest` output.
    USE: Single background execution of `warehouse_sim/.venv/bin/pytest`, waiting cleanly for completion notification, and recording exact passed/failed/skipped counts in `04-SUMMARY.md`.
  </action>
  <verify>
    warehouse_sim/.venv/bin/pytest
  </verify>
  <done>
    Complete `warehouse_sim/.venv/bin/pytest` suite finishes with exit code `0` and all tests passing.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `npm --prefix warehouse_sim/frontend run verify` passes (`tsc --noEmit`, `vitest run`, `vite build`).
- [ ] Live full-stack `uvicorn` + `vite preview` smoke verification passes across SPA routes, proxied REST (`/api/profiles/load`, `/zones/*`, `/orders/timeline`, `/entities/*`), and live WebSockets (`/ws/simulation/*`).
- [ ] Full `warehouse_sim/.venv/bin/pytest` suite completes with exit code `0` and 0 failures.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] Zero regressions across backend (`pytest`) and frontend (`tsc`, `vitest`, `vite build`)
