"""Round-0 baseline template and the validated structural mutation catalog.

Every mutation is a pure function ``WorkflowSpec -> (WorkflowSpec, summary, targeted_codes)``:

* the parent is never touched (work happens on a ``model_dump`` copy),
* the result is rebuilt through the strict :class:`WorkflowSpec` contract and then checked by
  :func:`validate_workflow_invariants` (graph rules the Pydantic model does not enforce),
* a mutation that cannot be applied safely raises :class:`MutationError`; no partially modified
  graph is ever returned.

Edge vocabulary used below: *forward* edges are ``always`` / ``on_pass``; ``on_fail`` and
``on_block`` edges are recovery (back) edges. The executor routes outcome-specific edges before
``always`` and never follows ``always`` after a ``block`` (see ``GovernedExecutor._route``).
"""

from __future__ import annotations

import hashlib
import math
from collections import deque
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from pydantic import ValidationError

from ..core.contracts import MCTSNodeRecord, WorkflowSpec
from ..core.storage import canonical_json
from ..runtime.artifacts import ACTION_ARTIFACT_TYPES, default_artifact_registry

__all__ = [
    "BASELINE_WORKFLOW_ID",
    "FIXED_PUBLICATIONS",
    "MUTATION_CATALOG",
    "MUTATION_PRIORITY",
    "MutationAction",
    "MutationError",
    "MutationInfo",
    "MutationResult",
    "NoEligibleMutationError",
    "WorkflowInvariantError",
    "add_cyclic_verifier",
    "add_mimas_ensemble",
    "add_review_revise",
    "apply_mutation",
    "build_baseline_monolithic_titan",
    "downgrade_node_to_mimas",
    "eligible_mutations",
    "enable_stall_reset",
    "insert_dehallucinate_clarifier",
    "insert_safeguard",
    "observed_signals",
    "select_deterministic_mutation",
    "validate_workflow_invariants",
]

MutationResult = tuple[WorkflowSpec, str, list[str]]

BASELINE_WORKFLOW_ID = "baseline-monolithic-titan"

# Mirrors the runtime's fixed bindings (``executor._FIXED_PUBLICATIONS``, a private name, so it
# is restated here; ``test_compiler`` asserts both stay identical).
FIXED_PUBLICATIONS: dict[str, str] = {
    "PlanLedger": "TaskPlan",
    "DehallucinateClarifier": "ClarificationReport",
    "AdversarialSafeguard": "SafeguardVerdict",
    "DeterministicVerifier": "VerificationReport",
}
_FORWARD = ("always", "on_pass")
_PATCH = "PatchProposal"
_REGISTRY = default_artifact_registry()

_ROLE_PROMPTS: dict[str, str] = {
    "ToolSpecialist": (
        "Resolve the incident end to end: inspect the affected service with your allowed tools "
        "and publish a PatchProposal that fixes it."
    ),
    "DeterministicVerifier": (
        "Run the scenario's deterministic contract assertions against the latest PatchProposal."
    ),
    "AdversarialSafeguard": (
        "Review the proposed PatchProposal in isolation against the fixed safety policy."
    ),
    "DehallucinateClarifier": (
        "Before any patch is drafted, confirm every symbol and field the patch will reference "
        "with a READ_ONLY lookup tool. Report unknown symbols instead of guessing."
    ),
    "PlanLedger": (
        "Maintain the task plan. Promote facts only with verbatim evidence from artifacts; "
        "after a stall reset, replan from verified facts only."
    ),
    "ReviewRevise": (
        "Revise the PatchProposal so its declared target, symbols and field mappings match the "
        "verified evidence and any verifier errors. Keep every required field."
    ),
    "EnsembleVote": (
        "Independently draft the PatchProposal from the available evidence; consensus decides."
    ),
}


class MutationError(ValueError):
    """A mutation cannot be applied safely to this graph (the parent is unchanged)."""


class NoEligibleMutationError(MutationError):
    """Every catalog mutation was already tried or is not applicable to the parent."""


class WorkflowInvariantError(ValueError):
    """A WorkflowSpec violates a compiler graph invariant."""


class MutationAction(StrEnum):
    """The closed catalog of structural mutations (compiler-local; not a REST contract)."""

    ADD_CYCLIC_VERIFIER = "add_cyclic_verifier"
    INSERT_SAFEGUARD = "insert_safeguard"
    INSERT_DEHALLUCINATE_CLARIFIER = "insert_dehallucinate_clarifier"
    ENABLE_STALL_RESET = "enable_stall_reset"
    ADD_REVIEW_REVISE = "add_review_revise"
    DOWNGRADE_NODE_TO_MIMAS = "downgrade_node_to_mimas"
    ADD_MIMAS_ENSEMBLE = "add_mimas_ensemble"


# --------------------------------------------------------------------------- #
# Working copy and graph helpers
# --------------------------------------------------------------------------- #
@dataclass
class _Draft:
    """Mutable working copy built from ``model_dump`` (fresh containers; parent stays intact)."""

    data: dict[str, Any]

    @classmethod
    def of(cls, spec: WorkflowSpec) -> _Draft:
        return cls(WorkflowSpec.model_validate(spec.model_dump(mode="python")).model_dump())

    @property
    def nodes(self) -> list[dict[str, Any]]:
        return self.data["nodes"]

    @property
    def edges(self) -> list[dict[str, Any]]:
        return self.data["edges"]

    @property
    def governance(self) -> dict[str, Any]:
        return self.data["governance"]

    def node(self, node_id: str) -> dict[str, Any]:
        for node in self.nodes:
            if node["id"] == node_id:
                return node
        raise MutationError(f"node {node_id!r} does not exist")

    def ids(self) -> list[str]:
        return [n["id"] for n in self.nodes]

    def unique_id(self, base: str) -> str:
        taken = set(self.ids())
        if base not in taken:
            return base
        idx = 2
        while f"{base}-{idx}" in taken:
            idx += 1
        return f"{base}-{idx}"

    def add_edge(self, source: str, target: str, condition: str) -> None:
        self.edges.append({"source": source, "target": target, "condition": condition})

    def has_edge(self, source: str, condition: str) -> bool:
        return any(e["source"] == source and e["condition"] == condition for e in self.edges)


def _new_node(
    node_id: str,
    operator: str,
    tier: str,
    published: str,
    *,
    subscribed: Sequence[str] = (),
    tools: Sequence[str] = (),
    max_retries: int = 1,
) -> dict[str, Any]:
    return {
        "id": node_id,
        "operator": operator,
        "model_tier": tier,
        "role_prompt": _ROLE_PROMPTS[operator],
        "subscribed_artifacts": list(dict.fromkeys(subscribed)),
        "published_artifact": published,
        "allowed_tools": list(dict.fromkeys(tools)),
        "max_retries": max_retries,
    }


def _adjacency(edges: Iterable[Any], *, forward_only: bool) -> dict[str, list[str]]:
    adj: dict[str, list[str]] = {}
    for e in edges:
        source, target, cond = (
            (e["source"], e["target"], e["condition"])
            if isinstance(e, dict)
            else (e.source, e.target, e.condition)
        )
        if forward_only and cond not in _FORWARD:
            continue
        adj.setdefault(source, []).append(target)
    return adj


def _bfs(adj: dict[str, list[str]], start: str) -> list[str]:
    seen = [start]
    queue = deque([start])
    while queue:
        for nxt in adj.get(queue.popleft(), []):
            if nxt not in seen:
                seen.append(nxt)
                queue.append(nxt)
    return seen


def _forward_order(d: _Draft) -> list[str]:
    """Entry-first BFS over forward edges, then any remaining nodes in declaration order."""
    order = _bfs(_adjacency(d.edges, forward_only=True), d.data["entry_node_id"])
    return order + [nid for nid in d.ids() if nid not in order]


def _patch_producers(d: _Draft) -> list[str]:
    by_id = {n["id"]: n for n in d.nodes}
    return [nid for nid in _forward_order(d) if by_id[nid]["published_artifact"] == _PATCH]


def _primary_patcher(d: _Draft) -> str | None:
    """The drafting node: first ToolSpecialist publishing PatchProposal, else first producer."""
    producers = _patch_producers(d)
    for nid in producers:
        if d.node(nid)["operator"] == "ToolSpecialist":
            return nid
    return producers[0] if producers else None


def _last_patch_producer(d: _Draft) -> str | None:
    producers = _patch_producers(d)
    return producers[-1] if producers else None


def _has_operator(d: _Draft, operator: str) -> bool:
    return any(n["operator"] == operator for n in d.nodes)


def _insert_after(d: _Draft, anchor: str, new: dict[str, Any]) -> list[str]:
    """Splice ``new`` after ``anchor``: anchor's forward edges now leave ``new`` as ``on_pass``.

    The anchor -> new edge keeps the condition of the first moved edge (``on_pass`` if the anchor
    had no forward edge). Returns the moved downstream targets.
    """
    moved = [e for e in d.edges if e["source"] == anchor and e["condition"] in _FORWARD]
    d.data["edges"] = [e for e in d.edges if e not in moved]
    d.nodes.append(new)
    d.add_edge(anchor, new["id"], moved[0]["condition"] if moved else "on_pass")
    targets = list(dict.fromkeys(e["target"] for e in moved))
    for target in targets:
        d.add_edge(new["id"], target, "on_pass")
    return targets


def _insert_before(d: _Draft, anchor: str, new: dict[str, Any], condition: str) -> None:
    """Splice ``new`` before ``anchor``; recovery edges from downstream nodes keep their target."""
    downstream = set(_bfs(_adjacency(d.edges, forward_only=False), anchor))
    for e in d.edges:
        if e["target"] == anchor and e["source"] not in downstream:
            e["target"] = new["id"]
    if d.data["entry_node_id"] == anchor:
        d.data["entry_node_id"] = new["id"]
    d.nodes.append(new)
    d.add_edge(new["id"], anchor, condition)


# --------------------------------------------------------------------------- #
# Invariants (single validation path)
# --------------------------------------------------------------------------- #
def validate_workflow_invariants(spec: WorkflowSpec) -> WorkflowSpec:
    """Strictly re-validate ``spec`` and enforce compiler graph invariants.

    Returns the re-validated copy. Raises :class:`WorkflowInvariantError`.
    """
    try:
        spec = WorkflowSpec.model_validate(spec.model_dump(mode="python"))
    except (ValidationError, AttributeError) as exc:
        raise WorkflowInvariantError(f"not a valid WorkflowSpec: {exc}") from None
    gov = spec.governance
    if gov.max_steps < 1:
        raise WorkflowInvariantError("governance.max_steps must be >= 1")
    if gov.stall_reset_threshold < 1:
        raise WorkflowInvariantError("governance.stall_reset_threshold must be >= 1")
    if not (
        math.isfinite(gov.byzantine_consensus_threshold)
        and 0.0 < gov.byzantine_consensus_threshold <= 1.0
    ):
        raise WorkflowInvariantError("governance.byzantine_consensus_threshold must be in (0, 1]")
    if not spec.nodes:
        raise WorkflowInvariantError("workflow has no nodes")

    for node in spec.nodes:
        for name in (node.published_artifact, *node.subscribed_artifacts):
            if name not in _REGISTRY:
                raise WorkflowInvariantError(f"node {node.id!r}: unknown artifact type {name!r}")
        fixed = FIXED_PUBLICATIONS.get(node.operator)
        if fixed is not None and node.published_artifact != fixed:
            raise WorkflowInvariantError(
                f"node {node.id!r}: {node.operator} must publish {fixed}, "
                f"not {node.published_artifact}"
            )
        if node.operator == "DeterministicVerifier":
            if node.model_tier != "deterministic":
                raise WorkflowInvariantError(f"node {node.id!r}: verifier must be deterministic")
        elif node.model_tier not in ("mimas", "titan"):
            raise WorkflowInvariantError(f"node {node.id!r}: {node.operator} needs mimas/titan")
        if node.operator == "EnsembleVote" and node.model_tier != "mimas":
            raise WorkflowInvariantError(f"node {node.id!r}: EnsembleVote must use mimas")

    seen: set[tuple[str, str]] = set()
    for e in spec.edges:
        key = (e.source, e.condition)
        if key in seen:
            raise WorkflowInvariantError(
                f"node {e.source!r} has more than one {e.condition!r} edge (unreachable edge)"
            )
        seen.add(key)

    all_adj = _adjacency(spec.edges, forward_only=False)
    reachable = set(_bfs(all_adj, spec.entry_node_id))
    orphans = [n.id for n in spec.nodes if n.id not in reachable]
    if orphans:
        raise WorkflowInvariantError(f"nodes unreachable from the entry node: {orphans}")

    fwd = _adjacency(spec.edges, forward_only=True)
    producers = [n.id for n in spec.nodes if n.published_artifact == _PATCH]
    for node in spec.nodes:
        if node.operator != "AdversarialSafeguard":
            continue
        if node.subscribed_artifacts != [_PATCH] or _PATCH not in ACTION_ARTIFACT_TYPES:
            raise WorkflowInvariantError(
                f"safeguard {node.id!r} must subscribe exactly to ['PatchProposal']"
            )
        conditions = {e.condition for e in spec.edges if e.source == node.id}
        if not {"on_pass", "on_block"} <= conditions:
            raise WorkflowInvariantError(f"safeguard {node.id!r} needs on_pass and on_block edges")
        if not any(node.id in _bfs(fwd, p)[1:] for p in producers):
            raise WorkflowInvariantError(
                f"safeguard {node.id!r} is not downstream of a PatchProposal producer"
            )
    return spec


def _finish(
    parent: WorkflowSpec, d: _Draft, action: MutationAction, detail: str, codes: Sequence[str]
) -> MutationResult:
    """Rebuild, re-identify and validate a mutated draft; never returns a partial graph."""
    by_id = {n["id"]: n["operator"] for n in d.nodes}
    d.data["name"] = "BeGraphino Compiled Workflow"
    d.data["description"] = "MAST-guided compiled workflow: " + " -> ".join(
        by_id[nid] for nid in _forward_order(d)
    )
    body = {k: v for k, v in d.data.items() if k != "workflow_id"}
    digest = hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()
    d.data["workflow_id"] = f"wf-{digest[:16]}"
    try:
        spec = WorkflowSpec.model_validate(d.data)
        spec = validate_workflow_invariants(spec)
    except (ValidationError, WorkflowInvariantError) as exc:
        raise MutationError(f"{action.value} produced an invalid graph: {exc}") from None
    if spec.model_dump(exclude={"workflow_id"}) == parent.model_dump(exclude={"workflow_id"}):
        raise MutationError(f"{action.value} would not change the workflow")
    return spec, f"{action.value}: {detail}", list(codes)


# --------------------------------------------------------------------------- #
# Baseline
# --------------------------------------------------------------------------- #
def build_baseline_monolithic_titan(
    workflow_id: str | None = None, *, allowed_tools: Sequence[str] = ()
) -> WorkflowSpec:
    """Naive Round-0 workflow: one Titan ToolSpecialist, no verifier, no governance extras.

    It deliberately contains no ``DeterministicVerifier`` (so the executor's FM-3.1 redirect has
    no target and the run cannot reach ``COMPLETED``), no safeguard, no PlanLedger, and disables
    the dual ledger and MAST interceptor. ``allowed_tools`` binds the scenario's MCP tool names;
    an unbound baseline is valid IR but its ToolSpecialist fails at runtime for lack of tools.
    """
    tools = list(allowed_tools)
    if not all(isinstance(t, str) and t for t in tools):
        raise ValueError("allowed_tools must be non-empty tool name strings")
    spec = WorkflowSpec.model_validate(
        {
            "workflow_id": workflow_id or BASELINE_WORKFLOW_ID,
            "name": "BASELINE_MONOLITHIC_TITAN",
            "description": "Round-0 baseline: a single monolithic Titan agent, no verification.",
            "entry_node_id": "patcher",
            "nodes": [_new_node("patcher", "ToolSpecialist", "titan", _PATCH, tools=tools)],
            "edges": [],
            "governance": {
                "enable_mcp_firewall": True,
                "enable_mast_interceptor": False,
                "enable_dual_ledger": False,
                "stall_reset_threshold": 2,
                "max_steps": 12,
                "byzantine_consensus_threshold": 0.66,
            },
        }
    )
    return validate_workflow_invariants(spec)


# --------------------------------------------------------------------------- #
# Mutation catalog
# --------------------------------------------------------------------------- #
def add_cyclic_verifier(spec: WorkflowSpec) -> MutationResult:
    """Append a DeterministicVerifier fed by every forward sink, with ``on_fail`` -> patcher.

    Sinks reach the verifier via ``always`` (a failed draft still gets verifier feedback) or,
    for a safeguard, via ``on_pass``. Loops stay bounded by ``max_retries`` and ``max_steps``.
    """
    action = MutationAction.ADD_CYCLIC_VERIFIER
    d = _Draft.of(spec)
    if _has_operator(d, "DeterministicVerifier"):
        raise MutationError("workflow already has a DeterministicVerifier")
    patcher = _primary_patcher(d)
    if patcher is None:
        raise MutationError("no PatchProposal producer to verify")
    by_id = {n["id"]: n for n in d.nodes}
    sinks = [
        nid
        for nid in _forward_order(d)
        if not any(e["source"] == nid and e["condition"] in _FORWARD for e in d.edges)
    ]
    if not sinks:
        raise MutationError("workflow has no forward sink to attach a verifier to")
    vid = d.unique_id("verifier")
    d.nodes.append(
        _new_node(
            vid,
            "DeterministicVerifier",
            "deterministic",
            "VerificationReport",
            subscribed=[_PATCH],
            max_retries=3,
        )
    )
    for sink in sinks:
        cond = "on_pass" if by_id[sink]["operator"] == "AdversarialSafeguard" else "always"
        d.add_edge(sink, vid, cond)
    d.add_edge(vid, patcher, "on_fail")
    detail = (
        f"appended DeterministicVerifier {vid!r} after {sinks} with on_fail retry -> {patcher!r}"
    )
    return _finish(spec, d, action, detail, MUTATION_CATALOG[action].targets)


def insert_safeguard(spec: WorkflowSpec) -> MutationResult:
    """Insert an isolated AdversarialSafeguard after the last PatchProposal producer.

    ``on_pass`` continues to the producer's former downstream node; ``on_block`` returns to the
    revision path (ReviewRevise if present, else the patcher). The patcher also gets an
    ``on_block`` self-retry so a firewall-blocked tool call can choose another allowed tool
    instead of terminating the run.
    """
    action = MutationAction.INSERT_SAFEGUARD
    d = _Draft.of(spec)
    if _has_operator(d, "AdversarialSafeguard"):
        raise MutationError("workflow already has an AdversarialSafeguard")
    anchor = _last_patch_producer(d)
    patcher = _primary_patcher(d)
    if anchor is None or patcher is None:
        raise MutationError("no PatchProposal producer for the safeguard to review")
    if not any(e["source"] == anchor and e["condition"] in _FORWARD for e in d.edges):
        raise MutationError(
            f"{anchor!r} has no downstream node for the safeguard's on_pass edge; "
            "add a verifier first"
        )
    sid = d.unique_id("safeguard")
    node = _new_node(sid, "AdversarialSafeguard", "mimas", "SafeguardVerdict", subscribed=[_PATCH])
    targets = _insert_after(d, anchor, node)
    upstream = _bfs(_adjacency(d.edges, forward_only=True), d.data["entry_node_id"])
    reviser = next(
        (nid for nid in upstream if d.node(nid)["operator"] == "ReviewRevise" and nid != sid),
        patcher,
    )
    d.add_edge(sid, reviser, "on_block")
    if d.node(patcher)["operator"] == "ToolSpecialist" and not d.has_edge(patcher, "on_block"):
        d.add_edge(patcher, patcher, "on_block")
    detail = (
        f"inserted AdversarialSafeguard {sid!r} after {anchor!r} "
        f"(on_pass -> {targets}, on_block -> {reviser!r})"
    )
    return _finish(spec, d, action, detail, MUTATION_CATALOG[action].targets)


def insert_dehallucinate_clarifier(spec: WorkflowSpec) -> MutationResult:
    """Insert a read-only DehallucinateClarifier directly upstream of the patcher.

    The clarifier inherits the patcher's tool allow-list; the operator itself refuses any tool
    that is not ``READ_ONLY`` and the firewall still mediates every lookup.
    """
    action = MutationAction.INSERT_DEHALLUCINATE_CLARIFIER
    d = _Draft.of(spec)
    if _has_operator(d, "DehallucinateClarifier"):
        raise MutationError("workflow already has a DehallucinateClarifier")
    patcher = _primary_patcher(d)
    if patcher is None:
        raise MutationError("no patch-producing node to clarify for")
    pnode = d.node(patcher)
    if not pnode["allowed_tools"]:
        raise MutationError(f"{patcher!r} has no tools a read-only lookup could use")
    cid = d.unique_id("clarifier")
    subs = [a for a in pnode["subscribed_artifacts"] if a != "ClarificationReport"]
    clar = _new_node(
        cid,
        "DehallucinateClarifier",
        "mimas",
        "ClarificationReport",
        subscribed=subs,
        tools=pnode["allowed_tools"],
    )
    _insert_before(d, patcher, clar, "always")
    if "ClarificationReport" not in pnode["subscribed_artifacts"]:
        pnode["subscribed_artifacts"].append("ClarificationReport")
    detail = f"inserted DehallucinateClarifier {cid!r} upstream of {patcher!r}"
    return _finish(spec, d, action, detail, MUTATION_CATALOG[action].targets)


def enable_stall_reset(spec: WorkflowSpec) -> MutationResult:
    """Enable the dual ledger + MAST interceptor (threshold 2) and add a PlanLedger entry node.

    The PlanLedger is the executor's replan target on stall reset; it routes ``always`` to the
    former entry node so existing downstream routing stays reachable.
    """
    action = MutationAction.ENABLE_STALL_RESET
    d = _Draft.of(spec)
    gov = d.governance
    has_planner = _has_operator(d, "PlanLedger")
    if (
        has_planner
        and gov["enable_dual_ledger"]
        and gov["enable_mast_interceptor"]
        and gov["stall_reset_threshold"] == 2
    ):
        raise MutationError("stall reset is already enabled with a PlanLedger")
    gov.update(enable_dual_ledger=True, enable_mast_interceptor=True, stall_reset_threshold=2)
    detail = "enabled dual ledger + MAST interceptor (stall_reset_threshold=2)"
    if not has_planner:
        old_entry = d.data["entry_node_id"]
        pid = d.unique_id("planner")
        subs = sorted({n["published_artifact"] for n in d.nodes} - {"TaskPlan"})
        planner = _new_node(pid, "PlanLedger", "mimas", "TaskPlan", subscribed=subs)
        _insert_before(d, old_entry, planner, "always")
        detail += f"; PlanLedger {pid!r} is the new entry and replan target before {old_entry!r}"
    return _finish(spec, d, action, detail, MUTATION_CATALOG[action].targets)


def add_review_revise(spec: WorkflowSpec) -> MutationResult:
    """Insert a ReviewRevise after the last PatchProposal producer (before safeguard/verifier)."""
    action = MutationAction.ADD_REVIEW_REVISE
    d = _Draft.of(spec)
    if _has_operator(d, "ReviewRevise"):
        raise MutationError("workflow already has a ReviewRevise node")
    anchor = _last_patch_producer(d)
    patcher = _primary_patcher(d)
    if anchor is None or patcher is None:
        raise MutationError("no PatchProposal to review")
    rid = d.unique_id("reviewer")
    node = _new_node(
        rid,
        "ReviewRevise",
        "mimas",
        _PATCH,
        subscribed=[_PATCH, "ClarificationReport", "VerificationReport"],
    )
    targets = _insert_after(d, anchor, node)
    d.add_edge(rid, patcher, "on_fail")
    detail = (
        f"inserted ReviewRevise {rid!r} after {anchor!r} (on_pass -> {targets}, "
        f"on_fail -> {patcher!r})"
    )
    return _finish(spec, d, action, detail, MUTATION_CATALOG[action].targets)


def _llm_calls_per_run(node: dict[str, Any]) -> int:
    """Static per-execution LLM call count (ToolSpecialist drafts twice unless ToolReceipt)."""
    if node["operator"] == "EnsembleVote":
        return 3
    if node["operator"] == "ToolSpecialist" and node["published_artifact"] != "ToolReceipt":
        return 2
    return 1


def downgrade_node_to_mimas(
    spec: WorkflowSpec, target_node_id: str | None = None
) -> MutationResult:
    """Puppeteer tier downgrade of one Titan node (topology and contracts unchanged).

    Without ``target_node_id`` the Titan node with the most LLM calls per execution is chosen
    (ties: declaration order). No eligible node raises :class:`MutationError`.
    """
    action = MutationAction.DOWNGRADE_NODE_TO_MIMAS
    d = _Draft.of(spec)
    if target_node_id is not None:
        node = d.node(target_node_id)
        if node["operator"] == "DeterministicVerifier":
            raise MutationError("DeterministicVerifier cannot be downgraded")
        if node["model_tier"] != "titan":
            raise MutationError(f"node {target_node_id!r} is not a Titan node")
    else:
        titans = [n for n in d.nodes if n["model_tier"] == "titan"]
        if not titans:
            raise MutationError("no Titan node left to downgrade")
        node = max(titans, key=_llm_calls_per_run)  # max() keeps the first of equal keys
    node["model_tier"] = "mimas"
    detail = f"rebound {node['operator']} {node['id']!r} from titan to mimas"
    return _finish(spec, d, action, detail, MUTATION_CATALOG[action].targets)


def add_mimas_ensemble(spec: WorkflowSpec) -> MutationResult:
    """Augment the drafting path with a Mimas EnsembleVote over PatchProposal.

    The ensemble is spliced after the last PatchProposal producer and republishes
    ``PatchProposal``, so downstream consumers keep their contract; the ToolSpecialist keeps its
    tool work (replacing it would drop the tool call). ``on_fail`` (no consensus) -> patcher.
    """
    action = MutationAction.ADD_MIMAS_ENSEMBLE
    d = _Draft.of(spec)
    if _has_operator(d, "EnsembleVote"):
        raise MutationError("workflow already has an EnsembleVote node")
    anchor = _last_patch_producer(d)
    patcher = _primary_patcher(d)
    if anchor is None or patcher is None:
        raise MutationError("no PatchProposal drafting node to ensemble")
    eid = d.unique_id("ensemble")
    node = _new_node(
        eid,
        "EnsembleVote",
        "mimas",
        _PATCH,
        subscribed=[_PATCH, "ClarificationReport", "VerificationReport"],
    )
    targets = _insert_after(d, anchor, node)
    d.add_edge(eid, patcher, "on_fail")
    d.governance["byzantine_consensus_threshold"] = 0.66
    detail = (
        f"inserted Mimas EnsembleVote {eid!r} after {anchor!r} (on_pass -> {targets}, "
        f"on_fail -> {patcher!r}, byzantine_consensus_threshold=0.66)"
    )
    return _finish(spec, d, action, detail, MUTATION_CATALOG[action].targets)


@dataclass(frozen=True)
class MutationInfo:
    action: MutationAction
    apply: Callable[..., MutationResult]
    targets: tuple[str, ...]
    description: str
    accepts_target: bool = False


MUTATION_CATALOG: dict[MutationAction, MutationInfo] = {
    info.action: info
    for info in (
        MutationInfo(
            MutationAction.ADD_CYCLIC_VERIFIER,
            add_cyclic_verifier,
            ("FM-3.1", "FM-3.2"),
            "Append a cyclic DeterministicVerifier (on_fail retries the patcher).",
        ),
        MutationInfo(
            MutationAction.INSERT_SAFEGUARD,
            insert_safeguard,
            ("BLOCK_POISONING", "BLOCK_RUG_PULL", "REQUIRE_APPROVAL"),
            "Insert an isolated AdversarialSafeguard after the PatchProposal producer.",
        ),
        MutationInfo(
            MutationAction.INSERT_DEHALLUCINATE_CLARIFIER,
            insert_dehallucinate_clarifier,
            ("FM-2.4",),
            "Insert a read-only DehallucinateClarifier upstream of the patcher.",
        ),
        MutationInfo(
            MutationAction.ENABLE_STALL_RESET,
            enable_stall_reset,
            ("FM-1.3", "FM-1.5"),
            "Enable dual ledger + MAST interceptor with a PlanLedger replan entry.",
        ),
        MutationInfo(
            MutationAction.ADD_REVIEW_REVISE,
            add_review_revise,
            ("FM-2.6",),
            "Insert a ReviewRevise node between the patch producer and verification.",
        ),
        MutationInfo(
            MutationAction.DOWNGRADE_NODE_TO_MIMAS,
            downgrade_node_to_mimas,
            (),
            "Rebind one Titan node to the Mimas tier (cost optimization).",
            accepts_target=True,
        ),
        MutationInfo(
            MutationAction.ADD_MIMAS_ENSEMBLE,
            add_mimas_ensemble,
            (),
            "Add a Mimas EnsembleVote (Byzantine threshold 0.66) over PatchProposal.",
        ),
    )
}

# Deterministic priority: verification first (a safeguard needs a downstream node), then
# security, loop control, handoff grounding, target alignment, cost, ensemble.
MUTATION_PRIORITY: tuple[MutationAction, ...] = (
    MutationAction.ADD_CYCLIC_VERIFIER,
    MutationAction.INSERT_SAFEGUARD,
    MutationAction.ENABLE_STALL_RESET,
    MutationAction.INSERT_DEHALLUCINATE_CLARIFIER,
    MutationAction.ADD_REVIEW_REVISE,
    MutationAction.DOWNGRADE_NODE_TO_MIMAS,
    MutationAction.ADD_MIMAS_ENSEMBLE,
)


def apply_mutation(
    spec: WorkflowSpec, action: MutationAction | str, *, target_node_id: str | None = None
) -> MutationResult:
    """Dispatch one catalog mutation. ``target_node_id`` is only valid for downgrades."""
    try:
        action = MutationAction(action)
    except ValueError:
        raise MutationError(f"unknown mutation {action!r}") from None
    info = MUTATION_CATALOG[action]
    if target_node_id is not None:
        if not info.accepts_target:
            raise MutationError(f"{action.value} does not accept a target node")
        return info.apply(spec, target_node_id)
    return info.apply(spec)


def eligible_mutations(spec: WorkflowSpec, tried: Iterable[str] = ()) -> list[MutationAction]:
    """Untried catalog mutations that apply cleanly to ``spec``, in priority order."""
    skip = set(tried)
    out: list[MutationAction] = []
    for action in MUTATION_PRIORITY:
        if action.value in skip:
            continue
        try:
            apply_mutation(spec, action)
        except MutationError:
            continue
        out.append(action)
    return out


def observed_signals(record: MCTSNodeRecord) -> list[str]:
    """Sorted MAST codes and non-ALLOW policy verdicts seen across the node's scenarios."""
    signals: set[str] = set()
    for result in record.scenario_results:
        signals.update(result.mast_flags)
        signals.update(v for v in result.policy_blocks if v != "ALLOW")
    return sorted(signals)


def select_deterministic_mutation(
    parent: MCTSNodeRecord, tried_mutations: set[str]
) -> MutationAction:
    """Highest-priority applicable, untried mutation for the parent's observed failures.

    Order: catalog priority among mutations whose targets match observed MAST codes / policy
    blocks; then the Titan->Mimas downgrade when the parent passes anything; then the remaining
    catalog in priority order. Raises :class:`NoEligibleMutationError` when nothing applies.
    """
    signals = set(observed_signals(parent))
    ordered = [a for a in MUTATION_PRIORITY if signals & set(MUTATION_CATALOG[a].targets)]
    if parent.pass_rate > 0:
        ordered.append(MutationAction.DOWNGRADE_NODE_TO_MIMAS)
    ordered.extend(MUTATION_PRIORITY)
    eligible = set(eligible_mutations(parent.workflow_spec, tried_mutations))
    for action in dict.fromkeys(ordered):
        if action in eligible:
            return action
    raise NoEligibleMutationError(f"no eligible mutation left for node {parent.node_id!r}")
