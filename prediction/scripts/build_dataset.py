"""Build private, chronological remaining-connection examples from offline ACN sessions."""

import argparse
import bisect
import csv
import heapq
import json
import math
import os
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from build_asof import SITES, STEP, decisions, digest, partitions, read_sessions, split_at

ROLES = ("at_arrival", "at_first_complete", "at_revision", "at_grid")
FEATURES = (
    *ROLES, "elapsed_h", "arrival_hour", "weekend", "decision_hour", "arrival_weekday",
    "decision_weekday", "identity_visible", "info_complete", "declared_remaining_h",
    "requested_kwh", "submission_age_h", "revision_count", "declaration_conflict",
    "departure_expired", "station_history_n", "user_history_n",
    "station_q10", "station_q50", "station_q90", "user_q10", "user_q50", "user_q90",
)
COLUMNS = ("sid", "split", "decision_time", "actual_remaining_connection_time_h", *FEATURES)
FLAGS = {*ROLES, "weekend", "identity_visible", "info_complete", "declaration_conflict", "departure_expired"}
INTEGER = {"sid", "arrival_hour", "decision_hour", "arrival_weekday", "decision_weekday", "revision_count",
           "station_history_n", "user_history_n"}
TYPES = {name: pa.int8() if name in FLAGS else pa.int32() if name in INTEGER else pa.float64()
         for name in COLUMNS}
TYPES["split"] = pa.string()
SCHEMA = pa.schema([(name, TYPES[name]) for name in COLUMNS])
QUANTILES = (0.1, 0.5, 0.9)


@lru_cache(maxsize=16384)
def local_clock(moment, zone):
    local = datetime.fromtimestamp(moment, zone)
    return local.hour, local.weekday()


def valid_request(value, at):
    if value is None:
        return None, None
    kwh, departure, _ = value
    return (kwh if kwh is not None and kwh > 0 else None,
            departure if departure is not None and departure > at else None)


def changed(previous, current):
    """At least one field must be observed, valid and different in both consecutive versions."""
    return any(a is not None and b is not None and a != b for a, b in zip(previous, current))


def session_events(start, end, updates):
    moments = set(decisions(start, end))
    moments.update(t for t, _, _ in updates if start < t < end)
    pos = 0
    visible_ids = set()
    previous = (None, None)
    value = submitted = None
    ever_complete = False
    n_revisions = 0
    for now in sorted(moments):
        revised = False
        while pos < len(updates) and updates[pos][0] <= now:
            submitted, value, names = updates[pos]
            visible_ids.update(names)
            current = valid_request(value, max(submitted, start))
            if submitted >= start and changed(previous, current):
                revised = True
                n_revisions += 1
            previous = current
            pos += 1
        kwh, departure = valid_request(value, now)
        complete = kwh is not None and departure is not None
        first_complete = complete and not ever_complete
        ever_complete |= complete
        flags = (int(now == start), int(first_complete), int(revised), int(now % STEP == 0))
        if not any(flags):
            continue
        subject = next(iter(visible_ids)) if len(visible_ids) == 1 else None
        conflict = submitted is not None and value is None
        expired = value is not None and value[1] is not None and value[1] <= now
        yield (now, flags, subject, int(complete), (departure - now) / 3600 if departure is not None else None,
               kwh, (now - submitted) / 3600 if submitted is not None else None,
               n_revisions, int(conflict), int(expired))


def remaining_quantiles(history, elapsed):
    """Linear empirical quantiles of total dwell strictly exceeding elapsed, minus elapsed."""
    begin = bisect.bisect_right(history, elapsed)
    count = len(history) - begin
    if not count:
        return (None, None, None)
    values = []
    for p in QUANTILES:
        index = (count - 1) * p
        lower = math.floor(index)
        left = history[begin + lower]
        right = history[begin + math.ceil(index)]
        values.append((left + (right - left) * (index - lower) - elapsed) / 3600)
    return values


def pending_events(sessions, borders, counts):
    """Merge only currently connected sessions, beginning each iterator at its own arrival."""
    active = []
    next_session = 0
    while next_session < len(sessions) or active:
        if next_session < len(sessions) and (not active or sessions[next_session][0] <= active[0][0]):
            sid = next_session + 1
            start, _, end, _, _, updates, _ = sessions[next_session]
            next_session += 1
            part = split_at(start, borders)
            counts[part, "sessions_before_boundary_filter"] += 1
            if part != "test" and end >= borders[0 if part == "train" else 1]:
                counts[part, "sessions_excluded_end_at_or_after_next_split"] += 1
                continue
            counts[part, "sessions"] += 1
            events = session_events(start, end, updates)
            first = next(events)
            heapq.heappush(active, (first[0], sid, first, events, part, start, end))
            continue
        now, sid, event, events, part, start, end = heapq.heappop(active)
        yield now, sid, event, part, start, end
        following = next(events, None)
        if following is not None:
            heapq.heappush(active, (following[0], sid, following, events, part, start, end))


def write_batch(writer, rows):
    table = pa.Table.from_arrays([pa.array(col, type=SCHEMA.field(i).type)
                                  for i, col in enumerate(zip(*rows))], schema=SCHEMA)
    writer.write_table(table)
    rows.clear()


def build_site(site, private_root, output_root):
    folder = private_root / site
    source = folder / "sessions.jsonl"
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    old = json.loads((folder / "asof-manifest.json").read_text(encoding="utf-8"))
    checksum = digest(source)
    if not checksum == manifest["sha256"] == old["input_sha256"]:
        raise ValueError(f"{site}: snapshot SHA-256 mismatch")
    zone = ZoneInfo(SITES[site])
    counts = Counter()
    sessions, dates = read_sessions(source, zone, counts)
    borders, split_info = partitions(dates, zone)
    if split_info != old["partitions"] or len(sessions) != manifest["api_total"]:
        raise ValueError(f"{site}: snapshot counts or previous calendar split mismatch")
    # A completed dwell is usable even for sessions with no energy target or
    # crossing a calendar boundary. Both histories are updated strictly after end.
    completed = []
    for start, _, end, _, _, updates, _ in sessions:
        names = {user for _, _, users in updates for user in users}
        completed.append((end, end - start, next(iter(names)) if len(names) == 1 else None))
    completed.sort(key=lambda item: item[0])
    finished = 0
    station = []
    people = defaultdict(list)
    private_dest = (output_root / site).resolve()
    if private_dest.is_relative_to(ROOT) or private_dest.is_relative_to(private_root):
        raise ValueError("Keep private decisions outside this repository and the source snapshot.")
    private_dest.mkdir(parents=True, exist_ok=True)
    summary = [(site, "all", "input_sha256", checksum, "sha256")]
    with tempfile.TemporaryDirectory(dir=private_dest) as tmpdir:
        dest = Path(tmpdir) / "decisions.parquet"
        batch = []
        with pq.ParquetWriter(dest, SCHEMA, compression="zstd") as writer:
            for now, sid, event, part, start, end in pending_events(sessions, borders, counts):
                while finished < len(completed) and completed[finished][0] < now:
                    _, duration, prior_subject = completed[finished]
                    bisect.insort(station, duration)
                    if prior_subject is not None:
                        bisect.insort(people[prior_subject], duration)
                    finished += 1
                _, roles, subject, complete, expected_h, kwh, age, revisions, conflict, expired = event
                elapsed = now - start
                arrival_hour, weekday = local_clock(start, zone)
                hour, decision_weekday = local_clock(now, zone)
                person = people.get(subject, ())
                batch.append((sid, part, now, (end - now) / 3600, *roles, elapsed / 3600, arrival_hour,
                              int(weekday >= 5), hour, weekday, decision_weekday, int(subject is not None),
                              complete, expected_h, kwh, age, revisions, conflict, expired, len(station),
                              len(person) if subject is not None else None,
                              *remaining_quantiles(station, elapsed), *remaining_quantiles(person, elapsed)))
                counts[part, "decision_rows"] += 1
                counts[part, "identity_visible_rows"] += int(subject is not None)
                counts[part, "info_complete_rows"] += complete
                counts[part, "multi_role_rows"] += sum(roles) > 1
                for name, flag in zip(ROLES, roles):
                    counts[part, name + "_rows"] += flag
                if len(batch) >= 32768:
                    write_batch(writer, batch)
            if batch:
                write_batch(writer, batch)
        if pq.ParquetFile(dest).metadata.num_rows != sum(counts[part["split"], "decision_rows"] for part in split_info):
            raise ValueError(f"{site}: parquet row count mismatch")
        os.replace(dest, private_dest / dest.name)
    for info in split_info:
        part = info["split"]
        summary.extend((site, part, key, info[key], "date") for key in ("first_arrival_date", "last_arrival_date"))
        for name in ("sessions_before_boundary_filter", "sessions_excluded_end_at_or_after_next_split",
                     "sessions", "decision_rows", *(r + "_rows" for r in ROLES),
                     "multi_role_rows", "identity_visible_rows", "info_complete_rows"):
            summary.append((site, part, name, counts[part, name], "rows" if name.endswith("_rows") else "sessions"))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-root", type=Path, default=ROOT.parent / "acn-data-audit-private")
    parser.add_argument("--output-root", type=Path, default=ROOT.parent / "acn-remaining-private")
    parser.add_argument("--summary", type=Path, default=ROOT / "prediction/results/dataset_counts.csv")
    parser.add_argument("--site", choices=SITES, action="append", help="Process only the specified site(s)")
    args = parser.parse_args()
    summary = []
    for site in args.site or SITES:
        rows = build_site(site, args.private_root.resolve(), args.output_root.resolve())
        summary.extend(rows)
        n = sum(row[3] for row in rows if row[2] == "decision_rows")
        print(f"{site}: {n} private decision rows", flush=True)
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.summary.resolve().parent) as tmpdir:
        out = Path(tmpdir) / "counts.csv"
        with out.open("w", encoding="utf-8", newline="") as fp:
            writer = csv.writer(fp, lineterminator="\n")
            writer.writerow(("site", "split", "metric", "value", "unit"))
            writer.writerows(summary)
        os.replace(out, args.summary)


if __name__ == "__main__":
    main()
