# Technology Stack

> Refreshed on 2026-11-18 after Milestone `v3.0` completion

## Runtime

| Technology | Version / Location | Purpose |
|------------|--------------------|---------|
| Python | `3.13` (`warehouse_sim/.venv`) | Simulation core, ORM, FastAPI backend, CLI, and `pytest` suite |
| SQLite | Embedded (`WAL` mode, `PRAGMA foreign_keys=ON`) | Multi-state persistence & interval replay logs (`warehouse_sim/src/data/warehouse_sim.db`) |
| FastAPI / Uvicorn | `warehouse_sim/requirements.txt` | REST API and 20–30 Hz throttled WebSocket server (`warehouse_sim/backend/`) |
| Node.js / Vite / React 18+ / TypeScript | `warehouse_sim/frontend/package.json` | Multi-route Digital Twin SPA (`warehouse_sim/frontend/`) |

## Key Dependencies

### Backend (`warehouse_sim/requirements.txt`)
- `sqlmodel` (`>=0.0.16`), `sqlalchemy` (`>=2.0.25`) — State-partitioned ORM and `UnitOfWork`
- `pydantic` (`>=2.6.0`), `pyyaml` (`>=6.0.1`) — Config validation and REST/WS schemas
- `numpy` (`>=2.1.0`) — Deterministic `PCG64` PRNG and statistical PIO generation
- `fastapi`, `uvicorn[standard]`, `websockets`, `httpx` — Web API, WS broadcaster, and `TestClient`
- `rich` (`>=13.7.0`), `pytest` (`>=8.0.0`) — CLI output and automated testing (`21` files / `257` tests)

### Frontend (`warehouse_sim/frontend/package.json`)
- `react` (`^18.3.1`), `react-dom` (`^18.3.1`), `typescript` (`^5.4.2`), `vite` (`^5.1.6`) — SPA runtime & build (`server.proxy` + `preview.proxy` for `/api` and `/ws`)
- `react-router-dom` (`^6.30.6`) — Client-side routing (`/`, `/zones/*`, `/orders`)
- `tailwindcss` (`^3.4.1`) — Industrial dark-mode HMI styling
- `zustand` (`^4.5.2`) — `useSimStore` state & WebSocket management
- `lucide-react` (`^0.359.0`) — Equipment, operator, and control iconography
- `vitest` (`^1.4.0`), `@testing-library/react` (`^14.2.1`), `jsdom` (`^24.0.0`) — Frontend unit & component tests (`17` files / `196` tests)

## Repository Structure Inventory

| Area | Contents | Purpose |
|------|----------|---------|
| `warehouse_sim/src/` | `config_schema.py`, `database.py`, `models.py`, `generators/`, `simulation/`, `services/` | Core simulation engine, parallel corridor lanes, `MovementRecorder`, persistence, and service facade |
| `warehouse_sim/backend/` | `main.py`, `routes.py`, `runtime.py`, `schemas.py`, `websocket.py` | FastAPI REST + WebSocket server |
| `warehouse_sim/frontend/` | `src/constants/`, `src/hooks/`, `src/pages/`, `src/components/`, `src/store/`, `src/services/`, `src/utils/`, `src/types/` | React 18+ TypeScript Digital Twin SPA |
| `warehouse_sim/config/` | `default_warehouse.yaml`, `high_throughput_warehouse.yaml` | Validated warehouse profile definitions |
| `warehouse_sim/tests/` | Python `pytest` suite (`21` files, `257` tests) | Unit, integration, corridor-lane, rewind determinism, and full-stack E2E tests |
| `AGENTS.md` | Workspace agent rules | Forbids polling long-running background test tasks |
| `.gsd/` | `SPEC.md`, `ROADMAP.md`, `STATE.md`, `milestones/v1.0/`, `milestones/v2.0/`, `milestones/v3.0/` | GSD specs, refreshed architecture/stack, and archived milestone artifacts |

## Operational Notes
- **Test Execution:**
  - Frontend: `npm --prefix warehouse_sim/frontend run verify` (`tsc --noEmit && vitest run && vite build`)
  - Backend (full): `warehouse_sim/.venv/bin/pytest` takes **>15 minutes** (26m32s in Phase 5 verification); run in background and wait for completion notification without polling (see `AGENTS.md`).

---

*Last updated: 2026-11-18 (Milestone v3.0)*
