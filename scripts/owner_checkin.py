import argparse
import sys
from datetime import datetime

from scripts.offboard_criteria import ASK_QUESTION, business_owner_name
from scripts.offboard_packet import (
    OFFBOARDS_DIR, ask_checkin, commit_change, has_offset, note_reply, record_checkin,
)
from scripts.status import RUNS_DIR

EXAMPLE = ('example: python3 -m scripts.owner_checkin --ticket VO-0001 --decision disuse '
           '--by "Priya Raman [SYNTHESIZED]" --quote "Genuine disuse."')


def main(argv):
    parser = argparse.ArgumentParser(description="Ask the business owner, or record their check-in. The script does not decide for them.")
    parser.add_argument("--ticket")
    parser.add_argument("--ask", action="store_true", help="ask the owner and start the waiting clock")
    parser.add_argument("--reply", help="an owner reply that is not yet a decision")
    parser.add_argument("--decision", choices=("disuse", "exempt"))
    parser.add_argument("--kind", help="seasonal, compliance, or archive, with --decision exempt")
    parser.add_argument("--by")
    parser.add_argument("--quote", default="")
    parser.add_argument("--at", default=datetime.now().astimezone().isoformat(timespec="seconds"))
    parser.add_argument("--tickets-dir", default=str(OFFBOARDS_DIR))
    parser.add_argument("--runs-dir", default=str(RUNS_DIR))
    args = parser.parse_args(argv)
    actions = sum([args.ask, bool(args.reply), bool(args.decision)])
    if not args.ticket or actions != 1:
        print(f"give --ticket and one of --ask, --reply, or --decision\n{EXAMPLE}", file=sys.stderr)
        return 2
    if not has_offset(args.at):
        print(f"--at needs a UTC offset: {args.at}\n{EXAMPLE}", file=sys.stderr)
        return 2
    if (args.reply or args.decision) and not args.by:
        print(f"--by is required\n{EXAMPLE}", file=sys.stderr)
        return 2

    def mutate(ticket):
        if args.ask:
            row = ask_checkin(ticket, args.at)
            owner = business_owner_name(ticket["vendor"])
            return [row], f"{args.ticket}: asked {owner}\n{ASK_QUESTION}"
        if args.reply:
            row = note_reply(ticket, args.reply, args.by, args.at)
            return [row], f"{args.ticket}: round {ticket['checkin']['rounds']}: no decision"
        rows, cancelled = record_checkin(ticket, args.by, args.decision, args.quote, args.at, args.kind)
        extra = f"; cancelled {', '.join(cancelled)}" if cancelled else ""
        grace = ticket["checkin"].get("grace_ends_at")
        detail = f"grace ends {grace}" if grace else f"exempt {ticket['checkin'].get('exemption_kind')}"
        return rows, f"{args.ticket}: check-in {args.decision}; {detail}{extra}"

    return commit_change(args.ticket, args.tickets_dir, args.runs_dir, mutate)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
