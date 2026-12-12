import argparse
import csv
import json
import sys
from datetime import date
from pathlib import Path

# research-checklist.mdc shape, for cancellation facts. A login or NDA fact stays not_found.

REQUIRED = [f"C{n}" for n in range(1, 7)]
LABELS = {"PUBLIC", "SYNTHESIZED", "ASSUMPTION"}
EXAMPLE = "example: python3 -m scripts.check_offboard_pack --pack packs/VO-0001/offboard_pack.json"


def _is_date(value):
    try:
        return date.fromisoformat(value).isoformat() == value
    except (TypeError, ValueError):
        return False


def _fetched(fetch_log):
    with open(fetch_log, newline="") as handle:
        return {line["url"]: line["http_status"] for line in csv.DictReader(handle)}


def check_offboard_pack(rows, fetch_log=None):
    reasons = []
    seen = set()
    fetched = _fetched(fetch_log) if fetch_log and Path(fetch_log).is_file() else None
    for row in rows:
        row_id = row.get("id")
        if row_id not in REQUIRED:
            reasons.append(f"{row_id!r} is not a C-row id")
        seen.add(row_id)
        status = row.get("status")
        if status == "found":
            if not row.get("value"):
                reasons.append(f"{row_id} is found but has no value")
        elif status == "not_found":
            if row.get("value") != "not found":
                reasons.append(f"{row_id} is not_found but value is not 'not found'")
        else:
            reasons.append(f"{row_id} has bad status {status!r}")
        if row.get("label") not in LABELS:
            reasons.append(f"{row_id} has bad label {row.get('label')!r}")
        if not row.get("item"):
            reasons.append(f"{row_id} has no item")
        urls = row.get("source_urls") or []
        if not urls:
            reasons.append(f"{row_id} has no source URL")
        if not _is_date(row.get("checked_date")):
            reasons.append(f"{row_id} has bad checked_date {row.get('checked_date')!r}")
        if fetched is not None:
            for url in urls:
                if url not in fetched:
                    reasons.append(f"{row_id} cites {url} but the fetch log has no line for it")
                elif status == "found" and fetched[url] != "200":
                    reasons.append(f"{row_id} cites {url} without an HTTP 200 in the fetch log")
    reasons += [f"{item} has no row" for item in REQUIRED if item not in seen]
    not_found = sum(row.get("status") == "not_found" for row in rows)
    return {"passed": not reasons, "reasons": reasons, "not_found": not_found, "rows": len(rows)}


def main(argv):
    parser = argparse.ArgumentParser(description="Check an offboarding research pack before approvals.")
    parser.add_argument("--pack", help="path to the pack JSON")
    parser.add_argument("--fetch-log", help="CSV fetch log with url,http_status,fetched_at")
    args = parser.parse_args(argv)
    if not args.pack:
        print(f"--pack is required\n{EXAMPLE}", file=sys.stderr)
        return 2
    path = Path(args.pack)
    if not path.is_file():
        print(f"no pack file at {args.pack}\n{EXAMPLE}", file=sys.stderr)
        return 2
    pack = json.loads(path.read_text())
    result = check_offboard_pack(pack.get("rows") or [], args.fetch_log)
    verdict = "PASS" if result["passed"] else "FAIL"
    print(f"{pack.get('request_id', path.stem)}: {verdict} ({result['rows']} rows, {result['not_found']} not_found)")
    for reason in result["reasons"]:
        print(f"- {reason}")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
