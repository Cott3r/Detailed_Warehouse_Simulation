"""Section 2.5 pre-computation and Inbound/Outbound payload enrichment builders."""

from __future__ import annotations

import copy
import math
from collections.abc import Mapping
from typing import Any

from simplified_warehouse_sim.schemas import (
    InboundPayload,
    OutboundPayload,
    validate_bucket_series,
)

__all__ = [
    "precompute_item_demand_and_net_stock",
    "enrich_inbound_payload",
    "enrich_outbound_payload",
]


def _is_non_bool_int(value: Any) -> bool:
    """Return True if ``value`` is a true ``int`` (excluding ``bool``)."""
    return isinstance(value, int) and not isinstance(value, bool)


def _is_finite_number(value: Any) -> bool:
    """Return True if ``value`` is a finite non-boolean ``int`` or ``float``."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value))


def _has_valid_series(
    series: Any,
    expected_keys: list[str],
    *,
    require_int: bool,
    require_non_negative: bool = False,
    exact_keys: bool = False,
) -> bool:
    """Return True if ``series`` is a Mapping containing valid typed bucket values."""
    if not isinstance(series, Mapping):
        return False
    if exact_keys and set(series.keys()) != set(expected_keys):
        return False
    for key in expected_keys:
        if key not in series:
            return False
        value = series[key]
        if require_int:
            if not _is_non_bool_int(value):
                return False
        elif not _is_finite_number(value):
            return False
        if require_non_negative and value < 0:
            return False
    return True


def _extract_contiguous_keys(series: Any) -> list[str] | None:
    """Extract ``['1', ..., str(T_max)]`` if ``series`` has contiguous 1-indexed keys."""
    if not isinstance(series, Mapping) or not series:
        return None
    t_max = len(series)
    expected_keys = [str(t) for t in range(1, t_max + 1)]
    if set(series.keys()) != set(expected_keys):
        return None
    return expected_keys


def precompute_item_demand_and_net_stock(
    initial_inventory_i0: int,
    pio_demand_o: Mapping[str, int],
    t_max: int,
) -> tuple[dict[str, int], dict[str, int]]:
    """Compute Section 2.5 cumulative demand ``CO_{i,t}`` and pre-replenishment net stock ``NS_{i,t}^{pre}``.

    Formulas (Section 2.5):
        - ``CO_{i,t} = sum_{tau=1..t} O_{i,tau}``
        - ``NS_{i,t}^{pre} = I_{i,0} - CO_{i,t}``
    """
    if not _is_non_bool_int(t_max) or t_max <= 0:
        raise ValueError(f"t_max must be a positive integer, got {t_max!r}")
    if not _is_non_bool_int(initial_inventory_i0) or initial_inventory_i0 < 0:
        raise ValueError(
            f"initial_inventory_i0 must be a non-negative integer, got {initial_inventory_i0!r}"
        )
    if not isinstance(pio_demand_o, Mapping):
        raise ValueError(
            f"pio_demand_o must be a mapping, got {type(pio_demand_o).__name__}"
        )

    validate_bucket_series(pio_demand_o, t_max, "pio_demand_o")

    cumulative_demand_co: dict[str, int] = {}
    pre_replenishment_ns: dict[str, int] = {}
    co_running = 0
    for t in range(1, t_max + 1):
        key = str(t)
        demand_t = pio_demand_o[key]
        if not _is_non_bool_int(demand_t) or demand_t < 0:
            raise ValueError(
                f"pio_demand_o['{key}'] must be a non-negative integer, got {demand_t!r}"
            )
        co_running += demand_t
        cumulative_demand_co[key] = co_running
        pre_replenishment_ns[key] = initial_inventory_i0 - co_running

    return cumulative_demand_co, pre_replenishment_ns


def _enrich_inbound_item(item: dict[str, Any], expected_keys: list[str], t_max: int) -> None:
    """Populate missing derived fields on a single inbound item dict in-place."""
    if "layers_per_pallet_lpp" not in item:
        cpp = item.get("cases_per_pallet_cpp")
        cpl = item.get("cases_per_layer_cpl")
        if _is_non_bool_int(cpp) and cpp > 0 and _is_non_bool_int(cpl) and cpl > 0:
            # Non-divisible CPP/CPL flows through to Section 4 pre-flight check 1.
            item["layers_per_pallet_lpp"] = (
                cpp // cpl if cpp % cpl == 0 else max(1, cpp // cpl)
            )

    needs_co = "cumulative_demand_co" not in item
    needs_ns_pre = "pre_replenishment_net_stock_ns_pre" not in item
    if not (needs_co or needs_ns_pre):
        return

    i0 = item.get("initial_inventory_i0")
    demand_o = item.get("pio_demand_o")
    if not (_is_non_bool_int(i0) and i0 >= 0):
        return
    if not _has_valid_series(
        demand_o,
        expected_keys,
        require_int=True,
        require_non_negative=True,
        exact_keys=True,
    ):
        return

    co, ns_pre = precompute_item_demand_and_net_stock(i0, demand_o, t_max)
    if needs_co:
        item["cumulative_demand_co"] = co
    if needs_ns_pre:
        existing_co = item.get("cumulative_demand_co")
        if not needs_co and _has_valid_series(
            existing_co,
            expected_keys,
            require_int=True,
            exact_keys=True,
        ):
            item["pre_replenishment_net_stock_ns_pre"] = {
                key: i0 - existing_co[key] for key in expected_keys
            }
        else:
            item["pre_replenishment_net_stock_ns_pre"] = ns_pre


def enrich_inbound_payload(raw_payload: Mapping[str, Any] | InboundPayload) -> InboundPayload:
    """Populate missing derived Inbound fields without mutating ``raw_payload`` or masking mismatches."""
    if isinstance(raw_payload, InboundPayload):
        return raw_payload.model_copy(deep=True)
    if not isinstance(raw_payload, Mapping):
        return InboundPayload.model_validate(raw_payload)

    enriched = copy.deepcopy(dict(raw_payload))
    horizon = enriched.get("horizon")
    items = enriched.get("items")

    if isinstance(horizon, Mapping) and isinstance(items, Mapping):
        t_max = horizon.get("t_max")
        if _is_non_bool_int(t_max) and t_max > 0:
            if not isinstance(items, dict):
                items = dict(items)
                enriched["items"] = items
            expected_keys = [str(t) for t in range(1, t_max + 1)]
            for sku_id, item in list(items.items()):
                if not isinstance(item, Mapping):
                    continue
                if not isinstance(item, dict):
                    item = dict(item)
                    items[sku_id] = item
                _enrich_inbound_item(item, expected_keys, t_max)

    return InboundPayload.model_validate(enriched)


def _enrich_outbound_item_schedule(
    sched: dict[str, Any],
    expected_keys: list[str],
) -> None:
    """Populate missing derived fields on a single outbound item schedule dict in-place."""
    if "total_pallets_retrieved" not in sched:
        p_full = sched.get("full_pallets_p_full")
        p_part = sched.get("partial_pallets_p_part")
        if _has_valid_series(
            p_full, expected_keys, require_int=True, require_non_negative=True
        ) and _has_valid_series(
            p_part, expected_keys, require_int=True, require_non_negative=True
        ):
            sched["total_pallets_retrieved"] = {
                key: p_full[key] + p_part[key] for key in expected_keys
            }

    if "cumulative_cases_cr" not in sched:
        r_series = sched.get("replenished_cases_r")
        if _has_valid_series(
            r_series, expected_keys, require_int=True, require_non_negative=True
        ):
            running_cr = 0
            cumulative_cr: dict[str, int] = {}
            for key in expected_keys:
                running_cr += r_series[key]
                cumulative_cr[key] = running_cr
            sched["cumulative_cases_cr"] = cumulative_cr

    if "cumulative_workload_cw" not in sched:
        w_series = sched.get("effective_workload_w")
        if _has_valid_series(
            w_series, expected_keys, require_int=False, require_non_negative=True
        ):
            running_cw = 0.0
            cumulative_cw: dict[str, float] = {}
            for key in expected_keys:
                running_cw += float(w_series[key])
                cumulative_cw[key] = round(running_cw, 12)
            sched["cumulative_workload_cw"] = cumulative_cw

    if "net_stock_ns" not in sched:
        i_series = sched.get("on_hand_inventory_i")
        delta_series = sched.get("backlog_delta")
        if _has_valid_series(
            i_series, expected_keys, require_int=False, require_non_negative=True
        ) and _has_valid_series(
            delta_series, expected_keys, require_int=False, require_non_negative=True
        ):
            sched["net_stock_ns"] = {
                key: round(float(i_series[key]) - float(delta_series[key]), 12)
                for key in expected_keys
            }


def enrich_outbound_payload(
    raw_payload: Mapping[str, Any] | OutboundPayload,
) -> OutboundPayload:
    """Populate missing derived Outbound fields without mutating ``raw_payload`` or masking mismatches."""
    if isinstance(raw_payload, OutboundPayload):
        return raw_payload.model_copy(deep=True)
    if not isinstance(raw_payload, Mapping):
        return OutboundPayload.model_validate(raw_payload)

    enriched = copy.deepcopy(dict(raw_payload))
    station_schedule = enriched.get("station_schedule")
    item_schedules = enriched.get("item_schedules")

    if isinstance(station_schedule, Mapping) and isinstance(item_schedules, Mapping):
        expected_keys = _extract_contiguous_keys(
            station_schedule.get("active_stations_z")
        )
        if expected_keys is not None:
            if not isinstance(item_schedules, dict):
                item_schedules = dict(item_schedules)
                enriched["item_schedules"] = item_schedules
            for sku_id, sched in list(item_schedules.items()):
                if not isinstance(sched, Mapping):
                    continue
                if not isinstance(sched, dict):
                    sched = dict(sched)
                    item_schedules[sku_id] = sched
                _enrich_outbound_item_schedule(sched, expected_keys)

    return OutboundPayload.model_validate(enriched)
