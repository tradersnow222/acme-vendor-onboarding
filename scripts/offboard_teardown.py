import argparse
import sys
from datetime import datetime

from scripts.offboard_packet import (
    OFFBOARDS_DIR, close_exempt, close_offboard, commit_change, format_teardown, has_offset,
    load_offboard_ticket, mark_teardown,
)
from scripts.status import RUNS_DIR

EXAMPLE = "example: python3 -m scripts.offboard_teardown --ticket VO-0001"


def main(argv):
    parser = argparse.ArgumentParser(
        description="Show the teardown checklist, record proof, or close. Close waits until every applicable step is verified.")
    parser.add_argument("--ticket")
    parser.add_argument("--done", choices=("data", "access", "notice", "billing", "registry"))
    parser.add_argument("--proof", default="")
    parser.add_argument("--by")
    parser.add_argument("--certificate")
    parser.add_argument("--confirmation-id")
    parser.add_argument("--end-date")
    parser.add_argument("--savings", type=float)
    parser.add_argument("--close", action="store_true")
    parser.add_argument("--close-exempt", action="store_true")
    parser.add_argument("--at", default=datetime.now().astimezone().isoformat(timespec="seconds"))
    parser.add_argument("--tickets-dir", default=str(OFFBOARDS_DIR))
    parser.add_argument("--runs-dir", default=str(RUNS_DIR))
    args = parser.parse_args(argv)
    actions = sum([args.done is not None, args.close, args.close_exempt])
    if not args.ticket or actions > 1:
        print(f"give --ticket and at most one of --done, --close, --close-exempt\n{EXAMPLE}", file=sys.stderr)
        return 2
    if actions and not has_offset(args.at):
        print(f"--at needs a UTC offset: {args.at}\n{EXAMPLE}", file=sys.stderr)
        return 2
    if args.done and not args.by:
        print(f"--by is required with --done\n{EXAMPLE}", file=sys.stderr)
        return 2
    if not actions:
        try:
            print(format_teardown(load_offboard_ticket(args.ticket, args.tickets_dir)))
        except ValueError as error:
            print(str(error), file=sys.stderr)
            return 2
        return 0

    def mutate(ticket):
        if args.done:
            row = mark_teardown(
                ticket, args.done, args.proof, args.by, args.at, args.certificate,
                args.confirmation_id, args.end_date, args.savings,
            )
            return [row], format_teardown(ticket)
        if args.close_exempt:
            rows = close_exempt(ticket, args.at)
            return rows, f"{args.ticket}: exempted"
        rows = close_offboard(ticket, args.at)
        savings = ticket["registry"]["annual_savings"]
        return rows, f"{args.ticket}: offboarded; savings {savings}"

    return commit_change(args.ticket, args.tickets_dir, args.runs_dir, mutate)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
