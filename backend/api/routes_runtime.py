"""Runtime control plane: health, scenarios, chaos switches, governed runs, approvals, evidence."""

from __future__ import annotations

import asyncio
import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict

from ..compiler.templates import build_baseline_monolithic_titan
from ..core.contracts import (
    ApprovalRequest,
    ChaosConfig,
    EvidenceChainResponse,
    PolicyVerdict,
    ProgressLedger,
    RunExecuteRequest,
    TaskLedger,
    WorkflowSpec,
)
from ..core.llm_client import BaseLLMClient, build_cascades
from ..runtime.evidence_tape import EvidenceTape
from ..runtime.executor import ApprovalError, RunOutcome, WorkflowRuntimeError
from ..workloads.mcp_tools import ALL_SANDBOX_TOOLS, ScenarioRun
from ..workloads.scenarios import SCENARIO_IDS, get_scenario, list_scenarios
from .deps import (
    SANDBOX_SESSION_ID,
    AppState,
    RunEntry,
    RunExecuteResponse,
    RunStateResponse,
    get_state,
    sanitize_error,
)

__all__ = [
    "ChaosUpdateResponse",
    "HealthResponse",
    "SandboxHealth",
    "ScenariosResponse",
    "drive_run",
    "prepare_run",
    "router",
]

logger = logging.getLogger(__name__)
router = APIRouter(tags=["runtime"])

GeminiKeyHeader = Annotated[
    str | None,
    Header(
        alias="X-Gemini-Api-Key",
        description="Optional bring-your-own Gemini API key (never logged or persisted).",
    ),
]


# --------------------------------------------------------------------------- #
# Response models
# --------------------------------------------------------------------------- #
class _Response(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SandboxHealth(_Response):
    healthy: bool
    http_status: int
    failing_scenarios: list[str]
    active_chaos: ChaosConfig
    details: dict[str, Any]


class HealthResponse(_Response):
    status: str
    storage: dict[str, Any]
    models: dict[str, list[str]]
    rpm: dict[str, int]
    cache_enabled: bool
    api_key_configured: bool
    deployed_workflow_id: str
    sandbox: SandboxHealth


class ScenariosResponse(_Response):
    scenarios: list[dict[str, Any]]
    chaos: ChaosConfig
    health: SandboxHealth


class ChaosUpdateResponse(_Response):
    chaos: ChaosConfig
    health: SandboxHealth
    http_status: int


async def _live_health(state: AppState) -> SandboxHealth:
    async with state.sandbox_lock:
        return SandboxHealth.model_validate(state.sandbox.check_health())


# --------------------------------------------------------------------------- #
# Health, scenarios, chaos
# --------------------------------------------------------------------------- #
@router.get(
    "/api/health", response_model=HealthResponse, summary="Service, SQLite and sandbox health"
)
async def health(state: Annotated[AppState, Depends(get_state)]) -> HealthResponse:
    try:
        storage = {
            "ok": await state.storage.ping(),
            "journal_mode": await state.storage.journal_mode(),
        }
    except Exception as exc:
        storage = {"ok": False, "error": type(exc).__name__}
    settings = state.settings
    return HealthResponse(
        status="ok" if storage.get("ok") else "degraded",
        storage=storage,
        models=build_cascades(settings),
        rpm={"titan": settings.titan_rpm, "mimas": settings.mimas_rpm},
        cache_enabled=settings.cache_enabled,
        api_key_configured=bool(settings.gemini_api_key),
        deployed_workflow_id=state.deployed.workflow_id,
        sandbox=await _live_health(state),
    )


@router.get(
    "/api/scenarios", response_model=ScenariosResponse, summary="The four deterministic scenarios"
)
async def scenarios(state: Annotated[AppState, Depends(get_state)]) -> ScenariosResponse:
    health_view = await _live_health(state)
    return ScenariosResponse(
        scenarios=list_scenarios(), chaos=health_view.active_chaos, health=health_view
    )


@router.post(
    "/api/sandbox/chaos",
    response_model=ChaosUpdateResponse,
    summary="Set the live sandbox chaos switches (isolated runs are unaffected)",
)
async def sandbox_chaos(
    body: ChaosConfig,
    state: Annotated[AppState, Depends(get_state)],
    reset_handlers: Annotated[
        bool, Query(description="Restore pristine handlers before applying the switches")
    ] = False,
) -> ChaosUpdateResponse:
    async with state.sandbox_lock:
        if reset_handlers:
            state.sandbox.reset()
        chaos = state.sandbox.set_chaos(body)
        health_view = SandboxHealth.model_validate(state.sandbox.check_health())
    await state.bus.publish(
        SANDBOX_SESSION_ID,
        "chaos_updated",
        {
            "chaos": chaos.model_dump(),
            "reset_handlers": reset_handlers,
            "healthy": health_view.healthy,
            "failing_scenarios": list(health_view.failing_scenarios),
        },
    )
    return ChaosUpdateResponse(chaos=chaos, health=health_view, http_status=health_view.http_status)


# --------------------------------------------------------------------------- #
# Run helpers (shared with the A2A route)
# --------------------------------------------------------------------------- #
async def prepare_run(state: AppState, scenario_id: str, llm: BaseLLMClient) -> ScenarioRun:
    """Isolated per-run state: a clone of the live sandbox plus the scenario's chaos."""
    async with state.sandbox_lock:
        base = state.sandbox.clone()
    return state.harness(llm).prepare(scenario_id, base=base)


async def _promote(state: AppState, entry: RunEntry) -> None:
    """Copy a deterministically verified handler from the run's sandbox into the live one."""
    if entry.run is None:
        return
    filename = get_scenario(entry.scenario_id).target_handler
    source = entry.run.sandbox.handler_source(filename)
    async with state.sandbox_lock:
        if state.sandbox.handler_source(filename) == source:
            return
        result = state.sandbox.apply_patch(filename, source, origin=f"verified:{entry.run_id}")
        healthy = state.sandbox.check_health()["healthy"]
    await state.bus.publish(
        SANDBOX_SESSION_ID,
        "sandbox_patch_promoted",
        {
            "run_id": entry.run_id,
            "handler": filename,
            "applied": result.applied,
            "sha256": result.sha256,
            "healthy": healthy,
        },
    )


async def _settle(state: AppState, entry: RunEntry, outcome: RunOutcome) -> None:
    entry.outcome = outcome
    entry.status = outcome.status
    if entry.mode == "baseline":
        await state.storage.update_execution_run(entry.run_id, mode="baseline")
    if outcome.status == "COMPLETED":
        await _promote(state, entry)


async def _record_run_error(state: AppState, entry: RunEntry, error: str) -> None:
    entry.status, entry.error = "FAILED", error
    try:
        row = await state.storage.get_execution_run(entry.run_id)
        if row is None:
            await state.storage.create_execution_run(
                entry.run_id,
                workflow_id=entry.workflow_id,
                scenario_id=entry.scenario_id,
                mode=entry.mode,
                status="FAILED",
            )
        elif row["status"] in ("PENDING", "RUNNING"):
            await state.storage.update_execution_run(entry.run_id, status="FAILED")
        await state.bus.publish(entry.run_id, "run_error", {"error": error}, run_id=entry.run_id)
    except Exception:
        logger.exception("could not persist failure of run %s", entry.run_id)


async def drive_run(state: AppState, entry: RunEntry, spec: WorkflowSpec) -> RunOutcome:
    """Execute through the run's own GovernedExecutor (holds the run lock throughout)."""
    assert entry.run is not None
    async with entry.lock:
        entry.status = "RUNNING"
        try:
            outcome = await entry.run.executor.execute(
                spec,
                scenario_id=entry.scenario_id,
                task_context=entry.run.task_context(),
                session_id=entry.run_id,
                run_id=entry.run_id,
            )
        except WorkflowRuntimeError as exc:
            await _record_run_error(state, entry, sanitize_error(str(exc)))
            raise
        except asyncio.CancelledError:
            await _record_run_error(state, entry, "run cancelled during shutdown")
            raise
        except Exception as exc:
            await _record_run_error(state, entry, sanitize_error(exc))
            raise
        await _settle(state, entry, outcome)
        return outcome


async def _drive_background(state: AppState, entry: RunEntry, spec: WorkflowSpec) -> None:
    try:
        await drive_run(state, entry, spec)
    except Exception:  # already persisted + published by drive_run
        logger.warning("background run %s failed", entry.run_id)


async def _find_workflow(state: AppState, workflow_id: str) -> WorkflowSpec | None:
    if state.deployed.workflow_id == workflow_id:
        return state.deployed
    for session in await state.storage.list_compile_sessions(limit=100):
        for node in await state.storage.list_mcts_nodes(session["session_id"]):
            if node.workflow_spec.workflow_id == workflow_id:
                return node.workflow_spec
    return None


async def _select_workflow(state: AppState, body: RunExecuteRequest) -> WorkflowSpec:
    if body.mode == "baseline":
        if body.workflow_spec is not None or body.workflow_id is not None:
            raise HTTPException(
                status_code=422, detail="mode='baseline' always runs the Round-0 baseline workflow"
            )
        return build_baseline_monolithic_titan(allowed_tools=ALL_SANDBOX_TOOLS)
    if body.workflow_spec is not None:
        if body.workflow_id is not None and body.workflow_id != body.workflow_spec.workflow_id:
            raise HTTPException(status_code=422, detail="workflow_id does not match workflow_spec")
        return body.workflow_spec
    if body.workflow_id is not None:
        found = await _find_workflow(state, body.workflow_id)
        if found is None:
            raise HTTPException(status_code=404, detail=f"unknown workflow {body.workflow_id!r}")
        return found
    return state.deployed


# --------------------------------------------------------------------------- #
# Runs
# --------------------------------------------------------------------------- #
@router.post(
    "/api/runs/execute",
    response_model=RunExecuteResponse,
    summary="Execute a workflow against a scenario on an isolated clone of the live sandbox",
)
async def runs_execute(
    body: RunExecuteRequest,
    state: Annotated[AppState, Depends(get_state)],
    x_gemini_api_key: GeminiKeyHeader = None,
    background: Annotated[
        bool,
        Query(description="Return immediately with the run_id and execute in the background"),
    ] = False,
) -> RunExecuteResponse:
    if body.scenario_id not in SCENARIO_IDS:
        raise HTTPException(
            status_code=422, detail=f"unknown scenario_id; allowed: {list(SCENARIO_IDS)}"
        )
    spec = await _select_workflow(state, body)
    llm = state.llm_for(x_gemini_api_key, body.bypass_cache)
    run = await prepare_run(state, body.scenario_id, llm)
    entry = RunEntry(
        run_id=state.new_run_id(),
        scenario_id=body.scenario_id,
        workflow_id=spec.workflow_id,
        mode=body.mode,
        run=run,
    )
    state.register_run(entry)
    if background:
        entry.task = state.spawn(_drive_background(state, entry, spec), name=f"run:{entry.run_id}")
        return RunExecuteResponse(run_id=entry.run_id, session_id=entry.run_id, status="PENDING")
    try:
        outcome = await drive_run(state, entry, spec)
    except WorkflowRuntimeError as exc:
        raise HTTPException(status_code=422, detail=sanitize_error(str(exc))) from None
    except Exception:
        raise HTTPException(
            status_code=500, detail=f"run {entry.run_id} failed; see GET /api/runs/{entry.run_id}"
        ) from None
    return RunExecuteResponse(
        run_id=entry.run_id, session_id=outcome.session_id, status=outcome.status, outcome=outcome
    )


def _public_pending(pending: dict[str, Any] | None) -> dict[str, Any] | None:
    if not pending:
        return None
    return {
        "approval_id": pending.get("approval_id"),
        "node_id": pending.get("node_id"),
        "tool_name": pending.get("tool_name"),
        "tool_hash": pending.get("tool_hash"),
        "args": pending.get("args"),
        "args_hash": pending.get("args_hash"),
        "reversibility": "IRREVERSIBLE_WRITE",
    }


@router.get("/api/runs/{run_id}", response_model=RunStateResponse, summary="Persisted run state")
async def runs_get(run_id: str, state: Annotated[AppState, Depends(get_state)]) -> RunStateResponse:
    row = await state.storage.get_execution_run(run_id)
    entry = state.runs.get(run_id)
    if row is None:
        if entry is None:
            raise HTTPException(status_code=404, detail=f"unknown run {run_id!r}")
        return RunStateResponse(
            run_id=run_id,
            workflow_id=entry.workflow_id,
            scenario_id=entry.scenario_id,
            mode=entry.mode,
            status=entry.status,
            task_ledger=TaskLedger(),
            progress_ledger=ProgressLedger(),
            artifacts={},
            total_tokens=0,
            total_cost_usd=0.0,
            latency_ms=0.0,
            mast_flags=[],
            policy_blocks=[],
        )
    evidence = await state.storage.list_evidence(run_id)
    blocks: list[PolicyVerdict] = list(
        dict.fromkeys(e.policy_verdict for e in evidence if e.policy_verdict not in (None, "ALLOW"))  # type: ignore[misc]
    )
    return RunStateResponse(
        run_id=row["run_id"],
        workflow_id=row["workflow_id"],
        scenario_id=row["scenario_id"],
        mode=row["mode"],
        status=row["status"],
        task_ledger=row["task_ledger"],
        progress_ledger=row["progress_ledger"],
        artifacts=row["artifacts"],
        total_tokens=row["total_tokens"],
        total_cost_usd=row["total_cost_usd"],
        latency_ms=row["latency_ms"],
        mast_flags=row["mast_flags"],
        policy_blocks=blocks,
        pending_approval=_public_pending(row["pending_approval"]),
        evidence_count=len(evidence),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


@router.post(
    "/api/runs/{run_id}/approve",
    response_model=RunOutcome,
    summary="Approve or deny the exact pending IRREVERSIBLE_WRITE of a paused run",
)
async def runs_approve(
    run_id: str, body: ApprovalRequest, state: Annotated[AppState, Depends(get_state)]
) -> RunOutcome:
    entry = state.runs.get(run_id)
    if entry is None or entry.run is None:
        row = await state.storage.get_execution_run(run_id)
        if row is None:
            raise HTTPException(status_code=404, detail=f"unknown run {run_id!r}")
        if row["status"] == "AWAITING_APPROVAL":
            raise HTTPException(
                status_code=409,
                detail="run context is no longer in memory (server restarted); refusing to resume",
            )
        raise HTTPException(status_code=409, detail="run has no pending approval")
    async with entry.lock:
        try:
            outcome = await entry.run.executor.resume_after_approval(
                run_id, approved=body.approved, reason=body.reason or "", reviewer=body.reviewer
            )
        except ApprovalError as exc:
            raise HTTPException(status_code=409, detail=sanitize_error(str(exc))) from None
        await _settle(state, entry, outcome)
    return outcome


@router.get(
    "/api/runs/{run_id}/evidence",
    response_model=EvidenceChainResponse,
    summary="SHA-256 hash-chained evidence tape with full chain verification",
)
async def runs_evidence(
    run_id: str, state: Annotated[AppState, Depends(get_state)]
) -> EvidenceChainResponse:
    tape = EvidenceTape(state.storage)
    entries = await tape.entries(run_id)
    if not entries and await state.storage.get_execution_run(run_id) is None:
        raise HTTPException(status_code=404, detail=f"unknown run {run_id!r}")
    entry = state.runs.get(run_id)
    anchor: dict[str, Any] = {}
    if (
        entry is not None
        and entry.outcome is not None
        and entry.status == entry.outcome.status
        and entry.status in ("COMPLETED", "FAILED", "BLOCKED", "AWAITING_APPROVAL")
        and not entry.lock.locked()
    ):
        # An in-memory anchor from the executor also detects tail truncation.
        anchor = {
            "expected_head_hash": entry.outcome.evidence_head_hash,
            "expected_count": entry.outcome.evidence_count,
        }
    valid, _ = await tape.verify_chain(run_id, **anchor)
    return EvidenceChainResponse(
        run_id=run_id, chain_valid=valid, entry_count=len(entries), entries=entries
    )
