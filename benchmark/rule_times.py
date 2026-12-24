# /// script
# requires-python = "==3.13.*"
# dependencies = []
# ///
"""Time warm Slop Sleuth rules on the same pages as full analysis."""

import csv
import gc
import json
import random
import sys
from pathlib import Path
from time import perf_counter_ns

from slop_guard.document import AnalysisDocument
from slop_guard.rules import build_default_rules

rows = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
rules = build_default_rules()
writer = csv.writer(sys.stdout, lineterminator="\n")
writer.writerow(["row", "words", "rule", "ns1", "ns2", "ns3"])
gc.disable()
for index in random.Random(7).sample(range(len(rows)), 136)[8:]:
    document = AnalysisDocument.from_text(rows[index])
    for rule in rules:
        rule.forward(document)
        times = []
        for _ in range(3):
            start = perf_counter_ns()
            rule.forward(document)
            times.append(perf_counter_ns() - start)
        writer.writerow([index, document.word_count, type(rule).__name__, *times])
