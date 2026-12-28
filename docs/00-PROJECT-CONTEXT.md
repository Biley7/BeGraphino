# BeGraphino — Master Project Context

> [!IMPORTANT]
> **Context Provenance & Completeness Notice:** This master context consolidates all verified architectural specifications from the Phase A repository setup instructions and existing project documentation (`.kiro/steering/00-begraphino-steering.md`, `docs/01-system-architecture.md`, `docs/02-data-and-api-contracts.md`, and `docs/03-kiro-execution-plan.md`). Because the pre-existing `docs/` files were partially truncated and no standalone `00-PROJECT-CONTEXT.md` existed on disk, items not supplied in the workspace or prompt are explicitly marked as **Pending Specification** rather than invented.

---

## Table of Contents

1. [Project Identity and Mission](#1-project-identity-and-mission)
2. [Hackathon Requirements and Judging Rubric](#2-hackathon-requirements-and-judging-rubric)
3. [Core Architectural Thesis](#3-core-architectural-thesis)
4. [Research Foundations and Implementation Mapping](#4-research-foundations-and-implementation-mapping)
5. [Four-Plane System Architecture](#5-four-plane-system-architecture)
6. [Executable Verification Workload and Deterministic Scenarios](#6-executable-verification-workload-and-deterministic-scenarios)
7. [Gemini Model Cascade and Resilience Strategy](#7-gemini-model-cascade-and-resilience-strategy)
8. [Repository Structure and Agent Division of Responsibility](#8-repository-structure-and-agent-division-of-responsibility)
9. [Enterprise Frontend Guidelines](#9-enterprise-frontend-guidelines)
10. [Two-Act Live Demonstration](#10-two-act-live-demonstration)
11. [Non-Negotiable Engineering Invariants and Submission Checklist](#11-non-negotiable-engineering-invariants-and-submission-checklist)

---

## 1. Project Identity and Mission

- **Project Name:** BeGraphino
- **Subtitle:** MAST-Guided Agentic Workflow Compiler & Governed Runtime
- **Event:** Zyrelyx Global AI Hackathon
- **Mission:** Eliminate silent multi-agent failures, opaque topology search, and ungoverned tool execution by compiling natural-language task specifications into typed, verifiable multi-agent workflow IR graphs (`WorkflowSpec`) and executing them inside a deterministic, failure-aware, cryptographically audited control plane.

---

## 2. Hackathon Requirements and Judging Rubric

- **Target Event:** Zyrelyx Global AI Hackathon.
- **Required Deliverables (Observed Scope):**
  - Build-time workflow compiler with Pareto-optimal topology and model-tier routing.
  - Governed execution runtime with deterministic failure interception, MCP firewalling, human-in-the-loop approval gating, and cryptographic evidence tape.
  - Executable deterministic verification sandbox (zero LLM-as-judge grading).
  - Enterprise Control Tower web frontend showcasing the Two-Act live workflow compilation and governed runtime chaos demonstration.
  - Deployable backend (Render) and frontend (Vercel) configurations plus reproducible local verification (`pytest` with mocked LLMs and `npm run build`).
- **Detailed Judging Rubric & Scoring Weights:** `[PENDING SPECIFICATION]` — Specific category weights, submission deadlines, and video/pitch constraints were not supplied in the initial repository context.

---

## 3. Core Architectural Thesis

Multi-agent LLM systems suffer **41%–86.7% failure rates** primarily due to:

- **System design flaws:** 44.2%
- **Inter-agent misalignment:** 32.3%
- **Inadequate verification:** 23.5%

*(Cemri et al., MAST, NeurIPS 2025).*

Meanwhile, automated workflow search methods such as **AFlow** *(ICLR 2025)* optimize workflow topologies using only a scalar score, remaining blind to *why* a graph failed.

**BeGraphino** unifies three research lineages into one closed-loop control plane:

1. **Build-Time Compiler:** Compiles a task specification into a Pareto-optimal, heterogeneous multi-agent Typed Workflow IR (`WorkflowSpec`) using Soft Mixed-Probability MCTS guided directly by **MAST failure telemetry** and **accuracy-cost-safety rewards**.
2. **Governed Execution Runtime:** Executes every workflow over a **Dual-Ledger state machine** (`TaskLedger` + `ProgressLedger` with stall reset > 2) and **Typed Pub-Sub Artifact Pool**, enforced by a **Signed MCP Tool Firewall**, a **real-time 6-mode deterministic MAST Interceptor**, and a **SHA-256 Hash-Chained Evidence Tape**.
3. **Executable Verification Workload:** Benchmarks and live-demonstrates workflows against **4 deterministic production scenarios** graded by real Python contract assertions rather than LLM-as-judge heuristics.

---

## 4. Research Foundations and Implementation Mapping

The following table preserves all research and protocol foundations documented across `docs/01-system-architecture.md` and `docs/02-data-and-api-contracts.md`. Where full bibliographic metadata or a 10th foundation were not present in the supplied documents, the gap is explicitly flagged.

| # | Research / Protocol Lineage | Citation Supplied | Concrete BeGraphino Implementation Mapping | Target Backend Module |
|---|---|---|---|---|
| 1 | **MAST** | Cemri et al., *MAST*, NeurIPS 2025 | Real-time 6-mode deterministic failure interceptor (`FM-1.3`, `FM-1.5`, `FM-2.4`, `FM-2.6`, `FM-3.1`, `FM-3.2`) + MAST failure telemetry fed back into MCTS compiler rewards | `backend/runtime/`, `backend/compiler/` |
| 2 | **AFlow** | *AFlow*, ICLR 2025 | Typed Workflow IR (`WorkflowSpec`), operator taxonomy (`PlanLedger`, `ToolSpecialist`, `DehallucinateClarifier`, `ReviewRevise`, `AdversarialSafeguard`, `EnsembleVote`, `DeterministicVerifier`), Soft Mixed-Probability MCTS + Experience | `backend/compiler/` |
| 3 | **Puppeteer** | *(Full paper citation not supplied)* | Heterogeneous Tier Optimizer routing nodes across `mimas`, `titan`, and `deterministic` execution tiers for accuracy-cost-safety Pareto optimality | `backend/compiler/` |
| 4 | **HALO** | *(Full paper citation not supplied)* | 1-Pass Spec Parser converting natural-language specifications into a typed `TaskSpec` | `backend/compiler/` |
| 5 | **Magentic-One** | *(Full paper citation not supplied)* | Dual-Ledger orchestrator state machine (`TaskLedger` + `ProgressLedger`) with `stall_reset_threshold = 2` and `max_steps = 12` | `backend/runtime/` |
| 6 | **MetaGPT** | *(Full paper citation not supplied)* | Typed Pub-Sub Artifact Pool enforcing strict Pydantic v2 handoffs (`subscribed_artifacts`, `published_artifact`) across workflow nodes | `backend/runtime/` |
| 7 | **Signed MCP Tool Security** | Model Context Protocol *(security paper citation not supplied)* | `SignedMCPFirewall` + registry verifying SHA-256 tool hashes (`BLOCK_RUG_PULL`), injection/poisoning detection (`BLOCK_POISONING`), shadowing defense (`BLOCK_SHADOWING`), and 3-tier reversibility (`READ_ONLY`, `REVERSIBLE_WRITE`, `IRREVERSIBLE_WRITE` -> `REQUIRE_APPROVAL` / `DENIED_BY_HUMAN`) | `backend/runtime/` |
| 8 | **A2A Protocol** | Agent2Agent Protocol *(spec version not supplied)* | Discovery endpoint `GET /.well-known/agent.json` (`AgentCard`), task submission `POST /a2a/tasks`, and Python + FastAPI/A2A transpiler export | `backend/api/`, `backend/compiler/` |
| 9 | **Byzantine Consensus & Adversarial Safeguards** | *(Referenced via `byzantine_consensus_threshold = 0.66`, `EnsembleVote`, `AdversarialSafeguard` in `02-data-and-api-contracts.md`; citation not supplied)* | Multi-agent consensus gating (`0.66` threshold) and adversarial checks to prevent single-agent compromise or unverified termination | `backend/runtime/`, `backend/compiler/` |
| 10 | **`[PENDING SPECIFICATION]`** | *10th research foundation not supplied in workspace docs* | Reserve slot for the 10th foundation from the standalone master context once supplied (e.g., clarification/dehallucination, review-revise, or verifiable audit log literature) | `TBD` |

---

## 5. Four-Plane System Architecture

```mermaid
flowchart TB
    P1["Plane 1: API, SSE & A2A Interoperability (backend/api/)<br/>REST Endpoints | SSE Live Stream (/api/events/{session_id}) | A2A Discovery & Tasks"]
    P2["Plane 2: Compiler Core (backend/compiler/)<br/>HALO 1-Pass Spec Parser | Typed Workflow IR (WorkflowSpec) & Python/A2A Transpiler<br/>MAST-Guided MCTS Optimizer | Puppeteer Heterogeneous Tier Optimizer"]
    P3["Plane 3: Governed Runtime (backend/runtime/)<br/>Dual-Ledger Orchestrator | Typed Pub-Sub Artifact Pool | Signed MCP Firewall<br/>6-Mode Deterministic MAST Interceptor | SHA-256 Evidence Tape"]
    P4["Plane 4: Executable Workload Sandbox (backend/workloads/)<br/>Sandboxed Payment/Order Microservice State + Chaos Switch<br/>4 Deterministic Scenarios + Python Assertion Verifier"]

    P1 --> P2
    P2 -->|"invokes & collects (score, cost, MAST)"| P3
    P3 -->|"executes scoped MCP tools"| P4
```

### Plane Breakdown

1. **Plane 1 — API, SSE & A2A Interoperability (`backend/api/`)**
   - Planned REST surface: compile, run, approve, chaos, export, evidence.
   - Live Server-Sent Events stream: `GET /api/events/{session_id}`.
   - A2A interoperability: `GET /.well-known/agent.json`, `POST /a2a/tasks`.
   - Exact request/response schemas are pending completion of `docs/02-data-and-api-contracts.md`.
2. **Plane 2 — Compiler Core (`backend/compiler/`)**
   - HALO 1-pass parser producing `TaskSpec`.
   - Typed Workflow IR (`WorkflowSpec`) composed of `WorkflowNode`, `WorkflowEdge`, and `WorkflowGovernanceConfig`.
   - MAST-guided Soft Mixed-Probability MCTS optimizer with experience tracking.
   - Puppeteer heterogeneous model-tier optimizer (`mimas` vs. `titan` vs. `deterministic`).
   - Deterministic Python + FastAPI/A2A source transpiler (never `exec()`ing raw LLM code).
3. **Plane 3 — Governed Runtime (`backend/runtime/`)**
   - Dual-Ledger orchestrator (`TaskLedger` + `ProgressLedger`, `stall_reset_threshold = 2`, `max_steps = 12`).
   - Typed Pub-Sub Artifact Pool with Pydantic v2 validation.
   - `SignedMCPFirewall` and tool registry enforcing cryptographic integrity and 3-tier reversibility.
   - Live deterministic MAST interceptor checking 6 failure modes (`FM-1.3`, `FM-1.5`, `FM-2.4`, `FM-2.6`, `FM-3.1`, `FM-3.2`).
   - SHA-256 hash-chained Evidence Tape + SQLite WAL persistence.
4. **Plane 4 — Executable Workload Sandbox (`backend/workloads/`)**
   - Stateful payment/order microservice simulation with toggleable chaos switches.
   - 4 deterministic production scenarios validated strictly via Python contract assertions (`DeterministicVerifier`).

---

## 6. Executable Verification Workload and Deterministic Scenarios

Workflows are evaluated against a stateful **Payment/Order Microservice Sandbox** (`backend/workloads/`) equipped with controllable chaos switches and a **Python Assertion Verifier** (`DeterministicVerifier`):

1. **Schema Drift:** Upstream payload/tool contract mutation tested against strict Pydantic v2 handoffs and schema validation.
2. **HTTP 429 Retry Storm:** Rate-limit and transient failure pressure testing token-bucket throttling, jittered exponential backoff, and cascade fallback across Gemini tiers.
3. **Poisoned / Rug-Pulled MCP Tool:** Tool descriptor hash mutation after registration (`BLOCK_RUG_PULL`), embedded prompt injection (`BLOCK_POISONING`), or namespace collision (`BLOCK_SHADOWING`) intercepted by `SignedMCPFirewall`.
4. **Irreversible IAM Config Regression:** High-impact `IRREVERSIBLE_WRITE` configuration change requiring explicit human approval (`REQUIRE_APPROVAL` -> `AWAITING_APPROVAL` / `DENIED_BY_HUMAN`) and verified state invariants.

*Note: Exact sandbox entity schemas, chaos switch flags, and Python assertion matrices are pending expansion in `docs/02-data-and-api-contracts.md`.*

---

## 7. Gemini Model Cascade and Resilience Strategy

All LLM calls MUST be routed through `backend/core/llm_client.py` using the official `google-genai` SDK (`from google import genai`, `from google.genai import types`).

### 7.1 Proposed Model Cascade & Authoritative Verification Status

Authoritative Google AI Studio (`ai.google.dev`) documentation check (performed during Phase A setup on Dec 29, 2026):

| Tier | Env Variable | Model Identifier | `ai.google.dev` ID Status | Free Tier Status | Standard Paid Tier Reference (USD / 1M Tokens) | Operational / Lifecycle Notes |
|---|---|---|---|---|---|---|
| Titan Primary | `TITAN_PRIMARY_MODEL` | `gemini-helium` | Verified ID | Available (free tokens; prompts may train/improve Google products; dynamic per-project limits, typically ~5 RPM / 250k TPM / 20 RPD) | `$1.50` input / `$7.50` output (incl. thinking) / `$0.075` cached input | 1M-token context; thinking levels: `minimal`, `low`, `medium`, `high`, `xhigh` |
| Titan Fallback | `TITAN_FALLBACK_MODEL` | `gemini-4-hydrogen` | Verified ID | Available (limited free access; typically ~5 RPM / 250k TPM / 20 RPD) | `$1.50` input / `$7.50` output (incl. thinking) / `$0.075` cached input | 1M-token context; thinking levels: `low`, `medium`, `high`, `xhigh` |
| Titan Tertiary | `TITAN_TERTIARY_MODEL` | `gemini-3.8-flash` | Verified ID | Available (limited free access; typically ~5 RPM / 250k TPM / 20 RPD) | `$0.75` input / `$3.75` output promo through **Dec 31, 2026**; **`$1.50` input / `$7.50` output effective Jan 1, 2027** | Rate step-up occurs Jan 1, 2027; Pareto cost table should track effective date |
| Mimas Primary | `MIMAS_PRIMARY_MODEL` | `gemini-3.1-flash-lite` | Verified ID | Available (typically ~15 RPM / 250k TPM / 500 RPD) | `$0.25` input (`$0.50` audio) / `$1.50` output (incl. thinking) | **Scheduled shutdown: May 7, 2027** (`-preview` shut down May 25, 2026); Google recommends migrating to `gemini-3.5-flash-lite` |
| Mimas Fallback | `MIMAS_FALLBACK_MODEL` | `gemini-3.5-flash-lite` | Verified ID | Available (dynamic free-tier quotas in Google AI Studio console) | `$0.30` input / `$2.50` output (incl. thinking) | Released Jul 21, 2026 as successor to `gemini-3.1-flash-lite`; no shutdown date announced |

> [!WARNING]
> **Live Account Verification Pending:** While all five model IDs and public pricing/lifecycle details above match `ai.google.dev` documentation, **actual model availability and exact project quotas on the target `GEMINI_API_KEY` remain operationally unverified** because no live API key is configured in Phase A. Verify real-time quotas in Google AI Studio (`aistudio.google.com/rate-limit`) before live hackathon runs. Also distinguish **Free Tier billing (\$0)** from **Standard Paid Tier USD shadow costs** used to plot the commercial Pareto cost axis.

### 7.2 Rate Limits & Resilience Controls

- **Configured Local Rate Targets:** `TITAN_RPM=4`, `MIMAS_RPM=12` (safely below typical unbilled free-tier baselines of ~5 RPM for Titan models and ~15 RPM for `gemini-3.1-flash-lite`).
- **Cascade Fallback Order:** `gemini-helium` -> `gemini-4-hydrogen` -> `gemini-3.8-flash` -> `gemini-3.1-flash-lite` -> `gemini-3.5-flash-lite`.
- **Mandatory `llm_client.py` Mechanisms:**
  1. Per-model async token-bucket rate limiter.
  2. Exponential backoff with jitter on HTTP 429 / 503 + automatic model fallback chain.
  3. Exact input/output token accounting and commercial USD shadow-cost calculation for Pareto plots.
  4. Optional SQLite prompt-hash cache (`cache_enabled=True` by default, `bypass_cache` per request).
  5. Strict Pydantic structured output (`response_mime_type="application/json"`, `response_schema=...`) with 1 automatic JSON-repair retry.
  6. Per-request BYOK override (`api_key_override`).
  7. Deterministic `MockLLMClient` in `pytest` (real API only when `--run-live` is passed).

---

## 8. Repository Structure and Agent Division of Responsibility

```text
BeGraphino/
├── .kiro/
│   └── steering/
│       └── 00-begraphino-steering.md   # Concise engineering rules loaded by Kiro
├── docs/
│   ├── 00-PROJECT-CONTEXT.md           # Master project context (this file)
│   ├── 01-system-architecture.md       # System thesis, 4-plane diagram, model cascade
│   ├── 02-data-and-api-contracts.md    # Canonical Pydantic IR + pending contract list
│   └── 03-kiro-execution-plan.md       # Thread-scoped Kiro implementation sequence
├── backend/                            # Kiro owns all application logic; Phase A sets skeleton/config
│   ├── core/                           # Empty __init__.py (Phase A) -> config/contracts/storage/llm/sse (Kiro)
│   ├── runtime/                        # Empty __init__.py (Phase A) -> dual-ledger/pool/firewall/mast/tape (Kiro)
│   ├── compiler/                       # Empty __init__.py (Phase A) -> parser/ir/mcts/transpiler (Kiro)
│   ├── workloads/                      # Empty __init__.py (Phase A) -> sandbox/scenarios/verifier (Kiro)
│   ├── api/                            # Empty __init__.py (Phase A) -> REST/SSE/A2A routers (Kiro)
│   ├── tests/                          # Empty __init__.py (Phase A) -> conftest + pytest suites (Kiro)
│   ├── fixtures/                       # .gitkeep (Phase A)
│   ├── .env.example                    # Environment template (Phase A)
│   ├── Dockerfile                      # Container spec; runnable after Kiro adds backend/main.py (Phase A)
│   └── pyproject.toml                  # Python >=3.12 dependencies & tooling config (Phase A)
├── frontend/                           # Enterprise Control Tower Vite + React + TS + Tailwind shell (Phase A)
├── .gitignore
├── LICENSE                             # MIT License (Copyright (c) 2026 Binayak Roy)
├── README.md
└── render.yaml                         # Render Blueprint for backend deployment
```

### Ownership Boundaries

- **Phase A (Antigravity):** Documentation audit/consolidation, root configuration (`.gitignore`, `LICENSE`, `README.md`, `render.yaml`), backend package skeleton (empty `__init__.py` files only), `backend/pyproject.toml`, `backend/.env.example`, `backend/Dockerfile`, and the buildable frontend Control Tower foundation without fabricated backend contracts.
- **Phase B (Kiro):** Complete Python backend implementation across `backend/core/`, `backend/runtime/`, `backend/compiler/`, `backend/workloads/`, `backend/api/`, `backend/main.py`, `backend/tests/`, and `backend/openapi.json` export.
- **Post-Kiro Integration:** Wire `frontend/` API/SSE clients to frozen `docs/02-data-and-api-contracts.md` and `backend/openapi.json`.

---

## 9. Enterprise Frontend Guidelines

- **Design Language:** Minimalist Swiss / enterprise engineering Control Tower.
- **Typography & Palette:**
  - Crisp off-white and slate surfaces.
  - `Inter` for UI copy; `JetBrains Mono` or `IBM Plex Mono` for telemetry, hashes, and IR payloads.
  - Sharp 1px structural borders, restrained spacing, geometric alignment, unboxed geometric SVG BeGraphino logo mark.
  - Semantic status accents: Emerald (`PASS`), Amber (`WARNING` / `REQUIRE_APPROVAL`), Crimson (`BLOCK` / `MAST` flag).
- **Strictly Prohibited:** Purple gradients, neon glows, generic AI dashboard cards, excessive border-radius cards, boxed icon cards, decorative animations without functional purpose, and fake telemetry or fabricated benchmark data.

---

## 10. Two-Act Live Demonstration

1. **Act 1 — Compiler & Pareto Lab:**
   - Task specification input, workflow topology graph, Typed Workflow IR (`WorkflowSpec`), MCTS search progress, candidate workflow comparison, accuracy-cost-safety Pareto frontier, and Titan/Mimas model routing.
2. **Act 2 — Governed Runtime & Chaos Control Plane:**
   - `TaskLedger` and `ProgressLedger` state tracking, agent execution trace, typed artifact pool, MCP tool governance (`SignedMCPFirewall`), MAST 6-mode failure detection, SHA-256 evidence tape, chaos & attack scenario controls, and deterministic verification results.

*Note: Exact scripted demo prompts and walkthrough timings are `[PENDING SPECIFICATION]`.*

---

## 11. Non-Negotiable Engineering Invariants and Submission Checklist

### Engineering Invariants

1. **No dynamic code execution:** Never `exec()` LLM-generated orchestration code; execute only validated `WorkflowSpec` IR graphs and transpile clean Python + FastAPI/A2A source on export.
2. **Deterministic completion authority:** Only `DeterministicVerifier` may set `RunStatus.COMPLETED` (prevents MAST `FM-3.1` / `FM-3.2`).
3. **Mandatory MCP firewalling:** Every tool call passes through `SignedMCPFirewall`; hash mismatches, poisoning, shadowing, and unapproved `IRREVERSIBLE_WRITE` calls MUST block and append to the SHA-256 Evidence Tape.
4. **Centralized Gemini client:** Every LLM call passes through `backend/core/llm_client.py` with token-bucket limiting, backoff + cascade fallback, token/USD accounting, optional cache, and Pydantic JSON validation.
5. **No silent errors:** Failures, retries, policy blocks, and MAST flags emit typed SSE events and persist to SQLite WAL.
6. **Zero real API calls in default unit tests:** `pytest` must use `MockLLMClient` unless `--run-live` is explicitly specified.

### Phase Status Checklist

- [x] Phase A: Documentation audit & master context consolidation (with explicit gap tracking)
- [x] Phase A: Root `.gitignore`, `LICENSE`, `README.md`, `render.yaml`
- [x] Phase A: Backend empty package skeleton, `pyproject.toml`, `.env.example`, `Dockerfile`
- [x] Phase A: Frontend Control Tower shell (`npm run build` verified)
- [ ] Phase B (Pending): Finalize truncated schemas/endpoints in `docs/02-data-and-api-contracts.md` and Threads 2–4 in `docs/03-kiro-execution-plan.md`
- [ ] Phase B (Kiro): Implement `backend/core/`, `backend/runtime/`, `backend/compiler/`, `backend/workloads/`, `backend/api/`, `backend/main.py`, `backend/tests/`, and `backend/openapi.json`
- [ ] Phase C: Connect frontend Control Tower to frozen backend OpenAPI/SSE contracts and execute end-to-end live demo verification
