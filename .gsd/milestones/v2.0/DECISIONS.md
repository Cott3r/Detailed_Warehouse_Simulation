# Decisions

> Previous milestone decisions archived in `.gsd/milestones/v1.0/DECISIONS.md`

---

## ADR-v2-01: Milestone v2.0 Directory Layout & Phase Structure (2026-11-13)
- **Context:** `Documentation/06_Historical_Replay_and_FastAPI_Backend.md` references `src/api/*` and `src/simulation/recorder.py`, while `SPEC.md` and `STATE.md` from v1.0 reserved `warehouse_sim/backend/` and `warehouse_sim/frontend/` for v2.0.
- **Decision:**
  1. Place the FastAPI REST + WebSocket backend in `warehouse_sim/backend/` and the React 18+ TypeScript frontend in `warehouse_sim/frontend/` (while keeping core simulation extensions like `MovementRecorder` in `warehouse_sim/src/simulation/recorder.py` and models in `warehouse_sim/src/models.py`).
  2. Structure Milestone `v2.0` into 4 phases:
     - **Phase 1:** Historical Replay Persistence & `MovementRecorder` Engine Integration
     - **Phase 2:** FastAPI REST & 20–30 Hz WebSocket Backend (`warehouse_sim/backend/`)
     - **Phase 3:** React Digital Twin Core Map, Live Stream & Zone/Corridor Visualization (`warehouse_sim/frontend/`)
     - **Phase 4:** Historical Replay Scrubber, Entity Inspector, Order Generator Modal & E2E Verification
- **Consequences:** Preserves clean separation between core simulation engine (`warehouse_sim/src/`), web backend (`warehouse_sim/backend/`), and React SPA (`warehouse_sim/frontend/`).
