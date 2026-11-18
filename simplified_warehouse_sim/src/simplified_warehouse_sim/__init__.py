"""Simplified discrete-bucket warehouse simulator package."""

from __future__ import annotations

from simplified_warehouse_sim.preprocessing import (
    enrich_inbound_payload,
    enrich_outbound_payload,
    precompute_item_demand_and_net_stock,
)
from simplified_warehouse_sim.schemas import (
    HorizonConfig,
    InboundItemData,
    InboundPayload,
    InboundRunMetadata,
    OutboundItemSchedule,
    OutboundPayload,
    OutboundRunMetadata,
    ReserveUtilization,
    SolverPolicyConfig,
    StationSchedule,
    WarehouseConfig,
)
from simplified_warehouse_sim.validation import (
    PartialPalletFixingRule,
    PreFlightErrorCode,
    PreFlightValidationResult,
    PreFlightViolation,
    enrich_and_validate_inbound,
    validate_inbound_preflight,
)

__all__ = [
    # Schemas (Inbound & Outbound)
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
    # Preprocessing & Enrichment (Section 2.5 & ADR-V4-04)
    "precompute_item_demand_and_net_stock",
    "enrich_inbound_payload",
    "enrich_outbound_payload",
    # Pre-Flight Validation (Section 4 & ADR-V4-05)
    "PreFlightErrorCode",
    "PreFlightViolation",
    "PartialPalletFixingRule",
    "PreFlightValidationResult",
    "validate_inbound_preflight",
    "enrich_and_validate_inbound",
]
