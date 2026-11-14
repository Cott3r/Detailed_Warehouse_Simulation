# Technology Stack

> Refreshed on 2026-11-14 after Milestone `v2.0` completion

## Runtime

| Technology | Version / Location | Purpose |
|------------|--------------------|---------|
| Python | `3.13.18` (`warehouse_sim/.venv`) | Simulation core, ORM, FastAPI backend, CLI, and `pytest` suite |
| SQLite | Embedded (`WAL` mode, `PRAGMA foreign_keys=ON`) | Multi-state persistence & interval replay logs (`warehouse_sim/src/data/warehouse_sim.db`) |
| FastAPI / Uvicorn | `warehouse_sim/requirements.txt` | REST API and 20–30 Hz throttled WebSocket server (`warehouse_sim/backend/`) |
| Node.js / Vite / React 18+ / TypeScript | `warehouse_sim/frontend/package.json` | Digital Twin SPA (`warehouse_sim/frontend/`) |

## Key Dependencies

### Backend (`warehouse_sim/requirements.txt`)
- `sqlmodel` (`>=0.0.16`), `sqlalchemy` (`>=2.0.25`) — State-partitioned ORM and `UnitOfWork`
- `pydantic` (`>=2.6.0`), `pyyaml` (`>=6.0.1`) — Config validation and REST/WS schemas
- `numpy` (`>=2.1.0`) — Deterministic `PCG64` PRNG and statistical PIO generation
- `fastapi`, `uvicorn[standard]`, `websockets`, `httpx` — Web API, WS broadcaster, and `TestClient`
- `rich` (`>=13.7.0`), `pytest` (`>=8.0.0`) — CLI output and automated testing

### Frontend (`warehouse_sim/frontend/package.json`)
- `react` (`^18.x`), `typescript`, `vite` — SPA runtime & build (`tsc && vite build`)
- `tailwindcss` — Industrial dark-mode HMI styling
- `zustand` — `useSimStore` state & WebSocket management
- `lucide-react` — Equipment, operator, and control iconography
- `vitest`, `@testing-library/react`, `jsdom` — Frontend unit & component tests (`12` files / `97` tests)

## Repository Structure Inventory

| Area | Contents | Purpose |
|------|----------|---------|
| `warehouse_sim/src/` | `config_schema.py`, `database.py`, `models.py`, `generators/`, `simulation/`, `services/` | Core simulation engine, `MovementRecorder`, persistence, and service facade |
| `warehouse_sim/backend/` | `main.py`, `routes.py`, `runtime.py`, `schemas.py`, `websocket.py` | FastAPI REST + WebSocket server |
| `warehouse_sim/frontend/` | `src/types/`, `src/services/`, `src/store/`, `src/components/`, `src/__tests__/` | React 18+ TypeScript Digital Twin SPA |
| `warehouse_sim/config/` | `default_warehouse.yaml`, `high_throughput_warehouse.yaml` | Validated warehouse profile definitions |
| `warehouse_sim/tests/` | Python `pytest` suite | Unit, integration, rewind determinism, and full-stack E2E tests |
| `AGENTS.md` | Workspace agent rules | Forbids polling long-running background test tasks |
| `.gsd/` | `SPEC.md`, `ROADMAP.md`, `STATE.md`, `milestones/v1.0/`, `milestones/v2.0/` | GSD specs, refreshed architecture/stack, and archived milestone artifacts |

## Operational Notes
- **Test Execution:**
  - Frontend: `npm --prefix warehouse_sim/frontend test` & `npm --prefix warehouse_sim/frontend run build`
  - Backend (full): `warehouse_sim/.venv/bin/pytest` takes **>15 minutes**; run in background and wait for completion notification without polling (see `AGENTS.md`).

---

*Last updated: 2026-11-14 (Milestone v2.0)*
