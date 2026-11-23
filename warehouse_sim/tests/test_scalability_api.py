"""End-to-end REST API and WebSocket scalability tests on 10,000-SKU and small catalogs."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import pytest
from starlette.testclient import TestClient

from warehouse_sim.backend.main import create_app


WS_BUDGET_BYTES = 65_536


@pytest.fixture(scope="module")
def client_10k(tmp_path_factory: pytest.TempPathFactory):
    """Module-scoped isolated TestClient pre-loaded with warehouse_10000_skus."""
    tmp_dir = tmp_path_factory.mktemp("scalability_api_10k")
    db_file = tmp_dir / f"test_10k_api_{uuid4().hex[:8]}.db"
    config_dir = Path("warehouse_sim/config").resolve()
    app = create_app(db_url=f"sqlite:///{db_file}", config_dir=config_dir)

    with TestClient(app) as test_client:
        load_resp = test_client.post(
            "/api/profiles/load",
            json={"profile_name": "warehouse_10000_skus"},
        )
        assert load_resp.status_code == 200, load_resp.text
        assert len(load_resp.content) < WS_BUDGET_BYTES
        yield test_client


@pytest.fixture()
def client_small(tmp_path: Path):
    """Function-scoped isolated TestClient for backward-compatible 8-SKU checks."""
    db_file = tmp_path / f"test_small_api_{uuid4().hex[:8]}.db"
    config_dir = Path("warehouse_sim/config").resolve()
    app = create_app(db_url=f"sqlite:///{db_file}", config_dir=config_dir)

    with TestClient(app) as test_client:
        load_resp = test_client.post(
            "/api/profiles/load",
            json={"profile_name": "default_warehouse"},
        )
        assert load_resp.status_code == 200, load_resp.text
        yield test_client


def test_10k_orders_config_preview_and_catalog_search(client_10k: TestClient) -> None:
    """Verifies /orders/config bounded preview and /catalog ranking, filtering, and pagination."""
    # Default preview on >200 SKUs: 50 items, < 32 KB
    cfg_resp = client_10k.get("/api/simulation/warehouse_10000_skus/orders/config")
    assert cfg_resp.status_code == 200, cfg_resp.text
    assert len(cfg_resp.content) < 32_768
    cfg = cfg_resp.json()
    assert cfg["catalog_total_count"] == 10_000
    assert cfg["catalog_is_truncated"] is True
    assert len(cfg["available_items"]) == 50
    assert cfg["available_items"][0]["item_number"] == "SKU-00001"
    assert cfg["available_items"][-1]["item_number"] == "SKU-00050"

    # Explicit omit
    omit_resp = client_10k.get(
        "/api/simulation/warehouse_10000_skus/orders/config?include_catalog=false"
    )
    assert omit_resp.status_code == 200
    omit_cfg = omit_resp.json()
    assert omit_cfg["catalog_total_count"] == 10_000
    assert omit_cfg["catalog_is_truncated"] is True
    assert omit_cfg["available_items"] == []

    # Explicit full opt-in
    full_resp = client_10k.get(
        "/api/simulation/warehouse_10000_skus/orders/config?include_catalog=true"
    )
    assert full_resp.status_code == 200
    full_cfg = full_resp.json()
    assert full_cfg["catalog_total_count"] == 10_000
    assert full_cfg["catalog_is_truncated"] is False
    assert len(full_cfg["available_items"]) == 10_000

    # Exact SKU lookup ranked first via /catalog
    cat_exact = client_10k.get(
        "/api/simulation/warehouse_10000_skus/catalog?q=SKU-08421"
    )
    assert cat_exact.status_code == 200, cat_exact.text
    exact_data = cat_exact.json()
    assert exact_data["total_count"] == 10_000
    assert exact_data["filtered_count"] >= 1
    assert exact_data["items"][0]["item_number"] == "SKU-08421"

    # Prefix search is case-insensitive and prioritizes prefix matches
    cat_prefix = client_10k.get(
        "/api/simulation/warehouse_10000_skus/catalog?q=sku-0842&limit=10"
    )
    assert cat_prefix.status_code == 200
    prefix_data = cat_prefix.json()
    assert prefix_data["filtered_count"] == 10
    assert [it["item_number"] for it in prefix_data["items"]] == [
        f"SKU-0842{i}" for i in range(10)
    ]

    # Description substring + ABC class filter + pagination
    cat_p1 = client_10k.get(
        "/api/simulation/warehouse_10000_skus/catalog?q=Beverage%20Pack&abc_class=A&limit=25&offset=0"
    )
    assert cat_p1.status_code == 200
    p1 = cat_p1.json()
    assert p1["filtered_count"] > 25
    assert len(p1["items"]) == 25
    assert p1["has_more"] is True
    assert all(it["abc_class"] == "A" for it in p1["items"])
    assert all("Beverage Pack" in it["name"] for it in p1["items"])

    cat_p2 = client_10k.get(
        "/api/simulation/warehouse_10000_skus/catalog?q=Beverage%20Pack&abc_class=A&limit=25&offset=25"
    )
    assert cat_p2.status_code == 200
    p2 = cat_p2.json()
    assert len(p2["items"]) == 25
    assert {it["item_number"] for it in p1["items"]}.isdisjoint(
        {it["item_number"] for it in p2["items"]}
    )


def test_10k_zone_detail_auto_pagination_and_search(client_10k: TestClient) -> None:
    """Verifies Zone 1 and Zone 3 auto-pagination, <64 KB payloads, and server-side filtering."""
    # Zone 1 High Bay Reserve: 29,510 LUs and 10,000 SKUs auto-paginated to 100 + 100
    z1_resp = client_10k.get("/api/simulation/warehouse_10000_skus/zones/zone_1_hb")
    assert z1_resp.status_code == 200, z1_resp.text
    assert len(z1_resp.content) < WS_BUDGET_BYTES
    z1 = z1_resp.json()
    assert z1["zone_id"] == "ZONE_1_HIGH_BAY"
    assert z1["is_paginated"] is True
    assert z1["total_lus_count"] == 29_510
    assert z1["filtered_lus_count"] == 29_510
    assert len(z1["stationary_lus"]) == 100
    assert z1["has_more_lus"] is True
    assert z1["total_skus_count"] == 10_000
    assert z1["filtered_skus_count"] == 10_000
    assert len(z1["sku_breakdown"]) == 100
    assert z1["has_more_skus"] is True
    assert z1["metrics"]["active_sku_count"] == 10_000
    assert z1["metrics"]["total_pallets"] == 29_510

    # Zone 3 SCP Picking Reserve: <= 2,500 trays and >1,000 stocked SKUs auto-paginated
    z3_resp = client_10k.get("/api/simulation/warehouse_10000_skus/zones/zone_3_scp")
    assert z3_resp.status_code == 200, z3_resp.text
    assert len(z3_resp.content) < WS_BUDGET_BYTES
    z3 = z3_resp.json()
    assert z3["zone_id"] == "ZONE_3_SCP_RESERVE"
    assert z3["is_paginated"] is True
    assert z3["total_lus_count"] == 2_500
    assert len(z3["stationary_lus"]) == 100
    assert z3["has_more_lus"] is True
    assert z3["total_skus_count"] == z3["metrics"]["stocked_sku_count"]
    assert z3["total_skus_count"] > 1_000
    assert len(z3["metrics"]["sku_tray_counts"]) == 100
    assert z3["has_more_skus"] is True

    # Zone 1 LU pagination & offset
    z1_lu_page2 = client_10k.get(
        "/api/simulation/warehouse_10000_skus/zones/ZONE_1_HIGH_BAY?offset=100&limit=50"
    )
    assert z1_lu_page2.status_code == 200
    z1_p2 = z1_lu_page2.json()
    assert len(z1_p2["stationary_lus"]) == 50
    assert z1_p2["has_more_lus"] is True
    assert {lu["lu_id"] for lu in z1["stationary_lus"]}.isdisjoint(
        {lu["lu_id"] for lu in z1_p2["stationary_lus"]}
    )

    # Zone 1 SKU pagination & offset
    z1_sku_page2 = client_10k.get(
        "/api/simulation/warehouse_10000_skus/zones/ZONE_1_HIGH_BAY?sku_offset=50&sku_limit=25"
    )
    assert z1_sku_page2.status_code == 200
    z1_sp2 = z1_sku_page2.json()
    assert len(z1_sp2["sku_breakdown"]) == 25
    assert z1_sp2["has_more_skus"] is True
    assert [s["item_number"] for s in z1_sp2["sku_breakdown"]] == [
        s["item_number"] for s in z1["sku_breakdown"][50:75]
    ]

    # Exact sku_filter + search + lu_type on Zone 1
    z1_filtered = client_10k.get(
        "/api/simulation/warehouse_10000_skus/zones/ZONE_1_HIGH_BAY?sku_filter=SKU-00001&lu_type=PALLET"
    )
    assert z1_filtered.status_code == 200
    z1_f = z1_filtered.json()
    assert 1 <= z1_f["filtered_lus_count"] <= 10
    assert len(z1_f["stationary_lus"]) == z1_f["filtered_lus_count"]
    assert z1_f["has_more_lus"] is False
    assert all(lu["item_number"] == "SKU-00001" for lu in z1_f["stationary_lus"])

    sample_barcode = z1_f["stationary_lus"][0]["lu_barcode"]
    z1_search = client_10k.get(
        f"/api/simulation/warehouse_10000_skus/zones/ZONE_1_HIGH_BAY?search={sample_barcode}"
    )
    assert z1_search.status_code == 200
    z1_s = z1_search.json()
    assert z1_s["filtered_lus_count"] == 1
    assert z1_s["stationary_lus"][0]["lu_barcode"] == sample_barcode

    # SKU search on Zone 1 & Zone 3
    z1_sku_search = client_10k.get(
        "/api/simulation/warehouse_10000_skus/zones/ZONE_1_HIGH_BAY?sku_search=SKU-0842"
    )
    assert z1_sku_search.status_code == 200
    z1_ss = z1_sku_search.json()
    assert z1_ss["filtered_skus_count"] == 10
    assert {s["item_number"] for s in z1_ss["sku_breakdown"]} == {
        f"SKU-0842{i}" for i in range(10)
    }

    any_z3_sku = next(iter(z3["metrics"]["sku_tray_counts"]))
    z3_sku_search = client_10k.get(
        f"/api/simulation/warehouse_10000_skus/zones/zone_3_scp?sku_search={any_z3_sku}"
    )
    assert z3_sku_search.status_code == 200
    z3_ss = z3_sku_search.json()
    assert z3_ss["filtered_skus_count"] >= 1
    assert any_z3_sku in z3_ss["metrics"]["sku_tray_counts"]


def test_10k_bounded_statistics_timeline_and_sku_history(client_10k: TestClient) -> None:
    """Verifies bounded /statistics, aggregate-only /timeline, and arbitrary-SKU history."""
    # Capture t=0 baseline for non-Top-50 SKUs via targeted stats
    base_stats_resp = client_10k.get(
        "/api/simulation/warehouse_10000_skus/statistics?skus=SKU-08421&skus=SKU-09999"
    )
    assert base_stats_resp.status_code == 200, base_stats_resp.text
    base_stats = base_stats_resp.json()
    sku_8421_hb_t0 = base_stats["current"]["high_bay_pallets_by_item"]["SKU-08421"]
    assert sku_8421_hb_t0 >= 1

    # Trigger an exact order for SKU-08421 and step so moves/telemetry samples record
    gen_resp = client_10k.post(
        "/api/simulation/warehouse_10000_skus/orders/generate",
        json={
            "mode": "exact",
            "exact_orders": [
                {
                    "lines": [{"item_number": "SKU-08421", "cases_needed": 10}],
                    "planned_start_lead_time_s": 0.0,
                }
            ],
        },
    )
    assert gen_resp.status_code == 200, gen_resp.text

    step_resp = client_10k.post(
        "/api/simulation/warehouse_10000_skus/control",
        json={"action": "step", "step_seconds": 10.0},
    )
    assert step_resp.status_code == 200, step_resp.text
    assert step_resp.json()["sim_time"] >= 10.0

    # Default /statistics is Top-20 bounded and < 128 KB
    stats_resp = client_10k.get("/api/simulation/warehouse_10000_skus/statistics")
    assert stats_resp.status_code == 200, stats_resp.text
    assert len(stats_resp.content) < 128_000
    stats = stats_resp.json()
    assert stats["catalog_sku_count"] == 10_000
    assert stats["hb_active_sku_count"] > 9_000
    assert stats["is_truncated"] is True
    assert len(stats["current"]["high_bay_pallets_by_item"]) == 20
    assert len(stats["series"]) >= 2

    # Targeted ?skus= reconstructs SKU-08421 and SKU-09999 in current + series
    targeted_resp = client_10k.get(
        "/api/simulation/warehouse_10000_skus/statistics?skus=SKU-08421,SKU-09999&top_n=25"
    )
    assert targeted_resp.status_code == 200, targeted_resp.text
    assert len(targeted_resp.content) < 128_000
    targeted = targeted_resp.json()
    assert "SKU-08421" in targeted["current"]["high_bay_pallets_by_item"]
    assert "SKU-09999" in targeted["current"]["high_bay_pallets_by_item"]
    assert "SKU-08421" in targeted["current"]["scp_reserve_cases_by_item"]
    for pt in targeted["series"]:
        assert "SKU-08421" in pt["high_bay_pallets_by_item"]
        assert "SKU-09999" in pt["high_bay_pallets_by_item"]
        assert "SKU-08421" in pt["scp_reserve_cases_by_item"]
    assert targeted["series"][0]["high_bay_pallets_by_item"]["SKU-08421"] == sku_8421_hb_t0

    # Historical REPLAY statistics at sim_time=0.0 matches t=0 exact SKU count
    replay_stats_resp = client_10k.get(
        "/api/simulation/warehouse_10000_skus/statistics?sim_time=0.0&skus=SKU-08421"
    )
    assert replay_stats_resp.status_code == 200
    replay_stats = replay_stats_resp.json()
    assert replay_stats["mode"] == "REPLAY"
    assert replay_stats["current"]["high_bay_pallets_by_item"]["SKU-08421"] == sku_8421_hb_t0

    # Default /timeline on 10k SKUs omits per-item maps and stays < 64 KB
    tl_resp = client_10k.get("/api/simulation/warehouse_10000_skus/timeline")
    assert tl_resp.status_code == 200, tl_resp.text
    assert len(tl_resp.content) < WS_BUDGET_BYTES
    tl = tl_resp.json()
    assert len(tl["series"]) >= 2
    for pt in tl["series"]:
        assert pt["high_bay_pallets_by_item"] == {}
        assert pt["scp_reserve_cases_by_item"] == {}


def test_10k_websocket_frames_under_64kb_budget(client_10k: TestClient) -> None:
    """Verifies live WebSocket initial, tick, and scrub frames on 10k SKUs stay < 64 KB."""
    frames: list[tuple[str, bytes, dict]] = []
    with client_10k.websocket_connect("/ws/simulation/warehouse_10000_skus") as ws:
        initial_text = ws.receive_text()
        frames.append(("initial", initial_text.encode("utf-8"), json.loads(initial_text)))

        for idx in range(2):
            ws.send_text(json.dumps({"action": "step", "step_seconds": 5.0}))
            tick_text = ws.receive_text()
            frames.append((f"tick_{idx}", tick_text.encode("utf-8"), json.loads(tick_text)))

        ws.send_text(json.dumps({"action": "scrub", "sim_time": 0.0}))
        scrub_text = ws.receive_text()
        frames.append(("scrub", scrub_text.encode("utf-8"), json.loads(scrub_text)))

    for label, raw_bytes, payload in frames:
        assert len(raw_bytes) < WS_BUDGET_BYTES, (
            f"WS frame '{label}' exceeded 64 KB budget: {len(raw_bytes)} bytes"
        )
        assert "high_bay_zone" in payload
        assert "scp_reserve_zone" in payload
        assert "shipping_buffer_zone" in payload
        assert "extended_statistics" in payload
        assert "sim_time" in payload
        assert payload["high_bay_zone"]["active_sku_count"] == 10_000
        assert payload["high_bay_zone"]["is_truncated"] is True

    assert frames[2][2]["sim_time"] > frames[0][2]["sim_time"]
    assert frames[3][2]["mode"] == "REPLAY"
    assert frames[3][2]["sim_time"] == 0.0


def test_small_catalog_endpoints_remain_uncapped(client_small: TestClient) -> None:
    """Verifies 8-SKU default_warehouse preserves full uncapped responses across all endpoints."""
    cfg = client_small.get("/api/simulation/default_warehouse/orders/config").json()
    assert cfg["catalog_total_count"] == 8
    assert cfg["catalog_is_truncated"] is False
    assert len(cfg["available_items"]) == 8

    z1 = client_small.get("/api/simulation/default_warehouse/zones/ZONE_1_HIGH_BAY").json()
    assert z1["is_paginated"] is False
    assert z1["has_more_lus"] is False
    assert z1["has_more_skus"] is False
    assert z1["total_lus_count"] == 140
    assert len(z1["stationary_lus"]) == 140
    assert z1["total_skus_count"] == 8
    assert len(z1["sku_breakdown"]) == 8

    client_small.post(
        "/api/simulation/default_warehouse/control",
        json={"action": "step", "step_seconds": 10.0},
    )

    stats = client_small.get("/api/simulation/default_warehouse/statistics").json()
    assert stats["catalog_sku_count"] == 8
    assert stats["is_truncated"] is False
    assert len(stats["current"]["high_bay_pallets_by_item"]) == 8
    assert len(stats["current"]["scp_reserve_cases_by_item"]) == 8

    tl = client_small.get("/api/simulation/default_warehouse/timeline").json()
    assert len(tl["series"]) >= 1
    assert len(tl["series"][0]["high_bay_pallets_by_item"]) == 8
