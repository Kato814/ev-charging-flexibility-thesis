"""Summarize arrival-time visibility and first declarations from a verified offline ACN snapshot."""

import argparse
import bisect
import csv
import json
from collections import Counter
from pathlib import Path
from zoneinfo import ZoneInfo

from audit_session_stats import quantile, read_sessions as raw_sessions
from build_asof import SITES, digest, number, read_sessions, timestamp


LIMITS = (0, 1, 5, 15, 30, 60)
HEADINGS = (
    "site",
    "section",
    "population",
    "metric",
    "value",
    "unit",
    "denominator",
    "fraction",
)


def available(value, when):
    if value is None:
        return False, False
    energy, expected, _ = value
    return energy is not None and energy > 0, expected is not None and expected > when


def fieldwise_at_arrival(start, timed_reports):
    """Use only the latest submitted instant at or before connection, with no backfill.

    Each field must agree across every tied version, including missing values.
    A disagreement in one field or in the claimant ID does not suppress the other.
    """
    if not timed_reports:
        return False, False
    latest_reports = timed_reports[max(timed_reports)]
    energies = {energy for energy, _ in latest_reports}
    departures = {departure for _, departure in latest_reports}
    energy = energies.pop() if len(energies) == 1 else None
    departure = departures.pop() if len(departures) == 1 else None
    return available((energy, departure, None), start)


def count_at_arrival(counts, flags):
    energy, departure = flags
    counts["energy"] += energy
    counts["departure"] += departure
    counts["both"] += energy and departure
    counts["energy_only"] += energy and not departure
    counts["departure_only"] += departure and not energy
    counts["neither"] += not (energy or departure)


def first_observable(start, versions):
    """Versions are the time-sorted, conflict-aware views returned by build_asof."""
    times = [t for t, _, _ in versions]
    split = bisect.bisect_right(times, start)
    arrival = available(versions[split - 1][1], start) if split else (False, False)
    if all(arrival):
        return arrival, 0
    for t, value, _ in versions[split:]:
        if all(available(value, t)):
            return arrival, t - start
    return arrival, None


def audit(root, site):
    folder = root / site
    source = folder / "sessions.jsonl"
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if digest(source) != manifest["sha256"]:
        raise ValueError(f"{site}: local snapshot differs from acquisition manifest")

    observed, _ = read_sessions(source, ZoneInfo(SITES[site]), Counter())
    total = len(observed)
    if total != manifest["api_total"]:
        raise ValueError(
            f"{site}: invalid windows or duplicate records require reconciliation"
        )
    original_first = {}
    version_lags = []
    missing_clock = 0
    fieldwise = Counter()
    for row in raw_sessions(source):
        start = timestamp(row["connectionTime"])
        first = None
        at_or_before_arrival = {}
        for version in row.get("userInputs") or []:
            if not isinstance(version, dict):
                missing_clock += 1
                continue
            t = timestamp(version.get("modifiedAt"))
            if t is None:
                missing_clock += 1
                continue
            version_lags.append(t - start)
            e, dep = number(version.get("kWhRequested")), timestamp(
                version.get("requestedDeparture")
            )
            if t <= start:
                at_or_before_arrival.setdefault(t, []).append((e, dep))
            if e is not None and e > 0 and dep is not None and dep > start:
                first = t if first is None else min(first, t)
        count_at_arrival(fieldwise, fieldwise_at_arrival(start, at_or_before_arrival))
        if first is not None:
            original_first[str(row["sessionID"])] = first - start

    cohort = len(original_first)
    delays = []
    marginal = Counter()
    for start, sid, _, _, _, versions, _ in observed:
        at_plug, lag = first_observable(start, versions)
        count_at_arrival(marginal, at_plug)
        if lag is not None:
            if sid not in original_first:
                raise ValueError(
                    "Operational availability outside the retrospective cohort"
                )
            delays.append(lag)
    delays.sort()
    version_lags.sort()
    output = []

    def add(section, population, metric, value, unit, denominator="", rate=False):
        frac = value / denominator if rate and denominator else ""
        output.append(
            (site, section, population, metric, value, unit, denominator, frac)
        )

    for key, count in marginal.items():
        add("arrival_availability", "all_sessions", key, count, "sessions", total, True)
    for key, count in fieldwise.items():
        add("arrival_fieldwise", "all_sessions", key, count, "sessions", total, True)
    for key, count in (
        ("all_sessions", total),
        ("ever_valid_pair", cohort),
        ("ever_actionable", len(delays)),
        ("never_declared_pair", total - cohort),
        ("reported_never_actionable", cohort - len(delays)),
    ):
        add("population", "all_sessions", key, count, "sessions", total, True)
    n = len(version_lags)
    for label, count in (
        ("before", bisect.bisect_left(version_lags, 0)),
        ("equal", version_lags.count(0)),
        ("after", n - bisect.bisect_right(version_lags, 0)),
        ("unparseable", missing_clock),
    ):
        add(
            "version_offset",
            "all_versions",
            label,
            count,
            "versions",
            n + missing_clock,
            True,
        )
    for label, p in (
        ("min", 0),
        ("p10", 0.10),
        ("p25", 0.25),
        ("median", 0.5),
        ("p75", 0.75),
        ("p90", 0.9),
        ("p95", 0.95),
        ("max", 1),
    ):
        if n:
            add(
                "version_offset",
                "dated_versions",
                label,
                quantile(version_lags, p),
                "seconds",
                n,
            )
    raw_lags = sorted(original_first.values())
    for mode, values in (("observable", delays), ("submitted_record", raw_lags)):
        last = 0
        for limit in LIMITS:
            reached = bisect.bisect_right(values, 60 * limit)
            for population, denom in (
                ("ever_valid_pair", cohort),
                ("all_sessions", total),
            ):
                add(
                    f"{mode}_cumulative",
                    population,
                    str(limit),
                    reached,
                    "sessions",
                    denom,
                    True,
                )
            add(
                f"{mode}_bins",
                "ever_valid_pair",
                str(limit),
                reached - last,
                "sessions",
                cohort,
                True,
            )
            last = reached
        add(
            f"{mode}_bins",
            "ever_valid_pair",
            "over60",
            len(values) - last,
            "sessions",
            cohort,
            True,
        )
        add(
            f"{mode}_bins",
            "ever_valid_pair",
            "never_observable",
            cohort - len(values),
            "sessions",
            cohort,
            True,
        )
    # Exact step changes are aggregated by second to plot the observed ECDF.
    for mode, values in (("observable", delays), ("submitted_record", raw_lags)):
        frequencies = Counter(max(0, v) for v in values if v <= 3600)
        for seconds, count in sorted(frequencies.items()):
            add(
                f"{mode}_first_second",
                "ever_valid_pair",
                str(seconds),
                count,
                "sessions",
                cohort,
                True,
            )
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = [row for site in SITES for row in audit(args.private_root, site)]
    with args.output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(HEADINGS)
        writer.writerows(rows)


if __name__ == "__main__":
    main()
