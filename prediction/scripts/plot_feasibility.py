"""Draw figures using only published aggregate evaluation results."""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter
import numpy as np
import pandas as pd


SITES = {"jpl": ("JPL", "#26667A"), "caltech": ("Caltech", "#A55534")}


def event_mae(data, dest):
    events = ["at_arrival", "at_first_complete", "at_revision", "at_grid"]
    y = np.arange(len(events))
    fig, ax = plt.subplots(figsize=(7.1, 3.8), layout="constrained")
    for site, (label, color) in SITES.items():
        offset = -.18 if site == "jpl" else .18
        block = data[(data.site == site) & (data.grouping == "all")]
        for model, marker, suffix in [("station_cond", "o", "station conditional P50"),
                                      ("lgbm_quantile", "D", "LightGBM P50")]:
            vals = block[block.model == model].set_index("event").loc[events, "mae_h"]
            model_offset = -.065 if model == "station_cond" else .065
            ax.scatter(vals, y + offset + model_offset, color=color, marker=marker, s=41, linewidths=1.5,
                       facecolors="white" if model == "station_cond" else color, label=f"{label} · {suffix}")
    ax.set_yticks(y, labels=["Connection", "First complete report", "Request revision", "15-minute grid"])
    ax.set_ylim(3.4, -.4)
    ax.set_xlim(left=0)
    ax.set_xlabel("Session-weighted MAE on test sessions (hours)")
    ax.grid(axis="x")
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1), ncol=2, fontsize=8)
    fig.savefig(dest / "event-mae.png", dpi=330)
    plt.close(fig)


def calibration(data, dest):
    fig, ax = plt.subplots(figsize=(7.1, 3.6), layout="constrained")
    block = data[(data.grouping == "decision_month") & (data.event == "all") & (data.model == "lgbm_quantile")]
    months = sorted(block.group.unique())
    for site, (label, color) in SITES.items():
        values = block[block.site == site].set_index("group").reindex(months)
        ax.plot(np.arange(len(months)), values.interval_coverage_80, marker="o" if site == "jpl" else "s",
                linestyle="-" if site == "jpl" else "--", label=label, color=color, lw=1.8, ms=4.5)
    ax.axhline(.8, color="#555555", lw=1.0, ls=":", label="Nominal 80%")
    ax.set_xticks(np.arange(len(months)), labels=months)
    ax.set_xlabel("Local decision month in the test period")
    ax.set_ylabel("P10–P90 interval coverage")
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.set_ylim(0, 1)
    ax.grid(axis="y")
    ax.legend(loc="lower left", ncol=3)
    fig.savefig(dest / "monthly-calibration.png", dpi=330)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True)
    args = parser.parse_args()
    data = pd.read_csv(args.results / "forecast_metrics.csv")
    data = data[(data.split == "test") & (data.weighting == "session")]
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.spines.top": False,
                         "axes.spines.right": False, "axes.axisbelow": True, "grid.color": "#E0E1DF",
                         "grid.linewidth": .7, "legend.frameon": False})
    event_mae(data, args.results)
    calibration(data, args.results)


if __name__ == "__main__":
    main()
