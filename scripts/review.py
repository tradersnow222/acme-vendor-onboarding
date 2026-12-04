import argparse
import calendar
import sys
from datetime import date, datetime, timedelta

from scripts.approvals import load_config, require_named_person
from scripts.offboard import REASONS, open_exit, vendor_tier
from scripts.record_approval import has_offset
from scripts.sensitive import SensitiveDataError
from scripts.status import RUNS_DIR, append_audit_row
from scripts.ticket import APPROVED_DECISIONS, TICKETS_DIR, read_ticket, ticket_path
from scripts.tier import same_person
from scripts.write_back import write_ticket

DECISIONS = ("continue", "continue_with_conditions", "exit")
EXAMPLE = 'example: python3 -m scripts.review --ticket VR-0001 --check --at 2027-01-04T09:00:00-08:00'
EPILOG = """examples:
  python3 -m scripts.review --ticket VR-0001 --check --subprocessor AWS --subprocessor Cloudflare
      open a review if one is due or a trigger fires (expired evidence, renewal window, sub-processor change)
  python3 -m scripts.review --ticket VR-0001 --check --incident "Vendor reported stolen OAuth tokens"
      open a review early because of an incident
  python3 -m scripts.review --ticket VR-0001 --decide continue_with_conditions --by "Priya Raman [SYNTHESIZED]" \\
      --quote "Keep it. Get the new SOC 2 report by Jan 15." --condition "New SOC 2 report by 2027-01-15"
  python3 -m scripts.review --ticket VR-0001 --decide exit --reason adverse --by "Priya Raman [SYNTHESIZED]" \\
      --quote "We exit Zendesk." --note "Vendor reported stolen OAuth tokens\""""


def add_months(day, months):
    month = day.month - 1 + months
    year = day.year + month // 12
    month = month % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def next_review(ticket, config):
    decided = [r["decided_at"] for r in ticket.get("reviews") or [] if r["decision"] in DECISIONS[:2]]
    last = datetime.fromisoformat(decided[-1] if decided else ticket["closed_at"]).date()
    months = (config.get("lifecycle") or {}).get("review_months", {}).get(vendor_tier(ticket, config), 12)
    return add_months(last, months)


def notice_by(ticket):
    contract = ticket.get("contract")
    if not contract:
        return None
    return date.fromisoformat(contract["term_end"]) - timedelta(days=contract["notice_days"])


def active_vendor(ticket):
    if not ticket.get("closed_at") or ticket.get("final_decision") not in APPROVED_DECISIONS:
        raise ValueError("only an approved, closed ticket is reviewed")
    if ticket.get("exit"):
        raise ValueError(f"vendor is exiting since {ticket['exit']['opened_at']}")


def open_review(ticket):
    reviews = ticket.get("reviews") or []
    return reviews[-1] if reviews and not reviews[-1]["decision"] else None


def triggers(ticket, today, config, subprocessors=(), incident=""):
    reasons = []
    due = next_review(ticket, config)
    if today >= due:
        reasons.append(f"scheduled review due {due}")
    for e in ticket.get("evidence") or []:
        if date.fromisoformat(e["expires"]) <= today:
            reasons.append(f"evidence expired: {e['item']} on {e['expires']}")
    notice = notice_by(ticket)
    lead = timedelta(days=(config.get("lifecycle") or {}).get("renewal_lead_days", 30))
    if notice and today >= notice - lead:
        reasons.append(f"renewal notice window: notice due {notice}, term ends {ticket['contract']['term_end']}")
    if subprocessors:
        saved, seen = set(ticket.get("subprocessors") or []), set(subprocessors)
        changes = [f"{word} {', '.join(sorted(names))}"
                   for word, names in (("added", seen - saved), ("removed", saved - seen)) if names]
        if changes:
            reasons.append(f"sub-processor list changed: {'; '.join(changes)}")
    if incident:
        reasons.append(f"incident: {incident}")
    return reasons


def check(ticket, at, config, subprocessors=(), incident=""):
    active_vendor(ticket)
    if open_review(ticket):
        raise ValueError(f"review already open since {open_review(ticket)['opened_at']}")
    reasons = triggers(ticket, datetime.fromisoformat(at).date(), config, subprocessors, incident)
    if reasons:
        ticket.setdefault("reviews", []).append({
            "opened_at": at, "reasons": reasons, "subprocessors": sorted(set(subprocessors)) or None,
            "decision": None, "by": None, "quote": None, "conditions": [], "decided_at": None,
        })
    return reasons


def decide(ticket, decision, by, quote, conditions, reason, note, at, config):
    active_vendor(ticket)
    require_named_person(by)
    review = open_review(ticket)
    if not review:
        raise ValueError("no open review; run --check first")
    owner = ticket["intake"]["business_owner"]["value"]
    if not same_person(by, owner):
        raise ValueError(f"only the business owner ({owner}) records the review decision")
    if decision not in DECISIONS:
        raise ValueError(f"decision must be one of {', '.join(DECISIONS)}: {decision!r}")
    if not quote.strip():
        raise ValueError("the owner's exact words are required")
    if (decision == "continue_with_conditions") != bool(conditions):
        raise ValueError("conditions go with continue_with_conditions, and only with it")
    if decision == "exit" and reason not in REASONS:
        raise ValueError("exit needs --reason normal or --reason adverse")
    rows = []
    if decision == "exit":
        rows.append(open_exit(ticket, reason, by, at, note, config))
    elif review["subprocessors"]:
        ticket["subprocessors"] = review["subprocessors"]
    review.update(decision=decision, by=by, quote=quote, conditions=list(conditions), decided_at=at)
    outcome = f'{decision}: "{quote}"' + (f"; conditions: {'; '.join(conditions)}" if conditions else "")
    return [("Review decision", "person", by, outcome)] + rows


def usage_error(message):
    print(f"{message}\n{EXAMPLE}", file=sys.stderr)
    return 2


def main(argv):
    parser = argparse.ArgumentParser(
        description="Check whether an approved vendor is due a review, and record the owner's decision.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--ticket", help="request id, e.g. VR-0001")
    parser.add_argument("--check", action="store_true", help="open a review if one is due or a trigger fires")
    parser.add_argument("--subprocessor", action="append", default=[],
                        help="a name on today's public sub-processor list; repeat for each")
    parser.add_argument("--incident", default="", help="an incident notice that starts a review early")
    parser.add_argument("--decide", choices=DECISIONS, help="the business owner's decision on the open review")
    parser.add_argument("--by", help="the business owner's name")
    parser.add_argument("--quote", default="", help="the owner's exact words")
    parser.add_argument("--condition", action="append", default=[], help="a condition; repeat for each")
    parser.add_argument("--reason", choices=REASONS, help="with --decide exit: normal or adverse")
    parser.add_argument("--note", default="", help="with --decide exit: what happened")
    parser.add_argument("--at", default=datetime.now().astimezone().isoformat(timespec="seconds"),
                        help="ISO 8601 time with a UTC offset (default: now)")
    parser.add_argument("--tickets-dir", default=TICKETS_DIR, help="folder the ticket files live in")
    parser.add_argument("--runs-dir", default=RUNS_DIR, help="folder the audit logs live in")
    args = parser.parse_args(argv)

    if not args.ticket or args.check == bool(args.decide):
        return usage_error("give --ticket and exactly one of --check or --decide")
    if not ticket_path(args.ticket, args.tickets_dir).is_file():
        return usage_error(f"no ticket {args.ticket} in {args.tickets_dir}")
    if not has_offset(args.at):
        return usage_error(f"--at needs a UTC offset: {args.at}")
    if args.decide and not args.by:
        return usage_error("--decide needs --by")

    config = load_config()
    ticket = read_ticket(args.ticket, args.tickets_dir)
    try:
        if args.check:
            reasons = check(ticket, args.at, config, args.subprocessor, args.incident)
            if not reasons:
                print(f"{args.ticket}: no review due; next review {next_review(ticket, config)}")
                return 0
            rows = [("Review opened", "script", "scripts.review", "; ".join(reasons))]
        else:
            rows = decide(ticket, args.decide, args.by, args.quote, args.condition, args.reason, args.note,
                          args.at, config)
        write_ticket(ticket, args.ticket, args.tickets_dir)
        for step, actor_type, actor, outcome in rows:
            append_audit_row(args.ticket, {
                "step": step, "actor_type": actor_type, "actor": actor, "timestamp_pt": args.at,
                "outcome": outcome, "est_cost": "~0", "data_label": "SYNTHESIZED",
            }, args.runs_dir)
    except (ValueError, SensitiveDataError) as error:
        print(f"{args.ticket}: not recorded: {error}")
        return 1
    if args.check:
        print(f"{args.ticket}: review opened")
        for reason in reasons:
            print(f"- {reason}")
    elif args.decide == "exit":
        case = ticket["exit"]
        print(f"{args.ticket}: review decision exit by {args.by}; exit case opened "
              f"({case['reason']}, {len(case['items'])} checklist items)")
    else:
        print(f"{args.ticket}: review decision {args.decide} by {args.by}; "
              f"next review {next_review(ticket, config)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
