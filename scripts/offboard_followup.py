import argparse
import sys

from scripts.offboard_criteria import load_offboard_config
from scripts.offboard_packet import OFFBOARDS_DIR, followup_state, load_offboard_ticket

EXAMPLE = "example: python3 -m scripts.offboard_followup --ticket VO-0001"


def main(argv):
    parser = argparse.ArgumentParser(description="Print the next owner check-in question, or an exception when the rounds are used up.")
    parser.add_argument("--ticket")
    parser.add_argument("--tickets-dir", default=str(OFFBOARDS_DIR))
    args = parser.parse_args(argv)
    if not args.ticket:
        print(f"--ticket is required\n{EXAMPLE}", file=sys.stderr)
        return 2
    try:
        ticket = load_offboard_ticket(args.ticket, args.tickets_dir)
    except ValueError as error:
        print(f"{error}\n{EXAMPLE}", file=sys.stderr)
        return 2
    state = followup_state(ticket)
    if state["exception"]:
        rounds = load_offboard_config()["thresholds"]["max_followup_rounds"]
        print(f"{args.ticket}: exception: check-in still unanswered after {rounds} rounds")
        return 0
    if state["questions"]:
        print(f"{args.ticket}: follow-up: {state['questions'][0]}")
        return 0
    print(f"{args.ticket}: follow-up questions: none")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
