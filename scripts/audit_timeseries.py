"""Check a reproducible stratified sample of official ACN time series; retain raw files locally."""
import argparse
import csv
import gzip
import hashlib
import json
import math
import os
import random
import re
import statistics
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests


SITE_ZONE = ZoneInfo("America/Los_Angeles")
FIELDS = ["site", "section", "group", "metric", "value", "unit", "denominator"]


def timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (ValueError, TypeError, OverflowError):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return parsed.astimezone(timezone.utc) if parsed.tzinfo else None


def select_sample(metadata, per_stratum):
    strata = defaultdict(list)
    for line in metadata.open(encoding="utf-8"):
        row = json.loads(line)
        start = timestamp(row.get("connectionTime"))
        if not start or not row.get("sessionID"):
            continue
        day = start.astimezone(SITE_ZONE)
        stratum = f"{day.year}-{'weekday' if day.weekday() < 5 else 'weekend'}"
        score = hashlib.sha256(("acn-ts-audit-v1:" + row["sessionID"]).encode()).hexdigest()
        strata[stratum].append((score, row))
    if not strata:
        raise ValueError("No eligible metadata records for time-series sampling")
    return [(name, row) for name, ranked in sorted(strata.items())
            for _, row in sorted(ranked, key=lambda pair: pair[0])[:per_stratum]]


def retrieve(site, row, folder):
    key = row["_id"]
    if not re.fullmatch(r"[a-fA-F0-9]{24}", key):
        raise ValueError("Unexpected ACN document ID")
    path = folder / (key + ".json.gz")
    if path.exists():
        with gzip.open(path, "rt", encoding="utf-8") as source:
            doc = json.load(source)
    else:
        url = f"https://ev.caltech.edu/api/v1/sessions/{site}/ts/{quote(key, safe='')}"
        for attempt in range(5):
            try:
                response = requests.get(url, auth=(os.environ["ACN_API_TOKEN"], ""),
                                        timeout=(10, 45), allow_redirects=False)
                if response.status_code == 200:
                    doc = response.json()
                    break
                if response.status_code not in (429, 500, 502, 503, 504):
                    raise RuntimeError(f"Official time-series endpoint returned HTTP {response.status_code}")
            except (requests.Timeout, requests.ConnectionError):
                pass
            time.sleep(2**attempt + random.random())
        else:
            raise RuntimeError("Time-series retrieval failed after retries")
        if doc.get("sessionID") != row["sessionID"] or doc.get("_id") != key:
            raise ValueError("Time-series response does not match selected metadata")
        tmp = path.with_suffix(".tmp")
        with gzip.open(tmp, "wt", encoding="utf-8") as out:
            json.dump(doc, out, ensure_ascii=False, separators=(",", ":"))
        tmp.replace(path)
    if doc.get("sessionID") != row["sessionID"] or doc.get("_id") != key:
        raise ValueError("Cached time-series response does not match selected metadata")
    return doc


def trace_checks(doc, field, value_key):
    obj = doc.get(field)
    times = obj.get("timestamps") if isinstance(obj, dict) else None
    values = obj.get(value_key) if isinstance(obj, dict) else None
    times = times if isinstance(times, list) else []
    values = values if isinstance(values, list) else []
    stamps = [timestamp(t) for t in times]
    valid = [t for t in stamps if t is not None]
    gaps = [(b - a).total_seconds() for a, b in zip(valid, valid[1:])]
    bad_value = sum(isinstance(x, bool) or not isinstance(x, (int, float))
                    or not math.isfinite(x) for x in values)
    start, stop = timestamp(doc.get("connectionTime")), timestamp(doc.get("disconnectTime"))
    bins = set()
    active = set()
    if start is not None and stop is not None and start < stop:
        # Same 15-minute grid in UTC and California. Count observed timestamps,
        # without interpreting a missing bin as zero current or forward-filling.
        bins = set(range(math.floor(start.timestamp() / 900), math.ceil(stop.timestamp() / 900)))
        active = {math.floor(t.timestamp() / 900) for t in valid if start <= t < stop}
    return {
        "present": isinstance(obj, dict),
        "nonempty": bool(values and times),
        "n_timestamps": len(times),
        "n_values": len(values),
        "length_mismatch": len(times) != len(values),
        "invalid_time": len(valid) != len(times),
        "invalid_value": bool(bad_value),
        "negative_value": any(isinstance(x, (int, float)) and x < 0 for x in values),
        "non_increasing": any(g <= 0 for g in gaps),
        "duplicates": len(valid) != len(set(valid)),
        "active_bins": len(bins),
        "observed_active_bins": len(active),
        "structurally_valid": bool(values) and len(times) == len(values) and len(times) == len(valid)
                              and not bad_value and all(g > 0 for g in gaps),
        "outside_session": any((start and t < start) or (stop and t > stop) for t in valid),
        "max_gap_s": max(gaps) if gaps else None,
        "first_minus_plug_s": (min(valid) - start).total_seconds() if valid and start else None,
        "unplug_minus_last_s": (stop - max(valid)).total_seconds() if valid and stop else None,
    }


def audit_site(folder, site, per_stratum):
    private_site = folder / site
    cache = private_site / "ts-sample"
    cache.mkdir(exist_ok=True)
    sample = select_sample(private_site / "sessions.jsonl", per_stratum)

    def inspect(selection):
        stratum, meta = selection
        doc = retrieve(site, meta, cache)
        current = trace_checks(doc, "chargingCurrent", "current")
        pilot = trace_checks(doc, "pilotSignal", "pilot")
        return {"stratum": stratum, "id": meta["sessionID"], "current": current, "pilot": pilot}

    with ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(inspect, sample))
    (private_site / "ts-diagnostics.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    summary = []
    def add(group, metric, value, unit, denom):
        summary.append([site, "timeseries", group, metric, value, unit, denom])

    for group in ["all"] + sorted({r["stratum"] for r in rows}):
        selected = rows if group == "all" else [r for r in rows if r["stratum"] == group]
        n = len(selected)
        add(group,"sample_sessions",n,"sessions",n)
        add(group,"both_structurally_valid",sum(r["current"]["structurally_valid"] and
                                               r["pilot"]["structurally_valid"] for r in selected),"sessions",n)
        for channel in ("current", "pilot"):
            checks = [r[channel] for r in selected]
            total_bins = sum(r["active_bins"] for r in checks)
            observed_bins = sum(r["observed_active_bins"] for r in checks)
            add(group, f"{channel}_observed_active_bins", observed_bins, "quarter_hours", total_bins)
            add(group, f"{channel}_sessions_with_unobserved_active_bins",
                sum(r["observed_active_bins"] < r["active_bins"] for r in checks), "sessions", n)
            for metric in ("present","nonempty","length_mismatch","invalid_time","invalid_value",
                           "negative_value","non_increasing","duplicates","outside_session","structurally_valid"):
                add(group, f"{channel}_{metric}", sum(bool(r[metric]) for r in checks), "sessions", n)
            for metric in ("n_values","max_gap_s","first_minus_plug_s","unplug_minus_last_s"):
                observed = [r[metric] for r in checks if r[metric] is not None and r["nonempty"]]
                if observed:
                    unit = "points" if metric == "n_values" else "seconds"
                    add(group,f"{channel}_median_{metric}", statistics.median(observed), unit, len(observed))
                    add(group,f"{channel}_max_{metric}", max(observed), unit, len(observed))
    with (private_site/"ts.csv").open("w",encoding="utf-8",newline="") as output:
        writer=csv.writer(output,lineterminator="\n")
        writer.writerow(FIELDS)
        writer.writerows(summary)
    print(f"{site}: verified {len(rows)} official time-series responses ({per_stratum} per year/day-type stratum at most)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-root", type=Path, required=True)
    parser.add_argument("--site", choices=("jpl","caltech"),required=True)
    parser.add_argument("--per-stratum", type=int, default=4)
    args = parser.parse_args()
    if args.per_stratum < 1:
        parser.error("--per-stratum must be positive")
    root=args.private_root.resolve()
    if root.is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error("Use a private directory outside the repository")
    audit_site(root,args.site,args.per_stratum)


if __name__ == "__main__":
    main()
