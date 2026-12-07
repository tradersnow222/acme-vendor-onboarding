import argparse
import sys
from datetime import date, datetime

from scripts.approval_notice import notify_requested
from scripts.approvals import CONFIG_ENV, cancel_changed_approvals, content_hash, load_config
from scripts.intake_check import check_intake
from scripts.route import route_request
from scripts.sensitive import SensitiveDataError
from scripts.status import RUNS_DIR, append_audit_row
from scripts.ticket import TICKETS_DIR, read_ticket, ticket_path
from scripts.write_back import write_ticket

EXAMPLE = "example: python3 -m scripts.request_approvals --ticket VR-0001 --at 2026-10-08T09:36:00-07:00"
EPILOG = """examples:
  python3 -m scripts.request_approvals --ticket VR-0001
      route the ticket and record that each approval request went out now
  python3 -m scripts.request_approvals --ticket VR-0001 --at 2026-10-08T09:36:00-07:00 --today 2026-10-08
      same, with a fixed send time and intake check date
  python3 -m scripts.request_approvals --ticket VR-0001 --reset-approvers
      refill waiting approvers from the config, clear their request times, and ask again"""


def usage_error(message):
    print(f"{message}\n{EXAMPLE}", file=sys.stderr)
    return 2


def describe(role, name):
    return f"{role} ({name.split(',')[0]})" if name else f"{role} (no approver named in config)"


def reset_approvers(ticket, names):
    reset = []
    for role, entry in ticket["approvers"].items():
        if entry["decision"] == "waiting":
            entry["name"] = names.get(role)
            entry.pop("requested_at", None)
            entry.pop("nudged_at", None)
            reset.append(role)
    return reset


def mark_unrequested(ticket, at, names):
    """Ask each waiting route role that has not been asked yet. Leave the others as they are."""
    requested = []
    approvers = ticket.setdefault("approvers", {})
    for role in ticket.get("route") or []:
        entry = approvers.setdefault(
            role, {"name": None, "decision": "waiting", "at": None, "conditions": []})
        if entry["decision"] == "waiting" and not entry.get("requested_at"):
            entry["requested_at"] = at
            entry["name"] = entry.get("name") or names.get(role)
            requested.append(role)
    return requested


def audit_requested(request_id, roles, at, runs_dir, actor):
    for role in roles:
        append_audit_row(request_id, {
            "step": "Approval requested",
            "actor_type": "script",
            "actor": actor,
            "timestamp_pt": at,
            "outcome": f"{role} asked",
            "est_cost": "~0",
            "data_label": "SYNTHESIZED",
        }, runs_dir)


def request_approvals(ticket, at, today, names, config=None):
    intake_passed = check_intake(ticket["intake"], today)["complete"]
    pack_passed = ticket["research"].get("status") == "done"
    result = route_request(ticket["intake"], None, intake_passed, pack_passed, config)
    if result["blocked"]:
        return result, []
    ver = ticket.get("verification") or {}
    if ver.get("status") in {"pending_objection", "approved_auto", "auto_rejected"} or ticket.get("auto_rejected"):
        result["verification_hold"] = ver.get("status") or "auto_rejected"
        result["route"] = list(ticket.get("route") or [])
        return result, []
    if ticket.get("scope") is not None:
        from scripts.tier import assign_tier, higher_tier, merged_tiering, route_for_tier
        rule = (config or {}).get("data_sensitivity") or {}
        field = rule.get("intake_field", "touches_customer_data")
        try:
            intake_yes = ticket["intake"][field]["value"] is True
        except (KeyError, TypeError):
            intake_yes = False
        vendor = (ticket["intake"].get("vendor_legal_name") or {}).get("value") or ""
        tier = assign_tier(ticket["scope"], config, vendor_name=vendor, intake_customer_data=intake_yes)
        result["tier"] = tier
        if ver.get("status") in {"human", "stopped"} and ticket.get("route"):
            result["route"] = list(ticket["route"])
        else:
            name = tier["tier"]
            if ver.get("tier"):
                name = higher_tier(name, ver["tier"])
            if name == tier["tier"]:
                result["route"] = list(tier["route"])
            else:
                result["route"] = route_for_tier(
                    merged_tiering(config), name, tier.get("triggers"), tier.get("sanctions"))
        for role in list(ticket["approvers"]):
            if role not in result["route"] and ticket["approvers"][role]["decision"] == "waiting":
                ticket["approvers"].pop(role)
    ticket["route"] = result["route"]
    return result, mark_unrequested(ticket, at, names)


def main(argv):
    parser = argparse.ArgumentParser(
        description="Route a ticket to its approvers and record when each approval request went out.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--ticket", help="request id of the ticket, e.g. VR-0001")
    parser.add_argument("--tickets-dir", default=TICKETS_DIR, help="folder the ticket files live in")
    parser.add_argument("--runs-dir", default=RUNS_DIR, help="folder the audit logs live in")
    parser.add_argument("--at", default=datetime.now().astimezone().isoformat(timespec="seconds"),
                        help="when the requests went out, ISO 8601 with a UTC offset (default: now)")
    parser.add_argument("--today", type=date.fromisoformat,
                        help="date for the intake check, YYYY-MM-DD (default: the date part of --at)")
    parser.add_argument("--reset-approvers", action="store_true",
                        help="refill waiting approvers from the config and clear their request times first")
    parser.add_argument("--config", default=None,
                        help=f"company config JSON (default: ${CONFIG_ENV} or config/company.json)")
    args = parser.parse_args(argv)

    if not args.ticket:
        return usage_error("--ticket is required")
    if not ticket_path(args.ticket, args.tickets_dir).is_file():
        return usage_error(f"no ticket {args.ticket} in {args.tickets_dir}")
    try:
        at_time = datetime.fromisoformat(args.at)
    except ValueError:
        at_time = None
    if at_time is None or at_time.tzinfo is None:
        return usage_error(f"--at needs ISO 8601 with a UTC offset: {args.at!r}")

    ticket = read_ticket(args.ticket, args.tickets_dir)
    config = load_config(args.config)
    names = config.get("approvers", {})
    reset = reset_approvers(ticket, names) if args.reset_approvers else []
    cancelled = cancel_changed_approvals(ticket["approvers"], content_hash(ticket))
    result, requested = request_approvals(ticket, args.at, args.today or at_time.date(), names, config)
    if result["blocked"]:
        print(f"{args.ticket}: blocked: {'; '.join(result['blocked_reasons'])}")
        return 1
    if result.get("verification_hold"):
        print(f"{args.ticket}: {result['verification_hold']}; not requesting approvals")
        return 0
    if not requested:
        times = ", ".join(f"{role} {ticket['approvers'][role].get('requested_at') or '-'}" for role in result["route"])
        print(f"{args.ticket}: approvals already requested: {times}")
        return 0

    try:
        write_ticket(ticket, args.ticket, args.tickets_dir)
        for role in reset:
            append_audit_row(args.ticket, {
                "step": "Approvers reset",
                "actor_type": "script",
                "actor": "scripts.request_approvals",
                "timestamp_pt": args.at,
                "outcome": f"{role} refilled from config",
                "est_cost": "~0",
                "data_label": "SYNTHESIZED",
            }, args.runs_dir)
        for role, old in cancelled:
            conditions = f"; conditions: {'; '.join(old['conditions'])}" if old["conditions"] else ""
            append_audit_row(args.ticket, {
                "step": "Approval cancelled",
                "actor_type": "script",
                "actor": "scripts.request_approvals",
                "timestamp_pt": args.at,
                "outcome": f"{role} {old['name']} {old['decision']} at {old['at']}{conditions}; "
                           "reason: intake or pack changed after approval",
                "est_cost": "~0",
                "data_label": "SYNTHESIZED",
            }, args.runs_dir)
        if result.get("tier"):
            from scripts.tier import outcome_text
            append_audit_row(args.ticket, {
                "step": "Tier",
                "actor_type": "script",
                "actor": "scripts.request_approvals",
                "timestamp_pt": args.at,
                "what_they_saw": "tiering policy and scope answers",
                "outcome": outcome_text(result["tier"]),
                "est_cost": "~0",
                "data_label": "SYNTHESIZED",
            }, args.runs_dir)
        audit_requested(args.ticket, requested, args.at, args.runs_dir, "scripts.request_approvals")
    except SensitiveDataError as error:
        print(error)
        return 1
    try:
        notify_requested(ticket, requested, config)
    except Exception as error:
        print(f"approval notice: failed for {args.ticket}: {type(error).__name__}", file=sys.stderr)
    asked = ", ".join(describe(role, ticket["approvers"][role]["name"]) for role in requested)
    print(f"{args.ticket}: approval requested from {asked} at {args.at}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
