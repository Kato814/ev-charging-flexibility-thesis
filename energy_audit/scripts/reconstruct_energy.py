"""Offline JPL energy audit. Raw traces and row-level products stay outside Git.

Primary convention: single-phase 208 V, PF=1, zero-order hold for at most 60 s.
Integrals cover supported time only. A strict cumulative estimate requires all
elapsed seconds to be supported; an arrival has cumulative energy zero by definition.
As-of calculations assume that the sensor value was available at its recorded
timestamp. The archive does not establish real-time delivery or communication latency.
"""

import argparse
import csv
import gzip
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from build_asof import digest, timestamp

FIELDS = ("scope", "section", "group", "metric", "value", "unit", "denominator")
ROLES = ("at_arrival", "at_first_complete", "at_revision", "at_grid")
PRIMARY = "zoh60_208_pf1"
METHODS = (
    (PRIMARY, "zoh", 60, 208, 1),
    ("zoh15_208_pf1", "zoh", 15, 208, 1),
    ("zoh300_208_pf1", "zoh", 300, 208, 1),
    ("zoh_unlimited_208_pf1", "zoh", np.inf, 208, 1),
    ("trapezoid60_208_pf1", "trapezoid", 60, 208, 1),
    ("trapezoid_unlimited_208_pf1", "trapezoid", np.inf, 208, 1),
    ("zoh60_208_pf095", "zoh", 60, 208, 0.95),
    ("zoh60_230_pf1", "zoh", 60, 230, 1),
    ("zoh60_240_pf1", "zoh", 60, 240, 1),
)
POWER_CASES = [m[0] for m in METHODS]


def as_times(values):
    strings = [v if isinstance(v, str) else None for v in values]
    stamps = (
        pc.strptime(
            pa.array(strings, type=pa.string()),
            "%a, %d %b %Y %H:%M:%S GMT",
            "s",
            error_is_null=True,
        )
        .cast(pa.int64())
        .to_numpy(zero_copy_only=False)
        .astype(float)
    )
    for i in np.flatnonzero(~np.isfinite(stamps)):
        value = timestamp(strings[i])
        if value is not None:
            stamps[i] = value
    return stamps


def currents(values):
    # JSON booleans are not electrical measurements.
    return np.fromiter(
        (float(x) if type(x) in (float, int) else np.nan for x in values), dtype=float
    )


def normalize(doc, start, end):
    obj = doc.get("chargingCurrent")
    obj = obj if isinstance(obj, dict) else {}
    raw_t = obj.get("timestamps")
    raw_a = obj.get("current")
    raw_t = raw_t if isinstance(raw_t, list) else []
    raw_a = raw_a if isinstance(raw_a, list) else []
    t = as_times(raw_t)
    amps = np.full(len(t), np.nan)
    size = min(len(raw_a), len(t))
    amps[:size] = currents(raw_a[:size])
    finite_t = np.isfinite(t)
    dated = t[finite_t]
    inside = finite_t & (t >= start) & (t <= end)
    info = dict(
        channel_present=int(bool(obj)),
        raw_timestamps=len(t),
        raw_values=len(raw_a),
        unparseable_timestamps=int((~finite_t).sum()),
        orphan_values=max(0, len(raw_a) - len(t)),
        unmatched_timestamps=max(0, len(t) - len(raw_a)),
        length_mismatch=int(len(t) != len(raw_a)),
        outside_before=int((dated < start).sum()),
        outside_after=int((dated > end).sum()),
        out_of_order=int(np.any(np.diff(dated) < 0)),
        duplicate_excess=0,
        conflicting_times=0,
        invalid_or_negative_instants=0,
    )
    t, amps = t[inside], amps[inside]
    if len(t):
        order = np.argsort(t, kind="stable")
        t, amps = t[order], amps[order]
        valid = np.isfinite(amps) & (amps >= 0)
        unique, indices = np.unique(t, return_index=True)
        low = np.minimum.reduceat(np.where(valid, amps, np.inf), indices)
        high = np.maximum.reduceat(np.where(valid, amps, -np.inf), indices)
        all_valid = np.logical_and.reduceat(valid, indices)
        mixed = np.logical_or.reduceat(valid, indices) & ~all_valid
        disagree = (high > low) | mixed
        info.update(
            duplicate_excess=len(t) - len(unique),
            conflicting_times=int(disagree.sum()),
            invalid_or_negative_instants=int((~all_valid).sum()),
        )
        t, amps = unique, np.where(all_valid & ~disagree, low, np.nan)
    good_t = t[np.isfinite(amps)]
    gaps = np.diff(good_t)
    info.update(
        valid_in_window_instants=len(good_t),
        max_gap_s=np.max(gaps) if len(gaps) else np.nan,
        median_gap_s=np.median(gaps) if len(gaps) else np.nan,
        p90_gap_s=np.quantile(gaps, 0.9) if len(gaps) else np.nan,
        first_delay_s=good_t[0] - start if len(good_t) else np.nan,
        last_to_disconnect_s=end - good_t[-1] if len(good_t) else np.nan,
    )
    for limit in (15, 60, 300):
        info[f"gaps_over_{limit}s"] = int((gaps > limit).sum())
    return t, amps, info


def held_integral(t, amps, query, cap):
    """Ampere-seconds, supported seconds, as-of amperes and age. Never uses a later reading."""
    query = np.asarray(query, dtype=float)
    zeros = np.zeros(len(query))
    absent = np.full(len(query), np.nan)
    if not len(t):
        return zeros, zeros.copy(), absent, absent.copy()
    valid = np.isfinite(amps)
    durations = np.minimum(np.diff(t), cap) * valid[:-1]
    prefix_coverage = np.r_[0.0, np.cumsum(durations)]
    prefix_area = np.r_[0.0, np.cumsum(durations * np.nan_to_num(amps[:-1]))]
    indices = np.searchsorted(t, query, side="right") - 1
    safe = np.maximum(indices, 0)
    selected = indices >= 0
    age = np.where(selected, query - t[safe], np.nan)
    extension = np.where(selected & valid[safe], np.minimum(age, cap), 0.0)
    cover = np.where(selected, prefix_coverage[safe], 0.0) + extension
    area = np.where(selected, prefix_area[safe], 0.0) + extension * np.nan_to_num(
        amps[safe]
    )
    power = np.where(selected & valid[safe] & (age <= cap), amps[safe], np.nan)
    return area, cover, power, age


def retrospective_trapezoid(t, amps, cap):
    """Only pairs within the observed window and gap cap; no prefix or tail fill."""
    step = np.diff(t)
    good = np.isfinite(amps[:-1]) & np.isfinite(amps[1:]) & (step <= cap)
    return np.sum(step[good] * (amps[:-1][good] + amps[1:][good]) / 2), np.sum(
        step[good]
    )


def session_terminal(t, a, meta, start, end):
    duration = end - start
    records = {}
    for key, method, cap, volts, pf in METHODS:
        if method == "zoh":
            area, covered, _, _ = held_integral(t, a, [end], cap)
            area, covered = area[0], covered[0]
        else:
            area, covered = retrospective_trapezoid(t, a, cap)
        records[key] = area * volts * pf / 3_600_000 if covered > 0 else np.nan
        records[key + "_coverage"] = covered / duration
    return dict(meta, **records)


def decision_frame(group, t, amps, start, sample, weight):
    out = group.copy()
    query = out.decision_time.to_numpy()
    elapsed = query - start
    if np.any(elapsed < 0):
        raise ValueError("Decision precedes connection")
    area, covered, current, age = held_integral(t, amps, query, 60)
    baseline = elapsed == 0
    strict = covered == elapsed
    out["sampled"], out["weight"] = sample, weight
    out["arrival_zero"] = baseline
    out["covered_seconds"] = covered
    out["missing_seconds"] = elapsed - covered
    out["covered_fraction"] = np.divide(
        covered, elapsed, out=np.full(len(group), np.nan), where=elapsed > 0
    )
    out["strict"] = strict
    out["partial_kwh"] = np.where(
        baseline | (covered > 0), area * 208 / 3_600_000, np.nan
    )
    out["strict_kwh"] = np.where(strict, out["partial_kwh"], np.nan)
    out["age_s"] = age
    out["power_kw"] = current * 208 / 1000
    out["power_exact"] = np.isfinite(current) & (age == 0)
    requested = out.requested_kwh.to_numpy(dtype=float)
    positive = np.isfinite(requested) & (requested > 0)
    out["positive"] = positive
    out["status"] = np.select(
        [
            out.declaration_conflict == 1,
            positive & (out.info_complete == 1),
            positive & (out.departure_expired == 1),
            positive,
        ],
        [
            "conflicting",
            "positive_future_departure",
            "positive_expired_departure",
            "positive_missing_departure",
        ],
        default="no_positive_request",
    )
    out["signed_request_balance_kwh"] = np.where(
        positive & strict, requested - out.strict_kwh, np.nan
    )
    out["floored_request_balance_kwh"] = out.signed_request_balance_kwh.clip(lower=0)
    return out


def numeric(frame, column):
    return frame[column].dropna().to_numpy(dtype=float)


def summarize_terminal(df, scope):
    output = []

    def add(section, group, metric, value, unit, denominator):
        output.append((scope, section, group, metric, value, unit, denominator))

    n = len(df)
    for field in ("channel_present", "length_mismatch", "out_of_order"):
        add(
            "trace_quality",
            "all",
            field + "_sessions",
            int(df[field].sum()),
            "sessions",
            n,
        )
    for field in (
        "raw_timestamps",
        "valid_in_window_instants",
        "unparseable_timestamps",
        "orphan_values",
        "unmatched_timestamps",
        "outside_before",
        "outside_after",
        "duplicate_excess",
        "conflicting_times",
        "invalid_or_negative_instants",
        "gaps_over_15s",
        "gaps_over_60s",
        "gaps_over_300s",
    ):
        add("trace_quality", "all", field + "_sum", int(df[field].sum()), "events", n)
        add(
            "trace_quality",
            "all",
            field + "_positive_sessions",
            int((df[field] > 0).sum()),
            "sessions",
            n,
        )
    for field in (
        "median_gap_s",
        "p90_gap_s",
        "max_gap_s",
        "first_delay_s",
        "last_to_disconnect_s",
    ):
        values = numeric(df, field)
        if len(values):
            for q in (0.5, 0.9, 0.99, 1):
                add(
                    "trace_quality",
                    "all",
                    f"{field}_p{int(q*100)}",
                    float(np.quantile(values, q)),
                    "seconds",
                    len(values),
                )
    # All method comparisons share the same sessions, including the trapezoid sensitivity.
    common = df[POWER_CASES].notna().all(axis=1) & df.reference.notna()
    for method in POWER_CASES:
        frac = df[method + "_coverage"]
        for name, mask in (
            ("common_any_support", common),
            ("own_ge95pct_support", frac >= 0.95),
            ("own_full_support", frac == 1),
        ):
            sel = df[mask & df.reference.notna() & df[method].notna()]
            group = method + "/" + name
            add("terminal_error", group, "paired", len(sel), "sessions", n)
            if sel.empty:
                continue
            ref, estimate, weights = (
                sel.reference.to_numpy(),
                sel[method].to_numpy(),
                sel.weight.to_numpy(),
            )
            err = estimate - ref
            absolute = np.abs(err)
            for key, value in (
                ("measured_reference_total", sum(ref)),
                ("supported_estimate_total", sum(estimate)),
                ("bias", np.mean(err)),
                ("signed_median", np.median(err)),
                ("mae", np.mean(absolute)),
                ("absolute_p90", np.quantile(absolute, 0.9)),
                ("rmse", np.sqrt(np.mean(err**2))),
                ("design_weighted_bias", np.average(err, weights=weights)),
                ("design_weighted_mae", np.average(absolute, weights=weights)),
            ):
                add("terminal_error", group, key, float(value), "kWh", len(sel))
            add(
                "terminal_error",
                group,
                "median_supported_fraction",
                float(frac[sel.index].median()),
                "fraction",
                len(sel),
            )
        for threshold in (0, 0.95, 0.99, 1):
            keep = frac > 0 if threshold == 0 else frac >= threshold
            add(
                "terminal_coverage",
                method,
                f"support_{threshold:g}",
                int(keep.sum()),
                "sessions",
                n,
            )
    return output


def summarize_decisions(df, scope):
    output = []

    def stats(role, status, frame):
        n = len(frame)
        group = role + "/" + status

        def add(metric, value, unit, denominator):
            output.append(
                (scope, "decision_energy", group, metric, value, unit, denominator)
            )

        add("rows", n, "decisions", len(by_role))
        add(
            "unique_sessions",
            int(frame.sid.nunique()),
            "sessions",
            int(by_role.sid.nunique()),
        )
        if status == "all":
            # Restrict to decisions of this role before comparing per session.
            eligible_sessions = frame.sid.nunique()
            observed_positive = frame.loc[frame.positive, "sid"].nunique()
            add(
                "sessions_never_observable_positive_in_group",
                int(eligible_sessions - observed_positive),
                "sessions",
                int(eligible_sessions),
            )
        for key, mask in (
            ("positive_request", frame.positive),
            ("no_observable_positive_request", ~frame.positive),
            ("zero_at_connection", frame.arrival_zero),
            ("strict_cumulative", frame.strict),
            ("strict_after_connection", frame.strict & ~frame.arrival_zero),
            ("any_supported_after_connection", frame.covered_seconds > 0),
            (
                "near_complete_partial_only",
                (frame.covered_fraction >= 0.95) & ~frame.strict,
            ),
            ("asof_power", frame.power_kw.notna()),
            ("power_exact_timestamp", frame.power_exact),
            ("power_short_hold", frame.power_kw.notna() & ~frame.power_exact),
            ("signed_balance_available", frame.signed_request_balance_kwh.notna()),
        ):
            add(key + "_n", int(mask.sum()), "decisions", n)
        positive = frame.positive
        add(
            "balance_available_among_positive",
            int(frame.signed_request_balance_kwh.notna().sum()),
            "decisions",
            int(positive.sum()),
        )
        later = ~frame.arrival_zero
        add(
            "strict_given_post_connection",
            int((later & frame.strict).sum()),
            "decisions",
            int(later.sum()),
        )
        add(
            "balance_available_among_positive_post_connection",
            int((later & frame.signed_request_balance_kwh.notna()).sum()),
            "decisions",
            int((later & positive).sum()),
        )
        for column, unit in (
            ("strict_kwh", "kWh"),
            ("partial_kwh", "kWh_supported_only"),
            ("power_kw", "kW"),
            ("missing_seconds", "seconds"),
            ("signed_request_balance_kwh", "kWh"),
            ("floored_request_balance_kwh", "kWh"),
        ):
            arr = numeric(frame, column)
            if len(arr):
                for key, value in (
                    ("mean", np.mean(arr)),
                    ("p10", np.quantile(arr, 0.1)),
                    ("median", np.median(arr)),
                    ("p90", np.quantile(arr, 0.9)),
                ):
                    add(column + "_" + key, float(value), unit, len(arr))
        balance = numeric(frame, "signed_request_balance_kwh")
        add(
            "signed_balance_below_zero",
            int((balance < 0).sum()),
            "decisions",
            len(balance),
        )

    for role, mask in (
        ("all", np.ones(len(df), dtype=bool)),
        ("arrival", df.at_arrival == 1),
        ("first_complete", df.at_first_complete == 1),
        ("revision", df.at_revision == 1),
        ("strictly_later_grid", (df.at_grid == 1) & (df.at_arrival == 0)),
    ):
        by_role = df[mask]
        stats(role, "all", by_role)
        # These hypothetical power ceilings apply only to unsupported seconds.
        # They do not bound metering, voltage, PF or hold errors on supported time.
        eligible = by_role[
            by_role.positive & ~by_role.arrival_zero & (by_role.covered_seconds > 0)
        ]
        for population, subset in (
            ("at_least_some_support", eligible),
            ("incomplete_support_only", eligible[~eligible.strict]),
        ):
            count = len(subset)
            for cap_kw in (6.6, 10):
                group = f"{role}/positive_{population}/assumed_{cap_kw:g}kW"
                prefix = (scope, "missing_energy_scenario", group)
                output.append(
                    (*prefix, "eligible_decisions", count, "decisions", len(by_role))
                )
                width = subset.missing_seconds.to_numpy() * cap_kw / 3600
                if count:
                    for quant, q in (("median", 0.5), ("p90", 0.9)):
                        output.append(
                            (
                                *prefix,
                                f"missing_width_{quant}",
                                float(np.quantile(width, q)),
                                "kWh",
                                count,
                            )
                        )
                for limit in (0.1, 0.5):
                    output.append(
                        (
                            *prefix,
                            f"width_le_{limit:g}kWh",
                            int((width <= limit).sum()),
                            "decisions",
                            count,
                        )
                    )
        for status in (
            "positive_future_departure",
            "positive_expired_departure",
            "positive_missing_departure",
            "no_positive_request",
            "conflicting",
        ):
            stats(role, status, by_role[by_role.status == status])
    return output


def write_public(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as tmp:
        new = Path(tmp) / path.name
        with new.open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(FIELDS)
            writer.writerows(rows)
        os.replace(new, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--energy-root", type=Path, default=ROOT.parent / "acn-energy-private"
    )
    parser.add_argument(
        "--metadata-root", type=Path, default=ROOT.parent / "acn-data-audit-private"
    )
    parser.add_argument(
        "--decisions-root", type=Path, default=ROOT.parent / "acn-remaining-private"
    )
    parser.add_argument("--scope", choices=("sample", "both"), default="both")
    parser.add_argument("--results", type=Path, default=ROOT / "energy_audit/results")
    parser.add_argument("--self-check", action="store_true")
    args = parser.parse_args()
    if args.self_check:
        self_check()
        return
    folder = (args.energy_root / "jpl").resolve()
    if folder.is_relative_to(ROOT):
        raise ValueError(
            "Private trace and reconstructed data directories must be outside the repository"
        )
    with (folder / "cohort.csv").open(encoding="utf-8-sig") as f:
        cohort = list(csv.DictReader(f))
    sample_ids = {int(r["sid"]) for r in cohort if r["sampled"] == "1"}
    if (
        len(cohort) != 3914
        or len(sample_ids) != 400
        or len({r["_id"] for r in cohort}) != len(cohort)
        or len({int(r["sid"]) for r in cohort}) != len(cohort)
    ):
        raise ValueError("Unexpected target cohort or duplicate trace IDs")
    selected = (
        cohort
        if args.scope == "both"
        else [r for r in cohort if int(r["sid"]) in sample_ids]
    )
    missing = sum(
        not (folder / "traces" / (r["_id"] + ".json.gz")).is_file() for r in selected
    )
    if missing:
        raise SystemExit(
            f"{missing} target trace responses pending; no aggregates written"
        )
    metadata = args.metadata_root / "jpl"
    if (
        digest(metadata / "sessions.jsonl")
        != json.loads((metadata / "manifest.json").read_text(encoding="utf-8"))[
            "sha256"
        ]
    ):
        raise ValueError("Metadata snapshot hash mismatch")
    wanted = {r["_id"] for r in selected}
    raw = {}
    order = []
    with (metadata / "sessions.jsonl").open(encoding="utf-8-sig") as f:
        for line in f:
            r = json.loads(line)
            order.append((timestamp(r["connectionTime"]), r["sessionID"], r["_id"]))
            if r["_id"] in wanted:
                raw[r["_id"]] = r
    order.sort()
    if any(
        order[int(r["sid"]) - 1][1:] != (r["sessionID"], r["_id"]) for r in selected
    ):
        raise ValueError("Cohort sid does not identify the original anonymous session")
    cols = [
        "sid",
        "decision_time",
        *ROLES,
        "requested_kwh",
        "info_complete",
        "departure_expired",
        "declaration_conflict",
    ]
    decisions = pd.read_parquet(
        args.decisions_root / "jpl/decisions.parquet",
        columns=cols,
        filters=[("split", "=", "test")],
    )
    grouped = decisions.groupby("sid", sort=False)
    if set(grouped.groups) != {int(r["sid"]) for r in cohort}:
        raise ValueError("Decision index and target cohort differ")
    terminal, frames = [], []
    for member in selected:
        raw_id = member["_id"]
        with gzip.open(
            folder / "traces" / (raw_id + ".json.gz"), "rt", encoding="utf-8"
        ) as f:
            doc = json.load(f)
        r = raw[raw_id]
        if (
            doc.get("_id") != raw_id
            or doc.get("sessionID") != member["sessionID"]
            or r["sessionID"] != member["sessionID"]
        ):
            raise ValueError("Trace and metadata identifier mismatch")
        start, end = timestamp(r["connectionTime"]), timestamp(r["disconnectTime"])
        if start != timestamp(doc.get("connectionTime")) or end != timestamp(
            doc.get("disconnectTime")
        ):
            raise ValueError("Trace and metadata time windows differ")
        t, a, quality = normalize(doc, start, end)
        sid = int(member["sid"])
        weight = float(member["sample_design_weight"]) if sid in sample_ids else 1.0
        quality.update(
            sid=sid,
            reference=float(r["kWhDelivered"]),
            weight=weight,
            sampled=(sid in sample_ids),
        )
        terminal.append(session_terminal(t, a, quality, start, end))
        group = grouped.get_group(sid)
        if not (
            (group.decision_time >= start) & (group.decision_time < end)
        ).all() or group[group.at_arrival == 1].decision_time.tolist() != [start]:
            raise ValueError("Anonymous decision key/time mismatch")
        frames.append(decision_frame(group, t, a, start, sid in sample_ids, weight))
    terminal = pd.DataFrame(terminal)
    decisions = pd.concat(frames, ignore_index=True)
    with TemporaryDirectory(dir=folder) as tmp:
        for name, frame in (("terminal", terminal), ("decisions", decisions)):
            dest = f"reconstructed_{name}_{args.scope}.parquet"
            path = Path(tmp) / dest
            frame.to_parquet(path, index=False)
            os.replace(path, folder / dest)
    term_rows, decision_rows = [], []
    for scope in ("sample400", "full_test") if args.scope == "both" else ("sample400",):
        term = (
            terminal[terminal.sampled].copy()
            if scope == "sample400"
            else terminal.copy()
        )
        dr = decisions[decisions.sampled] if scope == "sample400" else decisions
        if scope == "full_test":
            term["weight"] = 1.0
        term_rows.extend(summarize_terminal(term, scope))
        decision_rows.extend(summarize_decisions(dr, scope))
    write_public(args.results / "energy_reconstruction.csv", term_rows)
    write_public(args.results / "decision_energy.csv", decision_rows)
    print(
        f"{len(terminal)} matched sessions; {len(decisions)} unique decision rows; scope={args.scope}"
    )


def self_check():
    t = np.array([5.0, 15.0, 25.0, 50.0, 150.0])
    amps = np.array([10.0, 20.0, np.nan, 40.0, 100.0])
    q = [0.0, 5.0, 10.0, 15.0, 22.0, 25.0, 45.0, 115.0]
    area, covered, current, _ = held_integral(t, amps, q, 60)
    np.testing.assert_array_equal(area, [0, 0, 50, 100, 240, 300, 300, 2700])
    np.testing.assert_array_equal(covered, [0, 0, 5, 10, 17, 20, 20, 80])
    assert np.isnan(current[0]) and np.isnan(current[5]) and np.isnan(current[-1])
    for i, moment in enumerate(q):
        cutoff = t <= moment
        observed = held_integral(t[cutoff], amps[cutoff], [moment], 60)
        np.testing.assert_allclose(
            [arr[i] for arr in (area, covered, current)],
            [arr[0] for arr in observed[:3]],
            equal_nan=True,
        )
    assert retrospective_trapezoid(t, amps, 60) == (150.0, 10.0)
    constant = session_terminal(
        np.array([0.0, 3600.0]), np.array([10.0, 10.0]), {}, 0.0, 3600.0
    )
    assert np.isclose(constant["zoh_unlimited_208_pf1"], 2.08)
    assert np.isclose(constant["trapezoid_unlimited_208_pf1"], 2.08)

    def stamp(x):
        return pd.Timestamp(x, unit="s", tz="UTC").strftime("%a, %d %b %Y %H:%M:%S GMT")

    raw = {
        "chargingCurrent": {
            "timestamps": [stamp(x) for x in (-1, 0, 10, 10, 20, 20, 30, 50, 51)],
            "current": [10, 2, 3, 3, 4, 6, -1, 0, 5],
        }
    }
    ts, values, qc = normalize(raw, 0, 50)
    np.testing.assert_allclose(values, [2, 3, np.nan, np.nan, 0], equal_nan=True)
    assert qc["duplicate_excess"] == 2 and qc["conflicting_times"] == 1
    assert qc["outside_before"] == 1 and qc["outside_after"] == 1
    np.testing.assert_array_equal(held_integral(ts, values, [20], 60)[0], [50])
    print(
        "PASS prefix-only integration, terminal-only trapezoids, capped holds, ties, missingness and boundaries"
    )


if __name__ == "__main__":
    main()
