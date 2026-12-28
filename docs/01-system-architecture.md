# BeGraphino — System Architecture

## 1. Architectural Thesis

Multi-agent LLM systems suffer 41%–86.7% failure rates primarily due to system design flaws (44.2%), inter-agent misalignment (32.3%), and inadequate verification (23.5%) (Cemri et al., MAST, NeurIPS 2025). Meanwhile, automated workflow search methods like AFlow (ICLR 2025) optimize topologies using only a scalar score, blind to *why* a graph failed.

**BeGraphino** unifies three research lineages into one closed-loop control plane:

1. **Build-Time Compiler (AFlow + Puppeteer + HALO):** Compiles a task spec into a Pareto-optimal, heterogeneous multi-agent Typed Workflow IR using Soft Mixed-Probability MCTS guided directly by **MAST failure telemetry** and **accuracy-cost-safety rewards**.
2. **Governed Execution Runtime (Magentic-One + MetaGPT + MAST + MCP/A2A):** Executes every workflow over a **Dual-Ledger state machine** (`TaskLedger` + `ProgressLedger` with stall reset > 2) and **Typed Pub-Sub Artifact Pool**, enforced by a **Signed MCP Tool Firewall**, a **real-time 6-mode deterministic MAST Interceptor**, and a **SHA-256 Hash-Chained Evidence Tape**.
3. **Executable Verification Workload (API Drift & Attack Sandbox):** Benchmarks and live-demos workflows against 4 deterministic production scenarios (schema drift, 429 retry storm, poisoned/rug-pulled MCP tool, irreversible IAM config regression) graded by real Python contract assertions—zero LLM-as-judge guesswork.

---

## 2. Four-Plane Architecture

```text
┌─────────────────────────────────────────────────────────────────────────┐
│ PLANE 1: API, SSE & A2A INTEROPERABILITY (`backend/api/`)               │
│  • REST Endpoints (compile, run, approve, chaos, export, evidence)      │
│  • SSE Live Stream (`/api/events/{session_id}`)                         │
│  • A2A Discovery (`GET /.well-known/agent.json`, `POST /a2a/tasks`)     │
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

## 3. Gemini Model Cascade & Heterogeneous Tier Configuration

BeGraphino separates reasoning-heavy nodes (**Titan** tier) from high-throughput execution nodes (**Mimas** tier) and zero-LLM verification nodes (**Deterministic** tier):

| Tier | Env Variable | Model Identifier | Default Local RPM | Fallback Role |
|---|---|---|---|---|
| Titan Primary | `TITAN_PRIMARY_MODEL` | `gemini-helium` | `TITAN_RPM=4` | Primary compiler / complex reasoning |
| Titan Fallback | `TITAN_FALLBACK_MODEL` | `gemini-4-hydrogen` | `TITAN_RPM=4` | Fallback on 429/503 or quota exhaustion |
| Titan Tertiary | `TITAN_TERTIARY_MODEL` | `gemini-3.8-flash` | `TITAN_RPM=4` | Tertiary high-intelligence Flash fallback |
| Mimas Primary | `MIMAS_PRIMARY_MODEL` | `gemini-3.1-flash-lite` | `MIMAS_RPM=12` | Primary lightweight subagent / extraction |
| Mimas Fallback | `MIMAS_FALLBACK_MODEL` | `gemini-3.5-flash-lite` | `MIMAS_RPM=12` | Lightweight fallback & long-term Flash-Lite target |

### Verification & Pricing Caveats (Phase A Audit)

- **Model IDs:** All five identifiers are documented on `ai.google.dev`.
- **Free Tier vs. Paid Tier:** Free-tier requests have `$0` token cost (subject to strict per-project RPM/TPM/RPD limits and Google product-improvement data policies). Commercial Pareto cost plots use Standard Paid Tier USD reference rates (`gemini-helium` & `gemini-4-hydrogen`: `$1.50/$7.50` per 1M input/output; `gemini-3.8-flash`: `$0.75/$3.75` promo through Dec 31, 2026 and `$1.50/$7.50` effective Jan 1, 2027; `gemini-3.1-flash-lite`: `$0.25/$1.50`, scheduled shutdown May 7, 2027; `gemini-3.5-flash-lite`: `$0.30/$2.50`).
- **Operational Verification Status:** Because no live `GEMINI_API_KEY` is configured during Phase A, actual availability and per-project RPM/RPD allowances on the target account remain unverified until checked in Google AI Studio or `--run-live`.

---

## 4. Document Completeness Note

The original pre-Phase-A copy of `docs/01-system-architecture.md` ended at the Plane 4 diagram box (`line 44`). See [docs/00-PROJECT-CONTEXT.md](./00-PROJECT-CONTEXT.md) for the consolidated master context, and [docs/02-data-and-api-contracts.md](./02-data-and-api-contracts.md) for canonical Pydantic IR definitions and unresolved contract specifications.
