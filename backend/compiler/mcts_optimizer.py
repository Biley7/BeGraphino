"""MAST-guided soft mixed-probability MCTS over the Typed Workflow IR.

Pure parts (no I/O): :func:`compute_mixed_selection_probs`, :func:`sample_node_id`,
:func:`compute_composite_score`, :func:`compute_pareto_frontier`, :func:`score_outcome`,
:func:`aggregate_results`. Orchestration (storage, events, LLM, evaluation) lives only in
:class:`MCTSOptimizer`.

Evaluation boundary: the optimizer never imports ``backend/workloads``. It calls an injected
:class:`ScenarioEvaluator` that returns the runtime's :class:`RunOutcome` for one
``(workflow, scenario)`` pair; :func:`executor_scenario_evaluator` adapts a
:class:`GovernedExecutor` for that role.

Metric definitions (per candidate, over its ``task_spec.eval_scenarios`` runs):

* ``pass_rate``           -- fraction of runs that reached ``COMPLETED`` with a passing
                             deterministic verification (``AWAITING_APPROVAL`` is a failure).
* ``total_cost_usd``      -- sum of the runs' ``RunOutcome.total_cost_usd`` (actual LLM usage).
* ``mast_violation_rate`` -- fraction of runs with at least one MAST flag.
"""

from __future__ import annotations

import math
import random
import uuid
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..core.contracts import (
    LLMCallResult,
    MCTSNodeRecord,
    PolicyVerdict,
    ScenarioEvalResult,
    TaskSpec,
    WorkflowSpec,
)
from ..core.event_bus import EventBus
from ..core.llm_client import BaseLLMClient, LLMError
from ..core.storage import Storage, canonical_json
from ..runtime.executor import GovernedExecutor, RunOutcome
from .templates import (
    MUTATION_CATALOG,
    MutationAction,
    MutationError,
    MutationResult,
    apply_mutation,
    build_baseline_monolithic_titan,
    eligible_mutations,
    observed_signals,
    select_deterministic_mutation,
)

__all__ = [
    "EVENT_COMPILE_COMPLETED",
    "EVENT_COMPILE_FAILED",
    "EVENT_COMPILE_STARTED",
    "EVENT_MCTS_NODE_EXPANDED",
    "CompileResult",
    "ExperienceLedger",
    "MCTSOptimizer",
    "MutationExperience",
    "MutationProposal",
    "ScenarioEvaluator",
    "aggregate_results",
    "compute_composite_score",
    "compute_mixed_selection_probs",
    "compute_pareto_frontier",
    "executor_scenario_evaluator",
    "new_mcts_node_id",
    "sample_node_id",
    "score_outcome",
    "select_best_node",
]

EVENT_COMPILE_STARTED = "compile_started"
EVENT_MCTS_NODE_EXPANDED = "mcts_node_expanded"
EVENT_COMPILE_COMPLETED = "compile_completed"
EVENT_COMPILE_FAILED = "compile_failed"

_EXPERIENCE_LIMIT = 8
_MAX_ERROR_CHARS = 300


# --------------------------------------------------------------------------- #
# Evaluation boundary
# --------------------------------------------------------------------------- #
class ScenarioEvaluator(Protocol):
    """Runs one workflow against one scenario and returns the governed runtime outcome."""

    async def __call__(
        self, spec: WorkflowSpec, scenario_id: str, session_id: str
    ) -> RunOutcome: ...


def executor_scenario_evaluator(
    executor: GovernedExecutor,
    *,
    task_context: Callable[[str], Mapping[str, Any]] | None = None,
) -> ScenarioEvaluator:
    """Adapt a :class:`GovernedExecutor` (governance stays fully in the runtime).

    ``task_context(scenario_id)`` supplies the run's task context; by default it is
    ``{"scenario_id": scenario_id}``. Runs are published on the compile session's stream.
    """

    async def evaluate(spec: WorkflowSpec, scenario_id: str, session_id: str) -> RunOutcome:
        context = task_context(scenario_id) if task_context else {"scenario_id": scenario_id}
        return await executor.execute(
            spec, scenario_id=scenario_id, task_context=context, session_id=session_id
        )

    return evaluate


def _dedupe(values: Iterable[Any]) -> list[Any]:
    return list(dict.fromkeys(values))


def score_outcome(scenario_id: str, outcome: RunOutcome) -> ScenarioEvalResult:
    """Score one run. Only a deterministically verified ``COMPLETED`` run passes.

    ``verification`` may be ``None`` (no verifier ran): that is 0/0 assertions and a failure.
    ``AWAITING_APPROVAL`` is a failure and always carries ``REQUIRE_APPROVAL`` (approvals are
    never granted automatically to improve a score).
    """
    verification = outcome.verification
    passed_n = int(verification.get("assertions_passed", 0)) if verification else 0
    total_n = int(verification.get("assertions_total", 0)) if verification else 0
    verified = bool(verification and verification.get("passed") is True and total_n > 0)
    blocks: list[PolicyVerdict] = _dedupe(outcome.policy_blocks)
    if outcome.status == "AWAITING_APPROVAL" and "REQUIRE_APPROVAL" not in blocks:
        blocks.append("REQUIRE_APPROVAL")
    return ScenarioEvalResult(
        scenario_id=scenario_id,
        run_id=outcome.run_id,
        passed=outcome.status == "COMPLETED" and verified,
        assertions_passed=passed_n,
        assertions_total=total_n,
        cost_usd=float(outcome.total_cost_usd),
        total_tokens=outcome.total_tokens,
        latency_ms=float(outcome.latency_ms),
        mast_flags=sorted(set(outcome.mast_flags)),
        policy_blocks=blocks,
    )


def aggregate_results(results: Sequence[ScenarioEvalResult]) -> tuple[float, float, float]:
    """Return ``(pass_rate, total_cost_usd, mast_violation_rate)``."""
    if not results:
        raise ValueError("cannot aggregate zero scenario results")
    n = len(results)
    pass_rate = sum(1 for r in results if r.passed) / n
    total_cost = float(sum(r.cost_usd for r in results))
    mast_rate = sum(1 for r in results if r.mast_flags) / n
    return pass_rate, total_cost, mast_rate


# --------------------------------------------------------------------------- #
# Scoring, selection, Pareto
# --------------------------------------------------------------------------- #
def _number(name: str, value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    return float(value)


def _rate(name: str, value: Any) -> float:
    value = _number(name, value)
    if not 0.0 <= value <= 1.0:
        raise ValueError(f"{name} must be within [0, 1], got {value}")
    return value


def _non_negative(name: str, value: Any) -> float:
    value = _number(name, value)
    if value < 0.0:
        raise ValueError(f"{name} must be >= 0, got {value}")
    return value


def compute_composite_score(
    pass_rate: float,
    total_cost_usd: float,
    mast_violation_rate: float,
    *,
    lambda_cost: float = 0.15,
    lambda_mast: float = 0.25,
    c_ref: float = 0.005,
) -> float:
    """``J(W) = pass_rate - lambda_cost*min(1, cost/c_ref) - lambda_mast*mast_violation_rate``.

    Invalid inputs raise ``ValueError`` (nothing is silently clamped).
    """
    pass_rate = _rate("pass_rate", pass_rate)
    mast_violation_rate = _rate("mast_violation_rate", mast_violation_rate)
    total_cost_usd = _non_negative("total_cost_usd", total_cost_usd)
    lambda_cost = _non_negative("lambda_cost", lambda_cost)
    lambda_mast = _non_negative("lambda_mast", lambda_mast)
    c_ref = _number("c_ref", c_ref)
    if c_ref <= 0.0:
        raise ValueError("c_ref must be > 0")
    return (
        pass_rate
        - lambda_cost * min(1.0, total_cost_usd / c_ref)
        - lambda_mast * mast_violation_rate
    )


def _rank_key(node: MCTSNodeRecord) -> tuple[float, int, str]:
    return (-node.composite_score, node.round_idx, node.node_id)


def compute_mixed_selection_probs(
    nodes: Sequence[MCTSNodeRecord],
    *,
    k: int = 3,
    lambda_exp: float = 0.2,
    alpha: float = 0.4,
) -> dict[str, float]:
    """AFlow soft mixed-probability over the top-``k`` candidates plus the Round-0 baseline.

    ``P(i) = lambda_exp/n + (1-lambda_exp) * exp(alpha*(s_i-s_max)) / sum_j exp(alpha*(s_j-s_max))``

    Candidates are de-duplicated by ``node_id`` (first occurrence wins) and ranked by score
    (ties: lower ``round_idx``, then ``node_id``). Returns ``{node_id: probability}`` in rank
    order; an empty input returns ``{}``.
    """
    if isinstance(k, bool) or not isinstance(k, int) or k < 1:
        raise ValueError("k must be an integer >= 1")
    lambda_exp = _rate("lambda_exp", lambda_exp)
    alpha = _non_negative("alpha", alpha)
    unique: dict[str, MCTSNodeRecord] = {}
    for node in nodes:
        unique.setdefault(node.node_id, node)
    if not unique:
        return {}
    for node in unique.values():
        _number(f"composite_score of {node.node_id!r}", node.composite_score)
    ranked = sorted(unique.values(), key=_rank_key)
    pool = ranked[:k] + [n for n in ranked[k:] if n.round_idx == 0]
    s_max = max(n.composite_score for n in pool)
    weights = [math.exp(alpha * (n.composite_score - s_max)) for n in pool]
    total = sum(weights)
    n = len(pool)
    return {
        node.node_id: lambda_exp / n + (1.0 - lambda_exp) * w / total
        for node, w in zip(pool, weights, strict=True)
    }


def sample_node_id(probs: Mapping[str, float], rng: random.Random) -> str:
    """Draw one id from ``probs`` (iteration order) with the injected RNG."""
    if not probs:
        raise ValueError("cannot sample from an empty candidate pool")
    draw = rng.random()
    acc = 0.0
    last = ""
    for node_id, p in probs.items():
        acc += p
        last = node_id
        if draw < acc:
            return node_id
    return last  # float rounding: the cumulative sum may end just below 1.0


def _tie_key(node: MCTSNodeRecord) -> tuple[float, float, str]:
    return (node.mast_violation_rate, -node.composite_score, node.node_id)


def compute_pareto_frontier(nodes: Sequence[MCTSNodeRecord]) -> list[str]:
    """Non-dominated ids on (minimize ``total_cost_usd``, maximize ``pass_rate``).

    Candidates with identical ``(cost, pass_rate)`` do not dominate each other; exactly one of
    them represents that point: lower ``mast_violation_rate``, then higher ``composite_score``,
    then smaller ``node_id``. Output is ordered by cost ascending, then the same tie-breaks.
    """
    points: dict[tuple[float, float], MCTSNodeRecord] = {}
    for node in nodes:
        key = (node.total_cost_usd, node.pass_rate)
        current = points.get(key)
        if current is None or _tie_key(node) < _tie_key(current):
            points[key] = node
    reps = list(points.values())
    frontier = [
        a
        for a in reps
        if not any(
            b is not a
            and b.total_cost_usd <= a.total_cost_usd
            and b.pass_rate >= a.pass_rate
            and (b.total_cost_usd < a.total_cost_usd or b.pass_rate > a.pass_rate)
            for b in reps
        )
    ]
    frontier.sort(key=lambda n: (n.total_cost_usd, -n.pass_rate, *_tie_key(n)))
    return [n.node_id for n in frontier]


def select_best_node(nodes: Sequence[MCTSNodeRecord]) -> MCTSNodeRecord:
    """Highest composite score; ties: pass rate, cost, MAST rate, round, node id."""
    if not nodes:
        raise ValueError("no nodes to choose from")
    return min(
        nodes,
        key=lambda n: (
            -n.composite_score,
            -n.pass_rate,
            n.total_cost_usd,
            n.mast_violation_rate,
            n.round_idx,
            n.node_id,
        ),
    )


def new_mcts_node_id(session_id: str, round_idx: int) -> str:
    """Globally unique id (``mcts_nodes.node_id`` is the table's sole primary key)."""
    return f"{session_id}:r{round_idx}:{uuid.uuid4().hex[:8]}"


def _mast_codes(record: MCTSNodeRecord) -> set[str]:
    return {code for r in record.scenario_results for code in r.mast_flags}


def _all_llm_nodes_mimas(spec: WorkflowSpec) -> bool:
    return all(n.model_tier == "mimas" for n in spec.nodes if n.operator != "DeterministicVerifier")


# --------------------------------------------------------------------------- #
# Tree-structured experience
# --------------------------------------------------------------------------- #
class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class MutationExperience(_Model):
    """One parent -> child expansion outcome (compiler-local, session-scoped)."""

    parent_id: str
    child_id: str
    mutation_name: str
    pass_rate_delta: float
    cost_delta: float
    mast_eliminated: list[str] = Field(default_factory=list)
    mast_remaining: list[str] = Field(default_factory=list)
    improved: bool


class ExperienceLedger:
    """Per-session parent -> child mutation memory (bounded, deterministic summaries)."""

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self._children: dict[str, list[MutationExperience]] = {}
        self._created_by: dict[str, MutationExperience] = {}
        self._tried: dict[str, set[str]] = {}

    def tried(self, parent_id: str) -> set[str]:
        return set(self._tried.get(parent_id, set()))

    def mark_tried(self, parent_id: str, mutation: str) -> None:
        self._tried.setdefault(parent_id, set()).add(mutation)

    def record(
        self, parent: MCTSNodeRecord, child: MCTSNodeRecord, mutation: str
    ) -> MutationExperience:
        if parent.session_id != self.session_id or child.session_id != self.session_id:
            raise ValueError("experience must stay within one compile session")
        if any(e.mutation_name == mutation for e in self._children.get(parent.node_id, [])):
            raise ValueError(f"{mutation!r} was already expanded from {parent.node_id!r}")
        before, after = _mast_codes(parent), _mast_codes(child)
        exp = MutationExperience(
            parent_id=parent.node_id,
            child_id=child.node_id,
            mutation_name=mutation,
            pass_rate_delta=child.pass_rate - parent.pass_rate,
            cost_delta=child.total_cost_usd - parent.total_cost_usd,
            mast_eliminated=sorted(before - after),
            mast_remaining=sorted(after),
            improved=child.composite_score > parent.composite_score,
        )
        self._children.setdefault(parent.node_id, []).append(exp)
        self._created_by[child.node_id] = exp
        self.mark_tried(parent.node_id, mutation)
        return exp

    def children(self, parent_id: str) -> list[MutationExperience]:
        return list(self._children.get(parent_id, []))

    def lineage(self, node_id: str) -> list[MutationExperience]:
        """Experiences on the path root -> ``node_id`` (oldest first)."""
        path: list[MutationExperience] = []
        current = self._created_by.get(node_id)
        while current is not None:
            path.append(current)
            current = self._created_by.get(current.parent_id)
        return list(reversed(path))

    def summary(self, node_id: str, limit: int = _EXPERIENCE_LIMIT) -> list[dict[str, Any]]:
        """Compact view for the expansion prompt: lineage, then this node's children."""
        rows = [("lineage", e) for e in self.lineage(node_id)]
        rows += [("sibling_trial", e) for e in self.children(node_id)]
        return [
            {
                "relation": rel,
                "mutation": e.mutation_name,
                "pass_rate_delta": round(e.pass_rate_delta, 6),
                "cost_delta_usd": round(e.cost_delta, 8),
                "mast_eliminated": e.mast_eliminated,
                "mast_remaining": e.mast_remaining,
                "improved": e.improved,
            }
            for rel, e in rows[-limit:]
        ]


# --------------------------------------------------------------------------- #
# LLM expansion
# --------------------------------------------------------------------------- #
class MutationProposal(BaseModel):
    """Titan expansion response: one catalog mutation (never raw graph JSON)."""

    model_config = ConfigDict(extra="forbid")

    mutation: str
    target_node_id: str | None = None
    rationale: str = ""


_EXPANSION_SYSTEM = (
    "You are the MAST-guided expansion policy of a workflow compiler. You may only choose ONE "
    "structural mutation from allowed_mutations; you never write workflow JSON. Prefer the "
    "mutation whose targets match the parent's observed MAST codes and policy blocks, and use "
    "the experience entries to avoid mutations that did not help. Set target_node_id only for "
    "mutations that accept one, using an id from valid_target_nodes. Respond with JSON matching "
    "the MutationProposal schema."
)


@dataclass(frozen=True)
class _Expansion:
    action: MutationAction
    result: MutationResult
    source: Literal["llm", "deterministic_fallback"]
    fallback_reason: str | None
    target_node_id: str | None


class CompileResult(_Model):
    """Return value of :meth:`MCTSOptimizer.compile` (compiler-local; nodes are as persisted)."""

    session_id: str
    status: Literal["COMPLETED"]
    best_node_id: str
    pareto_node_ids: list[str]
    nodes: list[MCTSNodeRecord]
    rounds_completed: int
    stop_reason: str
    expansion_llm_calls: int
    expansion_fallbacks: int
    expansion_cost_usd: float

    @property
    def best_node(self) -> MCTSNodeRecord:
        return next(n for n in self.nodes if n.node_id == self.best_node_id)


@dataclass
class _SessionState:
    session_id: str
    task_spec: TaskSpec
    ledger: ExperienceLedger
    nodes: list[MCTSNodeRecord]
    llm_calls: int = 0
    fallbacks: int = 0
    llm_cost: float = 0.0


# --------------------------------------------------------------------------- #
# Optimizer
# --------------------------------------------------------------------------- #
class MCTSOptimizer:
    """Asynchronous MAST-guided MCTS compile loop (Round 0 baseline + ``max_rounds``)."""

    def __init__(
        self,
        *,
        storage: Storage,
        event_bus: EventBus,
        llm: BaseLLMClient,
        evaluator: ScenarioEvaluator | Callable[[WorkflowSpec, str, str], Awaitable[RunOutcome]],
        rng: random.Random | None = None,
        max_rounds: int = 4,
        patience: int = 2,
        top_k: int = 3,
        lambda_exp: float = 0.2,
        alpha: float = 0.4,
        c_ref: float = 0.005,
        allowed_tools: Sequence[str] = (),
        api_key_override: str | None = None,
        bypass_cache: bool = False,
    ) -> None:
        if isinstance(max_rounds, bool) or not isinstance(max_rounds, int) or max_rounds < 1:
            raise ValueError("max_rounds must be an integer >= 1")
        if isinstance(patience, bool) or not isinstance(patience, int) or patience < 1:
            raise ValueError("patience must be an integer >= 1")
        compute_mixed_selection_probs([], k=top_k, lambda_exp=lambda_exp, alpha=alpha)
        if _number("c_ref", c_ref) <= 0.0:
            raise ValueError("c_ref must be > 0")
        self._storage = storage
        self._bus = event_bus
        self._llm = llm
        self._evaluator = evaluator
        self._rng = rng if rng is not None else random.Random(0)
        self._max_rounds = max_rounds
        self._patience = patience
        self._k = top_k
        self._lambda_exp = lambda_exp
        self._alpha = alpha
        self._c_ref = c_ref
        self._tools = tuple(allowed_tools)
        self._api_key = api_key_override
        self._bypass_cache = bypass_cache

    # ------------------------------------------------------------------ public API
    async def compile(self, task_spec: TaskSpec, *, session_id: str | None = None) -> CompileResult:
        """Run Round 0 + up to ``max_rounds`` expansions and persist the search tree.

        The session is created ``RUNNING``; it ends ``COMPLETED`` (with ``best_node_id`` and
        Pareto metadata) or, on any error, ``FAILED`` with a ``compile_failed`` event before the
        exception propagates.
        """
        if not task_spec.eval_scenarios:
            raise ValueError("task_spec.eval_scenarios must name at least one scenario")
        sid = session_id or f"compile-{uuid.uuid4().hex}"
        await self._storage.create_compile_session(sid, task_spec=task_spec, status="RUNNING")
        state = _SessionState(sid, task_spec, ExperienceLedger(sid), [])
        try:
            await self._bus.publish(
                sid,
                EVENT_COMPILE_STARTED,
                {
                    "task_type": task_spec.task_type,
                    "eval_scenarios": list(task_spec.eval_scenarios),
                    "max_rounds": self._max_rounds,
                    "lambda_cost": task_spec.lambda_cost,
                    "lambda_mast": task_spec.lambda_mast,
                },
            )
            return await self._run(state)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"[:_MAX_ERROR_CHARS]
            await self._storage.update_compile_session(
                sid,
                status="FAILED",
                pareto={**self._pareto_meta(state, [], 0, "failed"), "error": error},
            )
            await self._bus.publish(
                sid, EVENT_COMPILE_FAILED, {"error": error, "nodes_evaluated": len(state.nodes)}
            )
            raise

    # ------------------------------------------------------------------ loop
    async def _run(self, state: _SessionState) -> CompileResult:
        """Round 0, then expansions.

        The selection pool is built from *expandable* nodes only (at least one untried,
        applicable mutation), so the Round-0 baseline is always in the pool until every catalog
        mutation has been tried on it.
        """
        baseline_spec = build_baseline_monolithic_titan(allowed_tools=self._tools)
        baseline = await self._evaluate(
            state,
            baseline_spec,
            parent=None,
            round_idx=0,
            summary="baseline: BASELINE_MONOLITHIC_TITAN (single Titan ToolSpecialist, unverified)",
            codes=[],
        )
        pareto = await self._refresh_pareto(state)
        await self._emit_node(state, baseline, pareto, None)

        best_score = baseline.composite_score
        stale = 0
        rounds = 0
        stop_reason = "max_rounds_reached"
        for round_idx in range(1, self._max_rounds + 1):
            expandable = [
                n
                for n in state.nodes
                if eligible_mutations(n.workflow_spec, state.ledger.tried(n.node_id))
            ]
            if not expandable:
                stop_reason = "search_space_exhausted"
                break
            probs = compute_mixed_selection_probs(
                expandable, k=self._k, lambda_exp=self._lambda_exp, alpha=self._alpha
            )
            parent_id = sample_node_id(probs, self._rng)
            parent = next(n for n in state.nodes if n.node_id == parent_id)
            expansion = await self._expand(state, parent)
            state.ledger.mark_tried(parent.node_id, expansion.action.value)
            spec, summary, codes = expansion.result
            child = await self._evaluate(
                state, spec, parent=parent, round_idx=round_idx, summary=summary, codes=codes
            )
            state.ledger.record(parent, child, expansion.action.value)
            pareto = await self._refresh_pareto(state)
            await self._emit_node(
                state,
                child,
                pareto,
                {
                    "mutation": expansion.action.value,
                    "source": expansion.source,
                    "fallback_reason": expansion.fallback_reason,
                    "target_node_id": expansion.target_node_id,
                    "selection_probability": round(probs[parent_id], 6),
                },
            )
            rounds = round_idx
            if child.composite_score > best_score:
                best_score, stale = child.composite_score, 0
            else:
                stale += 1
            if (
                child.pass_rate == 1.0
                and child.mast_violation_rate == 0.0
                and _all_llm_nodes_mimas(child.workflow_spec)
            ):
                stop_reason = "converged"
                break
            if stale >= self._patience:
                stop_reason = "patience_exhausted"
                break

        pareto = await self._refresh_pareto(state)
        best = select_best_node(state.nodes)
        await self._storage.update_compile_session(
            state.session_id,
            status="COMPLETED",
            best_node_id=best.node_id,
            pareto=self._pareto_meta(state, pareto, rounds, stop_reason),
        )
        await self._bus.publish(
            state.session_id,
            EVENT_COMPILE_COMPLETED,
            {
                "best_node_id": best.node_id,
                "best_composite_score": best.composite_score,
                "pareto_node_ids": pareto,
                "rounds_completed": rounds,
                "stop_reason": stop_reason,
                "nodes_evaluated": len(state.nodes),
            },
        )
        return CompileResult(
            session_id=state.session_id,
            status="COMPLETED",
            best_node_id=best.node_id,
            pareto_node_ids=pareto,
            nodes=await self._storage.list_mcts_nodes(state.session_id),
            rounds_completed=rounds,
            stop_reason=stop_reason,
            expansion_llm_calls=state.llm_calls,
            expansion_fallbacks=state.fallbacks,
            expansion_cost_usd=state.llm_cost,
        )

    # ------------------------------------------------------------------ evaluation
    async def _evaluate(
        self,
        state: _SessionState,
        spec: WorkflowSpec,
        *,
        parent: MCTSNodeRecord | None,
        round_idx: int,
        summary: str,
        codes: list[str],
    ) -> MCTSNodeRecord:
        results: list[ScenarioEvalResult] = []
        for scenario_id in state.task_spec.eval_scenarios:
            outcome = await self._evaluator(spec, scenario_id, state.session_id)
            if not isinstance(outcome, RunOutcome):
                raise TypeError(
                    f"scenario evaluator returned {type(outcome).__name__}, expected RunOutcome"
                )
            results.append(score_outcome(scenario_id, outcome))
        pass_rate, cost, mast_rate = aggregate_results(results)
        record = MCTSNodeRecord(
            node_id=new_mcts_node_id(state.session_id, round_idx),
            session_id=state.session_id,
            parent_id=parent.node_id if parent else None,
            round_idx=round_idx,
            mutation_summary=summary,
            targeted_mast_codes=list(codes),
            workflow_spec=spec,
            pass_rate=pass_rate,
            total_cost_usd=cost,
            mast_violation_rate=mast_rate,
            composite_score=compute_composite_score(
                pass_rate,
                cost,
                mast_rate,
                lambda_cost=state.task_spec.lambda_cost,
                lambda_mast=state.task_spec.lambda_mast,
                c_ref=self._c_ref,
            ),
            scenario_results=results,
        )
        if any(n.node_id == record.node_id for n in state.nodes):  # pragma: no cover - uuid
            raise RuntimeError(f"MCTS node id collision: {record.node_id}")
        await self._storage.save_mcts_node(record)
        state.nodes.append(record)
        return record

    async def _refresh_pareto(self, state: _SessionState) -> list[str]:
        pareto = compute_pareto_frontier(state.nodes)
        await self._storage.set_pareto_optimal(state.session_id, pareto)
        flags = set(pareto)
        for node in state.nodes:
            node.is_pareto_optimal = node.node_id in flags
        return pareto

    async def _emit_node(
        self,
        state: _SessionState,
        node: MCTSNodeRecord,
        pareto: list[str],
        expansion: dict[str, Any] | None,
    ) -> None:
        await self._bus.publish(
            state.session_id,
            EVENT_MCTS_NODE_EXPANDED,
            {
                "node_id": node.node_id,
                "parent_id": node.parent_id,
                "round_idx": node.round_idx,
                "mutation_summary": node.mutation_summary,
                "targeted_mast_codes": list(node.targeted_mast_codes),
                "pass_rate": node.pass_rate,
                "total_cost_usd": node.total_cost_usd,
                "mast_violation_rate": node.mast_violation_rate,
                "composite_score": node.composite_score,
                "observed_signals": observed_signals(node),
                "is_pareto_optimal": node.node_id in pareto,
                "pareto_node_ids": list(pareto),
                "expansion": expansion,
            },
        )

    def _pareto_meta(
        self, state: _SessionState, pareto: list[str], rounds: int, stop_reason: str
    ) -> dict[str, Any]:
        by_id = {n.node_id: n for n in state.nodes}
        return {
            "pareto_node_ids": list(pareto),
            "frontier": [
                {
                    "node_id": nid,
                    "total_cost_usd": by_id[nid].total_cost_usd,
                    "pass_rate": by_id[nid].pass_rate,
                    "mast_violation_rate": by_id[nid].mast_violation_rate,
                    "composite_score": by_id[nid].composite_score,
                }
                for nid in pareto
            ],
            "rounds_completed": rounds,
            "stop_reason": stop_reason,
            "nodes_evaluated": len(state.nodes),
            "expansion_llm_calls": state.llm_calls,
            "expansion_fallbacks": state.fallbacks,
            "expansion_cost_usd": state.llm_cost,
        }

    # ------------------------------------------------------------------ expansion
    def _expansion_prompt(
        self, state: _SessionState, parent: MCTSNodeRecord, eligible: list[MutationAction]
    ) -> str:
        spec = parent.workflow_spec
        task = state.task_spec
        payload = {
            "task": {
                "task_type": task.task_type,
                "core_intent": task.core_intent,
                "constraints": list(task.constraints),
            },
            "parent": {
                "node_id": parent.node_id,
                "round_idx": parent.round_idx,
                "pass_rate": parent.pass_rate,
                "total_cost_usd": parent.total_cost_usd,
                "mast_violation_rate": parent.mast_violation_rate,
                "composite_score": parent.composite_score,
                "observed_mast_codes": sorted(_mast_codes(parent)),
                "policy_blocks": sorted(
                    {b for r in parent.scenario_results for b in r.policy_blocks}
                ),
                "scenarios": [
                    {
                        "scenario_id": r.scenario_id,
                        "passed": r.passed,
                        "mast_flags": list(r.mast_flags),
                        "policy_blocks": list(r.policy_blocks),
                        "cost_usd": r.cost_usd,
                    }
                    for r in parent.scenario_results
                ],
                "workflow": {
                    "entry_node_id": spec.entry_node_id,
                    "nodes": [
                        {
                            "id": n.id,
                            "operator": n.operator,
                            "model_tier": n.model_tier,
                            "published_artifact": n.published_artifact,
                            "subscribed_artifacts": list(n.subscribed_artifacts),
                        }
                        for n in spec.nodes
                    ],
                    "edges": [
                        {"source": e.source, "target": e.target, "condition": e.condition}
                        for e in spec.edges
                    ],
                    "governance": spec.governance.model_dump(mode="json"),
                },
            },
            "experience": state.ledger.summary(parent.node_id),
            "allowed_mutations": [
                {
                    "mutation": a.value,
                    "targets": list(MUTATION_CATALOG[a].targets),
                    "description": MUTATION_CATALOG[a].description,
                    "accepts_target_node_id": MUTATION_CATALOG[a].accepts_target,
                }
                for a in eligible
            ],
            "valid_target_nodes": [
                {"id": n.id, "operator": n.operator, "model_tier": n.model_tier}
                for n in spec.nodes
                if n.model_tier == "titan"
            ],
            "instruction": "Return exactly one mutation from allowed_mutations.",
        }
        return canonical_json(payload)

    async def _expand(self, state: _SessionState, parent: MCTSNodeRecord) -> _Expansion:
        """Ask Titan for one catalog mutation; any invalid proposal -> deterministic fallback."""
        tried = state.ledger.tried(parent.node_id)
        eligible = eligible_mutations(parent.workflow_spec, tried)
        reason: str
        try:
            call: LLMCallResult = await self._llm.generate(
                tier="titan",
                system_prompt=_EXPANSION_SYSTEM,
                user_prompt=self._expansion_prompt(state, parent, eligible),
                response_schema=MutationProposal,
                api_key_override=self._api_key,
                bypass_cache=self._bypass_cache,
            )
            state.llm_calls += 1
            state.llm_cost += call.cost_usd
            if call.parsed_output is None:
                raise ValueError("expansion returned no structured output")
            proposal = MutationProposal.model_validate(call.parsed_output)
            action = MutationAction(proposal.mutation.strip())
            if action.value in tried:
                raise ValueError(f"{action.value} was already tried for this parent")
            if action not in eligible:
                raise ValueError(f"{action.value} does not apply to this parent")
            target = (proposal.target_node_id or "").strip() or None
            result = apply_mutation(parent.workflow_spec, action, target_node_id=target)
            return _Expansion(action, result, "llm", None, target)
        except (LLMError, ValidationError, ValueError) as exc:  # MutationError is a ValueError
            reason = f"{type(exc).__name__}: {exc}"[:_MAX_ERROR_CHARS]
        state.fallbacks += 1
        action = select_deterministic_mutation(parent, tried)
        try:
            result = apply_mutation(parent.workflow_spec, action)
        except MutationError as exc:  # pragma: no cover - selection filters by applicability
            raise RuntimeError(f"deterministic fallback {action.value} failed: {exc}") from exc
        return _Expansion(action, result, "deterministic_fallback", reason, None)
