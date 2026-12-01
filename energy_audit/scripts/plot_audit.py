"""Draw data quality figures from aggregate outputs only."""

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter
import numpy as np
import pandas as pd


def setup(n, labels):
    fig, ax = plt.subplots(figsize=(7.4, 3.9), layout="constrained")
    ax.set_yticks(np.arange(n), labels=labels)
    ax.set_ylim(n - 0.48, -0.48)
    ax.grid(axis="x")
    return fig, ax


def trace_chart(data, cohort, dest):
    cut = data[(data.cohort == cohort) & (data.stratum == "all")]
    metrics = [
        "usable_in_window",
        "both_boundary_observations_within_60s",
        "duplicate_timestamps",
        "positive_gap_over_300s",
        "positive_gap_over_900s",
        "has_outside_session_timestamp",
    ]
    labels = [
        "Any usable reading",
        "Both boundaries within 60 s",
        "Duplicate timestamp",
        "Observed gap > 5 min",
        "Observed gap > 15 min",
        "Reading outside window",
    ]
    fig, ax = setup(len(metrics), labels)
    for chan, offset, label, color in [
        ("chargingCurrent", -0.18, "Measured current", "#226278"),
        ("pilotSignal", 0.18, "Pilot signal", "#A85832"),
    ]:
        rows = cut[cut.channel == chan].set_index("metric").loc[metrics]
        fractions = rows.value / rows.denominator
        bars = ax.barh(
            np.arange(len(metrics)) + offset, fractions, height=0.28, color=color, label=label
        )
        for bar in bars:
            x = bar.get_width()
            ax.text(
                x + 0.012, bar.get_y() + bar.get_height() / 2, f"{x:.1%}", va="center", fontsize=8
            )
    ax.xaxis.set_major_formatter(PercentFormatter(1))
    ax.set_xlim(0, 1.15)
    ax.set_xlabel("Share of all JPL sessions in the audit cohort")
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1), ncol=2)
    fig.savefig(dest / "trace-quality.png", dpi=330)
    plt.close(fig)


def evidence_chart(data, cohort, dest):
    d = data[data.scope == cohort].set_index(["group", "metric"]).value
    roles = ["arrival", "first_complete", "revision", "strictly_later_grid"]
    labels = ["Connection", "First complete report", "Request revision", "Subsequent 15-min grid"]
    fig, ax = setup(len(roles), labels)
    for key, offset, label, color, marker in [
        ("positive_request_n", -0.19, "Positive request", "#53733C", "s"),
        ("asof_power_n", 0, "Current observed or held ≤60 s", "#A85832", "^"),
        ("signed_balance_available_n", 0.19, "Request and full-prefix estimate", "#226278", "o"),
    ]:
        x = [d.loc[(role + "/all", key)] / d.loc[(role + "/all", "rows")] for role in roles]
        ax.scatter(x, np.arange(len(roles)) + offset, label=label, color=color, marker=marker, s=40)
    ax.xaxis.set_major_formatter(PercentFormatter(1))
    ax.set_xlim(-0.03, 1.04)
    ax.set_xlabel("Share of decisions in each role")
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1), ncol=2, fontsize=8)
    fig.savefig(dest / "request-balance-availability.png", dpi=330)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--destination", type=Path, help="Defaults to the results directory")
    parser.add_argument(
        "--sample", action="store_true", help="Plot the frozen 400 rather than the test census"
    )
    args = parser.parse_args()
    dest = args.destination or args.results
    dest.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 10,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.axisbelow": True,
            "grid.color": "#DFE2E1",
            "grid.linewidth": 0.65,
            "legend.frameon": False,
        }
    )
    trace_chart(
        pd.read_csv(args.results / "trace_quality.csv"),
        "sample_400" if args.sample else "test_census",
        dest,
    )
    evidence_chart(
        pd.read_csv(args.results / "decision_energy.csv"),
        "sample400" if args.sample else "full_test",
        dest,
    )


if __name__ == "__main__":
    main()
