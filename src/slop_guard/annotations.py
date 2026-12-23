"""Source-free, revision-bound annotations for local readers and editors."""

import hashlib
import re
import unicodedata
from bisect import bisect_left
from typing import Any, Literal, TypedDict

from .config import DEFAULT_HYPERPARAMETERS
from .document import AnalysisDocument, context_around, word_count
from .engine import _analyze
from .markdown import Span
from .models import Violation
from .rules.presets import load_preset
from .rules.prose import code_spans, prose_text
from .scoring import _literal_span_candidates
from .version import PACKAGE_VERSION

# Legacy advice may quote whole passages. Keep this UI guidance source-free.
_GUIDANCE = {
    "slop_word": "Name a concrete action, property or result.",
    "slop_phrase": "Try starting with the point itself.",
    "structural": "Check whether the formatting helps readers follow the argument.",
    "bold_bullet_list": "Try shorter list items with fewer bold labels.",
    "bullet_density": "Check which points belong together in a paragraph.",
    "blockquote_density": "Check how much of the argument relies on quotations.",
    "horizontal_rules": "Keep separators only at major topic changes.",
    "tone": "Check the tone against the intended audience.",
    "weasel": "Name the source or explain the uncertainty.",
    "ai_disclosure": "Check whether the disclosure is accurate and required.",
    "placeholder": "Fill in or remove the placeholder.",
    "rhythm": "Read the passage aloud and vary the pace where helpful.",
    "em_dash": "Check whether each interruption needs a dash.",
    "contrast_pair": "Try stating the main claim directly.",
    "intrasentence_keyword_bold": "Check whether the emphasis helps readers.",
    "setup_resolution": "Try leading with the conclusion.",
    "colon_density": "Review where the prose introduces lists or explanations.",
    "pithy_fragment": "Try connecting the fragment to the previous thought.",
    "phrase_reuse": "Check repeated phrases for unnecessary repetition.",
    "copula_chain": "Consider naming who acts and what they do.",
    "extreme_sentence": "Split the sentence at a change of topic.",
    "closing_aphorism": "Consider ending with a specific consequence.",
    "paragraph_balance": "Check that each paragraph develops one idea.",
    "paragraph_cv": "Group ideas by topic and check the paragraph lengths.",
    "qualifier_word": "Keep qualifications that express real uncertainty.",
    "pretentious_word": "Try a familiar word with the same meaning.",
    "ecstatic_adjective": "Show what warrants the praise.",
    "verbose_phrase": "Try a shorter expression.",
    "throat_clearing": "Try cutting the lead-in.",
    "over_explanation": "Check what readers already know.",
    "redundant_pair": "See if one word carries the full meaning.",
    "cliche_phrase": "Describe what happened in specific terms.",
    "foreign_phrase": "Check whether the audience knows this expression.",
    "passive_voice": "Name the actor if readers need to know who acted.",
    "long_sentence": "Look for a natural break between ideas.",
    "exclamation_density": "Check whether the emphasis suits the audience.",
    "emoji_in_prose": "Check whether the symbol conveys meaning.",
    "narrative_heading": "Make the heading describe the section.",
    "substantial_prose_style": "Try stating the useful point directly.",
}

# These rules record matched text and its context, unlike document-level
# findings with synthetic labels such as "paragraph_balance".
_LITERAL_RULES = {
    "slop_phrase",
    "tone",
    "weasel",
    "ai_disclosure",
    "placeholder",
    "contrast_pair",
    "setup_resolution",
}


class _Finding(TypedDict):
    """A recorded penalty and its verifiable location, if any."""

    rule: str
    category: str
    penalty: int
    advice: str
    start: int | None
    end: int | None
    span_source: Literal["explicit", "resolved", "unlocated"]


def _splits_sequence(text: str, position: int) -> bool:
    """Avoid common partial highlights of accents, joined emoji and CRLF."""
    if not 0 < position < len(text):
        return False
    before, after = text[position - 1], text[position]
    return (
        "\u200d" in (before, after)
        or unicodedata.category(after).startswith("M")
        or "\U0001f3fb" <= after <= "\U0001f3ff"
        or (before == "\r" and after == "\n")
    )


def _finding(item: Violation, text: str, excluded: list[Span]) -> _Finding:
    """Accept rule evidence or a single literal that matches its entire context."""
    finding: _Finding = {
        "rule": item.rule,
        "category": item.category,
        "penalty": item.penalty,
        "advice": _GUIDANCE[item.rule],
        "start": None,
        "end": None,
        "span_source": "unlocated",
    }
    span = item.explicit_span()
    explicit = span is not None and not item.inferred_span
    if not explicit:
        if item.rule not in _LITERAL_RULES:
            return finding
        candidates = [
            (a, b)
            for a, b in _literal_span_candidates(text, item.match)
            if context_around(text, a, b, DEFAULT_HYPERPARAMETERS.context_window_chars)
            == item.context
        ]
        if len(candidates) != 1:
            return finding
        span = candidates[0]
    assert span is not None
    start, end = span
    if item.rule == "narrative_heading":
        # The legacy regex includes preceding blank lines and the CR of CRLF.
        heading = text[start:end]
        start += len(heading) - len(heading.lstrip())
        end -= len(heading) - len(heading.rstrip())
    index = bisect_left(excluded, (end, 0))
    if (
        not 0 <= start < end <= len(text)
        or (index and excluded[index - 1][1] > start)
        or _splits_sequence(text, start)
        or _splits_sequence(text, end)
    ):
        return finding
    finding["start"], finding["end"] = start, end
    finding["span_source"] = "explicit" if explicit else "resolved"
    return finding


def _paragraphs(
    masked: str, findings: list[_Finding]
) -> list[dict[str, int | float | None]]:
    """Assign located penalty magnitudes once, to the first affected paragraph."""
    hits = sorted(
        (item["start"], abs(item["penalty"]))
        for item in findings
        if item["start"] is not None
    )
    paragraphs: list[dict[str, int | float | None]] = []
    i = 0
    start = 0
    # The final zero-width match closes an unterminated paragraph too.
    for line in re.finditer(r"[^\r\n]*(?:\r\n?|\n|\Z)", masked):
        if line[0].strip():
            continue
        end = line.start()
        while end > start and masked[end - 1] in "\r\n":
            end -= 1
        words = word_count(masked[start:end])
        penalty = 0
        while i < len(hits) and hits[i][0] < end:
            if hits[i][0] >= start:
                penalty += hits[i][1]
            i += 1
        if words:
            paragraphs.append(
                {
                    "start": start,
                    "end": end,
                    "word_count": words,
                    "penalty": penalty,
                    "density": round(100 * penalty / words, 2) if words >= 20 else None,
                }
            )
        start = line.end()
    return paragraphs


def annotate(text: str, *, preset: str = "default") -> dict[str, Any]:
    """Analyze one exact UTF-8 revision without returning its source or excerpts.

    Args:
        text: Original source with line endings and Unicode unchanged.
        preset: Packaged rule preset or audience profile.

    Returns:
        Versioned JSON-compatible findings, paragraph densities and review status.

    Raises:
        ValueError: The preset is unknown or the text cannot be encoded as UTF-8.
    """
    revision = hashlib.sha256(text.encode("utf-8")).hexdigest()
    document = AnalysisDocument.from_text(text)
    pipeline = load_preset(preset)
    result, evidence = _analyze(document, DEFAULT_HYPERPARAMETERS, pipeline)
    excluded = code_spans(document)
    view = pipeline.prepare_document(document).text
    findings = [_finding(item, view, excluded) for item in evidence]
    return {
        "schema_version": "1.0",
        "analyzer_version": PACKAGE_VERSION,
        "preset": preset,
        "text_sha256": revision,
        "offset_unit": "unicode_codepoint",
        "score": result["score"],
        "word_count": result["word_count"],
        "skipped": result["word_count"] < DEFAULT_HYPERPARAMETERS.short_text_word_count,
        "review_requirements": result["review_requirements"],
        "findings": findings,
        "paragraphs": _paragraphs(prose_text(document), findings),
        "exclusions": [{"start": a, "end": b} for a, b in excluded],
    }
