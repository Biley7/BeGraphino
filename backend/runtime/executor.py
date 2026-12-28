"""Dual-ledger governed workflow executor.

Integrates the five runtime subsystems around a validated :class:`WorkflowSpec`:

* **Dual ledgers** -- ``TaskLedger`` (durable understanding) and ``ProgressLedger`` (execution
  progress) are separate; only :class:`PlanLedger` results update the TaskLedger and only a sealed
  :class:`VerifierAttestation` from :class:`DeterministicVerifier` can set ``verifier_passed``.
* **Typed pub-sub pool** -- a node sees only its ``subscribed_artifacts`` (deep copies), its own
  previous-attempt notes, its own grounding hints and a TaskLedger summary; it may publish only
  its declared ``published_artifact``, validated against the artifact schema.
* **Graph routing** -- outcome ``pass``/``fail``/``block`` selects outgoing edges. Policy: edges
  whose condition names the outcome (``on_pass``/``on_fail``/``on_block``) win over ``always``;
  ties resolve by declaration order. ``block`` never follows ``always`` (a blocked step only
  continues through an explicit ``on_block`` edge, otherwise the run ends ``BLOCKED``). Each node
  may execute ``1 + max_retries`` times; ``governance.max_steps`` bounds the whole run.
* **MAST interception** -- every step is evaluated; flags are persisted and published, hints are
  injected, FM-1.5 stops LLM execution, FM-3.1 redirects to verification, FM-1.3 feeds the stall
  counter that triggers the context reset / replan.
* **Completion invariant** -- ``COMPLETED`` only when a trusted attestation passed with
  ``assertions_total > 0``, it is reflected in the ProgressLedger, no write happened after it, and
  the final evidence entry was persisted. Everything else ends ``FAILED`` or ``BLOCKED``.
* **Human approval** -- ``REQUIRE_APPROVAL`` pauses the run (``AWAITING_APPROVAL``) with the full
  resumable state in ``execution_runs.pending_approval_json``; :meth:`resume_after_approval`
  consumes the approval atomically, revalidates it and executes the tool at most once.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import logging
import secrets
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..core.contracts import (
    MASTCode,
    OperatorType,
    PolicyVerdict,
    ProgressLedger,
    RunStatus,
    TaskLedger,
    WorkflowNode,
    WorkflowSpec,
)
from ..core.event_bus import EventBus
from ..core.llm_client import BaseLLMClient
from ..core.storage import Storage, canonical_json
from .artifacts import WRITE_ARTIFACT_TYPES, ArtifactRegistry, default_artifact_registry
from .evidence_tape import EvidenceTape
from .mast_detector import (
    LLM_OPERATORS,
    MASTDetectionResult,
    MASTDetector,
    MASTDetectorState,
    StepObservation,
    missing_required_fields,
)
from .mcp_firewall import PoisoningScanner, SignedMCPFirewall, args_hash
from .operators import (
    DeterministicVerifier,
    Operator,
    OperatorContext,
    OperatorResult,
    ToolCall,
    ToolSpecialist,
    VerificationCallback,
    VerifierAttestation,
    build_operator_registry,
    is_trusted_attestation,
)

__all__ = [
    "EVENT_APPROVAL_REQUIRED",
    "EVENT_MAST_DETECTED",
    "EVENT_POLICY_BLOCKED",
    "EVENT_RUN_COMPLETED",
    "EVENT_STEP_EXECUTED",
    "ApprovalError",
    "GovernedExecutor",
    "PendingApproval",
    "RunOutcome",
    "WorkflowRuntimeError",
]

logger = logging.getLogger(__name__)

EVENT_STEP_EXECUTED = "step_executed"
EVENT_POLICY_BLOCKED = "policy_blocked"
EVENT_MAST_DETECTED = "mast_detected"
EVENT_APPROVAL_REQUIRED = "approval_required"
EVENT_RUN_COMPLETED = "run_completed"
EVENT_RUN_STARTED = "run_started"
EVENT_STALL_RESET = "stall_reset"
EVENT_APPROVAL_RESOLVED = "approval_resolved"

_RUN_NODE = "__run__"
_EXECUTOR = "GovernedExecutor"
_MAX_HINTS = 8
_MAX_SCRATCH = 4
_MAX_SUMMARY_CHARS = 1000
_BLOCKING_VERDICTS: frozenset[str] = frozenset(
    {"BLOCK_RUG_PULL", "BLOCK_POISONING", "BLOCK_SHADOWING", "DENIED_BY_HUMAN"}
)
_FIXED_PUBLICATIONS: dict[str, str] = {
    "PlanLedger": "TaskPlan",
    "DehallucinateClarifier": "ClarificationReport",
    "AdversarialSafeguard": "SafeguardVerdict",
    "DeterministicVerifier": "VerificationReport",
}
_SCANNER = PoisoningScanner()


class WorkflowRuntimeError(ValueError):
    """The WorkflowSpec cannot be executed by this runtime (raised before a run is created)."""


class ApprovalError(RuntimeError):
    """An approval decision was rejected (unknown run, replay, mismatch, tampering)."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _RuntimeSnapshot(_Model):
    attempts: dict[str, int]
    scratch: dict[str, list[str]]
    policy_blocks: list[PolicyVerdict]
    safeguard_passed: bool
    detector: MASTDetectorState
    transitions: list[dict[str, str]]
    last_outcome: str | None
    force_verify: bool
    latency_ms: float
    tokens: int
    cost_usd: float


class PendingApproval(_Model):
    """Persisted, resumable approval request (``execution_runs.pending_approval_json``)."""

    approval_id: str
    nonce: str
    run_id: str
    session_id: str
    node_id: str
    tool_name: str
    args: dict[str, Any]
    args_hash: str
    tool_hash: str
    declared_target: str | None
    claim_complete: bool
    workflow_spec: WorkflowSpec
    task_context: dict[str, Any]
    runtime: _RuntimeSnapshot


def _approval_id(
    run_id: str, node_id: str, tool: str, tool_hash: str, a_hash: str, nonce: str
) -> str:
    material = canonical_json([run_id, node_id, tool, tool_hash, a_hash, nonce])
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


class RunOutcome(_Model):
    run_id: str
    session_id: str
    workflow_id: str
    status: RunStatus
    task_ledger: TaskLedger
    progress_ledger: ProgressLedger
    artifacts: dict[str, dict[str, Any]]
    mast_flags: list[MASTCode]
    policy_blocks: list[PolicyVerdict]
    total_tokens: int
    total_cost_usd: float
    latency_ms: float
    evidence_count: int
    evidence_head_hash: str
    pending_approval: dict[str, Any] | None = None
    verification: dict[str, Any] | None = None
    stop_reason: str | None = None
    event_publish_failures: int = 0
    transitions: list[dict[str, str]] = Field(default_factory=list)


@dataclass
class _PoolEntry:
    data: dict[str, Any]
    durable: bool
    producer: str
    version: int


@dataclass
class _RunState:
    run_id: str
    session_id: str
    spec: WorkflowSpec
    task_context: dict[str, Any]
    task_ledger: TaskLedger
    progress: ProgressLedger
    detector: MASTDetector
    pool: dict[str, _PoolEntry] = field(default_factory=dict)
    attempts: dict[str, int] = field(default_factory=dict)
    scratch: dict[str, list[str]] = field(default_factory=dict)
    mast_flags: list[MASTCode] = field(default_factory=list)
    policy_blocks: list[PolicyVerdict] = field(default_factory=list)
    transitions: list[dict[str, str]] = field(default_factory=list)
    safeguard_passed: bool = True
    attestation: VerifierAttestation | None = None
    last_outcome: str | None = None
    force_verify: bool = False
    stop_reason: str | None = None
    tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    evidence_count: int = 0
    head_hash: str = "GENESIS"
    event_failures: int = 0

    @property
    def nodes(self) -> dict[str, WorkflowNode]:
        return {node.id: node for node in self.spec.nodes}


def _summary(payload: dict[str, Any]) -> str:
    text = _SCANNER.redact(canonical_json(payload))
    return text if len(text) <= _MAX_SUMMARY_CHARS else text[: _MAX_SUMMARY_CHARS - 3] + "..."


def _redact(text: str | None, limit: int = 400) -> str | None:
    return None if text is None else _SCANNER.redact(text)[:limit]


class GovernedExecutor:
    """Executes WorkflowSpecs under the governed runtime. One instance can run many runs."""

    def __init__(
        self,
        *,
        storage: Storage,
        event_bus: EventBus,
        llm: BaseLLMClient | None,
        firewall: SignedMCPFirewall,
        verification_callback: VerificationCallback | None = None,
        artifact_registry: ArtifactRegistry | None = None,
        operators: Mapping[OperatorType, Operator] | None = None,
        evidence_tape: EvidenceTape | None = None,
    ) -> None:
        self._storage = storage
        self._bus = event_bus
        self._firewall = firewall
        self._artifacts = artifact_registry or default_artifact_registry()
        self._tape = evidence_tape or EvidenceTape(storage)
        self._operators: dict[OperatorType, Operator] = build_operator_registry(
            llm=llm,
            firewall=firewall,
            artifacts=self._artifacts,
            verification_callback=verification_callback,
        )
        if operators:
            self._operators.update(operators)
        self._run_locks: dict[str, asyncio.Lock] = {}

    @property
    def evidence_tape(self) -> EvidenceTape:
        return self._tape

    # ------------------------------------------------------------------ spec checks
    def _check_spec(self, spec: WorkflowSpec) -> None:
        for node in spec.nodes:
            if node.operator not in self._operators:
                raise WorkflowRuntimeError(f"node {node.id!r}: no operator for {node.operator}")
            names = [node.published_artifact, *node.subscribed_artifacts]
            for name in names:
                if name not in self._artifacts:
                    raise WorkflowRuntimeError(f"node {node.id!r}: unknown artifact type {name!r}")
            fixed = _FIXED_PUBLICATIONS.get(node.operator)
            if fixed is not None and node.published_artifact != fixed:
                raise WorkflowRuntimeError(
                    f"node {node.id!r}: {node.operator} must publish {fixed}, "
                    f"not {node.published_artifact}"
                )
            if node.operator in LLM_OPERATORS and node.model_tier == "deterministic":
                raise WorkflowRuntimeError(f"node {node.id!r}: {node.operator} needs an LLM tier")

    # ------------------------------------------------------------------ public API
    async def execute(
        self,
        spec: WorkflowSpec,
        *,
        scenario_id: str,
        task_context: Mapping[str, Any] | None = None,
        session_id: str | None = None,
        run_id: str | None = None,
        task_ledger: TaskLedger | None = None,
    ) -> RunOutcome:
        spec = WorkflowSpec.model_validate(spec.model_dump(mode="python"))  # private copy
        self._check_spec(spec)
        context = copy.deepcopy(dict(task_context or {}))
        try:
            canonical_json(context)
        except (TypeError, ValueError) as exc:
            raise WorkflowRuntimeError(f"task_context is not JSON serializable: {exc}") from None
        run_id = run_id or f"run-{uuid.uuid4().hex}"
        state = _RunState(
            run_id=run_id,
            session_id=session_id or run_id,
            spec=spec,
            task_context=context,
            task_ledger=(task_ledger or TaskLedger()).model_copy(deep=True),
            progress=ProgressLedger(),
            detector=MASTDetector(self._artifacts.required_fields()),
        )
        await self._storage.create_execution_run(
            run_id,
            workflow_id=spec.workflow_id,
            scenario_id=scenario_id,
            mode="governed",
            status="RUNNING",
            task_ledger=state.task_ledger,
            progress_ledger=state.progress,
        )
        spec_hash = hashlib.sha256(canonical_json(spec).encode("utf-8")).hexdigest()
        await self._evidence(
            state,
            node_id=_RUN_NODE,
            operator_type=_EXECUTOR,
            payload={
                "event": "run_started",
                "workflow_id": spec.workflow_id,
                "scenario_id": scenario_id,
                "workflow_sha256": spec_hash,
            },
        )
        await self._emit(
            state, EVENT_RUN_STARTED, {"workflow_id": spec.workflow_id, "scenario_id": scenario_id}
        )
        return await self._drive(state, spec.entry_node_id)

    async def resume_after_approval(
        self,
        run_id: str,
        approved: bool,
        reason: str,
        *,
        approval_id: str | None = None,
        reviewer: str = "operator",
    ) -> RunOutcome:
        lock = self._run_locks.setdefault(run_id, asyncio.Lock())
        async with lock:
            pending, state = await self._consume_approval(run_id, approval_id)
            node = state.nodes[pending.node_id]
            operator = self._operators.get(node.operator)
            if node.operator != "ToolSpecialist" or not isinstance(operator, ToolSpecialist):
                raise ApprovalError("pending approval does not belong to a ToolSpecialist node")
            safe_reason = _redact(reason, 300) or ""
            if not approved:
                return await self._deny(state, node, pending, reviewer, safe_reason)
            return await self._approve(state, node, operator, pending, reviewer, safe_reason)

    # ------------------------------------------------------------------ main loop
    async def _drive(self, state: _RunState, start: str | None) -> RunOutcome:
        gov = state.spec.governance
        current = start
        while True:
            if current is None:
                return await self._finalize(state)
            node = state.nodes[current]
            pre = state.detector.evaluate(
                StepObservation(phase="pre_step", node_id=node.id, operator=node.operator),
                state.progress,
                gov,
            )
            if pre.flagged:
                await self._record_mast(state, node, pre, "pre_step")
            if state.progress.verifier_passed and node.operator in LLM_OPERATORS:
                state.stop_reason = f"verification passed; LLM node {node.id!r} was not executed"
                return await self._finalize(state)
            if state.progress.step_count >= gov.max_steps:
                state.stop_reason = f"max_steps={gov.max_steps} reached before node {node.id!r}"
                return await self._finalize(state, forced="FAILED")
            attempt = state.attempts.get(node.id, 0) + 1
            if attempt > 1 + node.max_retries:
                state.stop_reason = (
                    f"node {node.id!r} exhausted its retry budget (max_retries={node.max_retries})"
                )
                await self._evidence(
                    state,
                    node_id=node.id,
                    operator_type=node.operator,
                    payload={"event": "retry_budget_exhausted", "attempt": attempt},
                )
                return await self._finalize(state, forced="FAILED")
            state.attempts[node.id] = attempt
            operator = self._operators[node.operator]
            ctx = self._context(state, node)
            started = time.perf_counter()
            try:
                result = await operator.run(ctx)
            except Exception as exc:  # operator bugs become failed steps, never silent
                logger.exception("operator %s failed on node %s", node.operator, node.id)
                result = OperatorResult(
                    outcome="fail", error=f"operator raised {type(exc).__name__}"
                )
            latency = (time.perf_counter() - started) * 1000.0
            state.progress.step_count += 1
            state.progress.current_node_id = node.id
            nxt = await self._after_step(state, node, operator, result, latency, attempt)
            if isinstance(nxt, RunOutcome):
                return nxt
            current = nxt

    # ------------------------------------------------------------------ context isolation
    def _context(self, state: _RunState, node: WorkflowNode) -> OperatorContext:
        artifacts = {
            name: copy.deepcopy(state.pool[name].data)
            for name in node.subscribed_artifacts
            if name in state.pool
        }
        hints: tuple[str, ...] = ()
        if state.spec.governance.enable_mast_interceptor:
            hints = tuple(
                h
                for h in state.progress.active_grounding_hints
                if f"@{node.id}]" in h or "@*]" in h
            )
        return OperatorContext(
            run_id=state.run_id,
            node=node.model_copy(deep=True),
            governance=state.spec.governance.model_copy(deep=True),
            task_ledger=state.task_ledger.model_copy(deep=True),
            artifacts=artifacts,
            grounding_hints=hints,
            scratch=tuple(state.scratch.get(node.id, [])),
            task_context=copy.deepcopy(state.task_context),
            safeguard_passed=state.safeguard_passed,
        )

    # ------------------------------------------------------------------ step processing
    async def _after_step(
        self,
        state: _RunState,
        node: WorkflowNode,
        operator: Operator,
        result: OperatorResult,
        latency_ms: float,
        attempt: int,
        *,
        resumed: bool = False,
    ) -> str | None | RunOutcome:
        gov = state.spec.governance
        state.tokens += result.tokens_in + result.tokens_out
        state.cost_usd += result.cost_usd
        state.latency_ms += latency_ms

        # 1. Every firewall invocation gets its own evidence entry.
        produced_write = False
        for call in result.tool_calls:
            await self._record_tool_call(state, node, call)
            tier = call.audit.reversibility
            if call.audit.handler_executed and tier in ("REVERSIBLE_WRITE", "IRREVERSIBLE_WRITE"):
                produced_write = True

        # 2. Verification authority: only a sealed attestation from DeterministicVerifier counts.
        verifier_executed = False
        assertions_total: int | None = None
        if node.operator == "DeterministicVerifier" and isinstance(operator, DeterministicVerifier):
            attestation = result.attestation if is_trusted_attestation(result.attestation) else None
            if attestation is None:
                result.outcome = "fail"
                result.error = result.error or "verifier produced no trusted attestation"
            else:
                verifier_executed = True
                state.force_verify = False
                assertions_total = attestation.assertions_total
                state.attestation = attestation
                state.progress.verifier_passed = bool(
                    attestation.passed and attestation.assertions_total > 0
                )
        elif result.attestation is not None:
            result.attestation = None  # never honoured outside the verifier node
            result.outcome = "fail"
            result.error = "non-verifier operator attempted to supply a verification attestation"

        # 3. Typed publication: declared type only, schema-valid, required fields present.
        mast_artifact_type = result.artifact_type
        mast_artifact = result.artifact
        if result.artifact_type is not None:
            error = self._validate_publication(node, result)
            if error is None:
                previous = state.pool.get(node.published_artifact)
                state.pool[node.published_artifact] = _PoolEntry(
                    data=copy.deepcopy(result.artifact or {}),
                    durable=result.outcome == "pass",
                    producer=node.id,
                    version=(previous.version + 1) if previous else 1,
                )
                if node.published_artifact in WRITE_ARTIFACT_TYPES:
                    produced_write = True
            else:
                result.outcome = "fail"
                result.error = error
                if result.artifact_type != node.published_artifact:
                    mast_artifact_type, mast_artifact = None, None

        # 4. Ledger updates owned by specific operators.
        if node.operator == "PlanLedger" and result.task_ledger is not None:
            state.task_ledger = TaskLedger(
                verified_facts=list(result.task_ledger.verified_facts),
                unknowns_to_check=list(result.task_ledger.unknowns_to_check),
                plan_steps=list(result.task_ledger.plan_steps),
                replan_count=state.task_ledger.replan_count,
            )
        if node.operator == "AdversarialSafeguard":
            state.safeguard_passed = result.outcome == "pass"

        # 5. MAST post-step evaluation.
        last_call = result.tool_calls[-1] if result.tool_calls else None
        mast = state.detector.evaluate(
            StepObservation(
                phase="post_step",
                node_id=node.id,
                operator=node.operator,
                tool_name=last_call.result.tool_name if last_call else None,
                tool_args=last_call.args if last_call else None,
                error=result.error,
                artifact_type=mast_artifact_type,
                artifact=mast_artifact,
                declared_target=result.declared_target,
                executed_target=result.executed_target,
                claim_complete=result.claim_complete,
                produced_write=produced_write,
                verifier_executed=verifier_executed,
                assertions_total=assertions_total,
            ),
            state.progress,
            gov,
        )
        self._merge_flags(state, mast)
        if "FM-3.1" in mast.flags:
            state.force_verify = True

        # 6. Approval pause (no routing, no stall accounting).
        if result.outcome == "approval_required" and result.pending_tool is not None:
            await self._step_evidence(
                state,
                node,
                result,
                mast,
                latency_ms,
                attempt,
                None,
                resumed,
                mast_detect_ms=state.detector.last_latency_ms,
            )
            await self._publish_step(state, node, result, mast, attempt)
            return await self._pause(state, node, result)
        if result.outcome == "approval_required":
            result.outcome = "fail"
            result.error = "approval requested without a pending tool invocation"

        # 7. Stall accounting.
        stalled = result.outcome in ("fail", "block") or "FM-1.3" in mast.flags
        if stalled:
            state.progress.stall_count += 1
            state.progress.last_error = _redact(result.error or ",".join(mast.flags))
            notes = state.scratch.setdefault(node.id, [])
            notes.append(_redact(f"attempt {attempt}: {result.outcome}: {result.error}", 300) or "")
            del notes[:-_MAX_SCRATCH]
        else:
            state.progress.stall_count = 0
        state.last_outcome = result.outcome

        # 8. Routing (+ stall reset, FM-3.1 redirect).
        nxt, condition = self._route(state.spec, node.id, result.outcome)
        reset = False
        if (
            gov.enable_dual_ledger
            and state.progress.stall_count > gov.stall_reset_threshold
            and not (result.outcome == "block" and nxt is None)
        ):
            reset = True
            replan = next((n.id for n in state.spec.nodes if n.operator == "PlanLedger"), None)
            if replan is not None:
                nxt, condition = replan, "stall_reset"
        if nxt is None and state.force_verify and not state.progress.verifier_passed:
            verifier = self._next_verifier(state)
            if verifier is not None:
                nxt, condition = verifier, "fm-3.1_redirect"
        if nxt is not None:
            state.transitions.append({"source": node.id, "target": nxt, "condition": condition})

        await self._step_evidence(
            state,
            node,
            result,
            mast,
            latency_ms,
            attempt,
            nxt,
            resumed,
            condition=condition,
            mast_detect_ms=state.detector.last_latency_ms,
        )
        await self._publish_step(state, node, result, mast, attempt, nxt=nxt)
        if reset:
            await self._stall_reset(state, node)
        await self._persist(state, "RUNNING")
        if nxt is None and result.outcome == "block":
            state.stop_reason = f"node {node.id!r} was blocked: {_redact(result.error, 200)}"
        return nxt

    def _validate_publication(self, node: WorkflowNode, result: OperatorResult) -> str | None:
        if result.artifact_type != node.published_artifact:
            return (
                f"undeclared publication {result.artifact_type!r}; node {node.id!r} may only "
                f"publish {node.published_artifact!r}"
            )
        model = self._artifacts.get(node.published_artifact)
        try:
            validated = model.model_validate(result.artifact)
        except ValidationError as exc:
            return (
                f"{node.published_artifact} failed schema validation ({exc.error_count()} errors)"
            )
        result.artifact = validated.model_dump(mode="json")
        missing = missing_required_fields(result.artifact, model.REQUIRED_FIELDS)
        if missing:
            return f"{node.published_artifact} is missing required fields: {', '.join(missing)}"
        return None

    @staticmethod
    def _route(spec: WorkflowSpec, source: str, outcome: str) -> tuple[str | None, str]:
        edges = [e for e in spec.edges if e.source == source]
        specific = {"pass": "on_pass", "fail": "on_fail", "block": "on_block"}.get(outcome)
        for edge in edges:
            if edge.condition == specific:
                return edge.target, edge.condition
        if outcome != "block":
            for edge in edges:
                if edge.condition == "always":
                    return edge.target, "always"
        return None, "terminal"

    @staticmethod
    def _next_verifier(state: _RunState) -> str | None:
        for node in state.spec.nodes:
            if node.operator == "DeterministicVerifier":
                if state.attempts.get(node.id, 0) < 1 + node.max_retries:
                    return node.id
        return None

    def _merge_flags(self, state: _RunState, mast: MASTDetectionResult) -> None:
        for code in mast.flags:
            if code not in state.mast_flags:
                state.mast_flags.append(code)
        if state.spec.governance.enable_mast_interceptor:
            hints = list(state.progress.active_grounding_hints)
            for hint in mast.grounding_hints:
                rendered = hint.render()
                if rendered in hints:
                    hints.remove(rendered)
                hints.append(rendered)
            state.progress.active_grounding_hints = hints[-_MAX_HINTS:]

    async def _stall_reset(self, state: _RunState, node: WorkflowNode) -> None:
        """Magentic-One outer-loop reset: replan from verified (durable) artifacts only."""
        state.task_ledger.replan_count += 1
        dropped = sorted(name for name, entry in state.pool.items() if not entry.durable)
        for name in dropped:
            del state.pool[name]
        state.scratch.clear()
        stalls = state.progress.stall_count
        state.progress.stall_count = 0
        hint = (
            f"[FM-1.3@*] Context was reset after {stalls} stalled steps. Plan only from verified "
            "artifacts and ledger facts; do not repeat the failed approach."
        )
        hints = [h for h in state.progress.active_grounding_hints if h != hint]
        state.progress.active_grounding_hints = [*hints, hint][-_MAX_HINTS:]
        data = {
            "node_id": node.id,
            "replan_count": state.task_ledger.replan_count,
            "dropped_artifacts": dropped,
            "stall_count": stalls,
        }
        await self._evidence(
            state,
            node_id=node.id,
            operator_type=_EXECUTOR,
            payload={"event": "stall_reset", **data},
        )
        await self._emit(state, EVENT_STALL_RESET, data)

    # ------------------------------------------------------------------ approval
    async def _pause(
        self, state: _RunState, node: WorkflowNode, result: OperatorResult
    ) -> RunOutcome:
        pending_tool = result.pending_tool
        assert pending_tool is not None
        nonce = secrets.token_hex(16)
        approval_id = _approval_id(
            state.run_id,
            node.id,
            pending_tool.tool_name,
            pending_tool.tool_hash,
            pending_tool.args_hash,
            nonce,
        )
        pending = PendingApproval(
            approval_id=approval_id,
            nonce=nonce,
            run_id=state.run_id,
            session_id=state.session_id,
            node_id=node.id,
            tool_name=pending_tool.tool_name,
            args=copy.deepcopy(pending_tool.args),
            args_hash=pending_tool.args_hash,
            tool_hash=pending_tool.tool_hash,
            declared_target=pending_tool.declared_target,
            claim_complete=result.claim_complete,
            workflow_spec=state.spec,
            task_context=copy.deepcopy(state.task_context),
            runtime=self._snapshot(state),
        )
        state.policy_blocks.append("REQUIRE_APPROVAL")
        await self._evidence(
            state,
            node_id=node.id,
            operator_type=node.operator,
            tool_name=pending.tool_name,
            tool_hash=pending.tool_hash,
            policy_verdict="REQUIRE_APPROVAL",
            payload={
                "event": "approval_required",
                "approval_id": approval_id,
                "args_hash": pending.args_hash,
            },
        )
        state.stop_reason = "awaiting human approval"
        await self._persist(state, "AWAITING_APPROVAL", pending=pending.model_dump(mode="json"))
        public = self._public_pending(pending)
        await self._emit(state, EVENT_APPROVAL_REQUIRED, public)
        return self._outcome(state, "AWAITING_APPROVAL", pending=public)

    @staticmethod
    def _public_pending(pending: PendingApproval) -> dict[str, Any]:
        return {
            "approval_id": pending.approval_id,
            "node_id": pending.node_id,
            "tool_name": pending.tool_name,
            "tool_hash": pending.tool_hash,
            "args": copy.deepcopy(pending.args),
            "args_hash": pending.args_hash,
            "reversibility": "IRREVERSIBLE_WRITE",
        }

    async def _consume_approval(
        self, run_id: str, approval_id: str | None
    ) -> tuple[PendingApproval, _RunState]:
        """Validate, restore and atomically consume the pending approval (single use)."""
        async with self._storage.transaction():
            row = await self._storage.get_execution_run(run_id)
            if row is None:
                raise ApprovalError(f"unknown run {run_id!r}")
            if row["status"] != "AWAITING_APPROVAL" or row["pending_approval"] is None:
                raise ApprovalError(f"run {run_id!r} has no pending approval (already resolved?)")
            try:
                pending = PendingApproval.model_validate(row["pending_approval"])
            except ValidationError:
                raise ApprovalError("persisted approval payload is malformed") from None
            if pending.run_id != run_id:
                raise ApprovalError("approval belongs to a different run")
            if approval_id is not None and approval_id != pending.approval_id:
                raise ApprovalError("approval_id does not match the pending invocation")
            if args_hash(pending.args) != pending.args_hash:
                raise ApprovalError("persisted arguments do not match their approved hash")
            expected = _approval_id(
                run_id,
                pending.node_id,
                pending.tool_name,
                pending.tool_hash,
                pending.args_hash,
                pending.nonce,
            )
            if expected != pending.approval_id:
                raise ApprovalError("persisted approval binding is invalid")
            if row["progress_ledger"].verifier_passed:
                raise ApprovalError("persisted progress ledger is inconsistent with a pause")
            if pending.node_id not in {n.id for n in pending.workflow_spec.nodes}:
                raise ApprovalError("pending node is not part of the workflow")
            ok, reason = await self._tape.verify_chain(run_id)
            if not ok:
                raise ApprovalError(f"evidence chain is invalid: {reason}")
            entries = await self._tape.entries(run_id)
            head = entries[-1]
            if (
                head.policy_verdict != "REQUIRE_APPROVAL"
                or pending.approval_id not in head.payload_summary
                or head.tool_hash != pending.tool_hash
            ):
                raise ApprovalError("pending approval is not anchored at the evidence chain head")
            try:
                state = self._restore(pending, row)
            except (ValidationError, KeyError, TypeError, ValueError):
                raise ApprovalError("persisted run state is malformed") from None
            await self._storage.update_execution_run(
                run_id, status="RUNNING", pending_approval=None
            )
        return pending, state

    def _restore(self, pending: PendingApproval, row: dict[str, Any]) -> _RunState:
        rt = pending.runtime
        state = _RunState(
            run_id=pending.run_id,
            session_id=pending.session_id,
            spec=pending.workflow_spec,
            task_context=copy.deepcopy(pending.task_context),
            task_ledger=row["task_ledger"],
            progress=row["progress_ledger"],
            detector=MASTDetector(self._artifacts.required_fields(), state=rt.detector),
            attempts=dict(rt.attempts),
            scratch={k: list(v) for k, v in rt.scratch.items()},
            mast_flags=list(row["mast_flags"]),
            policy_blocks=list(rt.policy_blocks),
            transitions=[dict(t) for t in rt.transitions],
            safeguard_passed=rt.safeguard_passed,
            last_outcome=rt.last_outcome,
            force_verify=rt.force_verify,
            tokens=rt.tokens,
            cost_usd=rt.cost_usd,
            latency_ms=rt.latency_ms,
        )
        for name, raw in (row["artifacts"] or {}).items():
            model = self._artifacts.get(name)
            data = model.model_validate(raw["data"]).model_dump(mode="json")
            state.pool[name] = _PoolEntry(
                data=data,
                durable=bool(raw["durable"]),
                producer=str(raw["producer"]),
                version=int(raw["version"]),
            )
        return state

    async def _deny(
        self,
        state: _RunState,
        node: WorkflowNode,
        pending: PendingApproval,
        reviewer: str,
        reason: str,
    ) -> RunOutcome:
        await self._sync_tape_head(state)
        state.policy_blocks.append("DENIED_BY_HUMAN")
        await self._evidence(
            state,
            node_id=node.id,
            operator_type=node.operator,
            tool_name=pending.tool_name,
            tool_hash=pending.tool_hash,
            policy_verdict="DENIED_BY_HUMAN",
            payload={
                "event": "approval_denied",
                "approval_id": pending.approval_id,
                "reviewer": _redact(reviewer, 80),
                "reason": reason,
            },
        )
        await self._emit(
            state, EVENT_APPROVAL_RESOLVED, {"approval_id": pending.approval_id, "approved": False}
        )
        await self._emit(
            state,
            EVENT_POLICY_BLOCKED,
            {
                "node_id": node.id,
                "tool_name": pending.tool_name,
                "policy_verdict": "DENIED_BY_HUMAN",
                "reason": reason,
            },
        )
        state.last_outcome = "block"
        nxt, condition = self._route(state.spec, node.id, "block")
        if nxt is None:
            state.stop_reason = "irreversible action denied by human reviewer"
            return await self._finalize(state, forced="BLOCKED")
        state.transitions.append({"source": node.id, "target": nxt, "condition": condition})
        await self._persist(state, "RUNNING")
        return await self._drive(state, nxt)

    async def _approve(
        self,
        state: _RunState,
        node: WorkflowNode,
        operator: ToolSpecialist,
        pending: PendingApproval,
        reviewer: str,
        reason: str,
    ) -> RunOutcome:
        await self._sync_tape_head(state)
        await self._evidence(
            state,
            node_id=node.id,
            operator_type=node.operator,
            tool_name=pending.tool_name,
            tool_hash=pending.tool_hash,
            policy_verdict="ALLOW",
            payload={
                "event": "approval_granted",
                "approval_id": pending.approval_id,
                "reviewer": _redact(reviewer, 80),
                "reason": reason,
            },
        )
        await self._emit(
            state, EVENT_APPROVAL_RESOLVED, {"approval_id": pending.approval_id, "approved": True}
        )
        ctx = self._context(state, node)
        base = OperatorResult(
            outcome="fail",
            claim_complete=pending.claim_complete,
            declared_target=pending.declared_target,
            executed_target=pending.tool_name,
        )
        started = time.perf_counter()
        trusted = self._firewall.trusted_descriptor(pending.tool_name)
        if trusted is None or trusted.manifest_sha256 != pending.tool_hash:
            # The registered manifest changed while waiting: never execute the old approval.
            state.policy_blocks.append("BLOCK_RUG_PULL")
            await self._evidence(
                state,
                node_id=node.id,
                operator_type=node.operator,
                tool_name=pending.tool_name,
                tool_hash=pending.tool_hash,
                policy_verdict="BLOCK_RUG_PULL",
                payload={
                    "event": "tool_invocation",
                    "handler_executed": False,
                    "error": "registered manifest changed while awaiting approval",
                },
            )
            await self._emit(
                state,
                EVENT_POLICY_BLOCKED,
                {
                    "node_id": node.id,
                    "tool_name": pending.tool_name,
                    "policy_verdict": "BLOCK_RUG_PULL",
                },
            )
            base.outcome = "block"
            base.error = "registered manifest changed while awaiting approval"
            result = base
        else:
            tool_result, audit = await self._firewall.invoke_audited(
                pending.tool_name,
                copy.deepcopy(pending.args),
                approved_irreversible=True,
                safeguard_passed=state.safeguard_passed,
            )
            call = ToolCall(result=tool_result, audit=audit, args=copy.deepcopy(pending.args))
            base.tool_calls.append(call)
            result = await operator.complete_with_tool_result(ctx, base, call)
        latency = (time.perf_counter() - started) * 1000.0
        attempt = state.attempts.get(node.id, 1)
        nxt = await self._after_step(state, node, operator, result, latency, attempt, resumed=True)
        if isinstance(nxt, RunOutcome):
            return nxt
        return await self._drive(state, nxt)

    async def _sync_tape_head(self, state: _RunState) -> None:
        entries = await self._tape.entries(state.run_id)
        state.evidence_count = len(entries)
        state.head_hash = entries[-1].entry_hash if entries else "GENESIS"

    # ------------------------------------------------------------------ finalize
    async def _finalize(self, state: _RunState, forced: RunStatus | None = None) -> RunOutcome:
        gov = state.spec.governance
        terminal = state.detector.evaluate(
            StepObservation(phase="terminal", node_id=state.progress.current_node_id or _RUN_NODE),
            state.progress,
            gov,
        )
        self._merge_flags(state, terminal)
        att = state.attestation
        verified = (
            is_trusted_attestation(att)
            and att is not None
            and att.passed
            and att.assertions_total > 0
            and state.progress.verifier_passed
            and not terminal.flagged
        )
        status: RunStatus
        if verified:
            status = "COMPLETED"
        elif forced is not None:
            status = forced
        elif state.last_outcome == "block":
            status = "BLOCKED"
        else:
            status = "FAILED"
        if status != "COMPLETED" and state.stop_reason is None:
            state.stop_reason = (
                "; ".join(terminal.reasons.values()) if terminal.flagged else "run did not verify"
            )
        verification = self._verification(att)
        await self._evidence(
            state,
            node_id=_RUN_NODE,
            operator_type=_EXECUTOR,
            mast_flags=terminal.flags,
            payload={
                "event": "run_finished",
                "status": status,
                "verification": verification,
                "stop_reason": state.stop_reason,
                "mast_reasons": terminal.reasons,
            },
        )
        await self._persist(state, status)
        if terminal.flagged:
            await self._emit(
                state,
                EVENT_MAST_DETECTED,
                {"phase": "terminal", "flags": terminal.flags, "reasons": terminal.reasons},
            )
        await self._emit(
            state,
            EVENT_RUN_COMPLETED,
            {
                "status": status,
                "verification": verification,
                "mast_flags": list(state.mast_flags),
                "evidence_head_hash": state.head_hash,
                "evidence_count": state.evidence_count,
                "stop_reason": state.stop_reason,
            },
        )
        return self._outcome(state, status)

    @staticmethod
    def _verification(att: VerifierAttestation | None) -> dict[str, Any] | None:
        if att is None:
            return None
        return {
            "node_id": att.node_id,
            "passed": att.passed,
            "assertions_passed": att.assertions_passed,
            "assertions_total": att.assertions_total,
            "errors": list(att.errors),
        }

    # ------------------------------------------------------------------ persistence / events
    def _snapshot(self, state: _RunState) -> _RuntimeSnapshot:
        return _RuntimeSnapshot(
            attempts=dict(state.attempts),
            scratch={k: list(v) for k, v in state.scratch.items()},
            policy_blocks=list(state.policy_blocks),
            safeguard_passed=state.safeguard_passed,
            detector=state.detector.state,
            transitions=[dict(t) for t in state.transitions],
            last_outcome=state.last_outcome,
            force_verify=state.force_verify,
            latency_ms=state.latency_ms,
            tokens=state.tokens,
            cost_usd=state.cost_usd,
        )

    @staticmethod
    def _pool_json(state: _RunState) -> dict[str, Any]:
        return {
            name: {
                "data": copy.deepcopy(e.data),
                "durable": e.durable,
                "producer": e.producer,
                "version": e.version,
            }
            for name, e in sorted(state.pool.items())
        }

    async def _persist(
        self, state: _RunState, status: RunStatus, pending: dict[str, Any] | None = None
    ) -> None:
        await self._storage.update_execution_run(
            state.run_id,
            status=status,
            task_ledger=state.task_ledger,
            progress_ledger=state.progress,
            artifacts=self._pool_json(state),
            total_tokens=state.tokens,
            total_cost_usd=state.cost_usd,
            latency_ms=state.latency_ms,
            mast_flags=list(state.mast_flags),
            pending_approval=pending,
        )

    async def _evidence(
        self,
        state: _RunState,
        *,
        node_id: str,
        operator_type: str,
        payload: dict[str, Any],
        model_used: str = "none",
        tokens_in: int = 0,
        tokens_out: int = 0,
        cost_usd: float = 0.0,
        latency_ms: float = 0.0,
        tool_name: str | None = None,
        tool_hash: str | None = None,
        policy_verdict: PolicyVerdict | None = None,
        mast_flags: list[MASTCode] | None = None,
    ) -> None:
        entry = await self._tape.append(
            state.run_id,
            node_id=node_id,
            operator_type=operator_type,
            payload_summary=_summary(payload),
            model_used=model_used,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=cost_usd,
            latency_ms=latency_ms,
            tool_name=tool_name,
            tool_hash=tool_hash,
            policy_verdict=policy_verdict,
            mast_flags=mast_flags,
        )
        state.evidence_count = entry.step_idx + 1
        state.head_hash = entry.entry_hash

    async def _record_tool_call(self, state: _RunState, node: WorkflowNode, call: ToolCall) -> None:
        res, audit = call.result, call.audit
        await self._evidence(
            state,
            node_id=node.id,
            operator_type=node.operator,
            tool_name=res.tool_name,
            tool_hash=res.tool_hash or None,
            policy_verdict=res.policy_verdict,
            latency_ms=res.latency_ms,
            payload={
                "event": "tool_invocation",
                "args_hash": audit.args_hash,
                "allowed": res.allowed,
                "handler_executed": audit.handler_executed,
                "reversibility": audit.reversibility,
                "approved_irreversible": audit.approved_irreversible,
                "safeguard_passed": audit.safeguard_passed,
                "signatures": list(audit.signatures),
                "error": _redact(res.error),
            },
        )
        if res.policy_verdict in _BLOCKING_VERDICTS:
            state.policy_blocks.append(res.policy_verdict)
            await self._emit(
                state,
                EVENT_POLICY_BLOCKED,
                {
                    "node_id": node.id,
                    "tool_name": res.tool_name,
                    "policy_verdict": res.policy_verdict,
                    "handler_executed": audit.handler_executed,
                    "signatures": list(audit.signatures),
                },
            )

    async def _record_mast(
        self, state: _RunState, node: WorkflowNode, mast: MASTDetectionResult, phase: str
    ) -> None:
        self._merge_flags(state, mast)
        await self._evidence(
            state,
            node_id=node.id,
            operator_type=_EXECUTOR,
            mast_flags=mast.flags,
            payload={"event": "mast_detected", "phase": phase, "reasons": mast.reasons},
        )
        await self._emit(
            state,
            EVENT_MAST_DETECTED,
            {
                "phase": phase,
                "node_id": node.id,
                "flags": mast.flags,
                "reasons": mast.reasons,
                "grounding_hints": [h.render() for h in mast.grounding_hints],
            },
        )

    async def _step_evidence(
        self,
        state: _RunState,
        node: WorkflowNode,
        result: OperatorResult,
        mast: MASTDetectionResult,
        latency_ms: float,
        attempt: int,
        nxt: str | None,
        resumed: bool,
        *,
        condition: str | None = None,
        mast_detect_ms: float = 0.0,
    ) -> None:
        model = "deterministic" if node.operator == "DeterministicVerifier" else result.model_used
        await self._evidence(
            state,
            node_id=node.id,
            operator_type=node.operator,
            model_used=model,
            tokens_in=result.tokens_in,
            tokens_out=result.tokens_out,
            cost_usd=result.cost_usd,
            latency_ms=latency_ms,
            mast_flags=mast.flags,
            payload={
                "event": "step",
                "outcome": result.outcome,
                "attempt": attempt,
                "resumed": resumed,
                "artifact": result.artifact_type,
                "error": _redact(result.error),
                "next": nxt,
                "condition": condition,
                "claim_complete": result.claim_complete,
                "mast_reasons": mast.reasons,
                "mast_detect_ms": round(mast_detect_ms, 4),
                "metadata": result.metadata,
            },
        )

    async def _publish_step(
        self,
        state: _RunState,
        node: WorkflowNode,
        result: OperatorResult,
        mast: MASTDetectionResult,
        attempt: int,
        nxt: str | None = None,
    ) -> None:
        await self._emit(
            state,
            EVENT_STEP_EXECUTED,
            {
                "node_id": node.id,
                "operator": node.operator,
                "outcome": result.outcome,
                "attempt": attempt,
                "step_count": state.progress.step_count,
                "artifact": result.artifact_type,
                "next": nxt,
                "tokens": result.tokens_in + result.tokens_out,
                "cost_usd": result.cost_usd,
                "error": _redact(result.error, 200),
            },
        )
        if mast.flagged:
            await self._emit(
                state,
                EVENT_MAST_DETECTED,
                {
                    "phase": "post_step",
                    "node_id": node.id,
                    "flags": mast.flags,
                    "reasons": mast.reasons,
                    "grounding_hints": [h.render() for h in mast.grounding_hints],
                },
            )

    async def _emit(self, state: _RunState, event_type: str, data: dict[str, Any]) -> None:
        """Publish after persistence. Bus failures are logged and counted, never fatal."""
        try:
            await self._bus.publish(
                state.session_id, event_type, copy.deepcopy(data), run_id=state.run_id
            )
        except Exception:
            state.event_failures += 1
            logger.exception("event publication failed for run %s (%s)", state.run_id, event_type)

    def _outcome(
        self, state: _RunState, status: RunStatus, pending: dict[str, Any] | None = None
    ) -> RunOutcome:
        return RunOutcome(
            run_id=state.run_id,
            session_id=state.session_id,
            workflow_id=state.spec.workflow_id,
            status=status,
            task_ledger=state.task_ledger.model_copy(deep=True),
            progress_ledger=state.progress.model_copy(deep=True),
            artifacts={name: copy.deepcopy(e.data) for name, e in sorted(state.pool.items())},
            mast_flags=list(state.mast_flags),
            policy_blocks=list(state.policy_blocks),
            total_tokens=state.tokens,
            total_cost_usd=state.cost_usd,
            latency_ms=state.latency_ms,
            evidence_count=state.evidence_count,
            evidence_head_hash=state.head_hash,
            pending_approval=pending,
            verification=self._verification(state.attestation),
            stop_reason=state.stop_reason,
            event_publish_failures=state.event_failures,
            transitions=[dict(t) for t in state.transitions],
        )
