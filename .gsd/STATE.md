# STATE.md — Project Memory

> **Last Updated**: 2026-11-19 11:29
> **Milestone**: `v4.0` — Simplified Warehouse Simulator (`./simplified_warehouse_sim`)

## Current Position
- **Milestone**: `v4.0` — Simplified Discrete-Bucket Warehouse Simulator (`./simplified_warehouse_sim`)
- **Phase**: `4` — `CLI Runner, Reference Scenarios & Full Compliance Verification` (Phases `1`–`3` completed & verified)
- **Task**: Planning complete (`1-PLAN.md`, `2-PLAN.md`, `3-PLAN.md` in `.gsd/phases/4/`)
- **Status**: Paused at `2026-11-19 11:29` (ready for `/execute 4`)

## Last Session Summary
- Initialized **Milestone `v4.0`** via `/new-project` (`SPEC.md`, `REQUIREMENTS.md`, `ROADMAP.md`, `DECISIONS.md`).
- Executed and independently verified **Phase 1** (`7/7` must-haves in `.gsd/phases/1/VERIFICATION.md`), **Phase 2** (`8/8` must-haves in `.gsd/phases/2/VERIFICATION.md`), and **Phase 3** (`11/11` must-haves in `.gsd/phases/3/VERIFICATION.md`).
- Completed `/discuss-phase 4` (`ADR-V4-13`..`ADR-V4-15`) and `/plan 4` (`3` plans across `3` waves in `.gsd/phases/4/`).

## In-Progress Work
- None (clean working tree; all Phase 1–3 code/tests and Phase 4 plans are committed).

## Blockers
- None

## Context Dump

### Decisions Made
- `ADR-V4-01`..`ADR-V4-03`: Discrete time-bucket model, external Python optimizer via CLI, single-shot & rolling-horizon execution with full constraint verification.
- `ADR-V4-04`..`ADR-V4-06`: Explicit derived fields in JSON payloads (with builder/enrichment helpers), single-pass structured Section 4 pre-flight validation, dedicated `./simplified_warehouse_sim/.venv`.
- `ADR-V4-07`..`ADR-V4-09`: Unnormalized weighted Objective `J` (informational check by default, opt-in strict check), station capacity + inter-bucket work-splitting coupling with horizon-end closure, and rolling-horizon inventory/backlog carry-over (`I_{i,0}^{new} = round(I_{i,M})`, backlog rolled into `O_{i,1}^{new}`).
- `ADR-V4-10`..`ADR-V4-12`: `stdin`/`stdout` JSON pipe mode for `CLISolverAdapter`, `auto_enrich_outbound=True` default toggle, and pluggable solver adapters (`CLISolverAdapter`, `StaticScheduleSolverAdapter`, `CallableSolverAdapter`, `DeterministicBaselineSolverAdapter`).
- `ADR-V4-13`..`ADR-V4-15`: 5 CLI subcommands (`validate-inbound`, `verify-schedule`, `run-single-shot`, `run-rolling-horizon`, `baseline-optimizer`) via `python -m simplified_warehouse_sim` and `simplified-warehouse-sim`, YAML-only scenario configs, and JSON stdout with exit codes `0`/`1`/`2`/`3`/`4`.

### Files of Interest
- `warehouse_solver_interface_requirements.md`: Canonical Inbound/Outbound JSON schemas, pre-computation formulas, pre-flight checks, and solver interface contract.
- `.gsd/SPEC.md`, `.gsd/REQUIREMENTS.md`, `.gsd/ROADMAP.md`, `.gsd/DECISIONS.md`: Finalized Milestone `v4.0` specification, requirements (`REQ-V4-01`–`REQ-V4-09`), roadmap, and ADRs.
- `.gsd/phases/4/`: Phase 4 execution plans (`1-PLAN.md`, `2-PLAN.md`, `3-PLAN.md`) ready for `/execute 4`.
- `simplified_warehouse_sim/src/simplified_warehouse_sim/`: Implemented Phases 1–3 modules (`__init__.py`, `schemas.py`, `preprocessing.py`, `validation.py`, `schedule_verifier.py`, `simulator.py`, `solver_adapters.py`, `baseline_solver.py`, `orchestrator.py`).

## Next Steps
1. Run `/resume` or `/execute 4` to execute Phase 4 plans (`1-PLAN.md`..`3-PLAN.md`) and verify Phase 4 (`REQ-V4-08`, `REQ-V4-09`).
2. After Phase 4 passes verification, archive/complete Milestone `v4.0`.
