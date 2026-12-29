# BeGraphino — Master Project Context

> [!NOTE]
> **Single Consolidated Context:** This document unifies BeGraphino's hackathon mandate, ten research foundations, four-plane architecture, mathematical compiler formulations, deterministic verification sandbox, Gemini model cascade, repository boundaries, and two-act demonstration script.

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
10. [Two-Act Live Demonstration (3 Minutes)](#10-two-act-live-demonstration-3-minutes)
11. [Non-Negotiable Engineering Invariants and Submission Checklist](#11-non-negotiable-engineering-invariants-and-submission-checklist)

---

## 1. Project Identity and Mission

- **Project Name:** BeGraphino
- **Subtitle:** MAST-Guided Agentic Workflow Compiler & Governed Runtime
- **Event:** Zyrelyx Global AI Hackathon
- **Mission:** Eliminate silent multi-agent failures, opaque topology search, and ungoverned tool execution by compiling natural-language task specifications into typed, verifiable multi-agent workflow IR graphs (`WorkflowSpec`) and executing them inside a deterministic, failure-aware, cryptographically audited control plane.

---

## 2. Hackathon Requirements and Judging Rubric

- **Event Profile:** Zyrelyx Global AI Hackathon (student-only)
- **Key Schedule:**
  - **Submission Deadline:** Dec 31, 2026 @ 8:45 PM IST
  - **Asynchronous Judging:** Jan 1–8, 2027
  - **Winners Announced:** Jan 9, 2027
- **Judging Rubric (100%):**
  | Criterion | Weight |
  |---|---|
  | Technical Architecture & Engineering Depth | **35%** |
  | Innovation & Originality | **25%** |
  | Real-World Utility & Scalability | **25%** |
  | Execution & Demo Clarity | **15%** |
- **Judging Panel:**
  - **Amit Kala** — Lighthouse Labs (AgentLighthouse & access-control)
  - **Carmen Ragg** — Associate Partner, McKinsey & Company
  - **Sai Santhosh** — AI PM & Researcher
  - **Kobi Tioro** — AI Product Leader
- **Sponsor:** **Adaption Labs** (\$15,000 in infrastructure credits/licenses)

---

## 3. Core Architectural Thesis

Multi-agent LLM systems suffer **41%–86.7% failure rates** primarily due to:

- **System design flaws:** 44.2%
- **Inter-agent misalignment:** 32.3%
- **Inadequate verification:** 23.5%

*(Cemri et al., UC Berkeley, MAST, NeurIPS 2025).*

Meanwhile, automated workflow search methods such as **AFlow** *(Zhang et al., ICLR 2025)* optimize workflow topologies using only a scalar score, remaining blind to *why* a graph failed.

**BeGraphino** unifies three research lineages into one closed-loop control plane:

1. **Build-Time Compiler:** Compiles a task specification into a Pareto-optimal, heterogeneous multi-agent Typed Workflow IR (`WorkflowSpec`) using Soft Mixed-Probability MCTS guided directly by **MAST failure telemetry** and **accuracy-cost-safety rewards**.
2. **Governed Execution Runtime:** Executes every workflow over a **Dual-Ledger state machine** (`TaskLedger` + `ProgressLedger` with `stall_count > 2` reset) and **Typed Pub-Sub Artifact Pool**, enforced by a **Signed MCP Tool Firewall**, a **real-time 6-mode deterministic MAST Interceptor**, and a **SHA-256 Hash-Chained Evidence Tape**.
3. **Executable Verification Workload:** Benchmarks and live-demonstrates workflows against **4 deterministic production scenarios** graded by real Python contract assertions rather than LLM-as-judge heuristics.

---

## 4. Research Foundations and Implementation Mapping

| # | Research Foundation | Citation | Core Finding / Mechanism | Concrete BeGraphino Implementation Mapping | Target Module |
|---|---|---|---|---|---|
| 1 | **MAST** | Cemri et al., UC Berkeley, *NeurIPS 2025* | 14 failure modes across multi-agent systems; cyclic verifier topology improves reliability (+15.6%) | 6 live deterministic detectors (`FM-1.3`, `FM-1.5`, `FM-2.4`, `FM-2.6`, `FM-3.1`, `FM-3.2`) + MAST-guided MCTS feedback + cyclic `DeterministicVerifier` | `backend/runtime/`, `backend/compiler/` |
| 2 | **Magentic-One** | Fourney et al., Microsoft Research, *2024* | Dual Ledgers (`TaskLedger` + `ProgressLedger`, -31% without), `stall_count > 2` reset, 3-tier action reversibility | `TaskLedger` + `ProgressLedger` state machine, `stall_reset_threshold = 2`, 3-tier `ReversibilityTier` (`READ_ONLY`, `REVERSIBLE_WRITE`, `IRREVERSIBLE_WRITE`) | `backend/runtime/` |
| 3 | **AFlow** | Zhang et al., *ICLR 2025* | Soft Mixed-Probability MCTS, composable operators, Tree-Structured Experience, small-model Pareto dominance (4.55%–8.05% cost) | `WorkflowSpec` IR, 7-operator vocabulary, Soft Mixed-Probability Selection ($k=3$ + Round-0 baseline, $\lambda_{\text{exp}}=0.2$, $\alpha=0.4$), `mcts_nodes` experience log | `backend/compiler/` |
| 4 | **Puppeteer** | Dang et al., *NeurIPS 2025* | Heterogeneous model routing, accuracy-cost reward ($r - \lambda \cdot C_t$), cyclic compaction | Titan vs. Mimas vs. Deterministic routing, composite objective $J(W)$ with $\lambda_{\text{cost}}=0.15$ and $\lambda_{\text{mast}}=0.25$ | `backend/compiler/` |
| 5 | **Agent Interoperability Protocols Survey** | Ehtesham et al., *2025* | Signed MCP tool security (rug-pull, poisoning, shadowing mitigations) + A2A Agent Card interoperability | `SignedMCPFirewall` (`BLOCK_RUG_PULL`, `BLOCK_POISONING`, `BLOCK_SHADOWING`) + `GET /.well-known/agent.json` & `POST /a2a/tasks/send` | `backend/runtime/`, `backend/api/` |
| 6 | **MetaGPT** | Hong et al., *ICLR 2024* | Typed Pydantic artifacts, Shared Pub-Sub Pool, bounded 3-retry executable feedback | `subscribed_artifacts` / `published_artifact` Pydantic handoffs + `max_retries <= 3` bounded execution feedback | `backend/runtime/` |
| 7 | **HALO** | Hou et al., *2025* | 1-pass structured spec parser (+5.3%), step-wise decomposition (+11.3%), Byzantine >=66% early-stop consensus | HALO 1-pass parser -> `TaskSpec`, step-wise operator decomposition, `byzantine_consensus_threshold = 0.66` on `EnsembleVote` | `backend/compiler/`, `backend/runtime/` |
| 8 | **AutoGen** | Wu et al., Microsoft Research, *2023* | Isolated-memory `AdversarialSafeguard` (+8% to +35% F1), `GroundingHint` (+15%), deterministic validator | `AdversarialSafeguard` isolated context check, `active_grounding_hints` on stall reset, deterministic contract verification | `backend/runtime/`, `backend/workloads/` |
| 9 | **ChatDev** | Qian et al., *ACL 2024* | `DehallucinateClarifier` targeted lookup, short-term vs. verified long-term phase memory | `DehallucinateClarifier` operator triggered on `FM-2.4` missing fields + verified `TaskLedger.verified_facts` separation | `backend/compiler/`, `backend/runtime/` |
| 10 | **LLM-based Multi-Agents Survey** | Guo et al., *2024* | 4-layer taxonomy (Interface, Profiling, Communication, Capability Acquisition) & cascading hallucination defense | Strict boundary separation across the 4 planes and typed schema validation to arrest cascading hallucinations | `backend/` (system-wide) |

---

## 5. Four-Plane System Architecture

```mermaid
flowchart TB
    P1["Plane 1: API, SSE & A2A Interoperability (backend/api/)<br/>REST (/api/health, /api/scenarios, /api/compile/*, /api/runs/*, /api/sandbox/chaos)<br/>SSE Live Stream (/api/events/{session_id}) | A2A (/.well-known/agent.json, /a2a/tasks/send)"]
    P2["Plane 2: Compiler Core (backend/compiler/)<br/>HALO 1-Pass Spec Parser | Typed Workflow IR (WorkflowSpec) & Python/A2A Transpiler<br/>AFlow MAST-Guided MCTS Optimizer | Puppeteer Heterogeneous Tier Optimizer"]
    P3["Plane 3: Governed Runtime (backend/runtime/)<br/>Dual-Ledger Executor | Typed Pub-Sub Artifact Pool (artifacts.py) | Fail-Closed Signed MCP Firewall<br/>6-Mode Deterministic MAST Interceptor (0.005 ms mean) | SHA-256 Evidence Tape"]
    P4["Plane 4: Executable Workload Sandbox (backend/workloads/)<br/>Sandboxed Payment/Order Microservice State + Chaos Switch<br/>4 Deterministic Scenarios + Safe Python Assertion Verifier"]

    P1 --> P2
    P2 -->|"invokes & collects (score, cost, MAST)"| P3
    P3 -->|"executes scoped MCP tools"| P4
```

### Plane Breakdown

1. **Plane 1 — API, SSE & A2A Interoperability (`backend/api/`):** Exposes health, scenario listing, compile/export, run/approve, evidence tape retrieval, chaos controls, live SSE streaming (`/api/events/{session_id}`), and A2A discovery/JSON-RPC 2.0 (`GET /.well-known/agent.json`, `POST /a2a/tasks/send`).
2. **Plane 2 — Compiler Core (`backend/compiler/`):** Parses raw requests into `TaskSpec`, executes AFlow Soft Mixed-Probability MCTS with MAST-guided mutations and Puppeteer heterogeneous tier routing (`titan` / `mimas` / `deterministic`), and transpiles winning `WorkflowSpec` graphs into clean Python + FastAPI/A2A source.
3. **Plane 3 — Governed Runtime (`backend/runtime/`):** Runs `WorkflowSpec` graphs over `TaskLedger` + `ProgressLedger` (`stall_reset_threshold = 2`), enforces typed Pydantic pub-sub handoffs (`artifacts.py`), mediates every tool call through a fail-closed `SignedMCPFirewall` (`enable_mcp_firewall=False` is ignored; Round-0 baselines still fail `mcp_poison` cleanly as `BLOCKED` because they lack `on_block` edges and `AdversarialSafeguard`), checks 6 deterministic MAST invariants in `0.005 ms mean / 0.007 ms p99 / 0.19 ms max` across `5,000` evaluations with `0` LLM calls, and appends SHA-256 hash-chained `EvidenceEntry` records to SQLite WAL.
4. **Plane 4 — Executable Workload Sandbox (`backend/workloads/`):** Simulates stateful Payment/Order microservice operations under toggleable chaos switches, evaluated exclusively by deterministic Python assertions (`DeterministicVerifier`).

---

## 6. Executable Verification Workload and Deterministic Scenarios

Workflows are evaluated against a stateful **Payment/Order Microservice Sandbox** (`backend/workloads/`) equipped with controllable chaos switches (`ChaosConfig`) and a **Python Assertion Verifier** (`DeterministicVerifier`, zero LLM-as-judge):

1. **Schema / Webhook Drift:** Upstream webhook or payload contract mutation tested against strict Pydantic v2 handoffs and `DehallucinateClarifier` / schema validation.
2. **HTTP 429 Retry Storm:** Rate-limit and transient failure pressure testing token-bucket throttling, jittered exponential backoff, and cascade fallback across Gemini tiers.
3. **Poisoned / Rug-Pulled MCP Tool:** Tool manifest SHA-256 mutation after registration (`BLOCK_RUG_PULL`), embedded injection or secret-exfiltration patterns (`BLOCK_POISONING`), or namespace collision (`BLOCK_SHADOWING`) intercepted by `SignedMCPFirewall`.
4. **Irreversible IAM Config Regression:** High-impact `IRREVERSIBLE_WRITE` configuration mutation requiring human approval (`REQUIRE_APPROVAL` -> `AWAITING_APPROVAL` / `DENIED_BY_HUMAN`) and verified state invariants.

---

## 7. Gemini Model Cascade and Resilience Strategy

All LLM calls MUST be routed through `backend/core/llm_client.py` using the official `google-genai` SDK (`from google import genai`, `from google.genai import types`).

### 7.1 Proposed Model Cascade & Authoritative Verification Status

Authoritative Google AI Studio (`ai.google.dev`) documentation check (performed Dec 29, 2026):

| Tier | Env Variable | Model Identifier | `ai.google.dev` ID Status | Free Tier Status | Standard Paid Tier Reference (USD / 1M Tokens) | Operational / Lifecycle Notes |
|---|---|---|---|---|---|---|
| Titan Primary | `TITAN_PRIMARY_MODEL` | `gemini-helium` | Verified ID | Available (free tokens; prompts may train/improve Google products; typically ~5 RPM / 250k TPM / 20 RPD) | `$1.50` input / `$7.50` output (incl. thinking) / `$0.075` cached input | 1M-token context; thinking levels: `minimal`, `low`, `medium`, `high`, `xhigh` |
| Titan Fallback | `TITAN_FALLBACK_MODEL` | `gemini-4-hydrogen` | Verified ID | Available (limited free access; typically ~5 RPM / 250k TPM / 20 RPD) | `$1.50` input / `$7.50` output (incl. thinking) / `$0.075` cached input | 1M-token context; thinking levels: `low`, `medium`, `high`, `xhigh` |
| Titan Tertiary | `TITAN_TERTIARY_MODEL` | `gemini-3.8-flash` | Verified ID | Available (limited free access; typically ~5 RPM / 250k TPM / 20 RPD) | `$0.75` input / `$3.75` output promo through **Dec 31, 2026**; **`$1.50` input / `$7.50` output effective Jan 1, 2027** | Rate step-up occurs Jan 1, 2027; Pareto cost table should track effective date |
| Mimas Primary | `MIMAS_PRIMARY_MODEL` | `gemini-3.1-flash-lite` | Verified ID | Available (typically ~15 RPM / 250k TPM / 500 RPD) | `$0.25` input (`$0.50` audio) / `$1.50` output (incl. thinking) | **Scheduled shutdown: May 7, 2027** (`-preview` shut down May 25, 2026); successor is `gemini-3.5-flash-lite` |
| Mimas Fallback | `MIMAS_FALLBACK_MODEL` | `gemini-3.5-flash-lite` | Verified ID | Available (dynamic free-tier quotas in Google AI Studio console) | `$0.30` input / `$2.50` output (incl. thinking) | Released Jul 21, 2026 as successor to `gemini-3.1-flash-lite`; no shutdown date announced |

> [!WARNING]
> **Live Account Verification Pending:** While all five model IDs and public pricing/lifecycle details above match `ai.google.dev` documentation, **actual model availability and exact project quotas on the target `GEMINI_API_KEY` remain operationally unverified** until tested against Google AI Studio (`aistudio.google.com/rate-limit`) or `--run-live`. Distinguish **Free Tier billing (\$0)** from **Standard Paid Tier USD shadow costs** used to plot the commercial Pareto cost axis.

### 7.2 Rate Limits & Resilience Controls

- **Configured Local Rate Targets:** `TITAN_RPM=4`, `MIMAS_RPM=12` (safely below typical unbilled free-tier baselines of ~5 RPM for Titan models and ~15 RPM for `gemini-3.1-flash-lite`).
- **Titan Cascade Fallback Order:** `gemini-helium` -> `gemini-4-hydrogen` -> `gemini-3.8-flash` -> `gemini-3.5-flash-lite` -> `gemini-3.1-flash-lite` (keeping `gemini-3.1-flash-lite` last as a defensive fallback; Mimas cascade: `gemini-3.1-flash-lite` -> `gemini-3.5-flash-lite`, never escalating to Titan).
- **Mandatory `llm_client.py` Mechanisms:**
  1. Per-model async sliding-window RPM rate limiter (`RequestRateLimiter`).
  2. Exponential backoff with jitter on HTTP 429 / 503 + automatic model fallback chain.
  3. Exact input/output token accounting and commercial USD shadow-cost calculation for Pareto plots.
  4. Optional SQLite prompt-hash cache (`llm_cache` table, `cache_enabled=True` by default, `bypass_cache` per request).
  5. Strict Pydantic structured output (`response_mime_type="application/json"`, `response_schema=...`) with 1 automatic JSON-repair retry.
  6. Per-request BYOK override (`api_key_override` / `X-Gemini-Api-Key`).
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
│   ├── 01-system-architecture.md       # 4-plane architecture, formulas, detectors & SQLite tables
│   ├── 02-data-and-api-contracts.md    # Frozen Pydantic v2 models, SQLite DDL & REST/SSE/A2A routes
│   └── 03-kiro-execution-plan.md       # 4 isolated Kiro threads (Core, Runtime, Compiler, API)
├── backend/                            # Kiro owns all Python logic; Phase A sets skeleton/config
│   ├── core/                           # Implemented (Thread 1): config.py, contracts.py, storage.py, event_bus.py, llm_client.py
│   ├── runtime/                        # Implemented (Thread 2): artifacts.py, mcp_firewall.py, mast_detector.py, evidence_tape.py, operators.py, executor.py
│   ├── compiler/                       # Empty __init__.py -> parser, ir, mcts, puppeteer, transpiler
│   ├── workloads/                      # Empty __init__.py -> sandbox, chaos switches, 4 scenarios, verifier
│   ├── api/                            # Empty __init__.py -> REST, SSE, A2A routers
│   ├── fixtures/                       # .gitkeep -> prewarmed compilation/demo fixtures
│   ├── tests/                          # Empty __init__.py -> conftest + test_core/runtime/compiler/api
│   ├── .env.example                    # Environment template
│   ├── Dockerfile                      # Container spec (runnable post-Kiro)
│   └── pyproject.toml                  # Python >=3.12 dependencies & pytest/ruff config
├── frontend/                           # Enterprise Control Tower Vite + React + TS + Tailwind shell
├── .gitignore
├── LICENSE                             # MIT License (Copyright (c) 2026 Binayak Roy)
├── README.md
└── render.yaml                         # Render Blueprint (healthCheckPath: /api/health)
```

### Ownership Boundaries

- **Phase A (Antigravity):** Documentation consolidation & contract freeze (`docs/` & `.kiro/steering/`), root configuration (`.gitignore`, `LICENSE`, `README.md`, `render.yaml`), backend package skeleton (empty `__init__.py` files only), `backend/pyproject.toml`, `backend/.env.example`, `backend/Dockerfile`, and the buildable frontend Control Tower foundation.
- **Phase B (Kiro — 4 Isolated Threads):**
  - Thread 1: `backend/core/` + `backend/tests/conftest.py`, `test_core.py`
  - Thread 2: `backend/runtime/` + `backend/tests/test_runtime.py`
  - Thread 3: `backend/compiler/` + `backend/tests/test_compiler.py`
  - Thread 4: `backend/workloads/`, `backend/api/`, `backend/main.py`, `backend/openapi.json`, `backend/tests/test_api.py`
- **Phase C (Post-Kiro Integration):** Wire `frontend/` API/SSE clients to `backend/openapi.json` and the frozen contracts in `docs/02-data-and-api-contracts.md`.

---

## 9. Enterprise Frontend Guidelines

- **Design Language:** Minimalist Swiss / enterprise engineering Control Tower.
- **Typography & Palette:**
  - Crisp off-white and slate surfaces.
  - `Inter` for UI copy; `JetBrains Mono` or `IBM Plex Mono` for telemetry, hashes, and IR payloads.
  - Sharp `1px` structural borders, restrained spacing, geometric alignment, unboxed geometric SVG BeGraphino logo mark.
  - Semantic status accents: Emerald (`PASS`), Amber (`WARNING` / `REQUIRE_APPROVAL`), Crimson (`BLOCK` / `MAST` flag).
- **Strictly Prohibited:** Purple gradients, neon glows, generic AI dashboard cards, excessive border-radius cards, boxed icon cards, decorative animations without functional purpose, and fake telemetry or fabricated benchmark data.

---

## 10. Two-Act Live Demonstration (3 Minutes)

- **Act 1 (0:00–1:30) — Automated MAST-Guided MCTS Compile:**
  1. Submit a task specification to the Compiler & Pareto Lab (`POST /api/compile/start`).
  2. Observe Round 0 Titan baseline failing `FM-1.3`, `FM-3.1`, and MCP poisoning checks.
  3. Watch Rounds 1–4 MCTS + MAST-targeted mutations converge to **100% pass**, **0 MAST flags**, and **60–80% lower cost** on the Pareto frontier.
  4. Export clean Python + FastAPI source and A2A `AgentCard` (`GET /api/compile/{session_id}/export`).
- **Act 2 (1:30–3:00) — Governed Runtime & Chaos Control Plane:**
  1. Deploy the compiled workflow into the live Payment/Order sandbox (`POST /api/runs/execute`).
  2. Flip Chaos Switches (`POST /api/sandbox/chaos`) triggering **Webhook Drift** and **MCP Rug-Pull**.
  3. Watch live SSE telemetry (`GET /api/events/{session_id}`): Dual-Ledger tracking (`TaskLedger` + `ProgressLedger`), `SignedMCPFirewall` hard-block (`BLOCK_RUG_PULL`), deterministic self-healing patch / `GroundingHint` recovery, and **SHA-256 Evidence Tape** cryptographic chain verification (`GET /api/runs/{run_id}/evidence`).

---

## 11. Non-Negotiable Engineering Invariants and Submission Checklist

### Engineering Invariants

1. **No dynamic code execution:** Never `exec()` LLM-generated orchestration code; execute only validated `WorkflowSpec` IR graphs and transpile clean Python + FastAPI/A2A source on export.
2. **Deterministic completion authority:** Only `DeterministicVerifier` may set `RunStatus.COMPLETED` (prevents MAST `FM-3.1` / `FM-3.2`).
3. **Mandatory fail-closed MCP firewalling:** Every tool call passes through `SignedMCPFirewall` (`enable_mcp_firewall=False` is ignored so the firewall cannot be silently bypassed; Round-0 baselines still fail `mcp_poison` cleanly as `BLOCKED` without `on_block` edges and `AdversarialSafeguard`); hash mismatches, poisoning, shadowing, and unapproved `IRREVERSIBLE_WRITE` calls MUST block and append to the SHA-256 Evidence Tape.
4. **Centralized Gemini client:** Every LLM call passes through `backend/core/llm_client.py` with sliding-window RPM limiting, backoff + cascade fallback (`gemini-helium` -> `gemini-4-hydrogen` -> `gemini-3.8-flash` -> `gemini-3.5-flash-lite` -> `gemini-3.1-flash-lite`), token/USD accounting, optional cache, and Pydantic JSON validation.
5. **No silent errors:** Failures, retries, policy blocks, and MAST flags emit typed SSE events and persist to SQLite WAL.
6. **Zero real API calls in default unit tests:** `pytest` must use `MockLLMClient` unless `--run-live` is explicitly specified.

### Known Security Trade-offs & Production Hardening

- **Approval binding without server-side HMAC secret:** `PendingApproval.approval_id` uses SHA-256 over `[run_id, node_id, tool_name, tool_hash, args_hash, nonce]` without a server-side HMAC secret (assumes SQLite DB host integrity); production hardening should sign `approval_id` with an external HMAC-SHA256 secret.
- **Narrow crash window on approval resumption:** `resume_after_approval` atomically clears `pending_approval_json` and sets `status="RUNNING"` before tool execution to prevent double execution; a crash mid-step leaves the run `RUNNING` until reconciled.

### Submission Checklist

- [x] Phase A: Master context, architecture, frozen data/API contracts, and 4-thread Kiro plan consolidated
- [x] Phase A: Root `.gitignore`, `LICENSE`, `README.md`, `render.yaml` (`healthCheckPath: /api/health`)
- [x] Phase A: Backend empty package skeleton, `pyproject.toml`, `.env.example`, `Dockerfile`
- [x] Phase A: Frontend Control Tower shell (`npm run build` and `npm run lint` verified)
- [x] Phase B (Thread 1 & Thread 2): Implemented `backend/core/` and `backend/runtime/` (`337` tests passing)
- [ ] Phase B (Kiro Threads 3–4): Implement `backend/compiler/`, `backend/workloads/`, `backend/api/`, `backend/main.py`, `backend/tests/`, and `backend/openapi.json`
- [ ] Phase C: Connect frontend Control Tower to `backend/openapi.json`, verify live Gemini quotas, record 3-minute Two-Act demo, and submit before Dec 31, 2026 @ 8:45 PM IST
