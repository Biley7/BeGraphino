# BeGraphino — Kiro Execution Plan (4 Isolated Threads)

> [!NOTE]
> **Phase A Handoff:** Antigravity has already created `backend/pyproject.toml`, `backend/.env.example`, `backend/Dockerfile`, `render.yaml`, and empty `__init__.py` package stubs across `backend/`. Kiro threads must consume and verify those files rather than recreating Phase A packaging boilerplate.

Open **one fresh Kiro thread per module** and paste the exact prompt below. Never mix threads—this keeps context focused and protects Kiro credits.

---

## Thread 1: Core Contracts, SQLite WAL & Gemini Resilience Client

```text
Read `.kiro/steering/00-begraphino-steering.md`, `docs/00-PROJECT-CONTEXT.md`, `docs/01-system-architecture.md`, and `docs/02-data-and-api-contracts.md`.

Inspect the existing Phase A `backend/pyproject.toml` and `backend/.env.example` (do not overwrite Phase A packaging unless adding a required dependency).

Implement ONLY `backend/core/` (`config.py`, `contracts.py`, `storage.py`, `event_bus.py`, `llm_client.py`) and `backend/tests/` (`conftest.py`, `test_core.py`).

Requirements:
1. `config.py`: Pydantic Settings aligned with `backend/.env.example`:
   - `TITAN_PRIMARY_MODEL=gemini-helium`
   - `TITAN_FALLBACK_MODEL=gemini-4-hydrogen`
   - `TITAN_TERTIARY_MODEL=gemini-3.8-flash`
   - `MIMAS_PRIMARY_MODEL=gemini-3.1-flash-lite`
   - `MIMAS_FALLBACK_MODEL=gemini-3.5-flash-lite`
   - `TITAN_RPM=4`, `MIMAS_RPM=12`
   Include a per-1M-token USD reference shadow-pricing map for all 5 models (Standard Paid Tier reference rates for Pareto cost plots, separate from Free Tier $0 billing, noting `gemini-3.8-flash` promo-to-standard transition on 2027-01-01 and `gemini-3.1-flash-lite` shutdown on 2027-05-07).
2. `contracts.py`: Exact Pydantic v2 models from `docs/02-data-and-api-contracts.md` including core enums, `WorkflowSpec`, `TaskSpec`, `ScenarioEvalResult`, `MCTSNodeRecord`, `TaskLedger`, `ProgressLedger`, `EvidenceEntry`, `MCPToolDescriptor`, `ToolExecutionResult`, `LLMCallResult`, `AgentSkill`, `AgentCard`, and all API Request/Response DTOs.
3. `storage.py`: Async SQLite WAL layer (`aiosqlite`) creating all 5 canonical tables (`compile_sessions`, `mcts_nodes`, `execution_runs`, `evidence_tape`, `llm_cache`) with full CRUD helpers.
4. `event_bus.py`: Lightweight asyncio fan-out queue keyed by `session_id` / `run_id` for SSE streaming.
5. `llm_client.py`: Async wrapper around `google-genai` (`genai.Client`) supporting:
   - Per-model async sliding-window RPM rate limiter
   - Exponential backoff with jitter + automatic fallback chain on 429/503 (Titan: `gemini-helium` -> `gemini-4-hydrogen` -> `gemini-3.8-flash` -> `gemini-3.5-flash-lite` -> `gemini-3.1-flash-lite`, keeping `gemini-3.1-flash-lite` last as a defensive fallback; Mimas: `gemini-3.1-flash-lite` -> `gemini-3.5-flash-lite`)
   - Per-request BYOK override (`api_key_override`)
   - SQLite deterministic prompt-hash caching via `llm_cache` (`bypass_cache` flag)
   - Strict Pydantic JSON structured output with 1 validation-repair retry
   - Accurate token & USD shadow-cost extraction (`LLMCallResult`)
6. `conftest.py` + `test_core.py`: Provide a reusable `MockLLMClient` and unit tests verifying rate limiting, 429 fallback cascading, SQLite cache hit/miss, and storage persistence. Run `pytest backend/tests/test_core.py` until all pass.
```

---

## Thread 2: Governed Execution Runtime (Dual-Ledger, Artifact Pool, MCP Firewall, MAST & Evidence Tape)

```text
Read `.kiro/steering/00-begraphino-steering.md`, `docs/01-system-architecture.md`, `docs/02-data-and-api-contracts.md`, and `backend/core/contracts.py`.

Implement ONLY `backend/runtime/` (`artifacts.py`, `mcp_firewall.py`, `mast_detector.py`, `evidence_tape.py`, `operators.py`, `executor.py`) and `backend/tests/test_runtime.py`.

Requirements:
1. `artifacts.py`: Typed MetaGPT-style pub-sub artifact schemas (`TaskPlan`, `IncidentDiff`, `PatchProposal`, `ClarificationReport`, `ToolReceipt`, `SafeguardVerdict`, `VerificationReport`), `REQUIRED_FIELDS` omission/drift rules, and `ArtifactRegistry`.
2. `mcp_firewall.py`: Fail-closed Signed MCP Tool Registry & Firewall enforcing:
   - SHA-256 `manifest_sha256` verification (`BLOCK_RUG_PULL`)
   - Deterministic regex/semantic injection & secret-exfiltration screening across metadata, args, and output (`BLOCK_POISONING`)
   - Strict `namespace.tool_name` uniqueness (`BLOCK_SHADOWING`)
   - 3-tier `ReversibilityTier` gating (`READ_ONLY`, `REVERSIBLE_WRITE`, `IRREVERSIBLE_WRITE` -> `REQUIRE_APPROVAL` pausing run in `AWAITING_APPROVAL` until approved or `DENIED_BY_HUMAN`)
3. `mast_detector.py`: Live `<5ms` (verified Thread 2 benchmark: `0.005 ms` mean / `0.007 ms` p99 / `0.19 ms` max across 5,000 evaluations, 0 LLM calls) deterministic interceptor evaluating all 6 modes:
   - `FM-1.3`: same `node + tool + args_hash >= 2x` or identical error `>= 2x`
   - `FM-1.5`: continues after `verifier_passed=True` or exceeds `max_steps`
   - `FM-2.4`: missing required non-empty artifact fields on handoff
   - `FM-2.6`: `declared_target != executed tool/target`
   - `FM-3.1`: `claim_complete=True` while `verifier_passed=False`
   - `FM-3.2`: finishes with `assertions_run==0` or skipped `DeterministicVerifier` after write
4. `evidence_tape.py`: Append-only SHA-256 hash-chained `EvidenceEntry` tape (`prev_hash` -> `entry_hash`) persisted to `evidence_tape` table with cryptographic chain verification (`verify_chain`).
5. `operators.py`: The 7 typed workflow operators (`PlanLedger`, `ToolSpecialist`, `DehallucinateClarifier`, `ReviewRevise`, `AdversarialSafeguard`, `EnsembleVote`, `DeterministicVerifier`) and sealed `VerifierAttestation` authority.
6. `executor.py`: Deterministic Dual-Ledger graph runtime (`TaskLedger` + `ProgressLedger`, `GovernedExecutor`) executing `WorkflowSpec` (NEVER `exec()`), mediating typed pub-sub artifacts, outcome-specific over `always` routing (`block` never follows `always`), triggering `stall_reset_threshold = 2` replan + `active_grounding_hints`, supporting atomic human-approval pause/resume, emitting typed SSE events via `event_bus`, and allowing ONLY `DeterministicVerifier` (`VerifierAttestation`) to set `RunStatus = "COMPLETED"`.
7. `test_runtime.py`: Unit tests using `MockLLMClient` verifying rug-pull, poisoning, shadowing, irreversible approval pause/resume, all 6 MAST detectors, stall reset > 2, and Evidence Tape tamper detection. Run `pytest backend/tests/test_runtime.py` until all pass.
```

---

## Thread 3: Build-Time Compiler Core (HALO Parser, MAST-Guided MCTS, Puppeteer & Transpiler)

```text
Read `.kiro/steering/00-begraphino-steering.md`, `docs/01-system-architecture.md`, `docs/02-data-and-api-contracts.md`, `backend/runtime/artifacts.py`, `backend/runtime/operators.py`, and `backend/runtime/executor.py`.

Implement ONLY `backend/compiler/` (`spec_parser.py`, `ir_validator.py`, `puppeteer_router.py`, `mcts.py`, `transpiler.py`) and `backend/tests/test_compiler.py`.

Requirements:
1. `spec_parser.py`: HALO 1-pass structured parser converting raw user task queries into a validated `TaskSpec` via `llm_client.py`.
2. `ir_validator.py`: Validates `WorkflowSpec` topology integrity (entry node existence, edge endpoints, bounded `max_retries <= 3`, registered artifact names and fixed operator publications from `backend/runtime/artifacts.py` / `executor.py`, `DeterministicVerifier` termination invariants, Byzantine consensus threshold `0.66`).
3. `puppeteer_router.py`: Heterogeneous tier optimizer assigning `titan`, `mimas`, or `deterministic` tiers per node and computing the Puppeteer + MAST composite objective:
   `J(W) = PassRate(W) - lambda_cost * min(1.0, CostUSD(W) / 0.005) - lambda_mast * MASTViolationRate(W)` (`lambda_cost=0.15`, `lambda_mast=0.25`).
4. `mcts.py`: AFlow Soft Mixed-Probability MCTS optimizer ($k=3$ + Round-0 baseline, $\lambda_{\text{exp}}=0.2$, $\alpha=0.4$):
   `P_mixed(i) = lambda_exp * (1/n) + (1 - lambda_exp) * exp(alpha*(s_i - s_max)) / sum_j exp(alpha*(s_j - s_max))`
   Must evaluate candidates against deterministic scenarios (note: `SignedMCPFirewall` is fail-closed and ignores `enable_mcp_firewall=False`, so Round-0 baselines still fail `mcp_poison` cleanly as `BLOCKED` by omitting `on_block` edges and `AdversarialSafeguard`), map observed MAST flags/blocks to structural graph mutations (`FM-1.3` -> `stall_reset=2` + `GroundingHint`, `FM-2.4` -> `DehallucinateClarifier`, `FM-2.6` -> strict tool binding + `ReviewRevise`, `FM-3.1`/`FM-3.2` -> cyclic `DeterministicVerifier` `max_retries=3`, MCP block -> `AdversarialSafeguard`, high-cost passing node -> Puppeteer downgrade `titan -> mimas`), compute the Pareto frontier, persist `compile_sessions` + `mcts_nodes`, and emit live SSE events.
5. `transpiler.py`: Deterministic code generator exporting a compiled `WorkflowSpec` into standalone Python + FastAPI source and an A2A `AgentCard`.
6. `test_compiler.py`: Unit tests using `MockLLMClient` verifying spec parsing, Soft Mixed-Probability selection math, `J(W)` composite scoring, MAST-targeted graph mutations, Pareto frontier selection, and valid Python AST generation from `transpiler.py`. Run `pytest backend/tests/test_compiler.py` until all pass.
```

---

## Thread 4: Executable Workloads, FastAPI/SSE/A2A API, Entry Point & OpenAPI Export

```text
Read `.kiro/steering/00-begraphino-steering.md`, `docs/01-system-architecture.md`, and `docs/02-data-and-api-contracts.md`.

Implement ONLY `backend/workloads/` (`sandbox.py`, `scenarios.py`, `verifier.py`), `backend/api/` (`routes_compile.py`, `routes_runs.py`, `routes_sandbox.py`, `routes_events.py`, `routes_a2a.py`), `backend/main.py`, `backend/fixtures/` (optional prewarmed JSON fixture), `backend/openapi.json` (auto-exported), and `backend/tests/` (`test_workloads.py`, `test_api.py`).

Requirements:
1. `backend/workloads/`:
   - `sandbox.py`: Stateful Payment/Order microservice simulation + signed MCP tools + toggleable `ChaosConfig` (`webhook_drift`, `mcp_rug_pull`, `mcp_poisoning`, `retry_storm_429`, `iam_regression`).
   - `scenarios.py`: All 4 deterministic verification scenarios (Schema/Webhook Drift, HTTP 429 Retry Storm, Poisoned/Rug-Pulled MCP Tool, Irreversible IAM Config Regression).
   - `verifier.py`: Pure Python `DeterministicVerifier` executing real contract assertions (`ScenarioEvalResult`, zero LLM-as-judge).
2. `backend/api/` & `backend/main.py`:
   - Configure FastAPI lifespan (SQLite WAL table init), `CORS_ORIGINS`, and auto-export `backend/openapi.json`.
   - Implement every endpoint in `docs/02-data-and-api-contracts.md`:
     - `GET /api/health`
     - `GET /api/scenarios`
     - `POST /api/compile/start` (supports optional `X-Gemini-Api-Key` header)
     - `GET /api/compile/prewarmed`
     - `GET /api/compile/{session_id}`
     - `GET /api/compile/{session_id}/export`
     - `POST /api/runs/execute`
     - `GET /api/runs/{run_id}`
     - `POST /api/runs/{run_id}/approve`
     - `GET /api/runs/{run_id}/evidence`
     - `POST /api/sandbox/chaos`
     - `GET /api/events/{session_id}` (SSE)
     - `GET /.well-known/agent.json` (A2A `AgentCard`)
     - `POST /a2a/tasks/send` (A2A JSON-RPC 2.0)
3. `test_workloads.py` & `test_api.py`: End-to-end deterministic tests with `MockLLMClient` and `httpx.AsyncClient` verifying all 4 chaos scenarios, all 14 endpoints, SSE streaming, A2A JSON-RPC 2.0, and `backend/openapi.json` generation. Run `pytest backend/tests` until all pass.
```
