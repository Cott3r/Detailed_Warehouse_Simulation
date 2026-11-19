"""Deterministic feasibility-respecting baseline solver adapter (ADR-V4-12)."""

from __future__ import annotations

import math
import time
from collections.abc import Mapping
from typing import Any

from simplified_warehouse_sim.preprocessing import (
    enrich_inbound_payload,
    enrich_outbound_payload,
)
from simplified_warehouse_sim.schedule_verifier import (
    CONSTRAINT_FLOAT_TOL,
    evaluate_objective_j,
)
from simplified_warehouse_sim.schemas import InboundPayload, OutboundPayload
from simplified_warehouse_sim.solver_adapters import (
    PreFlightValidationError,
    SolverExecutionError,
)
from simplified_warehouse_sim.validation import validate_inbound_preflight

__all__ = ["DeterministicBaselineSolverAdapter"]

_HORIZON_TOL: float = 1e-9
_WIP_EPS: float = 1e-5
_SNAP_TOL: float = 1e-12


def _compute_layer_targets(
    inbound: InboundPayload,
    sku_ids: list[str],
) -> tuple[dict[str, dict[int, int]], dict[str, dict[int, int]]]:
    """Compute per-SKU cumulative demand layers and backward High-Bay pre-pull targets."""
    t_max = inbound.horizon.t_max
    cum_needed_layers: dict[str, dict[int, int]] = {}
    must_cum_layers: dict[str, dict[int, int]] = {}

    for item_id in sku_ids:
        item = inbound.items[item_id]
        cpl = item.cases_per_layer_cpl
        i0 = item.initial_inventory_i0
        max_layers_per_bucket = item.max_pallets_per_bucket_k * item.layers_per_pallet_lpp

        needed_map: dict[int, int] = {}
        for t in range(1, t_max + 1):
            co_t = item.cumulative_demand_co[str(t)]
            unmet_cases = max(0, co_t - i0)
            needed_map[t] = (unmet_cases + cpl - 1) // cpl

        must_map: dict[int, int] = {t_max: needed_map[t_max]}
        for t in range(t_max - 1, 0, -1):
            must_map[t] = max(needed_map[t], must_map[t + 1] - max_layers_per_bucket)

        cum_needed_layers[item_id] = needed_map
        must_cum_layers[item_id] = must_map

    return cum_needed_layers, must_cum_layers


def _trim_incomplete_horizon_wip(
    sku_ids: list[str],
    t_max: int,
    n_series: dict[str, dict[str, int]],
    w_series: dict[str, dict[str, float]],
    cn_totals: dict[str, int],
    cw_totals: dict[str, float],
) -> None:
    """Trim uncompleted fractional WIP backward so ``CW_{i,T_max} == CN_{i,T_max}``."""
    for item_id in sku_ids:
        if cw_totals[item_id] - float(cn_totals[item_id]) <= _SNAP_TOL:
            continue

        cn_hist: dict[int, int] = {}
        cw_hist: dict[int, float] = {}
        running_cn = 0
        running_cw = 0.0
        for t in range(1, t_max + 1):
            bucket = str(t)
            running_cn += n_series[item_id][bucket]
            running_cw += w_series[item_id][bucket]
            cn_hist[t] = running_cn
            cw_hist[t] = running_cw

        excess = cw_hist[t_max] - float(cn_hist[t_max])
        for t in range(t_max, 0, -1):
            if excess <= 1e-15:
                break
            bucket = str(t)
            min_slack = min(cw_hist[s] - float(cn_hist[s]) for s in range(t, t_max + 1))
            trim = min(excess, w_series[item_id][bucket], max(0.0, min_slack))
            if trim > 0.0:
                w_series[item_id][bucket] = max(0.0, w_series[item_id][bucket] - trim)
                for s in range(t, t_max + 1):
                    cw_hist[s] -= trim
                excess = cw_hist[t_max] - float(cn_hist[t_max])


def _decompose_pallets(n_t: int, lpp: int) -> tuple[int, int, int]:
    """Decompose completed layers ``N_{i,t}`` into ``(P_full, P_part, N_part)``."""
    if lpp == 1:
        return n_t, 0, 0
    p_full = n_t // lpp
    n_part = n_t % lpp
    p_part = 1 if n_part > 0 else 0
    return p_full, p_part, n_part


class DeterministicBaselineSolverAdapter:
    """Deterministic greedy + lookahead baseline solver implementing ``SolverAdapter`` (ADR-V4-12)."""

    def __init__(self, *, status: str = "FEASIBLE") -> None:
        if not isinstance(status, str) or not status.strip():
            raise ValueError(f"status must be a non-empty string, got {status!r}")
        self._status: str = status.strip()

    @property
    def status(self) -> str:
        """Return the solver metadata status string emitted on generated schedules."""
        return self._status

    def solve(self, inbound: InboundPayload | Mapping[str, Any]) -> OutboundPayload:
        """Generate a Section 3/4-compliant ``OutboundPayload`` for ``inbound``."""
        start_time = time.perf_counter()

        inbound_model = (
            inbound
            if isinstance(inbound, InboundPayload)
            else enrich_inbound_payload(inbound)
        )
        pf_result = validate_inbound_preflight(inbound_model)
        if not pf_result.is_valid:
            raise PreFlightValidationError(
                pf_result,
                run_id=inbound_model.run_metadata.run_id,
            )

        t_max = inbound_model.horizon.t_max
        t_bucket = float(inbound_model.horizon.t_bucket_duration)
        cfg = inbound_model.warehouse_config
        total_capacity_s = cfg.total_capacity_s
        s_lim = cfg.safety_limit_s_lim
        max_stations_a = cfg.max_stations_a
        z_delta = cfg.max_station_spread_z_delta
        strict_deadline = inbound_model.policy.strict_deadline_mode
        items = inbound_model.items
        sku_ids = sorted(items.keys())

        cum_needed_layers, must_cum_layers = _compute_layer_targets(
            inbound_model, sku_ids
        )

        cn_totals: dict[str, int] = {i: 0 for i in sku_ids}
        cw_totals: dict[str, float] = {i: 0.0 for i in sku_ids}
        cr_totals: dict[str, int] = {i: 0 for i in sku_ids}
        n_series: dict[str, dict[str, int]] = {i: {} for i in sku_ids}
        w_series: dict[str, dict[str, float]] = {i: {} for i in sku_ids}

        total_cap_time = t_bucket * float(max_stations_a)

        for t in range(1, t_max + 1):
            bucket = str(t)
            n_t: dict[str, int] = {i: 0 for i in sku_ids}
            w_t: dict[str, float] = {i: 0.0 for i in sku_ids}
            net_before_rep: dict[str, int] = {
                i: items[i].pre_replenishment_net_stock_ns_pre[bucket] + cr_totals[i]
                for i in sku_ids
            }
            total_inv = sum(max(0, net_before_rep[i]) for i in sku_ids)
            used_time_t = 0.0

            def _rem_station_time() -> float:
                return max(0.0, total_cap_time - used_time_t)

            def _delta_inv_for_next_layer(item_id: str) -> int:
                cpl = items[item_id].cases_per_layer_cpl
                before = max(0, net_before_rep[item_id] + n_t[item_id] * cpl)
                after = max(0, net_before_rep[item_id] + (n_t[item_id] + 1) * cpl)
                return after - before

            def _needed_work_for_layer(item_id: str) -> float:
                wip_i = (cw_totals[item_id] + w_t[item_id]) - float(
                    cn_totals[item_id] + n_t[item_id]
                )
                return max(0.0, 1.0 - wip_i)

            def _can_complete_layer(item_id: str) -> bool:
                item = items[item_id]
                max_layers = item.max_pallets_per_bucket_k * item.layers_per_pallet_lpp
                if n_t[item_id] + 1 > max_layers:
                    return False
                if total_inv + _delta_inv_for_next_layer(item_id) > total_capacity_s:
                    return False
                needed_time = _needed_work_for_layer(item_id) * float(
                    item.layer_proc_time_l
                )
                return used_time_t + needed_time <= total_cap_time + 1e-11

            def _complete_one_layer(item_id: str) -> None:
                nonlocal total_inv, used_time_t
                delta_inv = _delta_inv_for_next_layer(item_id)
                n_t[item_id] += 1
                w_delta = max(
                    0.0,
                    float(cn_totals[item_id] + n_t[item_id])
                    - (cw_totals[item_id] + w_t[item_id]),
                )
                w_t[item_id] += w_delta
                total_inv += delta_inv
                used_time_t += w_delta * float(items[item_id].layer_proc_time_l)

            def _pass_a_key(item_id: str) -> tuple[int, float, int, str]:
                item = items[item_id]
                cur_cn = cn_totals[item_id] + n_t[item_id]
                is_current_deficit = 0 if cur_cn < cum_needed_layers[item_id][t] else 1
                unmet_cases = max(
                    0,
                    item.cumulative_demand_co[bucket]
                    - item.initial_inventory_i0
                    - cr_totals[item_id]
                    - n_t[item_id] * item.cases_per_layer_cpl,
                )
                backlog_red_per_min = min(
                    item.cases_per_layer_cpl, unmet_cases
                ) / float(item.layer_proc_time_l)
                rem_deficit = must_cum_layers[item_id][t] - cur_cn
                return (is_current_deficit, -backlog_red_per_min, -rem_deficit, item_id)

            # Pass A: Urgent / must_cum_layers[i][t] satisfaction
            while True:
                urgent_candidates = [
                    item_id
                    for item_id in sku_ids
                    if (cn_totals[item_id] + n_t[item_id]) < must_cum_layers[item_id][t]
                    and _can_complete_layer(item_id)
                ]
                if not urgent_candidates:
                    break
                best_item = min(urgent_candidates, key=_pass_a_key)
                _complete_one_layer(best_item)

            # Pass B: Station-time lookahead pre-replenishment for tau in t+1..T_max
            for tau in range(t + 1, t_max + 1):
                while _rem_station_time() > _HORIZON_TOL:
                    needed_future_time = sum(
                        float(items[item_id].layer_proc_time_l)
                        * max(
                            0.0,
                            float(must_cum_layers[item_id][tau])
                            - (cw_totals[item_id] + w_t[item_id]),
                        )
                        for item_id in sku_ids
                    )
                    future_cap = float(tau - t) * total_cap_time
                    if needed_future_time <= future_cap + _HORIZON_TOL:
                        break

                    whole_candidates = [
                        item_id
                        for item_id in sku_ids
                        if (cn_totals[item_id] + n_t[item_id])
                        < must_cum_layers[item_id][tau]
                        and _can_complete_layer(item_id)
                    ]
                    if whole_candidates:
                        best_whole = min(
                            whole_candidates,
                            key=lambda item_id: (
                                -(
                                    must_cum_layers[item_id][tau]
                                    - (cn_totals[item_id] + n_t[item_id])
                                ),
                                float(items[item_id].layer_proc_time_l),
                                item_id,
                            ),
                        )
                        _complete_one_layer(best_whole)
                        continue

                    if t < t_max:
                        frac_candidates = sorted(
                            (
                                item_id
                                for item_id in sku_ids
                                if items[item_id].max_pallets_per_bucket_k > 0
                                and (cn_totals[item_id] + n_t[item_id])
                                < must_cum_layers[item_id][tau]
                            ),
                            key=lambda item_id: (
                                -(
                                    float(must_cum_layers[item_id][tau])
                                    - (cw_totals[item_id] + w_t[item_id])
                                ),
                                float(items[item_id].layer_proc_time_l),
                                item_id,
                            ),
                        )
                        advanced = False
                        rem_time = _rem_station_time()
                        rem_horizon_cap = float(t_max - t) * total_cap_time
                        for item_id in frac_candidates:
                            l_i = float(items[item_id].layer_proc_time_l)
                            wip_i = (cw_totals[item_id] + w_t[item_id]) - float(
                                cn_totals[item_id] + n_t[item_id]
                            )
                            add_w = min(
                                rem_time / l_i,
                                max(0.0, 1.0 - wip_i - _WIP_EPS),
                            )
                            if add_w <= _HORIZON_TOL:
                                continue
                            needed_to_finish = (1.0 - (wip_i + add_w)) * l_i
                            if rem_horizon_cap + _HORIZON_TOL >= needed_to_finish:
                                w_t[item_id] += add_w
                                used_time_t += add_w * l_i
                                advanced = True
                                break
                        if advanced:
                            continue

                    break

            for item_id in sku_ids:
                cn_new = cn_totals[item_id] + n_t[item_id]
                cw_new = cw_totals[item_id] + w_t[item_id]
                snap_delta = float(cn_new) - cw_new
                if abs(snap_delta) <= _SNAP_TOL and w_t[item_id] + snap_delta >= 0.0:
                    w_t[item_id] += snap_delta
                    cw_new = float(cn_new)
                cn_totals[item_id] = cn_new
                cw_totals[item_id] = cw_new
                cr_totals[item_id] += items[item_id].cases_per_layer_cpl * n_t[item_id]
                n_series[item_id][bucket] = n_t[item_id]
                w_series[item_id][bucket] = w_t[item_id]

        _trim_incomplete_horizon_wip(
            sku_ids, t_max, n_series, w_series, cn_totals, cw_totals
        )

        # Pallet-layer decomposition, inventory/backlog, and strict deadline check
        item_schedules_raw: dict[str, dict[str, dict[str, int | float]]] = {}
        total_inv_by_bucket: dict[str, float] = {str(t): 0.0 for t in range(1, t_max + 1)}

        for item_id in sku_ids:
            item = items[item_id]
            cpl = item.cases_per_layer_cpl
            lpp = item.layers_per_pallet_lpp

            r_map: dict[str, int] = {}
            p_full_map: dict[str, int] = {}
            p_part_map: dict[str, int] = {}
            n_part_map: dict[str, int] = {}
            i_map: dict[str, float] = {}
            delta_map: dict[str, float] = {}

            running_cr = 0
            for t in range(1, t_max + 1):
                bucket = str(t)
                n_val = n_series[item_id][bucket]
                p_full, p_part, n_part = _decompose_pallets(n_val, lpp)
                r_val = cpl * n_val
                running_cr += r_val

                ns_val = float(
                    item.pre_replenishment_net_stock_ns_pre[bucket] + running_cr
                )
                inv_val = max(0.0, ns_val)
                delta_val = max(0.0, -ns_val)

                if strict_deadline and delta_val > CONSTRAINT_FLOAT_TOL:
                    raise SolverExecutionError(
                        f"Strict deadline mode infeasible for item {item_id!r} at bucket {bucket!r}: "
                        f"backlog_delta={delta_val}",
                        solver_status="INFEASIBLE",
                        details={
                            "item_id": item_id,
                            "bucket": bucket,
                            "backlog_delta": delta_val,
                        },
                    )

                p_full_map[bucket] = p_full
                p_part_map[bucket] = p_part
                n_part_map[bucket] = n_part
                r_map[bucket] = r_val
                i_map[bucket] = inv_val
                delta_map[bucket] = delta_val
                total_inv_by_bucket[bucket] += inv_val

            item_schedules_raw[item_id] = {
                "completed_layers_n": n_series[item_id],
                "replenished_cases_r": r_map,
                "full_pallets_p_full": p_full_map,
                "partial_pallets_p_part": p_part_map,
                "partial_pallet_layers_n_part": n_part_map,
                "effective_workload_w": w_series[item_id],
                "on_hand_inventory_i": i_map,
                "backlog_delta": delta_map,
            }

        theta1_map: dict[str, float] = {}
        theta2_map: dict[str, float] = {}
        z_req: dict[str, int] = {}
        for t in range(1, t_max + 1):
            bucket = str(t)
            tot_inv = total_inv_by_bucket[bucket]
            theta1_map[bucket] = min(tot_inv, float(s_lim))
            theta2_map[bucket] = max(0.0, tot_inv - float(s_lim))

            used_t = sum(
                float(items[item_id].layer_proc_time_l) * w_series[item_id][bucket]
                for item_id in sku_ids
            )
            if used_t <= _SNAP_TOL:
                z_req[bucket] = 0
            else:
                z_needed = math.ceil(max(0.0, used_t - _HORIZON_TOL) / t_bucket)
                z_req[bucket] = max(0, min(max_stations_a, z_needed))

        z_max = max(z_req.values())
        z_floor = max(0, z_max - z_delta)
        active_stations_z = {
            bucket: max(z_req[bucket], z_floor) for bucket in z_req
        }
        min_active = min(active_stations_z.values())
        max_active = max(active_stations_z.values())

        raw_outbound: dict[str, Any] = {
            "run_metadata": {
                "run_id": inbound_model.run_metadata.run_id,
                "status": self._status,
                "objective_value_j": 0.0,
                "solve_time_seconds": 0.0,
            },
            "station_schedule": {
                "min_active_stations": min_active,
                "max_active_stations": max_active,
                "active_stations_z": active_stations_z,
            },
            "reserve_utilization": {
                "normal_utilization_theta1": theta1_map,
                "excess_utilization_theta2": theta2_map,
            },
            "item_schedules": item_schedules_raw,
        }

        outbound = enrich_outbound_payload(raw_outbound)
        objective = evaluate_objective_j(inbound_model, outbound)
        elapsed = round(max(0.0, time.perf_counter() - start_time), 6)

        return outbound.model_copy(
            update={
                "run_metadata": outbound.run_metadata.model_copy(
                    update={
                        "objective_value_j": round(objective.computed_objective_j, 12),
                        "solve_time_seconds": elapsed,
                    }
                )
            }
        )
