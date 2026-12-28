# BeGraphino — Kiro Execution Plan

> [!NOTE]
> **Phase A Alignment:** Phase A (Antigravity) has already created `backend/pyproject.toml`, `backend/.env.example`, `backend/Dockerfile`, and empty `__init__.py` package stubs across `backend/`. Kiro threads must consume these files rather than recreating them from scratch, and must resolve the pending schemas in `docs/02-data-and-api-contracts.md` before coding against them.

Open **one fresh Kiro thread per module**. Keep thread context scoped to the current module to avoid cross-module drift and unnecessary token spend.

---

## Thread 1: Core Contracts, SQLite WAL & Gemini Resilience Client

```text
Read `.kiro/steering/00-begraphino-steering.md`, `docs/00-PROJECT-CONTEXT.md`, `docs/01-system-architecture.md`, and `docs/02-data-and-api-contracts.md`.

First inspect the existing Phase A `backend/pyproject.toml` and `backend/.env.example` (do not overwrite Phase A packaging unless a dependency gap exists).
Resolve and freeze any missing schemas in `docs/02-data-and-api-contracts.md` (Section 3) before writing code.

Implement ONLY `backend/core/` (`config.py`, `contracts.py`, `storage.py`, `event_bus.py`, `llm_client.py`) and `backend/tests/` (`conftest.py`, `test_core.py`).

Requirements:
1. `config.py`: Pydantic Settings aligned with `backend/.env.example`:
   - `TITAN_PRIMARY_MODEL=gemini-helium`
   - `TITAN_FALLBACK_MODEL=gemini-4-hydrogen`
   - `TITAN_TERTIARY_MODEL=gemini-3.8-flash`
   - `MIMAS_PRIMARY_MODEL=gemini-3.1-flash-lite`
   - `MIMAS_FALLBACK_MODEL=gemini-3.5-flash-lite`
   - `TITAN_RPM=4`, `MIMAS_RPM=12`
   Include a per-1M-token USD reference shadow-pricing map for all 5 models (noting Standard Paid Tier rates, `gemini-3.8-flash` promo-to-standard transition on 2027-01-01, and `gemini-3.1-flash-lite` shutdown on 2027-05-07), separate from Free Tier $0 billing.
2. `contracts.py`: Exact Pydantic v2 models from `docs/02-data-and-api-contracts.md`, including `WorkflowSpec`, `TaskSpec`, `MCTSNodeRecord`, `TaskLedger`, `ProgressLedger`, `EvidenceEntry`, `MCPToolDescriptor`, `ToolExecutionResult`, `LLMCallResult`, and A2A `AgentCard`.
3. `storage.py`: Async SQLite WAL layer (`aiosqlite`) creating the 5 canonical tables cleanly with full CRUD helpers.
4. `event_bus.py`: Lightweight asyncio fan-out queue keyed by `session_id` / `run_id` for SSE streaming.
5. `llm_client.py`: Async wrapper around `google-genai` (`genai.Client`) supporting:
   - Per-model async token-bucket rate limiter
   - Exponential backoff with jitter + automatic cascade fallback on 429/503 (`gemini-helium` -> `gemini-4-hydrogen` -> `gemini-3.8-flash` -> `gemini-3.1-flash-lite` -> `gemini-3.5-flash-lite`)
   - Per-request BYOK override (`api_key_override`)
   - SQLite deterministic prompt-hash caching (`bypass_cache` flag)
   - Strict Pydantic JSON structured output with 1 validation-repair retry
   - Accurate token & USD shadow-cost extraction (`LLMCallResult`)
6. `conftest.py` + `test_core.py`: Provide a reusable `MockLLMClient` and unit tests verifying rate limiting, 429 fallback cascading, SQLite cache hit/miss, and storage persistence. Run `pytest backend/tests/test_core.py` until all pass.
```

---

## Threads 2–4: Pending Specification & Ownership Map

> [!WARNING]
> **Truncation Notice:** The pre-Phase-A `docs/03-kiro-execution-plan.md` file ended mid-prompt inside Thread 1 (`line 23`). Exact thread prompts and credit budgets for Threads 2–4 were not present in the repository.

Pending Kiro implementation scope by module boundary (from `docs/01-system-architecture.md` and `.kiro/steering/00-begraphino-steering.md`):

- **Runtime Plane (`backend/runtime/` + `backend/tests/test_runtime.py`):** Dual-Ledger orchestrator (`TaskLedger` + `ProgressLedger`, stall reset > 2), Typed Pub-Sub Artifact Pool, `SignedMCPFirewall` (SHA-256 rug-pull, poisoning, shadowing, 3-tier reversibility), 6-mode deterministic MAST detector (`FM-1.3`, `FM-1.5`, `FM-2.4`, `FM-2.6`, `FM-3.1`, `FM-3.2`), SHA-256 hash-chained Evidence Tape.
- **Compiler Plane (`backend/compiler/` + `backend/tests/test_compiler.py`):** HALO 1-pass `TaskSpec` parser, `WorkflowSpec` IR validator & Python/FastAPI/A2A source transpiler, MAST-guided Soft Mixed-Probability MCTS optimizer, Puppeteer heterogeneous tier router (`mimas` vs. `titan` vs. `deterministic`).
- **Workloads & API Plane (`backend/workloads/`, `backend/api/`, `backend/main.py`, `backend/openapi.json`, `backend/tests/test_api.py`):** Sandboxed Payment/Order microservice + chaos switches, 4 deterministic verification scenarios + `DeterministicVerifier`, FastAPI REST/SSE/A2A endpoints, and automatic `backend/openapi.json` export for frontend integration.
