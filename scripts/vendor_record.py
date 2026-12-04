import argparse
import re
import sys
from datetime import date, datetime

from scripts.approvals import audit_data_label, load_config, require_named_person
from scripts.offboard import add_revoke_item
from scripts.record_approval import has_offset
from scripts.sensitive import SensitiveDataError
from scripts.status import RUNS_DIR, audit_row
from scripts.ticket import (
    APPROVED_DECISIONS, TICKETS_DIR, business_owner, read_ticket, require_later_time, ticket_path,
)
from scripts.tier import same_person
from scripts.write_back import commit_ticket_and_audit, ticket_lock

ACCESS_KINDS = ("sso_app", "oauth_scope", "api_key", "integration")
KEY_LIKE = re.compile(r"[A-Za-z0-9_\-]{24,}")
EXAMPLE = ('example: python3 -m scripts.vendor_record --ticket VR-0001 --by "Priya Raman [SYNTHESIZED]" '
           '--access oauth_scope read')
EPILOG = """examples:
  python3 -m scripts.vendor_record --ticket VR-0001 --by "Priya Raman [SYNTHESIZED]" \\
      --access sso_app "Zendesk SAML app in Okta" --access oauth_scope read --access api_key "acme-support-sync token"
  python3 -m scripts.vendor_record --ticket VR-0001 --by "Priya Raman [SYNTHESIZED]" \\
      --evidence "SOC 2 Type II report" 2025-12-31 2026-12-31 --contract 2027-01-31 30"""


def parse_date(text):
    value = date.fromisoformat(text)
    if value.isoformat() != text:
        raise ValueError(f"not a YYYY-MM-DD date: {text!r}")
    return value


def add_records(ticket, by, at, access=(), evidence=(), contract=None, subprocessors=()):
    require_named_person(by)
    require_later_time(ticket, at)
    label = audit_data_label(load_config())
    if evidence or contract or subprocessors:
        owner = business_owner(ticket)
        if not same_person(by, owner):
            if not contract and not subprocessors:
                raise ValueError(f"only the business owner ({owner}) can record evidence")
            what = "contract term" if contract and not subprocessors else (
                "sub-processor list" if subprocessors and not contract else "contract term or sub-processor list")
            if evidence:
                raise ValueError(f"only the business owner ({owner}) can record evidence or replace the {what}")
            raise ValueError(f"only the business owner ({owner}) can replace the {what}")
    rows = []
    seen = {(item["kind"], item["name"]) for item in ticket.get("access") or []}
    if access:
        if not ticket.get("closed_at") or ticket.get("final_decision") not in APPROVED_DECISIONS:
            raise ValueError("access can only be recorded on an approved, closed ticket")
        for kind, name in access:
            if kind not in ACCESS_KINDS:
                raise ValueError(f"access kind must be one of {', '.join(ACCESS_KINDS)}: {kind!r}")
            if not name.strip():
                raise ValueError(f"{kind} needs a name")
            if kind == "api_key" and KEY_LIKE.search(name):
                raise ValueError("record the API key's name, never the key itself")
            if (kind, name) in seen:
                continue
            seen.add((kind, name))
            ticket.setdefault("access", []).append({"kind": kind, "name": name, "granted_at": at, "by": by})
            outcome = f"{kind}: {name}"
            rows.append(audit_row("Access granted", "person", by, at, outcome, f"{kind} {name}",
                                  "business owner", label))
            added = add_revoke_item(ticket, ticket["access"][-1])
            if added:
                rows.append(audit_row("Exit checklist", "person", by, at, added, added, "business owner", label))
    for item, dated, expires in evidence:
        if not item.strip():
            raise ValueError("evidence needs a name")
        if parse_date(expires) <= parse_date(dated):
            raise ValueError(f"{item} expires {expires}, not after its date {dated}")
        ticket.setdefault("evidence", []).append({"item": item, "dated": dated, "expires": expires, "by": by, "at": at})
        outcome = f"{item}: dated {dated}, expires {expires}"
        rows.append(audit_row("Evidence", "person", by, at, outcome, outcome, "business owner", label))
    if contract:
        term_end, notice_days = contract
        parse_date(term_end)
        if not notice_days.isdigit():
            raise ValueError(f"notice days must be a whole number: {notice_days!r}")
        ticket["contract"] = {"term_end": term_end, "notice_days": int(notice_days), "by": by, "at": at}
        outcome = f"term ends {term_end}, notice {notice_days} days"
        rows.append(audit_row("Contract", "person", by, at, outcome, outcome, "business owner", label))
    if subprocessors:
        ticket["subprocessors"] = sorted(set(subprocessors))
        outcome = ", ".join(ticket["subprocessors"])
        rows.append(audit_row("Sub-processors", "person", by, at, outcome, outcome, "business owner", label))
    return rows


def usage_error(message):
    print(f"{message}\n{EXAMPLE}", file=sys.stderr)
    return 2


def main(argv):
    parser = argparse.ArgumentParser(
        description="Record the access granted to a vendor, its security evidence dates, its contract term, "
                    "and its sub-processor list.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--ticket", help="request id, e.g. VR-0001")
    parser.add_argument("--by", help="the named person recording this")
    parser.add_argument("--access", nargs=2, action="append", default=[], metavar=("KIND", "NAME"),
                        help=f"access granted; KIND is one of {', '.join(ACCESS_KINDS)}; repeat for each")
    parser.add_argument("--evidence", nargs=3, action="append", default=[], metavar=("ITEM", "DATED", "EXPIRES"),
                        help="security evidence, its date and its expiry date (YYYY-MM-DD); repeat for each")
    parser.add_argument("--contract", nargs=2, metavar=("TERM_END", "NOTICE_DAYS"),
                        help="contract term end date (YYYY-MM-DD) and notice period in days")
    parser.add_argument("--subprocessor", action="append", default=[],
                        help="a name on the vendor's public sub-processor list; repeat for each (replaces the snapshot)")
    parser.add_argument("--at", default=datetime.now().astimezone().isoformat(timespec="seconds"),
                        help="when this was recorded, ISO 8601 with UTC offset")
    parser.add_argument("--tickets-dir", default=TICKETS_DIR, help="folder the ticket files live in")
    parser.add_argument("--runs-dir", default=RUNS_DIR, help="folder the audit logs live in")
    args = parser.parse_args(argv)

    if not args.ticket or not args.by:
        return usage_error("--ticket and --by are required")
    if not (args.access or args.evidence or args.contract or args.subprocessor):
        return usage_error("give at least one --access, --evidence, --contract or --subprocessor")
    if not has_offset(args.at):
        return usage_error(f"--at needs a UTC offset: {args.at}")
    if not ticket_path(args.ticket, args.tickets_dir).is_file():
        return usage_error(f"no ticket {args.ticket} in {args.tickets_dir}")

    lock = ticket_lock(args.ticket, args.tickets_dir)
    try:
        ticket = read_ticket(args.ticket, args.tickets_dir)
        try:
            rows = add_records(ticket, args.by, args.at, args.access, args.evidence, args.contract, args.subprocessor)
            if not rows:
                print(f"{args.ticket}: already recorded")
                return 0
            commit_ticket_and_audit(args.ticket, ticket, rows, args.tickets_dir, args.runs_dir)
        except (ValueError, SensitiveDataError) as error:
            print(f"{args.ticket}: not recorded: {error}")
            return 1
    finally:
        lock.close()
    for row in rows:
        print(f"{args.ticket}: {row['step'].lower()} {row['outcome']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
