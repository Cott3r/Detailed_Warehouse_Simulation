# Technology Stack

> Refreshed on 2026-11-23 after Milestone `v7.0` completion

## Runtimes

| Technology | Version / Location | Purpose |
|------------|--------------------|---------|
| Python (`warehouse_sim`) | `3.13` (`warehouse_sim/.venv`) | Continuous-time simulation core, ORM, FastAPI backend, CLI, and `pytest` suite |
| Python (`simplified_warehouse_sim`) | `3.13` (`simplified_warehouse_sim/.venv`) | Discrete-bucket simulator, Section 3/4 verifier, CLI pipe orchestrator, and `pytest` suite |
| SQLite | Embedded (`WAL` mode, `PRAGMA foreign_keys=ON`) | Multi-state branching persistence & interval/statistics replay logs (`warehouse_sim/src/data/warehouse_sim.db`) |
| FastAPI / Uvicorn | `warehouse_sim/requirements.txt` | REST API and 20–30 Hz throttled WebSocket server (`warehouse_sim/backend/`) |
| Node.js / Vite / React 18+ / TypeScript | `warehouse_sim/frontend/package.json` | Multi-route Digital Twin SPA (`warehouse_sim/frontend/`) |

## Key Dependencies

### `warehouse_sim` Backend (`warehouse_sim/requirements.txt`)
- `sqlmodel` (`>=0.0.16`), `sqlalchemy` (`>=2.0.25`) — State-partitioned ORM, branch lineage, and `UnitOfWork`
- `pydantic` (`>=2.6.0`), `pyyaml` (`>=6.0.1`) — Config validation and REST/WS schemas
- `numpy` (`>=2.1.0`) — Deterministic `PCG64` PRNG and statistical PIO generation
- `fastapi`, `uvicorn[standard]`, `websockets`, `httpx` — Web API, WS broadcaster, and `TestClient`
- `rich` (`>=13.7.0`), `pytest` (`>=8.0.0`) — CLI output and automated testing (`27` files / `406` tests)

### `warehouse_sim` Frontend (`warehouse_sim/frontend/package.json`)
- `react` (`^18.3.1`), `react-dom` (`^18.3.1`), `typescript` (`^5.4.2`), `vite` (`^5.1.6`) — SPA runtime & build (`server.proxy` + `preview.proxy` for `/api` and `/ws`)
- `react-router-dom` (`^6.30.6`) — Client-side routing (`/`, `/zones/*`, `/orders`, `/statistics`)
- `tailwindcss` (`^3.4.1`) — Industrial dark-mode HMI styling
- `zustand` (`^4.5.2`) — `useSimStore` state, branching, statistics, & WebSocket management
- `lucide-react` (`^0.359.0`) — Equipment, operator, chart, and control iconography
- `vitest` (`^1.4.0`), `@testing-library/react` (`^14.2.1`), `jsdom` (`^24.0.0`) — Frontend unit & component tests (`25` files / `342` tests)

### `simplified_warehouse_sim` (`simplified_warehouse_sim/requirements.txt` & `pyproject.toml`)
- `pydantic` (`>=2.0`) — Strict Section 2/3/5.1/5.2 JSON payload models (`extra="forbid"`) and scenario schemas
- `pyyaml` (`>=6.0`) — YAML-only scenario configuration loading (`yaml.safe_load`)
- `pytest` (`>=8.0`) — Automated unit, integration, CLI, and requirements-compliance tests (`11` files / `150` tests)
- Console script `simplified-warehouse-sim` & `python -m simplified_warehouse_sim` (`simplified_warehouse_sim/cli.py`, `__main__.py`)

## Repository Structure Inventory

| Area | Contents | Purpose |
|------|----------|---------|
| `warehouse_sim/src/` | `config_schema.py`, `database.py`, `models.py`, `generators/`, `simulation/`, `services/` | Continuous-time simulation engine, configurable corridor lanes, `MovementRecorder`, branching persistence, and service facade |
| `warehouse_sim/backend/` | `main.py`, `routes.py`, `runtime.py`, `schemas.py`, `websocket.py` | FastAPI REST + WebSocket server |
| `warehouse_sim/frontend/` | `src/constants/`, `src/hooks/`, `src/pages/`, `src/components/`, `src/store/`, `src/services/`, `src/utils/`, `src/types/` | React 18+ TypeScript Digital Twin SPA |
| `warehouse_sim/config/` | `default_warehouse.yaml`, `default_warehouse_zero_reserve.yaml`, `high_throughput_warehouse.yaml` | Validated warehouse profile definitions |
| `warehouse_sim/tests/` | Python `pytest` suite (`27` files, `406` tests) | Unit, integration, corridor-lane, branching/statistics, concurrency-stagger, rewind determinism, and E2E tests |
| `warehouse_sim/run.sh` | Unified shell runner | Starts UI (`uvicorn` + Vite), backend/frontend, CLI, demo, or tests |
| `simplified_warehouse_sim/src/simplified_warehouse_sim/` | `schemas.py`, `preprocessing.py`, `validation.py`, `schedule_verifier.py`, `simulator.py`, `solver_adapters.py`, `baseline_solver.py`, `orchestrator.py`, `scenarios.py`, `cli.py`, `__main__.py` | Discrete-bucket simulator, Section 3/4 verifiers, CLI pipe adapters, and orchestrator |
| `simplified_warehouse_sim/scenarios/` | `section_5_example.yaml`, `rolling_horizon_example.yaml`, `strict_deadline_example.yaml` | Reference YAML scenario configs |
| `simplified_warehouse_sim/tests/` | Python `pytest` suite (`11` files, `150` tests) | Full unit, CLI, subprocess pipe, and `warehouse_solver_interface_requirements.md` compliance suite |
| `simplified_warehouse_sim/run.sh` | Unified shell runner | Runs rolling-horizon CLI pipe demo, single-shot, validation/verification, CLI passthrough, or `pytest` |
| `warehouse_solver_interface_requirements.md` | Canonical interface spec | Section 1–5 mathematical formulation, pre-flight checks, and JSON wire schemas |
| `AGENTS.md` | Workspace agent rules | Forbids polling long-running background test tasks |
| `.gsd/` | `SPEC.md`, `ROADMAP.md`, `STATE.md`, `ARCHITECTURE.md`, `STACK.md`, `milestones/v1.0`–`v7.0/` | GSD specs, refreshed architecture/stack, and archived milestone artifacts |

## Operational Notes
- **Quick Launchers:**
  - `./warehouse_sim/run.sh` (Digital Twin UI), `./warehouse_sim/run.sh cli ...`, `./warehouse_sim/run.sh test`
  - `./simplified_warehouse_sim/run.sh` (rolling-horizon CLI pipe demo), `./simplified_warehouse_sim/run.sh single-shot`, `./simplified_warehouse_sim/run.sh test`
- **Test Execution:**
  - `simplified_warehouse_sim`: `./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests -q` (`150` tests, ~14s)
  - `warehouse_sim` Frontend: `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`)
  - `warehouse_sim` Backend (full): `warehouse_sim/.venv/bin/pytest` takes **>15 minutes**; run in background and wait for completion notification without polling (see `AGENTS.md`).

---

*Last updated: 2026-11-23 (Milestone v7.0)*
