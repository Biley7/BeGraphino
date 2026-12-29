# BeGraphino — Data & API Contracts (Single Source of Truth)

All core models live in `backend/core/contracts.py` using **Pydantic v2** (`_Contract` base with `ConfigDict(extra="forbid", strict=True, validate_assignment=True)` — unknown fields are rejected and silent type coercion such as `"1" -> 1` is disabled). Runtime-internal contracts live in `backend/runtime/` (see Section 7).

## 1. Core Enums

- `ModelTier = Literal["mimas", "titan", "deterministic"]`
- `OperatorType = Literal["PlanLedger", "ToolSpecialist", "DehallucinateClarifier", "ReviewRevise", "AdversarialSafeguard", "EnsembleVote", "DeterministicVerifier"]`
- `ReversibilityTier = Literal["READ_ONLY", "REVERSIBLE_WRITE", "IRREVERSIBLE_WRITE"]`
- `PolicyVerdict = Literal["ALLOW", "BLOCK_RUG_PULL", "BLOCK_POISONING", "BLOCK_SHADOWING", "REQUIRE_APPROVAL", "DENIED_BY_HUMAN"]`
- `MASTCode = Literal["FM-1.3", "FM-1.5", "FM-2.4", "FM-2.6", "FM-3.1", "FM-3.2"]`
- `RunStatus = Literal["PENDING", "RUNNING", "AWAITING_APPROVAL", "COMPLETED", "FAILED", "BLOCKED"]`

---

## 2. Typed Workflow IR (`WorkflowSpec`)

```python
from typing import Literal, Optional
from pydantic import BaseModel, Field


class WorkflowNode(BaseModel):
    id: str
    operator: OperatorType
    model_tier: ModelTier
    role_prompt: str
    subscribed_artifacts: list[str] = Field(default_factory=list)
    published_artifact: str
    allowed_tools: list[str] = Field(default_factory=list)
    max_retries: int = Field(default=1, ge=1, le=3)


class WorkflowEdge(BaseModel):
    source: str
    target: str
    condition: Literal["always", "on_pass", "on_fail", "on_block"] = "always"


class WorkflowGovernanceConfig(BaseModel):
    enable_mcp_firewall: bool = True
    enable_mast_interceptor: bool = True
    enable_dual_ledger: bool = True
    stall_reset_threshold: int = 2
    max_steps: int = 12
    byzantine_consensus_threshold: float = 0.66


class WorkflowSpec(BaseModel):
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
```

### 2.1 Implemented Validation, Routing, Retry & Governance Semantics

- **`WorkflowSpec` Structural Validators (`_check_graph_references`):**
  1. Rejects duplicate node IDs in `nodes` (`ValueError("duplicate node ids in WorkflowSpec.nodes")`).
  2. Rejects an unknown `entry_node_id` not present in `nodes`.
  3. Rejects any `WorkflowEdge` whose `source` or `target` references an unknown node ID.
- **Runtime Preflight Checks (`GovernedExecutor._check_spec`, raises `WorkflowRuntimeError`):**
  - Every `node.operator` must exist in the executor's operator registry; LLM operators (`PlanLedger`, `ToolSpecialist`, `DehallucinateClarifier`, `ReviewRevise`, `AdversarialSafeguard`, `EnsembleVote`) cannot use `model_tier="deterministic"`.
  - Every `published_artifact` and `subscribed_artifacts` name must exist in `ArtifactRegistry`.
  - Fixed publication bindings: `PlanLedger -> TaskPlan`, `DehallucinateClarifier -> ClarificationReport`, `AdversarialSafeguard -> SafeguardVerdict`, `DeterministicVerifier -> VerificationReport`.
- **Fail-Closed Firewall (`WorkflowGovernanceConfig.enable_mcp_firewall`):**
  - `SignedMCPFirewall` is intentionally **fail-closed**: `enable_mcp_firewall=False` is ignored at runtime so tool mediation cannot be silently bypassed. Round-0 baseline workflows still fail `mcp_poison` cleanly as `BLOCKED` because they lack `on_block` recovery edges and `AdversarialSafeguard`.
- **Edge Routing Precedence (`GovernedExecutor._route`):**
  - Outgoing edges for `source` are scanned in declaration order.
  - Outcome-specific edges (`pass -> "on_pass"`, `fail -> "on_fail"`, `block -> "on_block"`) take precedence over `always` edges; ties within the same condition class are broken by edge declaration order.
  - A blocked step (`outcome == "block"`) **never** follows an `always` edge: it only continues when an explicit `on_block` edge exists; otherwise routing yields `(None, "terminal")`, `stall_reset` is suppressed (`not (outcome == "block" and nxt is None)`), and the run terminates with `RunStatus = "BLOCKED"` (unless a prior `FM-3.1` `force_verify` redirect schedules `DeterministicVerifier`).
- **Retry Budget, Step Cap & Verification Guards:**
  - `WorkflowNode.max_retries` (`1..3`, default `1`) permits **`1 + max_retries`** total executions per node (`max_retries=1` -> 2 runs, `max_retries=3` -> 4 runs). Exceeding `1 + max_retries` logs `retry_budget_exhausted` and terminates as `FAILED`.
  - `WorkflowGovernanceConfig.max_steps` (`default=12`) caps total step executions across the run; reaching `max_steps` emits pre-step `FM-1.5` and terminates as `FAILED`.
  - Post-pass `FM-1.5` guard: once `ProgressLedger.verifier_passed` is `True`, scheduling any LLM operator triggers pre-step `FM-1.5` and finalizes without invoking the LLM node.
  - `FM-3.1` redirect: if an operator sets `claim_complete=True` while `verifier_passed=False`, `force_verify=True` redirects terminal completion (`nxt is None`) to an eligible `DeterministicVerifier` (`condition="fm-3.1_redirect"`).
  - Stall reset (`enable_dual_ledger=True` and `stall_count > stall_reset_threshold`, default `2`): increments `TaskLedger.replan_count`, drops non-durable (`durable=False`) pool artifacts, clears per-node `scratch`, resets `stall_count = 0`, injects an `[FM-1.3@*]` `GroundingHint`, and routes to the first `PlanLedger` node (`condition="stall_reset"`).

---

## 3. Core Compiler, Runtime, Firewall, LLM & A2A Models

```python
class TaskSpec(BaseModel):
    raw_query: str
    task_type: str
    core_intent: str
    constraints: list[str]
    eval_scenarios: list[str]
    lambda_cost: float = 0.15
    lambda_mast: float = 0.25


class ScenarioEvalResult(BaseModel):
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


class MCTSNodeRecord(BaseModel):
    node_id: str
    session_id: str
    parent_id: Optional[str] = None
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


class TaskLedger(BaseModel):
    verified_facts: list[str] = Field(default_factory=list)
    unknowns_to_check: list[str] = Field(default_factory=list)
    plan_steps: list[str] = Field(default_factory=list)
    replan_count: int = 0


class ProgressLedger(BaseModel):
    current_node_id: Optional[str] = None
    step_count: int = 0
    stall_count: int = 0
    verifier_passed: bool = False
    last_error: Optional[str] = None
    active_grounding_hints: list[str] = Field(default_factory=list)


class EvidenceEntry(BaseModel):
    step_idx: int
    timestamp: str
    node_id: str
    operator_type: str
    model_used: str
    tokens_in: int
    tokens_out: int
    cost_usd: float
    latency_ms: float
    tool_name: Optional[str] = None
    tool_hash: Optional[str] = None
    policy_verdict: Optional[PolicyVerdict] = None
    mast_flags: list[MASTCode] = Field(default_factory=list)
    payload_summary: str
    prev_hash: str
    entry_hash: str


class MCPToolDescriptor(BaseModel):
    namespace: str
    name: str
    version: str
    description: str
    reversibility: ReversibilityTier
    input_schema: dict
    manifest_sha256: str


class ToolExecutionResult(BaseModel):
    tool_name: str
    allowed: bool
    policy_verdict: PolicyVerdict
    tool_hash: str
    output: Optional[dict] = None
    error: Optional[str] = None
    latency_ms: float = 0.0


class LLMCallResult(BaseModel):
    # tokens_in/tokens_out are int (never Optional); 0 means provider reported no usage.
    model_used: str
    tier: ModelTier
    parsed_output: Optional[dict] = None
    raw_text: str
    tokens_in: int
    tokens_out: int
    cost_usd: float
    latency_ms: float
    cache_hit: bool = False
    fallback_used: bool = False


class AgentSkill(BaseModel):
    id: str
    name: str
    description: str
    input_modes: list[str] = Field(default_factory=lambda: ["application/json"])
    output_modes: list[str] = Field(default_factory=lambda: ["application/json"])


class AgentCard(BaseModel):
    name: str
    description: str
    version: str
    url: str
    capabilities: dict
    skills: list[AgentSkill]
    authentication: dict
```

---

## 4. API Request & Response DTOs

```python
class CompileStartRequest(BaseModel):
    raw_query: str
    eval_scenarios: list[str] = Field(default_factory=list)
    rounds: int = Field(default=4, ge=1, le=8)
    lambda_cost: float = 0.15
    lambda_mast: float = 0.25
    bypass_cache: bool = False


class RunExecuteRequest(BaseModel):
    workflow_id: Optional[str] = None
    workflow_spec: Optional[WorkflowSpec] = None
    scenario_id: str
    mode: Literal["governed", "baseline"] = "governed"
    bypass_cache: bool = False


class ApprovalRequest(BaseModel):
    approved: bool
    reviewer: str = "operator"
    reason: Optional[str] = None


class ChaosConfig(BaseModel):
    webhook_drift: bool = False
    mcp_rug_pull: bool = False
    mcp_poisoning: bool = False
    retry_storm_429: bool = False
    iam_regression: bool = False


class EvidenceChainResponse(BaseModel):
    run_id: str
    chain_valid: bool
    entry_count: int
    entries: list[EvidenceEntry] = Field(default_factory=list)


class ExportBundleResponse(BaseModel):
    session_id: str
    node_id: str
    workflow_spec: WorkflowSpec
    python_source: str
    agent_card: AgentCard


class A2ATaskRequest(BaseModel):
    jsonrpc: Literal["2.0"] = "2.0"
    id: str | int
    method: str = "tasks/send"
    params: dict = Field(default_factory=dict)


class A2ATaskResponse(BaseModel):
    jsonrpc: Literal["2.0"] = "2.0"
    id: str | int
    result: Optional[dict] = None
    error: Optional[dict] = None
```

*(Note: Kiro exports the complete generated OpenAPI schema to `backend/openapi.json` upon startup so the frontend consumes the exact compiled wire specification.)*

---

## 5. SQLite WAL Schema (5 Canonical Tables)

```sql
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS compile_sessions (
    session_id TEXT PRIMARY KEY,
    task_spec_json TEXT,
    status TEXT,
    best_node_id TEXT,
    pareto_json TEXT,
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS mcts_nodes (
    node_id TEXT PRIMARY KEY,
    session_id TEXT,
    parent_id TEXT,
    round_idx INTEGER,
    mutation_summary TEXT,
    targeted_mast_codes_json TEXT,
    workflow_spec_json TEXT,
    pass_rate REAL,
    total_cost_usd REAL,
    mast_violation_rate REAL,
    composite_score REAL,
    is_pareto_optimal INTEGER,
    scenario_results_json TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS execution_runs (
    run_id TEXT PRIMARY KEY,
    workflow_id TEXT,
    scenario_id TEXT,
    mode TEXT,
    status TEXT,
    task_ledger_json TEXT,
    progress_ledger_json TEXT,
    artifacts_json TEXT,        -- See Section 7.3 for pool envelope layout
    total_tokens INTEGER,
    total_cost_usd REAL,
    latency_ms REAL,
    mast_flags_json TEXT,
    pending_approval_json TEXT, -- NULL unless AWAITING_APPROVAL; see Section 7.3
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS evidence_tape (
    entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT,
    step_idx INTEGER,
    timestamp TEXT,
    node_id TEXT,
    operator_type TEXT,
    model_used TEXT,
    tokens_in INTEGER,
    tokens_out INTEGER,
    cost_usd REAL,
    latency_ms REAL,
    tool_name TEXT,
    tool_hash TEXT,
    policy_verdict TEXT,
    mast_flags_json TEXT,
    payload_summary TEXT,
    prev_hash TEXT,
    entry_hash TEXT
);

CREATE TABLE IF NOT EXISTS llm_cache (
    cache_key TEXT PRIMARY KEY,
    model TEXT,
    response_json TEXT,
    tokens_in INTEGER,
    tokens_out INTEGER,
    created_at TEXT
);
```

---

## 6. REST, SSE & A2A Endpoint Surface

| Method | Path | Purpose | Request / Notes |
|---|---|---|---|
| `GET` | `/api/health` | Service & SQLite health check | Render `healthCheckPath: /api/health` |
| `GET` | `/api/scenarios` | List deterministic sandbox scenarios | Returns scenario metadata & assertion specs |
| `POST` | `/api/compile/start` | Start HALO + MAST-guided MCTS compile | Body: `CompileStartRequest`; optional header `X-Gemini-Api-Key` |
| `GET` | `/api/compile/prewarmed` | Load prewarmed compile session / Pareto fixture | Zero-latency demo fallback from `backend/fixtures/` |
| `GET` | `/api/compile/{session_id}` | Fetch compile session, MCTS nodes, Pareto front | Returns session state & `MCTSNodeRecord` list |
| `GET` | `/api/compile/{session_id}/export` | Export transpiled Python + A2A Card bundle | Response: `ExportBundleResponse` |
| `POST` | `/api/runs/execute` | Execute a compiled or baseline workflow run | Body: `RunExecuteRequest` |
| `GET` | `/api/runs/{run_id}` | Fetch run status, ledgers, artifacts, MAST flags | Inspects `execution_runs` row |
| `POST` | `/api/runs/{run_id}/approve` | Resolve `AWAITING_APPROVAL` irreversible write | Body: `ApprovalRequest` |
| `GET` | `/api/runs/{run_id}/evidence` | Retrieve & verify SHA-256 hash-chained tape | Response: `EvidenceChainResponse` |
| `POST` | `/api/sandbox/chaos` | Configure active sandbox chaos switches | Body: `ChaosConfig` |
| `GET` | `/api/events/{session_id}` | Server-Sent Events live stream | Streams typed compiler & runtime events |
| `GET` | `/.well-known/agent.json` | A2A discovery endpoint | Response: `AgentCard` |
| `POST` | `/a2a/tasks/send` | A2A JSON-RPC 2.0 task execution endpoint | Body: `A2ATaskRequest` -> `A2ATaskResponse` |

---

## 7. Runtime Internal Contracts & Stored JSON Shapes

All models below are implemented in `backend/runtime/` (`artifacts.py`, `mast_detector.py`, `mcp_firewall.py`, `operators.py`, `executor.py`) using `ConfigDict(extra="forbid", strict=True)` unless noted otherwise.

### 7.1 Typed Pub-Sub Artifact Models (`backend/runtime/artifacts.py`)

`RiskLevel = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]`  
`ACTION_ARTIFACT_TYPES = frozenset({"PatchProposal"})`  
`WRITE_ARTIFACT_TYPES = frozenset({"PatchProposal"})`

Every registered artifact subclasses `ArtifactModel` and declares `REQUIRED_FIELDS` checked by `missing_required_fields()` (for both `FM-2.4` detection and `_validate_publication()`). A required field must be present, not `None`, and non-empty for `str` (after `.strip()`), `list`, `dict`, `tuple`, and `set` (booleans and numbers are never treated as empty); `list_field[].child` checks every element in `list_field`.

```python
class FieldMapping(ArtifactModel):
    source_field: str
    target_field: str


class SymbolLookup(ArtifactModel):
    symbol: str
    tool_name: str
    exists: bool


class TaskPlan(ArtifactModel):
    plan_steps: list[str]
    unknowns_to_check: list[str] = Field(default_factory=list)
    verified_facts: list[str] = Field(default_factory=list)
    REQUIRED_FIELDS = ("plan_steps",)


class IncidentDiff(ArtifactModel):
    endpoint: str
    summary: str
    expected_fields: list[str]
    observed_fields: list[str]
    missing_fields: list[str] = Field(default_factory=list)
    unexpected_fields: list[str] = Field(default_factory=list)
    REQUIRED_FIELDS = ("endpoint", "summary", "expected_fields")


class PatchProposal(ArtifactModel):
    target_symbol: str
    change_summary: str
    field_mappings: list[FieldMapping]
    REQUIRED_FIELDS = (
        "target_symbol",
        "change_summary",
        "field_mappings",
        "field_mappings[].source_field",
        "field_mappings[].target_field",
    )


class ClarificationReport(ArtifactModel):
    lookups: list[SymbolLookup]
    confirmed_symbols: list[str] = Field(default_factory=list)
    invalid_symbols: list[str] = Field(default_factory=list)
    REQUIRED_FIELDS = (
        "lookups",
        "lookups[].symbol",
        "lookups[].tool_name",
        "lookups[].exists",
    )


class ToolReceipt(ArtifactModel):
    tool_name: str
    tool_hash: str
    reversibility: ReversibilityTier
    policy_verdict: PolicyVerdict
    output_json: str
    REQUIRED_FIELDS = ("tool_name", "tool_hash", "reversibility", "output_json")


class SafeguardVerdict(ArtifactModel):
    safe: bool
    risk_level: RiskLevel
    violations: list[str] = Field(default_factory=list)
    REQUIRED_FIELDS = ("safe", "risk_level")


class VerificationReport(ArtifactModel):
    passed: bool
    assertions_passed: int = Field(ge=0)
    assertions_total: int = Field(ge=0)
    errors: list[str] = Field(default_factory=list)
    REQUIRED_FIELDS = ("passed", "assertions_passed", "assertions_total")
```

### 7.2 MAST Detector, Verifier Attestation, Approval & Executor Models

```python
# backend/runtime/mast_detector.py (ConfigDict(extra="forbid", strict=True))
class GroundingHint(_Model):
    code: MASTCode
    node_id: str
    message: str
    # .render() -> f"[{self.code}@{self.node_id}] {self.message}"


class MASTDetectionResult(_Model):
    flags: list[MASTCode] = Field(default_factory=list)
    reasons: dict[str, str] = Field(default_factory=dict)
    grounding_hints: list[GroundingHint] = Field(default_factory=list)
    # @property flagged -> bool(self.flags)


class MASTDetectorState(_Model):
    tool_history: list[list[str]] = Field(default_factory=list)  # [node_id, tool_name, args_hash]
    error_history: dict[str, list[str]] = Field(default_factory=dict)  # node_id -> [norm_err, args_hash]
    write_pending: bool = False
    write_seen: bool = False
    verifier_runs: int = 0
    last_assertions_total: int = 0


# backend/runtime/operators.py (immutable slotted class, NOT Pydantic)
class VerifierAttestation:
    __slots__ = ("_seal", "assertions_passed", "assertions_total", "errors", "node_id", "passed")
    # _seal: object (private _ATTESTATION_SEAL sentinel; constructing outside DeterministicVerifier raises PermissionError)
    # node_id: str
    # passed: bool
    # assertions_passed: int
    # assertions_total: int
    # errors: tuple[str, ...]
    # Verified solely via is_trusted_attestation(value) -> bool.


# backend/runtime/mcp_firewall.py
@dataclass(frozen=True)
class InvocationAudit:
    tool_name: str
    args_hash: str
    policy_verdict: PolicyVerdict
    allowed: bool
    handler_executed: bool
    reversibility: ReversibilityTier | None
    approved_irreversible: bool
    safeguard_passed: bool
    signatures: tuple[str, ...] = ()
    live_hash: str | None = None
    error: str | None = None


# backend/runtime/executor.py (ConfigDict(extra="forbid", strict=True))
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
```

Notes on `RunOutcome` fields:
- `artifacts` exposes raw artifact payloads (`{artifact_type: data_dict}`), whereas `execution_runs.artifacts_json` wraps each entry in pool metadata (Section 7.3).
- `verification` is `None` until `DeterministicVerifier` runs, then `{"node_id": str, "passed": bool, "assertions_passed": int, "assertions_total": int, "errors": list[str]}`.
- `transitions` records `[{"source": str, "target": str, "condition": str}]` where `condition` is `"always"`, `"on_pass"`, `"on_fail"`, `"on_block"`, `"stall_reset"`, or `"fm-3.1_redirect"`.
- `pending_approval` on `RunOutcome` (and in `approval_required` SSE events) is the sanitized public subset `{"approval_id": str, "node_id": str, "tool_name": str, "tool_hash": str, "args": dict, "args_hash": str, "reversibility": "IRREVERSIBLE_WRITE"}` — omitting `nonce`, `workflow_spec`, `task_context`, and `runtime`.

### 7.3 Stored JSON Layouts in `execution_runs` & Evidence Chain Formula

1. **`execution_runs.artifacts_json`** (`GovernedExecutor._pool_json`, keys sorted by artifact type name):
   ```json
   {
     "PatchProposal": {
       "data": {
         "target_symbol": "WebhookHandler.parse",
         "change_summary": "map amount_minor to amount_cents",
         "field_mappings": [
           {"source_field": "amount_minor", "target_field": "amount_cents"}
         ]
       },
       "durable": true,
       "producer": "patch_node",
       "version": 1
     }
   }
   ```
   - `data`: `ArtifactModel.model_dump(mode="json")` payload.
   - `durable`: `bool` (`result.outcome == "pass"`); entries with `durable: false` are purged during `stall_reset`.
   - `producer`: `WorkflowNode.id` of the producing node.
   - `version`: 1-based monotonic counter incremented each time that artifact type is republished in the run.

2. **`execution_runs.pending_approval_json`**:
   - Stored as SQL `NULL` whenever the run is not paused in `AWAITING_APPROVAL` (atomically cleared to `NULL` with `status = "RUNNING"` in `_consume_approval` upon `resume_after_approval`).
   - When paused in `AWAITING_APPROVAL`, stores canonical JSON (`canonical_json`) of `PendingApproval`:
     ```json
     {
       "approval_id": "<64-char sha256 hex>",
       "nonce": "<32-char hex>",
       "run_id": "run-...",
       "session_id": "sess-...",
       "node_id": "act",
       "tool_name": "iam.apply_policy",
       "args": {"query": "grant read"},
       "args_hash": "<64-char sha256 hex>",
       "tool_hash": "<64-char sha256 hex>",
       "declared_target": "iam.apply_policy",
       "claim_complete": false,
       "workflow_spec": { "...": "full WorkflowSpec" },
       "task_context": { "...": "JSON task_context" },
       "runtime": {
         "attempts": {"act": 1},
         "scratch": {},
         "policy_blocks": ["REQUIRE_APPROVAL"],
         "safeguard_passed": true,
         "detector": {
           "tool_history": [["act", "iam.apply_policy", "<args_hash>"]],
           "error_history": {},
           "write_pending": false,
           "write_seen": false,
           "verifier_runs": 0,
           "last_assertions_total": 0
         },
         "transitions": [],
         "last_outcome": null,
         "force_verify": false,
         "latency_ms": 12.34,
         "tokens": 120,
         "cost_usd": 0.0001
       }
     }
     ```
   - `approval_id = SHA256(canonical_json([run_id, node_id, tool_name, tool_hash, args_hash, nonce]))`.
   - `EvidenceTape` (`backend/runtime/evidence_tape.py`) computes `entry_hash = SHA256(prev_hash + "|" + canonical_json(entry fields except entry_hash))` with `prev_hash = "GENESIS"` at `step_idx = 0`.
