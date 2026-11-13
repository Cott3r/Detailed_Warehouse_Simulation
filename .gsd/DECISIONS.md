# DECISIONS.md — Architecture Decision Records

| ID | Date | Decision | Rationale |
|----|------|----------|-----------|
| ADR-01 | 2026-11-13 | Scope v1.0 to Simulation Core + CLI + PIO Generator (Docs 01–05); defer FastAPI backend & React frontend (Docs 06–07) to v2.0 | Keeps v1.0 focused on deterministic simulation core and CLI verification |
| ADR-02 | 2026-11-13 | Place all v1.0 code under `warehouse_sim/` (`src/`, `config/`, `tests/`, `data/`, `main.py`, `.venv/`) | Clean separation for future `warehouse_sim/backend/` and `warehouse_sim/frontend/` |
| ADR-03 | 2026-11-13 | Defer `MovementLog`, `TelemetrySample`, and `MovementRecorder` to v2.0 | Avoids unused replay tables in v1.0 schema |
| ADR-04 | 2026-11-13 | Treat `10,000x` speed as a performance goal rather than a hard pass/fail limit | Ensures determinism and SQLite durability are never compromised for wall-clock timing |
| ADR-05 | 2026-11-13 | On `HIGH_BAY_STOCKOUT`, transition `PIO` to `OrderStatus.BLOCKED`; skip auto-replenishment in v1.0 | Simplifies v1.0 inventory boundary while preserving explicit stockout state |
| ADR-06 | 2026-11-13 | Default SQLite database path to `warehouse_sim/data/warehouse_sim.db` | Consistent persistence location for CLI and tests |
