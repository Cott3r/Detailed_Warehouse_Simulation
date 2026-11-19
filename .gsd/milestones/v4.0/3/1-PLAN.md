---
phase: 3
plan: 1
wave: 1
depends_on: []
files_modified:
  - simplified_warehouse_sim/src/simplified_warehouse_sim/solver_adapters.py
  - simplified_warehouse_sim/tests/test_solver_adapters.py
autonomous: true
gap_closure: false

must_haves:
  truths:
    - "SolverAdapter defines the clean runtime-checkable solve(inbound: InboundPayload) -> OutboundPayload contract alongside structured PreFlightValidationError and SolverExecutionError exceptions"
    - "CLISolverAdapter invokes external Python optimizer commands via subprocess.run using stdin/stdout JSON pipe mode only (ADR-V4-10), deriving timeout from inbound.run_metadata.time_limit_seconds + timeout_grace_seconds (with explicit timeout override)"
    - "CLISolverAdapter raises SolverExecutionError with full diagnostics (command, returncode, stderr, stdout_snippet, timeout_seconds, solver_status) on non-zero exit code, subprocess timeout, OS spawn error, empty/invalid JSON stdout, schema error, or unaccepted solver status (default {'OPTIMAL', 'FEASIBLE'})"
    - "CLISolverAdapter, StaticScheduleSolverAdapter, and CallableSolverAdapter support auto_enrich_outbound=True by default (passing raw JSON dicts through 1-argument enrich_outbound_payload) and strict raw OutboundPayload.model_validate when auto_enrich_outbound=False (ADR-V4-11)"
  artifacts:
    - "simplified_warehouse_sim/src/simplified_warehouse_sim/solver_adapters.py exists"
    - "simplified_warehouse_sim/tests/test_solver_adapters.py exists and passes"
  key_links:
    - "solver_adapters.py consumes InboundPayload and OutboundPayload from schemas.py, enrich_outbound_payload from preprocessing.py, and PreFlightValidationResult from validation.py"
    - "test_solver_adapters.py exercises real subprocess Python CLI scripts over stdin/stdout pipes as well as static replay and callable adapters"
---

# Plan 3.1: Pluggable Solver Adapter Contract, Exceptions & Core Adapters

## Objective
Implement the `SolverAdapter` interface, structured `PreFlightValidationError` / `SolverExecutionError` exception hierarchy, `CLISolverAdapter` (`stdin`/`stdout` JSON pipe mode per ADR-V4-10 and ADR-V4-11), `StaticScheduleSolverAdapter`, and `CallableSolverAdapter` in `solver_adapters.py` (`REQ-V4-06`), verified by unit and subprocess integration tests in `tests/test_solver_adapters.py`.

Purpose: Establish a clean, diagnostic-rich solver boundary so both external Python CLI optimizers and standalone test/replay adapters share the exact Section 5.1/5.2 JSON contract.
Output: `simplified_warehouse_sim/src/simplified_warehouse_sim/solver_adapters.py` and `simplified_warehouse_sim/tests/test_solver_adapters.py`.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/DECISIONS.md
- warehouse_solver_interface_requirements.md
- simplified_warehouse_sim/src/simplified_warehouse_sim/schemas.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/preprocessing.py
- simplified_warehouse_sim/src/simplified_warehouse_sim/validation.py

## Tasks

<task type="auto">
  <name>Define SolverAdapter protocol, structured exceptions, and outbound normalization helpers</name>
  <files>
    simplified_warehouse_sim/src/simplified_warehouse_sim/solver_adapters.py
  </files>
  <action>
    Create `simplified_warehouse_sim/src/simplified_warehouse_sim/solver_adapters.py` with the adapter contract, structured diagnostic exceptions, and shared payload coercion/enrichment helpers.

    Steps:
    1. Define module constants:
       - `DEFAULT_TIMEOUT_GRACE_SECONDS: float = 5.0`
       - `DEFAULT_ACCEPTED_STATUSES: frozenset[str] = frozenset({"OPTIMAL", "FEASIBLE"})`
       - `_MAX_SNIPPET_CHARS: int = 500`
    2. Define `PreFlightValidationError(ValueError)`:
       - Stores `self.preflight_result: PreFlightValidationResult`, `self.step_index: int | None = None`, and `self.run_id: str | None = None`.
       - Formats a clear diagnostic summary listing optional `step_index`/`run_id`, unique `preflight_result.error_codes`, and the first 3 violation messages (with `(+N more)` suffix if additional errors exist).
    3. Define `SolverExecutionError(RuntimeError)`:
       - `__init__(self, message: str, *, command: Sequence[str] | None = None, returncode: int | None = None, stdout_snippet: str | None = None, stderr: str | None = None, timeout_seconds: float | None = None, solver_status: str | None = None, details: Mapping[str, Any] | None = None) -> None`.
       - Stores all structured fields (`self.command: tuple[str, ...] | None`, `self.returncode`, `self.stdout_snippet`, `self.stderr`, `self.timeout_seconds`, `self.solver_status`, `self.details: dict[str, Any]`) and enriches `super().__init__(...)` with available diagnostic context (command, returncode, timeout, solver_status, stderr snippet) so stack traces/logs are immediately actionable.
    4. Define `@runtime_checkable class SolverAdapter(Protocol)`:
       - `def solve(self, inbound: InboundPayload) -> OutboundPayload: ...`
    5. Implement internal validation & normalization helpers:
       - `_coerce_inbound(inbound: InboundPayload | Mapping[str, Any]) -> InboundPayload` using `InboundPayload.model_validate` when `inbound` is a `Mapping`.
       - `_coerce_text(value: str | bytes | None) -> str` safely decoding `bytes` with `utf-8`, `errors="replace"` (handling `TimeoutExpired.stdout`/`stderr` which can be `bytes` or `None`).
       - `_truncate_snippet(text: str, limit: int = _MAX_SNIPPET_CHARS) -> str` for bounded `stdout_snippet` formatting.
       - `_normalize_accepted_statuses(accepted_statuses: Iterable[str] | None) -> frozenset[str] | None` rejecting empty strings or empty collections when provided, normalizing via `.strip().upper()`.
       - `_finalize_outbound(raw_outbound: OutboundPayload | Mapping[str, Any], *, auto_enrich_outbound: bool, accepted_statuses: frozenset[str] | None = None, command: Sequence[str] | None = None, returncode: int | None = None, stdout_snippet: str | None = None, stderr: str | None = None) -> OutboundPayload`:
         - Validate `isinstance(auto_enrich_outbound, bool)`.
         - When `auto_enrich_outbound=True`: call `enrich_outbound_payload(raw_outbound)` (EXACTLY 1 positional argument!) which populates missing derived fields (`total_pallets_retrieved`, `cumulative_cases_cr`, `cumulative_workload_cw`, `net_stock_ns`) and validates via `OutboundPayload`.
         - When `auto_enrich_outbound=False`: require strict ADR-V4-04 completeness directly via `raw_outbound.model_copy(deep=True)` if already `OutboundPayload`, else `OutboundPayload.model_validate(raw_outbound)`.
         - Wrap `ValidationError` or type mismatch into `SolverExecutionError` (chaining `from exc`) with `command`, `returncode`, `stdout_snippet`, and `stderr`.
         - If `accepted_statuses is not None` and `outbound.run_metadata.status.strip().upper() not in accepted_statuses`: raise `SolverExecutionError` with `solver_status=outbound.run_metadata.status` and diagnostics.

    AVOID: Passing `(inbound, raw_dict)` to `enrich_outbound_payload`, because `preprocessing.enrich_outbound_payload(raw_payload)` takes only ONE argument (`raw_payload`).
    AVOID: Silently ignoring `ValidationError` or non-dict payloads when `auto_enrich_outbound=False`.
    USE: Structured attributes on `SolverExecutionError` and `PreFlightValidationError` so callers and tests can inspect `.returncode`, `.stderr`, `.stdout_snippet`, `.timeout_seconds`, `.solver_status`, and `.preflight_result` programmatically.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/python -c "from simplified_warehouse_sim.solver_adapters import SolverAdapter, SolverExecutionError, PreFlightValidationError; print(SolverAdapter.__name__, SolverExecutionError.__name__, PreFlightValidationError.__name__)"
  </verify>
  <done>
    `solver_adapters.py` defines `SolverAdapter`, `PreFlightValidationError`, `SolverExecutionError`, and shared outbound finalization/diagnostic helpers.
  </done>
</task>

<task type="auto">
  <name>Implement CLISolverAdapter (stdin/stdout pipe mode), StaticScheduleSolverAdapter, and CallableSolverAdapter</name>
  <files>
    simplified_warehouse_sim/src/simplified_warehouse_sim/solver_adapters.py
  </files>
  <action>
    Implement the three core adapters inside `simplified_warehouse_sim/src/simplified_warehouse_sim/solver_adapters.py`.

    Steps:
    1. Implement `CLISolverAdapter`:
       - `__init__(self, command: Sequence[str | os.PathLike[str]], *, timeout_seconds: float | None = None, timeout_grace_seconds: float = DEFAULT_TIMEOUT_GRACE_SECONDS, auto_enrich_outbound: bool = True, accepted_statuses: Iterable[str] = DEFAULT_ACCEPTED_STATUSES, cwd: str | Path | None = None, env: Mapping[str, str] | None = None) -> None`:
         - Reject `isinstance(command, (str, bytes))` or empty `command` or empty string arguments (`ValueError`), converting `PathLike` items via `os.fspath` to `tuple[str, ...]`.
         - Validate `timeout_seconds` (if not `None`, finite non-bool `> 0.0`), `timeout_grace_seconds` (finite non-bool `>= 0.0`), `auto_enrich_outbound` (`bool`), and `accepted_statuses` (non-empty).
         - Store optional `cwd` and `env` (`dict(env)` if provided).
       - `solve(self, inbound: InboundPayload) -> OutboundPayload`:
         - Coerce `inbound_model = _coerce_inbound(inbound)`.
         - Derive `effective_timeout = self._timeout_seconds if self._timeout_seconds is not None else float(inbound_model.run_metadata.time_limit_seconds) + self._timeout_grace_seconds`.
         - Serialize `inbound_json = inbound_model.model_dump_json()`.
         - Compute `merged_env = {**os.environ, **self._env}` if `self._env is not None` else `None`.
         - Execute `subprocess.run(list(self._command), input=inbound_json, text=True, capture_output=True, timeout=effective_timeout, cwd=self._cwd, env=merged_env, check=False)` (strictly `shell=False`, `stdin`/`stdout` JSON pipe mode ONLY per ADR-V4-10).
         - On `subprocess.TimeoutExpired as exc`: decode `exc.stdout` / `exc.stderr` cleanly and raise `SolverExecutionError(..., command=self._command, timeout_seconds=effective_timeout, stdout_snippet=_truncate_snippet(stdout), stderr=stderr)`.
         - On `OSError as exc`: raise `SolverExecutionError(..., command=self._command)` chaining `from exc`.
         - On `proc.returncode != 0`: raise `SolverExecutionError(..., command=self._command, returncode=proc.returncode, stdout_snippet=_truncate_snippet(proc.stdout), stderr=proc.stderr)`.
         - On empty `proc.stdout.strip()`: raise `SolverExecutionError(..., command=self._command, returncode=proc.returncode, stdout_snippet="", stderr=proc.stderr)`.
         - Parse `json.loads(proc.stdout)`; on `json.JSONDecodeError` or `not isinstance(raw_data, Mapping)`, raise `SolverExecutionError` with full diagnostics (`command`, `returncode`, `stdout_snippet`, `stderr`).
         - Return `_finalize_outbound(raw_data, auto_enrich_outbound=self._auto_enrich_outbound, accepted_statuses=self._accepted_statuses, command=self._command, returncode=proc.returncode, stdout_snippet=_truncate_snippet(proc.stdout), stderr=proc.stderr)`.
    2. Implement `StaticScheduleSolverAdapter`:
       - `__init__(self, schedules: OutboundPayload | Mapping[str, Any] | str | Path | Sequence[OutboundPayload | Mapping[str, Any] | str | Path], *, auto_enrich_outbound: bool = True, accepted_statuses: Iterable[str] | None = None, repeat_last: bool = False, sync_run_id: bool = False) -> None`:
         - Support:
           (a) a single `OutboundPayload` or `Mapping[str, Any]`
           (b) a single `str | Path` JSON file path (if the JSON file root is a JSON `list`, expand it as a per-step schedule sequence; if a JSON `dict`, treat as a 1-schedule sequence)
           (c) a non-empty `Sequence` (excluding `str`/`bytes`) of `OutboundPayload | Mapping[str, Any] | str | Path` items.
         - Track `_call_index: int = 0` and provide `reset(self) -> None`, `@property def call_count(self) -> int`, `@property def schedule_count(self) -> int`.
         - In `solve(self, inbound: InboundPayload) -> OutboundPayload`:
           - Coerce `inbound_model = _coerce_inbound(inbound)`.
           - If `_call_index >= len(self._schedules)`: if `self._repeat_last` use `-1`, else raise `SolverExecutionError` ("Static schedule sequence exhausted after N call(s)").
           - Load file if entry is a `Path` (raising `SolverExecutionError` on missing file, OS error, invalid JSON, or non-mapping JSON).
           - Increment `_call_index` only after selecting/loading entry (or deterministically per call).
           - Deep-copy and if `self._sync_run_id` is `True`, overwrite `run_metadata.run_id = inbound_model.run_metadata.run_id` (leaving it untouched by default `sync_run_id=False` so verification still catches run_id mismatches!).
           - Finalize via `_finalize_outbound(..., auto_enrich_outbound=self._auto_enrich_outbound, accepted_statuses=self._accepted_statuses)`.
    3. Implement `CallableSolverAdapter`:
       - `__init__(self, solver_fn: Callable[[InboundPayload], OutboundPayload | Mapping[str, Any]], *, auto_enrich_outbound: bool = True, accepted_statuses: Iterable[str] | None = None) -> None`:
         - Validate `callable(solver_fn)` (`TypeError` if not callable).
       - `solve(self, inbound: InboundPayload) -> OutboundPayload`:
         - Coerce `inbound_model = _coerce_inbound(inbound)`.
         - Invoke `raw_outbound = self._solver_fn(inbound_model)` inside `try...except`: re-raise `SolverExecutionError` directly; wrap any other `Exception` into `SolverExecutionError` (`from exc`).
         - Finalize via `_finalize_outbound(raw_outbound, auto_enrich_outbound=self._auto_enrich_outbound, accepted_statuses=self._accepted_statuses)`.

    AVOID: Using temporary files or `shell=True` in `CLISolverAdapter` (violates ADR-V4-10 `stdin`/`stdout` JSON pipe mode).
    AVOID: Mutating caller-supplied `OutboundPayload` or dict fixtures inside `StaticScheduleSolverAdapter`; always deep-copy before optional `sync_run_id` or enrichment.
    USE: `inbound_model.model_dump_json()` to guarantee strict Pydantic-serialized Section 5.1 JSON on `stdin`.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/python -c "from simplified_warehouse_sim.solver_adapters import CLISolverAdapter, StaticScheduleSolverAdapter, CallableSolverAdapter; print(CLISolverAdapter.__name__, StaticScheduleSolverAdapter.__name__, CallableSolverAdapter.__name__)"
  </verify>
  <done>
    `CLISolverAdapter`, `StaticScheduleSolverAdapter`, and `CallableSolverAdapter` are implemented in `solver_adapters.py` with full ADR-V4-10/11 compliance.
  </done>
</task>

<task type="auto">
  <name>Write comprehensive unit and subprocess integration tests for solver adapters</name>
  <files>
    simplified_warehouse_sim/tests/test_solver_adapters.py
  </files>
  <action>
    Create `simplified_warehouse_sim/tests/test_solver_adapters.py` testing every branch, error diagnostic, timeout behavior, auto-enrichment toggle, and replay behavior of `CLISolverAdapter`, `StaticScheduleSolverAdapter`, and `CallableSolverAdapter`.

    Steps:
    1. Build clean Section 5.1/5.2 fixture helpers (`_raw_section_5_1_payload`, `_consistent_raw_section_5_2_payload` without derived fields vs enriched) and verify `isinstance(..., SolverAdapter)` holds for all three adapter classes.
    2. Test `CLISolverAdapter` via real external Python subprocess commands (`[sys.executable, "-c", ...]` or helper scripts written to pytest `tmp_path`):
       - **Happy path (`auto_enrich_outbound=True`)**: subprocess reads `sys.stdin.read()`, parses Inbound JSON, asserts `run_id` and `pio_demand_o` arrived via `stdin`, prints compact Section 5.2 JSON (missing derived fields) to `stdout`; assert returned `OutboundPayload` is enriched (`total_pallets_retrieved`, `cumulative_cases_cr`, `cumulative_workload_cw`, `net_stock_ns` populated) and passes `verify_outbound_schedule`.
       - **Strict raw mode (`auto_enrich_outbound=False`)**: compact Section 5.2 JSON from `stdout` raises `SolverExecutionError` (missing derived fields), while fully enriched Section 5.2 JSON passes.
       - **Timeout derivation**: mock or use a tiny `time_limit_seconds=0.1` + `timeout_grace_seconds=0.1` (`effective_timeout=0.2`) against a subprocess sleeping `2.0s`; assert `SolverExecutionError` is raised with `timeout_seconds == pytest.approx(0.2)` and populated `command`. Also verify explicit `timeout_seconds` overrides `time_limit_seconds + timeout_grace_seconds`.
       - **Failure diagnostics**:
         - Non-zero exit code (`sys.exit(3)`) with `stderr` text -> `SolverExecutionError` has `returncode == 3`, exact `stderr`, `command`, and `stdout_snippet`.
         - Missing executable (`["nonexistent_solver_binary_xyz"]`) -> `SolverExecutionError` with `command`.
         - Empty `stdout`, invalid JSON `stdout`, or JSON array `stdout` -> `SolverExecutionError` with `stdout_snippet`.
         - Unaccepted solver status (e.g., `"INFEASIBLE"`, `"TIME_LIMIT"`, `"ERROR"`) -> `SolverExecutionError` with `solver_status == "INFEASIBLE"`, and custom `accepted_statuses={"OPTIMAL", "FEASIBLE", "SUBOPTIMAL"}` accepts `"SUBOPTIMAL"`.
    3. Test `StaticScheduleSolverAdapter`:
       - Single `OutboundPayload`, raw dict (`auto_enrich_outbound=True` vs `False`), single JSON file path (`tmp_path`), multi-schedule sequence (`[step1_path, step2_dict]`), JSON array file (`[step1, step2]`), exhaustion raising `SolverExecutionError`, `repeat_last=True`, `reset()`, and `sync_run_id=False` vs `True`.
       - Invalid/missing JSON file path raising `SolverExecutionError`.
    4. Test `CallableSolverAdapter`:
       - Wrapping an in-process lambda/function returning compact raw dict (`auto_enrich_outbound=True` vs `False`) or `OutboundPayload`.
       - Non-callable input raising `TypeError`; callable raising `RuntimeError` wrapped cleanly in `SolverExecutionError`; `accepted_statuses` filtering.
    5. Test `PreFlightValidationError` message formatting and `.preflight_result` attribute preservation.

    AVOID: Mocking `subprocess.run` for the primary `CLISolverAdapter` tests—use real `[sys.executable, ...]` child processes so `stdin`/`stdout`/`stderr` piping and timeouts are proven end-to-end.
    USE: `./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_solver_adapters.py -v` to verify.
  </action>
  <verify>
    ./simplified_warehouse_sim/.venv/bin/pytest simplified_warehouse_sim/tests/test_solver_adapters.py -v
  </verify>
  <done>
    All tests in `simplified_warehouse_sim/tests/test_solver_adapters.py` pass under `./simplified_warehouse_sim/.venv/bin/pytest`.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `SolverAdapter`, `PreFlightValidationError`, `SolverExecutionError`, `CLISolverAdapter`, `StaticScheduleSolverAdapter`, and `CallableSolverAdapter` are implemented cleanly in `solver_adapters.py`
- [ ] `CLISolverAdapter` uses `stdin`/`stdout` JSON pipe mode only, computes `time_limit_seconds + timeout_grace_seconds` timeouts, enforces `accepted_statuses` (default `{"OPTIMAL", "FEASIBLE"}`), and populates rich diagnostics on all failure modes
- [ ] `auto_enrich_outbound=True` (via 1-arg `enrich_outbound_payload`) and `auto_enrich_outbound=False` (strict `OutboundPayload.model_validate`) work consistently across adapters
- [ ] `simplified_warehouse_sim/tests/test_solver_adapters.py` passes completely via `./simplified_warehouse_sim/.venv/bin/pytest`

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] `./warehouse_sim` untouched
