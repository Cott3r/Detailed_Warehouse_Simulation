"""Pluggable Picking Order (PIO) Generator subsystem.

Provides strategy pattern implementations for generating realistic single- and
multi-SKU picking orders with deterministic PCG64 PRNG state management, cubature
validation, and pack-pattern sequencing.
"""

from __future__ import annotations

import json
import math
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Callable, ClassVar, Iterable, Optional, Sequence, TypeVar
from uuid import UUID, uuid5

import numpy as np

from sqlalchemy import func
from sqlmodel import Session, select

from warehouse_sim.src.config_schema import ExactOrderSpec, PIOGeneratorConfig, WarehouseConfig
from warehouse_sim.src.database import UnitOfWork
from warehouse_sim.src.models import (
    IncompatibleCubatureError,
    Item,
    LoadingAid,
    LoadingUnitCubature,
    OrderStatus,
    PackagingVersion,
    PickingOrder,
    PickingOrderLine,
    SimulationEventRecord,
    SimulationState,
    UnknownPIOStrategyError,
)

__all__ = [
    "PIOGenerationContext",
    "BasePIOGenerationStrategy",
    "PIOStrategyRegistry",
    "StatisticalMultiSKUStrategy",
    "ABCVelocityWeightedStrategy",
    "ExactOrderStrategy",
    "PickingOrderGenerator",
    "sample_distribution",
    "validate_concurrency_schedule_args",
    "UnknownPIOStrategyError",
    "IncompatibleCubatureError",
]

StrategyT = TypeVar("StrategyT", bound=type["BasePIOGenerationStrategy"])


@dataclass(frozen=True)
class PIOGenerationContext:
    """Read-only snapshot passed to PIO generation strategies."""

    state_id: UUID
    current_sim_time: float
    config: PIOGeneratorConfig
    available_items: list[Item]
    pkvs_by_item_id: dict[UUID, list[PackagingVersion]]
    target_cubature: LoadingUnitCubature
    target_loading_aid: LoadingAid
    fastest_picking_case_time_s: float
    picking_reserve_to_station_transit_s: float
    context_pre_sorted: bool = False
    context_validated: bool = False


def sample_distribution(
    rng: np.random.Generator,
    dist_type: str,
    mu: float,
    min_val: int = 1,
    max_val: Optional[int] = None,
) -> int:
    """Samples a discrete integer from the specified distribution clamped to [min_val, max_val].

    Supported distributions:
      - POISSON: Poisson draw with lambda = max(0.01, mu)
      - NORMAL: Normal draw with loc = mu, scale = max(0.1, 0.35 * mu)
      - UNIFORM: Uniform discrete draw in [round(0.5 * mu), round(1.5 * mu)]
      - FIXED: Deterministic constant round(mu)
    """
    kind = dist_type.upper().strip()
    if kind == "POISSON":
        val = int(rng.poisson(lam=max(0.01, float(mu))))
    elif kind == "NORMAL":
        val = int(round(rng.normal(loc=float(mu), scale=max(0.1, 0.35 * float(mu)))))
    elif kind == "UNIFORM":
        low = max(1, int(round(0.5 * float(mu))))
        high = max(low + 1, int(round(1.5 * float(mu))))
        val = int(rng.integers(low=low, high=high + 1))
    elif kind == "FIXED":
        val = int(round(float(mu)))
    else:
        raise ValueError(
            f"Unsupported distribution type '{dist_type}'. "
            f"Must be one of: 'POISSON', 'NORMAL', 'UNIFORM', 'FIXED'."
        )

    val = max(min_val, val)
    if max_val is not None:
        val = min(max_val, val)
    return val


class BasePIOGenerationStrategy(ABC):
    """Abstract base class for all PIO generation strategies."""

    def __init__(self, config: PIOGeneratorConfig, rng: np.random.Generator) -> None:
        self.config = config
        self.rng = rng

    @abstractmethod
    def generate_orders(
        self,
        context: PIOGenerationContext,
        batch_size: Optional[int] = None,
        order_offset: int = 0,
    ) -> list[tuple[PickingOrder, list[PickingOrderLine]]]:
        """Generate one wave/batch of PickingOrders and their PickingOrderLines."""

    def export_rng_state(self) -> str:
        """Serializes the exact PCG64 bit-generator internal state to JSON for deterministic checkpointing."""
        return json.dumps(self.rng.bit_generator.state)

    def restore_rng_state(self, rng_state_json: str) -> None:
        """Restores the exact PCG64 bit-generator internal state during checkpoint rewind or genesis reset."""
        self.rng.bit_generator.state = json.loads(rng_state_json)


class PIOStrategyRegistry:
    """Registry for pluggable PIO generation strategies."""

    _strategies: ClassVar[dict[str, type[BasePIOGenerationStrategy]]] = {}

    @classmethod
    def register(cls, *names: str) -> Callable[[StrategyT], StrategyT]:
        """Decorator to register a strategy class under one or more case-insensitive names."""

        def decorator(strategy_cls: StrategyT) -> StrategyT:
            for name in names:
                clean_name = name.lower().strip()
                cls._strategies[clean_name] = strategy_cls
            return strategy_cls

        return decorator

    @classmethod
    def get(cls, name: str) -> type[BasePIOGenerationStrategy]:
        """Retrieves a registered strategy class by case-insensitive name."""
        clean_name = name.lower().strip()
        if clean_name not in cls._strategies:
            available = sorted(cls._strategies.keys())
            raise UnknownPIOStrategyError(
                f"Unknown PIO generation strategy '{name}'. Registered strategies: {available}"
            )
        return cls._strategies[clean_name]

    @classmethod
    def create(
        cls,
        config: PIOGeneratorConfig,
        rng: Optional[np.random.Generator] = None,
    ) -> BasePIOGenerationStrategy:
        """Instantiates the strategy configured in config.strategy_name."""
        if rng is None:
            rng = np.random.Generator(np.random.PCG64(config.random_seed))
        strategy_cls = cls.get(config.strategy_name)
        return strategy_cls(config=config, rng=rng)


def _validate_items_cubature(
    items: Iterable[Item],
    pkvs_by_item_id: dict[UUID, list[PackagingVersion]],
    target_cubature: LoadingUnitCubature,
) -> None:
    """Ensures that no single case exceeds the target cubature's volume or weight capacity."""
    max_vol = target_cubature.max_load_volume_m3 + 1e-6
    max_wt = target_cubature.max_weight_kg + 1e-6

    for item in items:
        if item.weight_kg_per_case > max_wt:
            raise IncompatibleCubatureError(
                f"Item '{item.item_number}' case weight ({item.weight_kg_per_case:.3f} kg) "
                f"exceeds target cubature '{target_cubature.name}' max_weight_kg "
                f"({target_cubature.max_weight_kg:.3f} kg)"
            )
        pkvs = pkvs_by_item_id.get(item.id, [])
        for pkv in pkvs:
            if pkv.case_volume_m3 > max_vol:
                raise IncompatibleCubatureError(
                    f"Item '{item.item_number}' PKV '{pkv.version_code}' case volume "
                    f"({pkv.case_volume_m3:.6f} m3) exceeds target cubature "
                    f"'{target_cubature.name}' max_load_volume_m3 "
                    f"({target_cubature.max_load_volume_m3:.6f} m3)"
                )


def _resolve_default_pkv(
    item: Item,
    pkvs: Sequence[PackagingVersion],
) -> PackagingVersion:
    """Resolve an item's default PackagingVersion or fall back to canonical first PKV."""
    sorted_pkvs = sorted(pkvs, key=lambda p: p.version_code)
    if item.default_pkv_id is not None:
        for pkv in sorted_pkvs:
            if pkv.id == item.default_pkv_id:
                return pkv
    if sorted_pkvs:
        return sorted_pkvs[0]
    raise ValueError(f"Item '{item.item_number}' has no packaging version.")


def _pack_pattern_key(
    cand: tuple[Item, PackagingVersion, int],
) -> tuple[float, float, float, str]:
    """Deterministic pack-pattern sort key (densest/heaviest first, tie-broken by item_number)."""
    cand_item, cand_pkv, _ = cand
    density = cand_item.weight_kg_per_case / max(1e-9, cand_pkv.case_volume_m3)
    layer_weight = cand_pkv.cases_per_layer * cand_item.weight_kg_per_case
    return (
        -round(density, 6),
        -round(layer_weight, 6),
        -round(cand_pkv.case_volume_m3, 6),
        cand_item.item_number,
    )


def _partition_candidates_into_pallets(
    sorted_candidates: Sequence[tuple[Item, PackagingVersion, int]],
    max_vol: float,
    max_wt: float,
    overflow_mode: str,
) -> list[list[tuple[Item, PackagingVersion, int]]]:
    """Partition pre-sorted (Item, PackagingVersion, cases) candidates into cubature-feasible pallets."""
    pallets: list[list[tuple[Item, PackagingVersion, int]]] = []
    if overflow_mode == "cap":
        current_vol = 0.0
        current_wt = 0.0
        capped_lines: list[tuple[Item, PackagingVersion, int]] = []
        for cand_item, cand_pkv, cases in sorted_candidates:
            rem_vol = max_vol - current_vol
            rem_wt = max_wt - current_wt
            if rem_vol <= 1e-9 or rem_wt <= 1e-9:
                continue
            case_vol = cand_pkv.case_volume_m3
            case_wt = cand_item.weight_kg_per_case
            fit_vol = int((rem_vol + 1e-6) / case_vol)
            fit_wt = int((rem_wt + 1e-6) / case_wt)
            fit_cases = min(cases, fit_vol, fit_wt)
            if fit_cases > 0:
                capped_lines.append((cand_item, cand_pkv, fit_cases))
                current_vol += fit_cases * case_vol
                current_wt += fit_cases * case_wt
        if capped_lines:
            pallets.append(capped_lines)
    elif overflow_mode == "split":
        current_vol = 0.0
        current_wt = 0.0
        current_pallet_lines: list[tuple[Item, PackagingVersion, int]] = []
        for cand_item, cand_pkv, cases in sorted_candidates:
            cases_remaining = cases
            case_vol = cand_pkv.case_volume_m3
            case_wt = cand_item.weight_kg_per_case
            while cases_remaining > 0:
                rem_vol = max_vol - current_vol
                rem_wt = max_wt - current_wt
                fit_vol = int((rem_vol + 1e-6) / case_vol)
                fit_wt = int((rem_wt + 1e-6) / case_wt)
                fit_cases = min(cases_remaining, fit_vol, fit_wt)
                if fit_cases > 0:
                    current_pallet_lines.append((cand_item, cand_pkv, fit_cases))
                    current_vol += fit_cases * case_vol
                    current_wt += fit_cases * case_wt
                    cases_remaining -= fit_cases
                if cases_remaining > 0:
                    if current_pallet_lines:
                        pallets.append(current_pallet_lines)
                        current_pallet_lines = []
                        current_vol = 0.0
                        current_wt = 0.0
                    elif fit_cases == 0:
                        raise IncompatibleCubatureError(
                            f"Item '{cand_item.item_number}' single case cannot fit into target cubature "
                            f"(vol={case_vol:.6f} m3 vs {max_vol:.6f} m3, wt={case_wt:.3f} kg vs {max_wt:.3f} kg)"
                        )
        if current_pallet_lines:
            pallets.append(current_pallet_lines)
    else:
        raise ValueError(
            f"Unsupported cubature_overflow_mode '{overflow_mode}'. Must be 'split' or 'cap'."
        )
    return pallets


def _build_picking_order_from_pallet(
    context: PIOGenerationContext,
    pallet_lines: Sequence[tuple[Item, PackagingVersion, int]],
    order_counter: int,
    planned_start_lead_time_s: float,
    staging_slack_time_s: float,
) -> tuple[PickingOrder, list[PickingOrderLine]]:
    """Build a PickingOrder and pack-pattern sorted PickingOrderLines from one pallet."""
    order_id = uuid5(context.state_id, f"PIO:{order_counter}")

    # Ensure strict pack-pattern sort on this pallet
    sorted_pallet = sorted(pallet_lines, key=_pack_pattern_key)
    order_lines: list[PickingOrderLine] = []
    for seq_idx, (cand_item, cand_pkv, cases) in enumerate(sorted_pallet):
        line_id = uuid5(order_id, f"POL:{seq_idx + 1}")
        line = PickingOrderLine(
            id=line_id,
            state_id=context.state_id,
            pio_id=order_id,
            item_id=cand_item.id,
            pkv_id=cand_pkv.id,
            cases_required=cases,
            cases_allocated_in_reserve=0,
            cases_picked=0,
            sequence_index=seq_idx,
        )
        order_lines.append(line)

    total_cases = sum(l.cases_required for l in order_lines)
    planned_start = round(context.current_sim_time + planned_start_lead_time_s, 6)
    est_duration = round(
        total_cases * context.fastest_picking_case_time_s
        + context.picking_reserve_to_station_transit_s,
        6,
    )
    planned_finish = round(planned_start + est_duration, 6)
    latest_finish = round(planned_finish + staging_slack_time_s, 6)

    order = PickingOrder(
        id=order_id,
        state_id=context.state_id,
        pio_number=f"PIO-{order_counter:06d}",
        target_cubature_id=context.target_cubature.id,
        status=OrderStatus.PLANNED,
        total_cases_required=total_cases,
        total_cases_picked=0,
        planned_start_time=planned_start,
        estimated_duration=est_duration,
        planned_finish_time=planned_finish,
        latest_finish_time=latest_finish,
        lines=order_lines,
    )
    return order, order_lines


def validate_concurrency_schedule_args(
    max_concurrent_orders: Optional[int],
    stagger_gap_s: Optional[float],
) -> tuple[Optional[int], float]:
    """Validate and normalize optional concurrency lane scheduling arguments."""
    if max_concurrent_orders is not None:
        if (
            isinstance(max_concurrent_orders, bool)
            or not isinstance(max_concurrent_orders, int)
            or max_concurrent_orders < 1
        ):
            raise ValueError("max_concurrent_orders must be an integer >= 1.")

    if stagger_gap_s is None:
        gap = 0.0
    elif isinstance(stagger_gap_s, bool):
        raise ValueError("stagger_gap_s must be a finite float >= 0.0.")
    else:
        try:
            gap = float(stagger_gap_s)
        except (TypeError, ValueError) as exc:
            raise ValueError("stagger_gap_s must be a finite float >= 0.0.") from exc

    if not math.isfinite(gap) or gap < 0.0:
        raise ValueError("stagger_gap_s must be a finite float >= 0.0.")
    if gap == 0.0:
        gap = 0.0

    if max_concurrent_orders is None and gap > 0.0:
        raise ValueError("stagger_gap_s > 0 requires max_concurrent_orders to be set.")

    return max_concurrent_orders, gap


def _apply_concurrency_lane_schedule(
    generated_entries: Sequence[tuple[PickingOrder, list[PickingOrderLine], bool]],
    base_start_time: float,
    max_concurrent_orders: int,
    stagger_gap_s: float,
) -> None:
    """Assign unpinned generated PIO pallets across virtual concurrency lanes in deterministic order."""
    rounded_base_start = round(base_start_time, 6)
    lanes: list[tuple[float, bool]] = [(rounded_base_start, False) for _ in range(max_concurrent_orders)]

    for order, _lines, is_pinned in generated_entries:
        if is_pinned:
            continue

        lane_idx = min(range(max_concurrent_orders), key=lambda idx: (lanes[idx][0], idx))
        avail_t, has_assigned = lanes[lane_idx]
        start_t = rounded_base_start if not has_assigned else round(avail_t + stagger_gap_s, 6)
        slack_s = round(order.latest_finish_time - order.planned_finish_time, 6)
        finish_t = round(start_t + order.estimated_duration, 6)
        latest_t = round(finish_t + slack_s, 6)

        order.planned_start_time = start_t
        order.planned_finish_time = finish_t
        order.latest_finish_time = latest_t
        lanes[lane_idx] = (finish_t, True)


@PIOStrategyRegistry.register("statistical_multi_sku")
class StatisticalMultiSKUStrategy(BasePIOGenerationStrategy):
    """Default statistical multi-SKU PIO generation strategy.

    Samples SKU counts and case quantities using configured probability distributions,
    canonically sorts catalog inputs for DB query order invariance, enforces single-case
    cubature limits, and orders lines using pack-pattern density/weight heuristics.
    """

    def _validate_cubature(self, context: PIOGenerationContext) -> None:
        """Ensures that no single case exceeds the target cubature's volume or weight capacity."""
        _validate_items_cubature(
            context.available_items,
            context.pkvs_by_item_id,
            context.target_cubature,
        )

    def _select_skus(
        self,
        sorted_items: list[Item],
        sku_count: int,
    ) -> list[Item]:
        """Selects sku_count distinct items from sorted_items uniformly without replacement."""
        chosen_indices = self.rng.choice(len(sorted_items), size=sku_count, replace=False)
        return [sorted_items[i] for i in chosen_indices]

    def generate_orders(
        self,
        context: PIOGenerationContext,
        batch_size: Optional[int] = None,
        order_offset: int = 0,
    ) -> list[tuple[PickingOrder, list[PickingOrderLine]]]:
        if not context.context_validated:
            self._validate_cubature(context)

        if context.context_pre_sorted:
            sorted_items = context.available_items
            if not sorted_items:
                return []
            sorted_pkvs_by_item_id = context.pkvs_by_item_id
        else:
            # Canonical sorting: items by item_number ASC, PKVs by version_code ASC
            sorted_items = sorted(context.available_items, key=lambda it: it.item_number)
            if not sorted_items:
                return []

            sorted_pkvs_by_item_id = {
                item.id: sorted(context.pkvs_by_item_id.get(item.id, []), key=lambda p: p.version_code)
                for item in sorted_items
            }

        # Wave sizing: explicit batch_size > auto_wave_batch_size > simultaneous_items_picked heuristic
        if batch_size is None:
            if self.config.auto_wave_batch_size is not None:
                effective_batch_size = max(1, int(self.config.auto_wave_batch_size))
            else:
                effective_batch_size = max(
                    1,
                    int(round(self.config.simultaneous_items_picked / self.config.avg_items_needed_per_order)),
                )
        else:
            effective_batch_size = max(1, int(batch_size))

        overflow_mode = str(
            self.config.custom_options.get("cubature_overflow_mode", "split")
        ).lower().strip()
        max_vol = context.target_cubature.max_load_volume_m3
        max_wt = context.target_cubature.max_weight_kg

        results: list[tuple[PickingOrder, list[PickingOrderLine]]] = []
        order_counter = order_offset

        for _ in range(effective_batch_size):
            # Sample distinct SKU count K
            sku_count = sample_distribution(
                self.rng,
                self.config.sku_count_distribution,
                self.config.avg_items_needed_per_order,
                min_val=1,
                max_val=len(sorted_items),
            )

            # Select K distinct items
            chosen_items = self._select_skus(sorted_items, sku_count)

            line_candidates: list[tuple[Item, PackagingVersion, int]] = []
            for item in chosen_items:
                pkvs = sorted_pkvs_by_item_id.get(item.id, [])
                resolved_pkv = _resolve_default_pkv(item, pkvs)

                cases_required = sample_distribution(
                    self.rng,
                    self.config.cases_per_item_distribution,
                    self.config.avg_cases_per_item,
                    min_val=1,
                )
                line_candidates.append((item, resolved_pkv, cases_required))

            # Initial pack-pattern sort of candidates (densest/heaviest first)
            sorted_candidates = sorted(line_candidates, key=_pack_pattern_key)

            # Partition into pallets based on cubature overflow_mode
            pallets = _partition_candidates_into_pallets(
                sorted_candidates=sorted_candidates,
                max_vol=max_vol,
                max_wt=max_wt,
                overflow_mode=overflow_mode,
            )

            # Build PickingOrder and PickingOrderLine objects for each resulting pallet
            for pallet_lines in pallets:
                order_counter += 1
                order, order_lines = _build_picking_order_from_pallet(
                    context=context,
                    pallet_lines=pallet_lines,
                    order_counter=order_counter,
                    planned_start_lead_time_s=self.config.planned_start_lead_time_s,
                    staging_slack_time_s=self.config.staging_slack_time_s,
                )
                results.append((order, order_lines))

        return results


@PIOStrategyRegistry.register("abc_velocity_weighted")
class ABCVelocityWeightedStrategy(StatisticalMultiSKUStrategy):
    """ABC velocity-weighted multi-SKU PIO generation strategy.

    Biases SKU selection toward high-velocity items according to configured
    ABC class weights (default: A=70%, B=20%, C=10%) with optional seasonal multipliers.
    """

    def __init__(self, config: PIOGeneratorConfig, rng: np.random.Generator) -> None:
        super().__init__(config, rng)
        self._item_probs_cache: dict[
            tuple[int, int, str, str], tuple[list[Item], np.ndarray]
        ] = {}

    def _compute_item_probabilities(
        self,
        sorted_items: list[Item],
    ) -> np.ndarray:
        raw_weights_dict = self.config.custom_options.get(
            "abc_weights", {"A": 0.70, "B": 0.20, "C": 0.10}
        )
        class_weights: dict[str, float] = {
            str(k).upper().strip(): float(v) for k, v in raw_weights_dict.items()
        }

        # Apply seasonal multiplier if present
        seasonal_mult = self.config.custom_options.get("seasonal_multiplier", 1.0)
        if isinstance(seasonal_mult, (int, float)):
            class_weights["A"] = class_weights.get("A", 0.70) * float(seasonal_mult)
        elif isinstance(seasonal_mult, dict):
            for k, v in seasonal_mult.items():
                class_weights[str(k).upper().strip()] = class_weights.get(
                    str(k).upper().strip(), 0.0
                ) * float(v)

        # Count available items per class in sorted_items
        class_counts: dict[str, int] = {}
        for it in sorted_items:
            cls_name = (it.abc_class or "C").upper().strip()
            class_counts[cls_name] = class_counts.get(cls_name, 0) + 1

        # Keep weights only for classes that have available items
        available_class_weights: dict[str, float] = {}
        for cls_name, count in class_counts.items():
            if count > 0:
                available_class_weights[cls_name] = max(0.0, class_weights.get(cls_name, 0.0))

        total_weight = sum(available_class_weights.values())
        if total_weight <= 0:
            return np.ones(len(sorted_items), dtype=np.float64) / len(sorted_items)

        # Normalized class weights across available classes
        normalized_class_weights = {
            cls_name: wt / total_weight for cls_name, wt in available_class_weights.items()
        }

        # Calculate individual item probability: normalized_class_weight / count_in_class
        item_probs = np.zeros(len(sorted_items), dtype=np.float64)
        for idx, it in enumerate(sorted_items):
            cls_name = (it.abc_class or "C").upper().strip()
            count = class_counts[cls_name]
            cls_prob = normalized_class_weights.get(cls_name, 0.0)
            item_probs[idx] = cls_prob / count

        # Normalize across items to ensure sum == 1.0
        sum_probs = np.sum(item_probs)
        if sum_probs > 0:
            item_probs = item_probs / sum_probs
        else:
            item_probs = np.ones(len(sorted_items), dtype=np.float64) / len(sorted_items)

        return item_probs

    def _select_skus(
        self,
        sorted_items: list[Item],
        sku_count: int,
    ) -> list[Item]:
        cache = getattr(self, "_item_probs_cache", None)
        if cache is None:
            cache = {}
            self._item_probs_cache = cache

        cache_key = (
            id(sorted_items),
            len(sorted_items),
            repr(self.config.custom_options.get("abc_weights")),
            repr(self.config.custom_options.get("seasonal_multiplier")),
        )
        cached_entry = cache.get(cache_key)
        if cached_entry is not None and cached_entry[0] is sorted_items:
            item_probs = cached_entry[1]
        else:
            item_probs = self._compute_item_probabilities(sorted_items)
            if len(cache) >= 8:
                cache.pop(next(iter(cache)))
            cache[cache_key] = (sorted_items, item_probs)

        chosen_indices = self.rng.choice(
            len(sorted_items),
            size=sku_count,
            replace=False,
            p=item_probs,
        )
        return [sorted_items[i] for i in chosen_indices]


@PIOStrategyRegistry.register("exact_orders", "exact")
class ExactOrderStrategy(BasePIOGenerationStrategy):
    """Deterministic exact SKU and case-count PIO generation strategy.

    Generates picking orders directly from ExactOrderSpec definitions without
    consuming or modifying the PCG64 PRNG stream.
    """

    def _generate_from_specs_with_metadata(
        self,
        context: PIOGenerationContext,
        specs: Sequence[ExactOrderSpec],
        order_offset: int = 0,
    ) -> list[tuple[PickingOrder, list[PickingOrderLine], bool]]:
        """Generate PickingOrders/Lines from ExactOrderSpecs along with explicit lead-time flag."""
        if not specs:
            return []

        items_by_number = {it.item_number: it for it in context.available_items}
        overflow_mode = str(
            self.config.custom_options.get(
                "cubature_overflow_mode",
                context.config.custom_options.get("cubature_overflow_mode", "split"),
            )
        ).lower().strip()
        max_vol = context.target_cubature.max_load_volume_m3
        max_wt = context.target_cubature.max_weight_kg

        results: list[tuple[PickingOrder, list[PickingOrderLine], bool]] = []
        order_counter = order_offset

        for spec in specs:
            aggregated_cases: dict[str, int] = {}
            for line in spec.lines:
                aggregated_cases[line.item_number] = (
                    aggregated_cases.get(line.item_number, 0) + line.cases_needed
                )

            line_candidates: list[tuple[Item, PackagingVersion, int]] = []
            for item_number, cases_needed in aggregated_cases.items():
                item = items_by_number.get(item_number)
                if item is None:
                    raise ValueError(
                        f"Unknown SKU item_number '{item_number}' in exact order specification."
                    )
                resolved_pkv = _resolve_default_pkv(item, context.pkvs_by_item_id.get(item.id, []))
                _validate_items_cubature(
                    [item],
                    {item.id: [resolved_pkv]},
                    context.target_cubature,
                )
                line_candidates.append((item, resolved_pkv, cases_needed))

            sorted_candidates = sorted(line_candidates, key=_pack_pattern_key)
            pallets = _partition_candidates_into_pallets(
                sorted_candidates=sorted_candidates,
                max_vol=max_vol,
                max_wt=max_wt,
                overflow_mode=overflow_mode,
            )

            has_explicit_lead_time = spec.planned_start_lead_time_s is not None
            lead_time_s = (
                spec.planned_start_lead_time_s
                if spec.planned_start_lead_time_s is not None
                else context.config.planned_start_lead_time_s
            )
            slack_time_s = (
                spec.staging_slack_time_s
                if spec.staging_slack_time_s is not None
                else context.config.staging_slack_time_s
            )

            for pallet_lines in pallets:
                order_counter += 1
                order, order_lines = _build_picking_order_from_pallet(
                    context=context,
                    pallet_lines=pallet_lines,
                    order_counter=order_counter,
                    planned_start_lead_time_s=lead_time_s,
                    staging_slack_time_s=slack_time_s,
                )
                results.append((order, order_lines, has_explicit_lead_time))

        return results

    def generate_from_specs(
        self,
        context: PIOGenerationContext,
        specs: Sequence[ExactOrderSpec],
        order_offset: int = 0,
    ) -> list[tuple[PickingOrder, list[PickingOrderLine]]]:
        """Generate PickingOrders and PickingOrderLines from explicit ExactOrderSpec definitions."""
        return [
            (order, order_lines)
            for order, order_lines, _ in self._generate_from_specs_with_metadata(
                context, specs, order_offset=order_offset
            )
        ]

    def generate_orders(
        self,
        context: PIOGenerationContext,
        batch_size: Optional[int] = None,
        order_offset: int = 0,
    ) -> list[tuple[PickingOrder, list[PickingOrderLine]]]:
        specs = self.config.exact_orders
        if batch_size is not None:
            specs = specs[: max(0, int(batch_size))]
        return self.generate_from_specs(context, specs, order_offset=order_offset)


class PickingOrderGenerator:
    """Coordinator for generating and persisting picking orders.

    Manages active generation strategies, context assembly from simulation state,
    deterministic entity ID generation, and simulation event tracking.
    """

    def __init__(
        self,
        config: PIOGeneratorConfig,
        rng: Optional[np.random.Generator] = None,
    ) -> None:
        self.config = config
        self.strategy: BasePIOGenerationStrategy = PIOStrategyRegistry.create(config, rng)
        self._catalog_cache: dict[
            tuple[UUID, str, int, int],
            tuple[
                list[Item],
                dict[UUID, list[PackagingVersion]],
                LoadingUnitCubature,
                LoadingAid,
            ],
        ] = {}
        self._validated_cubature_keys: set[tuple[UUID, UUID, int, int]] = set()

    @staticmethod
    def _get_db_bind_id(session: Session) -> int:
        bind = session.get_bind()
        return id(bind) if bind is not None else 0

    def invalidate_catalog_cache(self) -> None:
        """Clear cached catalog items, PKVs, cubatures, and validation flags."""
        self._catalog_cache.clear()
        self._validated_cubature_keys.clear()

    @property
    def rng(self) -> np.random.Generator:
        """Returns the PRNG instance managed by the active strategy."""
        return self.strategy.rng

    def export_rng_state(self) -> str:
        """Serializes current PRNG state to JSON."""
        return self.strategy.export_rng_state()

    def restore_rng_state(self, rng_state_json: str) -> None:
        """Restores PRNG state from JSON."""
        self.strategy.restore_rng_state(rng_state_json)

    def build_context(
        self,
        session: Session,
        state: SimulationState,
        config: WarehouseConfig,
    ) -> PIOGenerationContext:
        """Constructs an immutable PIOGenerationContext snapshot from database state."""
        target_cub_name = config.pio_generator.target_outbound_cubature
        item_count = int(
            session.scalar(select(func.count(Item.id)).where(Item.state_id == state.id)) or 0
        )
        db_bind_id = self._get_db_bind_id(session)
        cache_key = (state.id, target_cub_name, item_count, db_bind_id)

        cached = self._catalog_cache.get(cache_key)
        if cached is not None:
            sorted_items, sorted_pkvs_by_item_id, target_cubature, target_loading_aid = cached
        else:
            items = list(session.exec(select(Item).where(Item.state_id == state.id)).all())
            pkvs = list(
                session.exec(
                    select(PackagingVersion).where(PackagingVersion.state_id == state.id)
                ).all()
            )
            raw_pkvs_by_item_id: dict[UUID, list[PackagingVersion]] = {}
            for pkv in pkvs:
                raw_pkvs_by_item_id.setdefault(pkv.item_id, []).append(pkv)

            sorted_items = sorted(items, key=lambda it: it.item_number)
            sorted_pkvs_by_item_id = {
                it.id: sorted(raw_pkvs_by_item_id.get(it.id, []), key=lambda p: p.version_code)
                for it in sorted_items
            }

            target_cubature = session.exec(
                select(LoadingUnitCubature).where(
                    LoadingUnitCubature.state_id == state.id,
                    LoadingUnitCubature.name == target_cub_name,
                )
            ).first()
            if target_cubature is None:
                raise ValueError(
                    f"Target cubature '{target_cub_name}' not found for state {state.id}"
                )

            target_loading_aid = session.get(LoadingAid, target_cubature.loading_aid_id)
            if target_loading_aid is None:
                raise ValueError(
                    f"Loading aid {target_cubature.loading_aid_id} for cubature '{target_cub_name}' "
                    f"not found for state {state.id}"
                )

            if not getattr(session, "expire_on_commit", False):
                self._catalog_cache[cache_key] = (
                    sorted_items,
                    sorted_pkvs_by_item_id,
                    target_cubature,
                    target_loading_aid,
                )

        val_key = (state.id, target_cubature.id, item_count, db_bind_id)
        context_validated = val_key in self._validated_cubature_keys

        fastest_picking_case_time_s = config.stations.picking_robot.time_per_case_s
        picking_reserve_to_station_transit_s = config.transport.picking_reserve_to_picking_s

        return PIOGenerationContext(
            state_id=state.id,
            current_sim_time=state.sim_time,
            config=config.pio_generator,
            available_items=sorted_items,
            pkvs_by_item_id=sorted_pkvs_by_item_id,
            target_cubature=target_cubature,
            target_loading_aid=target_loading_aid,
            fastest_picking_case_time_s=fastest_picking_case_time_s,
            picking_reserve_to_station_transit_s=picking_reserve_to_station_transit_s,
            context_pre_sorted=True,
            context_validated=context_validated,
        )

    def _persist_generated_orders(
        self,
        uow: UnitOfWork,
        state: SimulationState,
        generated: list[tuple[PickingOrder, list[PickingOrderLine]]],
        advance_rng: bool,
        event_extra: Optional[dict[str, Any]] = None,
    ) -> list[PickingOrder]:
        """Assign deterministic IDs, persist generated PickingOrders/Lines, and record PIO_BATCH_GENERATED."""
        persisted_orders: list[PickingOrder] = []
        to_stage: list[Any] = []
        for order, lines in generated:
            order_id, pio_seq = uow.states.generate_deterministic_id(state, "PIO")
            order.id = order_id
            order.state_id = state.id
            order.pio_number = f"PIO-{pio_seq:06d}"

            persisted_lines: list[PickingOrderLine] = []
            for line in lines:
                line_id, _pol_seq = uow.states.generate_deterministic_id(state, "POL")
                line.id = line_id
                line.state_id = state.id
                line.pio_id = order.id
                persisted_lines.append(line)

            order.lines = persisted_lines
            to_stage.append(order)
            to_stage.extend(persisted_lines)
            persisted_orders.append(order)

        if advance_rng and not isinstance(self.strategy, ExactOrderStrategy):
            state.rng_state_json = self.export_rng_state()

        event_seq = uow.states.next_event_sequence_id(state)
        to_stage.append(state)

        payload: dict[str, Any] = {
            "orders_generated": len(persisted_orders),
            "order_numbers": [o.pio_number for o in persisted_orders],
        }
        if event_extra:
            payload.update(event_extra)

        event_record = SimulationEventRecord(
            id=uuid5(state.id, f"EVENT:{event_seq}"),
            state_id=state.id,
            sequence_id=event_seq,
            sim_time=state.sim_time,
            priority=10,
            event_type="PIO_BATCH_GENERATED",
            payload_json=json.dumps(payload),
        )
        to_stage.append(event_record)
        uow.session.add_all(to_stage)
        uow.session.flush()

        return persisted_orders

    def generate_and_persist(
        self,
        uow: UnitOfWork,
        state_id: UUID,
        config: WarehouseConfig,
        batch_size: Optional[int] = None,
        max_concurrent_orders: Optional[int] = None,
        stagger_gap_s: Optional[float] = None,
    ) -> list[PickingOrder]:
        """Generates a wave of PickingOrders and persists them along with lines and event logs."""
        max_conc, gap = validate_concurrency_schedule_args(max_concurrent_orders, stagger_gap_s)

        state = uow.states.get_by_id(state_id)
        if state is None:
            raise ValueError(f"SimulationState with id '{state_id}' not found.")

        if state.rng_state_json and state.rng_state_json != "{}":
            self.restore_rng_state(state.rng_state_json)

        context = self.build_context(uow.session, state, config)
        event_extra: Optional[dict[str, Any]] = None

        if max_conc is not None:
            if isinstance(self.strategy, ExactOrderStrategy):
                specs = self.strategy.config.exact_orders
                if batch_size is not None:
                    specs = specs[: max(0, int(batch_size))]
                entries = self.strategy._generate_from_specs_with_metadata(context, specs)
            else:
                raw_generated = self.strategy.generate_orders(context, batch_size=batch_size)
                entries = [(order, lines, False) for order, lines in raw_generated]

            base_start_time = round(
                context.current_sim_time + context.config.planned_start_lead_time_s, 6
            )
            _apply_concurrency_lane_schedule(
                entries,
                base_start_time=base_start_time,
                max_concurrent_orders=max_conc,
                stagger_gap_s=gap,
            )
            generated = [(order, lines) for order, lines, _ in entries]
            event_extra = {"max_concurrent_orders": max_conc, "stagger_gap_s": gap}
        else:
            generated = self.strategy.generate_orders(context, batch_size=batch_size)

        if isinstance(self.strategy, StatisticalMultiSKUStrategy) and not getattr(
            uow.session, "expire_on_commit", False
        ):
            self._validated_cubature_keys.add(
                (
                    state.id,
                    context.target_cubature.id,
                    len(context.available_items),
                    self._get_db_bind_id(uow.session),
                )
            )

        advance_rng = not isinstance(self.strategy, ExactOrderStrategy)
        return self._persist_generated_orders(
            uow=uow,
            state=state,
            generated=generated,
            advance_rng=advance_rng,
            event_extra=event_extra,
        )

    def generate_exact_orders(
        self,
        uow: UnitOfWork,
        state_id: UUID,
        config: WarehouseConfig,
        exact_orders: Sequence[ExactOrderSpec],
        max_concurrent_orders: Optional[int] = None,
        stagger_gap_s: Optional[float] = None,
    ) -> list[PickingOrder]:
        """Generates and persists explicit PickingOrders without perturbing statistical PRNG state."""
        if not exact_orders:
            raise ValueError("exact_orders must contain at least one ExactOrderSpec.")
        max_conc, gap = validate_concurrency_schedule_args(max_concurrent_orders, stagger_gap_s)

        state = uow.states.get_by_id(state_id)
        if state is None:
            raise ValueError(f"SimulationState with id '{state_id}' not found.")

        context = self.build_context(uow.session, state, config)
        exact_strategy = ExactOrderStrategy(config.pio_generator, self.rng)
        entries = exact_strategy._generate_from_specs_with_metadata(context, exact_orders)

        if max_conc is not None:
            base_start_time = round(
                context.current_sim_time + context.config.planned_start_lead_time_s, 6
            )
            _apply_concurrency_lane_schedule(
                entries,
                base_start_time=base_start_time,
                max_concurrent_orders=max_conc,
                stagger_gap_s=gap,
            )
            event_extra: dict[str, Any] = {
                "mode": "exact",
                "max_concurrent_orders": max_conc,
                "stagger_gap_s": gap,
            }
        else:
            event_extra = {"mode": "exact"}

        generated = [(order, lines) for order, lines, _ in entries]
        return self._persist_generated_orders(
            uow=uow,
            state=state,
            generated=generated,
            advance_rng=False,
            event_extra=event_extra,
        )

    def generate_wave(
        self,
        uow: UnitOfWork,
        state_id: UUID,
        config: WarehouseConfig,
        batch_size: Optional[int] = None,
    ) -> tuple[list[PickingOrder], bool]:
        """Dispatches one automatic PIO generation wave and returns (orders, should_continue)."""
        state = uow.states.get_by_id(state_id)
        if state is None:
            raise ValueError(f"SimulationState with id '{state_id}' not found.")

        pio_cfg = config.pio_generator

        if pio_cfg.auto_mode == "statistical":
            orders = self.generate_and_persist(uow, state_id, config, batch_size=batch_size)
            return orders, True

        if pio_cfg.auto_mode == "exact_repeat":
            if not pio_cfg.exact_orders:
                return [], True
            context = self.build_context(uow.session, state, config)
            exact_strategy = ExactOrderStrategy(pio_cfg, self.rng)
            generated = exact_strategy.generate_from_specs(context, pio_cfg.exact_orders)
            orders = self._persist_generated_orders(
                uow=uow,
                state=state,
                generated=generated,
                advance_rng=False,
                event_extra={"mode": "exact_repeat"},
            )
            return orders, True

        if pio_cfg.auto_mode == "exact_queue":
            cursor = state.exact_wave_cursor
            queue = pio_cfg.exact_wave_queue
            if cursor < len(queue):
                context = self.build_context(uow.session, state, config)
                exact_strategy = ExactOrderStrategy(pio_cfg, self.rng)
                generated = exact_strategy.generate_from_specs(context, queue[cursor])
                orders = self._persist_generated_orders(
                    uow=uow,
                    state=state,
                    generated=generated,
                    advance_rng=False,
                    event_extra={"mode": "exact_queue", "wave_index": cursor},
                )
                state.exact_wave_cursor = cursor + 1
                uow.states.save(state)
                uow.session.flush()
                should_continue = not (
                    state.exact_wave_cursor >= len(queue)
                    and pio_cfg.queue_exhausted_behavior == "stop"
                )
                return orders, should_continue

            if pio_cfg.queue_exhausted_behavior == "fallback_statistical":
                if isinstance(self.strategy, ExactOrderStrategy):
                    fallback_cfg = pio_cfg.model_copy(
                        update={"strategy_name": "statistical_multi_sku"}
                    )
                    fallback_gen = PickingOrderGenerator(fallback_cfg, self.rng)
                    fallback_gen._catalog_cache = self._catalog_cache
                    fallback_gen._validated_cubature_keys = self._validated_cubature_keys
                    orders = fallback_gen.generate_and_persist(
                        uow, state_id, config, batch_size=batch_size
                    )
                else:
                    orders = self.generate_and_persist(
                        uow, state_id, config, batch_size=batch_size
                    )
                return orders, True

            return [], False

        raise ValueError(f"Unsupported pio_generator.auto_mode '{pio_cfg.auto_mode}'.")
