import argparse
import sys

from scripts.offboard_packet import OFFBOARDS_DIR, format_status, load_offboard_ticket

EXAMPLE = "example: python3 -m scripts.offboard_status --ticket VO-0001"


def main(argv):
    parser = argparse.ArgumentParser(description="Print one offboarding ticket: recommendation, check-in, pack, approvals, teardown.")
    parser.add_argument("--ticket")
    parser.add_argument("--tickets-dir", default=str(OFFBOARDS_DIR))
    args = parser.parse_args(argv)
    if not args.ticket:
        print(f"--ticket is required\n{EXAMPLE}", file=sys.stderr)
        return 2
    try:
        print(format_status(load_offboard_ticket(args.ticket, args.tickets_dir)))
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
