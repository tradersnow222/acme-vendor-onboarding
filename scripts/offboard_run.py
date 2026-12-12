import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from scripts.approvals import load_config
from scripts.offboard_criteria import OFFBOARD_SAMPLES, USAGE_PATH, find_vendor, load_offboard_config, load_usage
from scripts.offboard_packet import OFFBOARDS_DIR

REPO = Path(__file__).resolve().parent.parent
EXAMPLE = "example: python3 -m scripts.offboard_run lumen --dir /tmp/offboard-lumen"


def pack_rows(url, checked_date):
    template = json.loads((OFFBOARD_SAMPLES / "pack-items.json").read_text())
    return [
        {
            "id": item["id"],
            "item": item["item"],
            "value": template["value"],
            "source_urls": [url],
            "checked_date": checked_date,
            "status": template["status"],
            "label": template["label"],
        }
        for item in template["items"]
    ]


def person(role, vendor):
    if role == "business_owner":
        owner = vendor["business_owner"]
        if owner.get("status") == "active" and owner.get("name"):
            return owner["name"]
        return load_config()["approvers"][load_offboard_config()["orphan_owner_role"]]
    return load_config()["approvers"][role]


class StepFailed(Exception):
    pass


def run_script(args, ok=True):
    result = subprocess.run(
        [sys.executable, "-m", *args], cwd=REPO, capture_output=True, text=True,
    )
    sys.stdout.write(result.stdout)
    if result.stderr:
        sys.stderr.write(result.stderr)
    if ok and result.returncode != 0:
        raise StepFailed(f"{args[0]} exited {result.returncode}")
    if not ok and result.returncode == 0:
        raise StepFailed(f"{args[0]} was expected to fail")
    return result


def write_reply(path, request_id, spec):
    rows = pack_rows(spec["url"], spec["checked_date"])
    pack = {"request_id": request_id, "rows": rows}
    log = f"url,http_status,fetched_at\n{spec['url']},{spec['http_status']},{spec['fetched_at']}\n"
    path.write_text("```json\n" + json.dumps(pack, indent=2) + "\n```\n\n```csv\n" + log + "```\n")


def play_and_open(case, usage, dirs):
    run_script(["scripts.offboard_route", "--usage", usage, "--vendor", case["vendor_id"], "--play"])
    run_script(["scripts.offboard_ticket", "--usage", usage, "--vendor", case["vendor_id"],
                "--at", case["opened_at"], *dirs])


def run_case(case, base, usage):
    dirs = ["--tickets-dir", str(Path(base) / "offboards"), "--runs-dir", str(Path(base) / "runs")]
    _, vendors = load_usage(usage)
    vendor = find_vendor(vendors, case["vendor_id"])
    request_id = case["request_id"]
    play_and_open(case, usage, dirs)
    path = case["path"]
    if path == "rightsize":
        run_script(["scripts.offboard_approve", "--ticket", request_id, "--request",
                    "--at", case["opened_at"], *dirs], ok=False)
        run_script(["scripts.offboard_teardown", "--ticket", request_id, "--close",
                    "--at", case["opened_at"], *dirs], ok=False)
        run_script(["scripts.offboard_status", "--ticket", request_id, *dirs[:2]])
        return
    run_script(["scripts.owner_checkin", "--ticket", request_id, "--ask", "--at", case["ask_at"], *dirs])
    checkin = case["checkin"]
    args = ["scripts.owner_checkin", "--ticket", request_id, "--decision", checkin["decision"],
            "--by", person("business_owner", vendor), "--quote", checkin["quote"], "--at", checkin["at"], *dirs]
    if checkin.get("kind"):
        args.extend(["--kind", checkin["kind"]])
    run_script(args)
    if path == "exempt":
        run_script(["scripts.offboard_teardown", "--ticket", request_id, "--close",
                    "--at", case["close_at"], *dirs], ok=False)
        run_script(["scripts.offboard_teardown", "--ticket", request_id, "--close-exempt",
                    "--at", case["close_at"], *dirs])
        run_script(["scripts.offboard_status", "--ticket", request_id, *dirs[:2]])
        run_script(["scripts.offboard_digest", "--tickets-dir", dirs[1], "--now", case["close_at"]])
        return
    run_script(["scripts.launch_offboard_research", "--ticket", request_id, *dirs])
    reply = Path(base) / "reply.md"
    write_reply(reply, request_id, case["pack"])
    run_script(["scripts.fetch_offboard_pack", "--ticket", request_id, "--reply-file", str(reply),
                "--at", case["fetch_at"], "--packs-dir", str(Path(base) / "packs"), *dirs])
    run_script(["scripts.offboard_approve", "--ticket", request_id, "--request",
                "--at", case["request_at"], *dirs])
    for approval in case["approvals"]:
        run_script(["scripts.offboard_approve", "--ticket", request_id, "--role", approval["role"],
                    "--name", person(approval["role"], vendor), "--decision", approval["decision"],
                    "--quote", approval["quote"], "--at", approval["at"], *dirs])
    for item in case["teardown"]:
        args = ["scripts.offboard_teardown", "--ticket", request_id, "--done", item["id"],
                "--proof", item["proof"], "--by", person(item["by"], vendor), "--at", item["at"], *dirs]
        if item.get("certificate"):
            args.extend(["--certificate", item["certificate"]])
        if item.get("confirmation_id"):
            args.extend(["--confirmation-id", item["confirmation_id"], "--end-date", item["end_date"]])
        if "savings" in item:
            args.extend(["--savings", str(item["savings"])])
        run_script(args)
    run_script(["scripts.offboard_teardown", "--ticket", request_id, "--close", "--at", case["close_at"], *dirs])
    run_script(["scripts.offboard_status", "--ticket", request_id, *dirs[:2]])
    run_script(["scripts.offboard_digest", "--tickets-dir", dirs[1], "--now", case["close_at"]])


def main(argv):
    parser = argparse.ArgumentParser(
        description="Replay one synthesized offboarding sample through the real scripts.")
    parser.add_argument("sample", help="lumen, harbor, pixel, or north")
    parser.add_argument("--usage", default=str(USAGE_PATH))
    parser.add_argument("--dir", help="scratch folder (default: a temporary directory)")
    args = parser.parse_args(argv)
    case_path = OFFBOARD_SAMPLES / "cases" / f"{args.sample}.json"
    if not case_path.is_file():
        print(f"no offboarding sample {args.sample}\n{EXAMPLE}", file=sys.stderr)
        return 2
    case = json.loads(case_path.read_text())

    def go(base):
        try:
            run_case(case, base, args.usage)
        except StepFailed as error:
            print(f"FAILED {args.sample}: {error}", file=sys.stderr)
            return 1
        return 0

    if args.dir:
        Path(args.dir).mkdir(parents=True, exist_ok=True)
        return go(args.dir)
    with tempfile.TemporaryDirectory() as base:
        return go(base)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
