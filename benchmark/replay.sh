#!/bin/sh
# Run at repository root. Keep public text and both source trees outside Git.
set -eu
scratch=$(cd "$(mktemp -d)" && pwd)
echo "Scratch directory: $scratch"
original="$PWD/benchmark"
mkdir -p "$scratch/benchmark/results" "$scratch/benchmark/output" "$scratch/landing/assets/images"
cp benchmark/*.sh benchmark/measure.py benchmark/plot.py benchmark/extract.py benchmark/rule_times.py "$scratch/benchmark/"
cd "$scratch"
bench="$PWD/benchmark"
date -u +%F > "$bench/results/date.txt"
curl -q -fsSL --max-filesize 112513250 \
    https://huggingface.co/datasets/PleIAs/US-PD-Newspapers/resolve/39dc0a2a0113609fdcc2f865a25a6d8bafd1f5e6/ak_albatross_ver01.parquet \
    -o "$scratch/paper.parquet"
uv run --python 3.10.15 benchmark/extract.py "$scratch/paper.parquet" "$scratch/rows.json"
for project in eric sleuth; do
    if [ "$project" = eric ]; then
        repo=eric-tramel/slop-guard
        pin=7ef2113c52f1b4765287f90ac0741b2051d66fcb
    else
        repo=mlgill/slop-sleuth
        pin=643f56a6e36773c63d12ec1d59616eb9c8c0ec32
    fi
    (
        git init -q "$project"
        cd "$project"
        git fetch -q --depth=1 "https://github.com/$repo.git" "$pin"
        git checkout -q --detach FETCH_HEAD
        uv sync --frozen --python 3.13.17 --no-dev >&2
        PYTHONHASHSEED=0 uv run --no-sync python "$bench/measure.py" "$project" ../rows.json scores
    ) > "$bench/results/$project.csv"
done
sh benchmark/timing.sh "$scratch"
uv run --python 3.10.15 benchmark/plot.py
for project in eric sleuth; do
    cmp "$original/results/$project.csv" "$bench/results/$project.csv"
done
