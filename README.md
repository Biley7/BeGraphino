<img src="docs/assets/begraphino-hero.svg" alt="BeGraphino — MAST-Guided Workflow Compiler & Governed Runtime" width="100%" />

<div align="center">

[![Python 3.12](https://img.shields.io/badge/Python-3.12-2563EB?style=flat-square&labelColor=0F172A&logo=python&logoColor=white)](./backend/pyproject.toml)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-059669?style=flat-square&labelColor=0F172A&logo=fastapi&logoColor=white)](https://begraphino-api.onrender.com/api/health)
[![React + TypeScript](https://img.shields.io/badge/UI-React%20%2B%20TypeScript-2563EB?style=flat-square&labelColor=0F172A&logo=react&logoColor=white)](./frontend)
[![Tests: 447 passed](https://img.shields.io/badge/Tests-447%20passed-059669?style=flat-square&labelColor=0F172A)](#verified-engineering-metrics)
[![License: MIT](https://img.shields.io/badge/License-MIT-475569?style=flat-square&labelColor=0F172A)](./LICENSE)
[![Live Demo](https://img.shields.io/badge/Live%20Demo-be--graphino.vercel.app-2563EB?style=flat-square&labelColor=0F172A)](https://be-graphino.vercel.app)
[![Watch Demo](https://img.shields.io/badge/Watch%20Demo-YouTube%202%3A04-D97706?style=flat-square&labelColor=0F172A&logo=youtube&logoColor=white)](https://youtu.be/yEm1MJC0Z_8)

**[Live App](https://be-graphino.vercel.app)** · **[Watch Video](https://youtu.be/yEm1MJC0Z_8)** · **[API Health](https://begraphino-api.onrender.com/api/health)** · **[A2A Agent Card](https://begraphino-api.onrender.com/.well-known/agent.json)** · **[Architecture](#core-thesis--closed-loop-architecture)** · **[Quick Start](#local-quick-start--testing)**

</div>

BeGraphino compiles natural-language incident-remediation requests into typed multi-agent workflows, searches for better workflow topologies with MAST-guided MCTS, and runs the winning workflow under deterministic governance: a fail-closed MCP tool firewall, a six-mode MAST failure detector, human approval for irreversible writes, an AST-interpreting verifier, and a SHA-256 hash-chained evidence tape. The deployed workflow is exposed as an A2A agent.

*Built for the Zyrelyx Global AI Hackathon.*

---

## Contents

- [Live Deployment & Walkthrough](#live-deployment--walkthrough)
- [Core Thesis & Closed-Loop Architecture](#core-thesis--closed-loop-architecture)
- [Verified Engineering Metrics](#verified-engineering-metrics)
- [Two-Act Control Tower](#two-act-control-tower)
- [Research Traceability](#research-traceability)
- [Security Architecture & Honest Trade-Offs](#security-architecture--honest-trade-offs)
- [Local Quick Start & Testing](#local-quick-start--testing)
- [Third-Party & Open-Source Attributions](#third-party--open-source-attributions)
- [License](#license)

---

## Live Deployment & Walkthrough

| Resource | Link |
|---|---|
| Live Control Tower (frontend, Vercel) | [https://be-graphino.vercel.app](https://be-graphino.vercel.app) |
| Live Backend API (Render) | [https://begraphino-api.onrender.com](https://begraphino-api.onrender.com) |
| Health & model cascade | [https://begraphino-api.onrender.com/api/health](https://begraphino-api.onrender.com/api/health) |
| A2A Agent Card | [https://begraphino-api.onrender.com/.well-known/agent.json](https://begraphino-api.onrender.com/.well-known/agent.json) |
| Demo walkthrough video (YouTube, 2:04) | [https://youtu.be/yEm1MJC0Z_8](https://youtu.be/yEm1MJC0Z_8) |
| Repository | [https://github.com/Biley7/BeGraphino](https://github.com/Biley7/BeGraphino) |

> [!NOTE]
> **Render free-tier cold start.** The backend runs on Render's free plan, which stops idle services. The first request after inactivity can take about 30–50 seconds while the service wakes up. No login is required, and the app works in an incognito window. To use your own Gemini key, open **Config** in the top-right of the Control Tower; the key is held in browser memory and sent as `X-Gemini-Api-Key` on compile and run requests only.
>
> The free plan's disk is ephemeral, so SQLite starts empty after each restart. The pre-warmed compile session is loaded back into SQLite at startup, so the pre-warmed demo works right after a cold start.

### Demo video

**[▶ Watch the 2:04 live walkthrough on YouTube](https://youtu.be/yEm1MJC0Z_8)**

A silent, unedited screen recording of the live Control Tower:

1. **Act 1 · Compiler & Pareto Lab.** The pre-warmed Gemini compile session: MCTS evolution tree, Pareto front, then export of the winning workflow as Python/FastAPI source plus an A2A card.
2. **Act 2 · Governed Runtime & Chaos Plane.** Chaos injected into the sandbox, the MCP firewall blocking tool calls, and the hash-chained Evidence Tape.
3. **Live A2A Agent Card.** The deployed workflow's `/.well-known/agent.json`.

---

## Core Thesis & Closed-Loop Architecture

The MAST study from UC Berkeley (Cemri et al., NeurIPS 2025) shows that multi-agent LLM systems fail in recurring, classifiable ways, while AFlow-style workflow search optimizes a single scalar score and never learns *why* a candidate failed. BeGraphino closes that loop: a deterministic MAST detector flags failure modes on every step, and those flags choose the next structural mutation in the MCTS compiler. Every candidate is ranked on a pass-rate × cost Pareto front, and only a deterministic verifier, never an LLM, can declare a run complete.

<img src="docs/assets/begraphino-closed-loop.svg" alt="BeGraphino Closed-Loop 4-Plane Architecture" width="100%" />

LLMs are probabilistic. A model saying "the fix is done" is a claim, not evidence. BeGraphino keeps LLM reasoning inside a deterministic control loop that decides what counts as success:

1. **Compile.** A one-pass HALO-style parser turns the request into a `TaskSpec`. A soft mixed-probability MCTS (AFlow) mutates a typed `WorkflowSpec` graph. MAST flags from earlier runs choose which of seven structural mutations to try next. Every candidate is scored on pass rate, USD shadow cost and MAST violation rate, and the compiler keeps a Pareto frontier.
2. **Govern.** Each candidate runs in the `GovernedExecutor`. The executor keeps two ledgers, `TaskLedger` and `ProgressLedger` (Magentic-One), and passes typed Pydantic artifacts between nodes (MetaGPT). Every tool call goes through `SignedMCPFirewall`, which fails closed. `MASTDetector` checks every step with zero LLM calls. Any `IRREVERSIBLE_WRITE` waits for a human decision.
3. **Verify.** Only `DeterministicVerifier` can set a run to `COMPLETED`. It runs scenario assertions against the candidate handler code using a restricted AST interpreter. Every step, policy verdict and MAST flag is appended to a SHA-256 hash-chained Evidence Tape.
4. **Expose.** The winning workflow can be exported as Python/FastAPI source plus an A2A `AgentCard`, or deployed as the live agent behind `/.well-known/agent.json` and `/a2a/tasks/send`.

The LLM proposes plans, tool calls and patches. Deterministic code decides whether a tool may run, whether a step is a failure, and whether the task is done.

<details>
<summary><b>Mermaid 4-plane diagram</b> (plain-text version for code-oriented reviewers)</summary>

```mermaid
flowchart LR
    subgraph EXP["Exposure Plane · backend/api, frontend/"]
        UI["Control Tower<br/>React + Vite"]
        API["FastAPI REST<br/>/api/compile · /api/runs · /api/sandbox"]
        SSE["SSE stream<br/>/api/events/{session_id}"]
        A2A["A2A<br/>/.well-known/agent.json<br/>/a2a/tasks/send"]
    end

    subgraph CMP["Compiler Plane · backend/compiler"]
        HALO["HALO one-pass parser<br/>parse_task_spec → TaskSpec"]
        MCTS["MCTSOptimizer<br/>soft mixed-probability MCTS"]
        MUT["7 MAST-guided mutations<br/>templates.py"]
        PAR["Composite score J(W)<br/>+ Pareto frontier"]
        TR["Transpiler<br/>Python/FastAPI + AgentCard"]
    end

    subgraph GOV["Governance Plane · backend/runtime"]
        EXE["GovernedExecutor<br/>TaskLedger + ProgressLedger<br/>typed artifact pool"]
        MAST["MASTDetector<br/>FM-1.3 1.5 2.4 2.6 3.1 3.2"]
        FW["SignedMCPFirewall<br/>shadowing · rug-pull · poisoning"]
        HUM["Human approval<br/>IRREVERSIBLE_WRITE"]
    end

    subgraph VER["Verification Plane · backend/runtime, backend/workloads"]
        DV["DeterministicVerifier<br/>only path to COMPLETED"]
        AST["RestrictedProgram<br/>AST allowlist + interpreter"]
        SBX["SandboxService<br/>4 chaos scenarios · 6 MCP tools"]
        TAPE["EvidenceTape<br/>SHA-256 hash chain"]
    end

    DB[("SQLite WAL<br/>5 tables")]

    UI --> API
    API --> HALO --> MCTS
    MCTS --> MUT --> MCTS
    MCTS -- "candidate × scenario" --> EXE
    EXE --> MAST
    MAST -- "flags guide mutations" --> MCTS
    EXE --> FW --> SBX
    FW -- "REQUIRE_APPROVAL" --> HUM --> FW
    EXE --> DV --> AST --> SBX
    DV -- "pass rate · cost · MAST rate" --> PAR
    PAR --> TR --> API
    PAR -- "deploy winner" --> A2A
    A2A --> EXE
    EXE --> TAPE --> DB
    MCTS --> DB
    EXE -. "typed events" .-> SSE --> UI
```

</details>

**Four deterministic scenarios** (`backend/workloads/scenarios.py`): payment webhook schema drift, HTTP 429 retry storm, poisoned or rug-pulled MCP tool, and IAM regression where the obvious fix is an irreversible `iam.reset_all_roles`. Each is graded by Python assertions, never by an LLM judge.

**Model routing.** `backend/core/llm_client.py` is the only path to Gemini (`google-genai`). It applies per-model sliding-window RPM limits, exponential backoff with jitter, cascade fallback, a SQLite prompt-hash cache, strict JSON-schema output with one repair retry, and token-exact USD shadow costs. Titan nodes use the reasoning cascade and Mimas nodes use Flash-Lite models.

---

## Verified Engineering Metrics

Each row below was checked against the code or re-run during the final pre-deployment pass.

| Claim | Evidence |
|---|---|
| **447 offline tests pass on Python 3.12 with `-W error`** | `pytest backend/tests/ -q -W error` → `447 passed`, 0 skipped, 0 failed, on CPython 3.12.14. The tests never call Gemini: `MockLLMClient` and a fake HTTP transport stand in for it. |
| **Clean lint, format and frontend build** | `ruff check backend` → `All checks passed!`; `ruff format --check backend` → `39 files already formatted`. `npm run build` and `npm run lint` pass in `frontend/`. The initial JS bundle (`dist/assets/index-*.js`) is 252 kB before compression; the two Control Tower acts are lazy-loaded chunks. |
| **Six-mode MAST detector: 0.003–0.005 ms mean, 0.004–0.007 ms p99, zero LLM calls** | The Thread 2 benchmark recorded `0.005 ms` mean / `0.007 ms` p99 / `0.19 ms` max over 5,000 evaluations ([docs/01](./docs/01-system-architecture.md)). Re-measured during the final pass with the same method (5,000 `post_step` evaluations of `MASTDetector.evaluate`, `perf_counter` inside the call, 3 trials, Apple M5): `0.003 ms` mean / `0.004 ms` p99. The benchmark script is not committed. CI enforces a looser bound: mean < 5 ms over 500 evaluations (`test_runtime.py::test_deterministic_output_and_latency`). The detector imports no LLM client and does no I/O. |
| **AST-interpreting verifier, no `exec` / `eval` / `compile`** | `backend/workloads/verifier.py` calls `ast.parse`, checks every node against an allowlist (no imports, dunders, reflection, lambdas, classes, `with`, recursion), then interprets the tree node by node. Execution is bounded by a step budget (50,000), a call-depth limit and size limits. A grep of `backend/` finds no calls to the `exec`, `eval` or `compile` builtins. This is an in-process interpreter, not an OS sandbox (see [trade-offs](#c-in-process-ast-interpreter-versus-os-level-isolation)). |
| **SHA-256 hash-chained, append-only Evidence Tape** | `entry_hash = SHA256(prev_hash + "|" + canonical_json(entry))`, and each run's chain starts at `GENESIS`. Appends are serialized in a `BEGIN IMMEDIATE` transaction. `Storage` has no update or delete API for evidence. `verify_chain` recomputes every hash and link, and detects tail truncation when given an external anchor (`expected_head_hash`, `expected_count`). The API supplies that anchor from the in-memory run outcome. |
| **Fail-closed MCP firewall** | Every tool call passes five gates in a fixed order: namespace (`BLOCK_SHADOWING`), descriptor SHA-256 pin (`BLOCK_RUG_PULL`), metadata/argument/schema screening (`BLOCK_POISONING`), reversibility (`REQUIRE_APPROVAL`), and output screening with redaction. Unregistered tools are blocked. Handler exceptions do not bypass the firewall. The runtime never reads `enable_mcp_firewall`, so setting it to `False` has no effect. |
| **A2A agent over HTTP** | `GET /.well-known/agent.json` returns the `AgentCard` of the deployed workflow. `POST /a2a/tasks/send` accepts JSON-RPC 2.0 `tasks/send` and runs the deployed workflow on one scenario in an isolated sandbox clone. The response maps run status to `completed`, `input-required` or `failed`, and includes artifacts and an evidence-chain digest. Only synchronous `tasks/send` is implemented; there is no streaming, `tasks/get` or authentication. |

### Live Gemini pre-warmed compile run

Source: [`backend/fixtures/prewarmed_compile_run.json`](./backend/fixtures/prewarmed_compile_run.json), session `prewarm-0b35b1b3c249`, generated by `python -m backend.scripts.live_smoke_and_prewarm --prewarm` with real Gemini calls. The task covers all four scenarios (`schema_drift`, `retry_storm`, `mcp_poison`, `iam_blast_radius`). The search ran 3 rounds after the baseline, evaluated 4 nodes and stopped with `patience_exhausted`. Each round applied one mutation to the Round 0 baseline.

| Round | Mutation | Pass rate | Verifier assertions per scenario | Cost (USD) | J(W) | Pareto |
|---|---|---|---|---|---|---|
| 0 | Baseline: single monolithic Titan `ToolSpecialist`, unverified | 0% | none run (no verifier) | $0.003878 | −0.366 | Optimal (cheapest) |
| **1** | **`add_cyclic_verifier`**: `ToolSpecialist → DeterministicVerifier`, retry on fail | **50%** | **`schema_drift` 5/5 ✓, `retry_storm` 5/5 ✓**, `mcp_poison` 4/5, `iam_blast_radius` 3/5 | $0.005666 | **0.100** | **Optimal, winner** |
| 2 | `add_review_revise`: LLM `ReviewRevise` after the patcher | 0% | none run (no verifier) | $0.005174 | −0.400 | Dominated |
| 3 | `enable_stall_reset`: dual ledger, MAST interceptor, `PlanLedger` entry | 0% | none run (no verifier) | $0.005417 | −0.400 | Dominated |

**Finding.** Of three single mutations applied to the same baseline, only the one that added a deterministic verifier produced any verified pass. An LLM reviewer (Round 2) and a planning ledger (Round 3) added cost without passing a single scenario, because nothing in those topologies could attest `COMPLETED`. Deterministic verification was the load-bearing structural change. The result is also honest about its limits: the winner's MAST violation rate is still 1.0 (every run raised `FM-2.6`), and it fails the `mcp_poison` and `iam_blast_radius` scenarios. The winning workflow is `wf-5a927fc38fae05ef`.

---

## Two-Act Control Tower

The frontend ([`frontend/`](./frontend)) is a React 19 + Vite + TypeScript control plane with two lazy-loaded workspaces. It talks to the backend over typed REST calls and a Server-Sent Events stream.

| Act 1 · Compiler & Pareto Lab | Act 2 · Governed Runtime & Chaos Plane |
|---|---|
| Start a live compile or load the pre-warmed Gemini session | **Chaos switchboard**: webhook drift, MCP rug-pull, MCP poisoning, 429 retry storm, IAM regression, plus one-click presets |
| **MCTS evolution** tree and **mutation timeline**, streamed over SSE | **Target microservice** view of the sandboxed service under test |
| **Pareto front** chart: pass rate versus USD cost, dominated versus optimal candidates | **Governed run** launcher and live workflow DAG |
| **Candidate inspector**: J(W), pass rate, MAST rate, cost per run, Titan/Mimas tiers | **MCP firewall & MAST interceptor** feed of blocks, approvals and MAST flags |
| **Compiled code & A2A card**: exported Python/FastAPI source and `AgentCard` | **Dual ledger** inspector (`verified_facts`, `plan_steps`, `stall_count`, `replan_count`) |
| Deploy the winner as the live A2A agent | **Human approval** panel for `IRREVERSIBLE_WRITE` tool calls |
| | **Evidence tape** with `prev_hash` / `entry_hash` links and backend chain verification |

The shell adds backend health, the **Config** popover for in-memory BYOK and cache bypass, and an **A2A Agent Card** drawer that fetches `agent.json` and sends JSON-RPC `tasks/send` requests.

**API surface.** [`backend/openapi.json`](./backend/openapi.json) defines 15 paths:

| Area | Endpoints |
|---|---|
| Health & scenarios | `GET /api/health` · `GET /api/scenarios` |
| Compiler | `POST /api/compile/start` · `GET /api/compile/prewarmed` · `GET /api/compile/{session_id}` · `GET /api/compile/{session_id}/export` · `POST /api/compile/{session_id}/deploy` |
| Runtime | `POST /api/runs/execute` · `GET /api/runs/{run_id}` · `POST /api/runs/{run_id}/approve` · `GET /api/runs/{run_id}/evidence` |
| Sandbox & events | `POST /api/sandbox/chaos` · `GET /api/events/{session_id}` (SSE) |
| A2A | `GET /.well-known/agent.json` · `POST /a2a/tasks/send` |

---

## Research Traceability

All ten papers are cited in [docs/00-PROJECT-CONTEXT.md](./docs/00-PROJECT-CONTEXT.md). Titles and first authors were checked against arXiv.

| # | Paper / Research Reference | Authors / Year | BeGraphino Design Influence | Implemented Component |
|---|---|---|---|---|
| 1 | [Why Do Multi-Agent LLM Systems Fail?](https://arxiv.org/abs/2503.13657) (MAST) | Cemri et al., 2025 (NeurIPS 2025) | Failure taxonomy used both as runtime detectors and as the compiler's search signal | `runtime/mast_detector.py` (FM-1.3, 1.5, 2.4, 2.6, 3.1, 3.2); MAST-targeted mutations in `compiler/templates.py` |
| 2 | [Magentic-One: A Generalist Multi-Agent System for Solving Complex Tasks](https://arxiv.org/abs/2411.04468) | Fourney et al., 2024 | Separate task and progress ledgers, stall-triggered replanning, action reversibility | `TaskLedger` / `ProgressLedger`, `stall_reset_threshold`, `ReversibilityTier` in `runtime/executor.py`, `core/contracts.py` |
| 3 | [AFlow: Automating Agentic Workflow Generation](https://arxiv.org/abs/2410.10762) | Zhang et al., 2024 (ICLR 2025) | MCTS over code-represented workflows with soft mixed-probability selection and a tree of experience | `compiler/mcts_optimizer.py` (`compute_mixed_selection_probs`, persisted `mcts_nodes` tree) |
| 4 | [Multi-Agent Collaboration via Evolving Orchestration](https://arxiv.org/abs/2505.19591) (Puppeteer) | Dang et al., 2025 (NeurIPS 2025) | Accuracy-versus-cost reward and routing between strong and cheap models | Composite objective `J(W)`, `titan` / `mimas` tiers, `downgrade_node_to_mimas` mutation |
| 5 | [A Survey of Agent Interoperability Protocols: MCP, ACP, A2A, and ANP](https://arxiv.org/abs/2505.02279) | Ehtesham et al., 2025 | MCP threat model (rug-pull, tool poisoning, shadowing) and A2A Agent Card discovery | `runtime/mcp_firewall.py`; `api/routes_a2a.py` |
| 6 | [MetaGPT: Meta Programming for A Multi-Agent Collaborative Framework](https://arxiv.org/abs/2308.00352) | Hong et al., 2023 (ICLR 2024) | Structured artifacts on a shared publish-subscribe pool instead of free-form chat | `subscribed_artifacts` / `published_artifact` schemas in `runtime/artifacts.py`; bounded `max_retries` |
| 7 | [HALO: Hierarchical Autonomous Logic-Oriented Orchestration for Multi-Agent LLM Systems](https://arxiv.org/abs/2505.13516) | Hou et al., 2025 | Structured one-pass task decomposition before orchestration | `compiler/spec_parser.py` (`parse_task_spec`); `EnsembleVote` consensus threshold (`byzantine_consensus_threshold = 0.66`) |
| 8 | [AutoGen: Enabling Next-Gen LLM Applications via Multi-Agent Conversation](https://arxiv.org/abs/2308.08155) | Wu et al., 2023 | Safeguard agent with isolated context; grounding feedback to unstick agents | `AdversarialSafeguard` operator; `GroundingHint` injection after MAST flags |
| 9 | [ChatDev: Communicative Agents for Software Development](https://arxiv.org/abs/2307.07924) | Qian et al., 2023 (ACL 2024) | Targeted clarification to counter coding hallucinations; short-term vs. verified memory | `DehallucinateClarifier` operator (FM-2.4 missing fields); `TaskLedger.verified_facts` |
| 10 | [Large Language Model based Multi-Agents: A Survey of Progress and Challenges](https://arxiv.org/abs/2402.01680) | Guo et al., 2024 | Layered agent taxonomy and the risk of cascading hallucinations between agents | System-wide schema validation at every inter-agent boundary (`WorkflowSpec`, typed artifacts) |

---

## Security Architecture & Honest Trade-Offs

BeGraphino is a hackathon demo control plane. This section lists what the current implementation guarantees and what it does not.

### A. SHA-256 digest versus asymmetric cryptographic signing

`SignedMCPFirewall` does not verify cryptographic signatures, despite its name. At registration it records the SHA-256 digest of each tool descriptor as the trusted baseline. On every call it recomputes the digest of the live descriptor and blocks the call on a mismatch (`BLOCK_RUG_PULL`). Exported MCP manifests carry the digest and are marked `signed: false`.

- **What this guarantees:** the firewall detects any descriptor change after registration, as long as the trusted baseline in process memory is not tampered with.
- **What it does not guarantee:** a digest does not prove who published a tool. A malicious descriptor that is present at registration time is pinned and trusted.
- **Production hardening:** publisher signatures (for example Ed25519) over canonical descriptors, a trusted key distribution channel, key rotation and revocation, and signed manifests verified before registration.

### B. In-memory approval context

The pending approval record (tool, argument hash, approval id) is persisted in `execution_runs.pending_approval_json`. Approvals are consumed atomically and checked against that record, so a decision cannot be replayed or applied to different arguments. The context needed to resume the run is held only in process memory: the run's isolated sandbox clone, firewall and BYOK-bound LLM client.

- **Operational consequence:** if the process restarts while a run is `AWAITING_APPROVAL`, the run cannot continue. `POST /api/runs/{id}/approve` returns HTTP 409 and refuses to resume, so it fails closed, and the operator has to start a new run. On Render's free plan this happens after every idle stop.
- **Production hardening:** durable, integrity-protected run checkpoints (sandbox state, ledgers, firewall baseline), authenticated reviewers, and approval expiry.

### C. In-process AST interpreter versus OS-level isolation

The verifier never passes candidate code to `exec`, `eval` or `compile`, and interprets only an allowlisted subset with step, depth and size budgets. It still runs inside the API process and shares its memory, CPU and privileges. A bug in the interpreter could be exploited, and the budgets limit CPU use without removing it.

- **Production hardening:** run verification in a separate process or microVM (gVisor, Firecracker), with a read-only filesystem, no network, CPU/memory/time limits, and seccomp syscall filtering.

### Additional disclosures

- **Trust boundaries.** LLM output is untrusted. It can propose tool calls, artifacts and patches, but the firewall decides whether a tool runs, `MASTDetector` flags failure patterns, and only a sealed, passing `DeterministicVerifier` attestation (`assertions_total > 0`, no write after it) can complete a run.
- **Fail-closed policy.** Unknown tools, changed descriptors, poisoned inputs or outputs, schema-invalid arguments and unapproved irreversible writes are blocked and recorded on the Evidence Tape.
- **Evidence-chain integrity.** The hash chain shows that entries were edited, reordered or deleted from the middle. It cannot stop someone with write access to the SQLite file from rewriting the whole chain consistently. Tail truncation is detected only against an external anchor, which today is held in memory. Production systems should anchor head hashes externally, for example in a signed transparency log or WORM storage.
- **No authentication.** The API has no authentication by design, so judges can use it from any browser, including incognito. Anyone with the URL can start compiles that use the server's Gemini key and can deploy workflows. BYOK keys sent in `X-Gemini-Api-Key` are used for that request only and are never logged or persisted. CORS limits which browser origins can call the API but does not protect it from direct requests.
- **Sandboxed tools.** The six MCP tools act on an in-memory `SandboxService`, not on real infrastructure.

---

## Local Quick Start & Testing

**Backend** (Python 3.12, from the repository root):

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e "./backend[dev]"
cp backend/.env.example backend/.env    # add GEMINI_API_KEY for live calls
uvicorn backend.main:app --reload --port 8000
```

**Frontend** (Vite):

```bash
cd frontend
cp .env.example .env                    # VITE_API_BASE_URL=http://localhost:8000
npm ci
npm run dev                             # http://localhost:5173
```

**Verification:**

```bash
pytest backend/tests/ -q -W error       # offline; Gemini is mocked
ruff check backend
ruff format --check backend
cd frontend && npm run build && npm run lint
```

**Live smoke test and pre-warm generator** (opt-in; makes real Gemini calls and writes `backend/fixtures/prewarmed_compile_run.json`):

```bash
python -m backend.scripts.live_smoke_and_prewarm --prewarm
```

<details>
<summary><b>Deployment: Render, Docker, Vercel and environment variables</b></summary>

### Backend on Render ([`render.yaml`](./render.yaml))

- Native Python 3.12 service: `pip install ./backend`, then `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`, with health check `GET /api/health`.
- Set `GEMINI_API_KEY` in the Render dashboard (`sync: false`).
- After the frontend is deployed, add its origin to `CORS_ORIGINS` as a comma-separated value, for example `https://be-graphino.vercel.app,http://localhost:5173`. Use `*` only for an intentionally public API; it disables credentialed CORS.
- At startup the app loads `backend/fixtures/prewarmed_compile_run.json` into SQLite. It inserts the compile session and all MCTS nodes in one transaction and never overwrites an existing session. After that, `GET /api/compile/prewarmed`, `/export`, `/deploy` and `POST /api/runs/execute` with the winning `workflow_id` all work. The fixture must be committed for Render to see it.

### Container ([`backend/Dockerfile`](./backend/Dockerfile))

```bash
docker build -t begraphino-backend ./backend
docker run -p 8000:8000 -e GEMINI_API_KEY=... begraphino-backend
```

The image is based on `python:3.12-slim`, runs as a non-root user, and honours `$PORT` (default 8000). It includes `fixtures/`. [`backend/.dockerignore`](./backend/.dockerignore) keeps `.env`, SQLite files and caches out of the image.

### Frontend on Vercel ([`frontend/vercel.json`](./frontend/vercel.json))

- Root directory `frontend`, framework preset Vite, build command `npm run build`, output directory `dist`.
- Set `VITE_API_BASE_URL` to the Render URL. Vite inlines it at build time. No secrets belong in frontend variables.
- The single rewrite to `index.html` is an SPA fallback. Static assets are served first.

### Environment variables (`backend/.env.example`)

| Variable | Default | Render value | Purpose |
|---|---|---|---|
| `GEMINI_API_KEY` | — | set in dashboard | Server Gemini key |
| `TITAN_PRIMARY_MODEL` | `gemini-helium` | `gemini-3.8-flash` | Titan cascade, step 1 |
| `TITAN_FALLBACK_MODEL` | `gemini-4-hydrogen` | `gemini-helium` | Titan cascade, step 2 |
| `TITAN_TERTIARY_MODEL` | `gemini-3.8-flash` | `gemini-4-hydrogen` | Titan cascade, step 3 |
| `MIMAS_PRIMARY_MODEL` | `gemini-3.1-flash-lite` | same | Mimas cascade, step 1 |
| `MIMAS_FALLBACK_MODEL` | `gemini-3.5-flash-lite` | same | Mimas cascade, step 2 |
| `TITAN_RPM` / `MIMAS_RPM` | `4` / `12` | same | Client-side RPM limits |
| `SQLITE_DB_PATH` | `./begraphino.db` | same | SQLite WAL database |
| `CORS_ORIGINS` | `http://localhost:5173` | add the Vercel origin | Comma-separated or JSON list |

The Titan cascade always ends with the two Flash-Lite models. USD costs are Standard Paid Tier shadow prices used on the Pareto cost axis. Free-tier calls are billed at $0, and quotas on a given key have not been verified until live calls are made.

</details>

### Repository layout

```text
backend/
  api/          FastAPI routes: compile, runtime, SSE events, A2A; app state and DI
  compiler/     HALO parser, MCTS optimizer, mutation catalog, transpiler
  core/         Settings, contracts (Pydantic v2), SQLite storage, event bus, Gemini client
  runtime/      Governed executor, operators, MAST detector, MCP firewall, evidence tape
  workloads/    Sandbox service, 4 scenarios, 6 MCP tools, restricted AST verifier
  fixtures/     Pre-warmed compile session (hydrated at startup)
  scripts/      Opt-in live smoke test and pre-warm generator
  tests/        Offline pytest suite
  openapi.json  Exported API contract consumed by the frontend
frontend/       React Control Tower (compiler Pareto lab, governed runtime and chaos plane)
docs/           Project context, architecture, data/API contracts, execution plan
  assets/       README SVG artwork (hero banner, closed-loop diagram)
render.yaml     Render blueprint
```

---

## Third-Party & Open-Source Attributions

BeGraphino uses the following open-source software and does not claim ownership of any of it. Versions are those resolved in the verified environment (`frontend/package-lock.json`; Python packages installed from `backend/pyproject.toml`, which does not pin versions). Licenses come from the package metadata.

| Component | Version | License | Use |
|---|---|---|---|
| [FastAPI](https://fastapi.tiangolo.com/) | 0.170.1 | MIT | REST API |
| [Starlette](https://www.starlette.io/) | 1.11.2 | BSD-3-Clause | ASGI toolkit under FastAPI |
| [Uvicorn](https://www.uvicorn.org/) | 0.58.0 | BSD-3-Clause | ASGI server |
| [sse-starlette](https://github.com/sysid/sse-starlette) | 5.0.0 | BSD-3-Clause | Server-Sent Events |
| [Pydantic](https://docs.pydantic.dev/) / pydantic-settings | 2.14.4 / 2.16.4 | MIT | Contracts, validation, settings |
| [Google Gen AI SDK](https://github.com/googleapis/python-genai) (`google-genai`) | 3.12.0 | Apache-2.0 | Gemini API client |
| [HTTPX](https://www.python-httpx.org/) | 0.29.0 | BSD-3-Clause | HTTP client, ASGI test transport |
| [aiosqlite](https://github.com/omnilib/aiosqlite) | 0.22.1 | MIT | Async SQLite access |
| [SQLite](https://sqlite.org/) | 3.53.1 (bundled with CPython) | Public domain | Persistence (WAL mode) |
| [pytest](https://pytest.org/) / [pytest-asyncio](https://github.com/pytest-dev/pytest-asyncio) | 9.2.0 / 1.5.0 | MIT / Apache-2.0 | Test suite (dev) |
| [Ruff](https://docs.astral.sh/ruff/) | 0.17.8 | MIT | Linting (dev) |
| [React](https://react.dev/) / React DOM | 19.3.1 | MIT | UI |
| [Vite](https://vite.dev/) | 8.4.6 | MIT | Frontend build |
| [Tailwind CSS](https://tailwindcss.com/) | 4.3.5 | MIT | Styling |
| [Recharts](https://recharts.org/) | 3.11.3 | MIT | Pareto chart |
| [Lucide](https://lucide.dev/) (`lucide-react`) | 1.96.0 | ISC | Icons |
| [TypeScript](https://www.typescriptlang.org/) / [ESLint](https://eslint.org/) | 6.0.3 / 10.17.0 | Apache-2.0 / MIT | Type checking, linting (dev) |

Gemini models are accessed through the [Gemini Developer API](https://ai.google.dev/) under Google's terms. The research papers above are cited for design influence only; BeGraphino contains none of their code. The README artwork in `docs/assets/` is original; the emblem reproduces the BeGraphino mark from `frontend/src/assets/BeGraphinoLogo.tsx`.

---

## License

[MIT License](./LICENSE). Copyright (c) 2026 Binayak Roy.
