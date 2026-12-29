"""BeGraphino FastAPI application (REST + SSE + A2A control plane).

Run: ``uvicorn backend.main:app`` from the repository root. :func:`create_app` is the factory
used by tests and tooling; it reads settings eagerly (for CORS) but opens SQLite, builds the
Gemini client and the live sandbox only inside the lifespan.

Authentication: none, by design for the hackathon demo (usable from an incognito browser). The
API is a demo control plane, not a multi-tenant security boundary: it never returns credentials,
irreversible actions still require an explicit approval call, and BYOK keys sent in
``X-Gemini-Api-Key`` are used per request only (never logged or persisted).
"""

from __future__ import annotations

import logging
import random
import re
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api.deps import AppState, sanitize_error
from .api.routes_a2a import A2A_PATH, a2a_validation_handler
from .api.routes_a2a import router as a2a_router
from .api.routes_compile import PrewarmHydrationError, hydrate_prewarmed_fixture
from .api.routes_compile import router as compile_router
from .api.routes_events import router as events_router
from .api.routes_runtime import router as runtime_router
from .core.config import Settings, get_settings
from .core.event_bus import EventBus
from .core.llm_client import BaseLLMClient, GeminiLLMClient
from .core.storage import Storage, StorageError
from .workloads.sandbox_service import SandboxService

__all__ = ["API_VERSION", "app", "create_app"]

logger = logging.getLogger(__name__)
API_VERSION = "0.4.0"
DEFAULT_FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _cors_kwargs(origins: list[str]) -> dict[str, Any]:
    """Exact origins, ``*`` (credentials disabled) or ``https://*.vercel.app``-style patterns."""
    exact = [o.rstrip("/") for o in origins if o and "*" not in o]
    patterns = [o.rstrip("/") for o in origins if o and "*" in o and o != "*"]
    kwargs: dict[str, Any] = {
        "allow_methods": ["GET", "POST", "OPTIONS"],
        "allow_headers": ["Content-Type", "X-Gemini-Api-Key", "Last-Event-ID", "Cache-Control"],
        "allow_credentials": False,
    }
    if "*" in origins:
        kwargs["allow_origins"] = ["*"]
        return kwargs
    kwargs["allow_origins"] = exact
    if patterns:
        kwargs["allow_origin_regex"] = (
            "^(" + "|".join(re.escape(p).replace(r"\*", r"[a-z0-9-]+") for p in patterns) + ")$"
        )
    return kwargs


async def _hydrate_prewarmed(state: AppState) -> None:
    """Register the prewarmed compile fixture in SQLite so export/deploy/run can resolve it.

    A missing fixture is normal. A malformed or conflicting fixture is logged and does not stop
    startup (``GET /api/compile/prewarmed`` then reports it as a 500, as before).
    """
    try:
        result = await hydrate_prewarmed_fixture(state.storage, state.fixtures_dir)
    except (OSError, ValueError, PrewarmHydrationError, StorageError) as exc:
        logger.error("prewarmed compile fixture was NOT hydrated: %s", sanitize_error(exc))
        return
    if result is None:
        logger.info("no prewarmed compile fixture in %s", state.fixtures_dir)
    elif result.created:
        logger.info(
            "hydrated prewarmed compile session %s (%d MCTS nodes)",
            result.session_id,
            result.nodes_inserted,
        )
    else:
        logger.info("prewarmed compile session %s already persisted", result.session_id)


def create_app(
    *,
    settings: Settings | None = None,
    llm: BaseLLMClient | None = None,
    storage: Storage | None = None,
    event_bus: EventBus | None = None,
    sandbox: SandboxService | None = None,
    fixtures_dir: Path | None = None,
    rng_factory: Callable[[], random.Random] | None = None,
) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if isinstance(getattr(app.state, "begraphino", None), AppState):
            raise RuntimeError("application lifespan entered twice")
        owned_storage = storage is None
        store = storage or Storage(cfg.sqlite_db_path, busy_timeout_ms=cfg.sqlite_busy_timeout_ms)
        await store.connect()
        state = AppState(
            settings=cfg,
            storage=store,
            bus=event_bus or EventBus(history_size=2000, run_history_size=500, queue_size=512),
            llm=llm or GeminiLLMClient(cfg, storage=store),
            sandbox=sandbox or SandboxService(),
            fixtures_dir=fixtures_dir or DEFAULT_FIXTURES_DIR,
        )
        if rng_factory is not None:
            state.rng_factory = rng_factory
        await _hydrate_prewarmed(state)
        app.state.begraphino = state
        try:
            yield
        finally:
            await state.shutdown()
            app.state.begraphino = None
            if owned_storage:
                await store.close()

    app = FastAPI(
        title="BeGraphino API",
        version=API_VERSION,
        description=(
            "MAST-guided agentic workflow compiler and governed runtime: compile sessions, "
            "governed runs with human approval, SHA-256 evidence tape, chaos sandbox, SSE and A2A."
        ),
        lifespan=lifespan,
    )
    app.add_middleware(CORSMiddleware, **_cors_kwargs(list(cfg.cors_origins)))

    async def validation_handler(request: Request, exc: Exception) -> JSONResponse:
        assert isinstance(exc, RequestValidationError)
        if request.url.path == A2A_PATH:
            return await a2a_validation_handler(request, exc)
        return await request_validation_exception_handler(request, exc)  # type: ignore[return-value]

    app.add_exception_handler(RequestValidationError, validation_handler)
    app.include_router(runtime_router)
    app.include_router(compile_router)
    app.include_router(events_router)
    app.include_router(a2a_router)
    return app


app = create_app()
