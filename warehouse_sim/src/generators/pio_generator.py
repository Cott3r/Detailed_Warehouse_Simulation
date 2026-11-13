"""Pluggable Picking Order (PIO) Generator subsystem.

Provides strategy pattern implementations for generating realistic single- and
multi-SKU picking orders with deterministic PCG64 PRNG state management, cubature
validation, and pack-pattern sequencing.
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable, ClassVar, Optional, TypeVar
from uuid import UUID, uuid5

import numpy as np

from warehouse_sim.src.config_schema import PIOGeneratorConfig
from warehouse_sim.src.models import (
    IncompatibleCubatureError,
    Item,
    LoadingAid,
    LoadingUnitCubature,
    OrderStatus,
    PackagingVersion,
    PickingOrder,
    PickingOrderLine,
    UnknownPIOStrategyError,
)

__all__ = [
    "PIOGenerationContext",
    "BasePIOGenerationStrategy",
    "PIOStrategyRegistry",
    "StatisticalMultiSKUStrategy",
    "sample_distribution",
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


@PIOStrategyRegistry.register("statistical_multi_sku")
class StatisticalMultiSKUStrategy(BasePIOGenerationStrategy):
    """Default statistical multi-SKU PIO generation strategy.

    Samples SKU counts and case quantities using configured probability distributions,
    canonically sorts catalog inputs for DB query order invariance, enforces single-case
    cubature limits, and orders lines using pack-pattern density/weight heuristics.
    """

    def _validate_cubature(self, context: PIOGenerationContext) -> None:
        """Ensures that no single case exceeds the target cubature's volume or weight capacity."""
        max_vol = context.target_cubature.max_load_volume_m3 + 1e-6
        max_wt = context.target_cubature.max_weight_kg + 1e-6

        for item in context.available_items:
            if item.weight_kg_per_case > max_wt:
                raise IncompatibleCubatureError(
                    f"Item '{item.item_number}' case weight ({item.weight_kg_per_case:.3f} kg) "
                    f"exceeds target cubature '{context.target_cubature.name}' max_weight_kg "
                    f"({context.target_cubature.max_weight_kg:.3f} kg)"
                )
            pkvs = context.pkvs_by_item_id.get(item.id, [])
            for pkv in pkvs:
                if pkv.case_volume_m3 > max_vol:
                    raise IncompatibleCubatureError(
                        f"Item '{item.item_number}' PKV '{pkv.version_code}' case volume "
                        f"({pkv.case_volume_m3:.6f} m3) exceeds target cubature "
                        f"'{context.target_cubature.name}' max_load_volume_m3 "
                        f"({context.target_cubature.max_load_volume_m3:.6f} m3)"
                    )

    def generate_orders(
        self,
        context: PIOGenerationContext,
        batch_size: Optional[int] = None,
        order_offset: int = 0,
    ) -> list[tuple[PickingOrder, list[PickingOrderLine]]]:
        self._validate_cubature(context)

        # Canonical sorting: items by item_number ASC, PKVs by version_code ASC
        sorted_items = sorted(context.available_items, key=lambda it: it.item_number)
        if not sorted_items:
            return []

        sorted_pkvs_by_item_id = {
            item.id: sorted(context.pkvs_by_item_id.get(item.id, []), key=lambda p: p.version_code)
            for item in sorted_items
        }

        # Wave sizing: if batch_size not provided, calculate from simultaneous_items_picked
        if batch_size is None:
            effective_batch_size = max(
                1,
                int(round(self.config.simultaneous_items_picked / self.config.avg_items_needed_per_order)),
            )
        else:
            effective_batch_size = max(1, int(batch_size))

        results: list[tuple[PickingOrder, list[PickingOrderLine]]] = []

        for idx in range(1, effective_batch_size + 1):
            order_idx = order_offset + idx
            order_id = uuid5(context.state_id, f"PIO:{order_idx}")

            # Sample distinct SKU count K
            sku_count = sample_distribution(
                self.rng,
                self.config.sku_count_distribution,
                self.config.avg_items_needed_per_order,
                min_val=1,
                max_val=len(sorted_items),
            )

            # Select K distinct items canonically
            chosen_indices = self.rng.choice(len(sorted_items), size=sku_count, replace=False)
            chosen_items = [sorted_items[i] for i in chosen_indices]

            line_candidates: list[tuple[Item, PackagingVersion, int]] = []
            for item in chosen_items:
                pkvs = sorted_pkvs_by_item_id.get(item.id, [])
                resolved_pkv: Optional[PackagingVersion] = None
                if item.default_pkv_id is not None:
                    for pkv in pkvs:
                        if pkv.id == item.default_pkv_id:
                            resolved_pkv = pkv
                            break
                if resolved_pkv is None and pkvs:
                    resolved_pkv = pkvs[0]

                if resolved_pkv is None:
                    raise ValueError(f"Item '{item.item_number}' has no packaging version.")

                cases_required = sample_distribution(
                    self.rng,
                    self.config.cases_per_item_distribution,
                    self.config.avg_cases_per_item,
                    min_val=1,
                )
                line_candidates.append((item, resolved_pkv, cases_required))

            # Pack-pattern sorting:
            # (-round(density, 6), -round(layer_weight, 6), -round(pkv.case_volume_m3, 6), item.item_number)
            def _pack_pattern_key(cand: tuple[Item, PackagingVersion, int]):
                cand_item, cand_pkv, _ = cand
                density = cand_item.weight_kg_per_case / max(1e-9, cand_pkv.case_volume_m3)
                layer_weight = cand_pkv.cases_per_layer * cand_item.weight_kg_per_case
                return (
                    -round(density, 6),
                    -round(layer_weight, 6),
                    -round(cand_pkv.case_volume_m3, 6),
                    cand_item.item_number,
                )

            sorted_lines = sorted(line_candidates, key=_pack_pattern_key)

            # Construct PickingOrderLine objects
            order_lines: list[PickingOrderLine] = []
            for seq_idx, (cand_item, cand_pkv, cases) in enumerate(sorted_lines):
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
            planned_start = round(context.current_sim_time + self.config.planned_start_lead_time_s, 6)
            est_duration = round(
                total_cases * context.fastest_picking_case_time_s
                + context.picking_reserve_to_station_transit_s,
                6,
            )
            planned_finish = round(planned_start + est_duration, 6)
            latest_finish = round(planned_finish + self.config.staging_slack_time_s, 6)

            order = PickingOrder(
                id=order_id,
                state_id=context.state_id,
                pio_number=f"PIO-{order_idx:06d}",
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
            results.append((order, order_lines))

        return results
