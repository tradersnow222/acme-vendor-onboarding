import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

from scripts.approvals import load_config
from scripts.review import ASK_NEED, add_months, next_review, triggers
from scripts.samples import load_sample
from scripts.status import audit_path, read_audit
from scripts.ticket import create_ticket, read_ticket, ticket_path
from scripts.write_back import write_ticket

REPO_ROOT = Path(__file__).resolve().parent.parent


class ReviewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tickets_dir = Path(self.tmp.name) / "tickets"
        self.runs_dir = Path(self.tmp.name) / "runs"
        self.sample = load_sample("zendesk")
        self.first, self.second = self.sample["reviews"]
        ticket = create_ticket("VR-0001", self.sample["expected"]["intake"]["fields"], self.tickets_dir)
        ticket.update(created_at=self.sample["messages"][0]["time"],
                      closed_at=self.sample["expected"]["status"]["decided_at"],
                      final_decision=self.sample["expected"]["status"]["decision"])
        write_ticket(ticket, "VR-0001", self.tickets_dir)
        record = self.sample["vendor_record"]
        args = ["--by", record["by"], "--at", record["at"], "--contract", *record["contract"]]
        args += [arg for kind, name in record["access"] for arg in ("--access", kind, name)]
        args += [arg for item in record["evidence"] for arg in ("--evidence", *item)]
        args += [arg for name in record["subprocessors"] for arg in ("--subprocessor", name)]
        self.assertEqual(self.cli("vendor_record", *args).returncode, 0)

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, module, *args):
        return subprocess.run(
            [sys.executable, "-m", f"scripts.{module}", "--ticket", "VR-0001",
             "--tickets-dir", str(self.tickets_dir), "--runs-dir", str(self.runs_dir), *args],
            cwd=REPO_ROOT, capture_output=True, text=True,
        )

    def check(self, review):
        args = ["--check", "--at", review["at"]]
        args += [arg for name in review["subprocessors"] for arg in ("--subprocessor", name)]
        return self.cli("review", *args, *(["--incident", review["incident"]] if review["incident"] else []))

    def decide(self, review, **overrides):
        args = {"--decide": review["decision"], "--by": review["by"], "--quote": review["quote"],
                "--at": review["decided_at"], **overrides}
        argv = [item for pair in args.items() for item in pair]
        argv += [arg for c in review["conditions"] for arg in ("--condition", c)]
        if review["decision"] == "exit":
            argv += ["--reason", review["reason"], "--note", review["incident"]]
        return self.cli("review", *argv)

    def test_triggers_then_continue_with_conditions(self):
        opened = self.check(self.first)
        self.assertEqual(opened.stdout.splitlines(),
                         ["VR-0001: review opened"] + [f"- {r}" for r in self.first["expected_reasons"]] + [ASK_NEED])
        decided = self.decide(self.first)
        self.assertEqual(decided.stdout, "VR-0001: review decision continue_with_conditions by "
                                         f"Priya Raman [SYNTHESIZED]; next review {self.first['expected_next_review']}\n")
        ticket = read_ticket("VR-0001", self.tickets_dir)
        self.assertEqual(ticket["subprocessors"], sorted(self.first["subprocessors"]))
        self.assertEqual(ticket["reviews"][0]["conditions"], self.first["conditions"])
        rows = read_audit("VR-0001", self.runs_dir)
        self.assertEqual([(r["step"], r["actor_type"]) for r in rows[-2:]],
                         [("Review opened", "script"), ("Review decision", "person")])
        self.assertEqual(rows[-1]["outcome"], f'continue_with_conditions: "{self.first["quote"]}"; '
                                              f"conditions: {self.first['conditions'][0]}")

    def test_exit_decision_opens_the_exit_case(self):
        self.check(self.first)
        self.decide(self.first)
        self.assertEqual(self.check(self.second).stdout.splitlines()[1:],
                         [f"- {r}" for r in self.second["expected_reasons"]] + [ASK_NEED])
        decided = self.decide(self.second)
        self.assertEqual(decided.stdout, "VR-0001: review decision exit by Priya Raman [SYNTHESIZED]; "
                                         "exit case opened (adverse, 11 checklist items)\n")
        case = read_ticket("VR-0001", self.tickets_dir)["exit"]
        self.assertEqual([item["task"] for item in case["items"]], self.sample["exit_case"]["expected_checklist"])
        self.assertEqual((case["opened_by"], case["opened_at"], case["opened_quote"]),
                         (self.sample["exit_case"]["opened_by"], self.sample["exit_case"]["opened_at"],
                          self.second["quote"]))
        self.assertEqual([r["step"] for r in read_audit("VR-0001", self.runs_dir)[-2:]],
                         ["Review decision", "Exit opened"])
        self.assertEqual(self.check(self.first).stdout,
                         "VR-0001: not recorded: vendor is exiting since 2027-01-20T10:00:00-08:00\n")

    def test_an_open_review_cannot_be_decided_once_an_exit_exists(self):
        self.assertEqual(self.check(self.second).returncode, 0)
        owner = self.sample["expected"]["intake"]["fields"]["business_owner"]["value"]
        ticket_bytes = ticket_path("VR-0001", self.tickets_dir).read_bytes()
        audit_bytes = audit_path("VR-0001", self.runs_dir).read_bytes()
        refused = self.cli("offboard", "--open", "--reason", "normal", "--by", "Random Person",
                           "--at", self.second["decided_at"])
        self.assertEqual(refused.returncode, 1)
        self.assertEqual(refused.stdout, f"VR-0001: not recorded: only the business owner ({owner}) can open an exit\n")
        self.assertEqual(ticket_path("VR-0001", self.tickets_dir).read_bytes(), ticket_bytes)
        self.assertEqual(audit_path("VR-0001", self.runs_dir).read_bytes(), audit_bytes)

        opened = self.cli("offboard", "--open", "--reason", self.second["reason"], "--note", self.second["incident"],
                          "--quote", self.second["quote"], "--by", self.second["by"], "--at", self.second["decided_at"])
        self.assertEqual(opened.returncode, 0, opened.stdout + opened.stderr)
        ticket_bytes = ticket_path("VR-0001", self.tickets_dir).read_bytes()
        audit_bytes = audit_path("VR-0001", self.runs_dir).read_bytes()
        for decision in ("continue", "continue_with_conditions", "exit"):
            with self.subTest(decision=decision):
                result = self.cli("review", "--decide", decision, "--by", self.second["by"],
                                  "--quote", "Keep it.", "--at", self.second["decided_at"])
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "VR-0001: not recorded: vendor is exiting since "
                                                f"{self.second['decided_at']}\n")
                self.assertEqual(ticket_path("VR-0001", self.tickets_dir).read_bytes(), ticket_bytes)
                self.assertEqual(audit_path("VR-0001", self.runs_dir).read_bytes(), audit_bytes)
        self.assertIsNone(read_ticket("VR-0001", self.tickets_dir)["reviews"][-1]["decision"])

    def test_no_review_before_any_trigger(self):
        result = self.cli("review", "--check", "--at", "2026-11-03T09:00:00-08:00")
        self.assertEqual(result.stdout, "VR-0001: no review due; next review 2027-10-09\n")
        self.assertNotIn("reviews", read_ticket("VR-0001", self.tickets_dir))

    def test_refusals_leave_ticket_and_audit_unchanged(self):
        self.check(self.first)
        ticket_bytes = ticket_path("VR-0001", self.tickets_dir).read_bytes()
        audit_bytes = audit_path("VR-0001", self.runs_dir).read_bytes()
        owner = "Priya Raman [SYNTHESIZED], Customer Support Lead"
        cases = {
            "second check": (lambda: self.check(self.first),
                             f"review already open since {self.first['at']}"),
            "not the owner": (lambda: self.decide(self.first, **{"--by": "Lena Hoffmann [SYNTHESIZED]"}),
                              f"only the business owner ({owner}) records the review decision"),
            "bot": (lambda: self.decide(self.first, **{"--by": "Review bot"}), "not a named person: 'Review bot'"),
            "no words": (lambda: self.decide(self.first, **{"--quote": " "}), "the owner's exact words are required"),
            "conditions without decision": (lambda: self.decide(self.first, **{"--decide": "continue"}),
                                            "conditions go with continue_with_conditions, and only with it"),
            "exit without reason": (lambda: self.cli("review", "--decide", "exit", "--by", owner, "--quote", "Exit.",
                                                     "--at", self.first["decided_at"]),
                                    "exit needs --reason normal or --reason adverse"),
        }
        for name, (call, message) in cases.items():
            with self.subTest(case=name):
                result = call()
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, f"VR-0001: not recorded: {message}\n")
                self.assertEqual(ticket_path("VR-0001", self.tickets_dir).read_bytes(), ticket_bytes)
                self.assertEqual(audit_path("VR-0001", self.runs_dir).read_bytes(), audit_bytes)

    def test_a_newer_evidence_record_clears_the_expired_trigger(self):
        recorded = self.cli(
            "vendor_record", "--by", self.sample["vendor_record"]["by"], "--at", "2027-01-03T09:00:00-08:00",
            "--evidence", "SOC 2 Type II report", "2027-01-02", "2028-01-02",
        )
        self.assertEqual(recorded.returncode, 0, recorded.stdout + recorded.stderr)
        opened = self.check(self.first)
        self.assertEqual(opened.returncode, 0, opened.stdout + opened.stderr)
        self.assertNotIn("evidence expired: SOC 2 Type II report", opened.stdout)
        same = [item for item in read_ticket("VR-0001", self.tickets_dir)["evidence"]
                if item["item"] == "SOC 2 Type II report"]
        self.assertEqual(len(same), 2)

    def test_an_unauthorized_person_cannot_hide_expired_evidence(self):
        ticket = read_ticket("VR-0001", self.tickets_dir)
        ticket.pop("contract", None)
        ticket.pop("subprocessors", None)
        ticket["access"] = []
        ticket["evidence"] = [item for item in ticket["evidence"] if item["item"] == "SOC 2 Type II report"]
        write_ticket(ticket, "VR-0001", self.tickets_dir)
        opened = self.cli("review", "--check", "--at", "2026-12-31T12:00:00-08:00")
        self.assertEqual(opened.returncode, 0, opened.stdout + opened.stderr)
        self.assertIn("evidence expired: SOC 2 Type II report on 2026-12-31", opened.stdout)
        owner = self.sample["expected"]["intake"]["fields"]["business_owner"]["value"]
        before_ticket = ticket_path("VR-0001", self.tickets_dir).read_bytes()
        before_audit = audit_path("VR-0001", self.runs_dir).read_bytes()
        refused = self.cli(
            "vendor_record", "--by", "Mallory Jones", "--at", "2026-12-31T13:00:00-08:00",
            "--evidence", "SOC 2 Type II report", "2026-12-30", "2099-12-31",
        )
        self.assertEqual(refused.returncode, 1)
        self.assertEqual(refused.stdout, "VR-0001: not recorded: only the business owner "
                         f"({owner}) can record evidence\n")
        self.assertEqual(ticket_path("VR-0001", self.tickets_dir).read_bytes(), before_ticket)
        self.assertEqual(audit_path("VR-0001", self.runs_dir).read_bytes(), before_audit)
        decided = self.cli(
            "review", "--decide", "continue", "--by", self.sample["vendor_record"]["by"],
            "--quote", "The report is still expired.", "--at", "2026-12-31T12:30:00-08:00",
        )
        self.assertEqual(decided.returncode, 0, decided.stdout + decided.stderr)
        again = self.cli("review", "--check", "--at", "2027-01-02T09:00:00-08:00")
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertIn("evidence expired: SOC 2 Type II report on 2026-12-31", again.stdout)
        self.assertNotIn("no review due", again.stdout)

    def test_a_future_decision_does_not_push_the_next_review_out(self):
        self.assertEqual(self.check(self.first).returncode, 0)
        decided = self.decide(self.first, **{"--at": "2099-01-01T00:00:00-08:00"})
        self.assertEqual(decided.returncode, 0, decided.stdout + decided.stderr)
        self.assertIn("next review 2028-10-09", decided.stdout)
        self.assertNotIn("2100", decided.stdout)

    def test_due_list_reads_and_writes_nothing(self):
        before_ticket = ticket_path("VR-0001", self.tickets_dir).read_bytes()
        before_audit = audit_path("VR-0001", self.runs_dir).read_bytes()
        result = subprocess.run(
            [sys.executable, "-m", "scripts.review", "--due", "--at", "2027-10-09T09:00:00-08:00",
             "--tickets-dir", str(self.tickets_dir)],
            cwd=REPO_ROOT, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "due reviews and open exits: 1\nVR-0001 review due 2027-10-09\n")
        self.assertEqual(ticket_path("VR-0001", self.tickets_dir).read_bytes(), before_ticket)
        self.assertEqual(audit_path("VR-0001", self.runs_dir).read_bytes(), before_audit)

    def test_missing_owner_refuses_the_decision(self):
        self.assertEqual(self.check(self.first).returncode, 0)
        ticket = read_ticket("VR-0001", self.tickets_dir)
        ticket["intake"]["business_owner"]["value"] = ""
        write_ticket(ticket, "VR-0001", self.tickets_dir)
        result = self.decide(self.first)
        self.assertEqual(result.stdout, "VR-0001: not recorded: no business owner on this ticket; record one first\n")
        self.assertNotIn("KeyError", result.stdout + result.stderr)

    def test_rejected_vendor_is_not_reviewed(self):
        ticket = read_ticket("VR-0001", self.tickets_dir)
        ticket["final_decision"] = "rejected"
        write_ticket(ticket, "VR-0001", self.tickets_dir)
        self.assertEqual(self.check(self.first).stdout,
                         "VR-0001: not recorded: only an approved, closed ticket is reviewed\n")


class ScheduleTest(unittest.TestCase):
    def test_review_months_follow_tier(self):
        config = load_config()
        closed = {"closed_at": "2026-01-31T10:00:00-08:00"}
        self.assertEqual(next_review({**closed, "tier": {"tier": "low"}}, config), date(2028, 1, 31))
        self.assertEqual(next_review({**closed, "tier": {"tier": "high"}}, config), date(2027, 1, 31))
        self.assertEqual(next_review(closed, config), date(2027, 1, 31))
        self.assertEqual(add_months(date(2027, 1, 31), 1), date(2027, 2, 28))
        late = {**closed, "reviews": [{"decision": "continue", "decided_at": "2027-02-15T09:00:00-08:00"}]}
        self.assertEqual(next_review(late, config), date(2028, 2, 15))
        pushed = {**closed, "reviews": [{"decision": "continue", "decided_at": "2099-01-01T00:00:00-08:00"}]}
        self.assertEqual(next_review(pushed, config), date(2028, 1, 31))

    def test_removed_subprocessor_and_renewal_lead(self):
        config = load_config()
        ticket = {"closed_at": "2026-10-09T11:25:00-07:00", "subprocessors": ["AWS", "Twilio"],
                  "contract": {"term_end": "2027-01-31", "notice_days": 30}}
        self.assertEqual(triggers(ticket, date(2026, 12, 1), config, ["AWS"]),
                         ["sub-processor list changed: removed Twilio"])
        self.assertEqual(triggers(ticket, date(2026, 12, 2), config),
                         ["renewal notice window: notice due 2027-01-01, term ends 2027-01-31"])


if __name__ == "__main__":
    unittest.main()
