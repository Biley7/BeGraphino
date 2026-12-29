"""Resilient LLM access: abstraction, Gemini transport, rate limiting, cascade, cache.

Every LLM call in BeGraphino goes through a :class:`BaseLLMClient`. The concrete
:class:`GeminiLLMClient` composes four independent, injectable parts:

* a provider **transport** (:class:`GeminiTransport` wraps ``google-genai``; tests inject fakes),
* a per-model sliding-window **request-per-minute** limiter,
* the Titan / Mimas **fallback cascade** with jittered exponential backoff,
* an optional SQLite **prompt cache** (``llm_cache`` table).

Error policy (see :func:`classify_error`):
``429``/``503`` retry with backoff, then fall through to the next model; ``404`` (model not
available to this key) skips straight to the next model; everything else (auth, invalid
request, schema errors) raises :class:`LLMPermanentError` immediately.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import random
import time
from abc import ABC, abstractmethod
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal, Protocol

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, ValidationError

from .config import Settings, UnknownModelError, calculate_cost_usd
from .contracts import LLMCallResult, ModelTier
from .storage import Storage

__all__ = [
    "BaseLLMClient",
    "GeminiLLMClient",
    "GeminiTransport",
    "LLMError",
    "LLMExhaustedError",
    "LLMPermanentError",
    "LLMTransport",
    "LLMValidationError",
    "ProviderError",
    "ProviderResponse",
    "RequestRateLimiter",
    "build_cascades",
    "cache_key",
    "classify_error",
]

logger = logging.getLogger(__name__)

TRANSIENT_STATUS = frozenset({429, 503})
MODEL_UNAVAILABLE_STATUS = frozenset({404})
_REPAIR_PREVIOUS_CHARS = 2000


# --------------------------------------------------------------------------- #
# Errors and provider-neutral types
# --------------------------------------------------------------------------- #
class LLMError(Exception):
    """Base class for LLM client failures."""


class LLMPermanentError(LLMError):
    """Non-retryable failure (auth, invalid request, unsupported schema, ...)."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class LLMExhaustedError(LLMError):
    """Every eligible model failed with transient / unavailable errors."""

    def __init__(self, attempts: list[str]) -> None:
        super().__init__("all models in the cascade failed: " + "; ".join(attempts))
        self.attempts = attempts


class LLMValidationError(LLMError):
    """Output still failed schema validation after the single repair attempt."""


class ProviderError(Exception):
    """Transport-level failure normalised from any SDK."""

    def __init__(
        self, status_code: int | None, message: str, retry_after: float | None = None
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.retry_after = retry_after


@dataclass(frozen=True)
class ProviderResponse:
    """Raw provider reply. ``None`` token counts mean the provider reported no usage."""

    text: str
    tokens_in: int | None = None
    tokens_out: int | None = None


class LLMTransport(Protocol):
    async def generate(
        self,
        *,
        model: str,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[BaseModel],
        api_key: str,
    ) -> ProviderResponse: ...


ErrorKind = Literal["transient", "model_unavailable", "permanent"]


def classify_error(error: ProviderError) -> ErrorKind:
    if error.status_code in TRANSIENT_STATUS:
        return "transient"
    if error.status_code in MODEL_UNAVAILABLE_STATUS:
        return "model_unavailable"
    return "permanent"


# --------------------------------------------------------------------------- #
# Abstraction
# --------------------------------------------------------------------------- #
class BaseLLMClient(ABC):
    """Stable interface for compiler / runtime modules (SDK-independent)."""

    @abstractmethod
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
        """Run one structured generation.

        ``tier`` selects the cascade (``"titan"`` or ``"mimas"``); ``model`` optionally starts
        the cascade at a specific member. ``parsed_output`` of the result is the validated
        ``response_schema`` instance dumped to a JSON-compatible dict.
        """


# --------------------------------------------------------------------------- #
# Configuration helpers
# --------------------------------------------------------------------------- #
def build_cascades(settings: Settings) -> dict[str, list[str]]:
    """Exact ordered cascades. Titan ends on the Flash-Lite models; Mimas never reaches Titan."""
    titan = [
        settings.titan_primary_model,
        settings.titan_fallback_model,
        settings.titan_tertiary_model,
        settings.mimas_fallback_model,
        settings.mimas_primary_model,
    ]
    mimas = [settings.mimas_primary_model, settings.mimas_fallback_model]
    return {"titan": list(dict.fromkeys(titan)), "mimas": list(dict.fromkeys(mimas))}


def cache_key(model: str, system_prompt: str, user_prompt: str, schema_name: str) -> str:
    """Canonical key: ``SHA256(model + system_prompt + user_prompt + schema_name)``."""
    return hashlib.sha256(
        (model + system_prompt + user_prompt + schema_name).encode("utf-8")
    ).hexdigest()


def _redact(text: str, secret: str) -> str:
    return text.replace(secret, "[REDACTED]") if secret else text


# --------------------------------------------------------------------------- #
# Rate limiting
# --------------------------------------------------------------------------- #
class RequestRateLimiter:
    """Sliding-window limiter: at most ``rpm`` requests in any ``window`` seconds.

    Limits *requests per minute* (not tokens). A strict sliding window is used instead of a
    refilling bucket so a burst can never exceed ``rpm`` within one minute. Acquisition is
    FIFO and serialized by a lock; the clock and sleep are injectable for deterministic tests.
    """

    def __init__(
        self,
        rpm: int,
        *,
        window: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if rpm < 1:
            raise ValueError("rpm must be >= 1")
        self.rpm = rpm
        self._window = window
        self._clock = clock
        self._sleep = sleep
        self._stamps: deque[float] = deque()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            while True:
                now = self._clock()
                while self._stamps and now - self._stamps[0] >= self._window:
                    self._stamps.popleft()
                if len(self._stamps) < self.rpm:
                    self._stamps.append(now)
                    return
                await self._sleep(self._stamps[0] + self._window - now)


# --------------------------------------------------------------------------- #
# Gemini transport
# --------------------------------------------------------------------------- #
def _retry_after_seconds(error: genai_errors.APIError) -> float | None:
    headers = getattr(getattr(error, "response", None), "headers", None)
    if headers is not None:
        try:
            value = headers.get("retry-after")
            if value is not None:
                return float(value)
        except (TypeError, ValueError):
            pass
    details = error.details if isinstance(error.details, dict) else {}
    for item in (details.get("error") or {}).get("details", []) or []:
        delay = item.get("retryDelay") if isinstance(item, dict) else None
        if isinstance(delay, str) and delay.endswith("s"):
            try:
                return float(delay[:-1])
            except ValueError:
                pass
    return None


class GeminiTransport:
    """``google-genai`` adapter. A fresh SDK client is built per call, so a BYOK key never
    touches shared state."""

    async def generate(
        self,
        *,
        model: str,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[BaseModel],
        api_key: str,
    ) -> ProviderResponse:
        if not api_key:
            raise ProviderError(401, "no Gemini API key configured")
        client = genai.Client(api_key=api_key)
        try:
            response = await client.aio.models.generate_content(
                model=model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    response_mime_type="application/json",
                    response_json_schema=response_schema.model_json_schema(),
                ),
            )
        except genai_errors.APIError as exc:
            message = _redact(str(exc.message or exc.status or "provider error"), api_key)
            raise ProviderError(exc.code, message, _retry_after_seconds(exc)) from None
        finally:
            await client.aio.aclose()
        usage = response.usage_metadata
        tokens_in = tokens_out = None
        if usage is not None:
            tokens_in = usage.prompt_token_count
            if usage.candidates_token_count is not None or usage.thoughts_token_count is not None:
                # Thinking tokens are billed at the output rate.
                tokens_out = (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)
        return ProviderResponse(
            text=response.text or "", tokens_in=tokens_in, tokens_out=tokens_out
        )


# --------------------------------------------------------------------------- #
# Gemini client
# --------------------------------------------------------------------------- #
@dataclass
class _Attempt:
    response: ProviderResponse
    model: str
    index: int


class GeminiLLMClient(BaseLLMClient):
    def __init__(
        self,
        settings: Settings,
        *,
        storage: Storage | None = None,
        transport: LLMTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        rng: random.Random | None = None,
        perf_counter: Callable[[], float] = time.perf_counter,
    ) -> None:
        self._settings = settings
        self._storage = storage
        self._transport: LLMTransport = transport or GeminiTransport()
        self._clock = clock
        self._sleep = sleep
        self._rng = rng or random.Random()
        self._perf = perf_counter
        self._cascades = build_cascades(settings)
        self._titan_models = {
            settings.titan_primary_model,
            settings.titan_fallback_model,
            settings.titan_tertiary_model,
        }
        self._limiters: dict[str, RequestRateLimiter] = {}

    # -------------------------------------------------------------- helpers
    @property
    def cascades(self) -> dict[str, list[str]]:
        return {tier: list(chain) for tier, chain in self._cascades.items()}

    def rpm_for_model(self, model: str) -> int:
        return self._settings.titan_rpm if model in self._titan_models else self._settings.mimas_rpm

    def limiter_for(self, model: str) -> RequestRateLimiter:
        limiter = self._limiters.get(model)
        if limiter is None:
            limiter = RequestRateLimiter(
                self.rpm_for_model(model), clock=self._clock, sleep=self._sleep
            )
            self._limiters[model] = limiter
        return limiter

    def _backoff_delay(self, attempt: int, retry_after: float | None) -> float:
        cfg = self._settings
        ceiling = min(cfg.llm_backoff_max_seconds, cfg.llm_backoff_base_seconds * 2**attempt)
        delay = ceiling * (0.5 + 0.5 * self._rng.random())  # jitter in [0.5x, 1.0x]
        if retry_after is not None:
            delay = max(delay, min(retry_after, cfg.llm_backoff_max_seconds))
        return delay

    def _cost(self, model: str, tokens_in: int, tokens_out: int) -> float:
        try:
            return calculate_cost_usd(model, tokens_in, tokens_out)
        except UnknownModelError:
            logger.warning("no pricing for model %s; cost_usd recorded as 0.0", model)
            return 0.0

    # -------------------------------------------------------------- cascade
    async def _call_cascade(
        self,
        chain: list[str],
        start: int,
        *,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[BaseModel],
        api_key: str,
    ) -> _Attempt:
        failures: list[str] = []
        attempts = self._settings.llm_max_attempts_per_model
        for index in range(start, len(chain)):
            model = chain[index]
            for attempt in range(attempts):
                await self.limiter_for(model).acquire()
                try:
                    response = await self._transport.generate(
                        model=model,
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        response_schema=response_schema,
                        api_key=api_key,
                    )
                except ProviderError as exc:
                    message = _redact(exc.message, api_key)
                    kind = classify_error(exc)
                    if kind == "permanent":
                        raise LLMPermanentError(
                            f"{model}: HTTP {exc.status_code}: {message}", exc.status_code
                        ) from None
                    failures.append(f"{model}: HTTP {exc.status_code} ({kind})")
                    logger.warning("llm %s on %s (attempt %d)", kind, model, attempt + 1)
                    if kind == "model_unavailable":
                        break
                    if attempt + 1 < attempts:
                        await self._sleep(self._backoff_delay(attempt, exc.retry_after))
                    continue
                except Exception as exc:
                    raise LLMPermanentError(
                        f"{model}: unexpected {type(exc).__name__}: {_redact(str(exc), api_key)}"
                    ) from None
                return _Attempt(response, model, index)
        raise LLMExhaustedError(failures)

    # -------------------------------------------------------------- repair prompt
    @staticmethod
    def _repair_prompt(
        user_prompt: str, previous: str, error: ValidationError, schema: type[BaseModel]
    ) -> str:
        problems = "\n".join(
            f"- {'.'.join(str(p) for p in e['loc']) or '<root>'}: {e['msg']} ({e['type']})"
            for e in error.errors(include_url=False, include_context=False, include_input=False)
        )
        return (
            f"{user_prompt}\n\n---\nYour previous response did not satisfy the required JSON "
            f"schema.\nValidation problems:\n{problems}\n\nPrevious response (truncated):\n"
            f"{previous[:_REPAIR_PREVIOUS_CHARS]}\n\nRequired JSON schema:\n"
            f"{json.dumps(schema.model_json_schema(), sort_keys=True)}\n\n"
            "Return ONLY corrected JSON that satisfies the schema."
        )

    # -------------------------------------------------------------- cache
    async def _cache_lookup(
        self, key: str, tier: ModelTier, schema: type[BaseModel], started: float
    ) -> LLMCallResult | None:
        assert self._storage is not None
        row = await self._storage.get_cache(key)
        if row is None:
            return None
        try:
            payload = row["response"]
            parsed = schema.model_validate(payload["parsed_output"]).model_dump(mode="json")
            return LLMCallResult(
                model_used=str(payload["model_used"]),
                tier=tier,
                parsed_output=parsed,
                raw_text=str(payload["raw_text"]),
                tokens_in=int(row["tokens_in"]),
                tokens_out=int(row["tokens_out"]),
                cost_usd=float(payload["cost_usd"]),
                latency_ms=(self._perf() - started) * 1000.0,
                cache_hit=True,
                fallback_used=bool(payload["fallback_used"]),
            )
        except (KeyError, TypeError, ValueError):
            logger.warning("discarding invalid llm_cache entry")
            return None

    # -------------------------------------------------------------- public API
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
        start = 0
        if model is not None:
            if model not in chain:
                raise ValueError(f"model {model!r} is not in the {tier} cascade")
            start = chain.index(model)
        primary = chain[start]
        schema_name = response_schema.__name__
        started = self._perf()

        # Persistent cache is skipped entirely for BYOK requests (no credential-derived
        # cache namespace is ever persisted, so private responses cannot cross keys).
        use_cache = (
            self._settings.cache_enabled and self._storage is not None and api_key_override is None
        )
        key = cache_key(primary, system_prompt, user_prompt, schema_name)
        if use_cache and not bypass_cache:
            hit = await self._cache_lookup(key, tier, response_schema, started)
            if hit is not None:
                return hit

        api_key = api_key_override or self._settings.gemini_api_key
        first = await self._call_cascade(
            chain,
            start,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_schema=response_schema,
            api_key=api_key,
        )
        total_in = first.response.tokens_in or 0
        total_out = first.response.tokens_out or 0
        cost = self._cost(first.model, total_in, total_out)
        final = first
        fallback_used = first.index > start

        try:
            validated = response_schema.model_validate_json(first.response.text)
        except ValidationError as exc:
            # Exactly one repair attempt, through the same limiter / retry / cascade path.
            repair = await self._call_cascade(
                chain,
                first.index,
                system_prompt=system_prompt,
                user_prompt=self._repair_prompt(
                    user_prompt, first.response.text, exc, response_schema
                ),
                response_schema=response_schema,
                api_key=api_key,
            )
            total_in += repair.response.tokens_in or 0
            total_out += repair.response.tokens_out or 0
            cost += self._cost(
                repair.model, repair.response.tokens_in or 0, repair.response.tokens_out or 0
            )
            final = repair
            fallback_used = fallback_used or repair.index > start
            try:
                validated = response_schema.model_validate_json(repair.response.text)
            except ValidationError as exc2:
                raise LLMValidationError(
                    f"{schema_name}: response invalid after one repair attempt "
                    f"({exc2.error_count()} errors)"
                ) from None

        parsed = validated.model_dump(mode="json")
        result = LLMCallResult(
            model_used=final.model,
            tier=tier,
            parsed_output=parsed,
            raw_text=final.response.text,
            tokens_in=total_in,
            tokens_out=total_out,
            cost_usd=cost,
            latency_ms=(self._perf() - started) * 1000.0,
            cache_hit=False,
            fallback_used=fallback_used,
        )
        if use_cache:
            assert self._storage is not None
            await self._storage.put_cache(
                key,
                model=final.model,
                response={
                    "model_used": final.model,
                    "parsed_output": parsed,
                    "raw_text": final.response.text,
                    "cost_usd": cost,
                    "fallback_used": fallback_used,
                },
                tokens_in=total_in,
                tokens_out=total_out,
            )
        return result
