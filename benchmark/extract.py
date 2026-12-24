# /// script
# requires-python = "==3.10.*"
# dependencies = ["pyarrow==17.0.0", "numpy==1.26.4"]
# ///
"""Write the pinned public shard's text column to a temporary JSON file."""

import hashlib
import json
import sys
from pathlib import Path

import pyarrow.parquet as pq

shard, output = map(Path, sys.argv[1:])
digest = "4793ceb090143d6bfe2507a026e3eef3c406d98e33c4e7ae1f5bba129c3bf054"
if hashlib.sha256(shard.read_bytes()).hexdigest() != digest:
    raise ValueError("Unexpected newspaper shard")
rows = pq.read_table(shard, columns=["text"])["text"].to_pylist()
if len(rows) != 9001 or not all(isinstance(row, str) for row in rows):
    raise ValueError("Expected 9,001 text rows")
output.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
