"""Profile signed departure errors using offline JPL and Caltech ACN sessions.

Read only submissions with parseable modifiedAt strictly before actual unplug.
PR #2 accepts expected departure > connection. The operational population also
requires a still-future expectation at submission. No report supplies a value for
an earlier decision. "Last" is a retrospective description of a reported value.
At the selected instant, disagreeing valid declarations make the observation
ambiguous, even when only one of the tied declarations still looks plausible.
"""

import argparse
import csv
import gzip
import os
import statistics
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from audit_session_stats import HOUR_GROUPS, as_utc, quantile, read_sessions
from build_asof import identifier


DEFINITIONS = ("pr2_valid", "future_at_submission")
REPORTS = ("first", "last")
FIELDS = ("site", "definition", "report", "grouping", "group", "metric", "value", "unit", "denominator")
SITE_ZONE = ZoneInfo("America/Los_Angeles")
PERCENTILES = (10, 25, 50, 75, 90)


def submissions(record, conn, disc):
    departures = defaultdict(set)
    identities = defaultdict(set)
    updates = record.get("userInputs")
    for version in updates if isinstance(updates, list) else ():
        if not isinstance(version, dict):
            continue
        moment = as_utc(version.get("modifiedAt"))
        if moment is None or moment >= disc:
            continue
        user = identifier(version.get("userID"))
        if user:
            identities[moment].add(user)
        expected = as_utc(version.get("requestedDeparture"))
        if expected is not None and expected > conn:
            departures[moment].add(expected)
    return departures, identities


def select_report(departures, identities, conn, definition, report):
    # A tied timestamp is eligible for the future-only analysis if it contains
    # a future value. Keep all its otherwise-valid values for the conflict check.
    for moment in sorted(departures, reverse=report == "last"):
        values = departures[moment]
        if definition == "future_at_submission" and max(values) <= max(conn, moment):
            continue
        if len(values) > 1:
            return "conflicting", None, None
        known_ids = set()
        for reported, users in identities.items():
            if reported <= moment:
                known_ids.update(users)
        user = next(iter(known_ids)) if len(known_ids) == 1 else None
        return "selected", next(iter(values)), user
    return "no_eligible_report", None, None


def metrics(errors):
    """Input in seconds. Threshold comparisons use exact observed seconds."""
    n = len(errors)
    result = {"paired_sessions": (n, "sessions")}
    if not n:
        return result
    ordered = sorted(errors)
    result["signed_mean"] = (statistics.fmean(ordered) / 60, "minutes")
    result["mae"] = (statistics.fmean(map(abs, ordered)) / 60, "minutes")
    for pct in PERCENTILES:
        result[f"signed_p{pct}"] = (quantile(ordered, pct / 100) / 60, "minutes")
    counts = {"early": sum(x < 0 for x in ordered), "equal": ordered.count(0), "late": sum(x > 0 for x in ordered)}
    for minutes in (15, 30, 60):
        cutoff = minutes * 60
        counts[f"within_{minutes}m"] = sum(abs(x) <= cutoff for x in ordered)
        counts[f"early_at_least_{minutes}m"] = sum(x <= -cutoff for x in ordered)
        counts[f"late_at_least_{minutes}m"] = sum(x >= cutoff for x in ordered)
    for key, count in counts.items():
        result[key + "_n"] = (count, "sessions")
        result[key + "_share"] = (count / n, "fraction")
    return result


def user_distribution(users, context, rows, private_writer):
    """Equal weight per dated identity. Frequency and bias groups are retrospective."""
    individual = defaultdict(list)
    frequency = Counter()
    direction = Counter()
    for user, errors in sorted(users.items()):
        data = metrics(errors)
        n = len(errors)
        private_writer.writerow((*context, user, *(data[k][0] for k in USER_METRICS)))
        band = "1" if n == 1 else "2-4" if n < 5 else "5-19" if n < 20 else "20+"
        frequency[band] += 1
        if n < 5:
            continue
        early, late = data["early_n"][0], data["late_n"][0]
        direction["more_early" if early > late else "more_late" if late > early else "tied"] += 1
        for key in ("signed_mean", "mae", "early_share", "late_share"):
            individual[key].append(data[key][0])
    for band in ("1", "2-4", "5-19", "20+"):
        rows.append((*context, "retrospective_user_pair_count", band, "users", frequency[band], "users", len(users)))
    count = sum(direction.values())
    rows.append((*context, "equal_weight_users", "at_least_5_pairs", "users", count, "users", len(users)))
    for name in ("more_early", "tied", "more_late"):
        rows.append((*context, "equal_weight_users", "at_least_5_pairs", name + "_users", direction[name], "users", count))
    for key, values in individual.items():
        ordered = sorted(values)
        for pct in PERCENTILES:
            unit = "fraction" if key.endswith("_share") else "minutes"
            rows.append((*context, "equal_weight_users", "at_least_5_pairs", f"user_{key}_p{pct}",
                         quantile(ordered, pct / 100), unit, count))


USER_METRICS = ("paired_sessions", "signed_mean", *(f"signed_p{p}" for p in PERCENTILES),
                "mae", *(s + suffix for s in ("early", "equal", "late") for suffix in ("_n", "_share")))


def analyze_site(site, folder, work):
    errors = defaultdict(list)
    user_errors = defaultdict(lambda: defaultdict(list))
    counts = Counter()
    seen = set()
    for record in read_sessions(folder / "sessions.jsonl"):
        sid = str(record["sessionID"])
        if sid in seen:
            raise ValueError(f"{site}: duplicate source sessionID")
        seen.add(sid)
        conn = as_utc(record.get("connectionTime"))
        disc = as_utc(record.get("disconnectTime"))
        if conn is None or disc is None or disc <= conn:
            continue
        counts["valid_actuals"] += 1
        local = conn.astimezone(SITE_ZONE)
        day = "weekday" if local.weekday() < 5 else "weekend"
        groups = [("all", "all"), ("arrival_day_type", day)]
        if day == "weekday":
            groups.append(("weekday_arrival_hour", HOUR_GROUPS[local.hour // 6]))
        departures, identities = submissions(record, conn, disc)
        for definition in DEFINITIONS:
            for report in REPORTS:
                key = (definition, report)
                status, expected, user = select_report(departures, identities, conn, definition, report)
                counts[key, status] += 1
                if expected is None:
                    continue
                error = (disc - expected).total_seconds()
                for grouping in groups:
                    errors[key, grouping].append(error)
                if user is not None:
                    user_errors[key][user].append(error)
                    counts[key, "paired_with_dated_identity"] += 1
    if not seen:
        raise ValueError(f"{site}: no sessions in snapshot")
    rows = []
    with gzip.open(work / "departure_direction_users.csv.gz", "wt", encoding="utf-8", newline="") as f:
        private_writer = csv.writer(f)
        private_writer.writerow(("site", "definition", "report", "dated_user_id", *USER_METRICS))
        for definition in DEFINITIONS:
            for report in REPORTS:
                key = (definition, report)
                context = (site, *key)
                rows.append((*context, "selection", "all", "valid_actuals", counts["valid_actuals"], "sessions", len(seen)))
                for status in ("no_eligible_report", "conflicting", "selected", "paired_with_dated_identity"):
                    denominator = counts[key, "selected"] if status == "paired_with_dated_identity" else counts["valid_actuals"]
                    rows.append((*context, "selection", "all", status, counts[key, status], "sessions", denominator))
                groups = [("all", "all"), ("arrival_day_type", "weekday"), ("arrival_day_type", "weekend")]
                groups.extend(("weekday_arrival_hour", band) for band in HOUR_GROUPS)
                for grouping in groups:
                    values = errors[key, grouping]
                    for metric, (value, unit) in metrics(values).items():
                        rows.append((*context, *grouping, metric, value, unit, len(values)))
                user_distribution(user_errors[key], context, rows, private_writer)
    return rows


def self_check():
    start = datetime(2020, 1, 1, tzinfo=timezone.utc)

    def t(minutes):
        return start + timedelta(minutes=minutes)

    def version(modified, expected, user):
        return {"modifiedAt": t(modified).isoformat(), "requestedDeparture": t(expected).isoformat(), "userID": user}

    # The API list is deliberately out of chronological order. The final entry
    # at the unplug instant is unavailable. The last earlier report has expired.
    updates = [version(120, 130, "B"), version(100, 90, "B"), version(20, 115, "A"), version(5, 105, "A")]
    d, ids = submissions({"userInputs": updates}, start, t(120))
    assert select_report(d, ids, start, "future_at_submission", "first") == ("selected", t(105), "A")
    assert select_report(d, ids, start, "future_at_submission", "last") == ("selected", t(115), "A")
    assert select_report(d, ids, start, "pr2_valid", "last") == ("selected", t(90), None)
    # Same timestamp, one past and one future value: do not resolve the tie by validity or by list order.
    d, ids = submissions({"userInputs": [version(5, 2, "A"), version(5, 20, "A"), version(8, 30, "A")]}, start, t(120))
    assert select_report(d, ids, start, "future_at_submission", "first")[0] == "conflicting"
    d, ids = submissions({"userInputs": [version(5, 5, "A"), version(120, 240, "A")]}, start, t(120))
    assert select_report(d, ids, start, "future_at_submission", "last")[0] == "no_eligible_report"
    data = metrics([-3600, -1800, -900, 0, 900, 1800, 3600])
    for minutes, count in ((15, 3), (30, 5), (60, 7)):
        assert data[f"within_{minutes}m_n"][0] == count
        assert data[f"early_at_least_{minutes}m_n"][0] == data[f"late_at_least_{minutes}m_n"][0] == (9-count)//2
    assert data["signed_mean"][0] == 0 and data["signed_p50"][0] == 0
    print("PASS: chronology, inclusive thresholds, ties, expired reports, identity timing and unplug cutoff")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-root", type=Path, help="External directory with SITE/sessions.jsonl")
    parser.add_argument("--output", type=Path, default=Path("departure_mismatch_direction.csv"))
    parser.add_argument("--self-check", action="store_true")
    args = parser.parse_args()
    if args.self_check:
        self_check()
        if args.private_root is None:
            return
    if args.private_root is None:
        parser.error("--private-root is required to analyze snapshots")
    repository = Path(__file__).resolve().parents[1]
    if args.private_root.resolve().is_relative_to(repository):
        parser.error("Keep all individual user profiles outside the repository")
    rows = []
    for site in ("jpl", "caltech"):
        folder = (args.private_root / site).resolve()
        if folder.is_relative_to(repository):
            parser.error("Keep all individual user profiles outside the repository")
        with tempfile.TemporaryDirectory(dir=folder) as temporary:
            work = Path(temporary)
            rows.extend(analyze_site(site, folder, work))
            os.replace(work / "departure_direction_users.csv.gz", folder / "departure_direction_users.csv.gz")
    with tempfile.TemporaryDirectory(dir=args.output.resolve().parent) as temporary:
        path = Path(temporary) / "aggregate.csv"
        with path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(FIELDS)
            writer.writerows(rows)
        os.replace(path, args.output)
    print(f"{len(rows)} aggregate rows written to {args.output}")


if __name__ == "__main__":
    main()
