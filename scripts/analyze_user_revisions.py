"""Aggregate ACN user revisions from offline sessions.jsonl for JPL and Caltech.

Run: python scripts/analyze_user_revisions.py --private-root DIR --output user_revision_analysis.csv
Scope: all days, valid connection windows, submissions strictly before disconnect.
A submission just before connection is observed at connection. The delay column is
the signed source timestamp difference, not the time at which a control can start.
One distinct submitted instant after the first is one revision event, even if
its values are unchanged. All fields must match to collapse same-instant copies.
A conflicting instant is a barrier; a missing timestamp makes ordering the whole
session impossible. A valid departure is after connection; valid energy is >0.
Missing/invalid fields and conflicting instants never borrow earlier/later values.
First-to-last changes require an uninterrupted valid field sequence in a revised
session. Done-charging time, disconnect and eventual revision counts are used
only retrospectively. Departure error = actual disconnect minus declared departure.
"""

import argparse
import csv
import os
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean
from tempfile import NamedTemporaryFile

from audit_session_stats import COLUMNS, as_number, quantile, read_sessions
from build_asof import timestamp


SITES = ("jpl", "caltech")
FIELDS = ("departure", "energy")
BUCKETS = ("0", "1", "2", "3+")


def events_for_session(raw, start, end, counts):
    """Keep barriers in the chronological sequence, including per-field gaps."""
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        counts["invalid_version_container_sessions"] += 1
        return None
    by_time = defaultdict(list)
    unordered = False
    for update in raw:
        counts["raw_versions_in_valid_windows"] += 1
        moment = timestamp(update.get("modifiedAt")) if isinstance(update, dict) else None
        if moment is None:
            counts["unorderable_versions"] += 1
            unordered = True
        elif moment >= end:
            counts["versions_at_or_after_disconnect"] += 1
        else:
            by_time[moment].append(update)
    if unordered:
        counts["unorderable_sessions"] += 1
        return None

    events = []
    for moment, same_time in sorted(by_time.items()):
        distinct = []
        for update in same_time:
            if update not in distinct:
                distinct.append(update)
        counts["identical_extra_versions"] += len(same_time) - len(distinct)
        if len(distinct) > 1:
            counts["conflicting_instants"] += 1
            events.append((moment, None, None, True))
            continue
        update = distinct[0]
        departure = timestamp(update.get("requestedDeparture"))
        energy = as_number(update.get("kWhRequested"))
        departure = departure if departure is not None and departure > start else None
        energy = energy if energy is not None and energy > 0 else None
        counts["instants_with_invalid_departure"] += departure is None
        counts["instants_with_invalid_or_nonpositive_energy"] += energy is None
        events.append((moment, departure, energy, False))
    return events


def field_changes(before, after):
    if before is None or after is None:
        return None
    return after - before


def analyze(source, site):
    counts = Counter()
    seen = set()
    changes = defaultdict(list)
    delay = []
    end_relations = Counter()
    unknown_done = Counter()
    groups = Counter()
    errors = defaultdict(list)
    for session in read_sessions(source):
        sid = session["sessionID"]
        if sid in seen:
            raise ValueError(f"{site}: duplicate session identifier")
        seen.add(sid)
        counts["sessions"] += 1
        start = timestamp(session.get("connectionTime"))
        end = timestamp(session.get("disconnectTime"))
        if start is None or end is None or end <= start:
            counts["invalid_window_sessions"] += 1
            continue
        events = events_for_session(session.get("userInputs"), start, end, counts)
        if events is None:
            continue
        if not events:
            counts["sessions_without_visible_submissions"] += 1
            continue

        counts["sessions_with_visible_submissions"] += 1
        counts["visible_submission_instants"] += len(events)
        conflicted = any(event[3] for event in events)
        counts["sessions_with_conflicting_instants"] += conflicted
        n = len(events) - 1
        done = timestamp(session.get("doneChargingTime"))
        unavailable_reason = "missing_or_invalid"
        if done is not None and not start <= done <= end:
            counts["done_charging_outside_window_sessions_with_submissions"] += 1
            unavailable_reason = "before_connection" if done < start else "after_disconnect"
            done = None
        for previous, current in zip(events, events[1:]):
            moment = current[0]
            delay.append((moment - start) / 60)
            if done is None:
                end_relations["unknown"] += 1
                unknown_done[unavailable_reason] += 1
            elif moment < done:
                end_relations["before"] += 1
            elif moment == done:
                end_relations["equal"] += 1
            else:
                end_relations["after"] += 1
            for col, field in enumerate(FIELDS, start=1):
                changes["adjacent", field].append(field_changes(previous[col], current[col]))
        if n:
            counts["sessions_with_revision_events"] += 1
            for col, field in enumerate(FIELDS, start=1):
                valid_segment = all(event[col] is not None for event in events)
                delta = field_changes(events[0][col], events[-1][col]) if valid_segment else None
                changes["first_to_last", field].append(delta)

        # Same-instant conflicts obscure both the count of individual edits
        # and their order, so exclude these sessions from count-stratified errors.
        if not conflicted:
            bucket = str(n) if n < 3 else "3+"
            groups[bucket] += 1
            for label, event in (("first", events[0]), ("last", events[-1])):
                if event[1] is not None:
                    errors[bucket, label].append((end - event[1]) / 3600)

    rows = []

    def emit(section, group, metric, value, unit, denominator):
        if isinstance(value, float):
            value = format(value, ".10g")
        rows.append((site, section, group, metric, value, unit, denominator))

    for key in ("sessions", "invalid_window_sessions", "invalid_version_container_sessions",
                "unorderable_sessions", "sessions_without_visible_submissions",
                "sessions_with_visible_submissions", "sessions_with_revision_events",
                "sessions_with_conflicting_instants", "done_charging_outside_window_sessions_with_submissions"):
        emit("coverage", "all", key, counts[key], "sessions", counts["sessions"])
    for key in ("raw_versions_in_valid_windows", "unorderable_versions",
                "versions_at_or_after_disconnect", "identical_extra_versions"):
        emit("coverage", "valid_windows", key, counts[key], "versions", counts["raw_versions_in_valid_windows"])
    for key in ("visible_submission_instants", "conflicting_instants", "instants_with_invalid_departure",
                "instants_with_invalid_or_nonpositive_energy"):
        emit("coverage", "ordered_sessions", key, counts[key], "instants", counts["visible_submission_instants"])

    def magnitudes(section, group, values, unit):
        ordered = sorted(values)
        absolute = sorted(abs(value) for value in values)
        metrics = {
            "mean_signed": fmean(ordered) if ordered else "",
            "mean_absolute": fmean(absolute) if ordered else "",
            "median_signed": quantile(ordered, .5) if ordered else "",
            "median_absolute": quantile(absolute, .5) if ordered else "",
            "p90_absolute": quantile(absolute, .9) if ordered else "",
        }
        for metric, value in metrics.items():
            emit(section, group, metric, value, unit, len(ordered))

    for comparison in ("adjacent", "first_to_last"):
        sampling_unit = "revision_events" if comparison == "adjacent" else "sessions"
        for field in FIELDS:
            group = field
            values = changes[comparison, field]
            scale = 3600 if field == "departure" else 1
            valid = [val / scale for val in values if val is not None]
            down, up = ("earlier", "later") if field == "departure" else ("decrease", "increase")
            for metric, count in (("all", len(values)), ("comparable", len(valid)),
                                  ("incomparable", len(values)-len(valid)),
                                  (down, sum(v < 0 for v in valid)), ("unchanged", valid.count(0)),
                                  (up, sum(v > 0 for v in valid))):
                emit(comparison, group, metric, count, sampling_unit, len(values))
            magnitudes(comparison, group, valid, "hours" if field == "departure" else "kWh")
    for name in ("before", "equal", "after", "unknown"):
        emit("revision_timing", "relative_to_done_charging", name, end_relations[name],
             "revision_events", len(delay))
    for reason in ("missing_or_invalid", "before_connection", "after_disconnect"):
        emit("revision_timing", "unknown_done_charging_reason", reason, unknown_done[reason],
             "revision_events", end_relations["unknown"])
    ordered_delay = sorted(delay)
    for name, p in (("p10", .1), ("median", .5), ("p90", .9)):
        value = quantile(ordered_delay, p) if delay else ""
        emit("revision_timing", "minutes_since_connection", name, value, "minutes", len(delay))
    for label, count in (("before_connection", sum(v < 0 for v in delay)),
                         ("0_to_15_minutes_inclusive", sum(0 <= v <= 15 for v in delay)),
                         ("over_15_to_60_minutes", sum(15 < v <= 60 for v in delay)),
                         ("over_60_minutes", sum(v > 60 for v in delay))):
        emit("revision_timing", "minutes_since_connection", label, count, "revision_events", len(delay))
    for bucket in BUCKETS:
        emit("revision_count", bucket, "sessions", groups[bucket], "sessions", sum(groups.values()))
        for label in ("first", "last"):
            group = bucket + "/" + label
            values = errors[bucket, label]
            emit("departure_error_by_revision_count", group, "evaluable", len(values), "sessions", groups[bucket])
            for metric, count in (("actual_earlier", sum(v < 0 for v in values)),
                                  ("equal", values.count(0)), ("actual_later", sum(v > 0 for v in values))):
                emit("departure_error_by_revision_count", group, metric, count, "sessions", len(values))
            magnitudes("departure_error_by_revision_count", group, values, "hours")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-root", type=Path, required=True, help="Parent of the site folders")
    parser.add_argument("--output", type=Path, required=True, help="Public aggregate CSV destination")
    args = parser.parse_args()
    rows = []
    for site in SITES:
        rows.extend(analyze(args.private_root / site / "sessions.jsonl", site))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=args.output.parent, delete=False, encoding="utf-8", newline="") as stream:
        temp = Path(stream.name)
        try:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(COLUMNS)
            writer.writerows(rows)
        except BaseException:
            stream.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, args.output)
    finally:
        temp.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
