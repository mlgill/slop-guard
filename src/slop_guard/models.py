"""Typed payloads and result models for slop-guard."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal, NotRequired, TypeAlias

from typing_extensions import TypedDict

Counts: TypeAlias = dict[str, int]
BandLabel: TypeAlias = Literal["clean", "light", "moderate", "heavy", "saturated"]


class ViolationPayload(TypedDict):
    """Structured violation payload returned to CLI and MCP consumers.

    The optional ``category`` field appears only when the active pipeline
    includes rules tagged with a non-default category (i.e. when the
    writing-quality preset is loaded alongside or instead of the default).

    ``None`` is part of the type because FastMCP builds a pydantic model from
    this TypedDict and fills absent ``NotRequired`` keys with ``None`` when it
    dumps the tool result. The MCP server then validates that dump against the
    schema generated from these annotations, so a bare ``NotRequired[str]``
    rejects every default-preset call. The analyzer still omits the key.
    """

    type: Literal["Violation"]
    rule: str
    match: str
    context: str
    penalty: int
    start: int
    end: int
    category: NotRequired[str | None]


class AnalysisPayload(TypedDict):
    """Structured analyzer result produced by the core analyzer.

    The optional ``category_counts`` field appears only when the active
    pipeline includes rules tagged with a non-default category. It admits
    ``None`` for the same reason ``ViolationPayload.category`` does.
    """

    score: int
    band: BandLabel
    word_count: int
    violations: list[ViolationPayload]
    counts: Counts
    total_penalty: int
    weighted_sum: float
    density: float
    advice: list[str]
    category_counts: NotRequired[Counts | None]
    review_requirements: list["ReviewRequirementPayload"]
    profile: NotRequired[str | None]


class ReviewCriterionPayload(TypedDict):
    """One contextual writing criterion for the caller to assess."""

    key: str
    instruction: str


class ReviewRequirementPayload(TypedDict):
    """Pending semantic assessment, independent of the deterministic score."""

    type: Literal["ReviewRequirement"]
    rule: str
    reason: str
    criteria: list[ReviewCriterionPayload]


@dataclass(frozen=True)
class ReviewRequirement:
    """Contextual review guidance adapted from upstream PR 125 under MIT."""

    rule: str
    reason: str
    criteria: tuple[ReviewCriterionPayload, ...]

    def to_payload(self) -> ReviewRequirementPayload:
        """Serialize pending guidance without implying completed review."""
        return {
            "type": "ReviewRequirement",
            "rule": self.rule,
            "reason": self.reason,
            "criteria": list(self.criteria),
        }


class SourceAnalysisPayload(AnalysisPayload):
    """Structured analyzer result augmented with a source label."""

    source: str


@dataclass(frozen=True)
class Violation:
    """Canonical violation record emitted by a rule."""

    rule: str
    match: str
    context: str
    penalty: int
    start: int | None = None
    end: int | None = None
    category: str = "ai_slop"
    # ProsePipeline resolves missing offsets for legacy clients. Those positions
    # are never evidence of a rule-provided span.
    inferred_span: bool = False

    def explicit_span(self) -> tuple[int, int] | None:
        """Return the exact rule-provided span when one exists."""
        if self.start is None or self.end is None:
            return None
        return (self.start, self.end)

    def to_payload(
        self, start: int, end: int, *, include_category: bool = False
    ) -> ViolationPayload:
        """Serialize a typed violation for tool output.

        Args:
            start: Resolved start offset in the original text.
            end: Resolved end offset in the original text.
            include_category: When True, also emit the rule's category in the
                payload. Callers should set this only when the active pipeline
                contains rules from more than the default category.
        """
        payload: ViolationPayload = {
            "type": "Violation",
            "rule": self.rule,
            "match": self.match,
            "context": self.context,
            "penalty": self.penalty,
            "start": start,
            "end": end,
        }
        if include_category:
            payload["category"] = self.category
        return payload


@dataclass
class RuleResult:
    """Output payload emitted by a single rule invocation."""

    violations: list[Violation] = field(default_factory=list)
    advice: list[str] = field(default_factory=list)
    count_deltas: Counts = field(default_factory=dict)
    review_requirements: list[ReviewRequirement] = field(default_factory=list)


@dataclass(frozen=True)
class AnalysisState:
    """Immutable accumulator carrying merged rule output."""

    violations: tuple[Violation, ...]
    advice: tuple[str, ...]
    counts: Counts
    review_requirements: tuple[ReviewRequirement, ...] = ()

    @classmethod
    def initial(cls, count_keys: Iterable[str] | None = None) -> "AnalysisState":
        """Construct an empty state with canonical counts initialized to zero."""
        from .scoring import initial_counts

        return cls(violations=(), advice=(), counts=initial_counts(count_keys))

    def merge(self, result: RuleResult) -> "AnalysisState":
        """Merge one rule result into a new state instance."""
        merged_counts = dict(self.counts)
        for key, delta in result.count_deltas.items():
            if delta:
                merged_counts[key] = merged_counts.get(key, 0) + delta

        return AnalysisState(
            violations=self.violations + tuple(result.violations),
            advice=self.advice + tuple(result.advice),
            counts=merged_counts,
            review_requirements=self.review_requirements
            + tuple(result.review_requirements),
        )
