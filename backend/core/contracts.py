"""Canonical typed contracts, mirroring ``docs/02-data-and-api-contracts.md``.

Field names, types and defaults follow the document exactly. All models forbid
unknown fields and validate strictly (no silent coercion such as ``"1"`` -> ``1``).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# --------------------------------------------------------------------------- #
# 1. Core enums (documented as Literal aliases)
# --------------------------------------------------------------------------- #
ModelTier = Literal["mimas", "titan", "deterministic"]
OperatorType = Literal[
    "PlanLedger",
    "ToolSpecialist",
    "DehallucinateClarifier",
    "ReviewRevise",
    "AdversarialSafeguard",
    "EnsembleVote",
    "DeterministicVerifier",
]
ReversibilityTier = Literal["READ_ONLY", "REVERSIBLE_WRITE", "IRREVERSIBLE_WRITE"]
PolicyVerdict = Literal[
    "ALLOW",
    "BLOCK_RUG_PULL",
    "BLOCK_POISONING",
    "BLOCK_SHADOWING",
    "REQUIRE_APPROVAL",
    "DENIED_BY_HUMAN",
]
MASTCode = Literal["FM-1.3", "FM-1.5", "FM-2.4", "FM-2.6", "FM-3.1", "FM-3.2"]
RunStatus = Literal["PENDING", "RUNNING", "AWAITING_APPROVAL", "COMPLETED", "FAILED", "BLOCKED"]


class _Contract(BaseModel):
    """Base for all contracts: strict, no extra fields, assignment re-validated."""

    model_config = ConfigDict(extra="forbid", strict=True, validate_assignment=True)


# --------------------------------------------------------------------------- #
# 2. Typed Workflow IR
# --------------------------------------------------------------------------- #
class WorkflowNode(_Contract):
    id: str
    operator: OperatorType
    model_tier: ModelTier
    role_prompt: str
    subscribed_artifacts: list[str] = Field(default_factory=list)
    published_artifact: str
    allowed_tools: list[str] = Field(default_factory=list)
    max_retries: int = Field(default=1, ge=1, le=3)


class WorkflowEdge(_Contract):
    source: str
    target: str
    condition: Literal["always", "on_pass", "on_fail", "on_block"] = "always"


class WorkflowGovernanceConfig(_Contract):
    enable_mcp_firewall: bool = True
    enable_mast_interceptor: bool = True
    enable_dual_ledger: bool = True
    stall_reset_threshold: int = 2
    max_steps: int = 12
    byzantine_consensus_threshold: float = 0.66


class WorkflowSpec(_Contract):
    workflow_id: str
    name: str
    version: str = "1.0.0"
    description: str
    entry_node_id: str
    nodes: list[WorkflowNode]
    edges: list[WorkflowEdge]
    governance: WorkflowGovernanceConfig = Field(default_factory=WorkflowGovernanceConfig)

    @model_validator(mode="after")
    def _check_graph_references(self) -> WorkflowSpec:
        """Structural integrity: unique node ids; entry node and edge endpoints exist."""
        ids = [node.id for node in self.nodes]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate node ids in WorkflowSpec.nodes")
        known = set(ids)
        if self.entry_node_id not in known:
            raise ValueError(f"entry_node_id {self.entry_node_id!r} is not a node id")
        for edge in self.edges:
            if edge.source not in known or edge.target not in known:
                raise ValueError(f"edge {edge.source!r}->{edge.target!r} references unknown node")
        return self


# --------------------------------------------------------------------------- #
# 3. Compiler, runtime, firewall, LLM & A2A models
# --------------------------------------------------------------------------- #
class TaskSpec(_Contract):
    raw_query: str
    task_type: str
    core_intent: str
    constraints: list[str]
    eval_scenarios: list[str]
    lambda_cost: float = 0.15
    lambda_mast: float = 0.25


class ScenarioEvalResult(_Contract):
    scenario_id: str
    run_id: str
    passed: bool
    assertions_passed: int
    assertions_total: int
    cost_usd: float
    total_tokens: int
    latency_ms: float
    mast_flags: list[MASTCode]
    policy_blocks: list[PolicyVerdict]


class MCTSNodeRecord(_Contract):
    node_id: str
    session_id: str
    parent_id: str | None = None
    round_idx: int
    mutation_summary: str
    targeted_mast_codes: list[str] = Field(default_factory=list)
    workflow_spec: WorkflowSpec
    pass_rate: float
    total_cost_usd: float
    mast_violation_rate: float
    composite_score: float
    is_pareto_optimal: bool = False
    scenario_results: list[ScenarioEvalResult] = Field(default_factory=list)


class TaskLedger(_Contract):
    verified_facts: list[str] = Field(default_factory=list)
    unknowns_to_check: list[str] = Field(default_factory=list)
    plan_steps: list[str] = Field(default_factory=list)
    replan_count: int = 0


class ProgressLedger(_Contract):
    current_node_id: str | None = None
    step_count: int = 0
    stall_count: int = 0
    verifier_passed: bool = False
    last_error: str | None = None
    active_grounding_hints: list[str] = Field(default_factory=list)


class EvidenceEntry(_Contract):
    step_idx: int
    timestamp: str
    node_id: str
    operator_type: str
    model_used: str
    tokens_in: int
    tokens_out: int
    cost_usd: float
    latency_ms: float
    tool_name: str | None = None
    tool_hash: str | None = None
    policy_verdict: PolicyVerdict | None = None
    mast_flags: list[MASTCode] = Field(default_factory=list)
    payload_summary: str
    prev_hash: str
    entry_hash: str


class MCPToolDescriptor(_Contract):
    namespace: str
    name: str
    version: str
    description: str
    reversibility: ReversibilityTier
    input_schema: dict
    manifest_sha256: str


class ToolExecutionResult(_Contract):
    tool_name: str
    allowed: bool
    policy_verdict: PolicyVerdict
    tool_hash: str
    output: dict | None = None
    error: str | None = None
    latency_ms: float = 0.0


class LLMCallResult(_Contract):
    """Result of one LLM call.

    ``tokens_in``/``tokens_out`` are ``int`` in the canonical contract (not Optional);
    ``0`` means "provider reported no usage" and is never a fabricated estimate.
    """

    model_used: str
    tier: ModelTier
    parsed_output: dict | None = None
    raw_text: str
    tokens_in: int
    tokens_out: int
    cost_usd: float
    latency_ms: float
    cache_hit: bool = False
    fallback_used: bool = False


class AgentSkill(_Contract):
    id: str
    name: str
    description: str
    input_modes: list[str] = Field(default_factory=lambda: ["application/json"])
    output_modes: list[str] = Field(default_factory=lambda: ["application/json"])


class AgentCard(_Contract):
    name: str
    description: str
    version: str
    url: str
    capabilities: dict
    skills: list[AgentSkill]
    authentication: dict


# --------------------------------------------------------------------------- #
# 4. API request & response DTOs
# --------------------------------------------------------------------------- #
class CompileStartRequest(_Contract):
    raw_query: str
    eval_scenarios: list[str] = Field(default_factory=list)
    rounds: int = Field(default=4, ge=1, le=8)
    lambda_cost: float = 0.15
    lambda_mast: float = 0.25
    bypass_cache: bool = False


class RunExecuteRequest(_Contract):
    workflow_id: str | None = None
    workflow_spec: WorkflowSpec | None = None
    scenario_id: str
    mode: Literal["governed", "baseline"] = "governed"
    bypass_cache: bool = False


class ApprovalRequest(_Contract):
    approved: bool
    reviewer: str = "operator"
    reason: str | None = None


class ChaosConfig(_Contract):
    webhook_drift: bool = False
    mcp_rug_pull: bool = False
    mcp_poisoning: bool = False
    retry_storm_429: bool = False
    iam_regression: bool = False


class EvidenceChainResponse(_Contract):
    run_id: str
    chain_valid: bool
    entry_count: int
    entries: list[EvidenceEntry] = Field(default_factory=list)


class ExportBundleResponse(_Contract):
    session_id: str
    node_id: str
    workflow_spec: WorkflowSpec
    python_source: str
    agent_card: AgentCard


class A2ATaskRequest(_Contract):
    jsonrpc: Literal["2.0"] = "2.0"
    id: str | int
    method: str = "tasks/send"
    params: dict = Field(default_factory=dict)


class A2ATaskResponse(_Contract):
    jsonrpc: Literal["2.0"] = "2.0"
    id: str | int
    result: dict | None = None
    error: dict | None = None
