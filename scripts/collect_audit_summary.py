"""Combine public aggregates. Private session, identity and time-series files stay outside Git."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile


COLUMNS = ["site", "section", "group", "metric", "value", "unit", "denominator"]
SOURCES = ("stats.csv", "asof.csv", "ts.csv")


def fraction(row):
    section, metric, unit = (row[key] for key in ("section", "metric", "unit"))
    counts = {"coverage", "version_timing", "arrival_local", "version_count",
              "modifications_after_first", "sessions_per_identified_user", "arrival_date_local"}
    is_count = (
        (section in counts and unit in {"sessions", "versions", "users"})
        or (section == "users" and metric == "identified_sessions")
        or (section == "timeseries" and unit in {"sessions", "quarter_hours"})
        or (section == "declaration_asof" and unit == "decision_rows")
        or (section.startswith(("departure_error_", "energy_error_")) and unit == "sessions")
        or (section == "identified_user_departure_errors" and metric == "eligible_users")
        or (section == "personal_history" and unit in {"sessions", "decisions", "users"})
    )
    if not is_count or not row["denominator"] or float(row["denominator"]) == 0:
        return ""
    return format(float(row["value"]) / float(row["denominator"]), ".8f")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    seen = set()
    all_rows = []
    for site in ("jpl", "caltech"):
        folder = args.private_root / site
        meta = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        asof = json.loads((folder / "asof-manifest.json").read_text(encoding="utf-8"))
        with (folder / "sessions.jsonl").open("rb") as inp:
            raw_digest = hashlib.file_digest(inp, "sha256").hexdigest()
        if raw_digest != meta["sha256"] or raw_digest != asof["input_sha256"]:
            raise ValueError(f"{site}: inconsistent metadata snapshot")
        for source in SOURCES:
            with (folder / source).open(encoding="utf-8", newline="") as inp:
                reader = csv.DictReader(inp)
                if reader.fieldnames != COLUMNS:
                    raise ValueError(f"{source}: unexpected schema")
                for row in reader:
                    if row["site"] != site or None in row.values():
                        raise ValueError(f"{source}: inconsistent site or malformed row")
                    key = tuple(row[f] for f in ("site", "section", "group", "metric", "unit"))
                    if key in seen:
                        raise ValueError(f"{source}: repeated aggregate key")
                    seen.add(key)
                    row["fraction_of_denominator"] = fraction(row)
                    all_rows.append(row)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=args.output.parent, encoding="utf-8", newline="",
                            delete=False) as tmp:
        writer = csv.DictWriter(tmp, fieldnames=[*COLUMNS,"fraction_of_denominator"], lineterminator="\n")
        writer.writeheader()
        writer.writerows(all_rows)
    Path(tmp.name).replace(args.output)
    print(f"Published {len(all_rows)} aggregate rows, no row-level identifiers.")


if __name__ == "__main__":
    main()
