"""Render audit figures from public aggregate CSV files only (Matplotlib and NumPy)."""
import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.ticker import PercentFormatter


SITES = {"jpl": ("JPL", "#246682"), "caltech": ("Caltech", "#A4532C")}
BINS = ("0", "1", "5", "15", "30", "60", "over60", "never_observable")


def rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def save(fig, destination, name):
    fig.savefig(destination / name, dpi=330, facecolor="white")
    plt.close(fig)


def cumulative(data, destination, section, filename):
    fig, ax = plt.subplots(figsize=(7.0, 3.8), layout="constrained")
    for site, (label, color) in SITES.items():
        subset = sorted((r for r in data if r["site"] == site and r["section"] == section),
                        key=lambda r: float(r["metric"]))
        seconds = [float(r["metric"]) for r in subset]
        cumulative_share = np.cumsum([int(r["value"]) for r in subset]) / int(subset[0]["denominator"])
        ax.step(np.array(seconds + [3600]) / 60, np.append(cumulative_share, cumulative_share[-1]),
                where="post", label=label, color=color, lw=2.1, ls="-" if site == "jpl" else "--")
        ax.scatter(0, cumulative_share[0], s=28, color=color, clip_on=False, zorder=3)
    ax.set_xscale("function", functions=(np.log1p, np.expm1))
    label = "First actionable pair" if section == "observable_first_second" else "First submitted pair"
    ax.set(xlim=(0, 60), ylim=(0, 1.03), xlabel="Minutes since connection",
           ylabel=f"{label} (% of reporting sessions)")
    ax.set_xticks([0, 1, 5, 15, 30, 60], labels=["0", "1", "5", "15", "30", "60"])
    ax.yaxis.set_major_formatter(PercentFormatter(1))
    ax.grid(axis="y")
    ax.legend(loc="lower right")
    save(fig, destination, filename)


def distribution(data, destination):
    fig, ax = plt.subplots(figsize=(7.0, 4.7), layout="constrained")
    idx = np.arange(len(BINS))
    for site, (label, color) in SITES.items():
        fractions = {r["metric"]: float(r["fraction"]) for r in data
                     if r["site"] == site and r["section"] == "observable_bins"}
        y = idx + (-.18 if site == "jpl" else .18)
        bars = ax.barh(y, [fractions[b] for b in BINS], color=color, height=.31, label=label)
        for bar in bars:
            width = bar.get_width()
            ax.text(width + .007, bar.get_y() + bar.get_height()/2, f"{width:.2%}",
                    ha="left", va="center", fontsize=8, color=color)
    ax.set_yticks(idx, labels=["At connection", "(0, 1] min", "(1, 5] min", "(5, 15] min",
                              "(15, 30] min", "(30, 60] min", "After 60 min", "Never actionable"])
    ax.invert_yaxis()
    ax.set(xlim=(0, .79), xlabel="Share of sessions that ever submitted a valid pair")
    ax.xaxis.set_major_formatter(PercentFormatter(1))
    ax.grid(axis="x")
    ax.legend(loc="lower right")
    save(fig, destination, "declaration-delay-bins.png")


def direction(data, destination):
    fig, ax = plt.subplots(figsize=(7.0, 4.1), layout="constrained")
    y = np.arange(4)
    for i, (site, report) in enumerate((("jpl", "first"), ("jpl", "last"),
                                       ("caltech", "first"), ("caltech", "last"))):
        values = {r["metric"]: float(r["value"]) for r in data
                  if (r["site"], r["report"], r["definition"], r["grouping"]) ==
                     (site, report, "future_at_submission", "all")}
        q10, q25, median, q75, q90 = (values[f"signed_p{p}"] / 60 for p in (10, 25, 50, 75, 90))
        color = SITES[site][1]
        ax.hlines(i, q10, q90, color=color, linewidth=1.5)
        ax.vlines([q10, q90], i-.07, i+.07, color=color, linewidth=1.5)
        ax.hlines(i, q25, q75, color=color, linewidth=7)
        ax.scatter(median, i, s=33, marker="o", facecolor="white", edgecolor=color, zorder=3)
    ax.axvline(0, color="#454545", linestyle="--", linewidth=1)
    ax.set_yticks(y, labels=["JPL  ·  first", "JPL  ·  last", "Caltech  ·  first", "Caltech  ·  last"])
    ax.set_ylim(3.6, -.6)
    ax.set_xlabel("Unplug time minus declared departure (hours)")
    ax.set_title("Thin line: P10–P90     Thick line: P25–P75     Circle: median",
                 loc="left", fontsize=9, pad=11)
    ax.grid(axis="x")
    save(fig, destination, "departure-direction.png")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=Path("."))
    parser.add_argument("--output-dir", type=Path, default=Path("figures"))
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.spines.top": False,
                         "axes.spines.right": False, "axes.axisbelow": True, "grid.color": "#DEDFDD",
                         "grid.linewidth": .7, "legend.frameon": False, "text.color": "#242E32",
                         "axes.labelcolor": "#242E32"})
    timing = rows(args.input_dir / "declaration_availability_timing.csv")
    cumulative(timing, args.output_dir, "observable_first_second", "declaration-coverage.png")
    cumulative(timing, args.output_dir, "submitted_record_first_second", "declaration-submitted.png")
    distribution(timing, args.output_dir)
    direction(rows(args.input_dir / "departure_mismatch_direction.csv"), args.output_dir)


if __name__ == "__main__":
    main()
