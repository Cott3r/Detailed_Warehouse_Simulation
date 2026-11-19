---
phase: 4
plan: 2
completed_at: 2026-11-19T22:50:05+01:00
duration_minutes: 5
---

# Summary: Plan 4.2 — FastAPI E2E Mid-Run Rewind Determinism & Physical Exact-Order Execution

## Results
- 2/2 tasks completed and committed atomically
- Full targeted E2E suite `warehouse_sim/tests/test_e2e_digital_twin.py` passed (`9 passed` in `40.14s`)

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Add FastAPI E2E mid-run checkpoint and rewind_to_time(> 0) replay parity test under live PIO config mutations | `d6e08bb` | ✅ |
| 2 | Add FastAPI E2E full physical execution and historical REPLAY scrub test for exact orders | `91e9283` | ✅ |

## Deviations Applied
- **[Rule 3 - Blocking] Worktree `.venv` path resolution:** `warehouse_sim/.venv` is gitignored and exists in the primary repository worktree (`/home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv`), so `pytest` was invoked via `PYTHONPATH=. /home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/python -m pytest ...` after verifying `warehouse_sim.__file__` resolves to this subagent worktree.
- **[Rule 1 - Bug / Test Adjustment] Pre-rewind vs. post-rewind `run_status`:** Stepping from load without `start()` leaves `run_status == "INITIALIZED"`, whereas `restore_checkpoint_into_active()` during `rewind` sets `run_status == "PAUSED"`. `test_e2e_mid_run_rewind_determinism_under_dynamic_pio_config` asserts `state_75_rew["run_status"] == "PAUSED"` and exact equality across all 15 physical/telemetry/corridor snapshot fields alongside bit-for-bit `compute_state_digest()` equality.
- **[Rule 2 - Missing Critical Verification] Upstream `RPO` + `CORRIDOR_B` coverage in exact-order flow:** Because `default_warehouse.yaml` starts with `20` cases of `SKU-1001` and `10` cases of `SKU-3002` in `ZONE_3_SCP_RESERVE`, the initial `SKU-1001: 3, SKU-3002: 2` exact order completes directly from Picking Reserve. After completing all assertions for that order, `test_e2e_exact_orders_full_physical_flow_and_replay_scrub` triggers a second `mode: "exact"` order (`SKU-3002: 12`) exceeding the remaining 8 reserve cases to verify full `RPO -> ZONE_2_REPACKING -> CORRIDOR_B -> ZONE_3_SCP_RESERVE -> CORRIDOR_C -> ZONE_4_PICKING -> CORRIDOR_D -> ZONE_5_SHIPPING_BUFFER` execution and `CORRIDOR_B` `REPLAY` scrubbing.

## Files Changed
- `warehouse_sim/tests/test_e2e_digital_twin.py` — Appended `test_e2e_mid_run_rewind_determinism_under_dynamic_pio_config` (`d6e08bb`) and `test_e2e_exact_orders_full_physical_flow_and_replay_scrub` (`91e9283`).

## Verification
- `PYTHONPATH=. /home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/python -m pytest warehouse_sim/tests/test_e2e_digital_twin.py -k "test_e2e_mid_run_rewind_determinism_under_dynamic_pio_config" -v`: ✅ `1 passed, 7 deselected` (`4.45s`)
- `PYTHONPATH=. /home/gsoc-thomas/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/python -m pytest warehouse_sim/tests/test_e2e_digital_twin.py -v`: ✅ `9 passed` (`40.14s`)

## Must-Haves Confirmed
- FastAPI `POST /control` `rewind` to `target_sim_time=75.0 > t_ckpt=45.0 > 0` after live `PUT /orders/config` mutations (`exact_queue` + interval change + post-exhaustion statistical override) reproduces bit-for-bit identical `state_digest`, `orders/config` (`exact_wave_cursor=2`, `remaining_exact_waves=1`, `next_wave_sim_time=85.0`), `orders/timeline`, and `/state` payload fields.
- FastAPI `POST /control` `restart` restores `t=0.0` GENESIS `state_digest`, `auto_mode="statistical"`, `auto_generate_pios=True`, and `exact_wave_cursor=0`.
- Exact orders (`mode="exact"`) execute end-to-end across all 5 zones and corridors to `SHIPPED` / `COMPLETED` with exact SKU/case line quantities and valid REST & WebSocket `REPLAY` progress scrubbing (`0.0 <= progress <= 1.0`).
