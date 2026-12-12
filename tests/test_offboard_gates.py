import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.offboard_run import write_reply
from scripts.status import read_audit
from scripts.ticket import read_ticket

REPO = Path(__file__).resolve().parent.parent
OFFBOARD = REPO / "data" / "samples" / "offboard"
USAGE = OFFBOARD / "usage.json"
LUMEN = json.loads((OFFBOARD / "cases" / "lumen.json").read_text())
HARBOR = json.loads((OFFBOARD / "cases" / "harbor.json").read_text())


def run(module, *args, env=None):
    return subprocess.run(
        [sys.executable, "-m", f"scripts.{module}", *args],
        cwd=REPO, capture_output=True, text=True, env=env,
    )


class GateBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.tickets = self.base / "offboards"
        self.runs = self.base / "runs"
        self.packs = self.base / "packs"
        self.dirs = ["--tickets-dir", str(self.tickets), "--runs-dir", str(self.runs)]

    def tearDown(self):
        self.tmp.cleanup()

    def sh(self, module, *args, ok=True):
        result = run(module, *args)
        if ok:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout)
        return result


class OffboardGateTest(GateBase):
    def open_lumen(self):
        self.sh("offboard_ticket", "--usage", str(USAGE), "--vendor", "lumen-notes",
                "--at", LUMEN["opened_at"], *self.dirs)

    def check_in(self):
        self.sh("owner_checkin", "--ticket", "VO-0001", "--ask", "--at", LUMEN["ask_at"], *self.dirs)
        checkin = LUMEN["checkin"]
        self.sh("owner_checkin", "--ticket", "VO-0001", "--decision", checkin["decision"],
                "--by", LUMEN["expected"]["owner"], "--quote", checkin["quote"],
                "--at", checkin["at"], *self.dirs)

    def load_pack(self, at, checked=None):
        spec = dict(LUMEN["pack"])
        if checked:
            spec["checked_date"] = checked
        reply = self.base / "reply.md"
        write_reply(reply, "VO-0001", spec)
        return self.sh("fetch_offboard_pack", "--ticket", "VO-0001", "--reply-file", str(reply),
                        "--at", at, "--packs-dir", str(self.packs), *self.dirs)

    def approve(self):
        self.sh("offboard_approve", "--ticket", "VO-0001", "--request", "--at", LUMEN["request_at"], *self.dirs)
        for approval in LUMEN["approvals"]:
            name = LUMEN["expected"]["owner"] if approval["role"] == "business_owner" else None
            if name is None:
                from scripts.approvals import load_config
                name = load_config()["approvers"][approval["role"]]
            self.sh("offboard_approve", "--ticket", "VO-0001", "--role", approval["role"],
                    "--name", name, "--decision", approval["decision"], "--quote", approval["quote"],
                    "--at", approval["at"], *self.dirs)

    def test_grace_pack_and_close_gates_use_the_sample(self):
        expected = LUMEN["expected"]
        self.open_lumen()
        refused = self.sh("offboard_teardown", "--ticket", "VO-0001", "--close",
                          "--at", LUMEN["opened_at"], *self.dirs, ok=False)
        self.assertIn(expected["close_before_checkin"], refused.stdout)
        self.check_in()
        self.assertIn(expected["grace_ends"], self.sh(
            "offboard_status", "--ticket", "VO-0001", "--tickets-dir", str(self.tickets)).stdout)
        early = self.sh("offboard_approve", "--ticket", "VO-0001", "--request",
                        "--at", LUMEN["checkin"]["at"], *self.dirs, ok=False)
        self.assertIn(expected["grace_refused"], early.stdout)
        missing_pack = self.sh("offboard_approve", "--ticket", "VO-0001", "--request",
                               "--at", LUMEN["request_at"], *self.dirs, ok=False)
        self.assertIn(expected["pack_refused"], missing_pack.stdout)
        self.load_pack(LUMEN["fetch_at"])
        self.approve()
        missing = self.sh("offboard_teardown", "--ticket", "VO-0001", "--close",
                          "--at", "2026-12-15T12:30:00-08:00", *self.dirs, ok=False)
        self.assertIn(expected["missing_proof"], missing.stdout)

    def test_only_the_named_owner_can_check_in(self):
        self.open_lumen()
        grok = self.sh("owner_checkin", "--ticket", "VO-0001", "--decision", "disuse",
                       "--by", "Grok", "--quote", "Cancel it.", "--at", LUMEN["checkin"]["at"],
                       *self.dirs, ok=False)
        self.assertIn("not a named person: 'Grok'", grok.stdout)
        stranger = self.sh("owner_checkin", "--ticket", "VO-0001", "--decision", "disuse",
                           "--by", "Random Person", "--quote", "Cancel it.", "--at", LUMEN["checkin"]["at"],
                           *self.dirs, ok=False)
        self.assertIn(f"only the business owner ({LUMEN['expected']['owner']}) can check in", stranger.stdout)

    def test_stale_nudge_does_not_approve(self):
        expected = LUMEN["expected"]
        self.open_lumen()
        self.sh("owner_checkin", "--ticket", "VO-0001", "--ask", "--at", expected["stale_ask_at"], *self.dirs)
        quiet = self.sh("offboard_stale", "--tickets-dir", str(self.tickets), "--runs-dir", str(self.runs),
                        "--now", expected["stale_not_due"])
        self.assertEqual(quiet.stdout, "")
        due = self.sh("offboard_stale", "--tickets-dir", str(self.tickets), "--runs-dir", str(self.runs),
                      "--now", expected["stale_due"], "--record")
        self.assertIn(expected["stale_line"], due.stdout)
        again = self.sh("offboard_stale", "--tickets-dir", str(self.tickets), "--runs-dir", str(self.runs),
                        "--now", expected["stale_due"], "--record")
        self.assertEqual(again.stdout, "")
        status = self.sh("offboard_status", "--ticket", "VO-0001", "--tickets-dir", str(self.tickets))
        self.assertIn("check-in: waiting since", status.stdout)
        self.assertIn("decision: waiting", status.stdout)
        self.assertNotIn("decision: approved", status.stdout)

    def test_followup_stops_after_the_configured_rounds(self):
        policy = json.loads((OFFBOARD / "policy.json").read_text())
        self.open_lumen()
        self.sh("owner_checkin", "--ticket", "VO-0001", "--ask", "--at", LUMEN["ask_at"], *self.dirs)
        first = self.sh("owner_checkin", "--ticket", "VO-0001", "--reply", LUMEN["expected"]["followup_reply"],
                        "--by", LUMEN["expected"]["owner"], "--at", "2026-12-01T09:30:00-08:00", *self.dirs)
        self.assertIn("round 1: no decision", first.stdout)
        still = self.sh("offboard_followup", "--ticket", "VO-0001", "--tickets-dir", str(self.tickets))
        self.assertIn(policy["question"], still.stdout)
        self.sh("owner_checkin", "--ticket", "VO-0001", "--reply", LUMEN["expected"]["followup_reply"],
                "--by", LUMEN["expected"]["owner"], "--at", "2026-12-01T09:40:00-08:00", *self.dirs)
        stopped = self.sh("offboard_followup", "--ticket", "VO-0001", "--tickets-dir", str(self.tickets))
        self.assertIn(policy["exception"], stopped.stdout)

    def test_packet_edit_cancels_approvals(self):
        self.open_lumen()
        self.check_in()
        self.load_pack(LUMEN["fetch_at"])
        self.approve()
        changed = self.load_pack("2026-12-15T12:30:00-08:00", checked="2026-12-02")
        self.assertIn(LUMEN["expected"]["hash_cancelled"], changed.stdout)
        status = self.sh("offboard_status", "--ticket", "VO-0001", "--tickets-dir", str(self.tickets))
        self.assertIn("business_owner waiting", status.stdout)
        self.assertIn("finance waiting", status.stdout)
        refused = self.sh("offboard_teardown", "--ticket", "VO-0001", "--close",
                          "--at", "2026-12-15T12:45:00-08:00", *self.dirs, ok=False)
        self.assertIn(LUMEN["expected"]["waiting_close"], refused.stdout)
        steps = [row["step"] for row in read_audit("VO-0001", self.runs)]
        self.assertIn("Approval cancelled", steps)

    def test_savings_must_match_and_rejection_blocks_close(self):
        self.open_lumen()
        self.check_in()
        self.load_pack(LUMEN["fetch_at"])
        self.approve()
        from scripts.approvals import load_config
        finance = load_config()["approvers"]["finance"]
        owner = LUMEN["expected"]["owner"]
        for item in LUMEN["teardown"]:
            if item["id"] == "registry":
                continue
            by = owner if item["by"] == "business_owner" else finance
            args = ["--ticket", "VO-0001", "--done", item["id"], "--proof", item["proof"],
                    "--by", by, "--at", item["at"], *self.dirs]
            if item.get("confirmation_id"):
                args.extend(["--confirmation-id", item["confirmation_id"], "--end-date", item["end_date"]])
            self.sh("offboard_teardown", *args)
        bad = self.sh("offboard_teardown", "--ticket", "VO-0001", "--done", "registry",
                      "--proof", "Marked offboarded on the vendor register.", "--by", finance,
                      "--savings", "1", "--at", "2026-12-15T17:00:00-08:00", *self.dirs)
        self.assertEqual(bad.returncode, 0, bad.stdout)
        refused = self.sh("offboard_teardown", "--ticket", "VO-0001", "--close",
                          "--at", "2026-12-15T17:10:00-08:00", *self.dirs, ok=False)
        self.assertIn(LUMEN["expected"]["savings_refused"], refused.stdout)
        self.sh("offboard_teardown", "--ticket", "VO-0001", "--done", "registry",
                "--proof", "Marked offboarded on the vendor register.", "--by", finance,
                "--savings", "4800", "--at", "2026-12-15T17:20:00-08:00", *self.dirs)
        closed = self.sh("offboard_teardown", "--ticket", "VO-0001", "--close",
                         "--at", LUMEN["close_at"], *self.dirs)
        self.assertIn(LUMEN["expected"]["final_line"], closed.stdout)

    def test_rejection_is_not_an_offboarding(self):
        self.open_lumen()
        self.check_in()
        self.load_pack(LUMEN["fetch_at"])
        self.sh("offboard_approve", "--ticket", "VO-0001", "--request", "--at", LUMEN["request_at"], *self.dirs)
        from scripts.approvals import load_config
        finance = load_config()["approvers"]["finance"]
        self.sh("offboard_approve", "--ticket", "VO-0001", "--role", "finance", "--name", finance,
                "--decision", "rejected", "--quote", LUMEN["expected"]["reject_quote"],
                "--at", LUMEN["approvals"][1]["at"], *self.dirs)
        status = self.sh("offboard_status", "--ticket", "VO-0001", "--tickets-dir", str(self.tickets))
        self.assertIn("decision: rejected", status.stdout)
        refused = self.sh("offboard_teardown", "--ticket", "VO-0001", "--close",
                          "--at", "2026-12-15T13:00:00-08:00", *self.dirs, ok=False)
        self.assertIn(LUMEN["expected"]["reject_close"], refused.stdout)

    def test_harbor_deletion_certificate_and_tasks(self):
        self.sh("offboard_ticket", "--usage", str(USAGE), "--vendor", "harbor-desk",
                "--at", HARBOR["opened_at"], *self.dirs)
        shown = self.sh("offboard_teardown", "--ticket", "VO-0002", "--tickets-dir", str(self.tickets))
        self.assertIn(HARBOR["expected"]["data_task"], shown.stdout)
        self.assertIn(HARBOR["expected"]["access_task"], shown.stdout)
        vendors = json.loads(USAGE.read_text())["vendors"]
        owner = next(vendor["business_owner"]["name"] for vendor in vendors if vendor["vendor_id"] == "harbor-desk")
        refused = self.sh("offboard_teardown", "--ticket", "VO-0002", "--done", "data",
                          "--proof", "Exported the tickets.", "--by", owner,
                          "--at", "2026-12-01T09:00:00-08:00", *self.dirs, ok=False)
        self.assertIn(HARBOR["expected"]["certificate_refused"], refused.stdout)

    def test_service_account_is_revoked_and_unbilled_billing_is_not_applicable(self):
        self.sh("offboard_ticket", "--usage", str(OFFBOARD / "thresholds.json"), "--vendor", "service-account",
                "--at", "2026-12-01T08:00:00-08:00", *self.dirs)
        shown = self.sh("offboard_teardown", "--ticket", "VT-service-account", "--tickets-dir", str(self.tickets))
        self.assertIn("Revoke service accounts", shown.stdout)
        self.sh("offboard_ticket", "--usage", str(OFFBOARD / "thresholds.json"), "--vendor", "unbilled-duplicate",
                "--at", "2026-12-01T08:00:00-08:00", *self.dirs)
        billing = self.sh("offboard_teardown", "--ticket", "VT-unbilled-duplicate",
                          "--tickets-dir", str(self.tickets))
        self.assertIn("[na] billing:", billing.stdout)

    def test_pack_check_failures_come_from_the_sample_template(self):
        from scripts.offboard_run import pack_rows
        rows = pack_rows(LUMEN["pack"]["url"], LUMEN["pack"]["checked_date"])
        missing = {"request_id": "VO-0001", "rows": [row for row in rows if row["id"] != "C6"]}
        pack = self.base / "missing.json"
        log = self.base / "fetch.csv"
        pack.write_text(json.dumps(missing))
        log.write_text(
            f"url,http_status,fetched_at\n{LUMEN['pack']['url']},{LUMEN['pack']['http_status']},"
            f"{LUMEN['pack']['fetched_at']}\n"
        )
        policy = json.loads((OFFBOARD / "policy.json").read_text())
        result = run("check_offboard_pack", "--pack", str(pack), "--fetch-log", str(log))
        self.assertEqual(result.returncode, 1)
        self.assertIn(policy["pack_missing"], result.stdout)
        found = json.loads(json.dumps(rows))
        found[0]["status"] = "found"
        found[0]["value"] = "[PUBLIC] example terms were not on this page"
        bad = self.base / "found.json"
        bad.write_text(json.dumps({"request_id": "VO-0001", "rows": found}))
        result = run("check_offboard_pack", "--pack", str(bad), "--fetch-log", str(log))
        self.assertEqual(result.returncode, 1)
        self.assertIn(policy["pack_needs_200"], result.stdout)

    def test_launch_is_a_dry_run_without_a_key(self):
        self.open_lumen()
        before = (self.tickets / "VO-0001.json").read_bytes()
        env = {key: value for key, value in os.environ.items() if key != "CURSOR_API_KEY"}
        dry = run("launch_offboard_research", "--ticket", "VO-0001", *self.dirs, env=env)
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertIn("Dry run: nothing was sent", dry.stdout)
        self.assertIn("Lumen Notes, Inc.", dry.stdout)
        self.assertIn("record not found", dry.stdout)
        self.assertEqual((self.tickets / "VO-0001.json").read_bytes(), before)
        live = run("launch_offboard_research", "--ticket", "VO-0001", "--live", *self.dirs, env=env)
        self.assertEqual(live.returncode, 2)
        self.assertIn("CURSOR_API_KEY is not set", live.stderr)
        self.assertEqual((self.tickets / "VO-0001.json").read_bytes(), before)
        self.assertEqual(read_ticket("VO-0001", self.tickets)["research"]["agent_id"], None)


    def edit_ticket(self, change):
        path = self.tickets / "VO-0001.json"
        ticket = json.loads(path.read_text())
        change(ticket)
        path.write_text(json.dumps(ticket, indent=2) + "\n")

    def approved_lumen(self):
        self.open_lumen()
        self.check_in()
        self.load_pack(LUMEN["fetch_at"])
        self.approve()

    def test_re_recorded_checkin_cancels_approvals(self):
        self.approved_lumen()
        owner = LUMEN["expected"]["owner"]
        self.sh("owner_checkin", "--ticket", "VO-0001", "--decision", "disuse", "--by", owner,
                "--quote", "Still unused. Cancel it.", "--at", "2026-12-15T13:00:00-08:00", *self.dirs)
        self.assertIn("Approval cancelled", " ".join(row["step"] for row in read_audit("VO-0001", self.runs)))
        status = self.sh("offboard_status", "--ticket", "VO-0001", "--tickets-dir", str(self.tickets)).stdout
        self.assertIn("business_owner waiting", status)
        self.assertIn("finance waiting", status)
        refused = self.sh("offboard_teardown", "--ticket", "VO-0001", "--close",
                          "--at", "2026-12-30T09:00:00-08:00", *self.dirs, ok=False)
        self.assertIn("approvals are waiting", refused.stdout)

    def test_approval_on_a_changed_packet_asks_again(self):
        self.approved_lumen()
        self.edit_ticket(lambda ticket: ticket["checkin"].update(quote="Edited after approval."))
        name = LUMEN["expected"]["owner"]
        refused = self.sh("offboard_approve", "--ticket", "VO-0001", "--role", "business_owner", "--name", name,
                          "--decision", "approved", "--quote", "Approved again.",
                          "--at", "2026-12-15T13:00:00-08:00", *self.dirs, ok=False)
        self.assertIn("not recorded: packet changed after approval; ask again", refused.stdout)
        ticket = read_ticket("VO-0001", self.tickets)
        self.assertEqual(ticket["approvers"]["business_owner"]["decision"], "waiting")
        self.assertEqual(ticket["approvers"]["finance"]["decision"], "waiting")
        self.assertIn("Approval cancelled", [row["step"] for row in read_audit("VO-0001", self.runs)])

    def test_closed_ticket_refuses_fetch_and_live_launch(self):
        self.open_lumen()
        self.edit_ticket(lambda ticket: ticket.update(closed_at="2026-12-10T09:00:00-08:00", final_decision="exempted"))
        before = (self.tickets / "VO-0001.json").read_bytes()
        pack_dir = self.packs / "VO-0001"
        pack_dir.mkdir(parents=True)
        (pack_dir / "offboard_pack.json").write_text("KEEP")
        (pack_dir / "fetch_log.csv").write_text("KEEP")
        reply = self.base / "reply.md"
        write_reply(reply, "VO-0001", dict(LUMEN["pack"]))
        fetched = self.sh("fetch_offboard_pack", "--ticket", "VO-0001", "--reply-file", str(reply),
                          "--at", "2026-12-15T09:00:00-08:00", "--packs-dir", str(self.packs), *self.dirs, ok=False)
        self.assertIn("not recorded: ticket is closed", fetched.stdout)
        self.assertEqual((pack_dir / "offboard_pack.json").read_text(), "KEEP")
        self.assertEqual((pack_dir / "fetch_log.csv").read_text(), "KEEP")
        env = {key: value for key, value in os.environ.items() if key != "CURSOR_API_KEY"}
        env["VENDOR_MANAGEMENT_REPO"] = "https://github.com/example-co/vendor-onboarding"
        live = run("launch_offboard_research", "--ticket", "VO-0001", "--live",
                   "--at", "2026-12-15T09:00:00-08:00", *self.dirs, env=env)
        self.assertEqual(live.returncode, 1, live.stdout + live.stderr)
        self.assertIn("not recorded: ticket is closed", live.stdout)
        self.assertEqual((self.tickets / "VO-0001.json").read_bytes(), before)

    def test_close_refuses_a_hand_edited_teardown(self):
        self.approved_lumen()
        close = ["offboard_teardown", "--ticket", "VO-0001", "--close", "--at", "2026-12-15T17:00:00-08:00", *self.dirs]
        original = json.loads((self.tickets / "VO-0001.json").read_text())["teardown"]["items"]

        def drop_all(ticket):
            ticket["teardown"]["items"] = []

        def switch_off_access(ticket):
            for item in ticket["teardown"]["items"]:
                if item["id"] == "access":
                    item["applicable"] = False

        for tamper in (drop_all, switch_off_access):
            self.edit_ticket(tamper)
            refused = self.sh(*close, ok=False)
            self.assertIn("teardown items do not match", refused.stdout)
            self.assertIsNone(read_ticket("VO-0001", self.tickets)["closed_at"])
            self.edit_ticket(lambda ticket: ticket["teardown"].update(items=json.loads(json.dumps(original))))


if __name__ == "__main__":
    unittest.main()
