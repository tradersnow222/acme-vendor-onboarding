import argparse
import sys
from pathlib import Path

from scripts.approvals import load_config
from scripts.offboard import vendor_tier
from scripts.review import next_review, notice_by, open_review
from scripts.ticket import APPROVED_DECISIONS, TICKETS_DIR, business_owner, read_ticket, vendor_name


def register_lines(tickets_dir, config):
    lines = []
    for path in sorted(Path(tickets_dir).glob("*.json")):
        ticket = read_ticket(path.stem, tickets_dir)
        exit_case = ticket.get("exit")
        if ticket.get("final_decision") not in APPROVED_DECISIONS or (exit_case and exit_case["closed_at"]):
            continue
        try:
            owner = business_owner(ticket)
        except ValueError:
            print(f"warning: {path.stem} has no business owner; skipped", file=sys.stderr)
            continue
        contract = ticket.get("contract")
        renewal = f"{contract['term_end']} (notice by {notice_by(ticket)})" if contract else "-"
        state = "exiting" if exit_case else "review open" if open_review(ticket) else "active"
        lines.append(
            f"{ticket['request_id']} {vendor_name(ticket)}: tier {vendor_tier(ticket, config)}, "
            f"owner {owner}, "
            f"next review {'-' if exit_case else next_review(ticket, config)}, renewal {renewal}, {state}"
        )
    return lines


def main(argv):
    parser = argparse.ArgumentParser(
        description="List every approved vendor that has not exited: tier, owner, next review and renewal.")
    parser.add_argument("--tickets-dir", default=TICKETS_DIR, help="folder the ticket files live in")
    args = parser.parse_args(argv)
    config = load_config()
    lines = register_lines(args.tickets_dir, config)
    print(f"{config['company_name']} vendor register: {len(lines)} approved vendor(s)")
    for line in lines:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
