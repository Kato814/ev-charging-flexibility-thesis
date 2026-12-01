"""Fetch and audit official ACN metadata into a private directory outside Git.

Install requests, set ACN_API_TOKEN in the environment, then run:
    python scripts/fetch_acn_sessions.py --output <private-directory>
Rerun with the same output to resume validated pages. Use a new directory
for a new snapshot. Neither tokens nor raw session records are logged.
"""

import argparse
import hashlib
import json
import math
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests


API = "https://ev.caltech.edu/api/v1/sessions"
SITE_IDS = {"jpl": "0001", "caltech": "0002"}
PAGE_SIZE = 100
_local = threading.local()


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def fetch(site, page, limit=PAGE_SIZE, sort="_id"):
    if not hasattr(_local, "session"):
        _local.session = requests.Session()
        _local.session.auth = (os.environ["ACN_API_TOKEN"], "")
    params = {"page": page, "max_results": limit, "sort": sort}
    for attempt in range(6):
        delay = min(2 ** attempt, 30)
        try:
            result = _local.session.get(
                f"{API}/{site}", params=params, timeout=(12, 45),
                allow_redirects=False,
            )
            if result.status_code == 200:
                return result.json()
            if result.status_code not in (408, 425, 429, 500, 502, 503, 504):
                raise RuntimeError(f"{site} page {page}: HTTP {result.status_code}")
            retry_after = result.headers.get("Retry-After", "")
            if retry_after.isdigit():
                delay = max(delay, int(retry_after))
        except (requests.ConnectionError, requests.Timeout, requests.JSONDecodeError):
            pass
        if attempt < 5:
            time.sleep(delay)
    raise RuntimeError(f"{site} page {page}: retries exhausted")


def validate_page(blob, site, page, size, total):
    meta = blob["_meta"]
    if (meta["page"], meta["max_results"], meta["total"]) != (page, size, total):
        raise ValueError(f"{site} page {page}: API pagination or total changed")
    items = blob["_items"]
    if len(items) != min(size, total - (page - 1) * size):
        raise ValueError(f"{site} page {page}: incomplete page")
    next_link = blob.get("_links", {}).get("next", {}).get("href")
    has_more = page * size < total
    if has_more != bool(next_link):
        raise ValueError(f"{site} page {page}: unexpected next-page link")
    if next_link:
        parsed = urlparse(next_link)
        if (not parsed.path.endswith(f"sessions/{site}")
                or parse_qs(parsed.query).get("page") != [str(page + 1)]):
            raise ValueError(f"{site} page {page}: inconsistent next-page link")
    for row in items:
        if (str(row.get("siteID")).zfill(4) != SITE_IDS[site] or not row.get("_id")
                or not row.get("sessionID")):
            raise ValueError(f"{site} page {page}: invalid site or missing identity")
    return items


def write_json(path, obj):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8")
    temporary.replace(path)


def fetch_site(root, site, workers):
    folder = root / site
    pages = folder / "pages"
    pages.mkdir(exist_ok=True, parents=True)
    start = utc_now()
    first = fetch(site, 1)
    total = first["_meta"]["total"]
    size = first["_meta"]["max_results"]
    count = max(1, math.ceil(total / size))
    print(f"{site}: {total} records, {count} pages of up to {size}", flush=True)

    def page_path(number):
        return pages / f"{number:05}.json"

    def get_page(number):
        path = page_path(number)
        if path.exists():
            saved = json.loads(path.read_text(encoding="utf-8"))
            validate_page(saved["response"], site, number, size, total)
            return
        blob = first if number == 1 else fetch(site, number)
        validate_page(blob, site, number, size, total)
        write_json(path, {"fetched_utc": utc_now(), "response": blob})

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for index, _ in enumerate(pool.map(get_page, range(1, count + 1)), 1):
            if index % 50 == 0 or index == count:
                print(f"{site}: {index}/{count} pages verified", flush=True)

    seen_records, seen_sessions = set(), set()
    site_id_encodings = {}
    connections, disconnections, downloads = [], [], []
    digest = hashlib.sha256()
    previous_id = None
    first_id = None
    last_id = None
    ascending = True
    descending = True
    data = folder / "sessions.jsonl"
    temporary = folder / "sessions.partial"
    with temporary.open("wb") as output:
        for number in range(1, count + 1):
            page = json.loads(page_path(number).read_text(encoding="utf-8"))
            downloads.append(page["fetched_utc"])
            rows = validate_page(page["response"], site, number, size, total)
            for row in rows:
                record = row["_id"]
                if record in seen_records:
                    raise ValueError(f"{site} page {number}: duplicate record ID")
                seen_records.add(record)
                seen_sessions.add(row["sessionID"])
                encoding = f"{type(row['siteID']).__name__}:{row['siteID']}"
                site_id_encodings[encoding] = site_id_encodings.get(encoding, 0) + 1
                if previous_id is not None:
                    ascending &= previous_id < record
                    descending &= previous_id > record
                else:
                    first_id = record
                previous_id = last_id = record
                for key, times in (("connectionTime", connections),
                                   ("disconnectTime", disconnections)):
                    if row.get(key):
                        times.append(parsedate_to_datetime(row[key]).astimezone(timezone.utc))
                line = (json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
                output.write(line)
                digest.update(line)
    if len(seen_records) != total or not (ascending or descending):
        raise ValueError(f"{site}: unique records or ordering failed reconciliation")
    # A separate, reverse-sorted request tests the terminal ID and total; a
    # fresh forward request also checks that the cached first page is current.
    forward = fetch(site, 1, 1)
    reverse = fetch(site, 1, 1, "-_id")
    for probe, expected_id in ((forward, first_id), (reverse, last_id)):
        if (probe["_meta"]["total"] != total
                or [item["_id"] for item in probe["_items"]] != ([expected_id] if total else [])):
            raise ValueError(f"{site}: independent endpoint reconciliation failed")
    def bounds(values):
        return [min(values).isoformat(), max(values).isoformat()] if values else []

    manifest = {
        "site": site, "site_id": SITE_IDS[site], "raw_site_id_counts": site_id_encodings,
        "endpoint": f"{API}/{site}",
        "time_series": False, "where": None, "sort": "_id", "api_total": total,
        "page_size": size, "pages": count, "rows": total,
        "unique_record_ids": len(seen_records), "duplicate_record_ids": 0,
        "unique_session_ids": len(seen_sessions),
        "duplicate_session_id_rows": total - len(seen_sessions),
        "connection_utc_range": bounds(connections), "disconnect_utc_range": bounds(disconnections),
        "missing_connection_time": total - len(connections),
        "missing_disconnect_time": total - len(disconnections),
        "first_page_fetched_utc": min(downloads), "last_page_fetched_utc": max(downloads),
        "verification_started_utc": start, "verified_utc": utc_now(),
        "independent_forward_and_reverse_total_and_boundary_id_match": True,
        "sha256": digest.hexdigest(), "file": data.name,
    }
    if data.exists():
        with data.open("rb") as stream:
            old_digest = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                old_digest.update(block)
        if old_digest.hexdigest() != manifest["sha256"]:
            raise ValueError(f"{site}: existing snapshot differs; use a fresh directory")
        temporary.unlink()
    else:
        temporary.replace(data)
    write_json(folder / "manifest.json", manifest)
    print(f"{site}: verified {total} rows, {len(seen_sessions)} unique session IDs", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sites", nargs="+", choices=tuple(SITE_IDS), default=list(SITE_IDS))
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=3)
    args = parser.parse_args()
    root = args.output.resolve()
    project = Path(__file__).resolve().parents[1]
    if root == project or project in root.parents:
        parser.error("select a private output directory outside this research repository")
    if not os.environ.get("ACN_API_TOKEN"):
        parser.error("set ACN_API_TOKEN in the environment")
    for site in args.sites:
        fetch_site(root, site, args.workers)


if __name__ == "__main__":
    main()
