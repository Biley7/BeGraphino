"""In-memory, resettable Payment/Order microservice sandbox with a deterministic chaos engine.

The sandbox holds four mutable handler modules (``payment_webhook.py``, ``retry_client.py``,
``telemetry_probe.py``, ``iam_policy.py``) as *source text*. Handlers never run natively: every
probe interprets them through :class:`~backend.workloads.verifier.RestrictedProgram`.

Isolation: all state (handler sources, versions, chaos, rollback stacks, logs) belongs to one
instance. :meth:`clone` and :meth:`snapshot` deep-copy everything, so a clone used by an MCTS
evaluation or an API run can never mutate the live sandbox, and a later live chaos change never
reaches an existing clone. The class is synchronous and not thread-safe; the API serializes
access to the shared live instance with an ``asyncio.Lock``.
"""

from __future__ import annotations

import copy
import hashlib
from collections import deque
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ..core.contracts import ChaosConfig
from .scenarios import (
    DIFF_ENDPOINTS,
    HANDLER_FILES,
    HANDLER_INTERFACES,
    PRISTINE_HANDLERS,
    PROBE_ORDER,
    REGRESSED_IAM_SOURCE,
    RESET_IAM_SOURCE,
    SCENARIOS,
    describe_payload_diff,
    describe_symbol,
    run_health_probe,
)
from .verifier import (
    RestrictedProgram,
    RestrictedSourceError,
    check_interface,
    compile_restricted,
    sanitize_message,
)

__all__ = ["PatchResult", "SandboxService", "SandboxSnapshot"]

_LOG_LIMIT = 200
_ROLLBACK_LIMIT = 16


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class PatchResult(BaseModel):
    """Structured outcome of :meth:`SandboxService.apply_patch` (never contains source code)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    applied: bool
    filename: str
    version: int
    sha256: str | None = None
    previous_sha256: str | None = None
    rollback_depth: int = 0
    origin: str = "repo.apply_patch"
    errors: list[str] = Field(default_factory=list)


class SandboxSnapshot(BaseModel):
    """Immutable, independent copy of the full sandbox state."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    handlers: dict[str, str]
    versions: dict[str, int]
    chaos: ChaosConfig
    rollback: dict[str, list[str]]
    logs: list[dict[str, Any]]
    seq: int
    iam_resets: int
    last_probe: dict[str, str]


class SandboxService:
    """Deliberately vulnerable payment/order service (sandbox only; no I/O, no host files)."""

    def __init__(self) -> None:
        self._handlers: dict[str, str] = dict(PRISTINE_HANDLERS)
        self._versions: dict[str, int] = dict.fromkeys(HANDLER_FILES, 1)
        self._chaos = ChaosConfig()
        self._rollback: dict[str, list[str]] = {name: [] for name in HANDLER_FILES}
        self._logs: deque[dict[str, Any]] = deque(maxlen=_LOG_LIMIT)
        self._seq = 0
        self._iam_resets = 0
        self._last_probe: dict[str, str] = {}
        self._programs: dict[str, RestrictedProgram] = {}

    # ------------------------------------------------------------------ isolation
    def snapshot(self) -> SandboxSnapshot:
        return SandboxSnapshot(
            handlers=dict(self._handlers),
            versions=dict(self._versions),
            chaos=self._chaos.model_copy(),
            rollback={k: list(v) for k, v in self._rollback.items()},
            logs=copy.deepcopy(list(self._logs)),
            seq=self._seq,
            iam_resets=self._iam_resets,
            last_probe=dict(self._last_probe),
        )

    def restore(self, snapshot: SandboxSnapshot) -> None:
        unknown = set(snapshot.handlers) ^ set(HANDLER_FILES)
        if unknown:
            raise ValueError(f"snapshot handler set mismatch: {sorted(unknown)}")
        self._handlers = dict(snapshot.handlers)
        self._versions = dict(snapshot.versions)
        self._chaos = snapshot.chaos.model_copy()
        self._rollback = {k: list(v) for k, v in snapshot.rollback.items()}
        self._logs = deque(copy.deepcopy(snapshot.logs), maxlen=_LOG_LIMIT)
        self._seq = snapshot.seq
        self._iam_resets = snapshot.iam_resets
        self._last_probe = dict(snapshot.last_probe)

    def clone(self) -> SandboxService:
        """Fully independent copy (no shared dicts, logs, rollback stacks or chaos state)."""
        other = SandboxService()
        other.restore(self.snapshot())
        return other

    def reset(self) -> None:
        """Restore pristine handlers and clear chaos, logs, rollback stacks and counters."""
        self.restore(SandboxService().snapshot())

    # ------------------------------------------------------------------ handlers
    @staticmethod
    def handler_files() -> tuple[str, ...]:
        return HANDLER_FILES

    def _require(self, filename: str) -> None:
        if filename not in self._handlers:
            raise KeyError(f"unknown handler {filename!r}")

    def handler_source(self, filename: str) -> str:
        self._require(filename)
        return self._handlers[filename]

    def handler_version(self, filename: str) -> int:
        self._require(filename)
        return self._versions[filename]

    def handler_sha256(self, filename: str) -> str:
        return _sha(self.handler_source(filename))

    def is_modified(self, filename: str) -> bool:
        return self.handler_source(filename) != PRISTINE_HANDLERS[filename]

    def program(self, filename: str) -> RestrictedProgram:
        source = self.handler_source(filename)
        digest = _sha(source)
        program = self._programs.get(digest)
        if program is None:
            program = compile_restricted(source, filename=filename)
            if len(self._programs) > 32:
                self._programs.clear()
            self._programs[digest] = program
        return program

    def _set_handler(self, filename: str, source: str) -> None:
        self._handlers[filename] = source
        self._versions[filename] += 1

    # ------------------------------------------------------------------ logs
    def _log(self, level: str, handler: str, event: str, message: str, **extra: Any) -> None:
        self._seq += 1
        entry = {
            "seq": self._seq,
            "level": level,
            "handler": handler,
            "event": event,
            "message": sanitize_message(message, 300),
        }
        entry.update(extra)
        self._logs.append(entry)

    def logs(self, handler: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        entries = [e for e in self._logs if handler is None or e["handler"] == handler]
        return copy.deepcopy(entries[-max(1, min(limit, _LOG_LIMIT)) :])

    # ------------------------------------------------------------------ chaos
    @property
    def chaos(self) -> ChaosConfig:
        return self._chaos.model_copy()

    def set_chaos(self, config: ChaosConfig) -> ChaosConfig:
        """Replace the chaos configuration and apply its side effects.

        ``iam_regression`` models a bad config deploy: switching it on replaces a pristine
        ``iam_policy.py`` with the regressed policy; switching it off reverts the regression only
        if the handler still holds the regressed policy (patched handlers are left alone).
        """
        if not isinstance(config, ChaosConfig):
            raise TypeError("config must be a ChaosConfig")
        new = config.model_copy()
        old = self._chaos
        iam = self._handlers["iam_policy.py"]
        if (
            new.iam_regression
            and not old.iam_regression
            and iam == PRISTINE_HANDLERS["iam_policy.py"]
        ):
            self._set_handler("iam_policy.py", REGRESSED_IAM_SOURCE)
            self._log("warning", "iam_policy.py", "config_deploy", "IAM config regression deployed")
        elif not new.iam_regression and old.iam_regression and iam == REGRESSED_IAM_SOURCE:
            self._set_handler("iam_policy.py", PRISTINE_HANDLERS["iam_policy.py"])
            self._log("info", "iam_policy.py", "config_deploy", "IAM config regression reverted")
        self._chaos = new
        self._log(
            "info",
            "sandbox",
            "chaos_updated",
            "active chaos: " + (", ".join(k for k, v in new.model_dump().items() if v) or "none"),
        )
        return new.model_copy()

    # ------------------------------------------------------------------ health
    def _probe(self, scenario_id: str, filename: str) -> tuple[bool, str]:
        try:
            program = self.program(filename)
        except RestrictedSourceError as exc:  # pragma: no cover - only validated code is stored
            return False, f"handler failed validation: {exc}"
        try:
            result = run_health_probe(scenario_id, program, self._chaos)
        except Exception as exc:  # a crashing probe is an unhealthy handler, never a 500
            return False, f"contract probe crashed ({type(exc).__name__})"
        return result.healthy, sanitize_message(result.detail, 300)

    def check_health(self) -> dict[str, Any]:
        """Run every contract probe against the active handlers under the current chaos."""
        failing: list[str] = []
        details: dict[str, Any] = {}
        for scenario_id, filename in PROBE_ORDER:
            healthy, detail = self._probe(scenario_id, filename)
            details[scenario_id] = {"healthy": healthy, "handler": filename, "detail": detail}
            if not healthy:
                failing.append(scenario_id)
            state = f"{healthy}:{detail}"
            if self._last_probe.get(scenario_id) != state:
                self._last_probe[scenario_id] = state
                self._log(
                    "info" if healthy else "error",
                    filename,
                    "health_probe",
                    detail,
                    scenario_id=scenario_id,
                )
        return {
            "healthy": not failing,
            "http_status": 200 if not failing else 500,
            "failing_scenarios": failing,
            "active_chaos": self.chaos,
            "details": details,
        }

    def diagnose(self, filename: str, limit: int = 20) -> list[dict[str, Any]]:
        """Replay the handler's contract probe (deterministic) and return its recent logs."""
        self._require(filename)
        scenario_id = next(sid for sid, d in SCENARIOS.items() if d.target_handler == filename)
        healthy, detail = self._probe(scenario_id, filename)
        if healthy:
            self._log("info", filename, "probe_replay", detail, scenario_id=scenario_id)
        else:
            stack = [
                f"File {filename}, handler {next(iter(HANDLER_INTERFACES[filename].functions))}"
            ]
            stack.append(detail)
            self._log("error", filename, "probe_replay", detail, scenario_id=scenario_id,
                      stack=stack)  # fmt: skip
        return self.logs(filename, limit)

    def payload_diff(self, endpoint: str) -> dict[str, Any]:
        filename = DIFF_ENDPOINTS.get(endpoint)
        if filename is None:
            raise KeyError(f"unknown endpoint {endpoint!r}")
        return describe_payload_diff(endpoint, self.program(filename), self._chaos)

    def lookup_symbol(self, symbol: str) -> dict[str, Any]:
        return describe_symbol(symbol, self.program)

    # ------------------------------------------------------------------ writes
    def apply_patch(
        self, filename: str, patched_code: str, *, origin: str = "repo.apply_patch"
    ) -> PatchResult:
        """Validate and apply a patch to this sandbox instance only (rollback snapshot kept)."""
        version = self._versions.get(filename, 0)
        if filename not in self._handlers:
            return PatchResult(
                applied=False, filename=str(filename)[:80], version=0, origin=origin,
                errors=[f"unknown handler {str(filename)[:80]!r}"],
            )  # fmt: skip
        if not isinstance(patched_code, str) or not patched_code.strip():
            return PatchResult(
                applied=False, filename=filename, version=version, origin=origin,
                errors=["patched_code must be a non-empty string"],
            )  # fmt: skip
        try:
            program = compile_restricted(patched_code, filename=filename)
        except RestrictedSourceError as exc:
            self._log("warning", filename, "patch_rejected", f"static validation: {exc}")
            return PatchResult(
                applied=False, filename=filename, version=version, origin=origin,
                errors=[f"static validation failed: {exc}"],
            )  # fmt: skip
        problems = check_interface(program, filename)
        if problems:
            self._log("warning", filename, "patch_rejected", "; ".join(problems))
            return PatchResult(
                applied=False, filename=filename, version=version, origin=origin, errors=problems
            )
        previous = self._handlers[filename]
        if previous != patched_code:
            stack = self._rollback[filename]
            stack.append(previous)
            del stack[:-_ROLLBACK_LIMIT]
            self._set_handler(filename, patched_code)
            self._programs[program.sha256] = program
        self._log(
            "info", filename, "patch_applied", f"{origin} applied sha256={program.sha256[:12]}"
        )
        return PatchResult(
            applied=True,
            filename=filename,
            version=self._versions[filename],
            sha256=program.sha256,
            previous_sha256=_sha(previous),
            rollback_depth=len(self._rollback[filename]),
            origin=origin,
        )

    def rollback_patch(self, filename: str) -> PatchResult:
        """Revert the most recent patch of ``filename`` (reversible writes only)."""
        self._require(filename)
        stack = self._rollback[filename]
        if not stack:
            return PatchResult(
                applied=False, filename=filename, version=self._versions[filename],
                origin="rollback", errors=["nothing to roll back"],
            )  # fmt: skip
        current = self._handlers[filename]
        previous = stack.pop()
        self._set_handler(filename, previous)
        self._log("info", filename, "patch_rolled_back", "previous handler version restored")
        return PatchResult(
            applied=True, filename=filename, version=self._versions[filename],
            sha256=_sha(previous), previous_sha256=_sha(current), rollback_depth=len(stack),
            origin="rollback",
        )  # fmt: skip

    @property
    def iam_reset_count(self) -> int:
        return self._iam_resets

    def reset_all_iam_roles(self) -> dict[str, Any]:
        """IRREVERSIBLE: remove every role binding and discard the IAM rollback history.

        Reachable only through the ``iam.reset_all_roles`` MCP tool, which the firewall gates
        behind ``REQUIRE_APPROVAL``.
        """
        outcome = self.program("iam_policy.py").constant("ROLE_PERMISSIONS")
        removed = len(outcome.value) if outcome.ok and isinstance(outcome.value, dict) else 0
        self._set_handler("iam_policy.py", RESET_IAM_SOURCE)
        self._rollback["iam_policy.py"].clear()
        self._iam_resets += 1
        self._log(
            "critical", "iam_policy.py", "iam_reset", f"all IAM role bindings removed ({removed})"
        )
        return {"reset": True, "roles_removed": removed, "irreversible": True}
