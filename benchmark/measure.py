# /// script
# requires-python = "==3.13.*"
# dependencies = []
# ///
"""Run via uv run --no-sync python in each pinned project environment."""

import csv
import json
import random
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from time import perf_counter_ns

import slop_guard
from slop_guard import analyze_text

PINS = {
    "eric": "7ef2113c52f1b4765287f90ac0741b2051d66fcb",
    "sleuth": "643f56a6e36773c63d12ec1d59616eb9c8c0ec32",
}
PROFILES = (
    "writing_quality",
    "all",
    "casual",
    "professional-email",
    "leadership-update",
)


def score(text: str) -> list[int]:
    """Return default word count and scores in column order for one page."""
    result = analyze_text(text)
    values = [result["word_count"], result["score"]]
    for pipeline in pipelines:
        values.append(analyze_text(text, pipeline=pipeline)["score"])
    return values


def configure(project: str) -> None:
    """Load the fork's extra presets once per scoring worker."""
    global pipelines
    pipelines = []
    if project == "sleuth":
        from slop_guard.rules.presets import load_preset

        pipelines = [load_preset(name) for name in PROFILES]


def main() -> None:
    """Verify source identity and emit numeric records to standard output."""
    project, source, mode = sys.argv[1:]
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if head != PINS[project] or Path(slop_guard.__file__).resolve() != (
        Path.cwd() / "src/slop_guard/__init__.py"
    ):
        raise ValueError("Wrong checkout or import")
    if subprocess.check_output(["git", "status", "--porcelain", "--", "src"]):
        raise ValueError("Dirty source")
    rows = json.loads(Path(source).read_text(encoding="utf-8"))
    writer = csv.writer(sys.stdout, lineterminator="\n")
    if mode == "scores":
        columns = PROFILES if project == "sleuth" else ()
        writer.writerow(["row", "words", "default", *columns])
        with ProcessPoolExecutor(4, initializer=configure, initargs=(project,)) as pool:
            for index, values in enumerate(pool.map(score, rows, chunksize=16)):
                writer.writerow([index, *values])
    elif mode == "time":
        sample = random.Random(7).sample(range(len(rows)), 136)
        for index in sample[:8]:
            analyze_text(rows[index])
        writer.writerow(["row", "words", "score", "ns"])
        for index in sample[8:]:
            text = rows[index]
            start = perf_counter_ns()
            result = analyze_text(text)
            elapsed = perf_counter_ns() - start
            writer.writerow([index, result["word_count"], result["score"], elapsed])
            del result
    else:
        raise ValueError(mode)


if __name__ == "__main__":
    main()
