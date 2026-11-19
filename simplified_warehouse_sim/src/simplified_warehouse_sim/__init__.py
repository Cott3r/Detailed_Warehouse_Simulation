"""Simplified discrete-bucket warehouse simulator package."""

from __future__ import annotations

from simplified_warehouse_sim.baseline_solver import DeterministicBaselineSolverAdapter
from simplified_warehouse_sim.orchestrator import (
    RollingHorizonOrchestrator,
    RollingHorizonRunResult,
    SingleShotRunResult,
    StepPayloadPair,
)
from simplified_warehouse_sim.preprocessing import (
    enrich_inbound_payload,
    enrich_outbound_payload,
    precompute_item_demand_and_net_stock,
)
from simplified_warehouse_sim.schedule_verifier import (
    CONSTRAINT_FLOAT_TOL,
    DEFAULT_OBJECTIVE_TOL,
    ObjectiveBreakdown,
    OutboundErrorCode,
    OutboundVerificationResult,
    OutboundVerificationViolation,
    evaluate_objective_j,
    verify_outbound_schedule,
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
from simplified_warehouse_sim.simulator import (
    CumulativeSimulationKPIs,
    DiscreteWarehouseSimulator,
    ExecutedBucketRecord,
    ExecutedItemBucketState,
    RollingStepResult,
    ScheduleVerificationError,
    SimulatorState,
    SingleShotResult,
)
from simplified_warehouse_sim.solver_adapters import (
    DEFAULT_ACCEPTED_STATUSES,
    DEFAULT_TIMEOUT_GRACE_SECONDS,
    CallableSolverAdapter,
    CLISolverAdapter,
    PreFlightValidationError,
    SolverAdapter,
    SolverExecutionError,
    StaticScheduleSolverAdapter,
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
    # Outbound Schedule Verification & Objective J (Section 3 & ADR-V4-07/08)
    "CONSTRAINT_FLOAT_TOL",
    "DEFAULT_OBJECTIVE_TOL",
    "OutboundErrorCode",
    "OutboundVerificationViolation",
    "ObjectiveBreakdown",
    "OutboundVerificationResult",
    "evaluate_objective_j",
    "verify_outbound_schedule",
    # Discrete Time-Bucket Simulation Engine (ADR-V4-09)
    "ScheduleVerificationError",
    "ExecutedItemBucketState",
    "ExecutedBucketRecord",
    "CumulativeSimulationKPIs",
    "SimulatorState",
    "SingleShotResult",
    "RollingStepResult",
    "DiscreteWarehouseSimulator",
    # External Solver Adapters & Baseline Solver (ADR-V4-10/11/12)
    "DEFAULT_TIMEOUT_GRACE_SECONDS",
    "DEFAULT_ACCEPTED_STATUSES",
    "PreFlightValidationError",
    "SolverExecutionError",
    "SolverAdapter",
    "CLISolverAdapter",
    "StaticScheduleSolverAdapter",
    "CallableSolverAdapter",
    "DeterministicBaselineSolverAdapter",
    # Rolling-Horizon Orchestrator
    "StepPayloadPair",
    "SingleShotRunResult",
    "RollingHorizonRunResult",
    "RollingHorizonOrchestrator",
]
