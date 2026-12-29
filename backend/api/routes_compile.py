"""Compiler control plane: start/inspect MCTS compile sessions, export and deploy winners."""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, ValidationError

from ..compiler.mcts_optimizer import EVENT_COMPILE_FAILED, MCTSOptimizer
from ..compiler.spec_parser import ALLOWED_SCENARIOS, parse_task_spec
from ..compiler.transpiler import TranspileError, build_agent_card, transpile_workflow
from ..core.contracts import (
    AgentCard,
    ChaosConfig,
    CompileStartRequest,
    ExportBundleResponse,
    MCTSNodeRecord,
    TaskSpec,
)
from ..core.llm_client import BaseLLMClient
from ..workloads.mcp_tools import ALL_SANDBOX_TOOLS, build_sandbox_firewall
from ..workloads.sandbox_service import SandboxService
from .deps import (
    AppState,
    CompileEntry,
    CompileSessionResponse,
    get_state,
    load_compile_session,
    sanitize_error,
)

__all__ = ["PREWARMED_FIXTURE", "CompileStartResponse", "router"]

logger = logging.getLogger(__name__)
router = APIRouter(tags=["compile"])
PREWARMED_FIXTURE = "prewarmed_compile_run.json"

GeminiKeyHeader = Annotated[
    str | None,
    Header(
        alias="X-Gemini-Api-Key",
        description="Optional bring-your-own Gemini API key (never logged or persisted).",
    ),
]


class CompileStartResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    status: str


async def _compile_job(
    state: AppState, entry: CompileEntry, request: CompileStartRequest, llm: BaseLLMClient
) -> None:
    sid = entry.session_id
    started = False
    try:
        entry.status = "PARSING"
        task_spec, _ = await parse_task_spec(
            request.raw_query,
            llm,
            default_scenarios=list(request.eval_scenarios) or None,
            lambda_cost=request.lambda_cost,
            lambda_mast=request.lambda_mast,
        )
        if request.eval_scenarios:  # explicit caller choice wins over the model's selection
            data = task_spec.model_dump()
            data["eval_scenarios"] = list(dict.fromkeys(request.eval_scenarios))
            task_spec = TaskSpec.model_validate(data)
        entry.status = "RUNNING"
        optimizer = MCTSOptimizer(
            storage=state.storage,
            event_bus=state.bus,
            llm=llm,
            evaluator=state.harness(llm).evaluate,
            rng=state.rng_factory(),
            max_rounds=request.rounds,
            allowed_tools=ALL_SANDBOX_TOOLS,
        )
        started = True
        await optimizer.compile(task_spec, session_id=sid)
        entry.status = "COMPLETED"
    except asyncio.CancelledError:
        entry.status, entry.error = "FAILED", "compile cancelled during shutdown"
        await _record_failure(state, sid, entry.error, optimizer_started=started)
        raise
    except Exception as exc:
        entry.status, entry.error = "FAILED", sanitize_error(exc)
        logger.warning("compile %s failed: %s", sid, type(exc).__name__)
        await _record_failure(state, sid, entry.error, optimizer_started=started)


async def _record_failure(
    state: AppState, sid: str, error: str, *, optimizer_started: bool
) -> None:
    """Persist a FAILED session when the optimizer never created one (it handles its own)."""
    try:
        row = await state.storage.get_compile_session(sid)
        if row is None:
            await state.storage.create_compile_session(
                sid, status="FAILED", pareto={"error": error}
            )
            await state.bus.publish(
                sid, EVENT_COMPILE_FAILED, {"error": error, "nodes_evaluated": 0}
            )
        elif row["status"] not in ("COMPLETED", "FAILED"):
            await state.storage.update_compile_session(
                sid, status="FAILED", pareto={**(row["pareto"] or {}), "error": error}
            )
    except Exception:  # never mask the original failure
        logger.exception("could not persist compile failure for %s", sid)


@router.post(
    "/api/compile/start",
    response_model=CompileStartResponse,
    status_code=202,
    summary="Start a HALO + MAST-guided MCTS compile session (background task)",
)
async def compile_start(
    body: CompileStartRequest,
    state: Annotated[AppState, Depends(get_state)],
    x_gemini_api_key: GeminiKeyHeader = None,
) -> CompileStartResponse:
    if not body.raw_query.strip():
        raise HTTPException(status_code=422, detail="raw_query must be a non-empty string")
    unknown = sorted(set(body.eval_scenarios) - set(ALLOWED_SCENARIOS))
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=f"unknown eval_scenarios {unknown}; allowed: {list(ALLOWED_SCENARIOS)}",
        )
    session_id = f"compile-{uuid.uuid4().hex}"
    entry = CompileEntry(session_id=session_id)
    state.register_compile(entry)
    llm = state.llm_for(x_gemini_api_key, body.bypass_cache)
    entry.task = state.spawn(_compile_job(state, entry, body, llm), name=f"compile:{session_id}")
    return CompileStartResponse(session_id=session_id, status=entry.status)


@router.get(
    "/api/compile/prewarmed",
    response_model=CompileSessionResponse,
    summary="Load the prewarmed compile session fixture (404 when not generated)",
)
async def compile_prewarmed(
    state: Annotated[AppState, Depends(get_state)],
) -> CompileSessionResponse:
    path = state.fixtures_dir / PREWARMED_FIXTURE
    if not path.is_file():
        raise HTTPException(
            status_code=404, detail="no prewarmed compile fixture has been generated"
        )
    try:
        return CompileSessionResponse.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError, ValueError):
        raise HTTPException(
            status_code=500, detail="prewarmed compile fixture failed schema validation"
        ) from None


@router.get(
    "/api/compile/{session_id}",
    response_model=CompileSessionResponse,
    summary="Compile session state, MCTS nodes, Pareto frontier and winning workflow",
)
async def compile_get(
    session_id: str, state: Annotated[AppState, Depends(get_state)]
) -> CompileSessionResponse:
    session = await load_compile_session(state, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=f"unknown compile session {session_id!r}")
    return session


async def _resolve_node(state: AppState, session_id: str, node_id: str | None) -> MCTSNodeRecord:
    row = await state.storage.get_compile_session(session_id)
    if row is None:
        if session_id in state.compiles:
            raise HTTPException(
                status_code=409, detail="compile session has not produced nodes yet"
            )
        raise HTTPException(status_code=404, detail=f"unknown compile session {session_id!r}")
    if node_id is None:
        node_id = row["best_node_id"]
        if row["status"] != "COMPLETED" or node_id is None:
            raise HTTPException(
                status_code=409, detail="compile session has no winning node (not COMPLETED)"
            )
    node = await state.storage.get_mcts_node(node_id)
    if node is None or node.session_id != session_id:
        raise HTTPException(
            status_code=404, detail=f"node {node_id!r} is not part of {session_id!r}"
        )
    return node


def _base_url(request: Request) -> str:
    return str(request.base_url).rstrip("/")


@router.get(
    "/api/compile/{session_id}/export",
    response_model=ExportBundleResponse,
    summary="Transpile the winning (or a given) workflow into Python/FastAPI + A2A AgentCard",
)
async def compile_export(
    session_id: str,
    request: Request,
    state: Annotated[AppState, Depends(get_state)],
    node_id: Annotated[
        str | None, Query(description="MCTS node to export (default: winner)")
    ] = None,
) -> ExportBundleResponse:
    node = await _resolve_node(state, session_id, node_id)
    # The exported workflow runs against the six sandbox tools; their trusted manifest comes
    # from a freshly built sandbox firewall (descriptors are deterministic; no chaos applied).
    firewall = build_sandbox_firewall(SandboxService(), ChaosConfig())
    try:
        return transpile_workflow(
            node.workflow_spec,
            base_url=_base_url(request),
            mcp_manifest=firewall.export_manifest(),
            session_id=session_id,
            node_id=node.node_id,
        )
    except TranspileError as exc:
        raise HTTPException(status_code=422, detail=sanitize_error(str(exc))) from None


@router.post(
    "/api/compile/{session_id}/deploy",
    response_model=AgentCard,
    summary="Deploy a compiled workflow as the live A2A agent (returns the new AgentCard)",
)
async def compile_deploy(
    session_id: str,
    request: Request,
    state: Annotated[AppState, Depends(get_state)],
    node_id: Annotated[
        str | None, Query(description="MCTS node to deploy (default: winner)")
    ] = None,
) -> AgentCard:
    node = await _resolve_node(state, session_id, node_id)
    try:
        card = build_agent_card(node.workflow_spec, base_url=_base_url(request))
    except TranspileError as exc:
        raise HTTPException(status_code=422, detail=sanitize_error(str(exc))) from None
    async with state.deploy_lock:
        state.deployed = node.workflow_spec.model_copy(deep=True)
    await state.bus.publish(
        "sandbox",
        "workflow_deployed",
        {
            "session_id": session_id,
            "node_id": node.node_id,
            "workflow_id": node.workflow_spec.workflow_id,
        },
    )
    return card
