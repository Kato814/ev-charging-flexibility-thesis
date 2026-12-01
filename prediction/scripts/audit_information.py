"""Audit ACN declaration visibility and measured charging activity, offline only.

Use the same local arrival-date partitions and as-of rules as the earlier audit.
A raw first complete report has positive kWh and a departure after plug-in, even
if revised, superseded before connection, or already expired when submitted.
The first actionable time is the first connected instant with an unambiguous
latest positive request and a departure strictly in the future. A report issued
before plug-in can become actionable at plug-in. Lookbacks are retrospective
observations bounded to this session; they do not establish current at an
unsampled instant. Counts condition on the sample and the stated denominator.
"""

import argparse
import bisect
import csv
import gzip
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from analyze_availability_timing import available, first_observable
from audit_session_stats import read_sessions as raw_sessions
from audit_timeseries import select_sample
from build_asof import SITES, digest, number, partitions, read_sessions, split_at, timestamp


SPLITS = ("all", "train", "validation", "test")
EVENTS = ("raw_first_complete", "first_actionable")
HORIZONS = (5, 15)
CURRENT_STATES = ("positive_amperes", "zero_amperes", "no_observation",
                  "conflicting_values", "current_data_unavailable", "event_outside_connection")
DONE_STATES = ("before_done", "at_done", "after_done", "done_missing_or_invalid",
               "done_before_connection", "done_after_disconnect")
HEADER = ("site", "split_by_arrival", "first_local_arrival_date", "last_local_arrival_date",
          "scope", "event_or_horizon", "population", "metric", "count", "denominator", "fraction")


def first_raw_time(row, start):
    times = []
    for version in row.get("userInputs") or []:
        if not isinstance(version, dict):
            continue
        t = timestamp(version.get("modifiedAt"))
        energy = number(version.get("kWhRequested"))
        departure = timestamp(version.get("requestedDeparture"))
        if t is not None and energy is not None and energy > 0 and departure is not None and departure > start:
            times.append(t)
    return min(times, default=None)


def done_relation(moment, done, start, end):
    if done is None:
        return "done_missing_or_invalid"
    if done < start:
        return "done_before_connection"
    if done > end:
        return "done_after_disconnect"
    if moment == done:
        return "at_done"
    return "before_done" if moment < done else "after_done"


def index_current(doc):
    raw = doc.get("chargingCurrent")
    if not isinstance(raw, dict):
        return None
    stamps, amps = raw.get("timestamps"), raw.get("current")
    if not isinstance(stamps, list) or not isinstance(amps, list) or not stamps or len(stamps) != len(amps):
        return None
    samples = defaultdict(set)
    for t, value in zip(stamps, amps):
        t = timestamp(t)
        if t is None:
            return None
        # The official field is measured EVSE current (A). A malformed
        # observation at a known timestamp is unknown at that instant.
        if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or value < 0:
            value = None
        samples[t].add(value)
    return sorted(samples), samples


def current_state(trace, moment, start, end, lookback_seconds):
    if not start <= moment < end:
        return "event_outside_connection"
    if trace is None:
        return "current_data_unavailable"
    times, readings = trace
    index = bisect.bisect_right(times, moment) - 1
    if index < 0 or times[index] < max(start, moment - lookback_seconds):
        return "no_observation"
    values = readings[times[index]]
    if len(values) > 1:
        return "conflicting_values"
    value = next(iter(values))
    if value is None:
        return "current_data_unavailable"
    return "positive_amperes" if value > 0 else "zero_amperes"


def sample_traces(folder, source):
    result = {}
    for _, record in select_sample(source, per_stratum=4):
        path = folder / "ts-sample" / (record["_id"] + ".json.gz")
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            doc = json.load(stream)
        if any(doc.get(key) != record.get(key) for key in ("_id", "sessionID", "connectionTime", "disconnectTime")):
            raise ValueError("Cached time-series item does not match the selected metadata")
        result[record["sessionID"]] = index_current(doc)
    if len(result) != 32:
        raise ValueError("Expected the original 32-session year/day-type sample")
    return result


def window_flags(start, end, versions, actionable, cutoff):
    connected = cutoff < end
    times = [v[0] for v in versions]
    ix = bisect.bisect_right(times, cutoff) - 1
    current = connected and ix >= 0 and all(available(versions[ix][1], cutoff))
    ever = actionable is not None and actionable <= cutoff
    if current and not ever:
        raise AssertionError("Current actionability implies prior or simultaneous actionability")
    return connected, current, ever


def analyze(root, site):
    folder = root / site
    source = folder / "sessions.jsonl"
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if digest(source) != manifest["sha256"]:
        raise ValueError(f"{site}: metadata checksum differs from verified download")
    zone = ZoneInfo(SITES[site])
    records, dates = read_sessions(source, zone, Counter())
    if len(records) != manifest["api_total"]:
        raise ValueError(f"{site}: reconcile invalid rows or windows before audit")
    borders, boundaries = partitions(dates, zone)
    saved = json.loads((folder / "asof-manifest.json").read_text(encoding="utf-8"))
    if boundaries != saved["partitions"] or saved["input_sha256"] != manifest["sha256"]:
        raise ValueError(f"{site}: original chronological split or snapshot does not match")
    ranges = {m["split"]: (m["first_arrival_date"], m["last_arrival_date"]) for m in boundaries}
    ranges["all"] = (str(dates[0]), str(dates[-1]))
    traces = sample_traces(folder, source)
    event_metadata = {}
    for row in raw_sessions(source):
        event_metadata[row["sessionID"]] = (
            first_raw_time(row, timestamp(row["connectionTime"])), timestamp(row.get("doneChargingTime"))
        )

    events = Counter()
    horizons = Counter()
    base = Counter()
    done_quality = Counter()
    sample = Counter()
    activities = Counter()
    for start, sid, end, _, _, versions, _ in records:
        raw_time, done = event_metadata[sid]
        _, delay = first_observable(start, versions)
        actionable = start + delay if delay is not None else None
        split = split_at(start, borders)
        done_status = done_relation(start, done, start, end)
        if done_status in DONE_STATES[:3]:
            done_status = "done_valid"
        for group in ("all", split):
            base[group] += 1
            done_quality[group, done_status] += 1
            in_sample = sid in traces
            sample[group] += in_sample
            for name, moment in zip(EVENTS, (raw_time, actionable)):
                if moment is None:
                    continue
                events[group, name, done_relation(moment, done, start, end)] += 1
                if in_sample:
                    for rule, lookback in (("exact_second", 0), ("latest_observation_within_60s", 60)):
                        state = current_state(traces[sid], moment, start, end, lookback)
                        activities[group, name, rule, state] += 1
            for minutes in HORIZONS:
                cutoff = start + minutes * 60
                connected, current, ever = window_flags(start, end, versions, actionable, cutoff)
                for metric, flag in (("still_connected", connected), ("current", current), ("ever", ever),
                                     ("ever_connected", ever and connected),
                                     ("decision_in_later_split", split_at(cutoff, borders) != split)):
                    horizons[group, minutes, metric] += int(flag)

    rows = []
    def add(group, scope, event, population, metric, count, denominator):
        rows.append((site, group, *ranges[group], scope, event, population, metric, count,
                     denominator, f"{count/denominator:.8f}" if denominator else ""))

    for group in SPLITS:
        total = base[group]
        for status in ("done_valid", *DONE_STATES[3:]):
            add(group, "done_quality", "recorded_done_charging", "all_sessions", status,
                done_quality[group, status], total)
        for minutes in HORIZONS:
            den = horizons[group, minutes, "still_connected"]
            label = f"connection_plus_{minutes}m"
            for metric, key in (("still_connected", "still_connected"), ("currently_actionable", "current"),
                                ("ever_actionable", "ever"), ("decision_in_later_split", "decision_in_later_split")):
                add(group, "fixed_minute", label, "all_sessions", metric, horizons[group, minutes, key], total)
            for metric, key in (("currently_actionable", "current"), ("ever_actionable", "ever_connected")):
                add(group, "fixed_minute", label, "still_connected", metric, horizons[group, minutes, key], den)
        for name in EVENTS:
            with_event = sum(events[group, name, state] for state in DONE_STATES)
            add(group, "done_comparison", name, "all_sessions", "event_observed", with_event, total)
            add(group, "done_comparison", name, "all_sessions", "no_such_event", total-with_event, total)
            for state in DONE_STATES:
                add(group, "done_comparison", name, "sessions_with_event", state,
                    events[group, name, state], with_event)
            valid_done = sum(events[group, name, state] for state in DONE_STATES[:3])
            for state in DONE_STATES[:3]:
                add(group, "done_comparison", name, "event_and_valid_done", state,
                    events[group, name, state], valid_done)
            for rule in ("exact_second", "latest_observation_within_60s"):
                sample_events = sum(activities[group, name, rule, state] for state in CURRENT_STATES)
                add(group, rule, name, "sample_sessions", "event_observed", sample_events, sample[group])
                add(group, rule, name, "sample_sessions", "no_such_event", sample[group]-sample_events, sample[group])
                for state in CURRENT_STATES:
                    add(group, rule, name, "sample_sessions_with_event", state,
                        activities[group, name, rule, state], sample_events)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    rows = [row for site in SITES for row in analyze(args.private_root, site)]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="") as stream:
        out = csv.writer(stream, lineterminator="\n")
        out.writerow(HEADER)
        out.writerows(rows)


if __name__ == "__main__":
    main()
