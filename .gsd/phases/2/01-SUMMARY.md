# Plan 2.01 Summary: Dependencies, Core Backend Schemas, and Engine Cadence / Error Fixes

## Objective
Establish the prerequisite web and async runtime dependencies (`fastapi`, `uvicorn`, `websockets`, `httpx`), tune the `SimulationManager` background run-loop cadence to ~30 Hz (33.3 ms wall-clock) with reliable exception surfacing, and define all Pydantic wire models in `warehouse_sim/backend/schemas.py` including the unified `EntityInspectorDetail` schema.

## Executed Tasks
| Task | Description | Status | Commit |
|------|-------------|--------|--------|
| 1 | Install Backend Dependencies in venv (`fastapi`, `uvicorn`, `websockets`, `httpx`) | Completed | `ffd5f98` |
| 2 | Tune SimulationManager Cadence (~30 Hz) and Surface Run-Loop Exceptions in `last_error` | Completed | `a9c9891` |
| 3 | Create Backend Pydantic Schemas (`backend/schemas.py`) and Unit Tests | Completed | `9780dba` |

## Verification
- Dependencies installed into `warehouse_sim/.venv` alongside existing packages and recorded in `requirements.txt`.
- `SimulationManager` run loop tuned to 0.0333 s wall slice (~30 Hz) with `last_error` recording and graceful pause on unhandled exceptions; verified with `test_sim_service.py` (35 tests passed).
- All wire models and DTO re-exports defined in `warehouse_sim/backend/schemas.py` (`LoadProfileRequest`, `SimulationControlRequest`, `GenerateOrdersRequest`, `GenerateOrdersResponse`, `SavedStateItem`, `ProfileWithStatesDTO`, `WSClientCommand`, `EntityInspectorDetail`).
- Pydantic v2 validation constraints (counts, numerical ranges, discriminated action literals, entity types) and JSON serialization verified with `test_backend_schemas.py` (34 tests passed).
- Combined targeted test suite passed: 69 passed in 18.94s without regressions.

## Deviations
None.

## Next Steps
Proceed to Plan 2.02: Multi-Profile Runner Registry, FastAPI App Factory & Throttled WebSocket Broadcaster (`.gsd/phases/2/02-PLAN.md`).
