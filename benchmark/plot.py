# /// script
# requires-python = "==3.10.*"
# dependencies = [
#   "matplotlib==3.9.2", "numpy==1.26.4", "pillow==10.4.0",
#   "contourpy==1.3.0", "cycler==0.12.1", "fonttools==4.54.1",
#   "kiwisolver==1.4.7", "packaging==24.1", "pyparsing==3.1.4",
#   "python-dateutil==2.9.0.post0", "six==1.16.0",
# ]
# ///
"""Check paired measurements, print summaries and render the public figures."""

import csv
import random
import shutil
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.ticker import StrMethodFormatter

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "output"
DATE = (ROOT / "results/date.txt").read_text().strip()
INK = "#192f42"
TEAL = "#08786e"
ORANGE = "#ba4921"
PURPLE = "#73569e"
plt.rcParams.update(
    {
        "font.size": 12,
        "text.color": INK,
        "axes.labelcolor": INK,
        "axes.edgecolor": "#8594a1",
        "xtick.color": INK,
        "ytick.color": INK,
        "axes.spines.right": False,
        "axes.spines.top": False,
        "axes.axisbelow": True,
        "axes.labelpad": 8,
        "xtick.major.size": 0,
        "ytick.major.size": 0,
        "xtick.major.pad": 7,
        "ytick.major.pad": 7,
        "legend.frameon": False,
    }
)


def load(name: str) -> dict[str, np.ndarray]:
    """Read numeric CSV columns and preserve each rule's class name."""
    with (ROOT / "results" / f"{name}.csv").open() as handle:
        reader = csv.reader(handle)
        names = next(reader)
        return {
            key: np.array(col, dtype=str if key == "rule" else int)
            for key, col in zip(names, zip(*reader, strict=True), strict=True)
        }


def chart(title: str, subtitle: str):
    """Create a labelled figure with margins for the source line."""
    fig, ax = plt.subplots(figsize=(10, 5.6))
    fig.subplots_adjust(left=0.12, right=0.96, top=0.76, bottom=0.17)
    fig.text(0.045, 0.9, title, fontsize=21, weight="bold")
    fig.text(0.045, 0.825, subtitle, fontsize=12)
    ax.grid(axis="y", color="#d6dfdf")
    ax.xaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    return fig, ax


def save_scores(fig, stem: str) -> None:
    """Save transparent and white variants and copy the white landing asset."""
    fig.savefig(OUTPUT / f"{stem}.png", dpi=160, transparent=True)
    white = OUTPUT / f"{stem}.white.png"
    fig.savefig(white, dpi=160, facecolor="white")
    shutil.copyfile(white, ROOT.parent / "landing/assets/images" / white.name)
    plt.close(fig)


def scores() -> None:
    """Compare aligned defaults, summarize presets and draw the two score plots."""
    fork, upstream = load("sleuth"), load("eric")
    np.testing.assert_array_equal(fork["row"], np.arange(9001))
    for field in ("row", "words"):
        np.testing.assert_array_equal(fork[field], upstream[field])
    for label, values in [("upstream", upstream["default"]), *list(fork.items())[2:]]:
        print(
            label,
            "mean, p10/50/90, below 60:",
            values.mean(),
            np.percentile(values, [10, 50, 90]),
            (values < 60).sum(),
        )
    words, values = fork["words"], fork["default"]
    delta = values - upstream["default"]
    print(
        "changed, mean delta, max absolute:",
        np.count_nonzero(delta),
        delta.mean(),
        abs(delta).max(),
    )
    print(
        "length range, r:", words.min(), words.max(), np.corrcoef(words, values)[0, 1]
    )
    subtitle = f"Slop Sleuth  ·  default  ·  9,001 newspaper pages  ·  {DATE}"
    fig, ax = chart("How the pages scored", subtitle)
    ax.hist(values, bins=np.arange(-0.5, 101), color=TEAL, rwidth=0.89)
    ax.set(xlim=(-1, 101), xlabel="Score out of 100", ylabel="Pages per score")
    ax.text(
        0.04,
        0.87,
        f"Median   {np.median(values):.0f}     /     Mean   {values.mean():.2f}",
        transform=ax.transAxes,
        weight="bold",
    )
    save_scores(fig, "score_histogram")
    fig, ax = chart("Score by page length", subtitle)
    ax.scatter(words, values, s=10, color=TEAL, alpha=0.23, linewidths=0)
    ax.set(
        xlim=(0, 8000),
        ylim=(-2, 103),
        xlabel="Words on the page",
        ylabel="Score out of 100",
    )
    save_scores(fig, "score_vs_length_scatter")


def performance() -> None:
    """Verify timing rows against the census and plot warm rule medians."""
    sample = random.Random(7).sample(range(9001), 136)[8:]
    runs = {}
    for project in ("eric", "sleuth"):
        full = load(project)
        times = []
        for run in range(1, 5):
            data = load(f"{project}-{run}")
            np.testing.assert_array_equal(data["row"], sample)
            np.testing.assert_array_equal(data["words"], full["words"][sample])
            np.testing.assert_array_equal(data["score"], full["default"][sample])
            times.append(data["ns"] / 1e6)
        runs[project] = np.array(times)
        print(
            project,
            "round medians, pooled p50/90:",
            np.median(times, axis=1),
            np.percentile(times, [50, 90]),
        )
    diff = runs["sleuth"] - runs["eric"]
    print(
        "paired median ms, paired median %, round median deltas:",
        np.median(diff),
        100 * np.median(diff / runs["eric"]),
        np.median(diff, axis=1),
    )
    rules = load("rules")
    names = np.unique(rules["rule"])
    if len(names) != 24:
        raise ValueError("Expected 24 default rules")
    words = full["words"][sample]
    groups = np.argsort(words, kind="stable").reshape(8, 16)
    lengths = np.median(words[groups], axis=1)
    curves = {}
    for name in names:
        mask = rules["rule"] == name
        np.testing.assert_array_equal(rules["row"][mask], sample)
        np.testing.assert_array_equal(rules["words"][mask], words)
        ms = np.median([rules[f"ns{i}"][mask] for i in (1, 2, 3)], axis=0) / 1e6
        curves[name] = np.median(ms[groups], axis=1)
    fig, ax = chart(
        "Time per rule by page length",
        f"Slop Sleuth  ·  24 default rules  ·  128 pages in eight groups of 16  ·  {DATE}",
    )
    top = sorted(names, key=lambda name: -curves[name][-1])[:4]
    print("longest group:", [(name, curves[name][-1]) for name in top])
    for name in names:
        if name not in top:
            ax.plot(lengths, curves[name], color="#aab6c0", linewidth=1, alpha=0.8)
    for name, color in zip(top, (TEAL, ORANGE, PURPLE, INK), strict=True):
        ax.plot(lengths, curves[name], "o-", color=color, lw=2.2, ms=5, label=name[:-4])
    ax.set(xlabel="Median words per group", ylabel="Median time (ms)", ylim=(0, None))
    ax.legend(loc="upper left", fontsize=10)
    fig.savefig(OUTPUT / "rule_compute_time_curves.png", dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    scores()
    performance()
