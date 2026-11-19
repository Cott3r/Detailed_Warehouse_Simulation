# STATE.md — Project Memory

> **Last Updated**: 2026-11-19 11:53
> **Milestone**: `v4.0` — Simplified Warehouse Simulator (`./simplified_warehouse_sim`)

## Current Position
- **Milestone**: `v4.0` — Simplified Discrete-Bucket Warehouse Simulator (`./simplified_warehouse_sim`)
- **Phase**: `4` (completed) — `CLI Runner, Reference Scenarios & Full Compliance Verification` (Phases `1`–`4` completed & verified)
- **Task**: All tasks complete (`1-PLAN.md`..`3-PLAN.md` executed; `11/11` must-haves verified in `.gsd/phases/4/VERIFICATION.md`)
- **Status**: Verified

## Last Session Summary
- Phase `4` executed successfully: `3` plans (`1-PLAN.md`..`3-PLAN.md`), `8` tasks completed across `3` waves, `0` deviations.
- Independent verification passed (`11/11` must-haves in `.gsd/phases/4/VERIFICATION.md`).
- All Milestone `v4.0` phases (`1`–`4`) are now complete and verified.

## In-Progress Work
- None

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
- `.gsd/SPEC.md`, `.gsd/REQUIREMENTS.md`, `.gsd/ROADMAP.md`, `.gsd/DECISIONS.md`: Milestone `v4.0` specification, requirements (`REQ-V4-01`–`REQ-V4-09` complete), roadmap, and ADRs.
- `.gsd/phases/4/VERIFICATION.md`: Independent verification report (`11/11` must-haves verified).
- `simplified_warehouse_sim/`: Complete package (`schemas.py`, `preprocessing.py`, `validation.py`, `schedule_verifier.py`, `simulator.py`, `solver_adapters.py`, `baseline_solver.py`, `orchestrator.py`, `scenarios.py`, `cli.py`, `__main__.py`), canonical YAML scenarios, README, and `pytest` suite.

## Next Steps
1. All Milestone `v4.0` phases are complete and verified — archive/complete Milestone `v4.0` (`/complete-milestone`).
