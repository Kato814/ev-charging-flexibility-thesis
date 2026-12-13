"""Build private, chronological ACN as-of examples and a public aggregate CSV."""
import argparse
import bisect
import csv
import gzip
import hashlib
import io
import json
import math
import os
import tempfile
from collections import Counter, defaultdict
from contextlib import ExitStack
from datetime import datetime, time, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo


UTC = timezone.utc
STEP = 15 * 60
LIMITS = (0, 1, 5, 10, 20)
SITES = {"jpl": "America/Los_Angeles", "caltech": "America/Los_Angeles"}


@lru_cache(maxsize=250000)
def timestamp(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        try:
            parsed = parsedate_to_datetime(value)
        except (ValueError, TypeError, OverflowError):
            return None
    if parsed is None or parsed.tzinfo is None:
        return None
    # The ACN API reports RFC 1123 timestamps at one-second precision.
    seconds = parsed.timestamp()
    return int(seconds) if seconds.is_integer() else seconds


@lru_cache(maxsize=65536)
def iso(seconds):
    return datetime.fromtimestamp(seconds, UTC).isoformat().replace("+00:00", "Z")


def identifier(value):
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return ""
    return str(value).strip()


def number(value):
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) and value >= 0 else None


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_sessions(source, zone, counts):
    sessions = []
    seen = {}
    arrivals = set()
    with source.open(encoding="utf-8-sig") as stream:
        for line in stream:
            if not line.strip():
                continue
            counts["input_rows"] += 1
            item = json.loads(line)
            sid = identifier(item.get("sessionID")) or identifier(item.get("_id"))
            if not sid:
                counts["missing_session_id"] += 1
                continue
            record_hash = hashlib.sha256(json.dumps(item, sort_keys=True).encode()).digest()
            if sid in seen:
                if seen[sid] != record_hash:
                    raise ValueError("Conflicting records with identical session ID; reconcile the input first")
                counts["identical_duplicate"] += 1
                continue
            seen[sid] = record_hash
            start = timestamp(item.get("connectionTime"))
            if start is None:
                counts["invalid_connection"] += 1
                continue
            arrival_date = datetime.fromtimestamp(start, zone).date()
            arrivals.add(arrival_date)
            end = timestamp(item.get("disconnectTime"))
            if end is None or end <= start:
                counts["invalid_connection_window"] += 1
                continue
            uid = identifier(item.get("userID"))
            delivered = number(item.get("kWhDelivered"))
            updates = {}
            update_ids = defaultdict(set)
            inputs = item.get("userInputs")
            if not isinstance(inputs, list):
                inputs = []
            for update in inputs:
                modified = timestamp(update.get("modifiedAt")) if isinstance(update, dict) else None
                if modified is None:
                    counts["update_without_valid_time"] += 1
                    continue
                if modified >= end:
                    counts["update_at_or_after_disconnect"] += 1
                    continue
                if modified < start:
                    counts["update_before_connection"] += 1
                elif modified == start:
                    counts["update_at_connection"] += 1
                value = (number(update.get("kWhRequested")), timestamp(update.get("requestedDeparture")),
                         identifier(update.get("userID")))
                if value[2]:
                    update_ids[modified].add(value[2])
                if modified in updates:
                    if updates[modified] != value:
                        counts["conflicting_same_time_update"] += 1
                        updates[modified] = None
                    else:
                        counts["identical_same_time_update"] += 1
                else:
                    updates[modified] = value
            revisions = [(t, updates[t], update_ids[t]) for t in sorted(updates)]
            sessions.append((start, sid, end, uid, delivered, revisions, arrival_date))
    return sorted(sessions, key=lambda row: row[:2]), sorted(arrivals)


def partitions(dates, zone):
    if len(dates) < 3:
        raise ValueError("At least three distinct local arrival dates are required")
    n = len(dates)
    i = min(n - 2, max(1, n * 70 // 100))
    j = min(n - 1, max(i + 1, n * 85 // 100))
    borders = [datetime.combine(dates[k], time.min, tzinfo=zone).timestamp() for k in (i, j)]
    return borders, [
        {"split": name, "first_arrival_date": str(part[0]), "last_arrival_date": str(part[-1]),
         "distinct_arrival_dates": len(part)}
        for name, part in zip(("train", "validation", "test"), (dates[:i], dates[i:j], dates[j:]))
    ]


def decisions(start, end):
    # Both ACN sites use Pacific time. UTC quarter-hours coincide with local
    # quarter-hours, including both occurrences during the fall DST transition.
    yield start
    next_boundary = (int(start) // STEP + 1) * STEP
    yield from range(next_boundary, math.ceil(end), STEP)


def split_at(moment, borders):
    return ("train", "validation", "test")[bisect.bisect_right(borders, moment)]


def writer(streams, path, fields, compressed=False):
    if compressed:
        binary = streams.enter_context(path.open("wb"))
        compressed_stream = gzip.GzipFile(filename="", mode="wb", fileobj=binary, compresslevel=1, mtime=0)
        handle = io.TextIOWrapper(compressed_stream, newline="", encoding="utf-8")
    else:
        handle = path.open("w", newline="", encoding="utf-8")
    out = csv.writer(streams.enter_context(handle), lineterminator="\n")
    out.writerow(fields.split())
    return out


def assess(source, destination, site):
    counts = Counter()
    zone = ZoneInfo(SITES[site])
    sessions, dates = read_sessions(source, zone, counts)
    borders, split_manifest = partitions(dates, zone)
    fixed = defaultdict(list)
    rolling = defaultdict(list)
    for start, _, end, uid, energy, revisions, _ in sessions:
        if energy is None or energy <= 0:
            continue
        observed_ids = {person for _, _, names in revisions for person in names}
        dated = next(iter(observed_ids)) if len(observed_ids) == 1 else ""
        for policy, subject in (("dated_id", dated), ("final_id_upper_bound", uid)):
            if subject:
                rolling[policy, subject].append(end)
                if end < borders[0]:
                    fixed[policy, subject].append(end)
    for data in (fixed, rolling):
        for times in data.values():
            times.sort()

    index_counts = Counter()
    session_sets, people_sets = defaultdict(set), defaultdict(set)
    event_counts = Counter()
    declaration_counts = Counter()
    field_counts = Counter()
    seq = 0
    with ExitStack() as out:
        features = writer(out, destination / "asof-features.csv.gz",
                          "row_id session_key decision_utc connection_utc elapsed_min decision_split arrival_split "
                          "event_type latest_modified_utc declared_request_kwh expected_departure_utc declaration_status "
                          "timestamped_user_visible history_train_only history_rolling", True)
        targets = writer(out, destination / "asof-labels.csv.gz",
                         "row_id session_key actual_disconnect_utc actual_session_kwh remaining_dwell_min "
                         "within_temporal_partition label_ready_before_next_partition", True)
        identities = writer(out, destination / "asof-identities.csv.gz", "session_key session_id retrospective_user_id", True)
        for key, (start, sid, end, uid, energy, updates, date) in enumerate(sessions, start=1):
            identities.writerow((key, sid, uid))
            a_split = split_at(start, borders)
            before_next = (a_split == "test" or end < borders[0 if a_split == "train" else 1])
            event_counts[a_split, "sessions"] += 1
            event_counts[a_split, "sessions_with_both_labels"] += int(energy is not None and energy > 0)
            event_counts[a_split, "sessions_with_cross_boundary_or_tied_end"] += int(not before_next)
            latest = latest_time = None
            seen_ids = set()
            pos = 0
            for moment in decisions(start, end):
                seq += 1
                while pos < len(updates) and updates[pos][0] <= moment:
                    latest_time, latest, names = updates[pos]
                    seen_ids.update(names)
                    pos += 1
                visible_uid = next(iter(seen_ids)) if len(seen_ids) == 1 else ""
                if latest_time is None:
                    status = "not_yet_or_never_declared"
                elif latest is None:
                    status = "ambiguous_timestamp"
                elif latest[0] is None or latest[0] <= 0 or latest[1] is None:
                    status = "incomplete_or_invalid"
                elif latest[1] <= moment:
                    status = "departure_not_future"
                else:
                    status = "usable_pair"
                d_split = split_at(moment, borders)
                kind = "arrival" if moment == start else "quarter_hour"
                declaration_counts[d_split, kind, status] += 1
                field_counts[d_split, kind, "positive_requested_energy"] += int(bool(latest and latest[0] and latest[0] > 0))
                field_counts[d_split, kind, "future_declared_departure"] += int(bool(latest and latest[1] and latest[1] > moment))
                field_counts[d_split, kind, "visible_unambiguous_user"] += int(bool(visible_uid))
                dated_key = ("dated_id", visible_uid)
                h_fixed = bisect.bisect_left(fixed.get(dated_key, ()), moment) if visible_uid else 0
                h_roll = bisect.bisect_left(rolling.get(dated_key, ()), moment) if visible_uid else 0
                features.writerow((seq, key, iso(moment), iso(start), round((moment-start)/60, 4), d_split, a_split,
                                   kind, iso(latest_time) if latest_time is not None else "",
                                   latest[0] if latest and latest[0] is not None else "",
                                   iso(latest[1]) if latest and latest[1] is not None else "", status,
                                   int(bool(visible_uid)), h_fixed if visible_uid else "", h_roll if visible_uid else ""))
                targets.writerow((seq, key, iso(end), energy, round((end-moment)/60, 4),
                                  int(a_split == d_split), int(before_next)))
                event_counts[a_split, "decision_rows"] += 1
                event_counts[a_split, "decision_rows_in_later_partition"] += int(a_split != d_split)
                if a_split != "test" or d_split != "test" or energy is None or energy <= 0:
                    continue
                final_key = ("final_id_upper_bound", uid)
                upper_fixed = bisect.bisect_left(fixed.get(final_key, ()), moment) if uid else 0
                upper_roll = bisect.bisect_left(rolling.get(final_key, ()), moment) if uid else 0
                for evaluation in (("decision", "arrival") if kind == "arrival" else ("decision",)):
                    for identity_policy, subject, a, b in (("dated_id", visible_uid, h_fixed, h_roll),
                                                          ("final_id_upper_bound", uid, upper_fixed, upper_roll)):
                        for mode, history in (("fixed_train", a), ("rolling_completed", b)):
                            group = f"{evaluation}/{mode}/{identity_policy}"
                            buckets = ["all_test_with_labels"]
                            if subject:
                                buckets.append("identified")
                                for level in LIMITS:
                                    if (level == 0 and history == 0) or (level > 0 and history >= level):
                                        buckets.append("eq0" if level == 0 else f"ge{level}")
                            else:
                                buckets.append("identity_unavailable")
                            for name in buckets:
                                index = (group, name)
                                index_counts[index] += 1
                                session_sets[index].add(key)
                                if subject:
                                    people_sets[index].add(subject)

    with ExitStack() as out:
        summary = writer(out, destination / "asof.csv", "site section group metric value unit denominator")
        for metric, count in sorted(counts.items()):
            summary.writerow((site, "input", "all", metric, count, "count", ""))
        for meta in split_manifest:
            group = meta["split"]
            for field, value in meta.items():
                if field != "split":
                    summary.writerow((site, "calendar_split", group, field, value,
                                      "date" if field.endswith("date") else "days", ""))
        for (split, metric), value in sorted(event_counts.items()):
            summary.writerow((site, "longitudinal_split", split, metric, value, "count", ""))
        for (split, kind, status), value in sorted(declaration_counts.items()):
            den = sum(n for (d, k, _), n in declaration_counts.items() if d == split and k == kind)
            summary.writerow((site, "declaration_asof", split+"/"+kind, status, value, "decision_rows", den))
        for (split, kind, field), value in sorted(field_counts.items()):
            den = sum(n for (d, k, _), n in declaration_counts.items() if d == split and k == kind)
            summary.writerow((site, "fields_asof", split+"/"+kind, field, value, "decision_rows", den))
        for evaluation in ("arrival","decision"):
            for mode in ("fixed_train","rolling_completed"):
                for identity in ("dated_id","final_id_upper_bound"):
                    group = f"{evaluation}/{mode}/{identity}"
                    for bucket in ("all_test_with_labels", "identity_unavailable", "identified", "eq0", "ge1", "ge5", "ge10", "ge20"):
                        ix, base = (group, bucket), (group, "all_test_with_labels")
                        for unit, n, den in (("decisions", index_counts[ix], index_counts[base]),
                                            ("sessions", len(session_sets[ix]), len(session_sets[base])),
                                            ("users", len(people_sets[ix]), len(people_sets[base]))):
                            # Users are distinct identifiable people. A person may
                            # cross a threshold later, and belongs in both groups.
                            summary.writerow((site, "personal_history", group, bucket, n, unit, den))
                            summary.writerow((site, "personal_history", group, bucket+"_"+unit+"_fraction",
                                              round(n/den, 8) if den else "", "fraction", den))
    outputs = sorted(path for path in destination.iterdir() if path.is_file())
    manifest = {
        "site": site, "time_zone": SITES[site], "input_sha256": digest(source), "input_rows": counts["input_rows"],
        "script_sha256": digest(Path(__file__)),
        "sessions_with_valid_window": len(sessions), "decision_rows": seq, "partitions": split_manifest,
        "split_rule": "Sort unique local arrival dates, floor(70%)/floor(85%) cuts; at least one date per split. Sessions assigned by arrival, with decision split stored separately. Exclude labels observed at or beyond the next split midnight from fitting, and exclude carry-ins from that split's evaluation.",
        "sample_times": "connection and each subsequent local quarter-hour strictly before disconnect; no duplicate if connection lies on grid.",
        "declarations": "Only changes with modifiedAt <= decision. Pre-connection declarations carried on this session are available at plug-in under this timestamp convention; this is not evidence that the driver explicitly reconfirmed the declaration then. Select whole most recent version; never merge fields or fall back to an older declaration. Conflicting same-time queried fields quarantine that timestamp until superseded; identical projections deduplicated. Usable = positive requested energy and expected departure later than decision. Invalid/missing/expired fields remain flagged. No future fields in features.",
        "history": "Both history labels require a valid positive dwell and positive finite session delivery. Count prior disconnectTime strictly earlier than the decision, excluding ties. Fixed train includes only labels observed strictly before validation starts; rolling uses all earlier completed labelled sessions across partitions. The primary dated_id namespace uses only userInputs.userID values observed by decision; if distinct IDs disagree, personalisation is unavailable. Prior sessions contribute to dated_id history only when exactly one ID was seen before their disconnect. A separate final_id_upper_bound namespace uses the retrospective top-level userID and assumes it was known at arrival. No cross-namespace ID matching is needed or published. Missing identity is separate from zero prior history.",
        "evaluation": "Test group = valid window + positive delivered-energy label. At-arrival and all decision rows, session and user coverage separate. Session/person thresholds count any eligible moment. Fractions use all joint-label test sessions/rows and identified unique test people per policy. No-identity bucket cannot enumerate unique people. Unknown actual unmet energy cannot be deduced from delivered energy.",
        "outputs": {p.name: digest(p) for p in outputs},
    }
    (destination / "asof-manifest.json").write_text(json.dumps(manifest, indent=2)+"\n", encoding="utf-8")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", choices=sorted(SITES), required=True)
    parser.add_argument("--input", type=Path, required=True, help="Private official-session JSONL")
    parser.add_argument("--output", type=Path, required=True, help="Private output folder outside the repository")
    args = parser.parse_args()
    destination = args.output.resolve()
    repository = Path(__file__).resolve().parents[1]
    if destination == repository or repository in destination.parents:
        parser.error("Private row-level output requires a folder outside the repository")
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination, prefix=".asof-") as temporary:
        temp = Path(temporary)
        result = assess(args.input, temp, args.site)
        for path in sorted(temp.iterdir(), key=lambda p: p.name == "asof-manifest.json"):
            os.replace(path, destination / path.name)
    print(json.dumps({k: result[k] for k in ("site", "input_rows", "sessions_with_valid_window", "decision_rows", "partitions")}))


if __name__ == "__main__":
    main()
