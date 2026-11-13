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
from uuid import UUID

import numpy as np

from warehouse_sim.src.config_schema import PIOGeneratorConfig
from warehouse_sim.src.models import (
    IncompatibleCubatureError,
    Item,
    LoadingAid,
    LoadingUnitCubature,
    PackagingVersion,
    PickingOrder,
    PickingOrderLine,
    UnknownPIOStrategyError,
)

__all__ = [
    "PIOGenerationContext",
    "BasePIOGenerationStrategy",
    "sample_distribution",
    "UnknownPIOStrategyError",
    "IncompatibleCubatureError",
]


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
    ) -> list[tuple[PickingOrder, list[PickingOrderLine]]]:
        """Generate one wave/batch of PickingOrders and their PickingOrderLines."""

    def export_rng_state(self) -> str:
        """Serializes the exact PCG64 bit-generator internal state to JSON for deterministic checkpointing."""
        return json.dumps(self.rng.bit_generator.state)

    def restore_rng_state(self, rng_state_json: str) -> None:
        """Restores the exact PCG64 bit-generator internal state during checkpoint rewind or genesis reset."""
        self.rng.bit_generator.state = json.loads(rng_state_json)
