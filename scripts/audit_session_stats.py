"""Audit ACN session declarations. Only stats.csv is intended for publication.

Usage: python scripts/audit_session_stats.py --private-root PATH --site jpl
Input: PATH/SITE/sessions.jsonl (one original API record per line).
Output: stats.csv, private stats.json and private session_versions.csv.gz next to the input.
Within each session the private version table is chronological by parsed UTC modifiedAt.
Equal instants and unparseable times (placed last) retain their original API source_index.
Tie flags distinguish repeated timestamps from disagreements among valid field values.
Requires Python 3.9+ and IANA timezone data (install tzdata if the OS lacks it).
"""

import argparse
import csv
import gzip
import json
import math
import os
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo


COLUMNS = ("site", "section", "group", "metric", "value", "unit", "denominator")
VERSION_COLUMNS = (
    "session_id", "user_id", "connection_utc", "disconnect_utc", "version_count", "modification_count",
    "source_index", "modified_utc", "modified_relation", "requested_departure_utc",
    "requested_kwh", "minutes_available", "departure_valid", "energy_valid",
    "duplicate_modified_at", "conflicting_departure_at_time", "conflicting_energy_at_time",
)
MODES = ("first_before_disconnect", "last_before_disconnect", "known_at_connection")
FIELDS = ("connectionTime", "disconnectTime", "doneChargingTime", "kWhDelivered",
          "userID", "stationID", "spaceID", "clusterID", "siteID", "timezone")
DECLARATIONS = ("requestedDeparture", "kWhRequested", "minutesAvailable", "modifiedAt")
DAY_GROUPS = ("weekday", "weekend")
HOUR_GROUPS = ("00-05", "06-11", "12-17", "18-23")


def present(value):
    return value is not None and (not isinstance(value, str) or bool(value.strip()))


def as_number(value):
    if not present(value) or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def as_utc(raw):
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        value = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError:
        try:
            value = parsedate_to_datetime(raw)
        except (TypeError, ValueError, OverflowError):
            return None
    if value is None or value.tzinfo is None:
        return None
    return value.astimezone(timezone.utc)


def iso(value):
    return value.isoformat() if value is not None else ""


def quantile(ordered, probability):
    position = probability * (len(ordered) - 1)
    lower = math.floor(position)
    return ordered[lower] + (position - lower) * (ordered[math.ceil(position)] - ordered[lower])


def error_stats(values, target):
    if not values:
        return {"n": 0}
    ordered = sorted(values)
    absolute = sorted(abs(value) for value in values)
    summary = {
        "n": len(values),
        "signed_mean": statistics.fmean(ordered),
        "signed_min": ordered[0],
        "signed_max": ordered[-1],
        "signed_median": quantile(ordered, 0.5),
        "signed_p80": quantile(ordered, 0.8),
        "signed_p90": quantile(ordered, 0.9),
        "signed_p95": quantile(ordered, 0.95),
        "mae": statistics.fmean(absolute),
        "absolute_median": quantile(absolute, 0.5),
        "absolute_p80": quantile(absolute, 0.8),
        "absolute_p90": quantile(absolute, 0.9),
        "absolute_p95": quantile(absolute, 0.95),
        "negative_n": sum(value < 0 for value in values),
        "equal_n": values.count(0),
        "positive_n": sum(value > 0 for value in values),
    }
    if target == "departure":
        summary["within_1h_n"] = sum(value <= 1 for value in absolute)
    return summary


def select(values, take_latest):
    """Conflicting values sharing the selected instant have no determined order."""
    if not values:
        return None, False
    instant = (max if take_latest else min)(time for time, _ in values)
    candidates = {value for time, value in values if time == instant}
    if len(candidates) != 1:
        return None, True
    return candidates.pop(), False


def read_sessions(source):
    with source.open(encoding="utf-8-sig") as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            record = json.loads(line)
            if not isinstance(record, dict) or not present(record.get("sessionID")):
                raise ValueError(f"Missing sessionID or invalid object at input line {line_number}")
            yield record


def audit(site, folder, work):
    site_zone = ZoneInfo("America/Los_Angeles")  # Both supported ACN sites are in California.
    coverage, timings, structural = Counter(), Counter(), Counter()
    version_counts, modification_counts, user_counts = Counter(), Counter(), Counter()
    daily, calendar_groups = Counter(), Counter()
    max_preconnection_seconds = None
    eligible, conflicts = Counter(), Counter()
    errors = defaultdict(list)
    user_errors = defaultdict(lambda: defaultdict(list))
    seen = set()
    rows = []

    def add(section, group, metric, value, unit, denominator):
        rows.append((site, section, group, metric, value, unit, denominator))

    with gzip.open(work / "session_versions.csv.gz", "wt", encoding="utf-8", newline="") as detail:
        out = csv.writer(detail)
        out.writerow(VERSION_COLUMNS)
        for record in read_sessions(folder / "sessions.jsonl"):
            sid = str(record["sessionID"])
            if sid in seen:
                raise ValueError("Duplicate sessionID in input. Reconcile raw pages before computing statistics.")
            seen.add(sid)
            conn = as_utc(record.get("connectionTime"))
            disc = as_utc(record.get("disconnectTime"))
            delivered = as_number(record.get("kWhDelivered"))
            user = str(record["userID"]).strip() if present(record.get("userID")) else None
            if user is not None:
                user_counts[user] += 1
            for field in FIELDS:
                if not present(record.get(field)):
                    coverage["missing_" + field] += 1
            if conn is not None:
                local = conn.astimezone(site_zone)
                day_group = DAY_GROUPS[int(local.weekday() >= 5)]
                hour_group = HOUR_GROUPS[local.hour // 6]
                daily[local.date().isoformat()] += 1
                calendar_groups[day_group] += 1
                calendar_groups[hour_group] += 1
            for field in ("connectionTime", "disconnectTime", "doneChargingTime"):
                if present(record.get(field)) and as_utc(record[field]) is None:
                    coverage["invalid_" + field] += 1
            if present(record.get("kWhDelivered")) and (delivered is None or delivered < 0):
                coverage["invalid_kWhDelivered"] += 1
            if conn is not None and disc is not None and disc <= conn:
                coverage["disconnect_at_or_before_connection"] += 1

            raw = record.get("userInputs")
            versions = raw if isinstance(raw, list) else []
            if raw is not None and not isinstance(raw, list):
                structural["nonlist_userInputs_sessions"] += 1
            version_counts[len(versions)] += 1
            modification_counts[max(0, len(versions) - 1)] += 1
            markers = set()
            times = Counter()
            candidates = {"departure": [], "energy": []}
            detail_rows = []
            prefix = (sid, user, iso(conn), iso(disc), len(versions), max(0, len(versions) - 1))
            if not versions:
                out.writerow((*prefix, *("",) * (len(VERSION_COLUMNS) - len(prefix))))
            for index, version in enumerate(versions):
                if not isinstance(version, dict):
                    structural["malformed_version_entries"] += 1
                    version = {}
                for field in DECLARATIONS:
                    if present(version.get(field)):
                        markers.add("any_nonempty_" + field)
                requested = as_utc(version.get("requestedDeparture"))
                kwh = as_number(version.get("kWhRequested"))
                minutes = as_number(version.get("minutesAvailable"))
                modified = as_utc(version.get("modifiedAt"))
                valid_departure = requested is not None and conn is not None and requested > conn
                valid_energy = kwh is not None and kwh > 0
                if valid_departure:
                    markers.add("any_valid_requestedDeparture")
                if valid_energy:
                    markers.add("any_valid_kWhRequested")
                if minutes is not None and minutes > 0:
                    markers.add("any_valid_minutesAvailable")
                if present(version.get("requestedDeparture")) and present(version.get("kWhRequested")):
                    markers.add("same_version_both_nonempty")
                if valid_departure and valid_energy:
                    markers.add("same_version_both_valid")
                    if user is not None:
                        markers.add("identified_and_same_version_both_valid")
                    if modified is not None:
                        markers.add("same_version_both_valid_and_timestamped")
                        if modified <= conn:
                            markers.add("same_version_both_valid_by_connection")
                        if disc is not None and modified < disc:
                            markers.add("same_version_both_valid_before_disconnect")
                if modified is None:
                    relation = "invalid_modifiedAt" if present(version.get("modifiedAt")) else "missing_modifiedAt"
                else:
                    times[modified] += 1
                    if conn is None:
                        relation = "unknown_connection"
                    elif modified < conn:
                        relation = "before_connection"
                        lead_seconds = (conn - modified).total_seconds()
                        if max_preconnection_seconds is None or lead_seconds > max_preconnection_seconds:
                            max_preconnection_seconds = lead_seconds
                    elif modified == conn:
                        relation = "at_connection"
                    else:
                        relation = "after_connection"
                    if disc is not None and modified >= disc:
                        structural["versions_at_or_after_disconnect"] += 1
                    if valid_departure:
                        candidates["departure"].append((modified, requested))
                        if requested <= modified:
                            structural["versions_expected_departure_at_or_before_submission"] += 1
                    if valid_energy:
                        candidates["energy"].append((modified, kwh))
                timings[relation] += 1
                markers.add("has_" + relation)
                detail_rows.append((modified, index, relation, iso(requested), version.get("kWhRequested"),
                                    version.get("minutesAvailable"), valid_departure, valid_energy))
            conflict_times = {}
            for target, items in candidates.items():
                values_by_time = defaultdict(set)
                for modified, value in items:
                    values_by_time[modified].add(value)
                conflict_times[target] = {time for time, values in values_by_time.items() if len(values) > 1}
            # Sorting private rows is independent of the rule for selecting values at a tied instant.
            detail_rows.sort(key=lambda row: (row[0] is None, row[0], row[1]))
            for modified, index, *fields in detail_rows:
                out.writerow((*prefix, index, iso(modified), *fields, times[modified] > 1,
                              modified in conflict_times["departure"], modified in conflict_times["energy"]))
            duplicates = sum(count - 1 for count in times.values())
            structural["duplicate_modifiedAt_excess_versions"] += duplicates
            if duplicates:
                markers.add("has_duplicate_modifiedAt")
            if versions:
                markers.add("has_userInputs")
            coverage.update(markers)

            if conn is None or disc is None or disc <= conn:
                continue
            for target, items in candidates.items():
                if target == "energy" and (delivered is None or delivered < 0):
                    continue
                for group in ("all", day_group, hour_group):
                    eligible[target, group] += 1
                before_disconnect = [(time, value) for time, value in items if time < disc]
                at_connection = [(time, value) for time, value in before_disconnect if time <= conn]
                for mode, pool, latest in (
                    (MODES[0], before_disconnect, False),
                    (MODES[1], before_disconnect, True),
                    (MODES[2], at_connection, True),
                ):
                    chosen, ambiguous = select(pool, latest)
                    if ambiguous:
                        conflicts[target, mode] += 1
                    if chosen is None:
                        continue
                    if target == "departure":
                        error = (disc - chosen).total_seconds() / 3600
                        if mode == MODES[0] and chosen > min(stamp for stamp, _ in pool):
                            errors["departure", "still_future_at_first_submission", "all"].append(error)
                    else:
                        error = delivered - chosen
                    for group in ("all", day_group, hour_group):
                        errors[target, mode, group].append(error)
                    if user is not None:
                        user_errors[user][target, mode].append(error)

    total = len(seen)
    if not total:
        raise ValueError("No sessions were read; check the raw data before publishing.")
    n_versions = sum(k * v for k, v in version_counts.items())
    add("coverage", "all", "sessions", total, "sessions", total)
    for field in FIELDS:
        coverage.setdefault("missing_" + field, 0)
    for field in ("connectionTime", "disconnectTime", "doneChargingTime", "kWhDelivered"):
        coverage.setdefault("invalid_" + field, 0)
    for field in DECLARATIONS:
        coverage.setdefault("any_nonempty_" + field, 0)
    for field in DECLARATIONS[:3]:
        coverage.setdefault("any_valid_" + field, 0)
    relations = ("before_connection", "at_connection", "after_connection", "unknown_connection",
                 "missing_modifiedAt", "invalid_modifiedAt")
    for metric in ("has_userInputs", "same_version_both_nonempty", "same_version_both_valid",
                   "identified_and_same_version_both_valid",
                   "same_version_both_valid_and_timestamped", "same_version_both_valid_by_connection",
                   "same_version_both_valid_before_disconnect", "has_duplicate_modifiedAt",
                   "disconnect_at_or_before_connection", *("has_" + relation for relation in relations)):
        coverage.setdefault(metric, 0)
    for metric, count in sorted(coverage.items()):
        add("coverage", "all", metric, count, "sessions", total)
    add("versions", "all", "total", n_versions, "versions", total)
    for relation in relations:
        add("version_timing", "all", relation, timings[relation], "versions", n_versions)
    if max_preconnection_seconds is not None:
        add("version_timing", "all", "max_seconds_before_connection", max_preconnection_seconds,
            "seconds", timings["before_connection"])
    for metric in ("nonlist_userInputs_sessions", "malformed_version_entries",
                   "duplicate_modifiedAt_excess_versions", "versions_at_or_after_disconnect",
                   "versions_expected_departure_at_or_before_submission"):
        is_sessions = metric == "nonlist_userInputs_sessions"
        add("versions", "all", metric, structural[metric], "sessions" if is_sessions else "versions",
            total if is_sessions else n_versions)
    for section, histogram in (("version_count", version_counts), ("modifications_after_first", modification_counts)):
        for value, count in sorted(histogram.items()):
            add(section, str(value), "sessions", count, "sessions", total)
    for key in (*DAY_GROUPS, *HOUR_GROUPS):
        add("arrival_local", key, "sessions", calendar_groups[key], "sessions", sum(daily.values()))
    for date, count in sorted(daily.items()):
        add("arrival_date_local", date, "sessions", count, "sessions", sum(calendar_groups[k] for k in DAY_GROUPS))
    if daily:
        for metric, date in (("first_connection_date", min(daily)), ("last_connection_date", max(daily))):
            add("arrival_local", "all", metric, date, "date", sum(daily.values()))
    add("users", "all", "unique_userIDs", len(user_counts), "users", sum(user_counts.values()))
    add("users", "all", "identified_sessions", sum(user_counts.values()), "sessions", total)
    for sessions, users in sorted(Counter(user_counts.values()).items()):
        add("sessions_per_identified_user", str(sessions), "users", users, "users", len(user_counts))
    for target in ("departure", "energy"):
        for mode in MODES:
            section = target + "_error_" + mode
            add(section, "all", "eligible_actuals", eligible[target, "all"], "sessions", total)
            add(section, "all", "conflicting_selected_timestamp", conflicts[target, mode],
                "sessions", eligible[target, "all"])
            for group in ("all", *DAY_GROUPS, *HOUR_GROUPS):
                values = errors[target, mode, group]
                if target == "departure" and mode == "first_before_disconnect" and group == "all":
                    add(section, group, "absolute_over_24h_n", sum(abs(value) > 24 for value in values),
                        "sessions", len(values))
                for metric, value in error_stats(values, target).items():
                    is_count = metric == "n" or metric.endswith("_n")
                    denominator = eligible[target, group] if metric == "n" else len(values)
                    add(section, group, metric, value, "sessions" if is_count else ("hours" if target == "departure" else "kWh"),
                        denominator)
    retrospective = errors["departure", MODES[0], "all"]
    prospective = errors["departure", "still_future_at_first_submission", "all"]
    section = "departure_error_first_before_disconnect"
    add(section, "all", "already_expired_at_submission_n", len(retrospective) - len(prospective),
        "sessions", len(retrospective))
    if prospective:
        add(section, "still_future_at_first_submission", "n", len(prospective), "sessions", len(retrospective))
        add(section, "still_future_at_first_submission", "mae",
            statistics.fmean(abs(x) for x in prospective), "hours", len(prospective))
    user_details = {}
    individual_mae, individual_bias = [], []
    for user, count in sorted(user_counts.items()):
        detail = {"sessions": count}
        for target in ("departure", "energy"):
            for mode in MODES:
                detail[target + "_" + mode] = error_stats(user_errors[user][target, mode], target)
        user_details[user] = detail
        first_departure = detail["departure_first_before_disconnect"]
        if first_departure["n"] >= 5:
            individual_mae.append(first_departure["mae"])
            individual_bias.append(first_departure["signed_mean"])
    group = "at_least_5_valid_departure_pairs"
    add("identified_user_departure_errors", group, "eligible_users", len(individual_mae),
        "users", len(user_counts))
    if individual_mae:
        for metric, values, probability in (
            ("median_user_mae", individual_mae, 0.5), ("p80_user_mae", individual_mae, 0.8),
            ("p10_user_mean_signed_error", individual_bias, 0.1),
            ("p90_user_mean_signed_error", individual_bias, 0.9),
        ):
            add("identified_user_departure_errors", group, metric, quantile(sorted(values), probability),
                "hours", len(individual_mae))
    with (work / "stats.csv").open("w", newline="", encoding="utf-8") as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(COLUMNS)
        writer.writerows(rows)
    with (work / "stats.json").open("w", encoding="utf-8") as jsonfile:
        json.dump({"site": site, "site_timezone": str(site_zone), "sessions": total,
                   "aggregate": [dict(zip(COLUMNS, row)) for row in rows],
                   "private_users": user_details}, jsonfile, ensure_ascii=False, allow_nan=False)
    return total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-root", type=Path, required=True)
    parser.add_argument("--site", choices=("jpl", "caltech"), required=True)
    args = parser.parse_args()
    folder = (args.private_root / args.site).resolve()
    if folder.is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error("Place private session data and user details outside the repository.")
    with TemporaryDirectory(dir=folder) as temporary:
        work = Path(temporary)
        total = audit(args.site, folder, work)
        for name in ("session_versions.csv.gz", "stats.json", "stats.csv"):
            os.replace(work / name, folder / name)
    print(f"{args.site}: {total} sessions; aggregate file: {folder / 'stats.csv'}")


if __name__ == "__main__":
    main()
