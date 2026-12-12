import argparse
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from scripts.check_offboard_pack import check_offboard_pack
from scripts.fetch_pack import extract_pack
from scripts.fetch_pack import print_dry_run as print_fetch_dry_run
from scripts.offboard_packet import (
    OFFBOARDS_DIR, cancel_rows, cancel_stale, commit_change, has_offset, packet_hash, require_later,
)
from scripts.sensitive import SensitiveDataError, checked_text
from scripts.status import RUNS_DIR, audit_row

PACKS_DIR = Path(__file__).resolve().parent.parent / "packs"
EXAMPLE = "example: python3 -m scripts.fetch_offboard_pack --ticket VO-0001 --reply-file reply.md"


def main(argv):
    parser = argparse.ArgumentParser(
        description="Read an offboarding pack from a saved reply or, with --live, from the agent. Dry run is the default.")
    parser.add_argument("--ticket")
    parser.add_argument("--tickets-dir", default=str(OFFBOARDS_DIR))
    parser.add_argument("--runs-dir", default=str(RUNS_DIR))
    parser.add_argument("--packs-dir", default=str(PACKS_DIR))
    parser.add_argument("--reply-file")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--at", default=datetime.now().astimezone().isoformat(timespec="seconds"))
    args = parser.parse_args(argv)
    if not args.ticket:
        print(f"--ticket is required\n{EXAMPLE}", file=sys.stderr)
        return 2
    if not has_offset(args.at):
        print(f"--at needs a UTC offset: {args.at}\n{EXAMPLE}", file=sys.stderr)
        return 2

    def fail(message, code=1):
        print(f"{args.ticket}: {message}")
        return code

    if args.reply_file:
        reply_path = Path(args.reply_file)
        if not reply_path.is_file():
            print(f"no reply file at {args.reply_file}\n{EXAMPLE}", file=sys.stderr)
            return 2
        reply = reply_path.read_text()
    elif args.live:
        from scripts.fetch_pack import read_live_reply
        from scripts.offboard_packet import load_offboard_ticket
        try:
            ticket = load_offboard_ticket(args.ticket, args.tickets_dir)
        except ValueError as error:
            print(str(error), file=sys.stderr)
            return 2
        if not ticket["research"].get("agent_id"):
            print(f"{args.ticket} has no research agent; run launch_offboard_research --live first", file=sys.stderr)
            return 2
        code, reply = read_live_reply(args.ticket, ticket["research"]["agent_id"])
        if code:
            return code
    else:
        from scripts.offboard_packet import load_offboard_ticket
        try:
            ticket = load_offboard_ticket(args.ticket, args.tickets_dir)
        except ValueError as error:
            print(str(error), file=sys.stderr)
            return 2
        print_fetch_dry_run(ticket["research"].get("agent_id") or "<agent_id>")
        return 0

    pack, fetch_log = extract_pack(reply or "")
    if pack is None:
        return fail("no pack.json block in the reply")
    if pack.get("request_id") != args.ticket:
        return fail(f"pack is for {pack.get('request_id')!r}, not {args.ticket}")
    if not fetch_log:
        return fail("no fetch log in the reply")
    try:
        checked_text(json.dumps(pack))
        checked_text(fetch_log)
    except SensitiveDataError as error:
        return fail(str(error))
    pack_dir = Path(args.packs_dir) / args.ticket
    pack_path = pack_dir / "offboard_pack.json"
    log_path = pack_dir / "fetch_log.csv"
    log_text = fetch_log if fetch_log.endswith("\n") else fetch_log + "\n"
    with tempfile.TemporaryDirectory() as scratch:
        scratch_log = Path(scratch) / "fetch_log.csv"
        scratch_log.write_text(log_text)
        result = check_offboard_pack(pack.get("rows") or [], scratch_log)

    def mutate(ticket):
        if ticket.get("closed_at"):
            raise ValueError("ticket is closed")
        require_later(ticket, args.at)
        if not result["passed"] and (ticket["research"].get("pack_check") or {}).get("passed"):
            raise ValueError("pack check FAIL; kept the pack already on the ticket")
        pack_dir.mkdir(parents=True, exist_ok=True)
        pack_path.write_text(json.dumps(pack, indent=2) + "\n")
        log_path.write_text(log_text)
        if not result["passed"]:
            ticket["research"]["pack_check"] = result
            ticket["research"]["status"] = "failed"
            ticket["research"]["fetched_at"] = args.at
            row = audit_row(
                "Offboard pack check", "model", "reply-file" if args.reply_file else "Cursor cloud agent", args.at,
                "pack check FAIL: " + "; ".join(result["reasons"]), "public pages only", "script", "PUBLIC",
            )
            reasons = "; ".join(result["reasons"])
            return [row], f"{args.ticket}: pack check FAIL; {reasons}"
        ticket["research"].update(
            pack=pack["rows"], pack_check=result, status="done", fetched_at=args.at, pack_path=str(pack_path),
        )
        cancelled = cancel_stale(ticket)
        row = audit_row(
            "Offboard pack check", "model", "reply-file" if args.reply_file else "Cursor cloud agent", args.at,
            f"pack check PASS ({result['rows']} rows, {result['not_found']} not_found)",
            f"packet {packet_hash(ticket)[:12]}", "script", "PUBLIC",
        )
        extra = f"; cancelled {', '.join(cancelled)}" if cancelled else ""
        return [row, *cancel_rows(ticket, cancelled, args.at)], (
            f"{args.ticket}: pack check PASS ({result['rows']} rows, {result['not_found']} not_found){extra}"
        )

    code = commit_change(args.ticket, args.tickets_dir, args.runs_dir, mutate)
    if code == 0 and not result["passed"]:
        return 1
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
