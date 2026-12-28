# BeGraphino — System Architecture

## 1. Architectural Thesis

Multi-agent LLM systems suffer 41%–86.7% failure rates primarily due to system design flaws (44.2%), inter-agent misalignment (32.3%), and inadequate verification (23.5%) (Cemri et al., UC Berkeley, MAST, NeurIPS 2025). Meanwhile, automated workflow search methods like AFlow (Zhang et al., ICLR 2025) optimize topologies using only a scalar score, blind to *why* a graph failed.

**BeGraphino** unifies three research lineages into one closed-loop control plane:

1. **Build-Time Compiler (AFlow + Puppeteer + HALO):** Compiles a task spec into a Pareto-optimal, heterogeneous multi-agent Typed Workflow IR using Soft Mixed-Probability MCTS guided directly by **MAST failure telemetry** and **accuracy-cost-safety rewards**.
2. **Governed Execution Runtime (Magentic-One + MetaGPT + MAST + MCP/A2A):** Executes every workflow over a **Dual-Ledger state machine** (`TaskLedger` + `ProgressLedger` with `stall_count > 2` reset) and **Typed Pub-Sub Artifact Pool**, enforced by a **Signed MCP Tool Firewall**, a **real-time 6-mode deterministic MAST Interceptor**, and a **SHA-256 Hash-Chained Evidence Tape**.
3. **Executable Verification Workload (API Drift & Attack Sandbox):** Benchmarks and live-demos workflows against 4 deterministic production scenarios (schema/webhook drift, 429 retry storm, poisoned/rug-pulled MCP tool, irreversible IAM config regression) graded by real Python contract assertions—zero LLM-as-judge guesswork.

---

## 2. Four-Plane Architecture

```text
┌─────────────────────────────────────────────────────────────────────────┐
│ PLANE 1: API, SSE & A2A INTEROPERABILITY (`backend/api/`)               │
│  • REST Endpoints (`/api/health`, scenarios, compile, run, approve,     │
│    evidence, sandbox/chaos, export)                                     │
│  • SSE Live Stream (`/api/events/{session_id}`)                         │
│  • A2A Discovery (`GET /.well-known/agent.json`, `POST /a2a/tasks/send`)│
└───────────────────────────────┬─────────────────────────────────────────┘
                                │
┌───────────────────────────────▼─────────────────────────────────────────┐
│ PLANE 2: COMPILER CORE (`backend/compiler/`)                            │
│  • HALO 1-Pass Spec Parser -> Typed TaskSpec                            │
│  • Typed Workflow IR (`WorkflowSpec`) + Python/A2A Code Transpiler      │
│  • MAST-Guided MCTS Optimizer (Soft Mixed-Prob Selection + Experience)  │
│  • Puppeteer Heterogeneous Tier Optimizer (Mimas vs. Titan routing)     │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │ invokes & collects (score, cost, MAST)
┌───────────────────────────────▼─────────────────────────────────────────┐
│ PLANE 3: GOVERNED RUNTIME (`backend/runtime/`)                          │
│  • Dual-Ledger Orchestrator (TaskLedger + ProgressLedger + StallReset)  │
│  • Typed Pub-Sub Artifact Pool (strict Pydantic handoffs)               │
│  • Signed MCP Tool Registry & Firewall (SHA-256, Poisoning, 3-Tier Rev) │
│  • Live Deterministic MAST Detector (FM-1.3, 1.5, 2.4, 2.6, 3.1, 3.2)   │
│  • SHA-256 Hash-Chained Verifiable Evidence Tape                        │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │ executes scoped MCP tools
┌───────────────────────────────▼─────────────────────────────────────────┐
│ PLANE 4: EXECUTABLE WORKLOAD SANDBOX (`backend/workloads/`)             │
│  • Sandboxed Payment/Order Microservice State + Chaos Switch            │
│  • 4 Deterministic Scenarios + Safe Python Assertion Verifier           │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Repository Structure

```text
BeGraphino/
├── .kiro/steering/
│   └── 00-begraphino-steering.md
├── docs/
│   ├── 00-PROJECT-CONTEXT.md
│   ├── 01-system-architecture.md
│   ├── 02-data-and-api-contracts.md
│   └── 03-kiro-execution-plan.md
├── backend/
│   ├── core/          # config, contracts, storage (SQLite WAL), event_bus, llm_client
│   ├── runtime/       # dual-ledger orchestrator, pub-sub pool, mcp_firewall, mast_detector, evidence_tape
│   ├── compiler/      # spec_parser, ir_validator, mcts, puppeteer_router, transpiler
│   ├── workloads/     # payment_sandbox, chaos_switch, scenarios, deterministic_verifier
│   ├── api/           # REST routers, SSE event stream, A2A server
│   ├── fixtures/      # prewarmed compile & scenario fixtures
│   ├── tests/         # conftest + unit/integration test suites
│   ├── .env.example
│   ├── Dockerfile
│   └── pyproject.toml
├── frontend/          # Vite + React + TypeScript + Tailwind Control Tower UI
├── .gitignore
├── LICENSE
├── README.md
└── render.yaml
```

---

## 4. Compiler Mathematical Formulations & MAST-to-Mutation Engine

### 4.1 AFlow Soft Mixed-Probability Selection

During MCTS parent selection ($k = 3$ top nodes + Round-0 baseline, $\lambda_{\text{exp}} = 0.2$, $\alpha = 0.4$):

$$
P_{\text{mixed}}(i) = \lambda_{\text{exp}} \cdot \frac{1}{n} + (1 - \lambda_{\text{exp}}) \cdot \frac{\exp\big(\alpha (s_i - s_{\max})\big)}{\sum_{j} \exp\big(\alpha (s_j - s_{\max})\big)}
$$

In plain ASCII form:

```text
P_mixed(i) = lambda_exp * (1/n) + (1 - lambda_exp) * exp(alpha*(s_i - s_max)) / sum_j exp(alpha*(s_j - s_max))
```

### 4.2 Puppeteer + MAST Composite Objective

Each candidate workflow $W$ is scored using accuracy, normalized commercial cost, and MAST failure penalties (defaults: $\lambda_{\text{cost}} = 0.15$, $\lambda_{\text{mast}} = 0.25$):

$$
J(W) = \text{PassRate}(W) - \lambda_{\text{cost}} \cdot \min\left(1.0, \frac{\text{CostUSD}(W)}{0.005}\right) - \lambda_{\text{mast}} \cdot \text{MASTViolationRate}(W)
$$

In plain ASCII form:

```text
J(W) = PassRate(W) - lambda_cost * min(1.0, CostUSD(W) / 0.005) - lambda_mast * MASTViolationRate(W)
```

### 4.3 MAST-to-Mutation Table

| Observed Signal / Failure | Compiler Mutation Applied |
|---|---|
| `FM-1.3` (Repeated stall / loop) | Set `stall_reset_threshold = 2` + inject `GroundingHint` recovery |
| `FM-2.4` (Missing / incomplete handoff fields) | Insert `DehallucinateClarifier` operator ahead of consumer node |
| `FM-2.6` (Tool / target mismatch) | Enforce strict tool binding + wrap with `ReviewRevise` |
| `FM-3.1` / `FM-3.2` (Premature or unverified completion) | Attach cyclic `DeterministicVerifier` with `max_retries = 3` |
| MCP block / unsafe write attempt | Insert isolated-memory `AdversarialSafeguard` check |
| High-cost passing node | Puppeteer downgrade from `titan` tier to `mimas` tier |

---

## 5. Runtime Governance Mechanisms

### 5.1 Six Deterministic MAST Detector Rules (`<5ms`, `0` LLM Calls)

| Code | Failure Mode | Deterministic Detection Condition |
|---|---|---|
| `FM-1.3` | Step / tool repetition stall | Same `node + tool + args_hash` repeated `>= 2x` OR identical error repeated `>= 2x` |
| `FM-1.5` | Unbounded / post-pass continuation | Execution continues after `verifier_passed=True` OR `step_count` exceeds `max_steps` |
| `FM-2.4` | Inter-agent artifact omission | Missing required non-empty artifact fields on node-to-node handoff |
| `FM-2.6` | Tool-target discrepancy | `declared_target != executed tool/target` |
| `FM-3.1` | Premature completion claim | Agent emits `claim_complete=True` while `verifier_passed=False` |
| `FM-3.2` | Inadequate / skipped verification | Run finishes with `assertions_run == 0` OR skipped `DeterministicVerifier` after write |

### 5.2 Signed MCP Firewall Rules

1. **Manifest Integrity (`BLOCK_RUG_PULL`):** Recompute and verify SHA-256 manifest hash (`manifest_sha256`) on every tool invocation; any mismatch hard-blocks execution.
2. **Poisoning & Exfiltration Guard (`BLOCK_POISONING`):** Deterministic regex and semantic screening on tool metadata, input arguments, and returned output for prompt-injection and secret-exfiltration patterns.
3. **Namespace Uniqueness (`BLOCK_SHADOWING`):** Enforce strict `namespace.tool_name` uniqueness in the signed registry; duplicate or shadowing registrations are hard-blocked.
4. **3-Tier Reversibility Gating:**
   - `READ_ONLY`: Permitted (`ALLOW`) once integrity/poisoning checks pass.
   - `REVERSIBLE_WRITE`: Permitted (`ALLOW`) with full audit entry in `evidence_tape`.
   - `IRREVERSIBLE_WRITE`: Emits `REQUIRE_APPROVAL` and pauses run in `RunStatus = "AWAITING_APPROVAL"` until `POST /api/runs/{run_id}/approve` resolves to `ALLOW` or `DENIED_BY_HUMAN`.

---

## 6. Persistence & Model Cascade

### 6.1 SQLite WAL Tables (`aiosqlite`)

1. `compile_sessions` — Compiler run metadata, `TaskSpec`, status, best `node_id`, Pareto JSON.
2. `mcts_nodes` — Search tree lineage, MAST targets, serialized `WorkflowSpec`, composite scores, Pareto flag, scenario evaluations.
3. `execution_runs` — Runtime state, `TaskLedger`, `ProgressLedger`, typed artifacts, token/USD telemetry, MAST flags, pending approvals.
4. `evidence_tape` — Append-only SHA-256 hash-chained audit trail (`prev_hash` -> `entry_hash`).
5. `llm_cache` — Deterministic prompt-hash response cache (`cache_key`, `model`, `response_json`, token counts).

Exact column definitions and SQLite DDL live in [docs/02-data-and-api-contracts.md](./02-data-and-api-contracts.md).

### 6.2 Gemini Model Cascade & Heterogeneous Tier Configuration

BeGraphino separates reasoning-heavy nodes (**Titan** tier) from high-throughput execution nodes (**Mimas** tier) and zero-LLM verification nodes (**Deterministic** tier):

| Tier | Env Variable | Model Identifier | Default Local RPM | Fallback Role |
|---|---|---|---|---|
| Titan Primary | `TITAN_PRIMARY_MODEL` | `gemini-helium` | `TITAN_RPM=4` | Primary compiler / complex reasoning |
| Titan Fallback | `TITAN_FALLBACK_MODEL` | `gemini-4-hydrogen` | `TITAN_RPM=4` | Fallback on 429/503 or quota exhaustion |
| Titan Tertiary | `TITAN_TERTIARY_MODEL` | `gemini-3.8-flash` | `TITAN_RPM=4` | Tertiary high-intelligence Flash fallback |
| Mimas Primary | `MIMAS_PRIMARY_MODEL` | `gemini-3.1-flash-lite` | `MIMAS_RPM=12` | Primary lightweight subagent / extraction |
| Mimas Fallback | `MIMAS_FALLBACK_MODEL` | `gemini-3.5-flash-lite` | `MIMAS_RPM=12` | Lightweight fallback & long-term Flash-Lite target |

- **Verification & Pricing Notes:** All five model IDs match `ai.google.dev` documentation (`gemini-3.1-flash-lite` scheduled shutdown May 7, 2027, migrating to `gemini-3.5-flash-lite`; `gemini-3.8-flash` promo `$0.75/$3.75` through Dec 31, 2026 -> standard `$1.50/$7.50` Jan 1, 2027). Free-tier requests (`$0` billing, prompts may train products) are separated from Standard Paid Tier USD shadow costs used for Pareto plots. Live per-project quotas on the target `GEMINI_API_KEY` remain unverified until tested in Google AI Studio or `--run-live`.
