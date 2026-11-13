# Technology Stack

> Refreshed on 2026-11-13 after Milestone `v1.0` completion

## Runtime

### Implemented (`warehouse_sim/` v1.0)
| Technology | Version | Purpose |
|------------|---------|---------|
| Python | `3.13.18` | `warehouse_sim/.venv` runtime for simulation core, ORM, service facade, CLI, and tests |
| SQLite | Embedded (stdlib `sqlite3` / SQLAlchemy) | Multi-state persistence (`WAL` mode, `PRAGMA foreign_keys=ON`, `busy_timeout=5000`) at `warehouse_sim/data/warehouse_sim.db` |
| Bash / PowerShell | Host shell | GSD validation & search scripts (`scripts/*.sh`, `scripts/*.ps1`) |

### Deferred to v2.0
| Technology | Version | Purpose |
|------------|---------|---------|
| FastAPI / Uvicorn | Unpinned | REST & throttled WebSocket server (`warehouse_sim/backend/`, `Documentation/06`) |
| Node.js / Vite / React 18+ / TypeScript | Unpinned | Digital Twin SPA (`warehouse_sim/frontend/`, `Documentation/07`) |

## Dependencies (`warehouse_sim/requirements.txt`)

| Package | Constraint | Purpose |
|---------|------------|---------|
| `sqlmodel` | `>=0.0.16` | SQLModel ORM models partitioned by `state_id` |
| `sqlalchemy` | `>=2.0.25` | SQLAlchemy 2.0 engine, `BEGIN IMMEDIATE` transactions, and `UnitOfWork` |
| `pydantic` | `>=2.6.0` | YAML config validation (`config_schema.py`) and service DTOs (`sim_service.py`) |
| `pyyaml` | `>=6.0.1` | Parsing `warehouse_sim/config/*.yaml` warehouse profiles |
| `numpy` | `>=2.1.0` | Deterministic `PCG64` PRNG and statistical order distributions |
| `rich` | `>=13.7.0` | CLI telemetry summary tables and `--demo-multi-state` output |
| `pytest` | `>=8.0.0` | Automated unit, integration, concurrency, CLI, and E2E determinism suite (`128` tests across `12` modules) |

## Repository Structure Inventory

| Area | Contents | Purpose |
|------|----------|---------|
| `warehouse_sim/src/` | `config_schema.py`, `database.py`, `models.py`, `generators/`, `simulation/`, `services/` | Core simulation engine, persistence, PIO generator, and service facade |
| `warehouse_sim/config/` | `default_warehouse.yaml`, `high_throughput_warehouse.yaml` | Validated warehouse profile definitions |
| `warehouse_sim/tests/` | 12 `test_*.py` modules (`128` tests) | Unit, integration, CLI, concurrency, and E2E determinism tests (~15 min full run) |
| `warehouse_sim/main.py` | CLI entrypoint | Single-run simulation runner and `--demo-multi-state` verifier |
| `Documentation/` | 8 specification files (`README.md`, `01`–`07`) | Technical specifications for v1.0 (`01`–`05`) and v2.0 (`06`–`07`) |
| `.gsd/` | `SPEC.md`, `ROADMAP.md`, `STATE.md`, `milestones/v1.0/` | GSD specs, refreshed architecture/stack, and archived v1.0 milestone artifacts |

## Operational Notes
- **Repository:** Local git repository (`master`, tag `v1.0`); no `git remote -v` configured.
- **Test Execution:** Run full regression suite with `warehouse_sim/.venv/bin/pytest` (~15 minutes runtime; allow completion without premature timeout).

---

*Last updated: 2026-11-13 (Milestone v1.0)*
