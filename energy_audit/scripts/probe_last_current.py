"""Fit the existing prediction recipes to an alternative retrospective label.

This script writes aggregates only. It never changes the frozen connection
models, private feature tables, or their row-level forecasts.
"""

import argparse
import gc
from pathlib import Path

import pandas as pd

from reevaluate_forecasts import EVENTS, KEYS, PHASES, TARGET, attach_done_labels, score
from prediction.scripts.predict_remaining import (
    FEATURES,
    SITES,
    fit_lightgbm,
    session_weights,
    station_conditional,
    validate_snapshots,
)

LABEL = "done_time_clipped_h"
MODELS = ("station_cond", "lgbm", "lgbm_quantile")


def probe(site, audit_root, forecast_root, threads):
    data = pd.read_parquet(
        forecast_root / site / "decisions.parquet", columns=[*KEYS, TARGET, *FEATURES, *EVENTS]
    )
    validate_snapshots(data)
    labelled = attach_done_labels(site, data[[*KEYS, TARGET, *EVENTS]], audit_root)
    if not data[KEYS].equals(labelled[KEYS]):
        raise ValueError("Post-hoc labels differ from the private decision ordering")
    train_ix = data.split.eq("train") & labelled[LABEL].notna()
    hold_ix = data.split.ne("train")
    train = data.loc[train_ix, ["sid", *FEATURES]].copy()
    # Adapt only the local training target to the existing learner's interface.
    train[TARGET] = labelled.loc[train_ix, LABEL].to_numpy()
    weights = session_weights(train.sid)
    held_x = data.loc[hold_ix, FEATURES].reset_index(drop=True)
    conditions = station_conditional(train, held_x, weights)
    point, quantiles = fit_lightgbm(train, held_x, weights, threads)
    held = labelled.loc[hold_ix].copy().reset_index(drop=True)
    held["lgbm_point"] = point
    for prefix, values in (("station_cond", conditions), ("lgbm_quantile", quantiles)):
        for i, q in enumerate(("q10", "q50", "q90")):
            held[f"{prefix}_{q}"] = values[:, i]
    n_rows, n_sessions = len(train), train.sid.nunique()
    n_candidates = data.loc[data.split.eq("train"), "sid"].nunique()
    del train, data, held_x, labelled
    records = []
    for split, frame in held.groupby("split", observed=True):
        records.extend(
            score(
                site,
                split,
                frame,
                "unchanged_recipe_done_target",
                [("posthoc_phase", "phase", PHASES[:3])],
                targets=(LABEL,),
                models=MODELS,
            )
        )
    for row in records:
        row.update(
            training_sessions_with_label=n_sessions,
            training_sessions_all=n_candidates,
            training_rows_with_label=n_rows,
        )
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-root", required=True, type=Path)
    parser.add_argument("--prediction-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    if args.threads < 1:
        parser.error("--threads must be positive")
    rows = []
    for site in SITES:
        rows.extend(probe(site, args.audit_root, args.prediction_root, args.threads))
        gc.collect()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(args.output, index=False, float_format="%.8f", lineterminator="\n")


if __name__ == "__main__":
    main()
