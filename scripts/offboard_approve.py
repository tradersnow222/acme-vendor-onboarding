import argparse
import sys
from datetime import datetime

from scripts.approvals import overall_decision
from scripts.offboard_packet import (
    OFFBOARDS_DIR, commit_change, has_offset, record_approval, request_approval_rows,
)
from scripts.status import RUNS_DIR

EXAMPLE = ("example: python3 -m scripts.offboard_approve --ticket VO-0001 --request "
           "--at 2026-12-15T10:00:00-08:00")


def main(argv):
    parser = argparse.ArgumentParser(
        description="Ask the routed approvers, or record a decision a named person already gave.")
    parser.add_argument("--ticket")
    parser.add_argument("--request", action="store_true")
    parser.add_argument("--role")
    parser.add_argument("--name")
    parser.add_argument("--decision")
    parser.add_argument("--quote", default="")
    parser.add_argument("--condition", action="append", default=[])
    parser.add_argument("--at", default=datetime.now().astimezone().isoformat(timespec="seconds"))
    parser.add_argument("--tickets-dir", default=str(OFFBOARDS_DIR))
    parser.add_argument("--runs-dir", default=str(RUNS_DIR))
    args = parser.parse_args(argv)
    recording = bool(args.role or args.name or args.decision)
    if not args.ticket or args.request == recording:
        print(f"give --ticket and either --request or --role with --name and --decision\n{EXAMPLE}", file=sys.stderr)
        return 2
    if not has_offset(args.at):
        print(f"--at needs a UTC offset: {args.at}\n{EXAMPLE}", file=sys.stderr)
        return 2
    if recording and not (args.role and args.name and args.decision and args.quote):
        print(f"--role, --name, --decision, and --quote are required\n{EXAMPLE}", file=sys.stderr)
        return 2

    def mutate(ticket):
        if args.request:
            rows, cancelled, asked = request_approval_rows(ticket, args.at)
            parts = []
            if cancelled:
                parts.append("cancelled " + ", ".join(cancelled))
            if asked:
                parts.append("asked " + ", ".join(
                    f"{role} ({ticket['approvers'][role]['name']})" for role in asked
                ))
            if not parts:
                parts.append("already asked")
            return rows, f"{args.ticket}: " + "; ".join(parts)
        rows = record_approval(ticket, args.role, args.name, args.decision, args.quote, args.at, args.condition)
        overall = overall_decision(ticket["approvers"])
        return rows, f"{args.ticket}: recorded {args.role} {args.name} {args.decision}; overall {overall}"

    return commit_change(args.ticket, args.tickets_dir, args.runs_dir, mutate)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
