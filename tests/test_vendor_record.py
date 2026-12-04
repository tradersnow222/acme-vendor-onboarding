import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.samples import load_sample
from scripts.status import audit_path, build_status, format_status, read_audit
from scripts.ticket import create_ticket, read_ticket, ticket_path
from scripts.write_back import write_ticket

REPO_ROOT = Path(__file__).resolve().parent.parent


class VendorRecordTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tickets_dir = Path(self.tmp.name) / "tickets"
        self.runs_dir = Path(self.tmp.name) / "runs"
        self.sample = load_sample("zendesk")
        self.record = self.sample["vendor_record"]
        ticket = create_ticket("VR-0001", self.sample["expected"]["intake"]["fields"], self.tickets_dir)
        ticket.update(created_at=self.sample["messages"][0]["time"],
                      closed_at=self.sample["expected"]["status"]["decided_at"],
                      final_decision=self.sample["expected"]["status"]["decision"])
        write_ticket(ticket, "VR-0001", self.tickets_dir)

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args, by=None):
        return subprocess.run(
            [sys.executable, "-m", "scripts.vendor_record", "--ticket", "VR-0001",
             "--tickets-dir", str(self.tickets_dir), "--runs-dir", str(self.runs_dir),
             "--by", by or self.record["by"], "--at", self.record["at"], *args],
            cwd=REPO_ROOT, capture_output=True, text=True,
        )

    def sample_args(self):
        args = []
        for kind, name in self.record["access"]:
            args += ["--access", kind, name]
        for item in self.record["evidence"]:
            args += ["--evidence", *item]
        return args + ["--contract", *self.record["contract"]]

    def test_records_access_evidence_and_contract_from_sample(self):
        result = self.run_cli(*self.sample_args())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.splitlines(), [
            "VR-0001: access granted sso_app: Zendesk SAML app in Acme Okta",
            "VR-0001: access granted oauth_scope: read",
            "VR-0001: access granted oauth_scope: write",
            "VR-0001: access granted api_key: acme-support-sync token",
            "VR-0001: access granted integration: Slack for Zendesk",
            "VR-0001: evidence SOC 2 Type II report: dated 2025-12-31, expires 2026-12-31",
            "VR-0001: evidence Penetration test summary: dated 2026-03-15, expires 2027-03-15",
            "VR-0001: contract term ends 2027-01-31, notice 30 days",
        ])
        ticket = read_ticket("VR-0001", self.tickets_dir)
        self.assertEqual([[a["kind"], a["name"]] for a in ticket["access"]], self.record["access"])
        self.assertEqual({a["by"] for a in ticket["access"]}, {self.record["by"]})
        self.assertEqual([[e["item"], e["dated"], e["expires"]] for e in ticket["evidence"]], self.record["evidence"])
        self.assertEqual(ticket["contract"]["term_end"], "2027-01-31")
        self.assertEqual(ticket["contract"]["notice_days"], 30)
        rows = read_audit("VR-0001", self.runs_dir)
        self.assertEqual([r["step"] for r in rows], ["Access granted"] * 5 + ["Evidence"] * 2 + ["Contract"])
        self.assertEqual({(r["actor_type"], r["actor"]) for r in rows}, {("person", self.record["by"])})

        lines = format_status("VR-0001", build_status(ticket, rows, "2027-01-04T09:00:00-08:00")).splitlines()
        self.assertIn("access: sso_app Zendesk SAML app in Acme Okta; oauth_scope read; oauth_scope write; "
                      "api_key acme-support-sync token; integration Slack for Zendesk", lines)
        self.assertIn("evidence: SOC 2 Type II report dated 2025-12-31, expires 2026-12-31 (expired)", lines)
        self.assertIn("evidence: Penetration test summary dated 2026-03-15, expires 2027-03-15", lines)
        self.assertIn("contract: term ends 2027-01-31, notice 30 days", lines)

    def test_refusals_leave_ticket_and_audit_unchanged(self):
        self.assertEqual(self.run_cli("--contract", *self.record["contract"]).returncode, 0)
        ticket_bytes = ticket_path("VR-0001", self.tickets_dir).read_bytes()
        audit_bytes = audit_path("VR-0001", self.runs_dir).read_bytes()
        cases = {
            "bot recorder": ((["--access", "oauth_scope", "read"]), "Acme bot",
                             "not a named person: 'Acme bot'"),
            "unknown kind": ((["--access", "password", "admin"]), None,
                             "access kind must be one of sso_app, oauth_scope, api_key, integration: 'password'"),
            "key value": ((["--access", "api_key", "zd_live_8f3K2pQ9xLm4Rt7Vb1Nc6Ys0"]), None,
                          "record the API key's name, never the key itself"),
            "expiry before date": ((["--evidence", "SOC 2 Type II report", "2025-12-31", "2025-06-30"]), None,
                                   "SOC 2 Type II report expires 2025-06-30, not after its date 2025-12-31"),
            "notice days": ((["--contract", "2027-01-31", "thirty"]), None,
                            "notice days must be a whole number: 'thirty'"),
        }
        for name, (args, by, message) in cases.items():
            with self.subTest(case=name):
                result = self.run_cli(*args, by=by)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, f"VR-0001: not recorded: {message}\n")
                self.assertEqual(ticket_path("VR-0001", self.tickets_dir).read_bytes(), ticket_bytes)
                self.assertEqual(audit_path("VR-0001", self.runs_dir).read_bytes(), audit_bytes)

    def test_access_needs_an_approved_closed_ticket(self):
        for state in ({"closed_at": None, "final_decision": None},
                      {"closed_at": "2026-10-09T11:25:00-07:00", "final_decision": "rejected"}):
            with self.subTest(state=state):
                ticket = read_ticket("VR-0001", self.tickets_dir)
                ticket.update(state)
                write_ticket(ticket, "VR-0001", self.tickets_dir)
                result = self.run_cli("--access", "oauth_scope", "read")
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout,
                                 "VR-0001: not recorded: access can only be recorded on an approved, closed ticket\n")
                self.assertNotIn("access", read_ticket("VR-0001", self.tickets_dir))

    def test_recording_the_same_access_twice_does_not_duplicate_it(self):
        first = self.run_cli("--access", "oauth_scope", "read", "--access", "oauth_scope", "read")
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertEqual(first.stdout.count("access granted"), 1)
        self.assertEqual(len(read_ticket("VR-0001", self.tickets_dir)["access"]), 1)
        rows = len(read_audit("VR-0001", self.runs_dir))
        again = self.run_cli("--access", "oauth_scope", "read")
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertEqual(again.stdout, "VR-0001: already recorded\n")
        self.assertEqual(len(read_ticket("VR-0001", self.tickets_dir)["access"]), 1)
        self.assertEqual(len(read_audit("VR-0001", self.runs_dir)), rows)

    def test_only_the_owner_replaces_the_contract_or_the_subprocessor_list(self):
        owner = self.sample["expected"]["intake"]["fields"]["business_owner"]["value"]
        before = ticket_path("VR-0001", self.tickets_dir).read_bytes()
        contract = self.run_cli("--contract", "2028-06-30", "15", by="Lena Hoffmann [SYNTHESIZED]")
        self.assertEqual(contract.stdout, "VR-0001: not recorded: only the business owner "
                         f"({owner}) can replace the contract term\n")
        listed = self.run_cli("--subprocessor", "AWS", by="Random Person")
        self.assertEqual(listed.stdout, "VR-0001: not recorded: only the business owner "
                         f"({owner}) can replace the sub-processor list\n")
        self.assertEqual(ticket_path("VR-0001", self.tickets_dir).read_bytes(), before)
        self.assertFalse(audit_path("VR-0001", self.runs_dir).exists())


if __name__ == "__main__":
    unittest.main()
