import argparse
import sys
from datetime import datetime
from pathlib import Path

from scripts.approvals import load_config
from scripts.offboard_packet import OFFBOARDS_DIR, format_digest, has_offset
from scripts.ticket import read_ticket

EXAMPLE = "example: python3 -m scripts.offboard_digest --now 2026-12-16T09:00:00-08:00"


def main(argv):
    parser = argparse.ArgumentParser(description="Print recoverable and realized annual savings for offboarding tickets.")
    parser.add_argument("--tickets-dir", default=str(OFFBOARDS_DIR))
    parser.add_argument("--now", default=datetime.now().astimezone().isoformat(timespec="seconds"))
    args = parser.parse_args(argv)
    if not has_offset(args.now):
        print(f"--now needs a UTC offset: {args.now}\n{EXAMPLE}", file=sys.stderr)
        return 2
    tickets = []
    root = Path(args.tickets_dir)
    if root.is_dir():
        for path in sorted(root.glob("*.json")):
            ticket = read_ticket(path.stem, args.tickets_dir)
            if ticket.get("kind") == "spend_offboard":
                tickets.append(ticket)
    print(format_digest(tickets, args.now, load_config()["company_name"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
