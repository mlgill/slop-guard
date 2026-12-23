"""Check what a reader can safely underline in a draft."""

import hashlib
import json

from slop_guard.annotations import annotate
from slop_guard.engine import analyze_text
from slop_guard.rules.presets import load_preset


def test_reader_targets_prose_after_code_without_disclosing_the_draft() -> None:
    """Keep distinct overlapping hits and never turn uncertain spans into marks."""
    text = (
        "👩🏽‍💻 Cafe\u0301 says\r\nwe have useful notes from the meeting.\r\n\r\n"
        "```\r\nIn order to\r\n```\r\n\r\n"
        "In order to adapt to different needs, the team ran five more tests — good. "
        "This is not about privateCanary. It is about the result."
    )
    report = annotate(text, preset="all")
    assert report["text_sha256"] == hashlib.sha256(text.encode()).hexdigest()
    assert "privateCanary" not in json.dumps(report)
    assert report["score"] == analyze_text(text, pipeline=load_preset("all"))["score"]

    marks = []
    for finding in report["findings"]:
        start, end = finding["start"], finding["end"]
        if finding["span_source"] == "unlocated":
            assert start is None and end is None
            continue
        assert start >= text.rindex("In order to")
        marks.append(text[start:end])
    assert {"In order to", "to adapt to different", "adapt to different"} <= set(marks)
    first, last = report["paragraphs"]
    assert first["density"] is None
    assert last["density"] > 0
    assert last["penalty"] == sum(
        abs(item["penalty"]) for item in report["findings"] if item["start"] is not None
    )
    longer = text + (
        " We tested a second draft after lunch and compared each sentence with the "
        "version we had sent to the team the day before. Then we changed the date."
    )
    audience = annotate(longer, preset="professional-email")
    assert audience["review_requirements"]
    assert "privateCanary" not in json.dumps(audience)


def test_heading_after_blank_line_keeps_its_paragraph_penalty() -> None:
    """Readers see the heading in the correct paragraph even on CRLF files."""
    text = (
        "A note.\r\n\r\n## The Art of Caching\r\n"
        "We saved the first result and read it again when the next request arrived."
    )
    report = annotate(text, preset="all")
    heading = next(f for f in report["findings"] if f["rule"] == "narrative_heading")
    assert text[heading["start"] : heading["end"]] == "## The Art of Caching"
    assert report["paragraphs"][1]["penalty"] >= abs(heading["penalty"])
