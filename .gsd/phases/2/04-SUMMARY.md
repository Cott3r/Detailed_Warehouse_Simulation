---
phase: 2
plan: 4
completed_at: 2026-11-23T17:13:30+01:00
duration_minutes: 17
---

# Summary: Phase 2 Plan 04 — Bounded REST APIs, `/catalog` Search & WebSocket Budget Verification

## Results
- 3/3 tasks completed and committed atomically
- All verifications passed (`205 passed` across targeted API, service, schema, branching, and scalability pytest suites; `0` failures, `0` skips)
- Confirmed `warehouse_sim/src/data/warehouse_sim.db*` was never touched or staged

## Tasks Completed
| Task | Description | Commit | Status |
|------|-------------|--------|--------|
| 1 | Bounded `/orders/config` catalog preview and `GET /catalog` search across service, schemas, runtime, and routes | `9d1762d` | ✅ |
| 2 | Auto-paginated/searchable `get_zone_detail` and bounded `get_timeline` / `get_extended_statistics` with SKU lookup | `5a433cf` | ✅ |
| 3 | `test_scalability_api.py` covering 10k-SKU REST bounds, catalog/zone search, SKU stats, and WS `< 64 KB` budget | `2b05c8c` | ✅ |

## Implemented Endpoints & Schema Changes
- **Service (`warehouse_sim/src/services/sim_service.py`):**
  - Added `CatalogSearchResultDTO` and extended `PIOConfigSnapshot` (`catalog_total_count`, `catalog_is_truncated`).
  - Added lazy cached sorted catalog index (`_get_catalog_index`) keyed by `(self._config, len(items))` on `SimulationManager`.
  - Updated `get_pio_config(include_catalog=None, catalog_preview_limit=50)` (full catalog when `<= 200` SKUs or `include_catalog=True`, 50-item preview when `> 200` SKUs, empty when `include_catalog=False`).
  - Added `search_catalog(q=None, abc_class=None, limit=50, offset=0)` with exact (`rank 0`), prefix (`rank 1`), and substring (`rank 2`) ranking.
  - Extended `SimulationStatisticsDTO` with `catalog_sku_count`, `hb_active_sku_count`, `scp_active_sku_count`, `is_truncated`.
  - Updated `get_timeline(..., include_per_item=None)` and `get_extended_statistics(..., skus=None, top_n=None)` using SQL `GROUP BY` (LIVE) or single-pass `MovementLog` reconstruction (REPLAY) + `MovementRecorder.get_per_item_history` for arbitrary non-Top-50 SKU time series while preserving full-map behavior at `<= 100` SKUs.
  - Updated `get_zone_detail(...)` with single-pass lightweight `MovementLog` tuple loading (eliminating redundant double DB snapshot + log scans), zone-wide SKU totals before slicing, auto-pagination above `1000` LUs (`limit=100`) or `200` SKUs (`sku_limit=100`), LU/SKU search & filters, and `zone_1_hb` / `zone_3_scp` aliases.
- **Schemas (`warehouse_sim/backend/schemas.py`):**
  - Added `CatalogSearchResponse` (exported in `__all__` alongside `CatalogSearchResultDTO`).
  - Added `catalog_total_count` and `catalog_is_truncated` to `PIOConfigResponse`.
  - Added `catalog_sku_count`, `hb_active_sku_count`, `scp_active_sku_count`, `is_truncated` to `SimulationStatisticsResponse`.
  - Added `filtered_lus_count`, `has_more_lus`, `total_skus_count`, `filtered_skus_count`, `has_more_skus`, `is_paginated` to `ZoneDetailResponse`.
- **Runtime & Routes (`warehouse_sim/backend/runtime.py`, `warehouse_sim/backend/routes.py`):**
  - Added `GET /api/simulation/{profile_id}/catalog` (`q`, `abc_class`, `limit`, `offset`).
  - Updated `GET /api/simulation/{profile_id}/orders/config` (`include_catalog`), `GET /api/simulation/{profile_id}/timeline` (`include_per_item`), `GET /api/simulation/{profile_id}/statistics` (`skus`, `top_n`), and `GET /api/simulation/{profile_id}/zones/{zone_id}` (`limit`, `offset`, `search`, `lu_type`, `sku_filter`, `sku_limit`, `sku_offset`, `sku_search`).

## Deviations Applied
- [Rule 1 - Plan alignment / Bug prevention] Mapped plan prose names (`SimulationService`, `AvailableCatalogItem`, `hb_units_by_sku`, `scp_trays_by_sku`) to actual repository symbols (`SimulationManager`, `AvailableCatalogItemSchema`, `high_bay_pallets_by_item`, `scp_reserve_cases_by_item`).
- [Rule 2 - Missing Critical] Added `zone_1_hb`/`zone-1-hb` and `zone_3_scp`/`zone-3-scp` aliases to `canonical_map`, supported `ZoneLUExplorer` filter tokens (`FULL`, `PARTIAL`, `INHOMOGENEOUS`, `ROBOT_OK`, `MANUAL_ONLY`) in `lu_type`, and merged `get_per_item_history` requested SKU series with Top-N `TelemetrySample` series in `get_extended_statistics` so both Top-N and arbitrary `?skus=` entries remain populated.

## Empirical Measurements on `warehouse_10000_skus`
| Endpoint / Frame | Size (Bytes) | Budget | Notes |
|---|---|---|---|
| `GET /api/simulation/warehouse_10000_skus/orders/config` | `11,093` B | `< 32,768` B | `50` preview items (`catalog_total_count=10000`, `catalog_is_truncated=True`) |
| `GET /api/simulation/warehouse_10000_skus/catalog?q=SKU-08421` | `379` B | bounded | Exact hit ranked first (`0.004s`) |
| `GET /api/simulation/warehouse_10000_skus/zones/zone_1_hb` | `62,415` B | `< 65,536` B | `100`/`29,510` LUs, `100`/`10,000` SKUs, `is_paginated=True` |
| `GET /api/simulation/warehouse_10000_skus/zones/zone_3_scp` | `43,058` B | `< 65,536` B | `100`/`2,500` trays, `100`/`1,461` stocked SKUs, `is_paginated=True` |
| `GET /api/simulation/warehouse_10000_skus/statistics?skus=SKU-08421` | `2,908` B | `< 128,000` B | `Top-20` + `SKU-08421` in `current` and `series` |
| `GET /api/simulation/warehouse_10000_skus/timeline` | `895` B | `< 65,536` B | Aggregate-only series (`{}` per-item maps) |
| WS `initial` frame | `32,636` B | `< 65,536` B | `active_sku_count=10000`, `is_truncated=True` |
| WS `tick_1` frame (`sim_time=5.0`) | `37,233` B | `< 65,536` B | Live stepped snapshot |
| WS `tick_2` frame (`sim_time=10.0`) | `37,274` B | `< 65,536` B | Live stepped snapshot |
| WS `scrub` frame (`mode=REPLAY`, `sim_time=0.0`) | `33,038` B | `< 65,536` B | Replay scrubbed snapshot |

## Files Changed
- `warehouse_sim/src/services/sim_service.py` — Bounded PIO catalog preview, catalog search service, paginated/searchable zone detail, and SKU-projected statistics/timeline
- `warehouse_sim/backend/schemas.py` — `CatalogSearchResponse` and truncation/pagination fields on `PIOConfigResponse`, `SimulationStatisticsResponse`, and `ZoneDetailResponse`
- `warehouse_sim/backend/runtime.py` — `ProfileRunner.search_catalog`, `get_pio_config`, `get_zone_detail`, and `get_statistics` forwarding
- `warehouse_sim/backend/routes.py` — `GET /catalog` route and query parameters on `/orders/config`, `/timeline`, `/statistics`, `/zones/{zone_id}`
- `warehouse_sim/tests/test_scalability_api.py` — 371-line 10k-SKU API & WebSocket scalability test suite

## Verification
- `PYTHONPATH=. /home/astegger/Documents/Documents/Master_Thesis/Detailed_Warehouse/warehouse_sim/.venv/bin/pytest warehouse_sim/tests/test_scalability_api.py warehouse_sim/tests/test_api_routes.py warehouse_sim/tests/test_api_pio_orders.py warehouse_sim/tests/test_api_branching_and_statistics.py warehouse_sim/tests/test_sim_service.py warehouse_sim/tests/test_sim_service_pio_config.py warehouse_sim/tests/test_sim_service_recorder.py warehouse_sim/tests/test_backend_schemas.py warehouse_sim/tests/test_sim_service_branching.py -v`: ✅ `205 passed in 79.90s`
- `git status`: ✅ Only tracked source/test changes and external `warehouse_sim.db*` untracked/ignored from staging
