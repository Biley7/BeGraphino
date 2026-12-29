"""Centralized BeGraphino configuration (Pydantic Settings v2) and model pricing.

Pricing source: ``docs/00-PROJECT-CONTEXT.md`` section 7.1 (Standard Paid Tier USD per
1M tokens, as documented for the Pareto cost axis). These are *reference shadow costs*,
not free-tier billing (free tier is ``$0`` but prompts may be used to improve Google
products). Live per-project quotas and availability are unverified until tested.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

__all__ = [
    "GEMINI_3_8_FLASH_PROMO_END",
    "MODEL_PRICING_USD",
    "Settings",
    "UnknownModelError",
    "calculate_cost_usd",
    "get_settings",
]


class UnknownModelError(ValueError):
    """Raised when a model identifier has no entry in the pricing map."""


def _price(input_usd: float, output_usd: float) -> dict[str, float]:
    return {"input": input_usd, "output": output_usd}


# Standard Paid Tier reference prices, USD per 1,000,000 tokens (output includes thinking).
# ``gemini-3.8-flash`` is listed at its *standard* rate effective 2027-01-01; the promotional
# rate ($0.75 / $3.75) applies through 2026-12-31 and is selected via ``on_date``.
MODEL_PRICING_USD: dict[str, dict[str, float]] = {
    "gemini-helium": _price(1.50, 7.50),
    "gemini-4-hydrogen": _price(1.50, 7.50),
    "gemini-3.8-flash": _price(1.50, 7.50),
    "gemini-3.1-flash-lite": _price(0.25, 1.50),
    "gemini-3.5-flash-lite": _price(0.30, 2.50),
}

GEMINI_3_8_FLASH_PROMO_END = date(2026, 12, 31)
_PROMO_PRICING_USD: dict[str, dict[str, float]] = {
    "gemini-3.8-flash": _price(0.75, 3.75),
}

_TOKENS_PER_PRICE_UNIT = 1_000_000


def calculate_cost_usd(
    model: str,
    tokens_in: int,
    tokens_out: int,
    *,
    on_date: date | None = None,
) -> float:
    """Return the USD shadow cost of a call.

    ``on_date`` selects promotional pricing (only ``gemini-3.8-flash`` through
    2026-12-31). When omitted, the standard rate is used, which keeps results
    deterministic regardless of wall-clock time.

    Raises:
        UnknownModelError: model has no configured price (never silently ``0.0``).
        ValueError: a token count is negative.
    """
    if tokens_in < 0 or tokens_out < 0:
        raise ValueError("token counts must be non-negative")
    pricing = MODEL_PRICING_USD.get(model)
    if pricing is None:
        raise UnknownModelError(f"no pricing configured for model {model!r}")
    if on_date is not None and on_date <= GEMINI_3_8_FLASH_PROMO_END:
        pricing = _PROMO_PRICING_USD.get(model, pricing)
    return (tokens_in * pricing["input"] + tokens_out * pricing["output"]) / _TOKENS_PER_PRICE_UNIT


class Settings(BaseSettings):
    """Runtime settings. Env vars are case-insensitive; ``.env`` is honoured."""

    model_config = SettingsConfigDict(
        env_file=(".env", str(Path(__file__).resolve().parent.parent / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    gemini_api_key: str = Field(default="", repr=False)

    titan_primary_model: str = "gemini-helium"
    titan_fallback_model: str = "gemini-4-hydrogen"
    titan_tertiary_model: str = "gemini-3.8-flash"
    mimas_primary_model: str = "gemini-3.1-flash-lite"
    mimas_fallback_model: str = "gemini-3.5-flash-lite"

    titan_rpm: int = Field(default=4, ge=1)
    mimas_rpm: int = Field(default=12, ge=1)

    sqlite_db_path: str = "./begraphino.db"
    sqlite_busy_timeout_ms: int = Field(default=5000, ge=0)
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )

    cache_enabled: bool = True
    llm_max_attempts_per_model: int = Field(default=3, ge=1)
    llm_backoff_base_seconds: float = Field(default=1.0, ge=0)
    llm_backoff_max_seconds: float = Field(default=30.0, ge=0)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors(cls, value: Any) -> Any:
        """Accept a JSON list, a comma-separated string, or a list."""
        if isinstance(value, str):
            text = value.strip()
            if not text:
                return []
            if text.startswith("["):
                return json.loads(text)
            return [part.strip() for part in text.split(",") if part.strip()]
        return value


def get_settings() -> Settings:
    """Build a fresh ``Settings`` (no hidden global; callers may cache)."""
    return Settings()
