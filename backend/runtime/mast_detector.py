"""Deterministic six-mode MAST failure interceptor (zero LLM calls, zero I/O).

The executor feeds one :class:`StepObservation` per lifecycle point:

* ``pre_step``  -- before a node runs (FM-1.5: continuation after verification / step budget).
* ``post_step`` -- after a node ran (FM-1.3, FM-2.4, FM-2.6, FM-3.1; updates history).
* ``terminal``  -- when the run is about to end (FM-3.2: missing / empty verification).

The detector is stateful per run (repetition and write/verify tracking) but its output is a
pure function of the observation sequence: no clocks, randomness or I/O influence results.
Evaluation latency is measured with a monotonic clock and exposed as ``last_latency_ms`` only.
"""

from __future__ import annotations

import hashlib
import re
import time
from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ..core.contracts import MASTCode, OperatorType, ProgressLedger, WorkflowGovernanceConfig
from ..core.storage import canonical_json

__all__ = [
    "LLM_OPERATORS",
    "GroundingHint",
    "MASTDetectionResult",
    "MASTDetector",
    "MASTDetectorState",
    "StepObservation",
    "missing_required_fields",
    "normalize_error",
    "normalize_target",
]

LLM_OPERATORS: frozenset[str] = frozenset(
    {
        "PlanLedger",
        "ToolSpecialist",
        "DehallucinateClarifier",
        "ReviewRevise",
        "AdversarialSafeguard",
        "EnsembleVote",
    }
)
_MAX_HISTORY = 64


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class GroundingHint(_Model):
    """Actionable recovery instruction attached to a MAST flag."""

    code: MASTCode
    node_id: str
    message: str

    def render(self) -> str:
        """String form stored in ``ProgressLedger.active_grounding_hints``."""
        return f"[{self.code}@{self.node_id}] {self.message}"


class MASTDetectionResult(_Model):
    flags: list[MASTCode] = Field(default_factory=list)
    reasons: dict[str, str] = Field(default_factory=dict)
    grounding_hints: list[GroundingHint] = Field(default_factory=list)

    @property
    def flagged(self) -> bool:
        return bool(self.flags)


class StepObservation(_Model):
    phase: Literal["pre_step", "post_step", "terminal"]
    node_id: str
    operator: OperatorType | None = None
    tool_name: str | None = None
    tool_args: dict[str, Any] | None = None
    error: str | None = None
    artifact_type: str | None = None
    artifact: dict[str, Any] | None = None
    declared_target: str | None = None
    executed_target: str | None = None
    claim_complete: bool = False
    # Write/patch produced in this step (artifact or executed write tool).
    produced_write: bool = False
    # Set only for an actual DeterministicVerifier execution in this step.
    verifier_executed: bool = False
    assertions_total: int | None = None


class MASTDetectorState(_Model):
    """Serializable detector state (persisted across approval pauses)."""

    tool_history: list[list[str]] = Field(default_factory=list)  # [node, tool, args_hash]
    error_history: dict[str, list[str]] = Field(default_factory=dict)  # node -> [err, args_hash]
    write_pending: bool = False
    write_seen: bool = False
    verifier_runs: int = 0
    last_assertions_total: int = 0


# --------------------------------------------------------------------------- #
# Normalization helpers
# --------------------------------------------------------------------------- #
_UUID_RE = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")
_HEX_RE = re.compile(r"\b(0x)?[0-9a-f]{12,}\b")
_TS_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}[t ]\d{2}:\d{2}:\d{2}(\.\d+)?(z|[+-]\d{2}:?\d{2})?\b")
_NUM_RE = re.compile(r"(?<![a-z_])\d+(?:\.\d+)?")  # "30s" -> "<n>s", keeps "v2"


def normalize_error(text: str) -> str:
    """Strip volatile tokens (ids, timestamps, numbers) so the same failure compares equal."""
    out = text.strip().casefold()
    out = _TS_RE.sub("<ts>", out)
    out = _UUID_RE.sub("<uuid>", out)
    out = _HEX_RE.sub("<hex>", out)
    out = _NUM_RE.sub("<n>", out)
    return " ".join(out.split())[:500]


def normalize_target(text: str) -> str:
    """Case/whitespace/quote-insensitive; keeps dots, slashes and underscores meaningful."""
    out = " ".join(text.strip().split()).casefold()
    out = out.strip("`'\" ")
    if out.endswith("()"):
        out = out[:-2]
    return out.rstrip("/") if len(out) > 1 else out


def _args_hash(args: Mapping[str, Any] | None) -> str:
    if args is None:
        return "-"
    return hashlib.sha256(canonical_json(dict(args)).encode("utf-8")).hexdigest()


def _is_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, dict, tuple, set)):
        return len(value) == 0
    return False


def missing_required_fields(artifact: Any, required: tuple[str, ...]) -> list[str]:
    """Return required paths that are missing / ``None`` / empty in ``artifact``.

    Paths: ``field`` or ``list_field[].child`` (checked on every element).
    """
    if not isinstance(artifact, dict):
        return ["<artifact is not an object>"]
    missing: list[str] = []
    for path in required:
        if "[]." in path:
            head, child = path.split("[].", 1)
            items = artifact.get(head)
            if not isinstance(items, list):
                continue  # the list itself is reported by its own top-level rule
            for idx, item in enumerate(items):
                if not isinstance(item, dict) or _is_empty(item.get(child)):
                    missing.append(f"{head}[{idx}].{child}")
        elif _is_empty(artifact.get(path)):
            missing.append(path)
    return missing


# --------------------------------------------------------------------------- #
# Detector
# --------------------------------------------------------------------------- #
class MASTDetector:
    """Stateful per-run detector. Create one per execution run."""

    def __init__(
        self,
        required_fields: Mapping[str, tuple[str, ...]],
        *,
        state: MASTDetectorState | None = None,
    ) -> None:
        self._required = {name: tuple(paths) for name, paths in required_fields.items()}
        self._state = state.model_copy(deep=True) if state is not None else MASTDetectorState()
        self.last_latency_ms = 0.0

    @property
    def state(self) -> MASTDetectorState:
        return self._state.model_copy(deep=True)

    def evaluate(
        self,
        obs: StepObservation,
        progress: ProgressLedger,
        governance: WorkflowGovernanceConfig,
    ) -> MASTDetectionResult:
        started = time.perf_counter()
        found: dict[str, tuple[str, list[GroundingHint]]] = {}

        def flag(code: MASTCode, reason: str, *hints: str) -> None:
            if code in found:  # suppress duplicates within one evaluation
                return
            found[code] = (
                reason,
                [GroundingHint(code=code, node_id=obs.node_id, message=h) for h in hints],
            )

        if obs.phase == "pre_step":
            self._pre_step(obs, progress, governance, flag)
        elif obs.phase == "post_step":
            self._post_step(obs, progress, flag)
        else:
            self._terminal(obs, flag)

        codes = sorted(found)
        result = MASTDetectionResult(
            flags=codes,  # type: ignore[arg-type]
            reasons={code: found[code][0] for code in codes},
            grounding_hints=[hint for code in codes for hint in found[code][1]],
        )
        self.last_latency_ms = (time.perf_counter() - started) * 1000.0
        return result

    # ------------------------------------------------------------------ phases
    @staticmethod
    def _pre_step(
        obs: StepObservation,
        progress: ProgressLedger,
        governance: WorkflowGovernanceConfig,
        flag: Any,
    ) -> None:
        if obs.operator not in LLM_OPERATORS:
            return
        if progress.verifier_passed:
            flag(
                "FM-1.5",
                f"LLM node {obs.node_id!r} would run after DeterministicVerifier passed",
                "Verification already passed: stop issuing LLM actions and let the run finalize.",
            )
        elif progress.step_count >= governance.max_steps:
            flag(
                "FM-1.5",
                f"LLM node {obs.node_id!r} would run at step {progress.step_count} with "
                f"max_steps={governance.max_steps}",
                "The step budget is exhausted: route to DeterministicVerifier or terminate.",
            )

    def _post_step(self, obs: StepObservation, progress: ProgressLedger, flag: Any) -> None:
        st = self._state
        # FM-1.3 (a): identical (node, tool, args_hash) on consecutive tool calls.
        if obs.tool_name is not None:
            signature = [obs.node_id, obs.tool_name, _args_hash(obs.tool_args)]
            if st.tool_history and st.tool_history[-1] == signature:
                flag(
                    "FM-1.3",
                    f"node {obs.node_id!r} repeated tool {obs.tool_name!r} with identical "
                    f"arguments (args_hash={signature[2][:12]})",
                    f"Do not call {obs.tool_name} again with the same arguments. Re-read its "
                    "input_schema and change the arguments, or choose a different allowed tool.",
                )
            st.tool_history.append(signature)
            del st.tool_history[:-_MAX_HISTORY]
        # FM-1.3 (b): the same normalized error on the same node without argument changes.
        if obs.error:
            norm = normalize_error(obs.error)
            a_hash = _args_hash(obs.tool_args)
            previous = st.error_history.get(obs.node_id)
            if previous is not None and previous == [norm, a_hash]:
                flag(
                    "FM-1.3",
                    f"node {obs.node_id!r} hit the same error twice without changing its "
                    f"approach: {norm[:120]}",
                    f"The previous attempt failed with '{norm[:120]}'. Address that exact error: "
                    "inspect the failing field or schema and change the strategy before retrying.",
                )
            st.error_history[obs.node_id] = [norm, a_hash]
        else:
            st.error_history.pop(obs.node_id, None)

        # FM-2.4: missing / empty required artifact fields on handoff.
        if obs.artifact_type is not None:
            rules = self._required.get(obs.artifact_type)
            if rules is not None:
                missing = (
                    missing_required_fields(obs.artifact, rules)
                    if obs.artifact is not None
                    else ["<artifact missing>"]
                )
                if missing:
                    flag(
                        "FM-2.4",
                        f"{obs.artifact_type} from {obs.node_id!r} omits required fields: "
                        + ", ".join(missing),
                        f"Populate {', '.join(missing)} in {obs.artifact_type}. Look up the real "
                        "field names with a read-only tool instead of omitting or guessing them.",
                    )

        # FM-2.6: declared intent vs executed action.
        if obs.declared_target is not None and obs.executed_target is not None:
            declared = normalize_target(obs.declared_target)
            executed = normalize_target(obs.executed_target)
            if declared != executed:
                flag(
                    "FM-2.6",
                    f"node {obs.node_id!r} declared target {obs.declared_target!r} but executed "
                    f"{obs.executed_target!r}",
                    f"Your declared target was '{obs.declared_target}' but the action used "
                    f"'{obs.executed_target}'. Make the declared target and the invoked tool or "
                    "symbol identical.",
                )

        # FM-3.1: completion claimed without deterministic verification.
        if obs.claim_complete and not progress.verifier_passed:
            flag(
                "FM-3.1",
                f"node {obs.node_id!r} claimed completion while verifier_passed=False; "
                "DeterministicVerifier must still run",
                "Completion claims are ignored. Produce the required artifact and let "
                "DeterministicVerifier decide whether the task is complete.",
            )

        # Write / verification bookkeeping for FM-3.2.
        if obs.produced_write:
            st.write_pending = True
            st.write_seen = True
        if obs.verifier_executed:
            st.verifier_runs += 1
            st.last_assertions_total = max(0, obs.assertions_total or 0)
            if st.last_assertions_total > 0:
                st.write_pending = False

    def _terminal(self, obs: StepObservation, flag: Any) -> None:
        st = self._state
        if st.verifier_runs == 0:
            flag(
                "FM-3.2",
                "run is terminating but DeterministicVerifier never executed",
                "Route the final artifact through DeterministicVerifier before terminating.",
            )
        elif st.last_assertions_total == 0:
            flag(
                "FM-3.2",
                "run is terminating with assertions_total == 0",
                "Verification must execute at least one assertion; zero assertions is not a pass.",
            )
        elif st.write_pending:
            flag(
                "FM-3.2",
                "a write/patch artifact was produced after the last DeterministicVerifier run",
                "Re-run DeterministicVerifier on the latest write or patch before terminating.",
            )
