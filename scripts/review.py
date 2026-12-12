import argparse
import calendar
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from scripts.approvals import audit_data_label, load_config, require_named_person
from scripts.need_vendor import load_need, validate as validate_need
from scripts.offboard import REASONS, open_exit, vendor_tier
from scripts.record_approval import has_offset
from scripts.sensitive import SensitiveDataError
from scripts.status import RUNS_DIR, audit_row
from scripts.ticket import (
    APPROVED_DECISIONS, TICKETS_DIR, business_owner, read_ticket, require_later_time, ticket_path, vendor_name,
)
from scripts.tier import same_person
from scripts.write_back import commit_ticket_and_audit, ticket_lock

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
      --quote "We exit Zendesk." --note "Vendor reported stolen OAuth tokens"
  python3 -m scripts.review --ticket VR-0002 --decide continue --by "Marcus Bell [SYNTHESIZED]" \
      --quote "Design still uses it every day. Keep it." --need-check figma
      ask "do we even need this vendor?" again at renewal; a skip answer only allows exit"""
ASK_NEED = "ask: do we still need this vendor? answer with --need-check on --decide (scripts.need_vendor)"


def renewal_need(ticket, need, decision):
    """Check a need-a-vendor answer given at a review. A skip answer only allows exit."""
    if need is None:
        return None
    validate_need(need)
    if need["vendor"].casefold() not in vendor_name(ticket).casefold():
        raise ValueError(f"need check is for {need['vendor']}, not {vendor_name(ticket)}")
    if need["decision"] == "skip" and decision != "exit":
        raise ValueError("need check says skip: we do not need this vendor, so the only decision is exit")
    return {"decision": need["decision"], "approver": need["approver"], "rationale": need["rationale"],
            "decided_at": need["decided_at"]}


def add_months(day, months):
    month = day.month - 1 + months
    year = day.year + month // 12
    month = month % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def next_review(ticket, config):
    lifecycle = config.get("lifecycle") or {}
    months = lifecycle.get("review_months", {}).get(vendor_tier(ticket, config), 12)
    lead = timedelta(days=lifecycle.get("renewal_lead_days", 30))
    anchor = datetime.fromisoformat(ticket["closed_at"]).date()
    for review in ticket.get("reviews") or []:
        if review.get("decision") not in DECISIONS[:2] or not review.get("decided_at"):
            continue
        due = add_months(anchor, months)
        acted = datetime.fromisoformat(review["decided_at"]).date()
        anchor = acted if acted <= due + lead else due
    return add_months(anchor, months)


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


def latest_evidence(ticket):
    latest = {}
    for entry in ticket.get("evidence") or []:
        latest[entry.get("item")] = entry
    return list(latest.values())


def triggers(ticket, today, config, subprocessors=(), incident=""):
    reasons = []
    due = next_review(ticket, config)
    if today >= due:
        reasons.append(f"scheduled review due {due}")
    for entry in latest_evidence(ticket):
        if date.fromisoformat(entry["expires"]) <= today:
            reasons.append(f"evidence expired: {entry['item']} on {entry['expires']}")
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
        require_later_time(ticket, at)
        ticket.setdefault("reviews", []).append({
            "opened_at": at, "reasons": reasons, "subprocessors": sorted(set(subprocessors)) or None,
            "decision": None, "by": None, "quote": None, "conditions": [], "decided_at": None,
        })
    return reasons


def decide(ticket, decision, by, quote, conditions, reason, note, at, config, need=None):
    active_vendor(ticket)
    require_named_person(by)
    review = open_review(ticket)
    if not review:
        raise ValueError("no open review; run --check first")
    owner = business_owner(ticket)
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
    need_check = renewal_need(ticket, need, decision)
    require_later_time(ticket, at)
    label = audit_data_label(config)
    rows = []
    if decision == "exit":
        rows.append(open_exit(ticket, reason, by, at, note, config, quote))
    elif review["subprocessors"]:
        ticket["subprocessors"] = review["subprocessors"]
    review.update(decision=decision, by=by, quote=quote, conditions=list(conditions), decided_at=at)
    if need_check:
        review["need_check"] = need_check
    outcome = f'{decision}: "{quote}"' + (f"; conditions: {'; '.join(conditions)}" if conditions else "")
    if need_check:
        outcome += f"; need a vendor: {need_check['decision']} ({need_check['approver']})"
    saw = "; ".join(review["reasons"])
    return [audit_row("Review decision", "person", by, at, outcome, saw, "business owner", label)] + rows


def due_work(tickets_dir, at, config):
    today = datetime.fromisoformat(at).date()
    lines, warnings = [], []
    folder = Path(tickets_dir)
    if not folder.is_dir():
        return lines, warnings
    for path in sorted(folder.glob("*.json")):
        ticket = read_ticket(path.stem, tickets_dir)
        if ticket.get("final_decision") not in APPROVED_DECISIONS:
            continue
        exit_case = ticket.get("exit") or {}
        if exit_case.get("closed_at"):
            continue
        request_id = ticket.get("request_id") or path.stem
        try:
            business_owner(ticket)
        except ValueError:
            warnings.append(f"warning: {request_id} has no business owner; skipped")
            continue
        if exit_case:
            lines.append(f"{request_id} exit open since {exit_case.get('opened_at')} ({exit_case.get('reason')})")
            continue
        if not ticket.get("closed_at"):
            continue
        try:
            due = next_review(ticket, config)
        except (ValueError, KeyError, TypeError):
            continue
        if open_review(ticket) or today >= due:
            state = "review open" if open_review(ticket) else "review due"
            lines.append(f"{request_id} {state} {due}")
    return lines, warnings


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
    parser.add_argument("--due", action="store_true",
                        help="list due reviews and open exits; reads tickets and writes nothing")
    parser.add_argument("--subprocessor", action="append", default=[],
                        help="a name on today's public sub-processor list; repeat for each")
    parser.add_argument("--incident", default="", help="an incident notice that starts a review early")
    parser.add_argument("--decide", choices=DECISIONS, help="the business owner's decision on the open review")
    parser.add_argument("--by", help="the business owner's name")
    parser.add_argument("--quote", default="", help="the owner's exact words")
    parser.add_argument("--condition", action="append", default=[], help="a condition; repeat for each")
    parser.add_argument("--reason", choices=REASONS, help="with --decide exit: normal or adverse")
    parser.add_argument("--note", default="", help="with --decide exit: what happened")
    parser.add_argument("--need-check", help="with --decide: a need-a-vendor sample or JSON (scripts.need_vendor)")
    parser.add_argument("--at", default=datetime.now().astimezone().isoformat(timespec="seconds"),
                        help="ISO 8601 time with a UTC offset (default: now)")
    parser.add_argument("--tickets-dir", default=TICKETS_DIR, help="folder the ticket files live in")
    parser.add_argument("--runs-dir", default=RUNS_DIR, help="folder the audit logs live in")
    args = parser.parse_args(argv)

    if args.due:
        if not has_offset(args.at):
            return usage_error(f"--at needs a UTC offset: {args.at}")
        lines, warnings = due_work(args.tickets_dir, args.at, load_config())
        for warning in warnings:
            print(warning, file=sys.stderr)
        print(f"due reviews and open exits: {len(lines)}")
        for line in lines:
            print(line)
        return 0
    if not args.ticket or args.check == bool(args.decide):
        return usage_error("give --ticket and exactly one of --check or --decide")
    if not ticket_path(args.ticket, args.tickets_dir).is_file():
        return usage_error(f"no ticket {args.ticket} in {args.tickets_dir}")
    if not has_offset(args.at):
        return usage_error(f"--at needs a UTC offset: {args.at}")
    if args.decide and not args.by:
        return usage_error("--decide needs --by")

    config = load_config()
    lock = ticket_lock(args.ticket, args.tickets_dir)
    try:
        ticket = read_ticket(args.ticket, args.tickets_dir)
        try:
            if args.check:
                reasons = check(ticket, args.at, config, args.subprocessor, args.incident)
                if not reasons:
                    print(f"{args.ticket}: no review due; next review {next_review(ticket, config)}")
                    return 0
                rows = [audit_row(
                    "Review opened", "script", "scripts.review", args.at, "; ".join(reasons),
                    "schedule, evidence, contract and sub-processors", "script", audit_data_label(config),
                )]
            else:
                need = load_need(args.need_check) if args.need_check else None
                rows = decide(ticket, args.decide, args.by, args.quote, args.condition, args.reason, args.note,
                              args.at, config, need)
            commit_ticket_and_audit(args.ticket, ticket, rows, args.tickets_dir, args.runs_dir)
        except (ValueError, SensitiveDataError) as error:
            print(f"{args.ticket}: not recorded: {error}")
            return 1
    finally:
        lock.close()
    if args.check:
        print(f"{args.ticket}: review opened")
        for reason in reasons:
            print(f"- {reason}")
        print(ASK_NEED)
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
