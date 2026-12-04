import argparse
import fcntl
import json
import os
import sys
import tempfile
from pathlib import Path

from scripts.check_pack import check_pack
from scripts.sensitive import checked_text
from scripts.ticket import TICKETS_DIR, read_ticket, ticket_path

EXAMPLE = "example: python3 -m scripts.write_back --ticket VR-0001 --pack packs/VR-0001/pack.json"


def write_ticket(ticket, request_id, tickets_dir=TICKETS_DIR):
    path = ticket_path(request_id, tickets_dir)
    text = checked_text(json.dumps(ticket, indent=2) + "\n")
    with tempfile.NamedTemporaryFile("w", dir=path.parent, suffix=".tmp", delete=False) as f:
        f.write(text)
    os.replace(f.name, path)


def ticket_lock(request_id, tickets_dir=TICKETS_DIR):
    path = ticket_path(request_id, tickets_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path.with_name(f"{request_id}.lock"), "a+")
    fcntl.flock(handle, fcntl.LOCK_EX)
    return handle


def commit_ticket_and_audit(request_id, ticket, rows, tickets_dir=TICKETS_DIR, runs_dir=None):
    from scripts.status import RUNS_DIR, append_audit_row, validate_audit_row

    runs_dir = runs_dir or RUNS_DIR
    checked_text(json.dumps(ticket, indent=2) + "\n")
    for row in rows:
        validate_audit_row(row)
    for row in rows:
        append_audit_row(request_id, row, runs_dir)
    write_ticket(ticket, request_id, tickets_dir)


def usage_error(message):
    print(f"{message}\n{EXAMPLE}", file=sys.stderr)
    return 2


def main(argv):
    parser = argparse.ArgumentParser(description="Write a research pack back to its ticket if it passes the pack check.")
    parser.add_argument("--ticket", help="request id, e.g. VR-0001")
    parser.add_argument("--pack", help="path to the pack JSON file")
    parser.add_argument("--tickets-dir", default=TICKETS_DIR, help="folder the tickets live in")
    args = parser.parse_args(argv)
    if not args.ticket or not args.pack:
        return usage_error("both --ticket and --pack are required")
    if not ticket_path(args.ticket, args.tickets_dir).is_file():
        return usage_error(f"no ticket {args.ticket} in {args.tickets_dir}")
    if not Path(args.pack).is_file():
        return usage_error(f"no pack file at {args.pack}")

    ticket = read_ticket(args.ticket, args.tickets_dir)
    pack = json.loads(Path(args.pack).read_text())
    if pack.get("request_id") != ticket["request_id"]:
        print(f"{args.ticket}: pack is for {pack.get('request_id')!r}, not {ticket['request_id']}; ticket not updated")
        return 1

    result = check_pack(pack["rows"], Path(args.pack).with_name("fetch_log.csv"))
    if not result["passed"]:
        print(f"{args.ticket}: pack check FAIL")
        for reason in result["reasons"]:
            print(f"- {reason}")
        return 1

    ticket["research"].update(status="done", pack_check=result, pack_path=args.pack)
    ticket["counts"]["exceptions"]["not_found_pack_rows"] = result["not_found"]
    write_ticket(ticket, args.ticket, args.tickets_dir)
    print(f"{args.ticket}: pack check PASS ({len(pack['rows'])} rows, {result['not_found']} not_found); ticket updated")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
