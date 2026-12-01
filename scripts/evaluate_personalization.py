"""Offline arrival-time personalization audit. Writes only per-site aggregate results.

Groups use the timestamped declaration identity. No retrospective top-level user ID
is read. Coverage denominators contain every test arrival, even without a target.
Dwell = physical disconnect minus connection. Bias = observed minus predicted.
"""
import argparse
import bisect
import csv
import json
import math
import os
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo
from datetime import datetime

from build_asof import SITES, digest, identifier, number, partitions, timestamp


GROUPS = ("id_unavailable", "0", "1-4", "5-9", "10-19", "ge20")
MODES = ("fixed_train", "rolling_completed")
MODELS = ("station", "user", "user_ge5_else_station")
COLUMNS = (
    "site record_type history_policy history_group comparison_set method distinct_visible_users "
    "test_sessions all_test_sessions test_session_fraction actual_departure_valid_n "
    "actual_departure_valid_fraction arrival_declaration_error_valid_n arrival_declaration_error_valid_fraction "
    "predicted_and_scored_n predicted_and_scored_fraction mae_hours bias_actual_minus_forecast_hours "
    "p80_coverage p80_pinball_hours p90_coverage p90_pinball_hours"
).split()


@dataclass
class Session:
    start: float
    end: float | None
    dwell: float | None
    arrival_id: str
    history_id: str
    declaration_valid: bool
    history_eligible: bool


def session_from(record):
    start = timestamp(record.get("connectionTime"))
    if start is None:
        raise ValueError("A missing connection timestamp cannot be assigned to a calendar split")
    end = timestamp(record.get("disconnectTime"))
    dwell = (end - start) / 3600 if end is not None and end > start else None
    delivered = number(record.get("kWhDelivered"))
    latest = None
    projections = set()
    early_ids, eventual_ids = set(), set()
    updates = record.get("userInputs")
    for version in updates if isinstance(updates, list) else []:
        modified = timestamp(version.get("modifiedAt")) if isinstance(version, dict) else None
        if modified is None:
            continue
        person = identifier(version.get("userID"))
        if end is not None and modified < end and person:
            eventual_ids.add(person)
        if modified > start:
            continue
        if person:
            early_ids.add(person)
        if latest is None or modified > latest:
            latest = modified
            projections.clear()
        if modified == latest:
            projections.add((number(version.get("kWhRequested")), timestamp(version.get("requestedDeparture")), person))
    declared = next(iter(projections))[1] if len(projections) == 1 else None
    return Session(start, end, dwell, next(iter(early_ids)) if len(early_ids) == 1 else "",
                   next(iter(eventual_ids)) if len(eventual_ids) == 1 else "",
                   declared is not None and declared > start,
                   dwell is not None and delivered is not None and delivered > 0)


def read_site(root, site):
    folder = root / site
    source = folder / "sessions.jsonl"
    manifest = json.loads((folder / "asof-manifest.json").read_text(encoding="utf-8"))
    if manifest["site"] != site or manifest["input_sha256"] != digest(source):
        raise ValueError(f"{site}: source and as-of snapshot disagree")
    seen, dates = set(), set()
    sessions = []
    zone = ZoneInfo(SITES[site])
    with source.open(encoding="utf-8-sig") as stream:
        for line in stream:
            if not line.strip():
                continue
            record = json.loads(line)
            sid = identifier(record.get("sessionID")) or identifier(record.get("_id"))
            if not sid or sid in seen:
                raise ValueError(f"{site}: missing or nonunique session identifier")
            seen.add(sid)
            session = session_from(record)
            sessions.append(session)
            dates.add(datetime.fromtimestamp(session.start, zone).date())
    bounds, meta = partitions(sorted(dates), zone)
    if meta != manifest["partitions"] or len(sessions) != manifest["input_rows"]:
        raise ValueError(f"{site}: chronological partitions or counts differ from the audited snapshot")
    return sessions, bounds


def group_of(user, n):
    if not user:
        return GROUPS[0]
    return GROUPS[1 + bisect.bisect_right((1, 5, 10, 20), n)]


def prediction(sorted_history):
    if not sorted_history:
        return None
    values = []
    for tau in (0.5, 0.8, 0.9):
        position = (len(sorted_history) - 1) * tau
        lo, hi = math.floor(position), math.ceil(position)
        values.append(sorted_history[lo] + (position - lo) * (sorted_history[hi] - sorted_history[lo]))
    return values


class Group:
    def __init__(self):
        self.total = self.dwell = self.error = 0
        self.users = set()

    def add(self, session):
        self.total += 1
        self.dwell += session.dwell is not None
        self.error += session.dwell is not None and session.declaration_valid
        if session.arrival_id:
            self.users.add(session.arrival_id)


class Score:
    def __init__(self):
        self.n = 0
        self.sums = [0.0] * 6

    def add(self, actual, quantiles):
        if actual is None or quantiles is None:
            return
        self.n += 1
        median_error, e80, e90 = (actual - q for q in quantiles)
        values = (abs(median_error), median_error, float(e80 <= 0), max(.8*e80, -.2*e80),
                  float(e90 <= 0), max(.9*e90, -.1*e90))
        for i, value in enumerate(values):
            self.sums[i] += value


def frac(num, den):
    return round(num / den, 8) if den else ""


def audit(sessions, bounds, site):
    train_end, test_start = bounds
    tests = sorted((s for s in sessions if s.start >= test_start), key=lambda s: s.start)
    # Both history protocols count past sessions with a valid dwell and positive
    # observed delivery, as in build_asof. Dwell targets in the test period have
    # no kWh filter. The complete test denominator is fixed before label checks.
    completions = sorted((s for s in sessions if s.history_eligible), key=lambda s: s.end)
    results = []
    for mode in MODES:
        available = completions if mode == "rolling_completed" else [s for s in completions if s.end < train_end]
        cursor = 0
        station_history, user_history = [], defaultdict(list)
        groups = {g: Group() for g in ("all", *GROUPS)}
        populations, scores = defaultdict(Group), defaultdict(Score)
        for session in tests:
            while cursor < len(available) and available[cursor].end < session.start:
                prior = available[cursor]
                bisect.insort(station_history, prior.dwell)
                if prior.history_id:
                    bisect.insort(user_history[prior.history_id], prior.dwell)
                cursor += 1
            personal = user_history.get(session.arrival_id, ())
            size = len(personal)
            group = group_of(session.arrival_id, size)
            for g in ("all", group):
                groups[g].add(session)
            station, user = prediction(station_history), prediction(personal)
            models = (station, user, user if size >= 5 else station)
            samples = ["all_test"]
            if size:
                samples.append("same_history_ge1")
            if size >= 5:
                samples.append("same_history_ge5")
            for sample in samples:
                populations[sample].add(session)
                for name, pred in zip(MODELS, models):
                    scores[sample, name].add(session.dwell, pred)
        def population(g, hidden=False):
            return {"distinct_visible_users": "" if hidden else len(g.users), "test_sessions": g.total,
                    "all_test_sessions": len(tests), "test_session_fraction": frac(g.total, len(tests)),
                    "actual_departure_valid_n": g.dwell, "actual_departure_valid_fraction": frac(g.dwell, g.total),
                    "arrival_declaration_error_valid_n": g.error,
                    "arrival_declaration_error_valid_fraction": frac(g.error, g.total)}
        for name, group in groups.items():
            results.append(dict(site=site, record_type="coverage", history_policy=mode, history_group=name,
                                **population(group, hidden=name=="id_unavailable")))
        for sample in ("all_test", "same_history_ge1", "same_history_ge5"):
            for model in MODELS:
                group = populations[sample]
                score = scores[sample, model]
                row = dict(site=site, record_type="dwell_baseline", history_policy=mode, comparison_set=sample,
                           method=model, **population(group), predicted_and_scored_n=score.n,
                           predicted_and_scored_fraction=frac(score.n, group.total))
                row.update(zip(COLUMNS[-6:], (frac(total, score.n) for total in score.sums)))
                results.append(row)
    return results


def verify_legacy(folder, rows):
    # Independently reconstructed group membership must reproduce published
    # arrival counts whenever every test session has a joint dwell/energy label.
    with (folder / "asof.csv").open(encoding="utf-8") as stream:
        original = {(r["group"], r["metric"]): int(r["value"]) for r in csv.DictReader(stream)
                    if r["section"] == "personal_history" and r["unit"] == "sessions"
                    and r["group"].startswith("arrival/") and r["group"].endswith("/dated_id")}
    for mode in MODES:
        r = {x["history_group"]: x["test_sessions"] for x in rows
             if x["history_policy"]==mode and x["record_type"]=="coverage"}
        key = "arrival/"+mode+"/dated_id"
        if sum(r[g] for g in GROUPS) != r["all"]:
            raise AssertionError("Exclusive session groups fail to reconcile")
        if original[key, "all_test_with_labels"] != r["all"]:
            continue  # New report explicitly retains missing test targets.
        for name, actual in (("eq0",r["0"]), ("ge1",sum(r[g] for g in GROUPS[2:])),
                             ("ge5",sum(r[g] for g in GROUPS[3:])), ("ge10",r["10-19"]+r["ge20"]),
                             ("ge20",r["ge20"]), ("identity_unavailable",r["id_unavailable"])):
            if actual != original[key, name]:
                raise AssertionError("History bins differ from the arrival-time audit")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    summary = []
    for site in ("jpl", "caltech"):
        sessions, bounds = read_site(args.private_root, site)
        rows = audit(sessions, bounds, site)
        verify_legacy(args.private_root/site, rows)
        summary.extend(rows)
    with NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=args.output.parent,
                            delete=False, prefix=".personalization-") as output:
        temp = Path(output.name)
        try:
            writer = csv.DictWriter(output, fieldnames=COLUMNS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(summary)
        except Exception:
            output.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, args.output)
    finally:
        temp.unlink(missing_ok=True)
    print(f"Verified {len(summary)} aggregate rows; SHA-256 {digest(args.output)}")


if __name__ == "__main__":
    main()
