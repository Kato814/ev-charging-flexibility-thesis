"""Freeze the JPL test cohort, fetch official measured traces, and audit them offline.

Run --action cohort, then --action fetch (ACN_API_TOKEN), then --action audit
(no credentials/network). --sample-only restricts the fetch or diagnostic pass
to the stratified 400. Individual responses, cohort and diagnostics stay private.
Positive current means >0 A. An observed interval >300/900 s is a sampling
gap, not a claim that the vehicle stopped or evidence of a fixed sampling rate.
The modal-spacing flag requires at least three within-session time differences
with the same interval in >=80% of them. A 15-minute bin is occupied by any
unambiguous, nonnegative reading in [connection, disconnect), including zero.
Last positive uses time-stamped measurements up to and including disconnect.
The no_observed_spacing metric counts nonempty aligned arrays with fewer than
two usable instants. stable_spacing_not_demonstrated also includes missing
channels and unsuccessful requests, with all target sessions in its denominator.
Acquisition counts distinct sessions. A paginated request may return many
sessions and a retried request may refer to the same session more than once.
"""

import argparse
import csv
import gzip
import hashlib
import json
import math
import os
import shutil
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from statistics import median
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo

import pyarrow.parquet as pq
import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from build_asof import digest, timestamp
from audit_session_stats import quantile

LOCAL = ZoneInfo("America/Los_Angeles")
URL = "https://ev.caltech.edu/api/v1/sessions/jpl/ts"
SEED = "jpl-frozen-test-energy-audit-v1"
_thread = threading.local()
_rate_lock = threading.Lock()
_not_before = 0.0


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=path.parent, newline="", encoding="utf-8", delete=False) as f:
        tmp = Path(f.name)
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def declaration_signatures(record):
    """Two JSON fingerprints; retain duplicates, fields, nulls and numeric representation."""
    if "userInputs" not in record:
        return ("missing_field", "missing_field")

    def encode(value):
        return json.dumps(
            value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        )

    versions = record["userInputs"]
    raw = encode(versions)
    multiset = encode(sorted(versions, key=encode)) if isinstance(versions, list) else raw
    return tuple(hashlib.sha256(x.encode("utf-8")).digest() for x in (raw, multiset))


def cohort(metadata, frozen, destination):
    source = metadata / "sessions.jsonl"
    if digest(source) != json.loads((metadata / "manifest.json").read_text())["sha256"]:
        raise ValueError("Metadata hash differs from the original acquisition")
    held = pq.read_table(
        frozen / "decisions.parquet",
        columns=["sid", "decision_time"],
        filters=[("split", "=", "test"), ("at_arrival", "=", 1)],
    ).to_pydict()
    arrivals = dict(zip(held["sid"], held["decision_time"]))
    if len(arrivals) != len(held["sid"]) or len(arrivals) != 3914:
        raise ValueError("Frozen test arrival keys are not the verified 3,914 sessions")
    with source.open(encoding="utf-8") as f:
        original = sorted(
            (json.loads(line) for line in f),
            key=lambda r: (timestamp(r["connectionTime"]), r["sessionID"]),
        )
    rows, strata = [], defaultdict(list)
    baseline_declarations = {}
    for sid, record in enumerate(original, 1):
        if sid not in arrivals:
            continue
        connected = timestamp(record["connectionTime"])
        if arrivals[sid] != connected:
            raise ValueError("Private model index does not match the metadata clock")
        local = datetime.fromtimestamp(connected, LOCAL)
        stratum = f"{local:%Y-%m}/{'weekday' if local.weekday()<5 else 'weekend'}"
        row = {
            "sid": sid,
            **{
                k: record.get(k)
                for k in (
                    "_id",
                    "sessionID",
                    "stationID",
                    "connectionTime",
                    "disconnectTime",
                    "doneChargingTime",
                    "kWhDelivered",
                )
            },
            "sampled": 0,
            "stratum": stratum,
        }
        rows.append(row)
        baseline_declarations[sid] = declaration_signatures(record)
        strata[stratum].append(row)
    if len(rows) != len(arrivals) or len({r["_id"] for r in rows}) != len(rows):
        raise ValueError("Unreconciled metadata identity")
    # Sample at least 8 per nonempty stratum (or census of smaller strata);
    # apportion the remaining places by residual stratum size, largest remainders.
    base = {s: min(8, len(v)) for s, v in strata.items()}
    left = 400 - sum(base.values())
    capacity = {s: len(v) - base[s] for s, v in strata.items()}
    quota = {s: left * cap / sum(capacity.values()) for s, cap in capacity.items()}
    size = {s: base[s] + math.floor(q) for s, q in quota.items()}
    for s in sorted(quota, key=lambda k: (-(quota[k] % 1), k))[: 400 - sum(size.values())]:
        size[s] += 1
    for s, pool in strata.items():
        ranked = sorted(
            pool, key=lambda r: hashlib.sha256((SEED + ":" + r["sessionID"]).encode()).digest()
        )
        for i, row in enumerate(ranked):
            row.update(
                sampled=int(i < size[s]),
                stratum_population=len(pool),
                stratum_sample_size=size[s],
                sample_design_weight=len(pool) / size[s],
            )
    if sum(r["sampled"] for r in rows) != 400:
        raise ValueError("Sample size mismatch")
    write_csv(destination / "cohort.csv", rows)
    for row in rows:
        row["_baseline_declarations"] = baseline_declarations[row["sid"]]
    return rows


def verify(doc, row):
    if any(doc.get(k) != row[k] for k in ("_id", "sessionID", "connectionTime", "disconnectTime")):
        raise ValueError("Official time series and frozen metadata disagree")
    if str(doc.get("siteID")).zfill(4) != "0001":
        raise ValueError("Time-series response does not belong to JPL")


def load_trace(path, row):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        doc = json.load(f)
    verify(doc, row)
    return doc


def cached_status(row, folder, legacy):
    path = folder / (row["_id"] + ".json.gz")
    old = legacy / path.name
    if path.exists():
        load_trace(path, row)
        return "cached"
    if old.exists():
        load_trace(old, row)
        tmp = path.with_suffix(".tmp")
        shutil.copyfile(old, tmp)
        os.replace(tmp, path)
        return "prior_verified_cache"
    return None


def api_json(url, params=None):
    global _not_before
    if not hasattr(_thread, "http"):
        _thread.http = requests.Session()
        _thread.http.auth = (os.environ["ACN_API_TOKEN"], "")
    status = "transient_failure"
    for attempt in range(5):
        with _rate_lock:
            pause = _not_before - time.monotonic()
        if pause > 0:
            time.sleep(pause)
        try:
            response = _thread.http.get(url, params=params, timeout=(12, 45), allow_redirects=False)
            if response.status_code == 200:
                return response.json(), "ok"
            status = f"http_{response.status_code}"
            if response.status_code in (401, 403):
                raise RuntimeError(
                    f"Official endpoint denied authorization (HTTP {response.status_code})"
                )
            if response.status_code not in (408, 425, 429, 500, 502, 503, 504):
                return None, status
            if response.status_code in (429, 503):
                raw = response.headers.get("Retry-After", "")
                delay = 2 ** (attempt + 1)
                if raw.isdigit():
                    delay = max(delay, int(raw))
                elif raw:
                    try:
                        delay = max(delay, parsedate_to_datetime(raw).timestamp() - time.time())
                    except (ValueError, TypeError):
                        pass
                with _rate_lock:
                    _not_before = max(_not_before, time.monotonic() + delay)
        except (requests.Timeout, requests.ConnectionError, requests.JSONDecodeError) as exc:
            status = type(exc).__name__
        if attempt < 4:
            time.sleep(2**attempt)
    return None, status


def save_doc(doc, row, folder):
    verify(doc, row)
    path = folder / (row["_id"] + ".json.gz")
    tmp = path.with_suffix(".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=2) as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def fetch_batch(rows, folder, legacy):
    result = {}
    pending = {}
    for row in rows:
        status = cached_status(row, folder, legacy)
        if status is None:
            pending[row["_id"]] = row
        else:
            result[row["sid"]] = status
    if len(pending) > 1:
        # Use only a frozen list of verified IDs. Never approach a different
        # endpoint using a next-page URL or attach credentials to a redirect.
        wanted = list(pending)
        params = {
            "where": json.dumps({"_id": {"$in": wanted}}, separators=(",", ":")),
            "max_results": len(wanted),
            "sort": "_id",
        }
        found = set()
        page = 1
        expected_total = None
        while True:
            payload, status = api_json(URL, {**params, "page": page})
            if payload is None:
                break
            meta = payload["_meta"]
            if expected_total is None:
                expected_total = meta["total"]
            if (
                meta["page"] != page
                or meta["total"] != expected_total
                or expected_total > len(wanted)
                or meta["max_results"] <= 0
            ):
                raise ValueError("Inconsistent official pagination for requested frozen ID batch")
            items = payload["_items"]
            if len(items) != min(meta["max_results"], max(0, expected_total - len(found))):
                raise ValueError("Official time-series page count does not match pagination")
            for doc in items:
                key = doc["_id"]
                if key not in pending or key in found:
                    raise ValueError("Unexpected or repeated time-series identifier")
                found.add(key)
                # The listing and individual routes can differ in housekeeping
                # fields. Require the two documented channel fields on this
                # route, allowing a literal null, or verify by individual GET.
                if all(channel in doc for channel in CHANNELS):
                    row = pending[key]
                    save_doc(doc, row, folder)
                    result[row["sid"]] = "official_batch"
            more = len(found) < expected_total
            if bool(payload.get("_links", {}).get("next")) != more:
                raise ValueError("Official next-page link disagrees with batch total")
            if not more:
                break
            page += 1
    for key, row in pending.items():
        if row["sid"] in result:
            continue
        doc, status = api_json(f"{URL}/{key}")
        if doc is not None:
            save_doc(doc, row, folder)
            status = "official_single"
        result[row["sid"]] = status
    return [{"sid": row["sid"], "status": result[row["sid"]]} for row in rows]


def fetch(rows, root, legacy, workers, batch_size):
    if not os.environ.get("ACN_API_TOKEN"):
        raise ValueError("Set ACN_API_TOKEN to retrieve official sessions")
    traces = root / "traces"
    traces.mkdir(parents=True, exist_ok=True)
    for sampled in (1, 0):
        group = [r for r in rows if r["sampled"] == sampled]
        if not group:
            continue
        batches = [group[i : i + batch_size] for i in range(0, len(group), batch_size)]
        statuses = []
        with ThreadPoolExecutor(max_workers=workers) as executor:
            for batch in executor.map(lambda chunk: fetch_batch(chunk, traces, legacy), batches):
                statuses.extend(batch)
                i = len(statuses)
                if i // 100 != (i - len(batch)) // 100 or i == len(group):
                    print(
                        f"sampled={sampled}: {i}/{len(group)} {dict(Counter(x['status'] for x in statuses))}",
                        flush=True,
                    )
        write_csv(root / f"fetch-status-{sampled}.csv", statuses)


CHANNELS = {"chargingCurrent": "current", "pilotSignal": "pilot"}
AGREEMENT_KEYS = (
    "done_equal_utc_or_both_null",
    "session_delivered_kwh_equal_exact",
    "user_inputs_equal_preserving_version_order",
    "user_inputs_equal_version_multiset",
    "all_three_equal_using_multiset",
)
FLAGS = (
    "field_key_present",
    "field_absent_in_verified_response",
    "field_null",
    "field_is_object",
    "field_nonnull_nonobject",
    "arrays_nonempty",
    "aligned_lengths",
    "usable_in_window",
    "invalid_timestamps",
    "invalid_amperes",
    "duplicate_timestamps",
    "decreasing_timestamps",
    "conflicting_duplicate_amperes",
    "has_outside_session_timestamp",
    "has_before_connection_timestamp",
    "has_after_disconnect_timestamp",
    "starts_within_60s",
    "ends_within_60s",
    "positive_gap_over_300s",
    "positive_gap_over_900s",
    "stable_observed_spacing",
    "no_stable_observed_spacing",
    "no_observed_spacing",
    "both_boundary_observations_within_60s",
)
NUMERIC = (
    "raw_timestamps",
    "usable_distinct_seconds",
    "duplicate_timestamp_excess",
    "reversed_steps",
    "conflicting_duplicate_instants",
    "first_in_window_delay_s",
    "last_in_window_lead_s",
    "median_spacing_s",
    "p90_spacing_s",
    "max_spacing_s",
    "dominant_spacing_s",
    "dominant_spacing_share",
    "observed_15min_bin_fraction",
    "positive_gap_over_300s_count",
    "positive_gap_over_900s_count",
)
LAST_CLASSES = (
    "source_unavailable",
    "done_missing_invalid",
    "done_before_connection",
    "done_after_disconnect",
    "no_usable_current",
    "no_positive_recorded",
    "ambiguous_last_positive",
    "last_positive_before_done",
    "last_positive_equals_done",
    "last_positive_after_done",
)
METER_NAMES = {
    "voltage": ("voltage", "volts", "measuredvoltage", "linevoltage", "phasevoltage"),
    "phase_count_or_assignment": ("phase", "phases", "phasecount", "numphases", "phaseassignment"),
    "power_factor": ("powerfactor", "pf", "cosphi"),
    "measured_active_power": ("activepower", "realpower", "measuredpower", "powerkw", "kw"),
    "interval_energy": (
        "intervalenergy",
        "intervalkwh",
        "energydeliveredinterval",
        "energydeliveredwh",
    ),
    "cumulative_meter_reading": (
        "meterreading",
        "meterreadings",
        "cumulativemeter",
        "cumulativeenergy",
        "metervalues",
        "meterstart",
        "meterstop",
    ),
}


def current_value(value):
    return (
        not isinstance(value, bool)
        and isinstance(value, (float, int))
        and math.isfinite(value)
        and value >= 0
    )


def trace_diag(row, channel, doc):
    field = doc.get(channel) if doc else None
    d = {
        **dict.fromkeys(FLAGS, 0),
        **dict.fromkeys(NUMERIC, None),
        "last_positive_relation": "source_unavailable",
        "last_positive_minus_done_s": None,
    }
    d["field_key_present"] = int(doc is not None and channel in doc)
    d["field_absent_in_verified_response"] = int(doc is not None and channel not in doc)
    d["field_null"] = int(bool(d["field_key_present"]) and field is None)
    d["field_is_object"] = int(isinstance(field, dict))
    d["field_nonnull_nonobject"] = int(field is not None and not isinstance(field, dict))
    start, end = timestamp(row["connectionTime"]), timestamp(row["disconnectTime"])
    array = field.get("timestamps") if isinstance(field, dict) else None
    values = field.get(CHANNELS[channel]) if isinstance(field, dict) else None
    if not isinstance(array, list) or not isinstance(values, list):
        return d
    d["raw_timestamps"] = len(array)
    d["arrays_nonempty"] = int(bool(array and values))
    d["aligned_lengths"] = int(len(array) == len(values))
    if not array or not values or len(array) != len(values):
        return d
    stamps = [timestamp(t) if isinstance(t, str) else None for t in array]
    known = [t for t in stamps if t is not None]
    d["invalid_timestamps"] = int(len(known) < len(stamps))
    d["invalid_amperes"] = int(any(not current_value(v) for v in values))
    duplicate = len(known) - len(set(known))
    d["duplicate_timestamp_excess"] = duplicate
    d["duplicate_timestamps"] = int(duplicate > 0)
    d["reversed_steps"] = sum(
        a is not None and b is not None and b < a for a, b in zip(stamps, stamps[1:])
    )
    d["decreasing_timestamps"] = int(d["reversed_steps"] > 0)
    d["has_outside_session_timestamp"] = int(any(not start <= t <= end for t in known))
    d["has_before_connection_timestamp"] = int(any(t < start for t in known))
    d["has_after_disconnect_timestamp"] = int(any(t > end for t in known))
    by_time = {}
    conflicted = set()
    for t, v in zip(stamps, values):
        if t is None:
            continue
        v = v if current_value(v) else None
        if t in by_time and by_time[t] != v:
            conflicted.add(t)
        else:
            by_time[t] = v
    d["conflicting_duplicate_instants"] = len(conflicted)
    d["conflicting_duplicate_amperes"] = int(bool(conflicted))
    observed = sorted(
        t for t, v in by_time.items() if start <= t <= end and v is not None and t not in conflicted
    )
    d["usable_distinct_seconds"] = len(observed)
    d["usable_in_window"] = int(bool(observed))
    bins = set(int(t // 900) for t in observed if t < end)
    required_bins = math.ceil(end / 900) - math.floor(start / 900)
    d["observed_15min_bin_fraction"] = len(bins) / required_bins
    if observed:
        d["first_in_window_delay_s"] = observed[0] - start
        d["last_in_window_lead_s"] = end - observed[-1]
        d["starts_within_60s"] = int(d["first_in_window_delay_s"] <= 60)
        d["ends_within_60s"] = int(d["last_in_window_lead_s"] <= 60)
        d["both_boundary_observations_within_60s"] = d["starts_within_60s"] * d["ends_within_60s"]
    steps = sorted(b - a for a, b in zip(observed, observed[1:]))
    d["no_observed_spacing"] = int(not steps)
    if steps:
        d["median_spacing_s"] = median(steps)
        d["p90_spacing_s"] = quantile(steps, 0.9)
        d["max_spacing_s"] = steps[-1]
        modal, count = Counter(steps).most_common(1)[0]
        d["dominant_spacing_share"] = count / len(steps)
        stable = len(steps) >= 3 and count / len(steps) >= 0.8
        d["dominant_spacing_s"] = modal if stable else None
        d["stable_observed_spacing"] = int(stable)
        d["no_stable_observed_spacing"] = int(not stable)
        for limit in (300, 900):
            gap_count = sum(s > limit for s in steps)
            key = f"positive_gap_over_{limit}s"
            d[key + "_count"] = gap_count
            d[key] = int(gap_count > 0)
    if channel == "chargingCurrent":
        done = timestamp(doc.get("doneChargingTime"))
        pos = [t for t in observed if by_time[t] > 0]
        # An invalid/ambiguous reading later than the last known positive
        # leaves the time of the last recorded positive current uncertain.
        unknown_times = [
            t for t, v in by_time.items() if start <= t <= end and (t in conflicted or v is None)
        ]
        if done is None:
            relation = "done_missing_invalid"
        elif done < start:
            relation = "done_before_connection"
        elif done > end:
            relation = "done_after_disconnect"
        elif d["invalid_timestamps"] or (
            unknown_times and (not pos or max(unknown_times) >= pos[-1])
        ):
            relation = "ambiguous_last_positive"
        elif not observed:
            relation = "no_usable_current"
        elif not pos:
            relation = "no_positive_recorded"
        else:
            delta = pos[-1] - done
            d["last_positive_minus_done_s"] = delta
            relation = (
                "last_positive_before_done"
                if delta < 0
                else "last_positive_after_done" if delta > 0 else "last_positive_equals_done"
            )
        d["last_positive_relation"] = relation
    return d


def meter_inventory(doc):
    # Enumerate top-level and immediate time-series keys, never userInputs keys.
    # Session energy is a single final total, not a meter trajectory.
    keys = set(doc)
    for name in CHANNELS:
        if isinstance(doc.get(name), dict):
            keys.update(doc[name])
    normalized = {k.lower().replace("_", "").replace("-", "") for k in keys}
    out = {name: int(bool(set(aliases) & normalized)) for name, aliases in METER_NAMES.items()}
    out["session_total_kwh"] = int(current_value(doc.get("kWhDelivered")))
    return out


def snapshot_agreement(row, doc):
    original_done = row["doneChargingTime"]
    new_done = doc.get("doneChargingTime")
    a, b = timestamp(original_done), timestamp(new_done)
    done_equal = "doneChargingTime" in doc and (
        (original_done is None and new_done is None) or (a is not None and b is not None and a == b)
    )
    energy = row["kWhDelivered"]
    observed = doc.get("kWhDelivered")
    energy_equal = current_value(energy) and current_value(observed) and energy == observed
    ordered, unordered = declaration_signatures(doc)
    old_order, old_multiset = row["_baseline_declarations"]
    out = {
        "done_equal_utc_or_both_null": int(done_equal),
        "session_delivered_kwh_equal_exact": int(energy_equal),
        "user_inputs_equal_preserving_version_order": int(ordered == old_order),
        "user_inputs_equal_version_multiset": int(unordered == old_multiset),
        "all_three_equal_using_multiset": int(
            done_equal and energy_equal and unordered == old_multiset
        ),
    }
    return out


def audit(rows, root, output, legacy, sample_only=False, wait_seconds=0):
    items = []
    schema_counts = defaultdict(Counter)
    deadline = time.monotonic() + wait_seconds
    logs = {flag: root / f"fetch-status-{flag}.csv" for flag in ((1,) if sample_only else (1, 0))}
    for row in rows:
        if sample_only and not row["sampled"]:
            continue
        path = root / "traces" / (row["_id"] + ".json.gz")
        while (
            not path.exists() and time.monotonic() < deadline and not logs[row["sampled"]].exists()
        ):
            time.sleep(1)
        doc = load_trace(path, row) if path.exists() else None
        if doc is not None:
            keys = {"response": list(doc)}
            for channel in CHANNELS:
                if isinstance(doc.get(channel), dict):
                    keys[channel] = list(doc[channel])
            # Record actual key names, never values. Treat transport housekeeping
            # fields as returned; the batch API can omit _etag and related keys.
            for key_group, names in keys.items():
                for scope in ("test_census", "sample_400") if row["sampled"] else ("test_census",):
                    for layer in ("all", row["stratum"]):
                        schema_counts[scope, layer, key_group].update(names)
        inventory = meter_inventory(doc or {})
        agreement = snapshot_agreement(row, doc) if doc is not None else {}
        source_sha = digest(path) if doc is not None else ""
        prior = legacy / path.name
        prior_copy = bool(source_sha) and prior.exists() and digest(prior) == source_sha
        cached = (
            datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
            if doc is not None
            else ""
        )
        for name in CHANNELS:
            diag = trace_diag(row, name, doc)
            items.append(
                {
                    "sid": row["sid"],
                    "sampled": row["sampled"],
                    "stratum": row["stratum"],
                    "stratum_population": row["stratum_population"],
                    "stratum_sample_size": row["stratum_sample_size"],
                    "retrieved": int(doc is not None),
                    "final_fetch_pass_status": "",
                    "prior_audit_cache_exact_copy": int(prior_copy),
                    "cached_gz_sha256": source_sha,
                    "local_cache_mtime_utc": cached,
                    "channel": name,
                    **inventory,
                    **{"agreement_" + key: agreement.get(key, 0) for key in AGREEMENT_KEYS},
                    **diag,
                }
            )
    while time.monotonic() < deadline and not all(path.exists() for path in logs.values()):
        time.sleep(1)
    run_status = {}
    for log in logs.values():
        if log.exists():
            with log.open(encoding="utf-8", newline="") as f:
                run_status.update((int(item["sid"]), item["status"]) for item in csv.DictReader(f))
    for item in items:
        item["final_fetch_pass_status"] = run_status.get(item["sid"], "")
    write_csv(
        root / ("trace_diagnostics_sample.csv" if sample_only else "trace_diagnostics.csv"), items
    )
    output_rows = []

    def add(scope, stratum, channel, metric, value, unit, denominator):
        output_rows.append(
            dict(
                cohort=scope,
                stratum=stratum,
                channel=channel,
                metric=metric,
                value=value,
                unit=unit,
                denominator=denominator,
            )
        )

    for scope in ("sample_400",) if sample_only else ("sample_400", "test_census"):
        block = [d for d in items if scope == "test_census" or d["sampled"]]
        for group in ["all", *sorted({d["stratum"] for d in block})]:
            layer = block if group == "all" else [d for d in block if d["stratum"] == group]
            part_current = [d for d in layer if d["channel"] == "chargingCurrent"]
            part_pilot = [d for d in layer if d["channel"] == "pilotSignal"]
            group_pop = sum(1 for r in rows if group == "all" or r["stratum"] == group)
            n = len(part_current)
            received = sum(d["retrieved"] for d in part_current)
            attempted = sum(
                bool(d["retrieved"] or d["final_fetch_pass_status"]) for d in part_current
            )
            prior_copies = sum(d["prior_audit_cache_exact_copy"] for d in part_current)
            add(
                scope,
                group,
                "snapshot_agreement",
                "verified_responses_compared",
                received,
                "sessions",
                n,
            )
            for key in AGREEMENT_KEYS:
                add(
                    scope,
                    group,
                    "snapshot_agreement",
                    key,
                    sum(d["agreement_" + key] for d in part_current),
                    "sessions",
                    received,
                )
            for key_group in ("response", *CHANNELS):
                for name, count in sorted(schema_counts[scope, group, key_group].items()):
                    add(
                        scope,
                        group,
                        "actual_returned_schema",
                        key_group + "." + name,
                        count,
                        "sessions",
                        n,
                    )
            for name, value in (
                ("target_sessions", n),
                ("distinct_sessions_attempted_or_verified", attempted),
                ("verified_official_responses", received),
                ("attempted_without_verified_response", attempted - received),
                ("unattempted", n - attempted),
                ("verified_previous_audit_cache_copies", prior_copies),
                ("verified_responses_outside_previous_audit_cache", received - prior_copies),
            ):
                add(scope, group, "acquisition", name, value, "sessions", n)
            for key, flag in (
                ("usable_both", (1, 1)),
                ("only_current", (1, 0)),
                ("only_pilot", (0, 1)),
                ("neither", (0, 0)),
            ):
                count = sum(
                    (a["usable_in_window"], b["usable_in_window"]) == flag
                    for a, b in zip(part_current, part_pilot)
                )
                add(scope, group, "both_channels", key, count, "sessions", len(part_current))
            add(
                scope,
                group,
                "sampling",
                "selected_fraction",
                len(part_current) / group_pop,
                "fraction",
                group_pop,
            )
            if group != "all":
                add(
                    scope,
                    group,
                    "sampling",
                    "inverse_selection_probability",
                    group_pop / len(part_current),
                    "weight",
                    len(part_current),
                )
            for channel in CHANNELS:
                part = [d for d in layer if d["channel"] == channel]
                n = len(part)

                def emit(metric, value, unit, denom=n):
                    add(scope, group, channel, metric, value, unit, denom)

                emit("target_sessions", n, "sessions")
                emit("official_responses", sum(d["retrieved"] for d in part), "sessions")
                emit(
                    "unretrieved_or_unsuccessful", sum(not d["retrieved"] for d in part), "sessions"
                )
                emit("population_for_this_stratum", group_pop, "sessions", group_pop)
                emit(
                    "stable_spacing_not_demonstrated",
                    sum(not d["stable_observed_spacing"] for d in part),
                    "sessions",
                )
                for field in FLAGS:
                    emit(field, sum(d[field] for d in part), "sessions")
                for field in NUMERIC:
                    vals = sorted(d[field] for d in part if d[field] is not None)
                    for suffix, q in (("p50", 0.5), ("p90", 0.9)):
                        value = quantile(vals, q) if vals else ""
                        unit = (
                            "seconds"
                            if field.endswith("_s")
                            else "fraction" if field.endswith(("share", "fraction")) else "count"
                        )
                        emit(field + "_" + suffix, value, unit, len(vals))
                if channel == "chargingCurrent":
                    for relation in LAST_CLASSES:
                        emit(
                            relation,
                            sum(d["last_positive_relation"] == relation for d in part),
                            "sessions",
                        )
                    deltas = sorted(
                        d["last_positive_minus_done_s"]
                        for d in part
                        if d["last_positive_minus_done_s"] is not None
                    )
                    emit("last_positive_done_comparable", len(deltas), "sessions")
                    for bound in (1, 60, 300, 900):
                        emit(
                            f"last_positive_done_abs_within_{bound}s",
                            sum(abs(x) <= bound for x in deltas),
                            "sessions",
                            len(deltas),
                        )
                    for field, v in (("signed_s", deltas), ("abs_s", sorted(map(abs, deltas)))):
                        for suffix, q in (("p50", 0.5), ("p90", 0.9)):
                            emit(
                                "last_positive_minus_done_" + field + "_" + suffix,
                                quantile(v, q) if v else "",
                                "seconds",
                                len(v),
                            )
                    for key in (*METER_NAMES, "session_total_kwh"):
                        add(
                            scope,
                            group,
                            "field_inventory",
                            key,
                            sum(d[key] for d in part),
                            "sessions",
                            n,
                        )
    write_csv(output, output_rows)
    print(
        f"Audited {len(items)//2} target sessions, wrote {len(output_rows)} aggregate metrics",
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--metadata", type=Path, default=ROOT.parent / "acn-data-audit-private" / "jpl"
    )
    parser.add_argument(
        "--frozen", type=Path, default=ROOT.parent / "acn-remaining-private" / "jpl"
    )
    parser.add_argument("--private", type=Path, default=ROOT.parent / "acn-energy-private" / "jpl")
    parser.add_argument("--workers", type=int, choices=(1, 2, 3, 4), default=3)
    parser.add_argument(
        "--batch-size",
        type=int,
        choices=range(1, 26),
        default=12,
        help="Maximum frozen IDs per official query; 1 uses individual GETs",
    )
    parser.add_argument("--action", choices=("cohort", "fetch", "audit"), required=True)
    parser.add_argument("--sample-only", action="store_true")
    parser.add_argument(
        "--wait-seconds",
        type=int,
        default=0,
        help="Optionally follow an ongoing local fetch for at most this many seconds during audit",
    )
    parser.add_argument(
        "--output", type=Path, default=ROOT / "energy_audit/results/trace_quality.csv"
    )
    args = parser.parse_args()
    if args.private.resolve().is_relative_to(ROOT):
        parser.error("Keep raw traces outside the research repository")
    rows = cohort(args.metadata, args.frozen, args.private)
    if args.action == "fetch":
        chosen = [r for r in rows if r["sampled"]] if args.sample_only else rows
        fetch(chosen, args.private, args.metadata / "ts-sample", args.workers, args.batch_size)
    elif args.action == "audit":
        audit(
            rows,
            args.private,
            args.output,
            args.metadata / "ts-sample",
            args.sample_only,
            args.wait_seconds,
        )


if __name__ == "__main__":
    main()
