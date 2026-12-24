#!/bin/sh
# Run from the checkout containing this script, with the scratch directory as $1.
set -eu
export PYTHONHASHSEED=0
bench="$PWD/benchmark"
scratch=$(cd "$1" && pwd)
cd "$scratch"
round=0
for first in eric sleuth sleuth eric; do
    round=$((round+1))
    if [ "$first" = eric ]; then second=sleuth; else second=eric; fi
    for project in "$first" "$second"; do
        (cd "$project" && uv run --no-sync python "$bench/measure.py" "$project" ../rows.json time) \
            > "$bench/results/$project-$round.csv"
    done
done
cd sleuth
uv run --no-sync python "$bench/rule_times.py" ../rows.json > "$bench/results/rules.csv"
