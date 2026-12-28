# BeGraphino

**MAST-Guided Agentic Workflow Compiler & Governed Runtime**

*Built for the Zyrelyx Global AI Hackathon*

> [!IMPORTANT]
> **Project Status (Phase A Foundation & Contracts Frozen — Backend Implementation Pending):**
> This repository contains the Phase A architectural documentation, frozen data/API contracts, package skeleton, backend configuration/deployment manifests, and the buildable enterprise Control Tower frontend shell. Core Python backend logic (`backend/core/`, `backend/runtime/`, `backend/compiler/`, `backend/workloads/`, `backend/api/`, `backend/main.py`, `backend/tests/`) is reserved for the 4-thread Kiro backend implementation phase.

---

## 1. Concise Project Thesis

Multi-agent LLM workflows fail frequently in production while automated workflow search optimizes blindly for scalar scores. **BeGraphino** closes the loop between **build-time topology compilation**, **governed runtime execution**, and **deterministic assertion verification**—using structured failure taxonomy telemetry (MAST), Pareto-aware heterogeneous model routing, cryptographic MCP tool firewalling, and hash-chained audit logs.

---

## 2. Problem Statement and Motivation

Empirical analysis in **MAST** *(Cemri et al., UC Berkeley, NeurIPS 2025)* reports **41%–86.7% failure rates** across multi-agent LLM systems, driven by:

- **System design flaws:** `44.2%`
- **Inter-agent misalignment:** `32.3%`
- **Inadequate verification:** `23.5%`

Meanwhile, automated workflow search methods such as **AFlow** *(Zhang et al., ICLR 2025)* optimize graphs from a scalar score alone without attributing *why* a graph failed. In production environments with schema/webhook drift, transient `429` throttling, poisoned or rug-pulled MCP tools, and irreversible write operations, unverified prose handoffs and `exec()`-style orchestration create unacceptable reliability and security risks.

BeGraphino addresses both gaps by representing workflows as a validated **Typed Workflow IR** (`WorkflowSpec`), attributing failures deterministically at runtime (`<5ms`, `0` LLM calls), and feeding failure telemetry back into MCTS topology optimization.

---

## 3. Four-Plane System Architecture

```mermaid
flowchart TB
    P1["Plane 1: API, SSE & A2A Interoperability (backend/api/)<br/>REST (/api/health, scenarios, compile, run, approve, evidence, chaos, export)<br/>SSE Live Stream (/api/events/{session_id}) | A2A (/.well-known/agent.json, /a2a/tasks/send)"]
    P2["Plane 2: Compiler Core (backend/compiler/)<br/>HALO 1-Pass Spec Parser | Typed Workflow IR (WorkflowSpec) & Python/A2A Transpiler<br/>AFlow MAST-Guided MCTS Optimizer | Puppeteer Heterogeneous Tier Router"]
    P3["Plane 3: Governed Runtime (backend/runtime/)<br/>Dual-Ledger Orchestrator | Typed Pub-Sub Artifact Pool | Signed MCP Firewall<br/>6-Mode Deterministic MAST Interceptor (<5ms) | SHA-256 Hash-Chained Evidence Tape"]
    P4["Plane 4: Executable Workload Sandbox (backend/workloads/)<br/>Sandboxed Payment/Order Microservice State + Chaos Switch<br/>4 Deterministic Scenarios + Safe Python Assertion Verifier"]

    P1 --> P2
    P2 -->|"invokes & collects (score, cost, MAST)"| P3
    P3 -->|"executes scoped MCP tools"| P4
```

---

## 4. Build-Time Compiler, Governed Runtime, and Verification Sandbox

### Build-Time Compiler (`backend/compiler/` — Planned)
- **HALO 1-Pass Spec Parser:** Converts natural-language requests into a typed `TaskSpec`.
- **Typed Workflow IR (`WorkflowSpec`):** Replaces raw `exec()` of LLM-generated code with validated nodes (`WorkflowNode`), conditional edges (`WorkflowEdge`), and governance policies (`WorkflowGovernanceConfig`).
- **MAST-Guided MCTS Optimizer:** Runs AFlow Soft Mixed-Probability MCTS ($\lambda_{\text{exp}}=0.2$, $\alpha=0.4$) with MAST-to-Mutation graph refinements and Tree-Structured Experience replay.
- **Puppeteer Heterogeneous Tier Optimizer:** Routes nodes across `titan`, `mimas`, and `deterministic` tiers optimizing $J(W) = \text{PassRate}(W) - \lambda_{\text{cost}} \cdot \min(1.0, \text{CostUSD}(W)/0.005) - \lambda_{\text{mast}} \cdot \text{MASTViolationRate}(W)$.
- **Code Transpiler:** Exports verified `WorkflowSpec` graphs as readable Python + FastAPI/A2A source code and an A2A `AgentCard`.

### Governed Execution Runtime (`backend/runtime/` — Planned)
- **Dual-Ledger Orchestrator:** Tracks plan state (`TaskLedger`) and step progress (`ProgressLedger`) with automatic stall reset (`stall_count > 2`, `max_steps = 12`) and `GroundingHint` injection.
- **Typed Pub-Sub Artifact Pool:** Enforces Pydantic v2 schema contracts between subscribed and published artifacts.
- **Signed MCP Tool Registry & Firewall (`SignedMCPFirewall`):** Enforces SHA-256 manifest checks (`BLOCK_RUG_PULL`), injection/exfiltration screening (`BLOCK_POISONING`), namespace uniqueness (`BLOCK_SHADOWING`), and 3-tier reversibility gating (`READ_ONLY`, `REVERSIBLE_WRITE`, `IRREVERSIBLE_WRITE` -> `REQUIRE_APPROVAL` / `DENIED_BY_HUMAN`).
- **6-Mode Deterministic MAST Interceptor:** Evaluates `FM-1.3`, `FM-1.5`, `FM-2.4`, `FM-2.6`, `FM-3.1`, and `FM-3.2` in `<5ms` with `0` LLM calls.
- **SHA-256 Evidence Tape & SQLite WAL:** Cryptographically hash-chains every execution step, verdict, and MAST alert across 5 SQLite WAL tables, emitting typed SSE telemetry.

### Executable Verification Sandbox (`backend/workloads/` — Planned)
- **Payment/Order Microservice State + Chaos Switch:** Deterministic sandbox exercising four production failure modes graded strictly by Python assertions (`DeterministicVerifier`, never LLM-as-judge):
  1. Schema / Webhook drift
  2. HTTP 429 retry storm
  3. Poisoned / rug-pulled MCP tool
  4. Irreversible IAM configuration regression

---

## 5. Research Foundation Mapping

| # | Foundation | Citation | BeGraphino Mechanism |
|---|---|---|---|
| 1 | **MAST** | Cemri et al., UC Berkeley, *NeurIPS 2025* | 6 live deterministic detectors (`FM-1.3`, `FM-1.5`, `FM-2.4`, `FM-2.6`, `FM-3.1`, `FM-3.2`), MAST-guided MCTS feedback, cyclic verifier topology (+15.6%) |
| 2 | **Magentic-One** | Fourney et al., Microsoft Research, *2024* | `TaskLedger` + `ProgressLedger` dual-ledger orchestration (-31% without), `stall_count > 2` reset, 3-tier action reversibility |
| 3 | **AFlow** | Zhang et al., *ICLR 2025* | Soft Mixed-Probability MCTS, composable operators, Tree-Structured Experience, small-model Pareto dominance (4.55%–8.05% cost) |
| 4 | **Puppeteer** | Dang et al., *NeurIPS 2025* | Heterogeneous `titan` vs. `mimas` routing, accuracy-cost reward ($r - \lambda C_t$), cyclic compaction |
| 5 | **Agent Interoperability Protocols Survey** | Ehtesham et al., *2025* | Signed MCP (`BLOCK_RUG_PULL`, `BLOCK_POISONING`, `BLOCK_SHADOWING`) + A2A `AgentCard` (`/.well-known/agent.json`, `/a2a/tasks/send`) |
| 6 | **MetaGPT** | Hong et al., *ICLR 2024* | Typed Pydantic artifacts, Shared Pub-Sub Pool, bounded 3-retry executable feedback |
| 7 | **HALO** | Hou et al., *2025* | 1-pass structured spec parser (+5.3%), step-wise decomposition (+11.3%), Byzantine `>=66%` early-stop consensus |
| 8 | **AutoGen** | Wu et al., Microsoft Research, *2023* | Isolated-memory `AdversarialSafeguard` (+8% to +35% F1), `GroundingHint` (+15%), deterministic validator |
| 9 | **ChatDev** | Qian et al., *ACL 2024* | `DehallucinateClarifier` targeted lookup, short-term vs. verified long-term phase memory |
| 10 | **LLM-based Multi-Agents Survey** | Guo et al., *2024* | 4-layer taxonomy (Interface, Profiling, Communication, Capability Acquisition) & cascading hallucination defense |

---

## 6. Technology Stack

- **Backend (Planned / Configured in `backend/pyproject.toml`):** Python `>=3.12`, FastAPI, Uvicorn (`uvicorn[standard]`), `sse-starlette`, Pydantic `>=2.9`, `pydantic-settings`, `aiosqlite` (SQLite WAL mode), `google-genai`, `httpx`, `pytest`, `pytest-asyncio`, `ruff`.
- **Frontend (Scaffolded & Buildable in `frontend/`):** Vite, React, TypeScript, Tailwind CSS, `lucide-react`, `recharts`, `@xyflow/react`.
- **Deployment Targets:** Render (Python Web Service via `render.yaml` / `backend/Dockerfile`) and Vercel (static SPA via `frontend/vercel.json`).

---

## 7. Repository Structure

```text
BeGraphino/
├── .kiro/
│   └── steering/
│       └── 00-begraphino-steering.md   # Kiro engineering constraints
├── docs/
│   ├── 00-PROJECT-CONTEXT.md           # Consolidated project context
│   ├── 01-system-architecture.md       # 4-plane architecture, formulas & detector specs
│   ├── 02-data-and-api-contracts.md    # Frozen Pydantic v2 models, SQLite DDL & API routes
│   └── 03-kiro-execution-plan.md       # 4 isolated Kiro implementation threads
├── backend/
│   ├── api/                            # Empty __init__.py (Kiro-owned)
│   ├── compiler/                       # Empty __init__.py (Kiro-owned)
│   ├── core/                           # Empty __init__.py (Kiro-owned)
│   ├── fixtures/                       # .gitkeep
│   ├── runtime/                        # Empty __init__.py (Kiro-owned)
│   ├── tests/                          # Empty __init__.py (Kiro-owned)
│   ├── workloads/                      # Empty __init__.py (Kiro-owned)
│   ├── .env.example                    # Model cascade & runtime env template
│   ├── Dockerfile                      # Container spec (runnable post-Kiro)
│   └── pyproject.toml                  # Python dependencies & pytest/ruff config
├── frontend/
│   ├── src/                            # Two-Act Control Tower UI shell
│   ├── .env.example                    # VITE_API_BASE_URL template
│   ├── package.json
│   ├── tsconfig.json
│   ├── vercel.json                     # SPA fallback rewrite config
│   └── vite.config.ts
├── .gitignore
├── LICENSE                             # MIT License
├── README.md
└── render.yaml                         # Render Blueprint for backend
```

---

## 8. Local Development Quick Start

### Frontend (Available Now)

```bash
cd frontend
cp .env.example .env
npm install
npm run dev
```

To create a production bundle:

```bash
cd frontend
npm run build
```

### Backend (Available After Kiro Implementation)

> [!NOTE]
> `backend/main.py` and the Python modules inside `backend/` are intentionally empty prior to Kiro execution. The commands below become executable once Kiro completes Threads 1–4.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e "./backend[dev]"
cp backend/.env.example backend/.env
# Add your GEMINI_API_KEY in backend/.env for live calls
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

---

## 9. Testing and Verification Instructions

- **Frontend Build Verification (Executable Now):**
  ```bash
  cd frontend && npm run build && npm run lint
  ```
- **Backend Verification (Pending Kiro Implementation):**
  Once Kiro implements `backend/tests/`, run unit tests using deterministic `MockLLMClient` fixtures (no live Gemini API calls unless `--run-live` is supplied):
  ```bash
  pytest backend/tests
  ruff check backend
  ```

---

## 10. Deployment Architecture and Render / Vercel Notes

- **Backend on Render ([render.yaml](./render.yaml) & [backend/Dockerfile](./backend/Dockerfile)):**
  - Uses Python runtime (`3.12`), installs `./backend`, configures `healthCheckPath: /api/health`, and launches `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`.
  - Secret `GEMINI_API_KEY` has `sync: false` and must be entered in the Render dashboard.
  - Container and Blueprint deployments become runnable after Kiro implements `backend/main.py` and `GET /api/health`.
- **Frontend on Vercel ([frontend/vercel.json](./frontend/vercel.json)):**
  - Set Root Directory to `frontend`, build command `npm run build`, output directory `dist`.
  - Configure `VITE_API_BASE_URL` in Vercel environment variables to point to the deployed Render service URL, and add that Vercel origin to `CORS_ORIGINS` on Render.

---

## 11. Environment Variable Configuration

### Backend (`backend/.env.example`)

| Variable | Default / Example | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | `your_gemini_free_tier_key_here` | Google GenAI API key (never commit real keys) |
| `TITAN_PRIMARY_MODEL` | `gemini-helium` | Primary Titan reasoning model |
| `TITAN_FALLBACK_MODEL` | `gemini-4-hydrogen` | Secondary Titan fallback |
| `TITAN_TERTIARY_MODEL` | `gemini-3.8-flash` | Tertiary Titan fallback |
| `MIMAS_PRIMARY_MODEL` | `gemini-3.1-flash-lite` | Primary lightweight Mimas model |
| `MIMAS_FALLBACK_MODEL` | `gemini-3.5-flash-lite` | Secondary lightweight Mimas fallback |
| `TITAN_RPM` | `4` | Local token-bucket RPM throttle for Titan models |
| `MIMAS_RPM` | `12` | Local token-bucket RPM throttle for Mimas models |
| `SQLITE_DB_PATH` | `./begraphino.db` | SQLite WAL database file path |
| `CORS_ORIGINS` | `http://localhost:5173` | Allowed frontend origins |

*Model verification note:* All five model IDs match `ai.google.dev` documentation as of December 2026 (`gemini-3.1-flash-lite` has a scheduled shutdown on May 7, 2027 with `gemini-3.5-flash-lite` as recommended successor; `gemini-3.8-flash` pricing transitions from promo `$0.75/$3.75` to standard `$1.50/$7.50` per 1M tokens on January 1, 2027). Free-tier billing (`$0`, prompts may be used for product improvement) is distinct from the Standard Paid Tier USD rates used for Pareto cost analysis. Live project quota availability on your specific `GEMINI_API_KEY` must be verified in Google AI Studio.

### Frontend (`frontend/.env.example`)

| Variable | Default / Example | Purpose |
|---|---|---|
| `VITE_API_BASE_URL` | `http://localhost:8000` | Backend API base URL consumed at build/runtime |

---

## 12. Security and Governance Overview

- **No `exec()` of LLM Code:** Workflows compile strictly into Pydantic `WorkflowSpec` graphs executed deterministically and exported as inspectable Python + FastAPI/A2A modules.
- **Tool Firewalling:** `SignedMCPFirewall` validates SHA-256 manifest hashes (`BLOCK_RUG_PULL`), screens for tool poisoning and secret exfiltration (`BLOCK_POISONING`), blocks namespace collisions (`BLOCK_SHADOWING`), and gates `IRREVERSIBLE_WRITE` actions on human approval (`REQUIRE_APPROVAL` / `DENIED_BY_HUMAN`).
- **Verifiable Completion:** Only `DeterministicVerifier` can transition a run to `COMPLETED`.
- **Tamper-Evident Auditability:** Every action, policy decision, retry, and MAST flag appends to a SHA-256 hash-chained Evidence Tape persisted across SQLite WAL (`evidence_tape`).

---

## 13. Third-Party and Open-Source Attribution

- **Google GenAI SDK (`google-genai`)** and Gemini Developer API (`ai.google.dev`) — LLM inference client and model cascade.
- **Backend Libraries:** FastAPI, Uvicorn, `sse-starlette`, Pydantic / `pydantic-settings`, `aiosqlite`, HTTPX, pytest, `pytest-asyncio`, Ruff.
- **Frontend Libraries:** Vite, React, TypeScript, Tailwind CSS, Lucide React, Recharts, React Flow (`@xyflow/react`).
- **Academic Foundations:** MAST (Cemri et al., NeurIPS 2025), Magentic-One (Fourney et al., 2024), AFlow (Zhang et al., ICLR 2025), Puppeteer (Dang et al., NeurIPS 2025), Agent Interoperability Protocols Survey (Ehtesham et al., 2025), MetaGPT (Hong et al., ICLR 2024), HALO (Hou et al., 2025), AutoGen (Wu et al., 2023), ChatDev (Qian et al., ACL 2024), and LLM-based Multi-Agents Survey (Guo et al., 2024).

---

## 14. Project Status and Contribution Information

- **Current Phase:** Phase A.2 complete (master context, architecture, frozen data/API contracts, 4-thread Kiro execution plan, backend skeleton/config, and buildable frontend Control Tower shell).
- **Next Phase:** Execute Kiro Threads 1–4 per [docs/03-kiro-execution-plan.md](./docs/03-kiro-execution-plan.md), then wire the frontend Control Tower to `backend/openapi.json`.
- **License:** [MIT License](./LICENSE) — Copyright (c) 2026 Binayak Roy.
