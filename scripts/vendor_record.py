import argparse
import re
import sys
from datetime import date, datetime

from scripts.approvals import require_named_person
from scripts.offboard import add_revoke_item
from scripts.record_approval import has_offset
from scripts.sensitive import SensitiveDataError
from scripts.status import RUNS_DIR, append_audit_row
from scripts.ticket import APPROVED_DECISIONS, TICKETS_DIR, read_ticket, ticket_path
from scripts.write_back import write_ticket

ACCESS_KINDS = ("sso_app", "oauth_scope", "api_key", "integration")
KEY_LIKE = re.compile(r"[A-Za-z0-9_\-]{24,}")
EXAMPLE = ('example: python3 -m scripts.vendor_record --ticket VR-0001 --by "Priya Raman [SYNTHESIZED]" '
           '--access oauth_scope read')
EPILOG = """examples:
  python3 -m scripts.vendor_record --ticket VR-0001 --by "Priya Raman [SYNTHESIZED]" \\
      --access sso_app "Zendesk SAML app in Okta" --access oauth_scope read --access api_key "acme-support-sync token"
  python3 -m scripts.vendor_record --ticket VR-0001 --by "Lena Hoffmann [SYNTHESIZED]" \\
      --evidence "SOC 2 Type II report" 2025-12-31 2026-12-31 --contract 2027-01-31 30"""


def parse_date(text):
    value = date.fromisoformat(text)
    if value.isoformat() != text:
        raise ValueError(f"not a YYYY-MM-DD date: {text!r}")
    return value


def add_records(ticket, by, at, access=(), evidence=(), contract=None, subprocessors=()):
    require_named_person(by)
    rows = []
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
            ticket.setdefault("access", []).append({"kind": kind, "name": name, "granted_at": at, "by": by})
            rows.append(("Access granted", f"{kind}: {name}"))
            added = add_revoke_item(ticket, ticket["access"][-1])
            if added:
                rows.append(("Exit checklist", added))
    for item, dated, expires in evidence:
        if not item.strip():
            raise ValueError("evidence needs a name")
        if parse_date(expires) <= parse_date(dated):
            raise ValueError(f"{item} expires {expires}, not after its date {dated}")
        ticket.setdefault("evidence", []).append({"item": item, "dated": dated, "expires": expires, "by": by, "at": at})
        rows.append(("Evidence", f"{item}: dated {dated}, expires {expires}"))
    if contract:
        term_end, notice_days = contract
        parse_date(term_end)
        if not notice_days.isdigit():
            raise ValueError(f"notice days must be a whole number: {notice_days!r}")
        ticket["contract"] = {"term_end": term_end, "notice_days": int(notice_days), "by": by, "at": at}
        rows.append(("Contract", f"term ends {term_end}, notice {notice_days} days"))
    if subprocessors:
        ticket["subprocessors"] = sorted(set(subprocessors))
        rows.append(("Sub-processors", ", ".join(ticket["subprocessors"])))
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

    ticket = read_ticket(args.ticket, args.tickets_dir)
    try:
        rows = add_records(ticket, args.by, args.at, args.access, args.evidence, args.contract, args.subprocessor)
        write_ticket(ticket, args.ticket, args.tickets_dir)
        for step, outcome in rows:
            append_audit_row(args.ticket, {
                "step": step, "actor_type": "person", "actor": args.by, "timestamp_pt": args.at,
                "outcome": outcome, "est_cost": "~0", "data_label": "SYNTHESIZED",
            }, args.runs_dir)
    except (ValueError, SensitiveDataError) as error:
        print(f"{args.ticket}: not recorded: {error}")
        return 1
    for step, outcome in rows:
        print(f"{args.ticket}: {step.lower()} {outcome}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
