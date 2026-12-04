import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from scripts.samples import load_sample
from scripts.sensitive import SensitiveDataError, checked_text

TICKETS_DIR = Path(__file__).resolve().parent.parent / "tickets"
EXAMPLE = "example: python3 -m scripts.ticket --close VR-0001"
EPILOG = """examples:
  python3 -m scripts.ticket zendesk
      create the ticket for the Zendesk sample and print it
  python3 -m scripts.ticket --close VR-0001 --at 2026-10-09T11:25:00-07:00
      record the final decision once every approver has decided
  python3 -m scripts.ticket --withdraw VR-0001 --by "Alice Chan" --reason "no longer needed"
      requester withdraws their request"""


def ticket_path(request_id, tickets_dir=TICKETS_DIR):
    return Path(tickets_dir) / f"{request_id}.json"


def read_ticket(request_id, tickets_dir=TICKETS_DIR):
    return json.loads(ticket_path(request_id, tickets_dir).read_text())


APPROVED_DECISIONS = {"approved", "approved_with_conditions"}


def business_owner(ticket):
    field = (ticket.get("intake") or {}).get("business_owner")
    value = field.get("value") if isinstance(field, dict) else None
    if not isinstance(value, str) or not value.strip():
        raise ValueError("no business owner on this ticket; record one first")
    return value


def recorded_times(ticket):
    found = []

    def add(value):
        if isinstance(value, str) and value:
            found.append(value)

    add(ticket.get("closed_at"))
    for approver in (ticket.get("approvers") or {}).values():
        if isinstance(approver, dict):
            add(approver.get("at"))
    for item in ticket.get("access") or []:
        add(item.get("granted_at"))
    for item in ticket.get("evidence") or []:
        add(item.get("at"))
    contract = ticket.get("contract")
    if isinstance(contract, dict):
        add(contract.get("at"))
    for review in ticket.get("reviews") or []:
        add(review.get("opened_at"))
        add(review.get("decided_at"))
    exit_case = ticket.get("exit")
    if isinstance(exit_case, dict):
        add(exit_case.get("opened_at"))
        add(exit_case.get("closed_at"))
        signed = exit_case.get("signed_off")
        if isinstance(signed, dict):
            add(signed.get("at"))
        for item in exit_case.get("items") or []:
            add(item.get("at"))
    return found


def require_later_time(ticket, at):
    moment = datetime.fromisoformat(at)
    latest = latest_text = None
    for text in recorded_times(ticket):
        try:
            current = datetime.fromisoformat(text)
        except ValueError:
            continue
        if latest is None or current > latest:
            latest, latest_text = current, text
    if latest is not None and moment < latest:
        raise ValueError(f"time {at} is before the last recorded time {latest_text}")


def vendor_name(ticket):
    field = (ticket.get("intake") or {}).get("vendor_legal_name") or {}
    return (field.get("value") or "").strip() if isinstance(field, dict) else ""


def is_open_or_approved(ticket):
    if not ticket.get("closed_at"):
        return True
    return ticket.get("final_decision") in APPROVED_DECISIONS


def duplicate_ticket_ids(fields, tickets_dir, request_id):
    name = vendor_name({"intake": fields}).casefold()
    if not name or not Path(tickets_dir).is_dir():
        return []
    found = []
    for path in sorted(Path(tickets_dir).glob("*.json")):
        if path.stem == request_id:
            continue
        other = json.loads(path.read_text())
        if is_open_or_approved(other) and vendor_name(other).casefold() == name:
            found.append(other.get("request_id") or path.stem)
    return found


def create_ticket(request_id, fields, tickets_dir=TICKETS_DIR):
    path = ticket_path(request_id, tickets_dir)
    if path.exists():
        return read_ticket(request_id, tickets_dir)
    ticket = {
        "request_id": request_id,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "intake": fields,
        "research": {"status": None, "pack_check": None},
        "route": [],
        "approvers": {
            "manager": {"name": None, "decision": "waiting", "at": None, "conditions": []},
        },
        "counts": {
            "exceptions": {"missing_intake_fields": 0, "not_found_pack_rows": 0, "rejections": 0},
            "hedged_answers": 0,
            "nudges": 0,
        },
    }
    dupes = duplicate_ticket_ids(fields, tickets_dir, request_id)
    if dupes:
        ticket["duplicate_of"] = dupes
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(checked_text(json.dumps(ticket, indent=2) + "\n"))
    return ticket


def usage_error(message):
    print(f"{message}\n{EXAMPLE}", file=sys.stderr)
    return 2


def close_ticket(request_id, tickets_dir, runs_dir, at):
    from scripts.approvals import overall_decision
    from scripts.status import RUNS_DIR
    from scripts.write_back import commit_ticket_and_audit, ticket_lock

    lock = ticket_lock(request_id, tickets_dir)
    try:
        ticket = read_ticket(request_id, tickets_dir)
        if ticket.get("closed_at"):
            print(f"{request_id}: already closed {ticket['final_decision']} at {ticket['closed_at']}")
            return 0
        approvers = ticket["approvers"]
        decision = overall_decision(approvers)
        if decision == "waiting":
            waiting = [role for role, approver in approvers.items() if approver["decision"] == "waiting"]
            print(f"{request_id}: cannot close, still waiting on {', '.join(waiting)}")
            return 1
        try:
            require_later_time(ticket, at)
            conditions = [c for approver in approvers.values() for c in approver["conditions"]]
            ticket.update(closed_at=at, final_decision=decision)
            outcome = decision + (f"; conditions: {'; '.join(conditions)}" if conditions else "")
            commit_ticket_and_audit(request_id, ticket, [{
                "step": "Close-out", "actor_type": "script", "actor": "scripts.ticket", "timestamp_pt": at,
                "outcome": outcome, "est_cost": "~0", "data_label": "SYNTHESIZED",
            }], tickets_dir, runs_dir or RUNS_DIR)
        except ValueError as error:
            print(f"{request_id}: not recorded: {error}")
            return 1
    finally:
        lock.close()
    print(f"{request_id}: closed {decision} at {at}")
    if conditions:
        print(f"conditions: {'; '.join(conditions)}")
    return 0


def withdraw_ticket(request_id, tickets_dir, runs_dir, by, reason, at):
    from scripts.status import RUNS_DIR
    from scripts.write_back import commit_ticket_and_audit, ticket_lock

    lock = ticket_lock(request_id, tickets_dir)
    try:
        ticket = read_ticket(request_id, tickets_dir)
        if ticket.get("closed_at"):
            print(f"{request_id}: already closed {ticket['final_decision']} at {ticket['closed_at']}")
            return 1
        try:
            require_later_time(ticket, at)
            ticket.update(closed_at=at, final_decision="withdrawn", withdrawn_by=by, withdrawn_reason=reason)
            commit_ticket_and_audit(request_id, ticket, [{
                "step": "Withdraw", "actor_type": "person", "actor": by, "timestamp_pt": at,
                "outcome": f"withdrawn: {reason}", "est_cost": "~0", "data_label": "SYNTHESIZED",
            }], tickets_dir, runs_dir or RUNS_DIR)
        except ValueError as error:
            print(f"{request_id}: not recorded: {error}")
            return 1
    finally:
        lock.close()
    print(f"{request_id}: withdrawn by {by} at {at}")
    print(f"reason: {reason}")
    return 0


def main():
    parser = argparse.ArgumentParser(
        description="Create the ticket file for a sample request, or close out a decided request.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("sample", nargs="?", help="sample short name or request id, e.g. zendesk or VR-0001")
    parser.add_argument("--close", metavar="REQUEST_ID", help="record the final decision on this ticket, e.g. VR-0001")
    parser.add_argument("--withdraw", metavar="REQUEST_ID", help="requester withdraws this ticket, e.g. VR-0001")
    parser.add_argument("--by", help="name of the person withdrawing (requester)")
    parser.add_argument("--reason", help="reason for withdrawal")
    parser.add_argument("--dir", default=TICKETS_DIR, help="folder the tickets live in")
    parser.add_argument("--runs-dir", help="folder the audit logs live in (default: runs/)")
    parser.add_argument("--at", default=datetime.now().astimezone().isoformat(timespec="seconds"),
                        help="close-out time, ISO 8601 with a UTC offset (default: now)")
    args = parser.parse_args()
    action_count = sum([bool(args.sample), bool(args.close), bool(args.withdraw)])
    if action_count != 1:
        return usage_error("give exactly one of: sample, --close REQUEST_ID, or --withdraw REQUEST_ID")

    if args.sample:
        sample = load_sample(args.sample)
        request_id = sample["request_id"]
        existed = ticket_path(request_id, args.dir).is_file()
        try:
            ticket = create_ticket(request_id, sample["expected"]["intake"]["fields"], args.dir)
        except SensitiveDataError as error:
            print(error)
            return 1
        dupes = ticket.get("duplicate_of") or []
        if dupes and not existed:
            from scripts.status import RUNS_DIR, append_audit_row

            vendor = vendor_name(ticket)
            noun = "ticket" if len(dupes) == 1 else "tickets"
            print(f"warning: {vendor} already has open or approved {noun} {', '.join(dupes)}", file=sys.stderr)
            append_audit_row(request_id, {
                "step": "Duplicate vendor", "actor_type": "script", "actor": "scripts.ticket",
                "timestamp_pt": ticket["created_at"], "outcome": "duplicate of " + ", ".join(dupes),
                "est_cost": "~0", "data_label": "SYNTHESIZED",
            }, args.runs_dir or RUNS_DIR)
        print(json.dumps(ticket, indent=2))
        return 0

    try:
        has_offset = datetime.fromisoformat(args.at).tzinfo is not None
    except ValueError:
        has_offset = False
    if not has_offset:
        return usage_error(f"--at needs an ISO 8601 time with a UTC offset: {args.at!r}")

    if args.close:
        if not ticket_path(args.close, args.dir).is_file():
            return usage_error(f"no ticket {args.close} in {args.dir}")
        try:
            return close_ticket(args.close, args.dir, args.runs_dir, args.at)
        except SensitiveDataError as error:
            print(error)
            return 1

    if args.withdraw:
        if not args.by:
            return usage_error("--withdraw requires --by <name>")
        if not args.reason:
            return usage_error("--withdraw requires --reason <text>")
        if not ticket_path(args.withdraw, args.dir).is_file():
            return usage_error(f"no ticket {args.withdraw} in {args.dir}")
        try:
            return withdraw_ticket(args.withdraw, args.dir, args.runs_dir, args.by, args.reason, args.at)
        except SensitiveDataError as error:
            print(error)
            return 1


if __name__ == "__main__":
    sys.exit(main())
