"""Unit tests for Section 4 single-pass pre-flight validation and package exports."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

import simplified_warehouse_sim as sim
from simplified_warehouse_sim import (
    InboundItemData,
    InboundPayload,
    PartialPalletFixingRule,
    PreFlightErrorCode,
    PreFlightValidationResult,
    enrich_and_validate_inbound,
    enrich_inbound_payload,
    validate_inbound_preflight,
)


def _raw_section_5_1_payload() -> dict:
    """Return exact raw Section 5.1 JSON payload from warehouse_solver_interface_requirements.md."""
    return {
        "run_metadata": {
            "run_id": "OPT-2026-11-18T08:00:00Z",
            "solver_strategy": "MILP",
            "time_limit_seconds": 60,
        },
        "horizon": {
            "t_max": 4,
            "t_bucket_duration": 15.0,
        },
        "warehouse_config": {
            "total_capacity_s": 150,
            "safety_limit_s_lim": 100,
            "max_stations_a": 4,
            "max_station_spread_z_delta": 1,
        },
        "policy": {
            "objective_weights": [0.05, 0.65, 0.15, 0.15],
            "alpha_1_normal_penalty": 0.1,
            "alpha_2_safety_penalty": 5.0,
            "strict_deadline_mode": False,
        },
        "items": {
            "SKU_A": {
                "layer_proc_time_l": 2.5,
                "max_pallets_per_bucket_k": 2,
                "cases_per_pallet_cpp": 40,
                "cases_per_layer_cpl": 8,
                "initial_inventory_i0": 16,
                "pio_demand_o": {"1": 8, "2": 24, "3": 16, "4": 24},
            },
            "SKU_B": {
                "layer_proc_time_l": 3.0,
                "max_pallets_per_bucket_k": 2,
                "cases_per_pallet_cpp": 36,
                "cases_per_layer_cpl": 6,
                "initial_inventory_i0": 12,
                "pio_demand_o": {"1": 12, "2": 18, "3": 24, "4": 18},
            },
        },
    }


def test_public_package_exports_complete() -> None:
    expected_exports = {
        "InboundRunMetadata",
        "HorizonConfig",
        "WarehouseConfig",
        "SolverPolicyConfig",
        "InboundItemData",
        "InboundPayload",
        "OutboundRunMetadata",
        "StationSchedule",
        "ReserveUtilization",
        "OutboundItemSchedule",
        "OutboundPayload",
        "precompute_item_demand_and_net_stock",
        "enrich_inbound_payload",
        "enrich_outbound_payload",
        "PreFlightErrorCode",
        "PreFlightViolation",
        "PartialPalletFixingRule",
        "PreFlightValidationResult",
        "validate_inbound_preflight",
        "enrich_and_validate_inbound",
    }
    assert expected_exports.issubset(set(sim.__all__))
    for symbol in expected_exports:
        assert hasattr(sim, symbol)


def test_section_5_1_happy_path_passes_preflight() -> None:
    raw = _raw_section_5_1_payload()
    enriched, result = enrich_and_validate_inbound(raw)

    assert isinstance(enriched, InboundPayload)
    assert isinstance(result, PreFlightValidationResult)
    assert result.is_valid is True
    assert result.errors == []
    assert result.error_codes == []
    assert result.partial_pallet_zero_fixing == {}
    assert result.lpp_one_fixed_items == []

    # Enriched dict input directly to validate_inbound_preflight also passes
    dict_result = validate_inbound_preflight(enriched.model_dump())
    assert dict_result.is_valid is True
    assert dict_result.errors == []


@pytest.mark.parametrize(
    ("cpp", "cpl"),
    [
        (40, 7),
        (4, 8),
    ],
)
def test_check_1_layer_divisibility_rejects_non_divisible_items(
    cpp: int, cpl: int
) -> None:
    raw = _raw_section_5_1_payload()
    raw["items"]["SKU_BAD_LPP"] = {
        "layer_proc_time_l": 2.0,
        "max_pallets_per_bucket_k": 1,
        "cases_per_pallet_cpp": cpp,
        "cases_per_layer_cpl": cpl,
        "initial_inventory_i0": 0,
        "pio_demand_o": {"1": 0, "2": 0, "3": 0, "4": 0},
    }

    _, result = enrich_and_validate_inbound(raw)

    assert result.is_valid is False
    assert result.error_codes == [PreFlightErrorCode.ERR_LAYER_DIVISIBILITY]
    assert len(result.errors) == 1
    assert result.errors[0].item_id == "SKU_BAD_LPP"
    assert "SKU_BAD_LPP" not in result.partial_pallet_zero_fixing


def test_check_1_lpp_mismatch_via_model_construct_rejected() -> None:
    enriched = enrich_inbound_payload(_raw_section_5_1_payload())
    bad_item = InboundItemData.model_construct(
        **{
            **enriched.items["SKU_A"].model_dump(),
            "layers_per_pallet_lpp": 3,
        }
    )
    payload = enriched.model_copy(
        update={"items": {**enriched.items, "SKU_A": bad_item}}
    )

    result = validate_inbound_preflight(payload)

    assert result.is_valid is False
    assert result.error_codes == [PreFlightErrorCode.ERR_LAYER_DIVISIBILITY]
    assert result.errors[0].item_id == "SKU_A"


def test_check_1_lpp_one_passes_and_records_partial_pallet_zero_fixing() -> None:
    raw = _raw_section_5_1_payload()
    raw["items"]["SKU_LPP_ONE"] = {
        "layer_proc_time_l": 1.5,
        "max_pallets_per_bucket_k": 2,
        "cases_per_pallet_cpp": 10,
        "cases_per_layer_cpl": 10,
        "initial_inventory_i0": 10,
        "pio_demand_o": {"1": 5, "2": 5, "3": 0, "4": 0},
    }

    _, result = enrich_and_validate_inbound(raw)

    assert result.is_valid is True
    assert result.errors == []
    assert result.lpp_one_fixed_items == ["SKU_LPP_ONE"]
    rule = result.partial_pallet_zero_fixing["SKU_LPP_ONE"]
    assert isinstance(rule, PartialPalletFixingRule)
    assert rule.item_id == "SKU_LPP_ONE"
    assert rule.layers_per_pallet_lpp == 1
    assert rule.fix_partial_pallets_to_zero is True
    assert "partial_pallets_p_part" in rule.fixed_fields
    assert "partial_pallet_layers_n_part" in rule.fixed_fields


@pytest.mark.parametrize("bad_s_lim", [0, -10, 150, 160])
def test_check_2_capacity_consistency_rejects_invalid_safety_limit(
    bad_s_lim: int,
) -> None:
    raw = _raw_section_5_1_payload()
    raw["warehouse_config"]["safety_limit_s_lim"] = bad_s_lim

    _, result = enrich_and_validate_inbound(raw)

    assert result.is_valid is False
    assert result.error_codes == [PreFlightErrorCode.ERR_CAPACITY_CONSISTENCY]


def test_check_2_capacity_consistency_initial_inventory_vs_total_capacity() -> None:
    raw_over = _raw_section_5_1_payload()
    raw_over["items"]["SKU_A"]["initial_inventory_i0"] = 100
    raw_over["items"]["SKU_B"]["initial_inventory_i0"] = 51  # sum = 151 > S=150

    _, over_result = enrich_and_validate_inbound(raw_over)
    assert over_result.is_valid is False
    assert over_result.error_codes == [PreFlightErrorCode.ERR_CAPACITY_CONSISTENCY]

    raw_exact = _raw_section_5_1_payload()
    raw_exact["items"]["SKU_A"]["initial_inventory_i0"] = 100
    raw_exact["items"]["SKU_B"]["initial_inventory_i0"] = 50  # sum = 150 == S=150

    _, exact_result = enrich_and_validate_inbound(raw_exact)
    assert exact_result.is_valid is True
    assert exact_result.errors == []


@pytest.mark.parametrize(
    "bad_weights",
    [
        [-0.1, 0.5, 0.3, 0.3],  # negative even though sum == 1.0
        [0.25, 0.25, 0.25, 0.26],  # sum = 1.01
        [0.25, 0.25, 0.25, 0.25 + 1e-5],  # outside 1e-6 tolerance
    ],
)
def test_check_3_weight_normalization_rejects_invalid_weights(
    bad_weights: list[float],
) -> None:
    raw = _raw_section_5_1_payload()
    raw["policy"]["objective_weights"] = bad_weights

    _, result = enrich_and_validate_inbound(raw)

    assert result.is_valid is False
    assert result.error_codes == [PreFlightErrorCode.ERR_WEIGHT_NORMALIZATION]


@pytest.mark.parametrize(
    "valid_weights",
    [
        [0.0, 1.0, 0.0, 0.0],
        [0.25, 0.25, 0.25, 0.25 + 5e-7],
    ],
)
def test_check_3_weight_normalization_accepts_boundary_weights(
    valid_weights: list[float],
) -> None:
    raw = _raw_section_5_1_payload()
    raw["policy"]["objective_weights"] = valid_weights

    _, result = enrich_and_validate_inbound(raw)

    assert result.is_valid is True
    assert result.errors == []


@pytest.mark.parametrize(
    ("alpha_1", "alpha_2"),
    [
        (0.0, 5.0),
        (-1.0, 5.0),
        (2.0, 2.0),
        (5.0, 2.0),
    ],
)
def test_check_4_convex_penalty_rejects_non_convex_alphas(
    alpha_1: float, alpha_2: float
) -> None:
    raw = _raw_section_5_1_payload()
    raw["policy"]["alpha_1_normal_penalty"] = alpha_1
    raw["policy"]["alpha_2_safety_penalty"] = alpha_2

    _, result = enrich_and_validate_inbound(raw)

    assert result.is_valid is False
    assert result.error_codes == [PreFlightErrorCode.ERR_CONVEX_PENALTY]


def test_check_5_strict_deadline_mode_false_allows_supply_shortfall() -> None:
    raw = _raw_section_5_1_payload()
    raw["policy"]["strict_deadline_mode"] = False
    # Bucket 1 max supply = 16 + 1*2*40 = 96 < 120
    raw["items"]["SKU_A"]["pio_demand_o"] = {"1": 120, "2": 0, "3": 0, "4": 0}

    _, result = enrich_and_validate_inbound(raw)

    assert result.is_valid is True
    assert result.errors == []


def test_check_5_strict_deadline_mode_true_detects_early_bucket_spike() -> None:
    raw = _raw_section_5_1_payload()
    raw["policy"]["strict_deadline_mode"] = True
    # t=1 max supply = 16 + 1*2*40 = 96 < 100 (even though t=4 supply = 336 >= 100)
    raw["items"]["SKU_A"]["pio_demand_o"] = {"1": 100, "2": 0, "3": 0, "4": 0}

    _, result = enrich_and_validate_inbound(raw)

    assert result.is_valid is False
    assert result.error_codes == [PreFlightErrorCode.ERR_STRICT_DEADLINE_INFEASIBLE]
    assert len(result.errors) == 1
    assert result.errors[0].item_id == "SKU_A"
    assert result.errors[0].bucket == "1"


def test_check_5_strict_deadline_zero_k_and_exact_equality() -> None:
    # K_i = 0 with CO_{i,t} > I_{i,0} fails when strict_deadline_mode=True
    raw_zero_k = _raw_section_5_1_payload()
    raw_zero_k["policy"]["strict_deadline_mode"] = True
    raw_zero_k["items"]["SKU_A"]["max_pallets_per_bucket_k"] = 0
    raw_zero_k["items"]["SKU_A"]["initial_inventory_i0"] = 10
    raw_zero_k["items"]["SKU_A"]["pio_demand_o"] = {"1": 5, "2": 6, "3": 0, "4": 0}

    _, zero_k_result = enrich_and_validate_inbound(raw_zero_k)
    assert zero_k_result.is_valid is False
    assert zero_k_result.error_codes == [
        PreFlightErrorCode.ERR_STRICT_DEADLINE_INFEASIBLE
    ]
    assert [err.bucket for err in zero_k_result.errors] == ["2", "3", "4"]

    # Exact equality I_{i,0} + t * K_i * CPP_i == CO_{i,t} passes
    raw_exact = _raw_section_5_1_payload()
    raw_exact["policy"]["strict_deadline_mode"] = True
    # SKU_A: 16 + 1*2*40 = 96, +80 = 176, +80 = 256, +80 = 336
    raw_exact["items"]["SKU_A"]["pio_demand_o"] = {"1": 96, "2": 80, "3": 80, "4": 80}

    _, exact_result = enrich_and_validate_inbound(raw_exact)
    assert exact_result.is_valid is True
    assert exact_result.errors == []


def test_single_pass_collects_all_five_error_codes_and_lpp_one_metadata() -> None:
    raw = _raw_section_5_1_payload()
    # Check 2: 0 < S_lim < S violated AND sum(I0) > S violated
    raw["warehouse_config"]["safety_limit_s_lim"] = 150
    raw["items"]["SKU_A"]["initial_inventory_i0"] = 140
    # Check 3: negative weight AND sum != 1.0
    raw["policy"]["objective_weights"] = [-0.2, 0.5, 0.5, 0.5]
    # Check 4: 0 < alpha_1 < alpha_2 violated
    raw["policy"]["alpha_1_normal_penalty"] = 5.0
    raw["policy"]["alpha_2_safety_penalty"] = 2.0
    # Check 5: strict deadline infeasible on SKU_B at bucket 1 (12 + 72 = 84 < 100)
    raw["policy"]["strict_deadline_mode"] = True
    raw["items"]["SKU_B"]["pio_demand_o"] = {"1": 100, "2": 0, "3": 0, "4": 0}
    # Check 1: non-divisible SKU
    raw["items"]["SKU_BAD_DIV"] = {
        "layer_proc_time_l": 2.0,
        "max_pallets_per_bucket_k": 1,
        "cases_per_pallet_cpp": 40,
        "cases_per_layer_cpl": 7,
        "initial_inventory_i0": 20,
        "pio_demand_o": {"1": 0, "2": 0, "3": 0, "4": 0},
    }
    # Extra valid SKU with LPP_i == 1 must still populate metadata
    raw["items"]["SKU_LPP_ONE"] = {
        "layer_proc_time_l": 1.0,
        "max_pallets_per_bucket_k": 1,
        "cases_per_pallet_cpp": 10,
        "cases_per_layer_cpl": 10,
        "initial_inventory_i0": 0,
        "pio_demand_o": {"1": 0, "2": 0, "3": 0, "4": 0},
    }

    enriched = enrich_inbound_payload(raw)
    result = validate_inbound_preflight(enriched)

    assert result.is_valid is False
    assert set(result.error_codes) == set(PreFlightErrorCode)
    assert result.error_codes == [
        PreFlightErrorCode.ERR_LAYER_DIVISIBILITY,
        PreFlightErrorCode.ERR_CAPACITY_CONSISTENCY,
        PreFlightErrorCode.ERR_WEIGHT_NORMALIZATION,
        PreFlightErrorCode.ERR_CONVEX_PENALTY,
        PreFlightErrorCode.ERR_STRICT_DEADLINE_INFEASIBLE,
    ]
    assert result.lpp_one_fixed_items == ["SKU_LPP_ONE"]
    assert result.partial_pallet_zero_fixing["SKU_LPP_ONE"].fix_partial_pallets_to_zero is True


def test_validate_inbound_preflight_rejects_unenriched_raw_dict_adr_v4_04() -> None:
    raw = _raw_section_5_1_payload()
    with pytest.raises(ValidationError):
        validate_inbound_preflight(raw)
