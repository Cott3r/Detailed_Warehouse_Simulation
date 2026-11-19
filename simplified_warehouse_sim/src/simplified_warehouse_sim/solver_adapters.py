"""Pluggable solver adapter contract, diagnostic exceptions, and core adapters."""

from __future__ import annotations

import copy
import json
import math
import os
import subprocess
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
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
    "CLISolverAdapter",
    "StaticScheduleSolverAdapter",
    "CallableSolverAdapter",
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


def _validate_bool(value: Any, name: str) -> bool:
    """Ensure a configuration flag is strictly a ``bool``."""
    if not isinstance(value, bool):
        raise ValueError(f"{name} must be a bool, got {type(value).__name__}")
    return value


def _validate_timeout_value(value: Any, name: str, *, allow_zero: bool) -> float:
    """Validate a finite non-boolean numeric timeout or grace buffer."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number, got {value!r}")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{name} must be finite, got {value!r}")
    if allow_zero:
        if result < 0.0:
            raise ValueError(f"{name} must be >= 0.0, got {value!r}")
    elif result <= 0.0:
        raise ValueError(f"{name} must be > 0.0, got {value!r}")
    return result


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
            raise ValueError(
                "accepted_statuses must not contain empty/whitespace status strings"
            )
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
    _validate_bool(auto_enrich_outbound, "auto_enrich_outbound")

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


def _coerce_command(command: Sequence[str | os.PathLike[str]]) -> tuple[str, ...]:
    """Validate and normalize a non-empty subprocess command sequence."""
    if isinstance(command, (str, bytes)) or not isinstance(command, Sequence):
        raise ValueError(
            "command must be a non-empty sequence of command arguments, not str/bytes"
        )
    if not command:
        raise ValueError("command must not be empty")
    normalized: list[str] = []
    for idx, part in enumerate(command):
        if isinstance(part, bytes) or not isinstance(part, (str, os.PathLike)):
            raise ValueError(
                f"command[{idx}] must be a str or os.PathLike, got {type(part).__name__}"
            )
        arg = os.fspath(part)
        if not isinstance(arg, str) or not arg or not arg.strip():
            raise ValueError(
                f"command[{idx}] must be a non-empty argument string, got {arg!r}"
            )
        normalized.append(arg)
    return tuple(normalized)


def _coerce_schedule_path(raw_path: str | os.PathLike[str]) -> Path:
    """Convert a string or PathLike schedule path into a validated ``Path``."""
    if isinstance(raw_path, bytes) or not isinstance(raw_path, (str, os.PathLike)):
        raise ValueError(
            f"Schedule path must be str or os.PathLike, got {type(raw_path).__name__}"
        )
    fspath = os.fspath(raw_path)
    if not isinstance(fspath, str) or not fspath.strip():
        raise ValueError("Schedule file path must not be empty")
    return Path(fspath)


def _load_schedule_from_path(path: Path) -> dict[str, Any]:
    """Read a JSON object schedule file from disk, wrapping errors in ``SolverExecutionError``."""
    try:
        raw_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SolverExecutionError(
            f"Failed to read static schedule file {str(path)!r}: {exc}",
            details={"schedule_path": str(path)},
        ) from exc

    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise SolverExecutionError(
            f"Invalid JSON in static schedule file {str(path)!r}: {exc}",
            stdout_snippet=_truncate_snippet(raw_text),
            details={"schedule_path": str(path)},
        ) from exc

    if not isinstance(parsed, Mapping):
        raise SolverExecutionError(
            f"Static schedule file {str(path)!r} must contain a JSON object, "
            f"got {type(parsed).__name__}",
            stdout_snippet=_truncate_snippet(raw_text),
            details={
                "schedule_path": str(path),
                "json_root_type": type(parsed).__name__,
            },
        )
    return dict(parsed)


def _normalize_single_schedule_entry(
    entry: OutboundPayload | Mapping[str, Any] | str | os.PathLike[str],
) -> OutboundPayload | dict[str, Any] | Path:
    """Normalize one element of a schedule sequence without mutating caller inputs."""
    if isinstance(entry, OutboundPayload):
        return entry.model_copy(deep=True)
    if isinstance(entry, Mapping):
        return copy.deepcopy(dict(entry))
    if isinstance(entry, (str, os.PathLike)):
        return _coerce_schedule_path(entry)
    raise ValueError(
        "Schedule entry must be OutboundPayload, Mapping, str, or Path; "
        f"got {type(entry).__name__}"
    )


def _expand_top_level_schedule_path(
    path: Path,
) -> list[Any]:
    """Expand a top-level JSON file if its root is a JSON list; defer invalid/missing files to ``solve``."""
    try:
        raw_text = path.read_text(encoding="utf-8")
        parsed = json.loads(raw_text)
    except (OSError, json.JSONDecodeError):
        return [path]

    if isinstance(parsed, list):
        if not parsed:
            raise ValueError(
                f"Static schedule JSON array in {str(path)!r} must not be empty"
            )
        expanded: list[Any] = []
        for item in parsed:
            if isinstance(item, Mapping):
                expanded.append(copy.deepcopy(dict(item)))
            else:
                expanded.append(item)
        return expanded

    return [path]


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


class CLISolverAdapter:
    """Invoke an external Python optimizer CLI over ``stdin``/``stdout`` JSON pipes (ADR-V4-10)."""

    def __init__(
        self,
        command: Sequence[str | os.PathLike[str]],
        *,
        timeout_seconds: float | None = None,
        timeout_grace_seconds: float = DEFAULT_TIMEOUT_GRACE_SECONDS,
        auto_enrich_outbound: bool = True,
        accepted_statuses: Iterable[str] = DEFAULT_ACCEPTED_STATUSES,
        cwd: str | Path | None = None,
        env: Mapping[str, str] | None = None,
    ) -> None:
        self._command = _coerce_command(command)
        self._timeout_seconds = (
            _validate_timeout_value(timeout_seconds, "timeout_seconds", allow_zero=False)
            if timeout_seconds is not None
            else None
        )
        self._timeout_grace_seconds = _validate_timeout_value(
            timeout_grace_seconds, "timeout_grace_seconds", allow_zero=True
        )
        self._auto_enrich_outbound = _validate_bool(
            auto_enrich_outbound, "auto_enrich_outbound"
        )
        if accepted_statuses is None:
            raise ValueError("accepted_statuses must not be None for CLISolverAdapter")
        normalized_statuses = _normalize_accepted_statuses(accepted_statuses)
        assert normalized_statuses is not None
        self._accepted_statuses: frozenset[str] = normalized_statuses

        if cwd is not None:
            if isinstance(cwd, bytes) or not isinstance(cwd, (str, os.PathLike)):
                raise ValueError(f"cwd must be str, Path, or None, got {type(cwd).__name__}")
            cwd_str = os.fspath(cwd)
            if not isinstance(cwd_str, str) or not cwd_str.strip():
                raise ValueError("cwd must not be an empty path")
            self._cwd: Path | None = Path(cwd_str)
        else:
            self._cwd = None

        if env is not None:
            if not isinstance(env, Mapping):
                raise ValueError(f"env must be a Mapping or None, got {type(env).__name__}")
            env_copy: dict[str, str] = {}
            for key, val in env.items():
                if not isinstance(key, str) or not isinstance(val, str):
                    raise ValueError("env keys and values must all be strings")
                env_copy[key] = val
            self._env: dict[str, str] | None = env_copy
        else:
            self._env = None

    @property
    def command(self) -> tuple[str, ...]:
        """Return the normalized CLI command tuple."""
        return self._command

    @property
    def auto_enrich_outbound(self) -> bool:
        """Return whether outbound responses pass through ``enrich_outbound_payload``."""
        return self._auto_enrich_outbound

    @property
    def accepted_statuses(self) -> frozenset[str]:
        """Return the set of accepted solver metadata statuses."""
        return self._accepted_statuses

    def solve(self, inbound: InboundPayload) -> OutboundPayload:
        """Serialize ``inbound`` to ``stdin``, run the CLI subprocess, and validate ``stdout`` JSON."""
        inbound_model = _coerce_inbound(inbound)
        effective_timeout = (
            self._timeout_seconds
            if self._timeout_seconds is not None
            else float(inbound_model.run_metadata.time_limit_seconds)
            + self._timeout_grace_seconds
        )
        inbound_json = inbound_model.model_dump_json()
        merged_env = {**os.environ, **self._env} if self._env is not None else None

        try:
            proc = subprocess.run(
                list(self._command),
                input=inbound_json,
                text=True,
                capture_output=True,
                timeout=effective_timeout,
                cwd=self._cwd,
                env=merged_env,
                check=False,
                shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            stdout_text = _coerce_text(exc.stdout)
            stderr_text = _coerce_text(exc.stderr)
            raise SolverExecutionError(
                f"Solver CLI timed out after {effective_timeout:.3f}s",
                command=self._command,
                timeout_seconds=effective_timeout,
                stdout_snippet=_truncate_snippet(stdout_text),
                stderr=stderr_text,
                details={"timeout_seconds": effective_timeout},
            ) from exc
        except OSError as exc:
            raise SolverExecutionError(
                f"Failed to execute solver CLI command: {exc}",
                command=self._command,
                details={"os_error": str(exc)},
            ) from exc

        stdout_text = _coerce_text(proc.stdout)
        stderr_text = _coerce_text(proc.stderr)
        stdout_snippet = _truncate_snippet(stdout_text)

        if proc.returncode != 0:
            raise SolverExecutionError(
                f"Solver CLI exited with non-zero code {proc.returncode}",
                command=self._command,
                returncode=proc.returncode,
                stdout_snippet=stdout_snippet,
                stderr=stderr_text,
            )

        if not stdout_text.strip():
            raise SolverExecutionError(
                "Solver CLI produced empty stdout",
                command=self._command,
                returncode=proc.returncode,
                stdout_snippet="",
                stderr=stderr_text,
            )

        try:
            raw_data = json.loads(stdout_text)
        except json.JSONDecodeError as exc:
            raise SolverExecutionError(
                f"Solver CLI emitted invalid JSON on stdout: {exc}",
                command=self._command,
                returncode=proc.returncode,
                stdout_snippet=stdout_snippet,
                stderr=stderr_text,
            ) from exc

        if not isinstance(raw_data, Mapping):
            raise SolverExecutionError(
                f"Solver CLI stdout JSON root must be an object, got {type(raw_data).__name__}",
                command=self._command,
                returncode=proc.returncode,
                stdout_snippet=stdout_snippet,
                stderr=stderr_text,
                details={"json_root_type": type(raw_data).__name__},
            )

        return _finalize_outbound(
            raw_data,
            auto_enrich_outbound=self._auto_enrich_outbound,
            accepted_statuses=self._accepted_statuses,
            command=self._command,
            returncode=proc.returncode,
            stdout_snippet=stdout_snippet,
            stderr=stderr_text,
        )


class StaticScheduleSolverAdapter:
    """Replay pre-recorded Section 5.2 outbound schedules (in-memory or JSON files)."""

    def __init__(
        self,
        schedules: (
            OutboundPayload
            | Mapping[str, Any]
            | str
            | Path
            | Sequence[OutboundPayload | Mapping[str, Any] | str | Path]
        ),
        *,
        auto_enrich_outbound: bool = True,
        accepted_statuses: Iterable[str] | None = None,
        repeat_last: bool = False,
        sync_run_id: bool = False,
    ) -> None:
        self._auto_enrich_outbound = _validate_bool(
            auto_enrich_outbound, "auto_enrich_outbound"
        )
        self._accepted_statuses = _normalize_accepted_statuses(accepted_statuses)
        self._repeat_last = _validate_bool(repeat_last, "repeat_last")
        self._sync_run_id = _validate_bool(sync_run_id, "sync_run_id")

        self._schedules: list[Any]
        if isinstance(schedules, OutboundPayload):
            self._schedules = [schedules.model_copy(deep=True)]
        elif isinstance(schedules, Mapping):
            self._schedules = [copy.deepcopy(dict(schedules))]
        elif isinstance(schedules, (str, os.PathLike)):
            path = _coerce_schedule_path(schedules)
            self._schedules = _expand_top_level_schedule_path(path)
        elif isinstance(schedules, Sequence) and not isinstance(schedules, bytes):
            if not schedules:
                raise ValueError("schedules sequence must not be empty")
            self._schedules = [
                _normalize_single_schedule_entry(item) for item in schedules
            ]
        else:
            raise ValueError(
                "schedules must be an OutboundPayload, Mapping, str/Path, or non-empty Sequence; "
                f"got {type(schedules).__name__}"
            )

        self._call_index: int = 0

    @property
    def call_count(self) -> int:
        """Return the number of schedule steps consumed via ``solve()``."""
        return self._call_index

    @property
    def schedule_count(self) -> int:
        """Return the total number of schedules in the static replay sequence."""
        return len(self._schedules)

    def reset(self) -> None:
        """Reset the replay cursor back to the first schedule."""
        self._call_index = 0

    def solve(self, inbound: InboundPayload) -> OutboundPayload:
        """Return the next static outbound schedule, optionally syncing ``run_id``."""
        inbound_model = _coerce_inbound(inbound)

        if self._call_index >= len(self._schedules):
            if self._repeat_last:
                entry = self._schedules[-1]
            else:
                raise SolverExecutionError(
                    f"Static schedule sequence exhausted after {self._call_index} call(s)",
                    details={
                        "call_count": self._call_index,
                        "schedule_count": len(self._schedules),
                    },
                )
        else:
            entry = self._schedules[self._call_index]

        if isinstance(entry, Path):
            raw_entry: Any = _load_schedule_from_path(entry)
        elif isinstance(entry, OutboundPayload):
            raw_entry = entry.model_copy(deep=True)
        elif isinstance(entry, dict):
            raw_entry = copy.deepcopy(entry)
        else:
            raw_entry = entry

        self._call_index += 1

        if self._sync_run_id:
            target_run_id = inbound_model.run_metadata.run_id
            if isinstance(raw_entry, OutboundPayload):
                raw_entry = raw_entry.model_copy(
                    update={
                        "run_metadata": raw_entry.run_metadata.model_copy(
                            update={"run_id": target_run_id}
                        )
                    }
                )
            elif isinstance(raw_entry, Mapping) and isinstance(
                raw_entry.get("run_metadata"), Mapping
            ):
                run_meta = dict(raw_entry["run_metadata"])
                run_meta["run_id"] = target_run_id
                raw_entry["run_metadata"] = run_meta

        return _finalize_outbound(
            raw_entry,
            auto_enrich_outbound=self._auto_enrich_outbound,
            accepted_statuses=self._accepted_statuses,
        )


class CallableSolverAdapter:
    """Adapt an in-process Python callable ``(InboundPayload) -> Outbound`` to ``SolverAdapter``."""

    def __init__(
        self,
        solver_fn: Callable[[InboundPayload], OutboundPayload | Mapping[str, Any]],
        *,
        auto_enrich_outbound: bool = True,
        accepted_statuses: Iterable[str] | None = None,
    ) -> None:
        if not callable(solver_fn):
            raise TypeError(
                f"solver_fn must be callable, got {type(solver_fn).__name__}"
            )
        self._solver_fn = solver_fn
        self._auto_enrich_outbound = _validate_bool(
            auto_enrich_outbound, "auto_enrich_outbound"
        )
        self._accepted_statuses = _normalize_accepted_statuses(accepted_statuses)

    def solve(self, inbound: InboundPayload) -> OutboundPayload:
        """Invoke ``solver_fn`` with ``InboundPayload`` and normalize/validate its output."""
        inbound_model = _coerce_inbound(inbound)
        try:
            raw_outbound = self._solver_fn(inbound_model)
        except SolverExecutionError:
            raise
        except Exception as exc:
            raise SolverExecutionError(
                f"Callable solver raised {type(exc).__name__}: {exc}",
                details={"exception_type": type(exc).__name__},
            ) from exc

        return _finalize_outbound(
            raw_outbound,
            auto_enrich_outbound=self._auto_enrich_outbound,
            accepted_statuses=self._accepted_statuses,
        )
