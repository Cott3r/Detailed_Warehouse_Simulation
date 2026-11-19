"""Pluggable solver adapter contract, diagnostic exceptions, and payload normalization."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any, Protocol, runtime_checkable

from pydantic import ValidationError

from simplified_warehouse_sim.preprocessing import enrich_outbound_payload
from simplified_warehouse_sim.schemas import InboundPayload, OutboundPayload
from simplified_warehouse_sim.validation import PreFlightValidationResult

DEFAULT_TIMEOUT_GRACE_SECONDS: float = 5.0
DEFAULT_ACCEPTED_STATUSES: frozenset[str] = frozenset({"OPTIMAL", "FEASIBLE"})
_MAX_SNIPPET_CHARS: int = 500

__all__ = [
    "DEFAULT_TIMEOUT_GRACE_SECONDS",
    "DEFAULT_ACCEPTED_STATUSES",
    "PreFlightValidationError",
    "SolverExecutionError",
    "SolverAdapter",
]


def _coerce_text(value: str | bytes | None) -> str:
    """Decode ``bytes``/``str``/``None`` safely into text for diagnostic snippets."""
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _truncate_snippet(text: str, limit: int = _MAX_SNIPPET_CHARS) -> str:
    """Bound text length for exception snippets while keeping short strings intact."""
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    suffix = "..."
    if limit <= len(suffix):
        return text[:limit]
    return f"{text[: limit - len(suffix)]}{suffix}"


def _coerce_inbound(inbound: InboundPayload | Mapping[str, Any]) -> InboundPayload:
    """Validate raw mapping via ``InboundPayload`` or return an existing instance."""
    if isinstance(inbound, InboundPayload):
        return inbound
    if isinstance(inbound, Mapping) and not isinstance(inbound, dict):
        return InboundPayload.model_validate(dict(inbound))
    return InboundPayload.model_validate(inbound)


def _normalize_accepted_statuses(
    accepted_statuses: Iterable[str] | None,
) -> frozenset[str] | None:
    """Normalize accepted solver status strings or reject empty/invalid specifications."""
    if accepted_statuses is None:
        return None
    if isinstance(accepted_statuses, (str, bytes)):
        raise ValueError(
            "accepted_statuses must be a non-empty iterable of status strings, not str/bytes"
        )
    normalized: set[str] = set()
    for raw_status in accepted_statuses:
        if not isinstance(raw_status, str):
            raise ValueError(
                f"accepted_statuses items must be strings, got {type(raw_status).__name__}"
            )
        cleaned = raw_status.strip().upper()
        if not cleaned:
            raise ValueError("accepted_statuses must not contain empty/whitespace status strings")
        normalized.add(cleaned)
    if not normalized:
        raise ValueError("accepted_statuses must not be empty when provided")
    return frozenset(normalized)


def _finalize_outbound(
    raw_outbound: OutboundPayload | Mapping[str, Any],
    *,
    auto_enrich_outbound: bool,
    accepted_statuses: frozenset[str] | None = None,
    command: Sequence[str] | None = None,
    returncode: int | None = None,
    stdout_snippet: str | None = None,
    stderr: str | None = None,
) -> OutboundPayload:
    """Normalize, validate, and status-check an outbound payload (ADR-V4-11)."""
    if not isinstance(auto_enrich_outbound, bool):
        raise ValueError(
            f"auto_enrich_outbound must be a bool, got {type(auto_enrich_outbound).__name__}"
        )

    try:
        if auto_enrich_outbound:
            outbound = enrich_outbound_payload(raw_outbound)
        elif isinstance(raw_outbound, OutboundPayload):
            outbound = raw_outbound.model_copy(deep=True)
        else:
            payload_input = (
                dict(raw_outbound)
                if isinstance(raw_outbound, Mapping) and not isinstance(raw_outbound, dict)
                else raw_outbound
            )
            outbound = OutboundPayload.model_validate(payload_input)
    except (ValidationError, ValueError, TypeError) as exc:
        mode = "auto-enriched" if auto_enrich_outbound else "strict raw"
        raise SolverExecutionError(
            f"Outbound payload validation failed ({mode} mode): {exc}",
            command=command,
            returncode=returncode,
            stdout_snippet=stdout_snippet,
            stderr=stderr,
            details={"auto_enrich_outbound": auto_enrich_outbound},
        ) from exc

    if accepted_statuses is not None:
        normalized_status = outbound.run_metadata.status.strip().upper()
        if normalized_status not in accepted_statuses:
            raise SolverExecutionError(
                f"Solver returned unaccepted status {outbound.run_metadata.status!r} "
                f"(accepted: {sorted(accepted_statuses)})",
                command=command,
                returncode=returncode,
                stdout_snippet=stdout_snippet,
                stderr=stderr,
                solver_status=outbound.run_metadata.status,
                details={"accepted_statuses": sorted(accepted_statuses)},
            )

    return outbound


class PreFlightValidationError(ValueError):
    """Raised when an ``InboundPayload`` fails Section 4 pre-flight validation."""

    def __init__(
        self,
        preflight_result: PreFlightValidationResult,
        step_index: int | None = None,
        run_id: str | None = None,
    ) -> None:
        self.preflight_result: PreFlightValidationResult = preflight_result
        self.step_index: int | None = step_index
        self.run_id: str | None = run_id

        context_parts: list[str] = []
        if step_index is not None:
            context_parts.append(f"step_index={step_index}")
        if run_id is not None:
            context_parts.append(f"run_id={run_id!r}")
        context_suffix = f" ({', '.join(context_parts)})" if context_parts else ""

        codes = [code.value for code in preflight_result.error_codes]
        code_summary = ", ".join(codes) if codes else "UNKNOWN"
        preview_messages = [v.message for v in preflight_result.errors[:3]]
        preview = "; ".join(preview_messages) if preview_messages else "no violation details"
        if len(preflight_result.errors) > 3:
            preview = f"{preview} (+{len(preflight_result.errors) - 3} more)"

        super().__init__(
            f"Inbound pre-flight validation failed{context_suffix} [{code_summary}]: {preview}"
        )


class SolverExecutionError(RuntimeError):
    """Raised when solver execution, JSON parsing, schema validation, or status fails."""

    def __init__(
        self,
        message: str,
        *,
        command: Sequence[str] | None = None,
        returncode: int | None = None,
        stdout_snippet: str | None = None,
        stderr: str | None = None,
        timeout_seconds: float | None = None,
        solver_status: str | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        self.command: tuple[str, ...] | None = (
            tuple(command) if command is not None else None
        )
        self.returncode: int | None = returncode
        self.stdout_snippet: str | None = stdout_snippet
        self.stderr: str | None = stderr
        self.timeout_seconds: float | None = timeout_seconds
        self.solver_status: str | None = solver_status
        self.details: dict[str, Any] = dict(details) if details is not None else {}

        diag_parts: list[str] = []
        if self.command is not None:
            diag_parts.append(f"command={list(self.command)!r}")
        if self.returncode is not None:
            diag_parts.append(f"returncode={self.returncode}")
        if self.timeout_seconds is not None:
            diag_parts.append(f"timeout_seconds={self.timeout_seconds}")
        if self.solver_status is not None:
            diag_parts.append(f"solver_status={self.solver_status!r}")
        if self.stderr is not None and self.stderr.strip():
            diag_parts.append(f"stderr={_truncate_snippet(self.stderr.strip())!r}")
        if self.stdout_snippet is not None and self.stdout_snippet.strip():
            diag_parts.append(
                f"stdout_snippet={_truncate_snippet(self.stdout_snippet.strip())!r}"
            )

        full_message = f"{message} ({', '.join(diag_parts)})" if diag_parts else message
        super().__init__(full_message)


@runtime_checkable
class SolverAdapter(Protocol):
    """Contract for pluggable warehouse optimization solver adapters."""

    def solve(self, inbound: InboundPayload) -> OutboundPayload:
        """Solve the given Section 5.1 ``InboundPayload`` and return a Section 5.2 ``OutboundPayload``."""
        ...
