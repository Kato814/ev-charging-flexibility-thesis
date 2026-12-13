"""Train fixed remaining-connection baselines on private, chronological decision snapshots."""
import argparse
import gc
import os
from datetime import datetime, time
from pathlib import Path
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo

import lightgbm as lgb
import numpy as np
import pandas as pd


SITES = ("jpl", "caltech")
QUANTILES = (0.1, 0.5, 0.9)
THRESHOLDS = (1, 5, 10, 20)
TARGET = "actual_remaining_connection_time_h"
KEYS = ["sid", "decision_time", "split"]
# These features exist at the decision time. Event subset labels, timestamps,
# session/user identifiers, and realized targets are excluded from the fitter.
FEATURES = [
    "elapsed_h", "arrival_hour", "decision_hour", "arrival_weekday", "decision_weekday",
    "weekend", "identity_visible", "info_complete", "user_history_n", "station_history_n",
    "station_q10", "station_q50", "station_q90", "user_q10", "user_q50", "user_q90",
    "declared_remaining_h", "requested_kwh", "submission_age_h",
    "revision_count", "declaration_conflict", "departure_expired",
]
HISTORY_COLUMNS = ["user_q10", "user_q50", "user_q90"]
QUANTILE_NAMES = ["q10", "q50", "q90"]
ELAPSED_EDGES = (0, 0.5, 1, 2, 4, 6, 8, 12, 24)
MIN_CELL_SESSIONS = 20
ROUNDS = 96
GBM_PARAMETERS = dict(
    learning_rate=0.075, max_depth=6, num_leaves=31, min_data_in_leaf=100, max_bin=127,
    deterministic=True, force_col_wise=True, seed=20261201, verbosity=-1,
)


def validate_snapshots(frame):
    if frame.duplicated(["sid", "decision_time"]).any():
        raise ValueError("Duplicate decision for a session and time")
    if frame[KEYS].isna().any().any():
        raise ValueError("Missing decision key")
    if set(frame["split"].unique()) != {"train", "validation", "test"}:
        raise ValueError("Exactly three nonempty chronological partitions are required")
    if frame.groupby("sid", sort=False, observed=True)["split"].nunique().max() != 1:
        raise ValueError("Session crosses partitions")
    target = frame[TARGET].to_numpy()
    if not np.isfinite(target).all() or (target <= 0).any():
        raise ValueError("Every audited decision must have a strictly positive, finite remaining duration")
    for early, later in (("train","validation"), ("validation","test")):
        before, after = frame["split"] == early, frame["split"] == later
        zone = ZoneInfo("America/Los_Angeles")
        first_date = datetime.fromtimestamp(float(frame.loc[after, "decision_time"].min()), zone).date()
        cutoff = datetime.combine(first_date, time.min, zone).timestamp()
        previous_ends = frame.loc[before, "decision_time"].to_numpy(dtype=np.float64) + 3600 * target[before].astype(np.float64)
        # Official timestamps are integer seconds. Rounding removes float32 noise.
        if np.rint(previous_ends).max() >= cutoff:
            raise ValueError(f"{early} contains a label unavailable at the start of {later}")
    supplied = frame[["elapsed_h","arrival_hour","weekend"]]
    if supplied.isna().any().any() or (supplied["elapsed_h"] < 0).any():
        raise ValueError("Missing or negative inputs to the station cell model")
    if not supplied["arrival_hour"].between(0, 24, inclusive="left").all() or not supplied["weekend"].isin([0, 1]).all():
        raise ValueError("Invalid local calendar features")


def session_weights(sid):
    counts = sid.groupby(sid, sort=False, observed=True).transform("size").to_numpy(dtype=np.float64)
    return 1.0/counts


def weighted_quantiles(y, weight):
    order = np.argsort(y, kind="stable")
    cumulative = np.cumsum(weight[order], dtype=np.float64)
    positions = np.searchsorted(cumulative, cumulative[-1] * np.asarray(QUANTILES), side="left")
    return y[order[positions]]


def station_cells(frame):
    return pd.DataFrame({
        "elapsed": np.searchsorted(ELAPSED_EDGES, frame["elapsed_h"].to_numpy(), side="left"),
        "arrival": np.floor(frame["arrival_hour"].to_numpy()/4).astype("int8"),
        "weekend": frame["weekend"].to_numpy(dtype="int8"),
    })


def station_conditional(train, test, train_weight):
    # Inverse session-row counts keep long stays from dominating the training
    # objective. All cells and their minimum support are fixed before validation.
    target = train[TARGET].to_numpy(dtype=np.float64)
    train_cells = station_cells(train)
    eval_cells = station_cells(test)
    identities = train["sid"].to_numpy()
    result = np.tile(weighted_quantiles(target, train_weight), (len(test), 1))
    # Broader cells are overridden only when the finer cell has adequate support.
    for keys in (["elapsed"], ["elapsed","weekend"], ["elapsed","arrival","weekend"]):
        grouped_train = train_cells.groupby(keys, sort=False, observed=True).indices
        grouped_test = eval_cells.groupby(keys, sort=False, observed=True).indices
        for cell, test_idx in grouped_test.items():
            train_idx = grouped_train.get(cell)
            if train_idx is not None and len(np.unique(identities[train_idx])) >= MIN_CELL_SESSIONS:
                result[test_idx] = weighted_quantiles(target[train_idx], train_weight[train_idx])
    return result


def usable_history(frame):
    values = frame[HISTORY_COLUMNS].to_numpy(dtype=np.float64)
    finite = np.isfinite(values).all(axis=1)
    if ((values[finite, 0] < 0).any() or (np.diff(values[finite], axis=1) < 0).any()):
        raise ValueError("Historical quantiles must be nonnegative and monotone")
    visible = frame["identity_visible"].to_numpy() == 1
    counts = frame["user_history_n"].to_numpy(dtype=np.float64)
    return values, visible & finite, counts


def pinball(target, forecasts, weight):
    error = target[:, None] - forecasts
    tau = np.asarray(QUANTILES)
    row_loss = np.maximum(tau*error, (tau-1)*error).mean(axis=1)
    return float(np.average(row_loss, weights=weight))


def select_threshold(validation, station_prediction):
    history, eligible, n = usable_history(validation)
    weight = session_weights(validation["sid"])
    target = validation[TARGET].to_numpy(dtype=np.float64)
    trials = []
    for threshold in THRESHOLDS:
        use_user = eligible & (n >= threshold)
        quantiles = np.where(use_user[:, None], history, station_prediction)
        trials.append({"threshold": threshold, "validation_pinball_h": pinball(target, quantiles, weight),
                       "validation_rows_with_user_quantiles": int(use_user.sum())})
    # Exact ties favor the larger threshold and its more conservative coverage.
    winner = min(trials, key=lambda x: (x["validation_pinball_h"], -x["threshold"]))["threshold"]
    return winner, trials


def fit_lightgbm(train, test, train_weight, threads):
    x_train = train[FEATURES].to_numpy(dtype=np.float32)
    x_test = test[FEATURES].to_numpy(dtype=np.float32)
    if np.isinf(x_train).any() or np.isinf(x_test).any():
        raise ValueError("Features may be missing (NaN), but may not be infinite")
    samples = lgb.Dataset(x_train, label=train[TARGET].to_numpy(dtype=np.float32),
                          weight=(train_weight/train_weight.mean()).astype(np.float32), feature_name=FEATURES,
                          params={"max_bin": GBM_PARAMETERS["max_bin"]})
    out = []
    for objective, alpha in (("regression_l1", None), *(("quantile", q) for q in QUANTILES)):
        params = dict(GBM_PARAMETERS, objective=objective, num_threads=threads)
        if alpha is not None:
            params["alpha"] = alpha
        booster = lgb.train(params, samples, num_boost_round=ROUNDS)
        out.append(np.maximum(booster.predict(x_test, num_threads=threads), 0))
        del booster
    q = np.column_stack(out[1:])
    # Rearrangement is per decision, with no access to its observed outcome.
    return out[0], np.sort(q, axis=1)


def atomic_write(frame, destination, fmt):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=destination.parent, delete=False) as handle:
        temp = Path(handle.name)
    try:
        if fmt == "parquet":
            frame.to_parquet(temp, index=False, compression="zstd")
        else:
            frame.to_csv(temp, index=False, lineterminator="\n", float_format="%.10g")
        os.replace(temp, destination)
    finally:
        temp.unlink(missing_ok=True)


def run_site(folder, site, threads):
    data = pd.read_parquet(folder/"decisions.parquet", columns=KEYS+[TARGET]+FEATURES)
    validate_snapshots(data)
    train_mask = data["split"] == "train"
    train = data.loc[train_mask].reset_index(drop=True)
    held = data.loc[~train_mask].reset_index(drop=True)
    del data
    weight = session_weights(train["sid"])
    conditional = station_conditional(train, held, weight)
    val = (held["split"] == "validation").to_numpy()
    winner, trials = select_threshold(held.loc[val], conditional[val])
    history, eligible, n = usable_history(held)
    personalized = np.where((eligible & (n >= winner))[:, None], history, conditional)
    point, quantiles = fit_lightgbm(train, held, weight, threads)
    predictions = held[KEYS].copy()
    predictions["station_median_point"] = held["station_q50"]
    predictions["user_median_point"] = held["user_q50"].where((held["identity_visible"] == 1) & (held["user_history_n"] >= 1))
    for prefix, values in (("station_cond", conditional), ("user_fallback", personalized), ("lgbm_quantile", quantiles)):
        for idx, name in enumerate(QUANTILE_NAMES):
            predictions[f"{prefix}_{name}"] = values[:, idx]
    predictions["lgbm_point"] = point
    for prefix in ("station_cond", "user_fallback", "lgbm_quantile"):
        q = predictions[[prefix+"_"+name for name in QUANTILE_NAMES]].to_numpy()
        if not np.isfinite(q).all() or (q < 0).any() or (np.diff(q, axis=1) < 0).any():
            raise ValueError(f"{site}: invalid {prefix} quantiles")
    if not np.isfinite(point).all() or (predictions["user_median_point"].dropna() < 0).any():
        raise ValueError("Invalid point forecast")
    atomic_write(predictions, folder/"predictions.parquet", "parquet")
    configs = {
        "station_median": "rolling strictly completed site history, empirical residual median",
        "user_median": "dated visible identity only, strict completed user history; unavailable remains missing",
        "station_cond": "train-only weighted empirical quantiles; elapsed edges 0/.5/1/2/4/6/8/12/24 h; 4h arrival bin; weekend; min 20 sessions per cell; hierarchical backoff",
        "user_fallback": "validation-selected min user history with all 3 user quantiles; fallback to station_cond",
        "lgbm": f"regression_l1; {ROUNDS} trees; {GBM_PARAMETERS}; threads={threads}",
        "lgbm_quantile": f"separate alpha .1/.5/.9; {ROUNDS} trees; {GBM_PARAMETERS}; nonnegative rearrangement; threads={threads}",
    }
    records = []
    for candidate in trials:
        records.append(dict(record_type="validation_threshold", model="user_fallback", **candidate,
                            selected=int(candidate["threshold"] == winner),
                            rule="minimum three-quantile mean pinball, sessions equally weighted; exact ties select larger threshold"))
    for model, settings in configs.items():
        records.append(dict(record_type="model_specification", model=model, selected=1, rule=settings))
    for row in records:
        row.update(site=site, training_rows=len(train), training_sessions=train["sid"].nunique(),
                   validation_rows=int(val.sum()), validation_sessions=held.loc[val, "sid"].nunique())
    print(f"{site}: fitted {len(train)} training rows; selected threshold {winner}; wrote {len(held)} held-out predictions", flush=True)
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--selection", type=Path, required=True)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    if args.threads < 1:
        parser.error("--threads must be positive")
    repo = Path(__file__).resolve().parents[2]
    root = args.data_root.resolve()
    if root == repo or repo in root.parents:
        parser.error("--data-root must be private and outside the checkout")
    records = []
    for site in SITES:
        records.extend(run_site(root/site, site, args.threads))
        gc.collect()
    atomic_write(pd.DataFrame(records), args.selection, "csv")


if __name__ == "__main__":
    main()
