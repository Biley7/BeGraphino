"""A2A discovery (``/.well-known/agent.json``) and JSON-RPC 2.0 ``tasks/send`` endpoint.

``tasks/send`` executes the currently deployed workflow through the governed runtime on an
isolated clone of the live sandbox. Task state reflects the real ``RunOutcome``:

``COMPLETED -> completed``, ``AWAITING_APPROVAL -> input-required``, ``FAILED``/``BLOCKED`` ->
``failed``. Results carry typed artifacts (one A2A ``data`` part per published artifact) and an
evidence digest (chain head hash, entry count and the result of a full chain verification).
"""

from __future__ import annotations

import logging
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from ..compiler.transpiler import TranspileError, build_agent_card
from ..core.contracts import A2ATaskRequest, A2ATaskResponse, AgentCard
from ..core.storage import canonical_json
from ..runtime.evidence_tape import EvidenceTape
from ..runtime.executor import RunOutcome, WorkflowRuntimeError
from ..runtime.mcp_firewall import PoisoningScanner
from ..workloads.scenarios import SCENARIO_IDS
from .deps import AppState, RunEntry, get_state, sanitize_error
from .routes_runtime import drive_run, prepare_run

__all__ = ["A2A_PATH", "a2a_validation_handler", "router"]

logger = logging.getLogger(__name__)
router = APIRouter(tags=["a2a"])
A2A_PATH = "/a2a/tasks/send"
_SCANNER = PoisoningScanner()
_MAX_INPUT_CHARS = 8_000
_STATE = {
    "COMPLETED": "completed",
    "AWAITING_APPROVAL": "input-required",
    "FAILED": "failed",
    "BLOCKED": "failed",
}


def _error(request_id: str | int, code: int, message: str) -> A2ATaskResponse:
    return A2ATaskResponse(id=request_id, error={"code": code, "message": message})


def _request_id(raw: Any) -> str | int:
    if isinstance(raw, dict):
        value = raw.get("id")
        if isinstance(value, (str, int)) and not isinstance(value, bool):
            return value
    return "unknown"


async def a2a_validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """JSON-RPC errors instead of HTTP 422 for ``/a2a/tasks/send`` (others keep FastAPI's)."""
    errors = exc.errors()
    parse_error = any(e.get("type") == "json_invalid" for e in errors)
    body = getattr(exc, "body", None)
    response = _error(
        _request_id(body),
        -32700 if parse_error else -32600,
        "parse error" if parse_error else "invalid JSON-RPC 2.0 request",
    )
    return JSONResponse(response.model_dump(mode="json"), status_code=200)


@router.get(
    "/.well-known/agent.json",
    response_model=AgentCard,
    summary="A2A AgentCard of the deployed workflow",
)
async def agent_card(request: Request, state: Annotated[AppState, Depends(get_state)]) -> AgentCard:
    try:
        return build_agent_card(state.deployed, base_url=str(request.base_url).rstrip("/"))
    except TranspileError as exc:  # pragma: no cover - deployments are validated
        logger.error("deployed workflow cannot be advertised: %s", exc)
        raise


def _artifacts(outcome: RunOutcome) -> list[dict[str, Any]]:
    return [
        {"name": name, "parts": [{"type": "data", "data": data}], "metadata": {"type": name}}
        for name, data in sorted(outcome.artifacts.items())
    ]


@router.post(
    A2A_PATH,
    response_model=A2ATaskResponse,
    summary="A2A JSON-RPC 2.0 tasks/send: run the deployed workflow on one scenario",
)
async def tasks_send(
    body: A2ATaskRequest, state: Annotated[AppState, Depends(get_state)]
) -> A2ATaskResponse:
    if body.method != "tasks/send":
        return _error(body.id, -32601, f"method {body.method!r} not found")
    params = body.params
    scenario_id = params.get("scenario_id")
    if scenario_id not in SCENARIO_IDS:
        return _error(body.id, -32602, f"params.scenario_id must be one of {list(SCENARIO_IDS)}")
    task_id = params.get("id", f"task-{uuid.uuid4().hex}")
    if not isinstance(task_id, str) or not task_id or len(task_id) > 128:
        return _error(body.id, -32602, "params.id must be a non-empty string (<= 128 chars)")
    client_context = params.get("task_context", {})
    if not isinstance(client_context, dict):
        return _error(body.id, -32602, "params.task_context must be an object")
    try:
        serialized = canonical_json(client_context)
    except (TypeError, ValueError):
        return _error(body.id, -32602, "params.task_context must be JSON")
    if len(serialized) > _MAX_INPUT_CHARS:
        return _error(body.id, -32602, "params.task_context is too large")
    if _SCANNER.scan_text(serialized):
        return _error(body.id, -32602, "params.task_context contains disallowed content")

    spec = state.deployed
    run = await prepare_run(state, scenario_id, state.llm)
    entry = RunEntry(
        run_id=state.new_run_id(),
        scenario_id=scenario_id,
        workflow_id=spec.workflow_id,
        mode="governed",
        run=run,
    )
    state.register_run(entry)
    try:
        outcome = await drive_run(state, entry, spec)
    except (WorkflowRuntimeError, ValidationError) as exc:
        return _error(body.id, -32000, "workflow execution failed: " + sanitize_error(str(exc)))
    except Exception:
        return _error(body.id, -32000, "workflow execution failed")
    chain_valid, _ = await EvidenceTape(state.storage).verify_chain(
        outcome.run_id,
        expected_head_hash=outcome.evidence_head_hash,
        expected_count=outcome.evidence_count,
    )
    a2a_state = _STATE.get(outcome.status, "failed")
    message = (
        "workflow verified by DeterministicVerifier"
        if outcome.status == "COMPLETED"
        else sanitize_error(outcome.stop_reason or outcome.status)
    )
    result = {
        "id": task_id,
        "sessionId": outcome.session_id,
        "status": {
            "state": a2a_state,
            "message": {"role": "agent", "parts": [{"type": "text", "text": message}]},
        },
        "artifacts": _artifacts(outcome),
        "metadata": {
            "run_id": outcome.run_id,
            "workflow_id": outcome.workflow_id,
            "run_status": outcome.status,
            "verification": outcome.verification,
            "mast_flags": list(outcome.mast_flags),
            "policy_blocks": list(outcome.policy_blocks),
            "pending_approval": outcome.pending_approval,
            "evidence": {
                "head_hash": outcome.evidence_head_hash,
                "entry_count": outcome.evidence_count,
                "chain_valid": chain_valid,
                "algorithm": "sha256-hash-chain",
            },
        },
    }
    return A2ATaskResponse(id=body.id, result=result)
