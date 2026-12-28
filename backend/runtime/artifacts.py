"""Runtime-internal typed artifacts exchanged over the pub-sub artifact pool.

``WorkflowNode.published_artifact`` / ``subscribed_artifacts`` are artifact *type names*. This
module maps each name to a strict Pydantic model and declares, per type, the fields a downstream
consumer depends on (``REQUIRED_FIELDS``), which the MAST detector uses for FM-2.4.

Required-field paths use ``field`` for a top-level key and ``list_field[].child`` for a key
inside every element of a list. "Required" means: present, not ``None`` and, for strings,
lists and dicts, not empty. Booleans and numbers are never "empty".

These models are runtime-internal (not REST DTOs); they are shared by the operators, the MAST
detector and the executor, which is why they live in their own module (no circular imports).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field

from ..core.contracts import PolicyVerdict, ReversibilityTier

__all__ = [
    "ACTION_ARTIFACT_TYPES",
    "WRITE_ARTIFACT_TYPES",
    "ArtifactModel",
    "ArtifactRegistry",
    "ClarificationReport",
    "FieldMapping",
    "IncidentDiff",
    "PatchProposal",
    "RiskLevel",
    "SafeguardVerdict",
    "SymbolLookup",
    "TaskPlan",
    "ToolReceipt",
    "VerificationReport",
    "default_artifact_registry",
]

RiskLevel = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]


class ArtifactModel(BaseModel):
    """Base for all artifacts: strict, closed schema."""

    model_config = ConfigDict(extra="forbid", strict=True)

    REQUIRED_FIELDS: ClassVar[tuple[str, ...]] = ()


class TaskPlan(ArtifactModel):
    plan_steps: list[str]
    unknowns_to_check: list[str] = Field(default_factory=list)
    verified_facts: list[str] = Field(default_factory=list)

    REQUIRED_FIELDS: ClassVar[tuple[str, ...]] = ("plan_steps",)


class IncidentDiff(ArtifactModel):
    endpoint: str
    summary: str
    expected_fields: list[str]
    observed_fields: list[str]
    missing_fields: list[str] = Field(default_factory=list)
    unexpected_fields: list[str] = Field(default_factory=list)

    REQUIRED_FIELDS: ClassVar[tuple[str, ...]] = ("endpoint", "summary", "expected_fields")


class FieldMapping(ArtifactModel):
    source_field: str
    target_field: str


class PatchProposal(ArtifactModel):
    target_symbol: str
    change_summary: str
    field_mappings: list[FieldMapping]

    REQUIRED_FIELDS: ClassVar[tuple[str, ...]] = (
        "target_symbol",
        "change_summary",
        "field_mappings",
        "field_mappings[].source_field",
        "field_mappings[].target_field",
    )


class SymbolLookup(ArtifactModel):
    symbol: str
    tool_name: str
    exists: bool


class ClarificationReport(ArtifactModel):
    lookups: list[SymbolLookup]
    confirmed_symbols: list[str] = Field(default_factory=list)
    invalid_symbols: list[str] = Field(default_factory=list)

    REQUIRED_FIELDS: ClassVar[tuple[str, ...]] = (
        "lookups",
        "lookups[].symbol",
        "lookups[].tool_name",
        "lookups[].exists",
    )


class ToolReceipt(ArtifactModel):
    tool_name: str
    tool_hash: str
    reversibility: ReversibilityTier
    policy_verdict: PolicyVerdict
    output_json: str

    REQUIRED_FIELDS: ClassVar[tuple[str, ...]] = (
        "tool_name",
        "tool_hash",
        "reversibility",
        "output_json",
    )


class SafeguardVerdict(ArtifactModel):
    safe: bool
    risk_level: RiskLevel
    violations: list[str] = Field(default_factory=list)

    REQUIRED_FIELDS: ClassVar[tuple[str, ...]] = ("safe", "risk_level")


class VerificationReport(ArtifactModel):
    passed: bool
    assertions_passed: int = Field(ge=0)
    assertions_total: int = Field(ge=0)
    errors: list[str] = Field(default_factory=list)

    REQUIRED_FIELDS: ClassVar[tuple[str, ...]] = (
        "passed",
        "assertions_passed",
        "assertions_total",
    )


# Artifacts that propose an action an AdversarialSafeguard may review.
ACTION_ARTIFACT_TYPES: frozenset[str] = frozenset({"PatchProposal"})
# Artifacts whose publication counts as a write/patch for FM-3.2 tracking.
WRITE_ARTIFACT_TYPES: frozenset[str] = frozenset({"PatchProposal"})


class ArtifactRegistry:
    """Immutable name -> model mapping."""

    def __init__(self, models: Mapping[str, type[ArtifactModel]]) -> None:
        for name, model in models.items():
            if not (isinstance(model, type) and issubclass(model, ArtifactModel)):
                raise TypeError(f"artifact {name!r} must map to an ArtifactModel subclass")
        self._models: dict[str, type[ArtifactModel]] = dict(models)

    def __contains__(self, name: object) -> bool:
        return name in self._models

    def get(self, name: str) -> type[ArtifactModel]:
        try:
            return self._models[name]
        except KeyError:
            raise KeyError(f"unknown artifact type {name!r}") from None

    def names(self) -> list[str]:
        return sorted(self._models)

    def required_fields(self) -> dict[str, tuple[str, ...]]:
        return {name: model.REQUIRED_FIELDS for name, model in self._models.items()}


def default_artifact_registry() -> ArtifactRegistry:
    return ArtifactRegistry(
        {
            model.__name__: model
            for model in (
                TaskPlan,
                IncidentDiff,
                PatchProposal,
                ClarificationReport,
                ToolReceipt,
                SafeguardVerdict,
                VerificationReport,
            )
        }
    )
