import argparse
import hashlib
import json
import sys
from datetime import datetime

from scripts.approvals import audit_data_label, exact_words, load_config, require_named_person
from scripts.record_approval import has_offset
from scripts.tier import same_person
from scripts.sensitive import SensitiveDataError
from scripts.status import RUNS_DIR, audit_row
from scripts.ticket import (
    APPROVED_DECISIONS, TICKETS_DIR, business_owner, read_ticket, require_later_time, ticket_path,
)
from scripts.write_back import commit_ticket_and_audit, ticket_lock

REASONS = ("normal", "adverse")
EXAMPLE = ('example: python3 -m scripts.offboard --ticket VR-0001 --open --reason normal '
           '--by "Priya Raman [SYNTHESIZED]"')
EPILOG = """examples:
  python3 -m scripts.offboard --ticket VR-0001
      print the exit checklist
  python3 -m scripts.offboard --ticket VR-0001 --open --reason adverse --by "Priya Raman [SYNTHESIZED]" \\
      --quote "We exit Zendesk." --note "Vendor reported stolen OAuth tokens"
  python3 -m scripts.offboard --ticket VR-0001 --done 1 --proof "Okta admin log: app removed" \\
      --by "Lena Hoffmann [SYNTHESIZED]"
  python3 -m scripts.offboard --ticket VR-0001 --sign --by "Lena Hoffmann [SYNTHESIZED]" --quote "All revoked."
  python3 -m scripts.offboard --ticket VR-0001 --close"""


def vendor_tier(ticket, config):
    tier = ticket.get("tier")
    if isinstance(tier, dict) and tier.get("tier"):
        return tier["tier"]
    return (config.get("lifecycle") or {}).get("default_tier", "medium")


def build_items(ticket, reason, tier, config):
    lifecycle = config.get("lifecycle") or {}
    tasks = [f"Revoke {a['kind']} {a['name']}" for a in ticket.get("access") or []]
    tasks = tasks or ["Confirm no access was granted"]
    tasks.append("Return or delete the vendor's copy of our data")
    contract = ticket.get("contract")
    tasks.append("Log contract notice" + (
        f" (term ends {contract['term_end']}, notice {contract['notice_days']} days)" if contract else ""))
    tasks += (lifecycle.get("offboarding_by_tier") or {}).get(tier, [])
    if reason == "adverse":
        tasks += lifecycle.get("offboarding_adverse") or []
    return [{"task": task, "proof": None, "by": None, "at": None} for task in tasks]


def open_exit(ticket, reason, by, at, note="", config=None, quote=""):
    require_named_person(by)
    if reason not in REASONS:
        raise ValueError(f"reason must be normal or adverse: {reason!r}")
    if not ticket.get("closed_at") or ticket.get("final_decision") not in APPROVED_DECISIONS:
        raise ValueError("only an approved, closed ticket can exit")
    owner = business_owner(ticket)
    if not same_person(by, owner):
        raise ValueError(f"only the business owner ({owner}) can open an exit")
    if ticket.get("exit"):
        raise ValueError(f"exit case already opened at {ticket['exit']['opened_at']}")
    words = exact_words(quote, "the owner's exact words are required")
    require_later_time(ticket, at)
    config = config or load_config()
    tier = vendor_tier(ticket, config)
    ticket["exit"] = {
        "reason": reason, "note": note, "tier": tier, "opened_by": by, "opened_at": at,
        "opened_quote": words, "items": build_items(ticket, reason, tier, config),
        "signed_off": None, "closed_at": None,
    }
    outcome = f'{reason}: "{words}"' + (f"; {note}" if note else "")
    return audit_row("Exit opened", "person", by, at, outcome, note or reason, "business owner",
                     audit_data_label(config))


def open_case(ticket):
    case = ticket.get("exit")
    if not case:
        raise ValueError("no exit case; open one with --open")
    if case["closed_at"]:
        raise ValueError(f"exit case closed at {case['closed_at']}")
    return case


def missing(case):
    return [str(n) for n, item in enumerate(case["items"], start=1) if not item["proof"]]


def checklist_hash(case):
    return hashlib.sha256(json.dumps(case["items"], sort_keys=True).encode()).hexdigest()


def clear_sign_off(case):
    signed, case["signed_off"] = case["signed_off"], None
    return f"; sign-off by {signed['name']} cleared" if signed else ""


def add_revoke_item(ticket, access):
    case = ticket.get("exit")
    if not case:
        return None
    if case["closed_at"]:
        raise ValueError(f"exit case closed at {case['closed_at']}; no new access can be recorded")
    case["items"].append({"task": f"Revoke {access['kind']} {access['name']}", "proof": None, "by": None, "at": None})
    return f"item {len(case['items'])} added: {case['items'][-1]['task']}" + clear_sign_off(case)


def allowed_prover(name, ticket, config):
    require_named_person(name)
    if same_person(name, business_owner(ticket)):
        return
    for approver in (config.get("approvers") or {}).values():
        if same_person(name, approver):
            return
    raise ValueError(f"not a person who can record exit proof: {name}")


def signoff_approver(config):
    role = (config.get("lifecycle") or {}).get("exit_signoff_role") or "security"
    name = (config.get("approvers") or {}).get(role)
    if not name:
        raise ValueError(f"no approver configured for exit sign-off role {role}")
    return role, name


def mark_done(ticket, number, proof, by, at, config=None):
    require_named_person(by)
    case = open_case(ticket)
    if not 1 <= number <= len(case["items"]):
        raise ValueError(f"no item {number}; items are 1 to {len(case['items'])}")
    if not proof.strip():
        raise ValueError("proof is required")
    proof = exact_words(proof, "proof needs a real record, not a placeholder")
    config = config or load_config()
    allowed_prover(by, ticket, config)
    require_later_time(ticket, at)
    item = case["items"][number - 1]
    item.update(proof=proof, by=by, at=at)
    outcome = f"{number}. {item['task']}: {proof}" + clear_sign_off(case)
    return audit_row("Exit item", "person", by, at, outcome, item["task"], "business owner",
                     audit_data_label(config))


def sign_off(ticket, by, quote, at, config=None):
    require_named_person(by)
    case = open_case(ticket)
    words = exact_words(quote, "sign-off needs the signer's exact words")
    if missing(case):
        raise ValueError(f"cannot sign, no proof for item {', '.join(missing(case))}")
    config = config or load_config()
    role, approver = signoff_approver(config)
    if not same_person(by, approver):
        raise ValueError(f"exit sign-off must be the {role} approver ({approver})")
    provers = {item.get("by") for item in case["items"] if item.get("by")}
    if len(provers) == 1 and same_person(by, next(iter(provers))):
        raise ValueError("the person who recorded every proof cannot also sign")
    require_later_time(ticket, at)
    case["signed_off"] = {"name": by, "quote": words, "at": at, "checklist_hash": checklist_hash(case)}
    saw = f"checklist {len(case['items'])} items, hash {checklist_hash(case)[:8]}"
    return audit_row("Exit sign-off", "person", by, at, f'signed: "{words}"', saw, role,
                     audit_data_label(config))


def close_exit(ticket, at, config=None):
    case = open_case(ticket)
    gaps = [f"no proof for item {', '.join(missing(case))}"] if missing(case) else []
    if not case["signed_off"]:
        gaps.append("no named sign-off")
    elif case["signed_off"].get("checklist_hash") != checklist_hash(case):
        gaps.append(f"checklist changed after the sign-off by {case['signed_off']['name']}; sign again")
    if gaps:
        raise ValueError(f"cannot close exit: {'; '.join(gaps)}")
    require_later_time(ticket, at)
    case["closed_at"] = at
    config = config or load_config()
    outcome = f"closed; {len(case['items'])} items with proof; signed by {case['signed_off']['name']}"
    return audit_row("Exit closed", "script", "scripts.offboard", at, outcome, "checklist and sign-off", "script",
                     audit_data_label(config))


def format_exit(request_id, case):
    state = f"closed at {case['closed_at']}" if case["closed_at"] else "open"
    lines = [f"{request_id} exit ({case['reason']}, tier {case['tier']}): {state}"]
    for n, item in enumerate(case["items"], start=1):
        done = f' - proof: "{item["proof"]}" by {item["by"]}' if item["proof"] else ""
        lines.append(f"{n}. [{'x' if item['proof'] else ' '}] {item['task']}{done}")
    signed = case["signed_off"]
    lines.append(f"sign-off: {signed['name']} at {signed['at']}" if signed else "sign-off: none")
    return "\n".join(lines)


def usage_error(message):
    print(f"{message}\n{EXAMPLE}", file=sys.stderr)
    return 2


def main(argv):
    parser = argparse.ArgumentParser(
        description="Open, work, sign and close a vendor's exit case. It cannot close without proof on every "
                    "checklist item and a sign-off from the configured role.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--ticket", help="request id, e.g. VR-0001")
    parser.add_argument("--open", action="store_true", help="open the exit case and generate its checklist")
    parser.add_argument("--reason", choices=REASONS, help="why the vendor exits, with --open")
    parser.add_argument("--note", default="", help="what happened, with --open")
    parser.add_argument("--done", type=int, metavar="N", help="mark checklist item N done, with --proof")
    parser.add_argument("--proof", default="", help="where the proof is, e.g. an admin log or a deletion letter")
    parser.add_argument("--sign", action="store_true", help="sign off the finished checklist, with --quote")
    parser.add_argument("--quote", default="", help="the owner's or signer's exact words")
    parser.add_argument("--close", action="store_true", help="close the exit case")
    parser.add_argument("--by", help="the named person doing this")
    parser.add_argument("--at", default=datetime.now().astimezone().isoformat(timespec="seconds"),
                        help="ISO 8601 time with a UTC offset (default: now)")
    parser.add_argument("--tickets-dir", default=TICKETS_DIR, help="folder the ticket files live in")
    parser.add_argument("--runs-dir", default=RUNS_DIR, help="folder the audit logs live in")
    args = parser.parse_args(argv)

    actions = sum([args.open, args.done is not None, args.sign, args.close])
    if not args.ticket or actions > 1:
        return usage_error("give --ticket and at most one of --open, --done, --sign, --close")
    if not ticket_path(args.ticket, args.tickets_dir).is_file():
        return usage_error(f"no ticket {args.ticket} in {args.tickets_dir}")
    if not has_offset(args.at):
        return usage_error(f"--at needs a UTC offset: {args.at}")
    if (args.open or args.done is not None or args.sign) and not args.by:
        return usage_error("--by is required")
    if args.open and not args.reason:
        return usage_error("--open needs --reason normal or --reason adverse")

    if not actions:
        ticket = read_ticket(args.ticket, args.tickets_dir)
        if not ticket.get("exit"):
            print(f"{args.ticket}: no exit case")
            return 1
        print(format_exit(args.ticket, ticket["exit"]))
        return 0
    lock = ticket_lock(args.ticket, args.tickets_dir)
    try:
        ticket = read_ticket(args.ticket, args.tickets_dir)
        try:
            if args.open:
                row = open_exit(ticket, args.reason, args.by, args.at, args.note, quote=args.quote)
            elif args.done is not None:
                row = mark_done(ticket, args.done, args.proof, args.by, args.at)
            elif args.sign:
                row = sign_off(ticket, args.by, args.quote, args.at)
            else:
                row = close_exit(ticket, args.at)
            commit_ticket_and_audit(args.ticket, ticket, [row], args.tickets_dir, args.runs_dir)
        except (ValueError, SensitiveDataError) as error:
            print(f"{args.ticket}: not recorded: {error}")
            return 1
    finally:
        lock.close()
    print(format_exit(args.ticket, ticket["exit"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
