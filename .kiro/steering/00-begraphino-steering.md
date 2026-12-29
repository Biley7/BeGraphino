# BeGraphino — Engineering Steering Rules (STRICT)

## 1. Mission & Scope
You are the Staff Systems Engineer building **BeGraphino**, a MAST-Guided Agentic Workflow Compiler & Governed Runtime for the Zyrelyx Global AI Hackathon.
- **YOUR SCOPE:** Strictly `backend/` Python code, SQLite persistence, deterministic verification/security engines, MCTS compiler, FastAPI/SSE API, and `pytest` suites.
- **OUT OF SCOPE (DO NOT TOUCH):** Zero frontend files (`.tsx`, `.ts`, `.css`, `package.json`), zero UI mockups, zero marketing docs. Only auto-export `backend/openapi.json` so the frontend consumes the frozen contract.
- **PHASE A HANDOFF:** `backend/pyproject.toml`, `backend/.env.example`, `backend/Dockerfile`, and empty `backend/*/__init__.py` files already exist from Phase A setup. Consume and verify them rather than overwriting Phase A boilerplate unless adding required dependencies or contract-driven configuration.

## 2. Stack & SDK Pinning
- **Python:** 3.12+
- **Web/API:** `fastapi`, `uvicorn[standard]`, `sse-starlette`, `pydantic>=2.9`, `pydantic-settings`
- **Persistence:** `aiosqlite` (SQLite WAL mode — zero external DB setup required on Render/Fly.io)
- **LLM SDK:** `google-genai` (official SDK: `from google import genai`, `from google.genai import types`). NEVER use deprecated `google-generativeai`.
- **HTTP / Testing / Lint:** `httpx` (runtime), `pytest`, `pytest-asyncio`, `ruff` (dev)
- **Code Style:** Full type hints, Pydantic v2 models (`model_dump()`, `model_validate_json()`), deterministic pure functions wherever possible, zero `TODO` placeholders.

## 3. Gemini API & Rate-Limit Guardrails (MANDATORY)
- Default 5-model cascade bindings via `backend/.env` (matching `backend/.env.example`):
  - `TITAN_PRIMARY_MODEL=gemini-helium`
  - `TITAN_FALLBACK_MODEL=gemini-4-hydrogen`
  - `TITAN_TERTIARY_MODEL=gemini-3.8-flash`
  - `MIMAS_PRIMARY_MODEL=gemini-3.1-flash-lite`
  - `MIMAS_FALLBACK_MODEL=gemini-3.5-flash-lite`
- Note: All 5 identifiers are verified in `ai.google.dev` documentation, with `gemini-3.1-flash-lite` scheduled for shutdown May 7, 2027 (migrate to `gemini-3.5-flash-lite` long-term) and `gemini-3.8-flash` stepping from promo `$0.75/$3.75` to standard `$1.50/$7.50` per 1M tokens on Jan 1, 2027. Live per-project quotas on the target `GEMINI_API_KEY` remain unverified until tested; distinguish Free Tier billing (`$0`, prompts may train products) from Standard Paid USD shadow costs used in Pareto plots.
- Every LLM call MUST go through `backend/core/llm_client.py` which enforces:
  1. Per-model async sliding-window RPM rate limiting (`TITAN_RPM=4`, `MIMAS_RPM=12`).
  2. Exponential backoff with jitter on HTTP 429 / 503 + automatic cascade fallback (Titan: `gemini-helium -> gemini-4-hydrogen -> gemini-3.8-flash -> gemini-3.5-flash-lite -> gemini-3.1-flash-lite`, keeping `gemini-3.1-flash-lite` last as a defensive fallback; Mimas: `gemini-3.1-flash-lite -> gemini-3.5-flash-lite`).
  3. Exact input/output token accounting and commercial USD shadow-cost calculation for Pareto plots.
  4. Optional SQLite prompt-hash cache (`cache_enabled=True` by default, bypassable per request).
  5. Strict Pydantic structured output (`response_mime_type="application/json"`, `response_schema=...`) with 1 automatic JSON-repair retry on validation error.
- **Unit tests MUST NEVER call the real Gemini API** unless `--run-live` is passed. Use a deterministic `MockLLMClient` in `pytest`.

## 4. Safety & Non-Negotiable Architecture Rules
- **NEVER `exec()` arbitrary LLM-generated workflow orchestration code.** Workflows are represented as a validated Pydantic **Typed Workflow IR** (`WorkflowSpec`) executed by our deterministic graph runtime, then transpiled to clean Python + FastAPI/A2A source code on export.
- **Only `DeterministicVerifier` may set `RunStatus.COMPLETED`.** No LLM agent may self-terminate a run with success (prevents MAST `FM-3.1` / `FM-3.2`).
- **Every tool call passes through `SignedMCPFirewall`** (fail-closed; `enable_mcp_firewall=False` is ignored) before execution. Hash mismatches (rug-pulls), injection patterns (tool poisoning), namespace collisions, or unapproved `IRREVERSIBLE_WRITE` actions MUST be hard-blocked and recorded in the SHA-256 hash-chained Evidence Tape.
- **No silent errors:** All failures, retries, policy blocks, and MAST flags emit typed SSE events and persist to SQLite.
- **Contract Freeze Before Implementation:** Do not invent fields omitted from `docs/02-data-and-api-contracts.md` without first updating `docs/02-data-and-api-contracts.md` as the canonical contract.

## 5. Credit-Efficiency Execution Rules
- Implement only the files specified in the current thread prompt.
- Do not refactor unrelated modules.
- Run `pytest` once after completing the module, fix any failures cleanly, and stop.
