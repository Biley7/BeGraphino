# BeGraphino — Data & API Contracts (Single Source of Truth)

All models live in `backend/core/contracts.py` using **Pydantic v2**.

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
```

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
    artifacts_json TEXT,
    total_tokens INTEGER,
    total_cost_usd REAL,
    latency_ms REAL,
    mast_flags_json TEXT,
    pending_approval_json TEXT,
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
