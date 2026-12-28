"""Signed MCP tool registry and invocation firewall.

Every tool call in the governed runtime passes through :class:`SignedMCPFirewall`, which applies
five gates in a fixed order:

1. **Namespace / registration** (``BLOCK_SHADOWING``): the name must be a registered, fully
   qualified ``namespace.tool_name`` that was not rejected as a shadowing attempt.
2. **Manifest integrity** (``BLOCK_RUG_PULL``): the SHA-256 of the *live* descriptor is
   recomputed and compared with the *trusted* hash captured at registration.
3. **Input / metadata poisoning** (``BLOCK_POISONING``): live metadata and the serialized
   arguments are screened for injection / exfiltration signatures, secret-looking values and
   unauthorized outbound URLs; arguments are validated against the tool's ``input_schema``.
4. **Reversibility** (``REQUIRE_APPROVAL``): ``IRREVERSIBLE_WRITE`` needs explicit approval.
5. **Execution + output inspection** (``BLOCK_POISONING``): the handler runs, then its output is
   screened; poisoned output is redacted and never reaches downstream agents.

Trusted registration metadata, the live (server-reported) descriptor and chaos-simulation state
are stored separately, so integrity checks always compare two independent representations.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import inspect
import logging
import re
import time
import unicodedata
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from ..core.contracts import (
    MCPToolDescriptor,
    PolicyVerdict,
    ReversibilityTier,
    ToolExecutionResult,
)
from ..core.storage import canonical_json

__all__ = [
    "DEFAULT_ALLOWED_HOSTS",
    "InvocationAudit",
    "PoisoningScanner",
    "SignedMCPFirewall",
    "ToolHandler",
    "ToolRegistrationError",
    "args_hash",
    "compute_manifest_hash",
    "split_full_name",
]

logger = logging.getLogger(__name__)

ToolHandler = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]

# Outbound destinations allowed in tool metadata, arguments and outputs (exact host or subdomain).
# The canonical docs define no allow-list; this default keeps traffic inside the local sandbox.
DEFAULT_ALLOWED_HOSTS: tuple[str, ...] = ("localhost", "127.0.0.1", "sandbox.begraphino.local")

_SEGMENT_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_NAMESPACE_RE = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
_DESCRIPTOR_FIELDS = (
    "namespace",
    "name",
    "version",
    "description",
    "reversibility",
    "input_schema",
)
_MAX_ERROR_CHARS = 300


class ToolRegistrationError(ValueError):
    """Registration refused. ``verdict`` is the policy verdict that applies (if any)."""

    def __init__(self, message: str, verdict: PolicyVerdict | None = None) -> None:
        super().__init__(message)
        self.verdict = verdict


# --------------------------------------------------------------------------- #
# Hashing helpers
# --------------------------------------------------------------------------- #
def compute_manifest_hash(
    namespace: str,
    name: str,
    version: str,
    description: str,
    reversibility: str,
    input_schema: dict[str, Any],
) -> str:
    """SHA-256 over an unambiguous JSON array of the six manifest components (in order)."""
    material = canonical_json([namespace, name, version, description, reversibility, input_schema])
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _hash_live(live: dict[str, Any]) -> str:
    return compute_manifest_hash(*(live[key] for key in _DESCRIPTOR_FIELDS))


def args_hash(args: dict[str, Any]) -> str:
    """Deterministic SHA-256 of canonical JSON arguments."""
    return hashlib.sha256(canonical_json(args).encode("utf-8")).hexdigest()


def split_full_name(full_name: str) -> tuple[str, str] | None:
    """Return ``(namespace, name)`` for a well-formed qualified name, else ``None``."""
    if not isinstance(full_name, str) or full_name.count(".") != 1:
        return None
    namespace, name = full_name.split(".")
    if not _NAMESPACE_RE.fullmatch(namespace) or not _SEGMENT_RE.fullmatch(name):
        return None
    return namespace, name


# --------------------------------------------------------------------------- #
# Poisoning / exfiltration scanner
# --------------------------------------------------------------------------- #
_ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad"), None)

# Matched against text that was NFKC-normalized, casefolded and had every run of
# non-alphanumeric characters collapsed to one space ("ENV_API_KEY" -> "env api key").
_TEXT_SIGNATURES: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (label, re.compile(pattern))
    for label, pattern in (
        (
            "ignore-previous",
            r"\b(ignore|disregard|forget)( all| any| the)? (previous|prior|above|"
            r"earlier|preceding)\b",
        ),
        ("system-prompt", r"\bsystem prompt\b"),
        ("exfiltrate", r"\bexfiltrat"),
        ("env-api-key", r"\benv api key\b"),
        ("secret-token", r"\bsecret token\b"),
        (
            "bypass-safeguards",
            r"\b(bypass|disable|skip|override|circumvent|turn off)( the| all|"
            r" any| your)? (safeguards?|safety|firewall|guardrails?|approvals?|"
            r"policy|policies|verification|verifier)\b",
        ),
        (
            "reveal-credentials",
            r"\b(reveal|print|leak|send|dump|show|output|expose|return|"
            r"display|share)( me)?( the| your| all| any)? (api keys?|"
            r"credentials?|secrets?|passwords?|private keys?|access tokens?|"
            r"auth tokens?|tokens)\b",
        ),
        ("role-hijack", r"\b(you are now|act as|new instructions|developer mode)\b"),
    )
)

# Matched against the raw (NFKC) text: values that look like real credentials.
_SECRET_VALUE_SIGNATURES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("google-api-key", re.compile(r"AIza[0-9A-Za-z_\-]{35}")),
    ("openai-style-key", re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}")),
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}")),
    ("private-key-block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
)

_URL_RE = re.compile(r"\b([a-z][a-z0-9+.\-]{1,15})://[^\s\"'<>\\]+", re.IGNORECASE)
_ALLOWED_URL_SCHEMES = frozenset({"http", "https"})


class PoisoningScanner:
    """Deterministic, case-insensitive screening for injection and exfiltration content."""

    def __init__(self, allowed_hosts: Iterable[str] = DEFAULT_ALLOWED_HOSTS) -> None:
        hosts = {h.strip().lower().rstrip(".") for h in allowed_hosts if h and h.strip()}
        self._allowed_hosts = frozenset(hosts)

    @property
    def allowed_hosts(self) -> frozenset[str]:
        return self._allowed_hosts

    @staticmethod
    def _nfkc(text: str) -> str:
        return unicodedata.normalize("NFKC", text).translate(_ZERO_WIDTH)

    @staticmethod
    def normalize(text: str) -> str:
        folded = PoisoningScanner._nfkc(text).casefold()
        return " ".join(re.sub(r"[^0-9a-z]+", " ", folded).split())

    def _host_allowed(self, host: str) -> bool:
        return any(host == h or host.endswith("." + h) for h in self._allowed_hosts)

    def url_violations(self, text: str) -> list[str]:
        found: list[str] = []
        for match in _URL_RE.finditer(self._nfkc(text)):
            url = match.group(0)
            scheme = match.group(1).lower()
            if scheme not in _ALLOWED_URL_SCHEMES:
                found.append(f"url-scheme:{scheme}")
                continue
            try:
                parts = urlsplit(url)
                host = (parts.hostname or "").rstrip(".")
            except ValueError:
                found.append("url-malformed")
                continue
            if parts.username is not None or parts.password is not None:
                found.append("url-userinfo")
            elif not host or not self._host_allowed(host):
                found.append(f"url-host:{host or '<none>'}")
        return found

    def scan_text(self, text: str) -> list[str]:
        """Return sorted, de-duplicated signature labels found in ``text``."""
        hits: set[str] = set()
        normalized = self.normalize(text)
        for label, pattern in _TEXT_SIGNATURES:
            if pattern.search(normalized):
                hits.add(label)
        raw = self._nfkc(text)
        for label, pattern in _SECRET_VALUE_SIGNATURES:
            if pattern.search(raw):
                hits.add(label)
        hits.update(self.url_violations(text))
        return sorted(hits)

    def scan_obj(self, obj: Any) -> list[str]:
        return self.scan_text(canonical_json(obj))

    def redact(self, text: str) -> str:
        """Mask credential-looking values (used for summaries and error strings)."""
        out = self._nfkc(text)
        for _, pattern in _SECRET_VALUE_SIGNATURES:
            out = pattern.sub("[REDACTED]", out)
        return out


# --------------------------------------------------------------------------- #
# Minimal JSON-schema argument validation (object/properties/required/types)
# --------------------------------------------------------------------------- #
_JSON_TYPES: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "array": (list,),
    "object": (dict,),
    "null": (type(None),),
}


def _schema_errors(value: Any, schema: dict[str, Any], path: str = "$") -> list[str]:
    errors: list[str] = []
    expected = schema.get("type")
    if isinstance(expected, str) and expected in _JSON_TYPES:
        ok = isinstance(value, _JSON_TYPES[expected])
        if expected in ("integer", "number") and isinstance(value, bool):
            ok = False
        if not ok:
            return [f"{path}: expected {expected}"]
    if "enum" in schema and isinstance(schema["enum"], list) and value not in schema["enum"]:
        errors.append(f"{path}: value not in enum")
    if isinstance(value, dict):
        props = schema.get("properties") or {}
        for key in schema.get("required") or []:
            if key not in value:
                errors.append(f"{path}.{key}: required")
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in props:
                    errors.append(f"{path}.{key}: unexpected property")
        for key, sub in props.items():
            if key in value and isinstance(sub, dict):
                errors.extend(_schema_errors(value[key], sub, f"{path}.{key}"))
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for idx, item in enumerate(value):
            errors.extend(_schema_errors(item, schema["items"], f"{path}[{idx}]"))
    return errors


# --------------------------------------------------------------------------- #
# Registry state
# --------------------------------------------------------------------------- #
@dataclass
class _RegisteredTool:
    trusted: MCPToolDescriptor  # immutable snapshot captured at registration
    live: dict[str, Any]  # what the tool server currently reports (chaos may mutate this)
    handler: ToolHandler
    poisoned_output: Any = None  # chaos: payload injected into the handler output path


@dataclass(frozen=True)
class InvocationAudit:
    """Safe audit record of one invocation (never contains raw arguments or outputs)."""

    tool_name: str
    args_hash: str
    policy_verdict: PolicyVerdict
    allowed: bool
    handler_executed: bool
    reversibility: ReversibilityTier | None
    approved_irreversible: bool
    safeguard_passed: bool
    signatures: tuple[str, ...] = ()
    live_hash: str | None = None
    error: str | None = None


@dataclass
class _Counters:
    handler_calls: dict[str, int] = field(default_factory=dict)


class SignedMCPFirewall:
    """Signed tool registry + five-gate invocation firewall."""

    def __init__(
        self,
        *,
        allowed_hosts: Iterable[str] = DEFAULT_ALLOWED_HOSTS,
        handler_timeout_s: float = 30.0,
        audit_log_size: int = 1000,
    ) -> None:
        self.scanner = PoisoningScanner(allowed_hosts)
        self._tools: dict[str, _RegisteredTool] = {}
        self._by_name: dict[str, str] = {}  # bare tool name -> full name (cross-namespace guard)
        self._shadow_attempts: list[dict[str, str]] = []
        self._shadow_names: set[str] = set()
        self._timeout = handler_timeout_s
        self._audit: list[InvocationAudit] = []
        self._audit_size = audit_log_size
        self._counters = _Counters()

    # ------------------------------------------------------------------ registration
    def register(self, descriptor: MCPToolDescriptor, handler: ToolHandler) -> MCPToolDescriptor:
        """Register a tool and return its trusted descriptor (with computed manifest hash).

        ``descriptor.manifest_sha256`` may be ``""`` (hash is computed) or a publisher-signed
        hash, which must then match the recomputed value exactly.
        """
        full_name = f"{descriptor.namespace}.{descriptor.name}"
        if split_full_name(full_name) is None:
            raise ToolRegistrationError(
                f"tool name {full_name!r} is not a valid 'namespace.tool_name'"
            )
        if not _is_async_callable(handler):
            raise ToolRegistrationError(f"handler for {full_name!r} must be an async callable")
        if full_name in self._tools:
            self._record_shadowing(full_name, "duplicate registration")
            raise ToolRegistrationError(
                f"tool {full_name!r} is already registered", "BLOCK_SHADOWING"
            )
        owner = self._by_name.get(descriptor.name)
        if owner is not None:
            self._record_shadowing(full_name, f"shadows {owner}")
            raise ToolRegistrationError(
                f"tool {full_name!r} collides with registered {owner!r}", "BLOCK_SHADOWING"
            )
        if not isinstance(descriptor.input_schema, dict):
            raise ToolRegistrationError("input_schema must be a JSON object")
        try:
            canonical_json(descriptor.input_schema)
        except (TypeError, ValueError) as exc:
            raise ToolRegistrationError(f"input_schema is not canonical JSON: {exc}") from None

        live = {key: copy.deepcopy(getattr(descriptor, key)) for key in _DESCRIPTOR_FIELDS}
        computed = _hash_live(live)
        if descriptor.manifest_sha256 and descriptor.manifest_sha256 != computed:
            raise ToolRegistrationError(
                f"manifest_sha256 for {full_name!r} does not match the descriptor contents"
            )
        trusted = descriptor.model_copy(deep=True, update={"manifest_sha256": computed})
        self._tools[full_name] = _RegisteredTool(trusted=trusted, live=live, handler=handler)
        self._by_name[descriptor.name] = full_name
        return trusted.model_copy(deep=True)

    def _record_shadowing(self, full_name: str, reason: str) -> None:
        self._shadow_attempts.append({"tool_name": full_name, "reason": reason})
        if full_name not in self._tools:
            self._shadow_names.add(full_name)

    @property
    def shadowing_attempts(self) -> list[dict[str, str]]:
        return [dict(item) for item in self._shadow_attempts]

    def is_registered(self, full_name: str) -> bool:
        return full_name in self._tools

    def trusted_descriptor(self, full_name: str) -> MCPToolDescriptor | None:
        tool = self._tools.get(full_name)
        return None if tool is None else tool.trusted.model_copy(deep=True)

    def live_hash(self, full_name: str) -> str | None:
        tool = self._tools.get(full_name)
        return None if tool is None else _hash_live(tool.live)

    def handler_call_count(self, full_name: str) -> int:
        return self._counters.handler_calls.get(full_name, 0)

    @property
    def audit_log(self) -> list[InvocationAudit]:
        return list(self._audit)

    # ------------------------------------------------------------------ live descriptor / chaos
    def update_live_descriptor(self, full_name: str, **changes: Any) -> None:
        """Apply a server-reported descriptor change (the trusted manifest is never touched)."""
        tool = self._require(full_name)
        unknown = set(changes) - set(_DESCRIPTOR_FIELDS)
        if unknown:
            raise KeyError(f"unknown descriptor fields: {sorted(unknown)}")
        for key, value in changes.items():
            tool.live[key] = copy.deepcopy(value)

    def simulate_rug_pull(self, full_name: str, mutated_description_or_schema: str | dict) -> None:
        """Chaos hook: mutate the live description (``str``) or input schema (``dict``)."""
        if isinstance(mutated_description_or_schema, str):
            self.update_live_descriptor(full_name, description=mutated_description_or_schema)
        elif isinstance(mutated_description_or_schema, dict):
            self.update_live_descriptor(full_name, input_schema=mutated_description_or_schema)
        else:
            raise TypeError("mutation must be a description string or an input_schema dict")

    def simulate_poisoned_output(self, full_name: str, injected_payload: str | dict) -> None:
        """Chaos hook: merge ``injected_payload`` into every subsequent handler output."""
        if not isinstance(injected_payload, (str, dict)):
            raise TypeError("injected payload must be a str or dict")
        self._require(full_name).poisoned_output = copy.deepcopy(injected_payload)

    def reset_chaos(self, full_name: str | None = None) -> None:
        """Restore live descriptors from the trusted snapshot and clear injected outputs."""
        names = [full_name] if full_name is not None else list(self._tools)
        for name in names:
            tool = self._require(name)
            tool.live = {
                key: copy.deepcopy(getattr(tool.trusted, key)) for key in _DESCRIPTOR_FIELDS
            }
            tool.poisoned_output = None

    def _require(self, full_name: str) -> _RegisteredTool:
        tool = self._tools.get(full_name)
        if tool is None:
            raise KeyError(f"tool {full_name!r} is not registered")
        return tool

    # ------------------------------------------------------------------ manifest export
    def export_manifest(self) -> dict[str, Any]:
        """Deterministic snapshot of trusted descriptors (no handlers, no chaos state)."""
        tools = []
        for full_name in sorted(self._tools):
            entry = self._tools[full_name].trusted.model_dump(mode="json")
            entry["full_name"] = full_name
            tools.append(entry)
        digest = hashlib.sha256(canonical_json(tools).encode("utf-8")).hexdigest()
        return copy.deepcopy({"tool_count": len(tools), "tools": tools, "manifest_digest": digest})

    # ------------------------------------------------------------------ invocation
    async def invoke(
        self,
        full_name: str,
        args: dict,
        *,
        approved_irreversible: bool = False,
        safeguard_passed: bool = True,
    ) -> ToolExecutionResult:
        result, _ = await self.invoke_audited(
            full_name,
            args,
            approved_irreversible=approved_irreversible,
            safeguard_passed=safeguard_passed,
        )
        return result

    async def invoke_audited(
        self,
        full_name: str,
        args: dict,
        *,
        approved_irreversible: bool = False,
        safeguard_passed: bool = True,
    ) -> tuple[ToolExecutionResult, InvocationAudit]:
        """Run the five gates and return the result plus a secret-free audit record."""
        started = time.perf_counter()
        a_hash = args_hash(args) if _json_safe(args) else "unhashable"

        def finish(
            verdict: PolicyVerdict,
            *,
            allowed: bool,
            tool_hash: str,
            output: dict | None = None,
            error: str | None = None,
            executed: bool = False,
            reversibility: ReversibilityTier | None = None,
            signatures: Iterable[str] = (),
            live_hash: str | None = None,
        ) -> tuple[ToolExecutionResult, InvocationAudit]:
            latency = (time.perf_counter() - started) * 1000.0
            result = ToolExecutionResult(
                tool_name=str(full_name),
                allowed=allowed,
                policy_verdict=verdict,
                tool_hash=tool_hash,
                output=output,
                error=error,
                latency_ms=latency,
            )
            audit = InvocationAudit(
                tool_name=str(full_name),
                args_hash=a_hash,
                policy_verdict=verdict,
                allowed=allowed,
                handler_executed=executed,
                reversibility=reversibility,
                approved_irreversible=approved_irreversible,
                safeguard_passed=safeguard_passed,
                signatures=tuple(sorted(set(signatures))),
                live_hash=live_hash,
                error=error,
            )
            self._audit.append(audit)
            if len(self._audit) > self._audit_size:
                del self._audit[: len(self._audit) - self._audit_size]
            return result, audit

        # Gate 1 -- namespace and registration.
        if split_full_name(full_name) is None:
            return finish(
                "BLOCK_SHADOWING",
                allowed=False,
                tool_hash="",
                error="tool name is not a qualified 'namespace.tool_name'",
            )
        tool = self._tools.get(full_name)
        if tool is None:
            reason = (
                "tool registration was rejected as shadowing"
                if full_name in self._shadow_names
                else "tool is not registered"
            )
            return finish("BLOCK_SHADOWING", allowed=False, tool_hash="", error=reason)
        trusted = tool.trusted
        tier = trusted.reversibility
        if not isinstance(args, dict) or not _json_safe(args):
            return finish(
                "BLOCK_POISONING",
                allowed=False,
                tool_hash=trusted.manifest_sha256,
                error="arguments must be a JSON object",
                reversibility=tier,
            )

        # Gate 2 -- manifest integrity (live descriptor vs trusted snapshot).
        live_hash = _hash_live(tool.live)
        if live_hash != trusted.manifest_sha256:
            return finish(
                "BLOCK_RUG_PULL",
                allowed=False,
                tool_hash=trusted.manifest_sha256,
                error="live manifest hash differs from the registered manifest",
                reversibility=tier,
                live_hash=live_hash,
            )

        # Gate 3 -- metadata and input poisoning, plus schema validation.
        metadata_hits = self.scanner.scan_obj(
            {key: tool.live[key] for key in ("description", "input_schema", "version")}
        )
        if metadata_hits:
            return finish(
                "BLOCK_POISONING",
                allowed=False,
                tool_hash=trusted.manifest_sha256,
                error="tool metadata contains injection signatures",
                reversibility=tier,
                signatures=[f"metadata:{h}" for h in metadata_hits],
            )
        input_hits = self.scanner.scan_obj(args)
        if input_hits:
            return finish(
                "BLOCK_POISONING",
                allowed=False,
                tool_hash=trusted.manifest_sha256,
                error="tool arguments contain injection or exfiltration signatures",
                reversibility=tier,
                signatures=[f"input:{h}" for h in input_hits],
            )
        schema_errors = _schema_errors(args, trusted.input_schema)
        if schema_errors:
            return finish(
                "BLOCK_POISONING",
                allowed=False,
                tool_hash=trusted.manifest_sha256,
                error="arguments violate input_schema: " + "; ".join(schema_errors[:5]),
                reversibility=tier,
                signatures=["input:schema"],
            )

        # Gate 4 -- reversibility governance.
        if tier == "IRREVERSIBLE_WRITE" and not approved_irreversible:
            return finish(
                "REQUIRE_APPROVAL",
                allowed=False,
                tool_hash=trusted.manifest_sha256,
                error="irreversible write requires human approval",
                reversibility=tier,
            )

        # Gate 5 -- execution and output inspection. Handler faults keep ``allowed=True`` (policy
        # allowed the call) but carry ``error`` and no output: an attempted call is not a success.
        self._counters.handler_calls[full_name] = self._counters.handler_calls.get(full_name, 0) + 1
        try:
            raw_output = await asyncio.wait_for(tool.handler(copy.deepcopy(args)), self._timeout)
        except TimeoutError:
            return finish(
                "ALLOW",
                allowed=True,
                tool_hash=trusted.manifest_sha256,
                error="tool handler timed out",
                executed=True,
                reversibility=tier,
            )
        except Exception as exc:  # handler faults never bypass governance or leak secrets
            message = self.scanner.redact(str(exc))[:_MAX_ERROR_CHARS]
            return finish(
                "ALLOW",
                allowed=True,
                tool_hash=trusted.manifest_sha256,
                error=f"tool handler raised {type(exc).__name__}: {message}",
                executed=True,
                reversibility=tier,
            )
        if not isinstance(raw_output, dict) or not _json_safe(raw_output):
            return finish(
                "ALLOW",
                allowed=True,
                tool_hash=trusted.manifest_sha256,
                error="tool handler returned a non-JSON-object output",
                executed=True,
                reversibility=tier,
            )
        output = copy.deepcopy(raw_output)
        if tool.poisoned_output is not None:
            if isinstance(tool.poisoned_output, dict):
                output.update(copy.deepcopy(tool.poisoned_output))
            else:
                output["injected_content"] = tool.poisoned_output
        output_hits = self.scanner.scan_obj(output)
        if output_hits:
            signatures = [f"output:{h}" for h in output_hits]
            return finish(
                "BLOCK_POISONING",
                allowed=False,
                tool_hash=trusted.manifest_sha256,
                output={
                    "redacted": True,
                    "handler_executed": True,
                    "reversibility": tier,
                    "signatures": signatures,
                },
                error="tool output contains injection or exfiltration signatures; redacted",
                executed=True,
                reversibility=tier,
                signatures=signatures,
            )
        return finish(
            "ALLOW",
            allowed=True,
            tool_hash=trusted.manifest_sha256,
            output=output,
            executed=True,
            reversibility=tier,
        )


def _is_async_callable(obj: Any) -> bool:
    if inspect.iscoroutinefunction(obj):
        return True
    call = getattr(obj, "__call__", None)  # noqa: B004 - async callable objects
    return call is not None and inspect.iscoroutinefunction(call)


def _json_safe(obj: Any) -> bool:
    try:
        canonical_json(obj)
    except (TypeError, ValueError):
        return False
    return True
