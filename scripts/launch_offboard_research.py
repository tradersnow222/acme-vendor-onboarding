import argparse
import os
import sys
from datetime import datetime

from scripts.launch_research import API_URL, NO_KEY, REPO_ENV, print_dry_run, repo_url, send_request
from scripts.offboard_packet import OFFBOARDS_DIR, has_offset, load_offboard_ticket
from scripts.sensitive import SensitiveDataError
from scripts.status import RUNS_DIR, audit_row
from scripts.ticket import ticket_path
from scripts.write_back import commit_ticket_and_audit, ticket_lock

EXAMPLE = "example: python3 -m scripts.launch_offboard_research --ticket VO-0001"


def build_prompt(ticket):
    vendor = ticket["vendor"]
    request_id = ticket["request_id"]
    return (
        f"Write {request_id} to .research_ticket_id before starting. "
        f"Research public cancellation facts for {vendor['legal_name']} ({vendor['website']}). "
        "Cover cancellation terms and the notice window, data export, retention and deletion, "
        "SSO, SCIM, OAuth, and API key teardown, and how to stop billing or a corporate card. "
        "Use public pages only. If a fact is only behind a login or an NDA, record not found. "
        f"Write only under packs/{request_id}/. Do not edit any other file. Do not open a pull request. "
        f"End your final reply with packs/{request_id}/offboard_pack.json in one ```json fenced block "
        f"and packs/{request_id}/fetch_log.csv in one ```csv fenced block whose first line is url,http_status,fetched_at. "
        "Put each fence on its own line and nothing else inside the blocks."
    )


def build_body(ticket, model=None):
    body = {
        "prompt": {"text": build_prompt(ticket)},
        "repos": [{"url": repo_url(), "startingRef": "main"}],
        "autoCreatePR": False,
    }
    if model:
        body["model"] = {"id": model}
    return body


def main(argv):
    parser = argparse.ArgumentParser(
        description="Launch a Cursor cloud agent for an offboarding research pack. Dry run unless --live.")
    parser.add_argument("--ticket")
    parser.add_argument("--tickets-dir", default=str(OFFBOARDS_DIR))
    parser.add_argument("--runs-dir", default=str(RUNS_DIR))
    parser.add_argument("--model")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--at", default=datetime.now().astimezone().isoformat(timespec="seconds"))
    args = parser.parse_args(argv)
    if not args.ticket:
        print(f"--ticket is required. {EXAMPLE}", file=sys.stderr)
        return 2
    if not ticket_path(args.ticket, args.tickets_dir).is_file():
        print(f"no ticket {args.ticket} in {args.tickets_dir}. {EXAMPLE}", file=sys.stderr)
        return 2
    try:
        ticket = load_offboard_ticket(args.ticket, args.tickets_dir)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    research = ticket["research"]
    if research.get("agent_id"):
        print(f"{args.ticket}: research agent already started: {research['agent_id']} {research['agent_url']}")
        return 0
    body = build_body(ticket, args.model)
    if not body["repos"][0]["url"]:
        print(f"Set {REPO_ENV} or add a git remote named origin. {EXAMPLE}", file=sys.stderr)
        return 2
    if not args.live:
        print_dry_run(body)
        return 0
    if not has_offset(args.at):
        print(f"--at needs a UTC offset: {args.at}", file=sys.stderr)
        return 2
    if ticket.get("closed_at"):
        print(f"{args.ticket}: not recorded: ticket is closed")
        return 1
    api_key = os.environ.get("CURSOR_API_KEY")
    if not api_key:
        print(NO_KEY, file=sys.stderr)
        return 2
    try:
        response = send_request(body, api_key)
    except OSError as error:
        print(f"Cursor API error: {error}", file=sys.stderr)
        return 1
    agent = response["agent"]
    research.update({
        "agent_id": agent["id"], "agent_url": agent["url"], "run_id": response["run"]["id"],
        "launched_at": args.at, "status": "launched",
    })
    row = audit_row(
        "Offboard research launched", "script", "scripts.launch_offboard_research", args.at,
        f"agent {agent['id']} started", "public pages only", "script", "PUBLIC",
    )
    lock = ticket_lock(args.ticket, args.tickets_dir)
    try:
        commit_ticket_and_audit(args.ticket, ticket, [row], args.tickets_dir, args.runs_dir)
    except (ValueError, SensitiveDataError) as error:
        print(error, file=sys.stderr)
        return 1
    finally:
        lock.close()
    print(f"{args.ticket}: research agent started: {agent['id']} {agent['url']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
