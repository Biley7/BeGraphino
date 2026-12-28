"""Thread 1 tests: config, contracts, storage, event bus, rate limiter, LLM client, cache."""

from __future__ import annotations

import asyncio
import json
import random
from datetime import date
from pathlib import Path
from typing import Any, get_args

import aiosqlite
import pytest
from backend.core import contracts as C
from backend.core.config import (
    MODEL_PRICING_USD,
    Settings,
    UnknownModelError,
    calculate_cost_usd,
)
from backend.core.event_bus import EventBus, SubscriptionClosedError
from backend.core.llm_client import (
    BaseLLMClient,
    GeminiLLMClient,
    GeminiTransport,
    LLMExhaustedError,
    LLMPermanentError,
    LLMValidationError,
    ProviderError,
    ProviderResponse,
    RequestRateLimiter,
    build_cascades,
    cache_key,
    classify_error,
)
from backend.core.storage import (
    CANONICAL_TABLES,
    Storage,
    StorageError,
    canonical_json,
)
from pydantic import BaseModel, TypeAdapter, ValidationError

from .conftest import FakeClock, FakeTransport, MockLLMClient

ENV_KEYS = [
    "GEMINI_API_KEY", "TITAN_PRIMARY_MODEL", "TITAN_FALLBACK_MODEL", "TITAN_TERTIARY_MODEL",
    "MIMAS_PRIMARY_MODEL", "MIMAS_FALLBACK_MODEL", "TITAN_RPM", "MIMAS_RPM",
    "SQLITE_DB_PATH", "CORS_ORIGINS", "CACHE_ENABLED",
]  # fmt: skip

TITAN_CHAIN = [
    "gemini-helium",
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
]
MIMAS_CHAIN = ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"]


class Answer(BaseModel):
    verdict: str
    score: int


class Other(BaseModel):
    verdict: str
    score: int


GOOD = json.dumps({"verdict": "ok", "score": 3})


# =========================================================================== #
# A. Configuration
# =========================================================================== #
@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    return monkeypatch


class TestConfig:
    def test_defaults(self, clean_env: pytest.MonkeyPatch) -> None:
        s = Settings(_env_file=None)  # type: ignore[call-arg]
        assert (s.titan_primary_model, s.titan_fallback_model, s.titan_tertiary_model) == (
            "gemini-helium", "gemini-4-hydrogen", "gemini-3.8-flash",
        )  # fmt: skip
        assert (s.mimas_primary_model, s.mimas_fallback_model) == (
            "gemini-3.1-flash-lite", "gemini-3.5-flash-lite",
        )  # fmt: skip
        assert (s.titan_rpm, s.mimas_rpm) == (4, 12)
        assert s.sqlite_db_path == "./begraphino.db"
        assert s.cors_origins == ["http://localhost:5173"]
        assert s.gemini_api_key == ""
        assert s.cache_enabled is True

    def test_env_overrides(self, clean_env: pytest.MonkeyPatch) -> None:
        clean_env.setenv("TITAN_RPM", "7")
        clean_env.setenv("MIMAS_PRIMARY_MODEL", "custom-lite")
        clean_env.setenv("GEMINI_API_KEY", "k")
        s = Settings(_env_file=None)  # type: ignore[call-arg]
        assert s.titan_rpm == 7 and s.mimas_primary_model == "custom-lite"
        assert s.gemini_api_key == "k"

    def test_dotenv_loading_and_unknown_vars_ignored(
        self, clean_env: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        env = tmp_path / ".env"
        env.write_text("MIMAS_RPM=9\nSOME_UNRELATED_VAR=zzz\nSQLITE_DB_PATH=/tmp/x.db\n")
        s = Settings(_env_file=env)  # type: ignore[call-arg]
        assert s.mimas_rpm == 9 and s.sqlite_db_path == "/tmp/x.db"
        assert not hasattr(s, "some_unrelated_var")

    def test_env_beats_dotenv(self, clean_env: pytest.MonkeyPatch, tmp_path: Path) -> None:
        env = tmp_path / ".env"
        env.write_text("TITAN_RPM=2\n")
        clean_env.setenv("TITAN_RPM", "3")
        assert Settings(_env_file=env).titan_rpm == 3  # type: ignore[call-arg]

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("http://localhost:5173", ["http://localhost:5173"]),
            ("http://a.com, http://b.com ,", ["http://a.com", "http://b.com"]),
            ('["http://a.com","http://b.com"]', ["http://a.com", "http://b.com"]),
            ("", []),
        ],
    )
    def test_cors_parsing(
        self, clean_env: pytest.MonkeyPatch, raw: str, expected: list[str]
    ) -> None:
        clean_env.setenv("CORS_ORIGINS", raw)
        assert Settings(_env_file=None).cors_origins == expected  # type: ignore[call-arg]

    def test_cascade_configuration(self, settings: Settings) -> None:
        cascades = build_cascades(settings)
        assert cascades["titan"] == TITAN_CHAIN
        assert cascades["mimas"] == MIMAS_CHAIN

    def test_api_key_not_in_repr(self, settings: Settings) -> None:
        assert "env-key-AAAA" not in repr(settings)

    def test_pricing_covers_all_models(self, settings: Settings) -> None:
        configured = {
            settings.titan_primary_model, settings.titan_fallback_model,
            settings.titan_tertiary_model, settings.mimas_primary_model,
            settings.mimas_fallback_model,
        }  # fmt: skip
        assert configured == set(MODEL_PRICING_USD)
        for price in MODEL_PRICING_USD.values():
            assert set(price) == {"input", "output"}

    @pytest.mark.parametrize(
        ("model", "t_in", "t_out", "expected"),
        [
            ("gemini-helium", 1_000_000, 1_000_000, 9.0),
            ("gemini-4-hydrogen", 2_000, 1_000, 0.0105),
            ("gemini-3.8-flash", 1_000_000, 0, 1.5),
            ("gemini-3.1-flash-lite", 1_000_000, 1_000_000, 1.75),
            ("gemini-3.5-flash-lite", 1_000_000, 1_000_000, 2.8),
            ("gemini-helium", 0, 0, 0.0),
        ],
    )
    def test_cost_calculation(self, model: str, t_in: int, t_out: int, expected: float) -> None:
        assert calculate_cost_usd(model, t_in, t_out) == pytest.approx(expected)

    def test_promo_pricing_is_date_selected(self) -> None:
        assert calculate_cost_usd(
            "gemini-3.8-flash", 1_000_000, 1_000_000, on_date=date(2026, 12, 31)
        ) == pytest.approx(4.5)
        assert calculate_cost_usd(
            "gemini-3.8-flash", 1_000_000, 1_000_000, on_date=date(2027, 1, 1)
        ) == pytest.approx(9.0)
        assert calculate_cost_usd("gemini-helium", 1_000_000, 0, on_date=date(2026, 6, 1)) == 1.5

    def test_unknown_model_is_explicit(self) -> None:
        with pytest.raises(UnknownModelError):
            calculate_cost_usd("gemini-nope", 1, 1)

    @pytest.mark.parametrize(("a", "b"), [(-1, 0), (0, -1)])
    def test_negative_tokens_rejected(self, a: int, b: int) -> None:
        with pytest.raises(ValueError, match="non-negative"):
            calculate_cost_usd("gemini-helium", a, b)


# =========================================================================== #
# B. Contracts
# =========================================================================== #
def node(node_id: str = "n1", **kw: Any) -> C.WorkflowNode:
    base: dict[str, Any] = dict(
        id=node_id, operator="ToolSpecialist", model_tier="mimas", role_prompt="do",
        published_artifact=f"{node_id}_out",
    )  # fmt: skip
    return C.WorkflowNode(**{**base, **kw})


def spec(**kw: Any) -> C.WorkflowSpec:
    base: dict[str, Any] = dict(
        workflow_id="wf1", name="n", description="d", entry_node_id="n1",
        nodes=[node("n1"), node("n2")], edges=[C.WorkflowEdge(source="n1", target="n2")],
    )  # fmt: skip
    return C.WorkflowSpec(**{**base, **kw})


def scenario_result() -> C.ScenarioEvalResult:
    return C.ScenarioEvalResult(
        scenario_id="s1", run_id="r1", passed=True, assertions_passed=3, assertions_total=3,
        cost_usd=0.001, total_tokens=120, latency_ms=12.5, mast_flags=["FM-1.3"],
        policy_blocks=["BLOCK_POISONING"],
    )  # fmt: skip


def evidence(step: int = 0) -> C.EvidenceEntry:
    return C.EvidenceEntry(
        step_idx=step, timestamp="2026-01-01T00:00:00+00:00", node_id="n1",
        operator_type="ToolSpecialist", model_used="gemini-helium", tokens_in=1, tokens_out=2,
        cost_usd=0.1, latency_ms=3.0, mast_flags=["FM-3.1"], payload_summary="p",
        prev_hash="0" * 64, entry_hash="1" * 64,
    )  # fmt: skip


def task_spec() -> C.TaskSpec:
    return C.TaskSpec(
        raw_query="q", task_type="t", core_intent="i", constraints=["c"], eval_scenarios=["s1"]
    )


def agent_card() -> C.AgentCard:
    return C.AgentCard(
        name="a", description="d", version="1", url="http://x", capabilities={"streaming": True},
        skills=[C.AgentSkill(id="s", name="n", description="d")], authentication={},
    )  # fmt: skip


def mcts_node(node_id: str = "m1", session_id: str = "sess", **kw: Any) -> C.MCTSNodeRecord:
    base: dict[str, Any] = dict(
        node_id=node_id, session_id=session_id, round_idx=0, mutation_summary="base",
        workflow_spec=spec(), pass_rate=0.5, total_cost_usd=0.002, mast_violation_rate=0.1,
        composite_score=0.4, scenario_results=[scenario_result()],
    )  # fmt: skip
    return C.MCTSNodeRecord(**{**base, **kw})


SAMPLES: list[BaseModel] = [
    node(), C.WorkflowEdge(source="a", target="b"), C.WorkflowGovernanceConfig(), spec(),
    task_spec(), scenario_result(), mcts_node(), C.TaskLedger(), C.ProgressLedger(), evidence(),
    C.MCPToolDescriptor(
        namespace="ns", name="t", version="1", description="d", reversibility="READ_ONLY",
        input_schema={"type": "object"}, manifest_sha256="a" * 64,
    ),
    C.ToolExecutionResult(
        tool_name="ns.t", allowed=True, policy_verdict="ALLOW", tool_hash="h", output={"a": 1}
    ),
    C.LLMCallResult(
        model_used="gemini-helium", tier="titan", parsed_output={"a": 1}, raw_text="{}",
        tokens_in=1, tokens_out=2, cost_usd=0.1, latency_ms=1.0,
    ),
    C.AgentSkill(id="s", name="n", description="d"), agent_card(),
    C.CompileStartRequest(raw_query="q"),
    C.RunExecuteRequest(scenario_id="s1", workflow_spec=spec()),
    C.ApprovalRequest(approved=True), C.ChaosConfig(),
    C.EvidenceChainResponse(run_id="r", chain_valid=True, entry_count=1, entries=[evidence()]),
    C.ExportBundleResponse(
        session_id="s", node_id="n", workflow_spec=spec(), python_source="x=1",
        agent_card=agent_card(),
    ),
    C.A2ATaskRequest(id=1), C.A2ATaskResponse(id="x", result={"ok": True}),
]  # fmt: skip


class TestEnums:
    @pytest.mark.parametrize(
        ("alias", "values"),
        [
            (C.ModelTier, ("mimas", "titan", "deterministic")),
            (C.OperatorType, (
                "PlanLedger", "ToolSpecialist", "DehallucinateClarifier", "ReviewRevise",
                "AdversarialSafeguard", "EnsembleVote", "DeterministicVerifier",
            )),
            (C.ReversibilityTier, ("READ_ONLY", "REVERSIBLE_WRITE", "IRREVERSIBLE_WRITE")),
            (C.PolicyVerdict, (
                "ALLOW", "BLOCK_RUG_PULL", "BLOCK_POISONING", "BLOCK_SHADOWING",
                "REQUIRE_APPROVAL", "DENIED_BY_HUMAN",
            )),
            (C.MASTCode, ("FM-1.3", "FM-1.5", "FM-2.4", "FM-2.6", "FM-3.1", "FM-3.2")),
            (C.RunStatus, (
                "PENDING", "RUNNING", "AWAITING_APPROVAL", "COMPLETED", "FAILED", "BLOCKED",
            )),
        ],
    )  # fmt: skip
    def test_values_exact_and_enforced(self, alias: Any, values: tuple[str, ...]) -> None:
        assert get_args(alias) == values
        adapter = TypeAdapter(alias)
        for v in values:
            assert adapter.validate_python(v) == v
            assert json.loads(adapter.dump_json(v)) == v
        with pytest.raises(ValidationError):
            adapter.validate_python("NOT_A_VALUE")


class TestContracts:
    @pytest.mark.parametrize("model", SAMPLES, ids=lambda m: type(m).__name__)
    def test_json_round_trip(self, model: BaseModel) -> None:
        cls = type(model)
        assert cls.model_validate_json(model.model_dump_json()) == model
        assert cls.model_validate(model.model_dump(mode="json")) == model

    @pytest.mark.parametrize("model", SAMPLES, ids=lambda m: type(m).__name__)
    def test_extra_fields_forbidden(self, model: BaseModel) -> None:
        with pytest.raises(ValidationError):
            type(model).model_validate({**model.model_dump(mode="json"), "bogus": 1})

    def test_every_documented_contract_has_a_sample(self) -> None:
        documented = {
            "WorkflowNode", "WorkflowEdge", "WorkflowGovernanceConfig", "WorkflowSpec",
            "TaskSpec", "ScenarioEvalResult", "MCTSNodeRecord", "TaskLedger", "ProgressLedger",
            "EvidenceEntry", "MCPToolDescriptor", "ToolExecutionResult", "LLMCallResult",
            "AgentSkill", "AgentCard", "CompileStartRequest", "RunExecuteRequest",
            "ApprovalRequest", "ChaosConfig", "EvidenceChainResponse", "ExportBundleResponse",
            "A2ATaskRequest", "A2ATaskResponse",
        }  # fmt: skip
        assert documented == {type(m).__name__ for m in SAMPLES}

    def test_workflow_node_defaults_and_bounds(self) -> None:
        n = node()
        assert n.max_retries == 1 and n.subscribed_artifacts == [] and n.allowed_tools == []
        assert node(max_retries=3).max_retries == 3
        for bad in (0, 4):
            with pytest.raises(ValidationError):
                node(max_retries=bad)

    def test_strict_no_coercion(self) -> None:
        with pytest.raises(ValidationError):
            node(max_retries="2")
        with pytest.raises(ValidationError):
            node(operator="NotAnOperator")
        with pytest.raises(ValidationError):
            node(model_tier="gpt")
        with pytest.raises(ValidationError):
            C.ChaosConfig(webhook_drift="yes")
        with pytest.raises(ValidationError):
            C.WorkflowEdge(source="a", target="b", condition="sometimes")

    def test_governance_defaults(self) -> None:
        g = C.WorkflowGovernanceConfig()
        assert (g.enable_mcp_firewall, g.enable_mast_interceptor, g.enable_dual_ledger) == (
            True, True, True,
        )  # fmt: skip
        assert (g.stall_reset_threshold, g.max_steps, g.byzantine_consensus_threshold) == (
            2, 12, 0.66,
        )  # fmt: skip

    def test_workflow_spec_defaults_and_structure(self) -> None:
        s = spec()
        assert s.version == "1.0.0" and s.governance == C.WorkflowGovernanceConfig()
        assert s.edges[0].condition == "always"
        with pytest.raises(ValidationError, match="entry_node_id"):
            spec(entry_node_id="ghost")
        with pytest.raises(ValidationError, match="unknown node"):
            spec(edges=[C.WorkflowEdge(source="n1", target="ghost")])
        with pytest.raises(ValidationError, match="duplicate"):
            spec(nodes=[node("n1"), node("n1")])

    def test_default_factories_are_independent(self) -> None:
        a, b = C.TaskLedger(), C.TaskLedger()
        a.verified_facts.append("x")
        assert b.verified_facts == []
        p, q = C.ProgressLedger(), C.ProgressLedger()
        p.active_grounding_hints.append("h")
        assert q.active_grounding_hints == []
        assert node().allowed_tools is not node().allowed_tools
        assert C.CompileStartRequest(raw_query="q").eval_scenarios is not (
            C.CompileStartRequest(raw_query="q").eval_scenarios
        )
        s1, s2 = (
            C.AgentSkill(id="a", name="n", description="d"),
            C.AgentSkill(id="b", name="n", description="d"),
        )
        s1.input_modes.append("text/plain")
        assert s2.input_modes == ["application/json"]

    def test_ledger_defaults(self) -> None:
        t, p = C.TaskLedger(), C.ProgressLedger()
        assert t.replan_count == 0
        assert (p.current_node_id, p.step_count, p.stall_count, p.verifier_passed) == (
            None, 0, 0, False,
        )  # fmt: skip
        assert p.last_error is None

    def test_task_spec_defaults(self) -> None:
        t = task_spec()
        assert (t.lambda_cost, t.lambda_mast) == (0.15, 0.25)

    def test_mcts_node_defaults_and_nesting(self) -> None:
        m = mcts_node()
        assert m.parent_id is None and m.targeted_mast_codes == [] and not m.is_pareto_optimal
        dumped = m.model_dump(mode="json")
        assert dumped["workflow_spec"]["nodes"][0]["id"] == "n1"
        assert dumped["scenario_results"][0]["mast_flags"] == ["FM-1.3"]
        with pytest.raises(ValidationError):
            mcts_node(workflow_spec={"workflow_id": "x"})

    def test_nested_dict_input_validates_recursively(self) -> None:
        raw = mcts_node().model_dump(mode="json")
        assert C.MCTSNodeRecord.model_validate(raw) == mcts_node()
        raw["workflow_spec"]["nodes"][0]["max_retries"] = 9
        with pytest.raises(ValidationError):
            C.MCTSNodeRecord.model_validate(raw)

    def test_scenario_result_rejects_bad_enums(self) -> None:
        raw = scenario_result().model_dump()
        with pytest.raises(ValidationError):
            C.ScenarioEvalResult.model_validate({**raw, "mast_flags": ["FM-9.9"]})
        with pytest.raises(ValidationError):
            C.ScenarioEvalResult.model_validate({**raw, "policy_blocks": ["MAYBE"]})

    def test_evidence_entry_optional_fields(self) -> None:
        e = evidence()
        assert e.tool_name is None and e.tool_hash is None and e.policy_verdict is None
        with pytest.raises(ValidationError):
            C.EvidenceEntry.model_validate({**e.model_dump(), "policy_verdict": "NOPE"})

    def test_tool_execution_result_default_latency(self) -> None:
        r = C.ToolExecutionResult(
            tool_name="t", allowed=False, policy_verdict="BLOCK_RUG_PULL", tool_hash="h"
        )
        assert r.latency_ms == 0.0 and r.output is None and r.error is None

    def test_llm_call_result_defaults(self) -> None:
        r = C.LLMCallResult(
            model_used="m",
            tier="mimas",
            raw_text="",
            tokens_in=0,
            tokens_out=0,
            cost_usd=0.0,
            latency_ms=0.0,
        )
        assert r.cache_hit is False and r.fallback_used is False and r.parsed_output is None

    def test_mcp_descriptor_enum(self) -> None:
        with pytest.raises(ValidationError):
            C.MCPToolDescriptor(
                namespace="n",
                name="n",
                version="1",
                description="d",
                reversibility="WRITE",
                input_schema={},
                manifest_sha256="x",
            )

    def test_compile_request_bounds_and_defaults(self) -> None:
        r = C.CompileStartRequest(raw_query="q")
        assert (r.rounds, r.lambda_cost, r.lambda_mast, r.bypass_cache) == (4, 0.15, 0.25, False)
        for ok in (1, 8):
            assert C.CompileStartRequest(raw_query="q", rounds=ok).rounds == ok
        for bad in (0, 9):
            with pytest.raises(ValidationError):
                C.CompileStartRequest(raw_query="q", rounds=bad)

    def test_run_execute_request(self) -> None:
        r = C.RunExecuteRequest(scenario_id="s")
        assert r.mode == "governed" and r.workflow_id is None and r.workflow_spec is None
        with pytest.raises(ValidationError):
            C.RunExecuteRequest(scenario_id="s", mode="yolo")

    def test_approval_and_chaos_defaults(self) -> None:
        a = C.ApprovalRequest(approved=False)
        assert a.reviewer == "operator" and a.reason is None
        assert not any(C.ChaosConfig().model_dump().values())

    def test_a2a_envelopes(self) -> None:
        req = C.A2ATaskRequest(id="abc")
        assert (req.jsonrpc, req.method, req.params) == ("2.0", "tasks/send", {})
        assert C.A2ATaskRequest(id=7).id == 7
        with pytest.raises(ValidationError):
            C.A2ATaskRequest(id="1", jsonrpc="1.0")
        with pytest.raises(ValidationError):
            C.A2ATaskRequest(id=1.5)
        res = C.A2ATaskResponse(id=1, error={"code": -32601})
        assert res.result is None and res.error == {"code": -32601}

    def test_evidence_chain_response_defaults(self) -> None:
        assert C.EvidenceChainResponse(run_id="r", chain_valid=True, entry_count=0).entries == []

    def test_assignment_is_validated(self) -> None:
        n = node()
        with pytest.raises(ValidationError):
            n.max_retries = 10


# =========================================================================== #
# C. Storage
# =========================================================================== #
class TestStorage:
    async def test_initialization_creates_exactly_five_tables(self, storage: Storage) -> None:
        names = await storage.table_names()
        assert names == sorted(CANONICAL_TABLES)
        assert len(names) == 5
        assert await storage.ping()

    async def test_pragmas(self, storage: Storage) -> None:
        assert await storage.journal_mode() == "wal"
        assert await storage.foreign_keys_enabled()

    async def test_init_is_idempotent_and_persistent(self, tmp_db_path: str) -> None:
        async with Storage(tmp_db_path) as s1:
            await s1.create_compile_session("s1", status="RUNNING")
        async with Storage(tmp_db_path) as s2:
            got = await s2.get_compile_session("s1")
            assert got is not None and got["status"] == "RUNNING"

    async def test_use_before_connect_fails(self, tmp_db_path: str) -> None:
        with pytest.raises(StorageError):
            await Storage(tmp_db_path).get_cache("k")

    async def test_close_is_clean_and_idempotent(self, tmp_db_path: str) -> None:
        s = Storage(tmp_db_path)
        await s.connect()
        await s.close()
        await s.close()
        with pytest.raises(StorageError):
            await s.ping()

    async def test_compile_session_crud(self, storage: Storage) -> None:
        assert await storage.get_compile_session("nope") is None
        await storage.create_compile_session(
            "s1", task_spec=task_spec(), status="PENDING", pareto=[{"b": 2, "a": 1}]
        )
        got = await storage.get_compile_session("s1")
        assert got is not None
        assert got["task_spec"] == task_spec() and got["pareto"] == [{"a": 1, "b": 2}]
        assert got["best_node_id"] is None and got["created_at"] == got["updated_at"]
        assert await storage.update_compile_session("s1", status="DONE", best_node_id="m1")
        got = await storage.get_compile_session("s1")
        assert got is not None and got["status"] == "DONE" and got["best_node_id"] == "m1"
        assert got["task_spec"] == task_spec()  # untouched fields preserved
        assert await storage.update_compile_session("s1", best_node_id=None)
        got = await storage.get_compile_session("s1")
        assert got is not None and got["best_node_id"] is None
        assert not await storage.update_compile_session("ghost", status="X")
        await storage.create_compile_session("s2")
        assert {s["session_id"] for s in await storage.list_compile_sessions()} == {"s1", "s2"}
        with pytest.raises(StorageError, match="already exists"):
            await storage.create_compile_session("s1")
        assert await storage.delete_compile_session("s1")
        assert not await storage.delete_compile_session("s1")
        assert await storage.get_compile_session("s1") is None

    async def test_mcts_node_crud_and_json_round_trip(self, storage: Storage) -> None:
        assert await storage.get_mcts_node("nope") is None
        n = mcts_node("m1", targeted_mast_codes=["FM-2.4"], is_pareto_optimal=True)
        await storage.save_mcts_node(n)
        assert await storage.get_mcts_node("m1") == n
        child = mcts_node("m2", parent_id="m1", round_idx=1)
        await storage.save_mcts_node(child)
        await storage.save_mcts_node(mcts_node("x1", session_id="other"))
        listed = await storage.list_mcts_nodes("sess")
        assert [m.node_id for m in listed] == ["m1", "m2"]
        replaced = mcts_node("m1", composite_score=0.9)
        await storage.save_mcts_node(replaced)
        got = await storage.get_mcts_node("m1")
        assert got is not None and got.composite_score == 0.9
        await storage.set_pareto_optimal("sess", ["m2"])
        flags = {m.node_id: m.is_pareto_optimal for m in await storage.list_mcts_nodes("sess")}
        assert flags == {"m1": False, "m2": True}
        assert await storage.delete_mcts_node("m2")
        assert not await storage.delete_mcts_node("m2")

    async def test_deleting_session_removes_its_nodes_only(self, storage: Storage) -> None:
        await storage.create_compile_session("sess")
        await storage.save_mcts_node(mcts_node("m1"))
        await storage.save_mcts_node(mcts_node("x1", session_id="other"))
        await storage.delete_compile_session("sess")
        assert await storage.list_mcts_nodes("sess") == []
        assert len(await storage.list_mcts_nodes("other")) == 1

    async def test_execution_run_crud(self, storage: Storage) -> None:
        assert await storage.get_execution_run("nope") is None
        await storage.create_execution_run("r1", workflow_id="wf", scenario_id="sc")
        run = await storage.get_execution_run("r1")
        assert run is not None
        assert run["status"] == "PENDING" and run["mode"] == "governed"
        assert run["task_ledger"] == C.TaskLedger() and run["progress_ledger"] == C.ProgressLedger()
        assert (
            run["artifacts"] == {} and run["mast_flags"] == [] and run["pending_approval"] is None
        )
        ledger = C.ProgressLedger(current_node_id="n1", step_count=2, last_error="boom")
        assert await storage.update_execution_run(
            "r1", status="AWAITING_APPROVAL", progress_ledger=ledger, total_tokens=42,
            total_cost_usd=0.5, artifacts={"é": "ü", "a": [1]}, mast_flags=["FM-1.3"],
            pending_approval={"tool": "ns.t"},
        )  # fmt: skip
        run = await storage.get_execution_run("r1")
        assert run is not None
        assert run["progress_ledger"] == ledger and run["total_tokens"] == 42
        assert run["artifacts"] == {"é": "ü", "a": [1]} and run["mast_flags"] == ["FM-1.3"]
        assert run["pending_approval"] == {"tool": "ns.t"}
        assert await storage.update_execution_run("r1", pending_approval=None)
        run = await storage.get_execution_run("r1")
        assert run is not None and run["pending_approval"] is None
        assert not await storage.update_execution_run("ghost", status="FAILED")
        with pytest.raises(StorageError, match="unknown"):
            await storage.update_execution_run("r1", evil="x; DROP TABLE execution_runs")
        await storage.create_execution_run("r2", workflow_id="other", scenario_id="sc")
        assert len(await storage.list_execution_runs()) == 2
        assert [r["run_id"] for r in await storage.list_execution_runs("wf")] == ["r1"]
        with pytest.raises(StorageError):
            await storage.create_execution_run("r1", workflow_id="wf", scenario_id="sc")
        assert await storage.delete_execution_run("r1")
        assert not await storage.delete_execution_run("r1")

    async def test_evidence_tape_append_only_ordered(self, storage: Storage) -> None:
        assert await storage.list_evidence("r1") == []
        ids = [await storage.append_evidence("r1", evidence(i)) for i in range(3)]
        await storage.append_evidence("r2", evidence(0))
        assert ids == sorted(ids) and len(set(ids)) == 3
        entries = await storage.list_evidence("r1")
        assert [e.step_idx for e in entries] == [0, 1, 2]
        assert entries[0] == evidence(0)
        assert await storage.count_evidence("r1") == 3
        assert await storage.count_evidence("r2") == 1
        assert not hasattr(storage, "delete_evidence")

    async def test_evidence_with_optional_fields(self, storage: Storage) -> None:
        entry = evidence(0).model_copy(
            update={"tool_name": "ns.t", "tool_hash": "h", "policy_verdict": "REQUIRE_APPROVAL"}
        )
        await storage.append_evidence("r", entry)
        assert (await storage.list_evidence("r"))[0] == entry

    async def test_cache_crud(self, storage: Storage) -> None:
        assert await storage.get_cache("k") is None
        await storage.put_cache(
            "k", model="m", response={"b": 1, "a": 2}, tokens_in=1, tokens_out=2
        )
        row = await storage.get_cache("k")
        assert row is not None and row["response"] == {"a": 2, "b": 1}
        assert (row["model"], row["tokens_in"], row["tokens_out"]) == ("m", 1, 2)
        await storage.put_cache("k", model="m2", response={}, tokens_in=0, tokens_out=0)
        assert await storage.count_cache() == 1
        assert (await storage.get_cache("k"))["model"] == "m2"  # type: ignore[index]
        assert await storage.delete_cache("k") and not await storage.delete_cache("k")

    async def test_canonical_json_is_deterministic(self) -> None:
        a = canonical_json({"b": [1, {"z": 1, "a": 2}], "a": "é"})
        b = canonical_json({"a": "é", "b": [1, {"a": 2, "z": 1}]})
        assert a == b == '{"a":"é","b":[1,{"a":2,"z":1}]}'
        assert canonical_json(task_spec()) == canonical_json(task_spec().model_dump())
        with pytest.raises(TypeError):
            canonical_json({"x": object()})
        with pytest.raises(ValueError):
            canonical_json({"x": float("nan")})

    async def test_repeated_writes_are_byte_identical(self, storage: Storage) -> None:
        await storage.save_mcts_node(mcts_node("m1"))
        await storage.save_mcts_node(mcts_node("m1"))
        async with storage.transaction() as conn:
            cur = await conn.execute("SELECT workflow_spec_json FROM mcts_nodes")
            rows = await cur.fetchall()
        assert len(rows) == 1 and rows[0][0] == canonical_json(spec())

    async def test_transaction_rolls_back_on_failure(self, storage: Storage) -> None:
        with pytest.raises(RuntimeError, match="boom"):
            async with storage.transaction():
                await storage.create_compile_session("s1")
                await storage.create_execution_run("r1", workflow_id=None, scenario_id="s")
                raise RuntimeError("boom")
        assert await storage.get_compile_session("s1") is None
        assert await storage.get_execution_run("r1") is None
        await storage.create_compile_session("s1")  # storage still usable

    async def test_transaction_commits_atomically_and_nests(self, storage: Storage) -> None:
        async with storage.transaction():
            await storage.create_compile_session("s1")
            async with storage.transaction():
                await storage.create_compile_session("s2")
        assert {s["session_id"] for s in await storage.list_compile_sessions()} == {"s1", "s2"}

    async def test_integrity_error_inside_transaction_rolls_back(self, storage: Storage) -> None:
        await storage.create_compile_session("dup")
        with pytest.raises(StorageError):
            async with storage.transaction():
                await storage.create_compile_session("fresh")
                await storage.create_compile_session("dup")
        assert await storage.get_compile_session("fresh") is None

    async def test_sql_injection_is_inert(self, storage: Storage) -> None:
        evil = "x'; DROP TABLE compile_sessions; --"
        await storage.create_compile_session(evil)
        assert (await storage.get_compile_session(evil)) is not None
        assert "compile_sessions" in await storage.table_names()

    async def test_concurrent_writers_do_not_corrupt(self, storage: Storage) -> None:
        async def write(i: int) -> None:
            await storage.create_execution_run(f"r{i}", workflow_id="wf", scenario_id="s")
            await storage.update_execution_run(f"r{i}", total_tokens=i)
            await storage.append_evidence(f"r{i % 3}", evidence(i))

        await asyncio.gather(*(write(i) for i in range(40)))
        runs = await storage.list_execution_runs(limit=100)
        assert len(runs) == 40 and sorted(r["total_tokens"] for r in runs) == list(range(40))
        assert sum([await storage.count_evidence(f"r{k}") for k in range(3)]) == 40

    async def test_concurrent_transactions_are_isolated(self, storage: Storage) -> None:
        async def ok() -> None:
            async with storage.transaction():
                await storage.create_compile_session("good1")
                await asyncio.sleep(0)
                await storage.create_compile_session("good2")

        async def bad() -> None:
            async with storage.transaction():
                await storage.create_compile_session("bad1")
                await asyncio.sleep(0)
                raise RuntimeError("fail")

        results = await asyncio.gather(ok(), bad(), return_exceptions=True)
        assert isinstance(results[1], RuntimeError)
        ids = {s["session_id"] for s in await storage.list_compile_sessions()}
        assert ids == {"good1", "good2"}

    async def test_second_connection_sees_committed_data_in_wal(
        self, storage: Storage, tmp_db_path: str
    ) -> None:
        await storage.create_compile_session("visible")
        async with aiosqlite.connect(tmp_db_path) as other:
            cur = await other.execute("SELECT session_id FROM compile_sessions")
            assert [r[0] for r in await cur.fetchall()] == ["visible"]


# =========================================================================== #
# D. Event bus
# =========================================================================== #
async def drain(sub: Any, n: int, timeout: float = 1.0) -> list[Any]:
    return [await asyncio.wait_for(sub.get(), timeout) for _ in range(n)]


class TestEventBus:
    async def test_single_subscriber(self, event_bus: EventBus) -> None:
        sub = await event_bus.subscribe("s1")
        ev = await event_bus.publish("s1", "mcts.round", {"i": 1})
        got = await asyncio.wait_for(sub.get(), 1)
        assert got == ev and got.seq == 1 and got.data == {"i": 1} and got.run_id is None

    async def test_fan_out_to_multiple_subscribers(self, event_bus: EventBus) -> None:
        subs = [await event_bus.subscribe("s1") for _ in range(3)]
        for i in range(3):
            await event_bus.publish("s1", "t", {"i": i})
        for sub in subs:
            assert [e.data["i"] for e in await drain(sub, 3)] == [0, 1, 2]

    async def test_session_isolation(self, event_bus: EventBus) -> None:
        a, b = await event_bus.subscribe("a"), await event_bus.subscribe("b")
        await event_bus.publish("a", "t")
        assert (await drain(a, 1))[0].session_id == "a"
        assert b.pending() == 0

    async def test_run_isolation_and_session_wide_view(self, event_bus: EventBus) -> None:
        wide = await event_bus.subscribe("s")
        r1 = await event_bus.subscribe("s", run_id="r1")
        r2 = await event_bus.subscribe("s", run_id="r2")
        await event_bus.publish("s", "compile")
        await event_bus.publish("s", "step", run_id="r1")
        await event_bus.publish("s", "step", run_id="r2")
        assert [e.type for e in await drain(wide, 3)] == ["compile", "step", "step"]
        assert [e.run_id for e in await drain(r1, 1)] == ["r1"] and r1.pending() == 0
        assert [e.run_id for e in await drain(r2, 1)] == ["r2"] and r2.pending() == 0

    async def test_replay_returns_recent_events_in_order(self, event_bus: EventBus) -> None:
        for i in range(10):
            await event_bus.publish("s", "t", {"i": i})
        sub = await event_bus.subscribe("s", replay=4)
        assert [e.data["i"] for e in await drain(sub, 4)] == [6, 7, 8, 9]
        assert sub.pending() == 0
        await event_bus.publish("s", "t", {"i": 10})
        assert (await drain(sub, 1))[0].data["i"] == 10

    async def test_replay_default_is_none_and_run_scoped(self, event_bus: EventBus) -> None:
        await event_bus.publish("s", "t", run_id="r1")
        await event_bus.publish("s", "t", run_id="r2")
        assert (await event_bus.subscribe("s")).pending() == 0
        sub = await event_bus.subscribe("s", run_id="r2", replay=10)
        assert [e.run_id for e in await drain(sub, 1)] == ["r2"] and sub.pending() == 0

    async def test_history_is_bounded(self) -> None:
        bus = EventBus(history_size=5, queue_size=100)
        for i in range(20):
            await bus.publish("s", "t", {"i": i})
        sub = await bus.subscribe("s", replay=100)
        assert [e.data["i"] for e in await drain(sub, 5)] == [15, 16, 17, 18, 19]
        assert len(bus.history("s")) == 5

    async def test_subscribe_publish_race_no_loss_no_duplicates(self) -> None:
        for _ in range(20):
            bus = EventBus(history_size=100, queue_size=100)
            for i in range(5):
                await bus.publish("s", "t", {"i": i})

            async def publisher(bus: EventBus = bus) -> None:
                for i in range(5, 15):
                    await bus.publish("s", "t", {"i": i})
                    await asyncio.sleep(0)

            sub_task = asyncio.create_task(bus.subscribe("s", replay=3))
            pub_task = asyncio.create_task(publisher())
            sub, _ = await asyncio.gather(sub_task, pub_task)
            seen = []
            while sub.pending():
                seen.append(sub.get_nowait().seq)
            assert seen == list(range(seen[0], 16)), seen  # contiguous, unique, ends at last
            assert seen[0] <= 6  # replay window never skipped past what was published before

    async def test_unsubscribe(self, event_bus: EventBus) -> None:
        sub = await event_bus.subscribe("s")
        assert event_bus.subscriber_count("s") == 1
        await event_bus.unsubscribe(sub)
        await event_bus.unsubscribe(sub)  # idempotent
        assert event_bus.subscriber_count("s") == 0
        await event_bus.publish("s", "t")
        with pytest.raises(SubscriptionClosedError):
            await sub.get()

    async def test_closed_subscription_drains_pending_then_raises(
        self, event_bus: EventBus
    ) -> None:
        sub = await event_bus.subscribe("s")
        await event_bus.publish("s", "t", {"i": 1})
        await sub.close()
        assert (await sub.get()).data["i"] == 1
        with pytest.raises(SubscriptionClosedError):
            await sub.get()

    async def test_empty_stream_state_is_removed(self, event_bus: EventBus) -> None:
        sub = await event_bus.subscribe("ghost")
        assert event_bus.session_count() == 1
        await sub.close()
        assert event_bus.session_count() == 0

    async def test_session_state_bounded_and_close_session(self) -> None:
        bus = EventBus(max_sessions=3)
        for i in range(10):
            await bus.publish(f"s{i}", "t")
        assert bus.session_count() == 3
        live = await bus.subscribe("s9")
        await bus.close_session("s9")
        with pytest.raises(SubscriptionClosedError):
            await live.get()
        assert bus.history("s9") == []

    async def test_live_subscribers_not_evicted(self) -> None:
        bus = EventBus(max_sessions=2)
        sub = await bus.subscribe("keep")
        for i in range(6):
            await bus.publish(f"s{i}", "t")
        await bus.publish("keep", "t")
        assert (await drain(sub, 1))[0].session_id == "keep"

    async def test_queue_overflow_drops_oldest_and_counts(self) -> None:
        bus = EventBus(queue_size=3)
        slow = await bus.subscribe("s")
        fast = await bus.subscribe("s", queue_size=100)
        for i in range(7):
            await bus.publish("s", "t", {"i": i})
        assert slow.dropped == 4 and fast.dropped == 0
        assert [e.data["i"] for e in await drain(slow, 3)] == [4, 5, 6]
        assert [e.seq for e in await drain(fast, 7)] == list(range(1, 8))

    async def test_replay_larger_than_queue_is_truncated_to_newest(self) -> None:
        bus = EventBus(queue_size=3, history_size=50)
        for i in range(10):
            await bus.publish("s", "t", {"i": i})
        sub = await bus.subscribe("s", replay=50)
        assert [e.data["i"] for e in await drain(sub, 3)] == [7, 8, 9]

    async def test_async_iteration_ends_on_close(self, event_bus: EventBus) -> None:
        sub = await event_bus.subscribe("s")
        await event_bus.publish("s", "t", {"i": 1})
        await event_bus.publish("s", "t", {"i": 2})
        await sub.close()
        assert [e.data["i"] async for e in sub] == [1, 2]

    async def test_cancelled_consumer_is_cleaned_up(self, event_bus: EventBus) -> None:
        sub = await event_bus.subscribe("s")

        async def consume() -> None:
            async for _ in sub:
                pass

        task = asyncio.create_task(consume())
        await asyncio.sleep(0)
        assert event_bus.subscriber_count("s") == 1
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert event_bus.subscriber_count("s") == 0 and sub.closed
        await event_bus.publish("s", "t")  # must not raise

    async def test_context_manager_unsubscribes(self, event_bus: EventBus) -> None:
        async with await event_bus.subscribe("s") as sub:
            assert event_bus.subscriber_count("s") == 1
        assert sub.closed and event_bus.subscriber_count("s") == 0

    async def test_bad_arguments(self, event_bus: EventBus) -> None:
        with pytest.raises(ValueError):
            await event_bus.subscribe("s", replay=-1)
        with pytest.raises(ValueError):
            EventBus(queue_size=0)

    async def test_publish_does_not_alias_caller_data(self, event_bus: EventBus) -> None:
        payload = {"a": 1}
        ev = await event_bus.publish("s", "t", payload)
        payload["a"] = 2
        assert ev.data == {"a": 1}


# =========================================================================== #
# E. Rate limiter
# =========================================================================== #
class TestRateLimiter:
    async def test_no_delay_when_capacity_available(self, fake_clock: FakeClock) -> None:
        rl = RequestRateLimiter(4, clock=fake_clock, sleep=fake_clock.sleep)
        for _ in range(4):
            await rl.acquire()
        assert fake_clock.sleeps == []

    async def test_pacing_after_capacity_exhausted(self, fake_clock: FakeClock) -> None:
        rl = RequestRateLimiter(4, clock=fake_clock, sleep=fake_clock.sleep)
        start = fake_clock.now
        for _ in range(5):
            await rl.acquire()
        assert fake_clock.sleeps == [60.0]
        assert fake_clock.now - start == 60.0

    async def test_never_exceeds_rpm_in_any_window(self, fake_clock: FakeClock) -> None:
        rl = RequestRateLimiter(4, clock=fake_clock, sleep=fake_clock.sleep)
        stamps = []
        for _ in range(13):
            await rl.acquire()
            stamps.append(fake_clock.now)
        for i, t in enumerate(stamps):
            assert sum(1 for s in stamps[: i + 1] if t - s < 60.0) <= 4

    async def test_partial_window_waits_only_the_remainder(self, fake_clock: FakeClock) -> None:
        rl = RequestRateLimiter(2, clock=fake_clock, sleep=fake_clock.sleep)
        await rl.acquire()
        fake_clock.now += 20
        await rl.acquire()
        await rl.acquire()
        assert fake_clock.sleeps == [40.0]

    async def test_concurrent_acquires_are_serialized(self, fake_clock: FakeClock) -> None:
        rl = RequestRateLimiter(4, clock=fake_clock, sleep=fake_clock.sleep)
        stamps: list[float] = []

        async def grab() -> None:
            await rl.acquire()
            stamps.append(fake_clock.now)

        await asyncio.gather(*(grab() for _ in range(12)))
        assert len(stamps) == 12
        assert stamps.count(stamps[0]) == 4 and max(stamps) - stamps[0] == 120.0

    async def test_invalid_rpm(self) -> None:
        with pytest.raises(ValueError):
            RequestRateLimiter(0)

    async def test_titan_and_mimas_rpm_configuration(
        self, settings: Settings, make_gemini_client: Any
    ) -> None:
        client = make_gemini_client(FakeTransport())
        for m in TITAN_CHAIN[:3]:
            assert client.rpm_for_model(m) == 4 == client.limiter_for(m).rpm
        for m in MIMAS_CHAIN:
            assert client.rpm_for_model(m) == 12 == client.limiter_for(m).rpm

    async def test_independent_per_model_accounting(
        self, make_gemini_client: Any, fake_clock: FakeClock
    ) -> None:
        client = make_gemini_client(FakeTransport())
        for _ in range(4):
            await client.limiter_for("gemini-helium").acquire()
        for _ in range(4):  # a different model has its own full budget
            await client.limiter_for("gemini-4-hydrogen").acquire()
        for _ in range(12):
            await client.limiter_for("gemini-3.1-flash-lite").acquire()
        assert fake_clock.sleeps == []
        await client.limiter_for("gemini-helium").acquire()
        assert fake_clock.sleeps == [60.0]

    async def test_client_paces_requests_end_to_end(
        self, make_gemini_client: Any, fake_clock: FakeClock
    ) -> None:
        transport = FakeTransport(default=GOOD)
        client = make_gemini_client(transport)
        for i in range(5):
            await client.generate(
                tier="titan", system_prompt="s", user_prompt=f"u{i}", response_schema=Answer
            )
        assert transport.models_called == ["gemini-helium"] * 5
        assert fake_clock.sleeps == [60.0]


# =========================================================================== #
# F. Gemini routing, fallback, retry
# =========================================================================== #
def call(client: GeminiLLMClient, tier: Any = "titan", **kw: Any) -> Any:
    args: dict[str, Any] = dict(
        tier=tier, system_prompt="sys", user_prompt="usr", response_schema=Answer
    )
    return client.generate(**{**args, **kw})


E429 = ProviderError(429, "rate limited")
E503 = ProviderError(503, "unavailable")


class TestGeminiRouting:
    async def test_titan_primary_success(self, make_gemini_client: Any) -> None:
        transport = FakeTransport(default=GOOD)
        res = await call(make_gemini_client(transport))
        assert res.model_used == "gemini-helium" and res.fallback_used is False
        assert res.cache_hit is False and res.tier == "titan"
        assert res.parsed_output == {"verdict": "ok", "score": 3} and res.raw_text == GOOD
        assert transport.models_called == ["gemini-helium"]

    async def test_result_metadata(self, make_gemini_client: Any, fake_clock: FakeClock) -> None:
        transport = FakeTransport(
            {"gemini-helium": [ProviderResponse(GOOD, tokens_in=2000, tokens_out=1000)]}
        )
        res = await call(make_gemini_client(transport))
        assert (res.tokens_in, res.tokens_out) == (2000, 1000)
        assert res.cost_usd == pytest.approx(calculate_cost_usd("gemini-helium", 2000, 1000))
        assert res.cost_usd == pytest.approx(0.0105)
        assert res.latency_ms == 0.0  # fake perf clock does not advance without sleeping

    async def test_latency_measured_including_backoff(
        self, make_gemini_client: Any, fake_clock: FakeClock
    ) -> None:
        transport = FakeTransport({"gemini-helium": [E429, GOOD]})
        res = await call(make_gemini_client(transport))
        assert res.latency_ms == pytest.approx(sum(fake_clock.sleeps) * 1000)
        assert res.latency_ms > 0

    async def test_missing_usage_is_not_fabricated(self, make_gemini_client: Any) -> None:
        transport = FakeTransport({"gemini-helium": [ProviderResponse(GOOD)]})
        res = await call(make_gemini_client(transport))
        assert (res.tokens_in, res.tokens_out, res.cost_usd) == (0, 0, 0.0)

    @pytest.mark.parametrize("err", [E429, E503], ids=["429", "503"])
    async def test_titan_falls_back_on_transient_errors(
        self, make_gemini_client: Any, err: ProviderError
    ) -> None:
        plan = {"gemini-helium": [err, err, err], "gemini-4-hydrogen": [GOOD]}
        transport = FakeTransport(plan)
        res = await call(make_gemini_client(transport))
        assert res.model_used == "gemini-4-hydrogen" and res.fallback_used is True
        assert transport.models_called == ["gemini-helium"] * 3 + ["gemini-4-hydrogen"]

    async def test_retry_on_same_model_recovers_without_fallback(
        self, make_gemini_client: Any, fake_clock: FakeClock
    ) -> None:
        transport = FakeTransport({"gemini-helium": [E429, E503, GOOD]})
        res = await call(make_gemini_client(transport))
        assert res.model_used == "gemini-helium" and res.fallback_used is False
        assert len(fake_clock.sleeps) == 2

    async def test_full_titan_cascade_order(self, make_gemini_client: Any) -> None:
        plan: dict[str, Any] = {m: [E503] * 3 for m in TITAN_CHAIN[:-1]}
        plan[TITAN_CHAIN[-1]] = [GOOD]
        transport = FakeTransport(plan)
        res = await call(make_gemini_client(transport))
        order = list(dict.fromkeys(transport.models_called))
        assert order == TITAN_CHAIN
        assert res.model_used == "gemini-3.1-flash-lite" and res.fallback_used is True

    async def test_mimas_primary_and_fallback(self, make_gemini_client: Any) -> None:
        ok = FakeTransport(default=GOOD)
        res = await call(make_gemini_client(ok), "mimas")
        assert res.model_used == "gemini-3.1-flash-lite" and not res.fallback_used
        transport = FakeTransport(
            {"gemini-3.1-flash-lite": [E429] * 3, "gemini-3.5-flash-lite": [GOOD]}
        )
        res = await call(make_gemini_client(transport), "mimas")
        assert (
            res.model_used == "gemini-3.5-flash-lite" and res.fallback_used and res.tier == "mimas"
        )

    async def test_no_cross_tier_leakage(self, make_gemini_client: Any) -> None:
        transport = FakeTransport(default=E429)
        with pytest.raises(LLMExhaustedError):
            await call(make_gemini_client(transport), "mimas")
        assert set(transport.models_called) == set(MIMAS_CHAIN)
        assert not set(transport.models_called) & {
            "gemini-helium", "gemini-4-hydrogen", "gemini-3.8-flash",
        }  # fmt: skip

    async def test_retries_are_bounded(self, make_gemini_client: Any) -> None:
        transport = FakeTransport(default=E429)
        with pytest.raises(LLMExhaustedError) as info:
            await call(make_gemini_client(transport))
        assert len(transport.calls) == 3 * len(TITAN_CHAIN)
        assert len(info.value.attempts) == 3 * len(TITAN_CHAIN)

    @pytest.mark.parametrize("status", [400, 401, 403, 422])
    async def test_permanent_errors_do_not_retry_or_fall_back(
        self, make_gemini_client: Any, status: int
    ) -> None:
        transport = FakeTransport(default=ProviderError(status, "nope"))
        with pytest.raises(LLMPermanentError) as info:
            await call(make_gemini_client(transport))
        assert info.value.status_code == status and len(transport.calls) == 1

    async def test_unexpected_exception_is_permanent_and_redacted(
        self, make_gemini_client: Any
    ) -> None:
        transport = FakeTransport(default=RuntimeError("bad key env-key-AAAA"))
        with pytest.raises(LLMPermanentError) as info:
            await call(make_gemini_client(transport))
        assert "env-key-AAAA" not in str(info.value) and len(transport.calls) == 1

    async def test_model_unavailable_404_skips_to_next_model_without_backoff(
        self, make_gemini_client: Any, fake_clock: FakeClock
    ) -> None:
        transport = FakeTransport({"gemini-helium": [ProviderError(404, "no model")],
                                   "gemini-4-hydrogen": [GOOD]})  # fmt: skip
        res = await call(make_gemini_client(transport))
        assert res.model_used == "gemini-4-hydrogen" and res.fallback_used
        assert transport.models_called == ["gemini-helium", "gemini-4-hydrogen"]
        assert fake_clock.sleeps == []

    async def test_backoff_is_exponential_jittered_and_bounded(
        self, make_gemini_client: Any, fake_clock: FakeClock
    ) -> None:
        transport = FakeTransport(
            {"gemini-helium": [E429, E429, E429], "gemini-4-hydrogen": [GOOD]}
        )
        await call(make_gemini_client(transport))
        first, second = fake_clock.sleeps
        assert 0.5 <= first <= 1.0 and 1.0 <= second <= 2.0  # base 1s: [0.5,1], [1,2]
        assert first != 1.0 or second != 2.0  # jitter applied

    async def test_retry_after_is_respected_and_capped(
        self, make_gemini_client: Any, fake_clock: FakeClock
    ) -> None:
        transport = FakeTransport(
            {"gemini-helium": [ProviderError(429, "slow", retry_after=5.0), GOOD]}
        )
        await call(make_gemini_client(transport))
        assert fake_clock.sleeps == [5.0]
        fake_clock.sleeps.clear()
        transport = FakeTransport(
            {"gemini-helium": [ProviderError(429, "slow", retry_after=9999.0), GOOD]}
        )
        await call(make_gemini_client(transport))
        assert fake_clock.sleeps == [8.0]  # llm_backoff_max_seconds

    async def test_explicit_model_starts_cascade_there(self, make_gemini_client: Any) -> None:
        transport = FakeTransport(default=GOOD)
        res = await call(make_gemini_client(transport), model="gemini-4-hydrogen")
        assert res.model_used == "gemini-4-hydrogen" and not res.fallback_used
        with pytest.raises(ValueError):
            await call(make_gemini_client(transport), "mimas", model="gemini-helium")

    async def test_deterministic_tier_has_no_cascade(self, make_gemini_client: Any) -> None:
        with pytest.raises(ValueError):
            await call(make_gemini_client(FakeTransport()), "deterministic")

    async def test_classify_error(self) -> None:
        assert classify_error(ProviderError(429, "")) == "transient"
        assert classify_error(ProviderError(503, "")) == "transient"
        assert classify_error(ProviderError(404, "")) == "model_unavailable"
        assert classify_error(ProviderError(401, "")) == "permanent"
        assert classify_error(ProviderError(None, "")) == "permanent"

    async def test_gemini_transport_requires_key_without_network(self) -> None:
        with pytest.raises(ProviderError) as info:
            await GeminiTransport().generate(
                model="gemini-helium",
                system_prompt="",
                user_prompt="",
                response_schema=Answer,
                api_key="",
            )
        assert info.value.status_code == 401

    async def test_gemini_llm_client_is_a_base_client(self, make_gemini_client: Any) -> None:
        assert isinstance(make_gemini_client(FakeTransport()), BaseLLMClient)


# =========================================================================== #
# G. Cache + BYOK
# =========================================================================== #
class TestCache:
    async def test_cache_key_is_canonical(self) -> None:
        import hashlib

        expected = hashlib.sha256(b"msysusrAnswer").hexdigest()
        assert cache_key("m", "sys", "usr", "Answer") == expected

    async def test_miss_then_hit(self, make_gemini_client: Any, storage: Storage) -> None:
        transport = FakeTransport(
            {"gemini-helium": [ProviderResponse(GOOD, tokens_in=10, tokens_out=5)]}
        )
        client = make_gemini_client(transport, storage)
        first = await call(client)
        assert first.cache_hit is False and await storage.count_cache() == 1
        key = cache_key("gemini-helium", "sys", "usr", "Answer")
        row = await storage.get_cache(key)
        assert row is not None and row["model"] == "gemini-helium"
        assert (row["tokens_in"], row["tokens_out"]) == (10, 5)
        second = await call(client)
        assert second.cache_hit is True and len(transport.calls) == 1
        assert second.parsed_output == first.parsed_output
        assert (second.model_used, second.tokens_in, second.tokens_out, second.cost_usd) == (
            first.model_used, 10, 5, first.cost_usd,
        )  # fmt: skip

    async def test_hit_preserves_fallback_metadata(
        self, make_gemini_client: Any, storage: Storage
    ) -> None:
        transport = FakeTransport({"gemini-helium": [E503] * 3, "gemini-4-hydrogen": [GOOD]})
        client = make_gemini_client(transport, storage)
        await call(client)
        hit = await call(client)
        assert hit.cache_hit and hit.fallback_used and hit.model_used == "gemini-4-hydrogen"

    async def test_cache_survives_new_client_instance(
        self, make_gemini_client: Any, storage: Storage
    ) -> None:
        await call(make_gemini_client(FakeTransport(default=GOOD), storage))
        t2 = FakeTransport()
        hit = await call(make_gemini_client(t2, storage))
        assert hit.cache_hit and t2.calls == []

    async def test_different_prompts_do_not_share(
        self, make_gemini_client: Any, storage: Storage
    ) -> None:
        transport = FakeTransport(default=GOOD)
        client = make_gemini_client(transport, storage)
        await call(client, user_prompt="a")
        await call(client, user_prompt="b")
        await call(client, system_prompt="other")
        assert len(transport.calls) == 3 and await storage.count_cache() == 3

    async def test_schema_specific_isolation(
        self, make_gemini_client: Any, storage: Storage
    ) -> None:
        transport = FakeTransport(default=GOOD)
        client = make_gemini_client(transport, storage)
        await call(client)
        res = await call(client, response_schema=Other)
        assert res.cache_hit is False and len(transport.calls) == 2

    async def test_tier_models_are_separately_keyed(
        self, make_gemini_client: Any, storage: Storage
    ) -> None:
        transport = FakeTransport(default=GOOD)
        client = make_gemini_client(transport, storage)
        await call(client, "titan")
        res = await call(client, "mimas")
        assert not res.cache_hit and res.model_used == "gemini-3.1-flash-lite"

    async def test_bypass_forces_live_call_and_refreshes(
        self, make_gemini_client: Any, storage: Storage
    ) -> None:
        new = json.dumps({"verdict": "new", "score": 9})
        transport = FakeTransport({"gemini-helium": [GOOD, new]})
        client = make_gemini_client(transport, storage)
        await call(client)
        res = await call(client, bypass_cache=True)
        assert res.cache_hit is False and res.parsed_output["verdict"] == "new"
        assert len(transport.calls) == 2
        again = await call(client)
        assert again.cache_hit and again.parsed_output["verdict"] == "new"

    async def test_failed_requests_are_not_cached(
        self, make_gemini_client: Any, storage: Storage
    ) -> None:
        client = make_gemini_client(FakeTransport(default=E429), storage)
        with pytest.raises(LLMExhaustedError):
            await call(client)
        client = make_gemini_client(FakeTransport(default=ProviderError(401, "x")), storage)
        with pytest.raises(LLMPermanentError):
            await call(client)
        client = make_gemini_client(FakeTransport(default="not json"), storage)
        with pytest.raises(LLMValidationError):
            await call(client)
        assert await storage.count_cache() == 0

    async def test_cache_disabled_by_setting(
        self, settings: Settings, make_gemini_client: Any, storage: Storage
    ) -> None:
        off = settings.model_copy(update={"cache_enabled": False})
        transport = FakeTransport(default=GOOD)
        client = make_gemini_client(transport, storage, settings=off)
        await call(client)
        await call(client)
        assert len(transport.calls) == 2 and await storage.count_cache() == 0

    async def test_no_storage_means_no_cache(self, make_gemini_client: Any) -> None:
        transport = FakeTransport(default=GOOD)
        client = make_gemini_client(transport)
        await call(client)
        await call(client)
        assert len(transport.calls) == 2

    async def test_corrupt_or_invalid_cache_entry_is_ignored(
        self, make_gemini_client: Any, storage: Storage
    ) -> None:
        key = cache_key("gemini-helium", "sys", "usr", "Answer")
        await storage.put_cache(
            key, model="gemini-helium", tokens_in=1, tokens_out=1,
            response={"model_used": "x", "parsed_output": {"verdict": 1}, "raw_text": "",
                      "cost_usd": 0.0, "fallback_used": False},
        )  # fmt: skip
        transport = FakeTransport(default=GOOD)
        res = await call(make_gemini_client(transport, storage))
        assert res.cache_hit is False and len(transport.calls) == 1  # schema-invalid -> miss
        assert (await call(make_gemini_client(FakeTransport(), storage))).cache_hit  # repaired

    async def test_cached_result_is_validated_against_requested_schema(
        self, make_gemini_client: Any, storage: Storage
    ) -> None:
        key = cache_key("gemini-helium", "sys", "usr", "Answer")
        await storage.put_cache(
            key, model="gemini-helium", tokens_in=1, tokens_out=1, response={"garbage": True}
        )
        transport = FakeTransport(default=GOOD)
        res = await call(make_gemini_client(transport, storage))
        assert res.cache_hit is False

    async def test_concurrent_identical_requests_are_safe(
        self, make_gemini_client: Any, storage: Storage
    ) -> None:
        client = make_gemini_client(FakeTransport(default=GOOD), storage)
        results = await asyncio.gather(*(call(client) for _ in range(8)))
        assert all(r.parsed_output == {"verdict": "ok", "score": 3} for r in results)
        assert await storage.count_cache() == 1

    # ---- BYOK
    async def test_byok_key_used_for_that_request_only(
        self, make_gemini_client: Any, storage: Storage
    ) -> None:
        transport = FakeTransport(default=GOOD)
        client = make_gemini_client(transport, storage)
        await call(client, api_key_override="user-key-ZZZZ", bypass_cache=True)
        await call(client, user_prompt="second")
        assert [c["api_key"] for c in transport.calls] == ["user-key-ZZZZ", "env-key-AAAA"]
        assert client._settings.gemini_api_key == "env-key-AAAA"  # shared config not mutated

    async def test_byok_responses_are_never_persisted_or_shared(
        self, make_gemini_client: Any, storage: Storage
    ) -> None:
        transport = FakeTransport(default=GOOD)
        client = make_gemini_client(transport, storage)
        await call(client, api_key_override="key-one-1111")
        assert await storage.count_cache() == 0  # nothing persisted for BYOK
        await call(client, api_key_override="key-one-1111")
        assert len(transport.calls) == 2  # no hit even for the same BYOK key
        await call(client)  # env key populates the shared cache
        assert await storage.count_cache() == 1
        res = await call(client, api_key_override="key-two-2222")
        assert res.cache_hit is False  # BYOK never reads another credential's cached data
        assert [c["api_key"] for c in transport.calls][-1] == "key-two-2222"

    async def test_api_key_never_appears_in_cache_or_errors(
        self, make_gemini_client: Any, storage: Storage, tmp_db_path: str
    ) -> None:
        secret = "sk-very-secret-9999"
        client = make_gemini_client(FakeTransport(default=GOOD), storage)
        await call(client, api_key_override=secret)
        await call(client)
        bad = make_gemini_client(
            FakeTransport(default=ProviderError(400, f"invalid key {secret}")), storage
        )
        with pytest.raises(LLMPermanentError) as info:
            await call(bad, api_key_override=secret)
        assert secret not in str(info.value) and "[REDACTED]" in str(info.value)
        await storage.close()
        assert secret.encode() not in Path(tmp_db_path).read_bytes()
        wal = Path(tmp_db_path + "-wal")
        assert not wal.exists() or secret.encode() not in wal.read_bytes()

    async def test_env_key_used_when_no_override(self, make_gemini_client: Any) -> None:
        transport = FakeTransport(default=GOOD)
        await call(make_gemini_client(transport))
        assert transport.calls[0]["api_key"] == "env-key-AAAA"


# =========================================================================== #
# H. Structured JSON and repair
# =========================================================================== #
class TestStructuredOutput:
    async def test_valid_structured_response(self, make_gemini_client: Any) -> None:
        res = await call(make_gemini_client(FakeTransport(default=GOOD)))
        assert Answer.model_validate(res.parsed_output) == Answer(verdict="ok", score=3)

    async def test_extra_whitespace_json_is_accepted(self, make_gemini_client: Any) -> None:
        res = await call(make_gemini_client(FakeTransport(default=f"\n  {GOOD}\n")))
        assert res.parsed_output == {"verdict": "ok", "score": 3}

    async def test_successful_repair_after_malformed_json(self, make_gemini_client: Any) -> None:
        transport = FakeTransport({"gemini-helium": ['{"verdict": "ok", "sco', GOOD]})
        res = await call(make_gemini_client(transport))
        assert res.parsed_output == {"verdict": "ok", "score": 3}
        assert len(transport.calls) == 2

    async def test_successful_repair_after_schema_violation(self, make_gemini_client: Any) -> None:
        bad = json.dumps({"verdict": "ok", "score": "high"})
        transport = FakeTransport({"gemini-helium": [bad, GOOD]})
        res = await call(make_gemini_client(transport))
        assert res.parsed_output["score"] == 3 and len(transport.calls) == 2

    async def test_repair_prompt_carries_schema_and_feedback(self, make_gemini_client: Any) -> None:
        bad = json.dumps({"verdict": "ok", "score": "SECRET-INPUT-VALUE"})
        transport = FakeTransport({"gemini-helium": [bad, GOOD]})
        await call(make_gemini_client(transport))
        first, repair = transport.calls
        assert first["user_prompt"] == "usr"
        text = repair["user_prompt"]
        assert text.startswith("usr") and "score" in text and "valid integer" in text
        assert '"properties"' in text and "Answer" in text  # schema supplied
        assert bad in text  # previous output supplied
        assert "SECRET-INPUT-VALUE" in text.split("Previous response")[1]  # only as prior output
        assert (
            text.split("Validation problems:")[1]
            .split("Previous response")[0]
            .count("SECRET-INPUT-VALUE")
            == 0
        )  # error feedback never echoes raw input values
        assert repair["system_prompt"] == "sys"

    async def test_failure_after_repair_raises_with_exactly_one_repair(
        self, make_gemini_client: Any
    ) -> None:
        transport = FakeTransport(default="still not json")
        with pytest.raises(LLMValidationError):
            await call(make_gemini_client(transport))
        assert len(transport.calls) == 2

    async def test_second_validation_failure_with_schema_error(
        self, make_gemini_client: Any
    ) -> None:
        bad = json.dumps({"verdict": "ok"})
        transport = FakeTransport(default=bad)
        with pytest.raises(LLMValidationError, match="Answer"):
            await call(make_gemini_client(transport))
        assert len(transport.calls) == 2

    async def test_repair_tokens_and_cost_are_accumulated(self, make_gemini_client: Any) -> None:
        transport = FakeTransport(
            {"gemini-helium": [ProviderResponse("nope", 100, 10), ProviderResponse(GOOD, 300, 20)]}
        )
        res = await call(make_gemini_client(transport))
        assert (res.tokens_in, res.tokens_out) == (400, 30)
        assert res.cost_usd == pytest.approx(calculate_cost_usd("gemini-helium", 400, 30))

    async def test_repair_obeys_rate_limit_and_retry_policy(
        self, make_gemini_client: Any, fake_clock: FakeClock
    ) -> None:
        transport = FakeTransport({"gemini-helium": ["bad", E429, GOOD]})
        res = await call(make_gemini_client(transport))
        assert res.parsed_output == {"verdict": "ok", "score": 3}
        assert transport.models_called == ["gemini-helium"] * 3
        assert len(fake_clock.sleeps) == 1  # one backoff before the repair retry

    async def test_repair_that_falls_back_marks_fallback_used(
        self, make_gemini_client: Any
    ) -> None:
        transport = FakeTransport(
            {"gemini-helium": ["bad", E503, E503, E503], "gemini-4-hydrogen": [GOOD]}
        )
        res = await call(make_gemini_client(transport))
        assert res.model_used == "gemini-4-hydrogen" and res.fallback_used

    async def test_invalid_output_is_never_cached(
        self, make_gemini_client: Any, storage: Storage
    ) -> None:
        client = make_gemini_client(FakeTransport(default="{}"), storage)
        with pytest.raises(LLMValidationError):
            await call(client)
        assert await storage.count_cache() == 0

    async def test_repaired_result_is_cached_as_validated(
        self, make_gemini_client: Any, storage: Storage
    ) -> None:
        transport = FakeTransport({"gemini-helium": ["bad", GOOD]})
        client = make_gemini_client(transport, storage)
        await call(client)
        hit = await call(client)
        assert hit.cache_hit and hit.raw_text == GOOD and len(transport.calls) == 2


# =========================================================================== #
# MockLLMClient (reusable test double conforms to the base interface)
# =========================================================================== #
class TestMockLLMClient:
    async def test_conforms_and_returns_typed_results(self, mock_llm: MockLLMClient) -> None:
        assert isinstance(mock_llm, BaseLLMClient)
        mock_llm.script(Answer, {"verdict": "yes", "score": 1})
        res = await mock_llm.generate(
            tier="mimas", system_prompt="s", user_prompt="u", response_schema=Answer
        )
        assert res.parsed_output == {"verdict": "yes", "score": 1}
        assert res.model_used == "gemini-3.1-flash-lite" and res.latency_ms == 10.0
        assert res.tokens_in >= 1 and res.tokens_out >= 1 and res.cost_usd > 0

    async def test_scripts_are_per_schema_and_consumed_in_order(
        self, mock_llm: MockLLMClient
    ) -> None:
        mock_llm.script(Answer, {"verdict": "a", "score": 1}, {"verdict": "b", "score": 2})
        mock_llm.script("*", lambda s, u: {"verdict": f"{s}:{u}", "score": 0})
        kw: dict[str, Any] = dict(tier="titan", system_prompt="S", user_prompt="U")
        r1 = await mock_llm.generate(response_schema=Answer, **kw)
        r2 = await mock_llm.generate(response_schema=Answer, **kw)
        r3 = await mock_llm.generate(response_schema=Other, **kw)
        assert [r.parsed_output["verdict"] for r in (r1, r2, r3)] == ["a", "b", "S:U"]
        with pytest.raises(AssertionError):
            await mock_llm.generate(response_schema=Answer, **kw)

    async def test_simulated_429_and_503_fall_back(self, mock_llm: MockLLMClient) -> None:
        mock_llm.script(Answer, E429, E503, GOOD)
        res = await mock_llm.generate(
            tier="titan", system_prompt="s", user_prompt="u", response_schema=Answer
        )
        assert res.model_used == "gemini-3.8-flash" and res.fallback_used

    async def test_simulated_exhaustion_permanent_and_invalid(
        self, mock_llm: MockLLMClient
    ) -> None:
        kw: dict[str, Any] = dict(system_prompt="s", user_prompt="u", response_schema=Answer)
        mock_llm.script(Answer, E429, E429)
        with pytest.raises(LLMExhaustedError):
            await mock_llm.generate(tier="mimas", **kw)
        mock_llm.script(Answer, ProviderError(401, "bad key"))
        with pytest.raises(LLMPermanentError):
            await mock_llm.generate(tier="mimas", **kw)
        mock_llm.script(Answer, "{malformed", json.dumps({"verdict": 1, "score": 1}))
        with pytest.raises(LLMValidationError):
            await mock_llm.generate(tier="mimas", **kw)
        with pytest.raises(LLMValidationError):
            await mock_llm.generate(tier="mimas", **kw)

    async def test_cache_semantics(self, settings: Settings) -> None:
        mock = MockLLMClient(settings, cache=True)
        mock.script(Answer, {"verdict": "1", "score": 1}, {"verdict": "2", "score": 2},
                    {"verdict": "3", "score": 3})  # fmt: skip
        kw: dict[str, Any] = dict(
            tier="mimas", system_prompt="s", user_prompt="u", response_schema=Answer
        )
        first = await mock.generate(**kw)
        hit = await mock.generate(**kw)
        assert not first.cache_hit and hit.cache_hit and hit.parsed_output == first.parsed_output
        fresh = await mock.generate(bypass_cache=True, **kw)
        assert not fresh.cache_hit and fresh.parsed_output["verdict"] == "2"
        byok = await mock.generate(api_key_override="k", **kw)
        assert not byok.cache_hit and byok.parsed_output["verdict"] == "3"
        assert len(mock.calls) == 4

    async def test_rng_independent_determinism(self, settings: Settings) -> None:
        random.seed(1)
        a, b = MockLLMClient(settings), MockLLMClient(settings)
        for m in (a, b):
            m.script(Answer, {"verdict": "x", "score": 1})
        kw: dict[str, Any] = dict(
            tier="titan", system_prompt="s", user_prompt="u", response_schema=Answer
        )
        assert (await a.generate(**kw)) == (await b.generate(**kw))
