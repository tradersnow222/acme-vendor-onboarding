import argparse
import sys
from datetime import datetime

from scripts.offboard_criteria import (
    USAGE_PATH, classify_vendor, find_vendor, format_route, load_usage, names_for,
)
from scripts.offboard_packet import (
    OFFBOARDS_DIR, format_status, has_offset, new_ticket,
)
from scripts.status import RUNS_DIR, audit_row
from scripts.ticket import ticket_path
from scripts.write_back import commit_ticket_and_audit, ticket_lock

EXAMPLE = "example: python3 -m scripts.offboard_ticket --vendor lumen-notes --at 2026-12-01T08:00:00-08:00"


def main(argv):
    parser = argparse.ArgumentParser(description="Open an offboarding ticket from a usage record. The ticket is the audit record.")
    parser.add_argument("--usage", default=str(USAGE_PATH))
    parser.add_argument("--vendor", help="vendor id, request id, or name")
    parser.add_argument("--at", default=datetime.now().astimezone().isoformat(timespec="seconds"))
    parser.add_argument("--tickets-dir", default=str(OFFBOARDS_DIR))
    parser.add_argument("--runs-dir", default=str(RUNS_DIR))
    args = parser.parse_args(argv)
    if not args.vendor:
        print(f"--vendor is required\n{EXAMPLE}", file=sys.stderr)
        return 2
    if not has_offset(args.at):
        print(f"--at needs a UTC offset: {args.at}\n{EXAMPLE}", file=sys.stderr)
        return 2
    try:
        as_of, vendors = load_usage(args.usage)
        vendor = find_vendor(vendors, args.vendor)
    except KeyError:
        print(f"no vendor {args.vendor}\n{EXAMPLE}", file=sys.stderr)
        return 2
    except (OSError, ValueError) as error:
        print(f"cannot open: {error}\n{EXAMPLE}", file=sys.stderr)
        return 2
    result = classify_vendor(vendor, as_of)
    request_id = vendor["request_id"]
    lock = ticket_lock(request_id, args.tickets_dir)
    try:
        if ticket_path(request_id, args.tickets_dir).is_file():
            from scripts.offboard_packet import load_offboard_ticket
            print(format_status(load_offboard_ticket(request_id, args.tickets_dir)))
            return 0
        ticket = new_ticket(vendor, result, args.at)
        row = audit_row(
            "Offboard opened", "script", "scripts.offboard_ticket", args.at,
            f"{result['recommendation']}; flags {', '.join(result['flags']) or 'none'}",
            f"usage as of {as_of.isoformat()} recoverable {result['recoverable_annual']} [ASSUMPTION]",
            "script", "ASSUMPTION",
        )
        try:
            commit_ticket_and_audit(request_id, ticket, [row], args.tickets_dir, args.runs_dir)
        except (ValueError, OSError) as error:
            print(f"{request_id}: not recorded: {error}")
            return 1
    finally:
        lock.close()
    print(format_route(vendor, result, names_for(vendor, result)))
    print(f"ticket: {request_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
