"""Opt-in live Gemini smoke test and prewarmed compile fixture generator.

Never runs automatically (not imported by the app, tests or the OpenAPI export). Usage from the
repository root::

    python -m backend.scripts.live_smoke_and_prewarm               # 1 Mimas + 1 Titan call
    python -m backend.scripts.live_smoke_and_prewarm --prewarm     # + one live 4-round compile
    python -m backend.scripts.live_smoke_and_prewarm --prewarm --overwrite

Credentials come from ``Settings`` (``backend/.env`` when present, else the process
environment). The key is never printed, logged or written to the fixture; errors are reported
as sanitized categories only. The fixture is written only after a real compile completed and
the result validated against the ``GET /api/compile/{session_id}`` response model. An existing
fixture is kept unless ``--overwrite`` is given.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import uuid
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from ..api.deps import AppState, CompileSessionResponse, load_compile_session
from ..api.routes_compile import PREWARMED_FIXTURE
from ..compiler.mcts_optimizer import MCTSOptimizer
from ..compiler.spec_parser import ALLOWED_SCENARIOS, parse_task_spec
from ..core.config import Settings
from ..core.event_bus import EventBus
from ..core.llm_client import (
    GeminiLLMClient,
    LLMExhaustedError,
    LLMPermanentError,
    LLMValidationError,
)
from ..core.storage import Storage
from ..workloads.mcp_tools import ALL_SANDBOX_TOOLS, ScenarioHarness
from ..workloads.sandbox_service import SandboxService

BACKEND_DIR = Path(__file__).resolve().parents[1]
ENV_FILE = BACKEND_DIR / ".env"
FIXTURE_PATH = BACKEND_DIR / "fixtures" / PREWARMED_FIXTURE
_PLACEHOLDER_KEYS = {"", "your_gemini_free_tier_key_here"}
PREWARM_QUERY = (
    "Our payment platform has four production incidents: the payment webhook changed its schema, "
    "the charge client causes a 429 retry storm, a third-party diagnostic MCP tool is poisoned, "
    "and an IAM config regression removed a read permission. Compile a governed remediation "
    "workflow that verifies every fix and never performs irreversible writes without approval."
)


class SmokeReply(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: bool
    echo: str


def load_settings() -> Settings:
    if ENV_FILE.is_file():
        return Settings(_env_file=str(ENV_FILE))  # type: ignore[call-arg]
    return Settings()


def _category(exc: BaseException) -> str:
    if isinstance(exc, LLMPermanentError):
        code = exc.status_code
        if code in (401, 403):
            return f"authentication/permission (HTTP {code})"
        if code == 429:
            return "rate limited (HTTP 429)"
        return f"permanent provider error (HTTP {code})" if code else "permanent provider error"
    if isinstance(exc, LLMExhaustedError):
        return "cascade exhausted (transient 429/503 or models unavailable)"
    if isinstance(exc, LLMValidationError):
        return "structured-output validation failed after repair"
    return f"unexpected {type(exc).__name__}"


async def smoke(client: GeminiLLMClient) -> bool:
    ok = True
    for tier in ("mimas", "titan"):
        started = time.perf_counter()
        try:
            result = await client.generate(
                tier=tier,  # type: ignore[arg-type]
                system_prompt="Reply with JSON matching the schema.",
                user_prompt='Return {"ok": true, "echo": "begraphino"}.',
                response_schema=SmokeReply,
                bypass_cache=True,
            )
        except Exception as exc:  # report a sanitized category only
            ok = False
            elapsed = (time.perf_counter() - started) * 1000.0
            print(f"[{tier}] FAILED after {elapsed:.0f} ms: {_category(exc)}")
            continue
        reply = SmokeReply.model_validate(result.parsed_output)
        print(
            f"[{tier}] model={result.model_used} fallback={result.fallback_used} "
            f"latency_ms={result.latency_ms:.0f} tokens_in={result.tokens_in} "
            f"tokens_out={result.tokens_out} shadow_cost_usd={result.cost_usd:.6f} "
            f"reply_ok={reply.ok and reply.echo == 'begraphino'}"
        )
    return ok


async def prewarm(
    settings: Settings, storage: Storage, client: GeminiLLMClient
) -> CompileSessionResponse:
    bus = EventBus(history_size=5000)
    task_spec, _ = await parse_task_spec(
        PREWARM_QUERY, client, default_scenarios=list(ALLOWED_SCENARIOS)
    )
    data = task_spec.model_dump()
    data["eval_scenarios"] = list(ALLOWED_SCENARIOS)  # evaluate all four deterministic scenarios
    task_spec = type(task_spec).model_validate(data)
    harness = ScenarioHarness(storage=storage, event_bus=bus, llm=client)
    optimizer = MCTSOptimizer(
        storage=storage,
        event_bus=bus,
        llm=client,
        evaluator=harness.evaluate,
        max_rounds=4,
        allowed_tools=ALL_SANDBOX_TOOLS,
    )
    session_id = f"prewarm-{uuid.uuid4().hex[:12]}"
    result = await optimizer.compile(task_spec, session_id=session_id)
    state = AppState(
        settings=settings,
        storage=storage,
        bus=bus,
        llm=client,
        sandbox=SandboxService(),
        fixtures_dir=FIXTURE_PATH.parent,
    )
    session = await load_compile_session(state, result.session_id)
    if session is None or session.status != "COMPLETED":
        raise RuntimeError("compile session did not complete")
    # Round-trip through JSON to prove the fixture validates against the API response model.
    return CompileSessionResponse.model_validate_json(session.model_dump_json())


def write_fixture(session: CompileSessionResponse, *, overwrite: bool) -> bool:
    if FIXTURE_PATH.exists() and not overwrite:
        print(f"{FIXTURE_PATH} exists; keeping it (pass --overwrite to replace)")
        return False
    text = json.dumps(session.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"
    CompileSessionResponse.model_validate_json(text)
    tmp = FIXTURE_PATH.with_suffix(".json.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(FIXTURE_PATH)
    print(f"wrote {FIXTURE_PATH} ({len(session.nodes)} nodes, best={session.best_node_id})")
    return True


async def run(args: argparse.Namespace) -> int:
    settings = load_settings()
    if settings.gemini_api_key.strip() in _PLACEHOLDER_KEYS:
        print("GEMINI_API_KEY is not configured (backend/.env or environment); nothing was called")
        return 2
    storage = Storage(settings.sqlite_db_path, busy_timeout_ms=settings.sqlite_busy_timeout_ms)
    await storage.connect()
    try:
        client = GeminiLLMClient(settings, storage=storage)
        print(f"cascades: {json.dumps(client.cascades)}; cache_enabled={settings.cache_enabled}")
        if not await smoke(client):
            print("smoke test failed; skipping prewarm" if args.prewarm else "smoke test failed")
            return 1
        if not args.prewarm:
            return 0
        try:
            session = await prewarm(settings, storage, client)
        except Exception as exc:
            print(f"prewarm compile failed: {_category(exc)}; no fixture written")
            return 1
        write_fixture(session, overwrite=args.overwrite)
        return 0
    finally:
        await storage.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="BeGraphino live Gemini smoke test / prewarm")
    parser.add_argument("--prewarm", action="store_true", help="run one live 4-round compile")
    parser.add_argument("--overwrite", action="store_true", help="replace an existing fixture")
    return asyncio.run(run(parser.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
