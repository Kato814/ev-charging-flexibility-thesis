"""Post-hoc evaluation of frozen connection-duration forecasts; no model is refitted."""

import argparse
import csv
import gzip
import json
import os
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import pandas as pd

REPOSITORY = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPOSITORY))
from prediction.scripts.evaluate_remaining import (
    DISTRIBUTION,
    EVENTS,
    KEYS,
    METRICS,
    POINT,
    TARGET,
    forecasts,
)
from scripts.build_asof import digest, timestamp


PHASES = (
    "before_done",
    "at_done",
    "after_done",
    "done_missing",
    "done_before_connection",
    "done_after_disconnect",
    "done_unparseable",
)
TARGETS = ("connection_time_h", "done_time_clipped_h", "done_time_strictly_before_h")
CURRENT = ("positive", "zero", "unknown")
RECENT = (
    "exact_positive",
    "exact_zero",
    "previous_1to60s_positive",
    "previous_1to60s_zero",
    "unknown",
)


def heldout(site, metadata, predictions):
    frozen = predictions / site
    rows = pd.read_parquet(
        frozen / "decisions.parquet",
        columns=[*KEYS, TARGET, *EVENTS],
        filters=[("split", "in", ["validation", "test"])],
    )
    predict = pd.read_parquet(frozen / "predictions.parquet")
    if not rows[KEYS].equals(predict[KEYS]) or rows.duplicated(KEYS).any():
        raise ValueError(f"{site}: frozen predictions and decisions differ in identity or order")
    return attach_done_labels(site, pd.concat([rows, predict.drop(columns=KEYS)], axis=1), metadata)


def attach_done_labels(site, rows, metadata):
    """Attach retrospective labels by audited ID; never use returned labels as input features."""
    source = metadata / site
    manifest = json.loads((source / "asof-manifest.json").read_text(encoding="utf-8"))
    if digest(source / "sessions.jsonl") != manifest["input_sha256"]:
        raise ValueError(f"{site}: source snapshot digest mismatch")
    with gzip.open(source / "asof-identities.csv.gz", "rt", encoding="utf-8", newline="") as stream:
        private_keys = {r["session_id"]: int(r["session_key"]) for r in csv.DictReader(stream)}
    required = set(rows.sid)
    records = []
    with (source / "sessions.jsonl").open(encoding="utf-8-sig") as stream:
        for line in stream:
            raw = json.loads(line)
            sid = private_keys.get(str(raw["sessionID"]))
            if sid not in required:
                continue
            start, end = timestamp(raw.get("connectionTime")), timestamp(raw.get("disconnectTime"))
            value = raw.get("doneChargingTime")
            done = timestamp(value)
            if done is None:
                phase = "done_missing" if value is None or value == "" else "done_unparseable"
            elif done < start:
                phase = "done_before_connection"
            elif done > end:
                phase = "done_after_disconnect"
            else:
                phase = "valid"
            records.append((sid, start, end, done, phase))
    lookup = pd.DataFrame(records, columns=["sid", "start", "end", "done", "done_state"])
    if lookup.sid.duplicated().any() or set(lookup.sid) != required:
        raise ValueError(f"{site}: one-to-one metadata lookup failed")
    rows = rows.merge(lookup, on="sid", validate="many_to_one", sort=False)
    now = rows.decision_time.to_numpy()
    if ((now < rows.start) | (now >= rows.end)).any():
        raise ValueError("Decision falls outside the physical connection")
    if not np.allclose(rows[TARGET], (rows.end - now) / 3600, rtol=0, atol=0.5 / 3600):
        raise ValueError(
            "Frozen remaining-connection label differs from independently linked timestamps"
        )
    rows["phase"] = np.select(
        [
            rows.done_state.eq("valid") & (now < rows.done),
            rows.done_state.eq("valid") & (now == rows.done),
            rows.done_state.eq("valid") & (now > rows.done),
        ],
        PHASES[:3],
        default=rows.done_state,
    )
    rows["connection_time_h"] = rows[TARGET]
    rows["done_time_clipped_h"] = (
        ((rows.done - now) / 3600).clip(lower=0).where(rows.done_state.eq("valid"))
    )
    rows["done_time_strictly_before_h"] = ((rows.done - now) / 3600).where(
        rows.phase.eq("before_done")
    )
    return rows


def measured_status(trace, moments, start, end):
    """Return as-of states and a separate retrospective last-positive timestamp.

    The latter uses observed seconds in [connection, disconnect]. Missing/all-zero
    data have no positive-time label. An unplaced timestamp or an invalid/conflicting
    reading at or after the last definite positive makes its order indeterminate.
    """
    status = np.full(len(moments), "unknown", dtype=object)
    recent = status.copy()
    exact_amperes = np.full(len(moments), np.nan)
    obj = trace.get("chargingCurrent")
    if not isinstance(obj, dict):
        return status, recent, exact_amperes, np.nan
    ts, amps = obj.get("timestamps"), obj.get("current")
    if not isinstance(ts, list) or not isinstance(amps, list) or len(ts) != len(amps):
        return status, recent, exact_amperes, np.nan
    readings = {}
    unplaced = False
    for raw_ts, raw_amp in zip(ts, amps):
        when = timestamp(raw_ts)
        if when is None:
            unplaced = True
            continue
        if not start <= when <= end:
            continue
        try:
            value = float(raw_amp) if not isinstance(raw_amp, bool) else float("nan")
        except (TypeError, ValueError):
            value = float("nan")
        if not np.isfinite(value) or value < 0:
            value = np.nan
        if when in readings and readings[when] != value:
            value = np.nan
        readings[when] = value
    if not readings:
        return status, recent, exact_amperes, np.nan
    times = np.array(sorted(readings))
    values = np.array([readings[t] for t in times])
    location = np.searchsorted(times, moments, side="right") - 1
    safe = np.maximum(location, 0)
    age = moments - times[safe]
    recent_ok = (location >= 0) & np.isfinite(values[safe]) & (age <= 60)
    exact = recent_ok & (age == 0)
    exact_amperes[exact] = values[safe[exact]]
    positive, zero = (values[safe] > 0), (values[safe] == 0)
    status[exact & positive], status[exact & zero] = "positive", "zero"
    recent[exact & positive], recent[exact & zero] = "exact_positive", "exact_zero"
    recent[recent_ok & (age > 0) & positive] = "previous_1to60s_positive"
    recent[recent_ok & (age > 0) & zero] = "previous_1to60s_zero"
    positive_seconds = times[values > 0]
    last_positive = np.nan
    if not unplaced and len(positive_seconds):
        candidate = positive_seconds[-1]
        if np.isfinite(values[times >= candidate]).all():
            last_positive = candidate
    return status, recent, exact_amperes, last_positive


def trace_cohort(frame, folder, scope):
    cohort = pd.read_csv(folder / "cohort.csv", dtype={"_id": str, "sessionID": str})
    if cohort.sid.duplicated().any() or set(frame.sid) != set(cohort.sid):
        raise ValueError("Trace cohort must enumerate the entire frozen JPL test split")
    if scope == "sample":
        cohort = cohort[cohort.sampled == 1]
    grouped = frame[frame.sid.isin(cohort.sid)].copy().reset_index(drop=True)
    groups = grouped.groupby("sid", sort=False).indices
    exact, recent = (np.full(len(grouped), "unknown", dtype=object) for _ in range(2))
    amperes = np.full(len(grouped), np.nan)
    last_positive = np.full(len(grouped), np.nan)
    when = grouped.decision_time.to_numpy()
    for row in cohort.to_dict("records"):
        path = folder / "traces" / (row["_id"] + ".json.gz")
        if not path.is_file():
            raise FileNotFoundError(f"{scope} cohort incomplete; missing a cached official trace")
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            trace = json.load(stream)
        if str(trace.get("_id")) != row["_id"] or str(trace.get("sessionID")) != row["sessionID"]:
            raise ValueError("Trace key differs from cohort")
        ix = groups[row["sid"]]
        start, end = grouped.at[ix[0], "start"], grouped.at[ix[0], "end"]
        if (
            timestamp(trace.get("connectionTime")) != start
            or timestamp(trace.get("disconnectTime")) != end
        ):
            raise ValueError("Metadata and trace times differ")
        exact[ix], recent[ix], amperes[ix], last_positive[ix] = measured_status(
            trace, when[ix], start, end
        )
    grouped["current_exact"] = exact
    grouped["current_recent"] = recent
    grouped["exact_current_a"] = amperes
    grouped["current_exact_phase"] = grouped.phase + "/" + grouped.current_exact
    grouped["last_observed_positive_phase"] = np.select(
        [when < last_positive, when == last_positive, when > last_positive],
        ["before_last_positive", "at_last_positive", "after_last_positive"],
        default="unknown",
    )
    grouped["last_positive_time_clipped_h"] = np.maximum((last_positive - when) / 3600, 0)
    return grouped


def event_masks(frame):
    return {
        "all": np.ones(len(frame), dtype=bool),
        "at_arrival": frame.at_arrival.to_numpy(dtype=bool),
        "at_first_complete": frame.at_first_complete.to_numpy(dtype=bool),
        "at_revision": frame.at_revision.to_numpy(dtype=bool),
        "grid_after_arrival": frame.at_grid.to_numpy(dtype=bool)
        & (frame.decision_time > frame.start).to_numpy(),
    }


def score(
    site,
    split,
    frame,
    cohort,
    grouping,
    targets=TARGETS,
    models=(*POINT, *DISTRIBUTION),
    include_reference_groups=True,
):
    groups = [("all", "all", np.ones(len(frame), dtype=bool))]
    if include_reference_groups and "done_state" in frame:
        groups.append(
            ("valid_done_pool", "same_valid_done_cohort", frame.done_state.eq("valid").to_numpy())
        )
    if include_reference_groups and "user_median_point" in frame:
        groups.append(
            ("common_support", "user_median_available", frame.user_median_point.notna().to_numpy())
        )
    for name, field, values in grouping:
        series = frame[field].to_numpy()
        groups.extend((name, v, series == v) for v in values)
    sessions = frame.sid.to_numpy()
    amps = frame.exact_current_a.to_numpy() if "exact_current_a" in frame else None
    slots = []
    for event, event_mask in event_masks(frame).items():
        n_events = int(event_mask.sum())
        n_event_sessions = len(np.unique(sessions[event_mask]))
        for stratification, stratum, group_mask in groups:
            idx = np.flatnonzero(event_mask & group_mask)
            amplitude = {}
            if amps is not None:
                ge1 = idx[amps[idx] >= 1]
                positive = idx[amps[idx] > 0]
                amplitude = dict(
                    exact_ge1a_rows=len(ge1), exact_ge1a_sessions=len(np.unique(sessions[ge1]))
                )
                if len(np.unique(sessions[positive])) >= 2:
                    amplitude["exact_positive_median_a"] = float(np.median(amps[positive]))
            slots.append(
                (
                    event,
                    stratification,
                    stratum,
                    n_events,
                    n_event_sessions,
                    idx,
                    len(np.unique(sessions[idx])),
                    amplitude,
                )
            )
    output = []
    for target in targets:
        y = frame[target].to_numpy(dtype=float)
        usable = np.isfinite(y)
        model_data = frame.copy(deep=False)
        model_data[TARGET] = y
        for model in models:
            losses, forecast_ok = forecasts(model_data, model)
            for (
                event,
                stratification,
                stratum,
                n_events,
                n_event_sessions,
                idx,
                n_group_sessions,
                amplitude,
            ) in slots:
                labels = idx[usable[idx]]
                valid = labels[forecast_ok[labels]]
                n_scored_sessions, inv, ns = np.unique(
                    sessions[valid], return_inverse=True, return_counts=True
                )
                n_scored_sessions = len(n_scored_sessions)
                common = dict(
                    site=site,
                    split=split,
                    cohort=cohort,
                    event=event,
                    stratification=stratification,
                    stratum=stratum,
                    target=target,
                    model=model,
                    event_rows=n_events,
                    event_sessions=n_event_sessions,
                    stratum_rows=len(idx),
                    stratum_sessions=n_group_sessions,
                    label_rows=len(labels),
                    label_sessions=len(np.unique(sessions[labels])),
                    scored_rows=len(valid),
                    scored_sessions=n_scored_sessions,
                    **amplitude,
                )
                for weighting in ("decision_equal", "session_equal"):
                    row = dict(common, weighting=weighting)
                    if n_scored_sessions >= 2:
                        x = losses[valid]
                        if weighting == "decision_equal":
                            mean = x.mean(axis=0)
                        else:
                            mean = np.einsum("i,ij->j", 1 / ns[inv], x) / n_scored_sessions
                        mean[1] = np.sqrt(mean[1])
                        row.update(zip(METRICS, mean))
                        if model in POINT:
                            row["pinball_p50_h"] = mean[0] / 2
                    output.append(row)
    return output


def write_metrics(records, path):
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        pd.DataFrame(records).to_csv(
            temporary, index=False, lineterminator="\n", float_format="%.10g"
        )
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--audit-root", required=True, type=Path, help="Private audited session JSONL and keys"
    )
    parser.add_argument(
        "--prediction-root",
        required=True,
        type=Path,
        help="Private frozen decisions and predictions",
    )
    parser.add_argument("--trace-root", type=Path, help="Private JPL cohort and trace cache")
    parser.add_argument("--results", required=True, type=Path)
    parser.add_argument("--mode", choices=("metadata", "current", "both"), default="both")
    parser.add_argument("--trace-scope", choices=("sample", "all"), default="all")
    args = parser.parse_args()
    if args.mode != "metadata" and args.trace_root is None:
        parser.error("--trace-root required for current evaluation")
    args.results.mkdir(parents=True, exist_ok=True)
    metadata = []
    for site in ("jpl", "caltech") if args.mode != "current" else ("jpl",):
        data = heldout(site, args.audit_root, args.prediction_root)
        if args.mode != "current":
            for split, df in data.groupby("split", sort=False):
                metadata.extend(
                    score(site, split, df, "all_frozen", [("done_phase", "phase", PHASES)])
                )
        if site == "jpl" and args.mode != "metadata":
            subset = trace_cohort(
                data[data.split == "test"], args.trace_root / site, args.trace_scope
            )
            current = score(
                site,
                "test",
                subset,
                "traces_" + args.trace_scope,
                [
                    ("same_second_current", "current_exact", CURRENT),
                    ("current_within_60s", "current_recent", RECENT),
                    (
                        "same_second_x_done",
                        "current_exact_phase",
                        [phase + "/" + state for phase in PHASES for state in CURRENT],
                    ),
                ],
            )
            name = (
                "phase_current_forecast_metrics.csv"
                if args.trace_scope == "all"
                else "phase_sample_current_forecast_metrics.csv"
            )
            write_metrics(current, args.results / name)
            sampled_endpoint = score(
                site,
                "test",
                subset,
                "traces_" + args.trace_scope,
                [
                    (
                        "last_observed_positive",
                        "last_observed_positive_phase",
                        (
                            "before_last_positive",
                            "at_last_positive",
                            "after_last_positive",
                            "unknown",
                        ),
                    )
                ],
                targets=("connection_time_h", "last_positive_time_clipped_h"),
                models=("lgbm_quantile",),
                include_reference_groups=False,
            )
            endpoint_name = (
                "last_positive_forecast_metrics.csv"
                if args.trace_scope == "all"
                else "last_positive_sample_forecast_metrics.csv"
            )
            write_metrics(sampled_endpoint, args.results / endpoint_name)
            print(
                f"JPL {args.trace_scope} current: {subset.sid.nunique()} sessions, {len(subset)} decisions, {len(current)} rows"
            )
    if metadata:
        write_metrics(metadata, args.results / "phase_forecast_metrics.csv")
        print(f"Done-phase metadata: {len(metadata)} aggregate rows")


if __name__ == "__main__":
    main()
