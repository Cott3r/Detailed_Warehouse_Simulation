# STATE.md — Project Memory

> **Last Updated**: 2026-11-13 21:05
> **Milestone**: v2.0 — Historical Replay Recorder, FastAPI Backend & React Digital Twin Webpage

## Current Position
- **Milestone**: `v2.0`
- **Phase**: Not started (Phases 1–4 planned)
- **Status**: Milestone planned

## Last Session Summary
- Initialized Milestone `v2.0` based on `Documentation/06_Historical_Replay_and_FastAPI_Backend.md` and `Documentation/07_React_Frontend_and_Visualization.md`.
- Confirmed 4-phase breakdown and directory layout (`warehouse_sim/backend/` for FastAPI backend, `warehouse_sim/frontend/` for React Digital Twin frontend, `warehouse_sim/src/simulation/recorder.py` for `MovementRecorder`).
- Updated `.gsd/SPEC.md`, `.gsd/ROADMAP.md`, `.gsd/DECISIONS.md`, and `.gsd/STATE.md`.

## In-Progress Work
- None — ready for `/plan 1`.

## Blockers
- None

## Context Dump

### Persistent Operational Notes
- **Directory Layout:** Core simulation lives under `warehouse_sim/src/`, FastAPI backend under `warehouse_sim/backend/`, and React 18+ TypeScript frontend under `warehouse_sim/frontend/`.
- **Database Path:** Default SQLite DB at `warehouse_sim/data/warehouse_sim.db` with `WAL`, `busy_timeout=5000`, and `PRAGMA foreign_keys=ON`.
- **Pytest Suite Runtime:** Running the full `warehouse_sim/.venv/bin/pytest` suite takes **~15 minutes** (measured `720.0s` in v1.0 Phase 4 verification across 128 tests); AI agents running the full suite must wait for completion via background task notification rather than killing or assuming a hang. Targeted test files can be run individually during development.
- **Archived v1.0 Decisions:** Full v1.0 ADRs and Phase 1–4 decisions are archived in `.gsd/milestones/v1.0/DECISIONS.md`.

### Files of Interest
- `.gsd/SPEC.md`: Updated specification including v2.0 goals and success criteria
- `.gsd/ROADMAP.md`: v2.0 4-phase roadmap and must-haves
- `Documentation/06_Historical_Replay_and_FastAPI_Backend.md`: Backend & `MovementRecorder` specification
- `Documentation/07_React_Frontend_and_Visualization.md`: React Digital Twin UI specification

## Next Steps
1. Run `/plan 1` to create execution plans for **Phase 1: Historical Replay Persistence & `MovementRecorder` Engine Integration**.
