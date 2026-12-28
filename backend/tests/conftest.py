"""Deterministic fixtures for Thread 1 tests. No fixture touches the network."""

from __future__ import annotations

import random
import sys
from collections import deque
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from pydantic import BaseModel, ValidationError

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:  # allow `pytest backend/tests/...` from the repo root
    sys.path.insert(0, str(_REPO_ROOT))

from backend.core.config import Settings, calculate_cost_usd  # noqa: E402
from backend.core.contracts import LLMCallResult, ModelTier  # noqa: E402
from backend.core.event_bus import EventBus  # noqa: E402
from backend.core.llm_client import (  # noqa: E402
    BaseLLMClient,
    GeminiLLMClient,
    LLMExhaustedError,
    LLMPermanentError,
    LLMValidationError,
    ProviderError,
    ProviderResponse,
    build_cascades,
    cache_key,
    classify_error,
)
from backend.core.storage import Storage  # noqa: E402


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--run-live", action="store_true", default=False, help="allow real Gemini API tests"
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--run-live"):
        return
    skip = pytest.mark.skip(reason="live Gemini test; pass --run-live")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)


# --------------------------------------------------------------------------- #
# Settings / storage / bus
# --------------------------------------------------------------------------- #
@pytest.fixture
def tmp_db_path(tmp_path: Path) -> str:
    return str(tmp_path / "test.db")


@pytest.fixture
def settings(tmp_db_path: str) -> Settings:
    """Isolated settings: ignores the developer's .env and process environment."""
    return Settings(
        _env_file=None,
        sqlite_db_path=tmp_db_path,
        gemini_api_key="env-key-AAAA",
        llm_backoff_base_seconds=1.0,
        llm_backoff_max_seconds=8.0,
    )  # type: ignore[call-arg]


@pytest_asyncio.fixture
async def storage(settings: Settings) -> AsyncIterator[Storage]:
    store = Storage(settings.sqlite_db_path, busy_timeout_ms=settings.sqlite_busy_timeout_ms)
    await store.connect()
    try:
        yield store
    finally:
        await store.close()


@pytest.fixture
def event_bus() -> EventBus:
    return EventBus(history_size=50, run_history_size=50, queue_size=16)


# --------------------------------------------------------------------------- #
# Fake time
# --------------------------------------------------------------------------- #
class FakeClock:
    """Monotonic clock whose ``sleep`` advances time instantly and records requests."""

    def __init__(self, start: float = 1000.0) -> None:
        self.now = start
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += max(0.0, seconds)


@pytest.fixture
def fake_clock() -> FakeClock:
    return FakeClock()


# --------------------------------------------------------------------------- #
# Provider-level fake (exercises GeminiLLMClient routing / retry / repair for real)
# --------------------------------------------------------------------------- #
Outcome = str | ProviderError | ProviderResponse | Exception


class FakeTransport:
    """Scripted ``LLMTransport``. ``plan`` maps model -> queue of outcomes."""

    def __init__(
        self, plan: dict[str, list[Outcome]] | None = None, default: Outcome | None = None
    ) -> None:
        self.plan: dict[str, deque[Outcome]] = {m: deque(v) for m, v in (plan or {}).items()}
        self.default = default
        self.calls: list[dict[str, Any]] = []

    async def generate(
        self,
        *,
        model: str,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[BaseModel],
        api_key: str,
    ) -> ProviderResponse:
        self.calls.append(
            {
                "model": model,
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "schema": response_schema.__name__,
                "api_key": api_key,
            }
        )
        queue = self.plan.get(model)
        outcome = queue.popleft() if queue else self.default
        if outcome is None:
            raise AssertionError(f"unscripted call to {model}")
        if isinstance(outcome, ProviderResponse):
            return outcome
        if isinstance(outcome, str):
            return ProviderResponse(text=outcome, tokens_in=100, tokens_out=50)
        raise outcome

    @property
    def models_called(self) -> list[str]:
        return [c["model"] for c in self.calls]


@pytest.fixture
def make_gemini_client(settings: Settings, fake_clock: FakeClock) -> Callable[..., GeminiLLMClient]:
    def factory(
        transport: FakeTransport, storage: Storage | None = None, **overrides: Any
    ) -> GeminiLLMClient:
        return GeminiLLMClient(
            overrides.pop("settings", settings),
            storage=storage,
            transport=transport,
            clock=fake_clock,
            sleep=fake_clock.sleep,
            rng=random.Random(1234),
            perf_counter=fake_clock,
            **overrides,
        )

    return factory


# --------------------------------------------------------------------------- #
# MockLLMClient: a BaseLLMClient for modules *above* the LLM layer
# --------------------------------------------------------------------------- #
class MockLLMClient(BaseLLMClient):
    """Scripted, network-free ``BaseLLMClient``.

    Script steps are consumed per schema name (falling back to ``"*"``):

    * ``dict`` / ``BaseModel``  -> valid structured success on the current model.
    * ``str``                   -> raw model text; validated against the requested schema
                                   (malformed JSON / schema mismatch -> ``LLMValidationError``).
    * ``ProviderError``         -> 429/503 advance to the next model in the tier cascade
                                   (fallback); other statuses raise ``LLMPermanentError``.
    * callable ``(system, user) -> dict`` -> computed success (role-dependent replies).

    Token usage and latency are deterministic functions of the prompt/response sizes.
    An in-memory cache honours ``bypass_cache`` and is skipped for BYOK requests.
    """

    LATENCY_MS = 10.0

    def __init__(self, settings: Settings, *, cache: bool = False) -> None:
        self._settings = settings
        self._cascades = build_cascades(settings)
        self._scripts: dict[str, deque[Any]] = {}
        self._cache: dict[str, LLMCallResult] | None = {} if cache else None
        self.calls: list[dict[str, Any]] = []

    def script(self, schema: type[BaseModel] | str, *steps: Any) -> MockLLMClient:
        name = schema if isinstance(schema, str) else schema.__name__
        self._scripts.setdefault(name, deque()).extend(steps)
        return self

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
    ) -> LLMCallResult:
        chain = self._cascades.get(tier)
        if chain is None:
            raise ValueError(f"tier {tier!r} has no LLM cascade")
        start = chain.index(model) if model is not None else 0
        name = response_schema.__name__
        key = cache_key(chain[start], system_prompt, user_prompt, name)
        self.calls.append(
            {"tier": tier, "schema": name, "user_prompt": user_prompt, "key": key,
             "api_key_override": api_key_override, "bypass_cache": bypass_cache}
        )  # fmt: skip
        cacheable = self._cache is not None and api_key_override is None
        if cacheable and not bypass_cache and key in self._cache:  # type: ignore[operator]
            return self._cache[key].model_copy(update={"cache_hit": True})  # type: ignore[index]

        index = start
        while True:
            queue = self._scripts.get(name) or self._scripts.get("*")
            if not queue:
                raise AssertionError(f"MockLLMClient: no scripted step for {name}")
            step = queue.popleft()
            if isinstance(step, ProviderError):
                if step.status_code in (429, 503) and index + 1 < len(chain):
                    index += 1
                    continue
                if step.status_code in (429, 503):
                    raise LLMExhaustedError([f"{chain[index]}: HTTP {step.status_code}"])
                raise LLMPermanentError(step.message, step.status_code)
            break

        if callable(step) and not isinstance(step, (str, dict, BaseModel)):
            step = step(system_prompt, user_prompt)
        if isinstance(step, BaseModel):
            raw = step.model_dump_json()
        elif isinstance(step, dict):
            import json

            raw = json.dumps(step, sort_keys=True)
        else:
            raw = str(step)
        try:
            parsed = response_schema.model_validate_json(raw).model_dump(mode="json")
        except ValidationError as exc:
            raise LLMValidationError(
                f"{name}: invalid scripted output ({exc.error_count()})"
            ) from None

        used = chain[index]
        tokens_in = max(1, (len(system_prompt) + len(user_prompt)) // 4)
        tokens_out = max(1, len(raw) // 4)
        result = LLMCallResult(
            model_used=used,
            tier=tier,
            parsed_output=parsed,
            raw_text=raw,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=calculate_cost_usd(used, tokens_in, tokens_out),
            latency_ms=self.LATENCY_MS,
            cache_hit=False,
            fallback_used=index > start,
        )
        if cacheable:
            self._cache[key] = result  # type: ignore[index]
        return result


@pytest.fixture
def mock_llm(settings: Settings) -> MockLLMClient:
    return MockLLMClient(settings)


__all__ = ["FakeClock", "FakeTransport", "MockLLMClient", "classify_error"]
