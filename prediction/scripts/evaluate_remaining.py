"""Evaluate strictly out-of-period forecasts. Publish aggregates only."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd


KEYS = ["sid", "decision_time", "split"]
TARGET = "actual_remaining_connection_time_h"
EVENTS = ("at_arrival", "at_first_complete", "at_revision", "at_grid")
FIELDS = [*KEYS, TARGET, *EVENTS, "arrival_hour", "weekend", "info_complete",
          "identity_visible", "user_history_n"]
POINT = ("station_median", "user_median", "lgbm")
DISTRIBUTION = ("station_cond", "user_fallback", "lgbm_quantile")
METRICS = ("mae_h", "rmse_h", "bias_actual_minus_pred_h", "pinball_p10_h",
           "pinball_p50_h", "pinball_p90_h", "mean_pinball_h", "coverage_p10",
           "coverage_p90", "interval_coverage_80", "interval_width_h")


def month(seconds):
    return pd.to_datetime(seconds, unit="s", utc=True).dt.tz_convert(
        "America/Los_Angeles").dt.strftime("%Y-%m").to_numpy()


def forecasts(df, model):
    """Columns of row-wise losses; reduce squared loss before applying sqrt."""
    y = df[TARGET].to_numpy(dtype=float)
    if model in POINT:
        values = df[[model + "_point"]].to_numpy(dtype=float)
        center = values[:, 0]
    else:
        values = df[[model + "_q" + str(p) for p in (10, 50, 90)]].to_numpy(dtype=float)
        center = values[:, 1]
    valid = np.isfinite(values).all(axis=1)
    if np.any(np.isfinite(values).any(axis=1) != valid):
        raise ValueError(f"{model}: partial quantile vector")
    if np.isinf(values).any() or (values[valid] < 0).any() or (np.diff(values[valid], axis=1) < 0).any():
        raise ValueError(f"{model}: infinite, negative or crossed forecasts")
    err = y - center
    result = [np.abs(err), err**2, err]
    if model in DISTRIBUTION:
        residual = y[:, None] - values
        tau = np.array([.1, .5, .9])
        pinball = np.maximum(tau * residual, (tau - 1) * residual)
        result.extend([*pinball.T, pinball.mean(axis=1), y <= values[:, 0],
                       y <= values[:, 2], (values[:, 0] <= y) & (y <= values[:, 2]),
                       values[:, 2] - values[:, 0]])
    return np.column_stack(result), valid


def strata(df):
    n = len(df)
    hist = df.user_history_n.fillna(0).to_numpy()
    groups = {
        "arrival_day_type": np.where(df.weekend == 1, "weekend", "weekday"),
        "arrival_hour": np.array(["00-05", "06-11", "12-17", "18-23"])[df.arrival_hour.to_numpy(dtype=int)//6],
        "info_state": np.where(df.info_complete == 1, "complete", "incomplete"),
        "user_history": np.select([df.identity_visible == 0, hist == 0, hist < 5, hist < 10, hist < 20],
                                  ["unknown_id", "0", "1-4", "5-9", "10-19"], default="20+"),
    }
    common = np.flatnonzero(df.user_median_point.notna().to_numpy())
    yield "all", "all", np.arange(n)
    yield "common_support", "user_median_available", common
    for grouping, values in groups.items():
        for group in sorted(set(values)):
            yield grouping, group, np.flatnonzero(values == group)


def scores(df, site, split):
    masks = {"all": np.ones(len(df), dtype=bool)}
    masks.update({e: df[e].to_numpy(dtype=bool) for e in EVENTS})
    masks["grid_after_arrival"] = masks["at_grid"] & ~masks["at_arrival"]
    groups = list(strata(df))
    months = month(df.decision_time)
    sessions = df.sid.to_numpy()
    slots = []
    for event, flag in masks.items():
        for grouping, group, indices in groups:
            slots.append((event, grouping, group, indices[flag[indices]]))
        if event in ("all", "at_arrival"):
            for period in sorted(set(months)):
                slots.append((event, "decision_month", period, np.flatnonzero(flag & (months == period))))

    output = []
    for model in (*POINT, *DISTRIBUTION):
        losses, valid = forecasts(df, model)
        for event, grouping, group, offered in slots:
            eligible = offered[valid[offered]]
            n_sessions = np.unique(sessions[offered]).size
            usersessions, inv, counts = np.unique(sessions[eligible], return_inverse=True, return_counts=True)
            header = dict(site=site, split=split, event=event, grouping=grouping, group=group,
                          model=model, eligible_rows=len(offered), scored_rows=len(eligible),
                          eligible_sessions=n_sessions, scored_sessions=len(usersessions))
            weighted_rows = losses[eligible]
            for weighting in ("decision", "session"):
                row = dict(**header, weighting=weighting)
                if len(usersessions) >= 2:
                    if weighting == "decision":
                        mean = weighted_rows.mean(axis=0)
                    else:
                        weights = 1.0 / counts[inv]
                        mean = np.einsum("i,ij->j", weights, weighted_rows) / len(usersessions)
                    mean[1] = np.sqrt(mean[1])
                    row.update(zip(METRICS, mean))
                    if model in POINT:
                        # All three point baselines estimate the conditional median.
                        row["pinball_p50_h"] = mean[0] / 2
                output.append(row)
    return output


def arrival_distribution(df, site):
    arrivals = df.loc[df.at_arrival == 1].copy()
    arrivals["arrival_month"] = month(arrivals.decision_time)
    output = []
    for split, block in arrivals.groupby("split", observed=True):
        periods = [("all", block), *block.groupby("arrival_month")]
        for period, data in periods:
            row = dict(site=site, split=split, arrival_month=period, sessions=len(data))
            if len(data) >= 2:
                q = data[TARGET].quantile([.1, .5, .9])
                row.update(dwell_p10_h=q.loc[.1], dwell_p50_h=q.loc[.5], dwell_p90_h=q.loc[.9],
                           complete_fraction=data.info_complete.mean(), identity_fraction=data.identity_visible.mean(),
                           weekend_fraction=data.weekend.mean(), morning_06_11_fraction=data.arrival_hour.between(6, 11).mean())
            output.append(row)
    return output


def evaluate(site, folder):
    df = pd.read_parquet(folder / "decisions.parquet", columns=FIELDS)
    arrival_rows = df.loc[df.at_arrival == 1]
    if arrival_rows.sid.duplicated().any() or len(arrival_rows) != df.sid.nunique():
        raise ValueError(f"{site}: arrival uniqueness failed")
    if (df.groupby("sid").split.nunique() != 1).any() or df.duplicated(KEYS[:2]).any():
        raise ValueError(f"{site}: duplicate decisions or session split leakage")
    if not (np.isfinite(df[TARGET]) & (df[TARGET] > 0)).all():
        raise ValueError(f"{site}: invalid label")
    drift = arrival_distribution(df, site)
    holdout = df.loc[df.split.isin(["validation", "test"])].reset_index(drop=True)
    preds = pd.read_parquet(folder / "predictions.parquet")
    keys = pd.MultiIndex.from_frame(holdout[KEYS])
    forecasts_by_key = preds.set_index(KEYS)
    if not forecasts_by_key.index.is_unique or len(preds) != len(keys) or not keys.isin(forecasts_by_key.index).all():
        raise ValueError(f"{site}: holdout prediction keys do not match")
    data = pd.concat([holdout, forecasts_by_key.reindex(keys).reset_index(drop=True)], axis=1)
    output = []
    for split, block in data.groupby("split", observed=True):
        output.extend(scores(block, site, split))
    return output, drift


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", required=True, type=Path)
    parser.add_argument("--results", type=Path, required=True)
    args = parser.parse_args()
    rows, drift = [], []
    for site in ("jpl", "caltech"):
        scores_site, drift_site = evaluate(site, args.data_root / site)
        rows.extend(scores_site)
        drift.extend(drift_site)
    args.results.mkdir(parents=True, exist_ok=True)
    for records, filename in ((rows, "forecast_metrics.csv"), (drift, "arrival_drift.csv")):
        pd.DataFrame(records).to_csv(args.results / filename, index=False, float_format="%.8f", lineterminator="\n")


if __name__ == "__main__":
    main()
