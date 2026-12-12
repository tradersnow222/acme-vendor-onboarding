import argparse
import sys
from datetime import datetime
from pathlib import Path

from scripts.approvals import is_stale
from scripts.offboard_criteria import load_offboard_config
from scripts.offboard_packet import OFFBOARDS_DIR, has_offset, label_for
from scripts.sensitive import SensitiveDataError
from scripts.status import RUNS_DIR, audit_row
from scripts.ticket import read_ticket
from scripts.write_back import commit_ticket_and_audit, ticket_lock

EXAMPLE = "example: python3 -m scripts.offboard_stale --now 2026-12-02T05:00:00-08:00 --record"


def due(ticket, now, hours):
    config = {"stale_after_hours": hours}
    found = []
    checkin = ticket["checkin"]
    if not ticket.get("closed_at") and not checkin.get("decision") and checkin.get("requested_at"):
        waiting = {"decision": "waiting"}
        if is_stale(waiting, checkin["requested_at"], now, config):
            nudged = checkin.get("nudged_at")
            if not (nudged and not is_stale(waiting, nudged, now, config)):
                found.append(("check-in", checkin, checkin["requested_at"]))
    for role, entry in ticket.get("approvers", {}).items():
        if not entry.get("requested_at") or not is_stale(entry, entry["requested_at"], now, config):
            continue
        nudged = entry.get("nudged_at")
        if nudged and not is_stale(entry, nudged, now, config):
            continue
        found.append((role, entry, entry["requested_at"]))
    return found


def main(argv):
    parser = argparse.ArgumentParser(
        description="List owner check-ins and approvals that are due a nudge. Silence is not a yes.")
    parser.add_argument("--tickets-dir", default=str(OFFBOARDS_DIR))
    parser.add_argument("--runs-dir", default=str(RUNS_DIR))
    parser.add_argument("--now", default=datetime.now().astimezone().isoformat(timespec="seconds"))
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args(argv)
    if not has_offset(args.now):
        print(f"--now needs a UTC offset: {args.now}\n{EXAMPLE}", file=sys.stderr)
        return 2
    hours = load_offboard_config()["thresholds"]["stale_after_hours"]
    now = datetime.fromisoformat(args.now)
    root = Path(args.tickets_dir)
    if not root.is_dir():
        return 0
    for path in sorted(root.glob("*.json")):
        ticket = read_ticket(path.stem, args.tickets_dir)
        if ticket.get("kind") != "spend_offboard":
            continue
        for label, entry, since in due(ticket, args.now, hours):
            waited = round((now - datetime.fromisoformat(since)).total_seconds() / 3600, 1)
            print(f"{path.stem}: {label} has waited {waited} hours since {since}; nudge due; silence is not a yes")
            if not args.record:
                continue
            entry["nudged_at"] = args.now
            ticket["counts"]["nudges"] = int(ticket["counts"].get("nudges") or 0) + 1
            row = audit_row(
                "Offboard nudge", "script", "scripts.offboard_stale", args.now,
                f"nudge due for {label}; silence is not a yes", since, label, label_for(),
            )
            lock = ticket_lock(path.stem, args.tickets_dir)
            try:
                commit_ticket_and_audit(path.stem, ticket, [row], args.tickets_dir, args.runs_dir)
            except (ValueError, SensitiveDataError) as error:
                print(f"{path.stem}: not recorded: {error}")
                return 1
            finally:
                lock.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
