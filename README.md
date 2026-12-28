# BeGraphino

**MAST-Guided Agentic Workflow Compiler & Governed Runtime**

*Built for the Zyrelyx Global AI Hackathon*

> [!IMPORTANT]
> **Project Status (Phase A Foundation Complete — Backend Implementation Pending):**
> This repository currently contains the Phase A architectural documentation, package skeleton, backend configuration/deployment manifests, and the buildable enterprise Control Tower frontend shell. Core Python backend logic (`backend/core/`, `backend/runtime/`, `backend/compiler/`, `backend/workloads/`, `backend/api/`, `backend/main.py`, `backend/tests/`) has **not** been implemented yet and is reserved for the Kiro backend implementation phase.

---

## 1. Concise Project Thesis

Multi-agent LLM workflows fail frequently in production while automated workflow search optimizes blindly for scalar scores. **BeGraphino** closes the loop between **build-time topology compilation**, **governed runtime execution**, and **deterministic assertion verification**—using structured failure taxonomy telemetry (MAST), Pareto-aware heterogeneous model routing, cryptographic MCP tool firewalling, and hash-chained audit logs.

---

## 2. Problem Statement and Motivation

Empirical analysis in **MAST** *(Cemri et al., NeurIPS 2025)* reports **41%–86.7% failure rates** across multi-agent LLM systems, driven by:

- **System design flaws:** `44.2%`
- **Inter-agent misalignment:** `32.3%`
- **Inadequate verification:** `23.5%`

Meanwhile, automated workflow search methods such as **AFlow** *(ICLR 2025)* optimize graphs from a scalar score alone without attributing *why* a graph failed. In production environments with schema drift, transient `429` throttling, poisoned or rug-pulled MCP tools, and irreversible write operations, unverified prose handoffs and `exec()`-style orchestration create unacceptable reliability and security risks.

BeGraphino addresses both gaps by representing workflows as a validated **Typed Workflow IR** (`WorkflowSpec`), attributing failures deterministically at runtime, and feeding failure telemetry back into MCTS topology optimization.

---

## 3. Four-Plane System Architecture

```mermaid
flowchart TB
    P1["Plane 1: API, SSE & A2A Interoperability (backend/api/)<br/>REST Endpoints | SSE Live Stream (/api/events/{session_id}) | A2A (/.well-known/agent.json, /a2a/tasks)"]
    P2["Plane 2: Compiler Core (backend/compiler/)<br/>HALO 1-Pass Spec Parser | Typed Workflow IR (WorkflowSpec) & Python/A2A Transpiler<br/>MAST-Guided MCTS Optimizer | Puppeteer Heterogeneous Tier Router"]
    P3["Plane 3: Governed Runtime (backend/runtime/)<br/>Dual-Ledger Orchestrator | Typed Pub-Sub Artifact Pool | Signed MCP Firewall<br/>6-Mode Deterministic MAST Interceptor | SHA-256 Hash-Chained Evidence Tape"]
    P4["Plane 4: Executable Workload Sandbox (backend/workloads/)<br/>Sandboxed Payment/Order Microservice State + Chaos Switch<br/>4 Deterministic Scenarios + Python Assertion Verifier"]

    P1 --> P2
    P2 -->|"invokes & collects (score, cost, MAST)"| P3
    P3 -->|"executes scoped MCP tools"| P4
```

---

## 4. Build-Time Compiler, Governed Runtime, and Verification Sandbox

### Build-Time Compiler (`backend/compiler/` — Planned)
- **HALO 1-Pass Spec Parser:** Converts task instructions into a typed `TaskSpec`.
- **Typed Workflow IR (`WorkflowSpec`):** Replaces raw `exec()` of LLM-generated code with validated nodes (`WorkflowNode`), conditional edges (`WorkflowEdge`), and governance policies (`WorkflowGovernanceConfig`).
- **MAST-Guided MCTS Optimizer:** Runs Soft Mixed-Probability MCTS with experience feedback driven by accuracy, commercial shadow cost, and MAST failure penalties.
- **Puppeteer Heterogeneous Tier Optimizer:** Assigns each node to `titan` (reasoning), `mimas` (high-throughput Flash-Lite), or `deterministic` (zero-LLM assertion logic).
- **Code Transpiler:** Exports verified `WorkflowSpec` graphs as readable Python + FastAPI/A2A source code.

### Governed Execution Runtime (`backend/runtime/` — Planned)
- **Dual-Ledger Orchestrator:** Tracks plan state (`TaskLedger`) and step progress (`ProgressLedger`) with automatic stall reset (`stall_reset_threshold = 2`, `max_steps = 12`).
- **Typed Pub-Sub Artifact Pool:** Enforces Pydantic v2 schema contracts between subscribed and published artifacts.
- **Signed MCP Tool Registry & Firewall (`SignedMCPFirewall`):** Enforces SHA-256 integrity checks (`BLOCK_RUG_PULL`), tool-poisoning pattern screening (`BLOCK_POISONING`), namespace shadowing checks (`BLOCK_SHADOWING`), and 3-tier reversibility gating (`READ_ONLY`, `REVERSIBLE_WRITE`, `IRREVERSIBLE_WRITE` -> `REQUIRE_APPROVAL` / `DENIED_BY_HUMAN`).
- **6-Mode Deterministic MAST Interceptor:** Monitors `FM-1.3`, `FM-1.5`, `FM-2.4`, `FM-2.6`, `FM-3.1`, and `FM-3.2` in real time.
- **SHA-256 Evidence Tape & SQLite WAL:** Cryptographically hash-chains every execution step, verdict, and MAST alert, emitting typed SSE telemetry.

### Executable Verification Sandbox (`backend/workloads/` — Planned)
- **Payment/Order Microservice State + Chaos Switch:** Deterministic sandbox exercising four production failure modes graded strictly by Python assertions (`DeterministicVerifier`, never LLM-as-judge):
  1. Schema drift
  2. HTTP 429 retry storm
  3. Poisoned / rug-pulled MCP tool
  4. Irreversible IAM configuration regression

---

## 5. Research Foundation Mapping

> [!NOTE]
> The table below reflects all research and protocol foundations present in the workspace documentation. Items where formal bibliographic metadata or the 10th foundation were omitted from the initial workspace files are explicitly marked pending rather than fabricated.

| # | Foundation | Supplied Citation | Planned BeGraphino Mechanism |
|---|---|---|---|
| 1 | **MAST** | Cemri et al., NeurIPS 2025 | 6-mode deterministic interceptor (`FM-1.3`, `FM-1.5`, `FM-2.4`, `FM-2.6`, `FM-3.1`, `FM-3.2`) and MAST-aware MCTS reward shaping |
| 2 | **AFlow** | ICLR 2025 | Typed Workflow IR (`WorkflowSpec`), operator vocabulary, Soft Mixed-Probability MCTS with experience |
| 3 | **Puppeteer** | *(Citation not supplied)* | Heterogeneous model-tier routing (`mimas`, `titan`, `deterministic`) for Pareto accuracy-cost-safety balance |
| 4 | **HALO** | *(Citation not supplied)* | 1-pass specification parser to typed `TaskSpec` |
| 5 | **Magentic-One** | *(Citation not supplied)* | `TaskLedger` + `ProgressLedger` dual-ledger orchestration with `stall_reset_threshold = 2` |
| 6 | **MetaGPT** | *(Citation not supplied)* | Typed Pub-Sub Artifact Pool with Pydantic v2 schema handoffs |
| 7 | **MCP Security** | Model Context Protocol *(citation not supplied)* | `SignedMCPFirewall` (SHA-256 rug-pull, poisoning, shadowing, 3-tier reversibility gating) |
| 8 | **A2A Protocol** | Agent2Agent Protocol *(spec not supplied)* | `GET /.well-known/agent.json`, `POST /a2a/tasks`, and FastAPI/A2A transpiler export |
| 9 | **Byzantine Consensus & Adversarial Safeguards** | *(Referenced via `byzantine_consensus_threshold = 0.66`, `EnsembleVote`, `AdversarialSafeguard`)* | Consensus threshold (`0.66`) and adversarial safeguards against compromised or premature completion |
| 10 | **`[PENDING SPECIFICATION]`** | *10th foundation not supplied in source docs* | Reserved for the 10th paper from the standalone master context once provided |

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
│   ├── 01-system-architecture.md       # 4-plane architecture & model cascade
│   ├── 02-data-and-api-contracts.md    # Typed IR contracts & pending schema gaps
│   └── 03-kiro-execution-plan.md       # Thread-scoped Kiro backend plan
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
> `backend/main.py` and the Python modules inside `backend/` are intentionally empty prior to Kiro execution. The commands below become executable once Kiro finishes implementing `backend/`.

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
  cd frontend && npm run build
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
  - Uses Python runtime (`3.12`), installs `./backend`, and launches `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`.
  - Secret `GEMINI_API_KEY` has `sync: false` and must be entered in the Render dashboard.
  - `healthCheckPath` is omitted until a dedicated health endpoint is frozen in `docs/02-data-and-api-contracts.md`.
  - Container and Blueprint deployments become runnable after Kiro implements `backend/main.py`.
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
- **Tool Firewalling:** `SignedMCPFirewall` validates SHA-256 tool hashes (`BLOCK_RUG_PULL`), screens for tool poisoning (`BLOCK_POISONING`) and shadowing (`BLOCK_SHADOWING`), and gates `IRREVERSIBLE_WRITE` actions on human approval (`REQUIRE_APPROVAL` / `DENIED_BY_HUMAN`).
- **Verifiable Completion:** Only `DeterministicVerifier` can transition a run to `COMPLETED`.
- **Tamper-Evident Auditability:** Every action, policy decision, retry, and MAST flag appends to a SHA-256 hash-chained Evidence Tape persisted in SQLite WAL.

---

## 13. Third-Party and Open-Source Attribution

- **Google GenAI SDK (`google-genai`)** and Gemini Developer API (`ai.google.dev`) — LLM inference client and model cascade.
- **Backend Libraries:** FastAPI, Uvicorn, `sse-starlette`, Pydantic / `pydantic-settings`, `aiosqlite`, HTTPX, pytest, `pytest-asyncio`, Ruff.
- **Frontend Libraries:** Vite, React, TypeScript, Tailwind CSS, Lucide React, Recharts, React Flow (`@xyflow/react`).
- **Academic Foundations:** MAST (Cemri et al., NeurIPS 2025), AFlow (ICLR 2025), and architectural concepts attributed to Puppeteer, HALO, Magentic-One, MetaGPT, MCP, and A2A (see [docs/00-PROJECT-CONTEXT.md](./docs/00-PROJECT-CONTEXT.md)).

---

## 14. Project Status and Contribution Information

- **Current Phase:** Phase A repository setup, documentation audit, and frontend Control Tower foundation complete.
- **Next Phase:** Complete the pending contract definitions in [docs/02-data-and-api-contracts.md](./docs/02-data-and-api-contracts.md), then execute Kiro backend implementation per [docs/03-kiro-execution-plan.md](./docs/03-kiro-execution-plan.md).
- **License:** [MIT License](./LICENSE) — Copyright (c) 2026 Binayak Roy.
