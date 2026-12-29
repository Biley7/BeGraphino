"""Application state, dependency injection and shared API response models.

All mutable state lives in one :class:`AppState` created by the FastAPI lifespan (no module-level
singletons). Tests inject a ``MockLLMClient``, a temporary SQLite path and isolated sandboxes
through :func:`backend.main.create_app`.

Contract note: docs/02 defines no response DTOs for health, scenarios, chaos, compile-session,
run-state and run-execute responses. The API-local models below only use field names that
already exist in docs/02 (``compile_sessions`` / ``execution_runs`` columns, ``MCTSNodeRecord``,
``RunOutcome``, ``ChaosConfig``) and should be added to docs/02 by the contract owner.
"""

from __future__ import annotations

import asyncio
import logging
import random
import uuid
from collections import OrderedDict
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from ..compiler.templates import (
    MutationAction,
    apply_mutation,
    build_baseline_monolithic_titan,
)
from ..core.config import Settings
from ..core.contracts import (
    MCTSNodeRecord,
    ModelTier,
    PolicyVerdict,
    ProgressLedger,
    RunStatus,
    TaskLedger,
    TaskSpec,
    WorkflowSpec,
)
from ..core.event_bus import EventBus
from ..core.llm_client import BaseLLMClient
from ..core.storage import Storage
from ..runtime.executor import RunOutcome
from ..runtime.mcp_firewall import PoisoningScanner
from ..workloads.mcp_tools import ALL_SANDBOX_TOOLS, ScenarioHarness, ScenarioRun
from ..workloads.sandbox_service import SandboxService

__all__ = [
    "AppState",
    "CompileEntry",
    "CompileSessionResponse",
    "KeyBoundLLMClient",
    "RunEntry",
    "RunExecuteResponse",
    "RunStateResponse",
    "build_reference_workflow",
    "get_state",
    "load_compile_session",
    "sanitize_error",
]

logger = logging.getLogger(__name__)
_SCANNER = PoisoningScanner()
_REGISTRY_LIMIT = 256
SANDBOX_SESSION_ID = "sandbox"


def sanitize_error(exc: BaseException | str, limit: int = 240) -> str:
    """Client-safe error text: credential-like values redacted, length bounded."""
    text = exc if isinstance(exc, str) else f"{type(exc).__name__}: {exc}"
    return _SCANNER.redact(text)[:limit]


# --------------------------------------------------------------------------- #
# LLM adapter: binds a BYOK key / bypass_cache to every call (runtime operators do not pass them)
# --------------------------------------------------------------------------- #
class KeyBoundLLMClient(BaseLLMClient):
    """Delegating client that injects ``api_key_override`` and ``bypass_cache`` per request.

    The governed runtime's operators call ``generate`` without BYOK parameters, so a request's
    ``X-Gemini-Api-Key`` would otherwise only reach the compiler's own calls. The key lives only
    in process memory (with the run context, so an approval can resume the same run) and is
    never logged, persisted, cached or returned.
    """

    def __init__(
        self, inner: BaseLLMClient, *, api_key: str | None, bypass_cache: bool = False
    ) -> None:
        self._inner = inner
        self._api_key = api_key or None
        self._bypass = bypass_cache

    def __repr__(self) -> str:  # never reveal the key
        return f"KeyBoundLLMClient(byok={self._api_key is not None}, bypass={self._bypass})"

    async def generate(
        self,
        *,
        tier: ModelTier,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[BaseModel],
        model: str | None = None,
        api_key_override: str | None = None,
        bypass_cache: bool = False,
    ) -> Any:
        return await self._inner.generate(
            tier=tier,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_schema=response_schema,
            model=model,
            api_key_override=self._api_key or api_key_override,
            bypass_cache=self._bypass or bypass_cache,
        )


# --------------------------------------------------------------------------- #
# Default deployed workflow
# --------------------------------------------------------------------------- #
REFERENCE_MUTATIONS: tuple[MutationAction, ...] = (
    MutationAction.ADD_CYCLIC_VERIFIER,
    MutationAction.INSERT_SAFEGUARD,
    MutationAction.ENABLE_STALL_RESET,
)


def build_reference_workflow() -> WorkflowSpec:
    """Startup deployment: the Round-0 baseline bound to the six sandbox tools plus the
    compiler's verifier, safeguard and stall-reset mutations (Thread 3 catalog, unmodified)."""
    spec = build_baseline_monolithic_titan(allowed_tools=ALL_SANDBOX_TOOLS)
    for action in REFERENCE_MUTATIONS:
        spec, _, _ = apply_mutation(spec, action)
    return spec


# --------------------------------------------------------------------------- #
# Response models (API-local; see module docstring)
# --------------------------------------------------------------------------- #
class _Response(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CompileSessionResponse(_Response):
    session_id: str
    status: str
    task_spec: TaskSpec | None = None
    best_node_id: str | None = None
    pareto_node_ids: list[str] = Field(default_factory=list)
    pareto: dict[str, Any] | None = None
    nodes: list[MCTSNodeRecord] = Field(default_factory=list)
    winning_workflow: WorkflowSpec | None = None
    error: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class RunStateResponse(_Response):
    run_id: str
    workflow_id: str | None
    scenario_id: str
    mode: str
    status: str
    task_ledger: TaskLedger
    progress_ledger: ProgressLedger
    artifacts: dict[str, Any]
    total_tokens: int
    total_cost_usd: float
    latency_ms: float
    mast_flags: list[str]
    policy_blocks: list[PolicyVerdict]
    pending_approval: dict[str, Any] | None = None
    evidence_count: int = 0
    created_at: str | None = None
    updated_at: str | None = None


class RunExecuteResponse(_Response):
    run_id: str
    session_id: str
    status: RunStatus
    outcome: RunOutcome | None = None


# --------------------------------------------------------------------------- #
# Registries
# --------------------------------------------------------------------------- #
@dataclass
class CompileEntry:
    session_id: str
    status: str = "PENDING"
    error: str | None = None
    task: asyncio.Task[Any] | None = None


@dataclass
class RunEntry:
    run_id: str
    scenario_id: str
    workflow_id: str
    mode: str
    status: str = "PENDING"
    run: ScenarioRun | None = None
    outcome: RunOutcome | None = None
    error: str | None = None
    task: asyncio.Task[Any] | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


_TERMINAL = frozenset({"COMPLETED", "FAILED", "BLOCKED"})


@dataclass
class AppState:
    settings: Settings
    storage: Storage
    bus: EventBus
    llm: BaseLLMClient
    sandbox: SandboxService
    fixtures_dir: Path
    rng_factory: Callable[[], random.Random] = lambda: random.Random(0)
    deployed: WorkflowSpec = field(default_factory=build_reference_workflow)
    sandbox_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    deploy_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    compiles: OrderedDict[str, CompileEntry] = field(default_factory=OrderedDict)
    runs: OrderedDict[str, RunEntry] = field(default_factory=OrderedDict)
    tasks: set[asyncio.Task[Any]] = field(default_factory=set)
    closing: bool = False

    # ---------------------------------------------------------------- llm / harness
    def llm_for(self, api_key: str | None, bypass_cache: bool = False) -> BaseLLMClient:
        if not api_key and not bypass_cache:
            return self.llm
        return KeyBoundLLMClient(self.llm, api_key=api_key, bypass_cache=bypass_cache)

    def harness(self, llm: BaseLLMClient) -> ScenarioHarness:
        return ScenarioHarness(storage=self.storage, event_bus=self.bus, llm=llm)

    # ---------------------------------------------------------------- tasks
    def spawn(self, coro: Coroutine[Any, Any, Any], name: str) -> asyncio.Task[Any]:
        if self.closing:
            coro.close()
            raise HTTPException(status_code=503, detail="server is shutting down")
        task = asyncio.create_task(coro, name=name)
        self.tasks.add(task)

        def _done(t: asyncio.Task[Any]) -> None:
            self.tasks.discard(t)
            if not t.cancelled() and t.exception() is not None:
                logger.error("background task %s failed: %s", name, type(t.exception()).__name__)

        task.add_done_callback(_done)
        return task

    async def shutdown(self) -> None:
        self.closing = True
        pending = [t for t in self.tasks if not t.done()]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

    # ---------------------------------------------------------------- registries
    def _trim(self, registry: OrderedDict[str, Any]) -> None:
        while len(registry) > _REGISTRY_LIMIT:
            victim = next((k for k, v in registry.items() if v.status in _TERMINAL), None)
            if victim is None:
                return
            del registry[victim]

    def register_compile(self, entry: CompileEntry) -> None:
        self.compiles[entry.session_id] = entry
        self._trim(self.compiles)

    def register_run(self, entry: RunEntry) -> None:
        self.runs[entry.run_id] = entry
        self._trim(self.runs)

    @staticmethod
    def new_run_id() -> str:
        return f"run-{uuid.uuid4().hex}"


def get_state(request: Request) -> AppState:
    state = getattr(request.app.state, "begraphino", None)
    if not isinstance(state, AppState):
        raise HTTPException(status_code=503, detail="application is not initialized")
    return state


# --------------------------------------------------------------------------- #
# Shared loaders
# --------------------------------------------------------------------------- #
def _pareto_ids(pareto: dict[str, Any] | None, nodes: list[MCTSNodeRecord]) -> list[str]:
    ids = (pareto or {}).get("pareto_node_ids")
    if isinstance(ids, list) and all(isinstance(i, str) for i in ids):
        return list(ids)
    return [n.node_id for n in nodes if n.is_pareto_optimal]


async def load_compile_session(state: AppState, session_id: str) -> CompileSessionResponse | None:
    """Persisted session view (``GET /api/compile/{id}`` and the prewarm fixture)."""
    row = await state.storage.get_compile_session(session_id)
    entry = state.compiles.get(session_id)
    if row is None:
        if entry is None:
            return None
        return CompileSessionResponse(session_id=session_id, status=entry.status, error=entry.error)
    nodes = await state.storage.list_mcts_nodes(session_id)
    pareto = row["pareto"] if isinstance(row["pareto"], dict) else None
    best = next((n for n in nodes if n.node_id == row["best_node_id"]), None)
    return CompileSessionResponse(
        session_id=session_id,
        status=row["status"],
        task_spec=row["task_spec"],
        best_node_id=row["best_node_id"],
        pareto_node_ids=_pareto_ids(pareto, nodes),
        pareto=pareto,
        nodes=nodes,
        winning_workflow=best.workflow_spec if best else None,
        error=(pareto or {}).get("error") if pareto else (entry.error if entry else None),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )
