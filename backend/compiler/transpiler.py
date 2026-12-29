"""Deterministic Workflow IR -> standalone Python/FastAPI source + A2A AgentCard + MCP manifest.

The transpiler never repairs a graph: input is re-validated through the strict contract and
:func:`validate_workflow_invariants`; anything invalid or unsafe raises :class:`TranspileError`.

Output notes
------------
* ``ExportBundleResponse`` (docs/02) has no manifest field, so the canonical MCP manifest is
  embedded in the generated source as ``MCP_MANIFEST_JSON`` and is also available from
  :func:`build_mcp_manifest_json`.
* The manifest carries a SHA-256 **integrity digest**. Thread 2 has no key-based signing, so the
  manifest is marked ``"signed": false``; no key, signature or signing identity is produced.
* The generated app does not embed a runtime. ``/run`` and ``/a2a/tasks/send`` answer
  "not configured" until a runner is bound with ``configure_runner(...)``
  (``governed_executor_runner`` adapts BeGraphino's ``GovernedExecutor``).
"""

from __future__ import annotations

import ast
import copy
import hashlib
import json
import pprint
import re
from typing import Any
from urllib.parse import urlsplit

from pydantic import ValidationError

from ..core.contracts import AgentCard, AgentSkill, ExportBundleResponse, WorkflowSpec
from ..core.storage import canonical_json
from ..runtime.mcp_firewall import PoisoningScanner, split_full_name
from .templates import WorkflowInvariantError, validate_workflow_invariants

__all__ = [
    "MANIFEST_FORMAT",
    "TranspileError",
    "build_agent_card",
    "build_mcp_manifest",
    "build_mcp_manifest_json",
    "generate_python_source",
    "transpile_workflow",
]

MANIFEST_FORMAT = "begraphino.mcp-manifest/v1"
_SCANNER = PoisoningScanner()
_MARKER_RE = re.compile(r"__[A-Z][A-Z0-9_]*__")


class TranspileError(ValueError):
    """The workflow (or an export option) cannot be transpiled safely."""


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _validated(spec: WorkflowSpec) -> WorkflowSpec:
    if not isinstance(spec, WorkflowSpec):
        raise TranspileError(f"expected WorkflowSpec, got {type(spec).__name__}")
    try:
        spec = validate_workflow_invariants(spec)
    except WorkflowInvariantError as exc:
        raise TranspileError(f"invalid workflow: {exc}") from None
    hits = _SCANNER.scan_obj(spec.model_dump(mode="json"))
    if hits:
        raise TranspileError(f"workflow contains unsafe content: {sorted(set(hits))}")
    for node in spec.nodes:
        for tool in node.allowed_tools:
            if split_full_name(tool) is None:
                raise TranspileError(f"node {node.id!r}: tool {tool!r} is not 'namespace.tool'")
    return spec


def _check_base_url(base_url: str) -> str:
    parts = urlsplit(base_url) if isinstance(base_url, str) else None
    if (
        parts is None
        or parts.scheme not in ("http", "https")
        or not parts.hostname
        or parts.username
        or parts.password
        or parts.query
        or parts.fragment
    ):
        raise TranspileError("base_url must be an http(s) URL without credentials/query/fragment")
    return base_url.rstrip("/")


# --------------------------------------------------------------------------- #
# MCP manifest
# --------------------------------------------------------------------------- #
def _workflow_tools(spec: WorkflowSpec) -> dict[str, list[str]]:
    used: dict[str, list[str]] = {}
    for node in spec.nodes:
        for tool in node.allowed_tools:
            used.setdefault(tool, []).append(node.id)
    return {tool: sorted(set(nodes)) for tool, nodes in sorted(used.items())}


def build_mcp_manifest(
    spec: WorkflowSpec, mcp_manifest: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Canonical, integrity-checked manifest for the workflow's tools.

    With ``mcp_manifest`` (``SignedMCPFirewall.export_manifest()``) its ``manifest_digest`` is
    recomputed and must match, and every workflow tool must be present. Without it, entries are
    derived from ``allowed_tools`` and contain names only (descriptors are not invented).
    """
    spec = _validated(spec)
    used = _workflow_tools(spec)
    if mcp_manifest is not None:
        if not isinstance(mcp_manifest, dict) or not isinstance(mcp_manifest.get("tools"), list):
            raise TranspileError("mcp_manifest must be SignedMCPFirewall.export_manifest() output")
        tools = copy.deepcopy(mcp_manifest["tools"])
        try:
            digest = _sha256(canonical_json(tools))
        except (TypeError, ValueError) as exc:
            raise TranspileError(f"mcp_manifest is not canonical JSON: {exc}") from None
        if mcp_manifest.get("manifest_digest") != digest:
            raise TranspileError("mcp_manifest digest does not match its tools")
        if mcp_manifest.get("tool_count") != len(tools):
            raise TranspileError("mcp_manifest tool_count does not match its tools")
        names = {t.get("full_name") for t in tools if isinstance(t, dict)}
        missing = sorted(set(used) - names)
        if missing:
            raise TranspileError(f"workflow tools missing from mcp_manifest: {missing}")
        source = "SignedMCPFirewall.export_manifest"
        descriptors_verified = True
    else:
        tools = []
        for full_name in used:
            namespace, name = split_full_name(full_name)  # type: ignore[misc]
            tools.append({"full_name": full_name, "namespace": namespace, "name": name})
        digest = _sha256(canonical_json(tools))
        source = "workflow.allowed_tools"
        descriptors_verified = False
    return {
        "format": MANIFEST_FORMAT,
        "source": source,
        "tool_count": len(tools),
        "tools": tools,
        "workflow_tool_usage": used,
        "descriptors_verified": descriptors_verified,
        "integrity": {
            "algorithm": "sha256",
            "scope": "canonical_json(tools)",
            "manifest_digest": digest,
            "signed": False,
            "note": (
                "SHA-256 integrity digest of the canonical tool manifest; this is not a "
                "cryptographic signature. The governed runtime re-checks each tool's "
                "manifest_sha256 on every invocation (fail-closed)."
            ),
        },
    }


def build_mcp_manifest_json(spec: WorkflowSpec, mcp_manifest: dict[str, Any] | None = None) -> str:
    return canonical_json(build_mcp_manifest(spec, mcp_manifest))


# --------------------------------------------------------------------------- #
# A2A AgentCard
# --------------------------------------------------------------------------- #
def build_agent_card(spec: WorkflowSpec, *, base_url: str = "http://localhost:8000") -> AgentCard:
    """A2A card derived from the graph. Capabilities match the generated app exactly."""
    spec = _validated(spec)
    url = _check_base_url(base_url)
    entry = next(n for n in spec.nodes if n.id == spec.entry_node_id)
    skills = [
        AgentSkill(
            id=f"workflow.{spec.workflow_id}",
            name=f"Run {spec.name}",
            description=(
                f"Execute the governed workflow ({len(spec.nodes)} nodes, entry "
                f"{entry.id!r}) for one scenario via POST /a2a/tasks/send "
                "(params: scenario_id, task_context)."
            ),
        )
    ]
    for node in sorted(spec.nodes, key=lambda n: n.id):
        tools = ", ".join(node.allowed_tools) if node.allowed_tools else "none"
        skills.append(
            AgentSkill(
                id=f"node.{node.id}",
                name=f"{node.operator} ({node.id})",
                description=(
                    f"Internal {node.operator} step on the {node.model_tier} tier; publishes "
                    f"{node.published_artifact}; tools: {tools}. Runs only inside the workflow."
                ),
            )
        )
    try:
        return AgentCard.model_validate(
            {
                "name": spec.name,
                "description": spec.description,
                "version": spec.version,
                "url": url,
                "capabilities": {
                    "streaming": False,
                    "pushNotifications": False,
                    "stateTransitionHistory": False,
                },
                "skills": [s.model_dump() for s in skills],
                "authentication": {"schemes": []},
            }
        )
    except ValidationError as exc:  # pragma: no cover - inputs are contract-validated
        raise TranspileError(f"AgentCard validation failed: {exc}") from None


# --------------------------------------------------------------------------- #
# Python source
# --------------------------------------------------------------------------- #
def _literal(value: Any) -> str:
    """Python literal for generated code; multi-line values are wrapped in parentheses."""
    text = pprint.pformat(value, width=92, sort_dicts=True)
    if "\n" not in text and len(text) <= 60:
        return text
    body = "\n".join("    " + line for line in text.splitlines())
    return "(\n" + body + "\n)"


_TEMPLATE = '''\
"""Standalone FastAPI + A2A service for a BeGraphino-compiled workflow (generated code).

Generated deterministically by backend/compiler/transpiler.py from a validated WorkflowSpec.
Do not edit by hand: re-export from the compiler instead.

Integration point: this module does not embed a workflow runtime. Bind one with
``configure_runner(runner)``; ``governed_executor_runner(executor)`` adapts BeGraphino's
``backend.runtime.executor.GovernedExecutor``. Until a runner is bound, ``/run`` answers HTTP 503
and ``/a2a/tasks/send`` answers a JSON-RPC error. No credentials are embedded here.
"""

import hashlib
import json
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

# --------------------------------------------------------------------------- #
# Compiled workflow (Typed Workflow IR)
# --------------------------------------------------------------------------- #
WORKFLOW_SPEC: dict[str, Any] = __WORKFLOW_SPEC__
WORKFLOW_SHA256 = __WORKFLOW_SHA256__
ENTRY_NODE_ID = __ENTRY_NODE_ID__

# node id -> node definition
NODES: dict[str, dict[str, Any]] = __NODES__

# (source, target, condition) in declaration order
EDGES: list[tuple[str, str, str]] = __EDGES__

# --------------------------------------------------------------------------- #
# Governance
# --------------------------------------------------------------------------- #
GOVERNANCE: dict[str, Any] = __GOVERNANCE__
ENABLE_DUAL_LEDGER = __ENABLE_DUAL_LEDGER__
STALL_RESET_THRESHOLD = __STALL_RESET_THRESHOLD__
ENABLE_MAST_INTERCEPTOR = __ENABLE_MAST_INTERCEPTOR__
MAX_STEPS = __MAX_STEPS__
# The MCP firewall is fail-closed: the governed runtime ignores enable_mcp_firewall=False.
MCP_FIREWALL_FAIL_CLOSED = True

# Canonical MCP manifest (SHA-256 integrity digest; not a cryptographic signature).
MCP_MANIFEST: dict[str, Any] = __MCP_MANIFEST__

# A2A discovery document served at /.well-known/agent.json
AGENT_CARD: dict[str, Any] = __AGENT_CARD__


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )


if hashlib.sha256(_canonical_json(WORKFLOW_SPEC).encode("utf-8")).hexdigest() != WORKFLOW_SHA256:
    raise RuntimeError("embedded WORKFLOW_SPEC does not match WORKFLOW_SHA256")

MCP_MANIFEST_JSON = _canonical_json(MCP_MANIFEST)


def route(source: str, outcome: str) -> str | None:
    """Next node for an outcome ('pass'/'fail'/'block'), mirroring the governed runtime.

    Outcome-specific edges win over 'always'; a blocked step never follows 'always'.
    """
    specific = {"pass": "on_pass", "fail": "on_fail", "block": "on_block"}.get(outcome)
    outgoing = [(target, condition) for src, target, condition in EDGES if src == source]
    for target, condition in outgoing:
        if condition == specific:
            return target
    if outcome != "block":
        for target, condition in outgoing:
            if condition == "always":
                return target
    return None


# --------------------------------------------------------------------------- #
# Runtime binding
# --------------------------------------------------------------------------- #
WorkflowRunner = Callable[[dict[str, Any], str, dict[str, Any]], Awaitable[dict[str, Any]]]
_runner: WorkflowRunner | None = None


def configure_runner(runner: WorkflowRunner | None) -> None:
    """Bind (or unbind with None) the coroutine that executes WORKFLOW_SPEC."""
    global _runner
    _runner = runner


def governed_executor_runner(executor: Any) -> WorkflowRunner:
    """Adapt a BeGraphino GovernedExecutor (requires the BeGraphino backend package)."""

    async def run(spec: dict[str, Any], scenario_id: str, task_context: dict[str, Any]) -> dict:
        from backend.core.contracts import WorkflowSpec

        outcome = await executor.execute(
            WorkflowSpec.model_validate(spec), scenario_id=scenario_id, task_context=task_context
        )
        return outcome.model_dump(mode="json")

    return run


async def execute_workflow(scenario_id: str, task_context: dict[str, Any]) -> dict[str, Any]:
    if _runner is None:
        raise LookupError("no workflow runner configured; call configure_runner(...)")
    return await _runner(json.loads(_canonical_json(WORKFLOW_SPEC)), scenario_id, task_context)


# --------------------------------------------------------------------------- #
# HTTP / A2A surface
# --------------------------------------------------------------------------- #
class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    task_context: dict[str, Any] = Field(default_factory=dict)


class A2ATaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    jsonrpc: str = "2.0"
    id: str | int
    method: str = "tasks/send"
    params: dict[str, Any] = Field(default_factory=dict)


app = FastAPI(title=__APP_TITLE__, version=__APP_VERSION__)


@app.get("/.well-known/agent.json")
async def agent_card() -> dict[str, Any]:
    return json.loads(_canonical_json(AGENT_CARD))


@app.post("/run")
async def run(request: RunRequest) -> dict[str, Any]:
    try:
        return await execute_workflow(request.scenario_id, request.task_context)
    except LookupError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None


@app.post("/a2a/tasks/send")
async def a2a_tasks_send(request: A2ATaskRequest) -> dict[str, Any]:
    if request.jsonrpc != "2.0" or request.method != "tasks/send":
        error = {"code": -32601, "message": "method not found"}
        return {"jsonrpc": "2.0", "id": request.id, "result": None, "error": error}
    scenario_id = request.params.get("scenario_id")
    task_context = request.params.get("task_context", {})
    if not isinstance(scenario_id, str) or not isinstance(task_context, dict):
        error = {"code": -32602, "message": "params need scenario_id (str), task_context (obj)"}
        return {"jsonrpc": "2.0", "id": request.id, "result": None, "error": error}
    try:
        result = await execute_workflow(scenario_id, task_context)
    except LookupError as exc:
        error = {"code": -32000, "message": str(exc)}
        return {"jsonrpc": "2.0", "id": request.id, "result": None, "error": error}
    return {"jsonrpc": "2.0", "id": request.id, "result": result, "error": None}


def main() -> None:
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
'''


def generate_python_source(spec: WorkflowSpec, agent_card: AgentCard, manifest_json: str) -> str:
    """Render the standalone module; raises :class:`TranspileError` unless it parses."""
    data = spec.model_dump(mode="json")
    gov = spec.governance
    replacements = {
        "__WORKFLOW_SPEC__": _literal(data),
        "__WORKFLOW_SHA256__": repr(_sha256(canonical_json(data))),
        "__ENTRY_NODE_ID__": repr(spec.entry_node_id),
        "__NODES__": _literal({n["id"]: n for n in data["nodes"]}),
        "__EDGES__": _literal([(e["source"], e["target"], e["condition"]) for e in data["edges"]]),
        "__GOVERNANCE__": _literal(data["governance"]),
        "__ENABLE_DUAL_LEDGER__": repr(gov.enable_dual_ledger),
        "__STALL_RESET_THRESHOLD__": repr(gov.stall_reset_threshold),
        "__ENABLE_MAST_INTERCEPTOR__": repr(gov.enable_mast_interceptor),
        "__MAX_STEPS__": repr(gov.max_steps),
        "__MCP_MANIFEST__": _literal(json.loads(manifest_json)),
        "__AGENT_CARD__": _literal(agent_card.model_dump(mode="json")),
        "__APP_TITLE__": repr(spec.name),
        "__APP_VERSION__": repr(spec.version),
    }
    # Single pass: substituted content is never rescanned for markers.
    source = _MARKER_RE.sub(lambda m: replacements[m.group(0)], _TEMPLATE)
    try:
        ast.parse(source)
    except SyntaxError as exc:
        line = source.splitlines()[exc.lineno - 1] if exc.lineno else ""
        raise TranspileError(
            f"generated source does not parse (line {exc.lineno}: {exc.msg}): {line[:120]!r}"
        ) from None
    return source


def transpile_workflow(
    spec: WorkflowSpec,
    *,
    base_url: str = "http://localhost:8000",
    mcp_manifest: dict | None = None,
    session_id: str = "standalone",
    node_id: str | None = None,
) -> ExportBundleResponse:
    """Transpile a validated workflow into an :class:`ExportBundleResponse`.

    ``session_id`` / ``node_id`` identify the compile session and MCTS node being exported
    (``node_id`` defaults to the workflow id for standalone exports). Identical input always
    yields identical output.
    """
    spec = _validated(spec)
    card = build_agent_card(spec, base_url=base_url)
    manifest_json = build_mcp_manifest_json(spec, mcp_manifest)
    source = generate_python_source(spec, card, manifest_json)
    return ExportBundleResponse(
        session_id=session_id,
        node_id=node_id or spec.workflow_id,
        workflow_spec=spec,
        python_source=source,
        agent_card=card,
    )
