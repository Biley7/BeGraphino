# BeGraphino — Data & API Contracts (Single Source of Truth)

All models live in `backend/core/contracts.py` using **Pydantic v2**.

## 1. Core Enums

- `ModelTier = Literal["mimas", "titan", "deterministic"]`
- `OperatorType = Literal["PlanLedger", "ToolSpecialist", "DehallucinateClarifier", "ReviewRevise", "AdversarialSafeguard", "EnsembleVote", "DeterministicVerifier"]`
- `ReversibilityTier = Literal["READ_ONLY", "REVERSIBLE_WRITE", "IRREVERSIBLE_WRITE"]`
- `PolicyVerdict = Literal["ALLOW", "BLOCK_RUG_PULL", "BLOCK_POISONING", "BLOCK_SHADOWING", "REQUIRE_APPROVAL", "DENIED_BY_HUMAN"]`
- `MASTCode = Literal["FM-1.3", "FM-1.5", "FM-2.4", "FM-2.6", "FM-3.1", "FM-3.2"]`
- `RunStatus = Literal["PENDING", "RUNNING", "AWAITING_APPROVAL", "COMPLETED", "FAILED", "BLOCKED"]`

## 2. Typed Workflow IR (`WorkflowSpec`)

```python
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

## 3. Pending Contract Specifications (Phase A Truncation Gap)

> [!WARNING]
> **Contract Gap — Do Not Assume Unspecified Fields:** The pre-Phase-A `docs/02-data-and-api-contracts.md` file was truncated immediately after `WorkflowSpec` (`line 46`). Per Phase A rules, missing schemas and API payloads have **not** been fabricated. Kiro (or the project owner) must define and freeze the items below inside this document before implementing `backend/core/contracts.py`, `backend/core/storage.py`, `backend/api/`, or frontend API bindings.

### 3.1 Referenced Pydantic Models Pending Field Specification

Named in `docs/03-kiro-execution-plan.md` (`Thread 1`):

- `TaskSpec`
- `MCTSNodeRecord`
- `TaskLedger`
- `ProgressLedger`
- `EvidenceEntry`
- `MCPToolDescriptor`
- `ToolExecutionResult`
- `AgentCard` (A2A discovery card)
- `LLMCallResult` (token & USD shadow-cost record returned by `llm_client.py`)

### 3.2 SQLite WAL Persistence Schema

`docs/03-kiro-execution-plan.md` references **"all 5 tables"** in `backend/core/storage.py`. Exact table names, primary/foreign keys, JSON columns, and indexes remain to be specified here before implementation.

### 3.3 REST, SSE & A2A API Contracts

Referenced in `docs/01-system-architecture.md` (`Plane 1`):

- Planned REST surface: `compile`, `run`, `approve`, `chaos`, `export`, `evidence` (exact HTTP methods, route paths, request bodies, and response envelopes pending).
- SSE live stream: `GET /api/events/{session_id}` (exact SSE event names and typed JSON payloads pending).
- A2A discovery & task execution: `GET /.well-known/agent.json`, `POST /a2a/tasks` (request/response models pending).
- Health check: No `/health` or `/healthz` endpoint is currently documented; if Render health checks are desired, explicitly specify the route and response schema here before adding `healthCheckPath` to `render.yaml`.
