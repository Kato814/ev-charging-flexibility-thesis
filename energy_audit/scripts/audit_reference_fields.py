"""Check archived meter coverage and nominal wiring against frozen JPL API sessions."""

import argparse
import ast
import csv
import gzip
import hashlib
import io
import json
import math
import os
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from build_asof import SITES, digest, partitions, read_sessions, split_at, timestamp

COMMIT = "abb7cf15cc7108913e965d4375cc7270d532b65f"
JPL_TREE = "622e5780628345081ba45ece54b58aec42a478b7"
REPO = "tongxin-li/ACN-Data-Static"
FOLDER = "time series data/jpl/Arroyo_Garage_01"
PORTAL_REF = "5a2373dbab480f56383e4ecf2d118c72c8430df1"
FIELDS = {
    "current": "Charging Current (A)",
    "voltage": "Voltage (V)",
    "meter": "Energy Delivered (kWh)",
    "power": "Power (kW)",
}


def cached(path, url, get, network):
    if not path.exists():
        if not network:
            raise FileNotFoundError("Static audit cache incomplete. Use --fetch to populate it.")
        response = get(url, timeout=(10, 60))
        response.raise_for_status()
        dest = path.with_suffix(".part")
        dest.write_bytes(response.content)
        os.replace(dest, path)
    return path.read_bytes()


def export_name(session):
    return re.sub(r"[_:.]", "-", session.replace(" ", "T")) + ".csv.gz"


def numeric(value):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def analyze(source_dir, cache, network):
    cache.mkdir(parents=True, exist_ok=True)
    source = source_dir / "jpl" / "sessions.jsonl"
    manifest = json.loads((source.parent / "asof-manifest.json").read_bytes())
    if digest(source) != manifest["input_sha256"]:
        raise ValueError("Metadata differs from the frozen audit snapshot")
    zone = ZoneInfo(SITES["jpl"])
    sessions, dates = read_sessions(source, zone, Counter())
    borders, parts = partitions(dates, zone)
    if parts != manifest["partitions"]:
        raise ValueError("Split boundaries differ from the frozen audit")
    metadata = {export_name(sid): split_at(start, borders) for start, sid, *_ in sessions}
    windows = {
        export_name(sid): (start, end, energy) for start, sid, end, _, energy, _, _ in sessions
    }
    if len(metadata) != len(sessions):
        raise ValueError("Session file name mapping has collisions")
    client = requests.Session()
    client.mount(
        "https://",
        HTTPAdapter(
            max_retries=Retry(total=4, backoff_factor=1, status_forcelist=(429, 500, 502, 503, 504))
        ),
    )
    tree = json.loads(
        cached(
            cache / "tree.json",
            f"https://api.github.com/repos/{REPO}/git/trees/{JPL_TREE}",
            client.get,
            network,
        )
    )
    if tree.get("truncated") or tree["sha"] != JPL_TREE:
        raise ValueError("Incomplete or unexpected static JPL directory")
    files = {
        e["path"]: e["sha"]
        for e in tree["tree"]
        if e["type"] == "blob" and e["path"].endswith(".csv.gz")
    }
    days = {f: re.search(r"(20\d\d-\d\d-\d\d)T", f).group(1) for f in files}
    rows = []

    def add(group, key, value, den=""):
        rows.append(("jpl", group, key, value, den))

    add("all_static", "session_files", len(files))
    add("all_static", "first_filename_date", min(days.values()))
    add("all_static", "last_filename_date", max(days.values()))
    for part in ("train", "validation", "test"):
        wanted = {f for f, p in metadata.items() if p == part}
        add(part, "exact_filename_matches", len(wanted.intersection(files)), len(wanted))
    # Compare public stall labels, reading the simulator source as data only.
    portal_url = f"https://raw.githubusercontent.com/zach401/acnportal/{PORTAL_REF}/acnportal/acnsim/network/sites/jpl_acn.py"
    source_tree = ast.parse(cached(cache / "jpl_acn.py", portal_url, client.get, network))
    assignments = {}
    for call in ast.walk(source_tree):
        if (
            isinstance(call, ast.Call)
            and isinstance(call.func, ast.Name)
            and call.func.id == "_add_line2line_evses"
        ):
            for phase, group in zip(("ab", "bc", "ca"), call.args[1:4]):
                for stall in ast.literal_eval(group):
                    if stall in assignments:
                        raise ValueError("Ambiguous simulated stall assignment")
                    assignments[stall] = phase
    if not assignments:
        raise ValueError("Unexpected simulator source layout")
    test_stalls = []
    with source.open(encoding="utf-8") as stream:
        for record in map(json.loads, stream):
            if metadata[export_name(record["sessionID"])] == "test":
                test_stalls.append(record.get("spaceID"))
    add(
        "test_model_reference",
        "matched_space_ids",
        len(set(test_stalls) & assignments.keys()),
        len(set(test_stalls)),
    )
    for phase in ("ab", "bc", "ca", "unknown"):
        add(
            "test_model_reference",
            "sessions_" + phase,
            sum(assignments.get(stall, "unknown") == phase for stall in test_stalls),
            len(test_stalls),
        )
    # Check actual nonempty fields on 20 matched files in each filename year.
    # Missing channels are retained in the sample denominator.
    for year in sorted({day[:4] for day in days.values()}):
        available = [f for f in files if f in metadata and days[f].startswith(year)]
        chosen = sorted(
            available, key=lambda x: hashlib.sha256(("static-meter-v1:" + x).encode()).digest()
        )[:20]
        counts = Counter()
        for name in chosen:
            url = f"https://raw.githubusercontent.com/{REPO}/{COMMIT}/{quote(FOLDER+'/'+name)}"
            body = cached(cache / name, url, client.get, network)
            git_blob = hashlib.sha1(b"blob " + str(len(body)).encode() + b"\0" + body).hexdigest()
            if git_blob != files[name]:
                raise ValueError("Static file content does not match pinned tree")
            with gzip.open(io.BytesIO(body), "rt", encoding="utf-8-sig", newline="") as fp:
                reader = csv.DictReader(fp)
                channels = {k: [] for k in FIELDS}
                start, end, delivered = windows[name]
                meter_inside = []
                for record in reader:
                    for key, col in FIELDS.items():
                        value = numeric(record.get(col))
                        if value is not None:
                            channels[key].append(value)
                            if key == "meter":
                                moment = timestamp(record.get(reader.fieldnames[0]))
                                if moment is not None and start <= moment <= end:
                                    meter_inside.append((moment, value))
            for key, values in channels.items():
                counts[key + "_has_column"] += FIELDS[key] in reader.fieldnames
                counts[key + "_has_finite_value"] += bool(values)
            meter = channels["meter"]
            counts["meter_nondecreasing_with_increase"] += (
                len(meter) > 1
                and max(meter) > min(meter)
                and min(meter) >= 0
                and all(b >= a for a, b in zip(meter, meter[1:]))
            )
            readings = [val for _, val in sorted(meter_inside)]
            counts["in_window_meter_has_rise_and_drop"] += any(
                b > a for a, b in zip(readings, readings[1:])
            ) and any(b < a for a, b in zip(readings, readings[1:]))
            counts["in_window_meter_peak_matches_total_within_0p01_kwh"] += bool(
                readings and delivered is not None and abs(max(readings) - delivered) <= 0.01
            )
        add(year, "matched_file_population", len(available))
        add(year, "historical_sample_files", len(chosen))
        for key, value in sorted(counts.items()):
            add(year, key, value, len(chosen))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--fetch", action="store_true", help="Retrieve missing public static files")
    args = parser.parse_args()
    if args.cache.resolve().is_relative_to(ROOT):
        parser.error("Private sample cache belongs outside the repository")
    rows = analyze(args.source_root, args.cache, args.fetch)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(("site", "population", "metric", "value", "denominator"))
        writer.writerows(rows)


if __name__ == "__main__":
    main()
