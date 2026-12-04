import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.approvals import load_config
from scripts.offboard import build_items
from scripts.samples import load_sample
from scripts.status import audit_path, build_status, format_status, read_audit
from scripts.ticket import create_ticket, read_ticket, ticket_path
from scripts.write_back import write_ticket

REPO_ROOT = Path(__file__).resolve().parent.parent


class OffboardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tickets_dir = Path(self.tmp.name) / "tickets"
        self.runs_dir = Path(self.tmp.name) / "runs"
        self.sample = load_sample("zendesk")
        self.case = self.sample["exit_case"]
        ticket = create_ticket("VR-0001", self.sample["expected"]["intake"]["fields"], self.tickets_dir)
        ticket.update(created_at=self.sample["messages"][0]["time"],
                      closed_at=self.sample["expected"]["status"]["decided_at"],
                      final_decision=self.sample["expected"]["status"]["decision"])
        write_ticket(ticket, "VR-0001", self.tickets_dir)
        record = self.sample["vendor_record"]
        args = ["--by", record["by"], "--at", record["at"], "--contract", *record["contract"]]
        for kind, name in record["access"]:
            args += ["--access", kind, name]
        self.assertEqual(self.cli("vendor_record", *args).returncode, 0)

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, module, *args):
        return subprocess.run(
            [sys.executable, "-m", f"scripts.{module}", "--ticket", "VR-0001",
             "--tickets-dir", str(self.tickets_dir), "--runs-dir", str(self.runs_dir), *args],
            cwd=REPO_ROOT, capture_output=True, text=True,
        )

    def offboard(self, *args):
        return self.cli("offboard", *args)

    def open_case(self):
        return self.offboard("--open", "--reason", self.case["reason"], "--note", self.case["note"],
                             "--quote", self.sample["reviews"][1]["quote"],
                             "--by", self.case["opened_by"], "--at", self.case["opened_at"])

    def done(self, number):
        return self.offboard("--done", str(number), "--proof", self.case["proofs"][number - 1],
                             "--by", self.case["proof_by"], "--at", self.case["proved_at"])

    def sign(self):
        return self.offboard("--sign", "--by", self.case["signer"], "--quote", self.case["quote"],
                             "--at", self.case["signed_at"])

    def close(self):
        return self.offboard("--close", "--at", self.case["signed_at"])

    def test_exit_case_stays_open_until_proof_and_sign_off(self):
        opened = self.open_case()
        self.assertEqual(opened.returncode, 0, opened.stdout + opened.stderr)
        self.assertEqual(opened.stdout.splitlines()[0], "VR-0001 exit (adverse, tier medium): open")
        self.assertEqual(read_ticket("VR-0001", self.tickets_dir)["exit"]["opened_quote"],
                         self.sample["reviews"][1]["quote"])
        checklist = [line.split("] ", 1)[1] for line in opened.stdout.splitlines()[1:-1]]
        self.assertEqual(checklist, self.case["expected_checklist"])

        every = ", ".join(str(n) for n in range(1, 12))
        self.assertEqual(self.close().stdout,
                         f"VR-0001: not recorded: cannot close exit: no proof for item {every}; no named sign-off\n")
        self.assertEqual(self.sign().stdout, f"VR-0001: not recorded: cannot sign, no proof for item {every}\n")
        for number in range(1, 11):
            self.assertEqual(self.done(number).returncode, 0)
        self.assertEqual(self.close().stdout,
                         "VR-0001: not recorded: cannot close exit: no proof for item 11; no named sign-off\n")
        self.assertEqual(self.done(11).returncode, 0)
        self.assertEqual(self.close().stdout, "VR-0001: not recorded: cannot close exit: no named sign-off\n")
        self.assertEqual(self.sign().returncode, 0)

        closed = self.close()
        self.assertEqual(closed.returncode, 0, closed.stdout)
        self.assertEqual(closed.stdout.splitlines()[0],
                         f"VR-0001 exit (adverse, tier medium): closed at {self.case['signed_at']}")
        self.assertEqual(closed.stdout.splitlines()[-1],
                         f"sign-off: {self.case['signer']} at {self.case['signed_at']}")
        self.assertEqual(self.close().stdout,
                         f"VR-0001: not recorded: exit case closed at {self.case['signed_at']}\n")

        ticket = read_ticket("VR-0001", self.tickets_dir)
        self.assertEqual([item["proof"] for item in ticket["exit"]["items"]], self.case["proofs"])
        rows = read_audit("VR-0001", self.runs_dir)
        steps = [row["step"] for row in rows if row["step"].startswith("Exit")]
        self.assertEqual(steps, ["Exit opened"] + ["Exit item"] * 11 + ["Exit sign-off", "Exit closed"])
        self.assertEqual(rows[-1]["outcome"], f"closed; 11 items with proof; signed by {self.case['signer']}")
        self.assertEqual(rows[-2]["actor"], self.case["signer"])
        self.assertIn(f"exit: closed at {self.case['signed_at']} (adverse), signed by {self.case['signer']}",
                      format_status("VR-0001", build_status(ticket, rows, self.case["signed_at"])).splitlines())

    def prove_all_and_sign(self):
        self.open_case()
        for number in range(1, len(self.case["proofs"]) + 1):
            self.done(number)
        self.assertEqual(self.sign().returncode, 0)

    def add_late_access(self):
        late = self.case["late_access"]
        return self.cli("vendor_record", "--by", late["by"], "--at", late["at"], "--access", *late["access"])

    def test_access_recorded_during_exit_adds_revoke_item_and_clears_sign_off(self):
        self.prove_all_and_sign()
        late = self.case["late_access"]
        added = self.add_late_access()
        self.assertEqual(added.returncode, 0, added.stdout + added.stderr)
        self.assertEqual(added.stdout.splitlines(), [
            "VR-0001: access granted integration: Zendesk app for Salesforce",
            "VR-0001: exit checklist item 12 added: Revoke integration Zendesk app for Salesforce; "
            f"sign-off by {self.case['signer']} cleared",
        ])
        shown = self.offboard().stdout.splitlines()
        self.assertEqual(shown[-2:], ["12. [ ] Revoke integration Zendesk app for Salesforce", "sign-off: none"])
        self.assertEqual(self.close().stdout, "VR-0001: not recorded: cannot close exit: no proof for item 12; "
                                              "no named sign-off\n")
        self.offboard("--done", "12", "--proof", late["proof"], "--by", self.case["proof_by"],
                      "--at", late["proved_at"])
        self.assertEqual(self.close().stdout, "VR-0001: not recorded: cannot close exit: no named sign-off\n")
        self.offboard("--sign", "--by", self.case["signer"], "--quote", self.case["quote"], "--at", late["signed_at"])
        closed = self.offboard("--close", "--at", late["signed_at"])
        self.assertEqual(closed.returncode, 0, closed.stdout)
        self.assertEqual(closed.stdout.splitlines()[-1], f"sign-off: {self.case['signer']} at {late['signed_at']}")
        self.assertEqual([r["step"] for r in read_audit("VR-0001", self.runs_dir)[-5:]],
                         ["Access granted", "Exit checklist", "Exit item", "Exit sign-off", "Exit closed"])

    def test_access_is_refused_after_exit_closes(self):
        self.prove_all_and_sign()
        self.assertEqual(self.close().returncode, 0)
        ticket_bytes = ticket_path("VR-0001", self.tickets_dir).read_bytes()
        refused = self.add_late_access()
        self.assertEqual(refused.returncode, 1)
        self.assertEqual(refused.stdout, f"VR-0001: not recorded: exit case closed at {self.case['signed_at']}; "
                                         "no new access can be recorded\n")
        self.assertEqual(ticket_path("VR-0001", self.tickets_dir).read_bytes(), ticket_bytes)

    def test_proof_changed_after_sign_off_needs_a_new_sign_off(self):
        self.prove_all_and_sign()
        replaced = self.case["replaced_proof"]
        changed = self.offboard("--done", str(replaced["item"]), "--proof", replaced["proof"],
                                "--by", self.case["proof_by"], "--at", replaced["at"])
        self.assertEqual(changed.returncode, 0, changed.stdout)
        self.assertEqual(changed.stdout.splitlines()[-1], "sign-off: none")
        self.assertTrue(read_audit("VR-0001", self.runs_dir)[-1]["outcome"].endswith(
            f"{replaced['proof']}; sign-off by {self.case['signer']} cleared"))
        self.assertEqual(self.close().stdout, "VR-0001: not recorded: cannot close exit: no named sign-off\n")
        self.offboard("--sign", "--by", self.case["signer"], "--quote", self.case["quote"],
                      "--at", self.case["final_signed_at"])
        closed = self.offboard("--close", "--at", self.case["final_signed_at"])
        self.assertEqual(closed.returncode, 0, closed.stdout)
        self.assertEqual(closed.stdout.splitlines()[-1],
                         f"sign-off: {self.case['signer']} at {self.case['final_signed_at']}")
        self.assertIn(f'"{replaced["proof"]}"', closed.stdout)

    def test_close_refuses_a_sign_off_over_a_different_checklist(self):
        self.prove_all_and_sign()
        ticket = read_ticket("VR-0001", self.tickets_dir)
        ticket["exit"]["items"][0]["proof"] = "edited by hand"
        write_ticket(ticket, "VR-0001", self.tickets_dir)
        self.assertEqual(self.close().stdout, "VR-0001: not recorded: cannot close exit: checklist changed after "
                                              f"the sign-off by {self.case['signer']}; sign again\n")

    def test_status_counts_open_items(self):
        self.open_case()
        self.done(1)
        ticket = read_ticket("VR-0001", self.tickets_dir)
        lines = format_status("VR-0001", build_status(ticket, read_audit("VR-0001", self.runs_dir),
                                                      self.case["proved_at"])).splitlines()
        self.assertEqual(lines[-1], "exit: open (adverse), 1 of 11 items with proof, sign-off: none")

    def test_checklist_by_tier(self):
        config = load_config()
        bare = {"intake": {}}
        self.assertEqual([i["task"] for i in build_items(bare, "normal", "low", config)], [
            "Confirm no access was granted", "Return or delete the vendor's copy of our data", "Log contract notice",
        ])
        high = [i["task"] for i in build_items(bare, "normal", "high", config)]
        self.assertEqual(high[3:], config["lifecycle"]["offboarding_by_tier"]["high"])
        self.assertEqual(len(build_items(bare, "adverse", "high", config)), len(high) + 2)

    def test_refusals_leave_ticket_and_audit_unchanged(self):
        self.assertEqual(self.open_case().returncode, 0)
        ticket_bytes = ticket_path("VR-0001", self.tickets_dir).read_bytes()
        audit_bytes = audit_path("VR-0001", self.runs_dir).read_bytes()
        cases = {
            "second open": (["--open", "--reason", "normal", "--by", self.case["opened_by"]],
                            f"exit case already opened at {self.case['opened_at']}"),
            "bot proof": (["--done", "1", "--proof", "done", "--by", "Acme bot"], "not a named person: 'Acme bot'"),
            "blank proof": (["--done", "1", "--proof", " ", "--by", self.case["proof_by"]], "proof is required"),
            "no such item": (["--done", "12", "--proof", "x", "--by", self.case["proof_by"]],
                             "no item 12; items are 1 to 11"),
            "agent sign-off": (["--sign", "--by", "Research agent", "--quote", "ok"],
                               "not a named person: 'Research agent'"),
        }
        for name, (args, message) in cases.items():
            with self.subTest(case=name):
                result = self.offboard(*args, "--at", self.case["proved_at"])
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, f"VR-0001: not recorded: {message}\n")
                self.assertEqual(ticket_path("VR-0001", self.tickets_dir).read_bytes(), ticket_bytes)
                self.assertEqual(audit_path("VR-0001", self.runs_dir).read_bytes(), audit_bytes)

    def test_only_the_business_owner_can_open_an_exit(self):
        ticket_bytes = ticket_path("VR-0001", self.tickets_dir).read_bytes()
        audit_bytes = audit_path("VR-0001", self.runs_dir).read_bytes()
        owner = self.sample["expected"]["intake"]["fields"]["business_owner"]["value"]
        refused = self.offboard("--open", "--reason", "normal", "--by", "Random Person", "--at", self.case["opened_at"])
        self.assertEqual(refused.returncode, 1)
        self.assertEqual(refused.stdout, f"VR-0001: not recorded: only the business owner ({owner}) can open an exit\n")
        self.assertEqual(ticket_path("VR-0001", self.tickets_dir).read_bytes(), ticket_bytes)
        self.assertEqual(audit_path("VR-0001", self.runs_dir).read_bytes(), audit_bytes)
        self.assertNotIn("exit", read_ticket("VR-0001", self.tickets_dir))

    def test_only_an_approved_vendor_can_exit(self):
        ticket = read_ticket("VR-0001", self.tickets_dir)
        ticket["final_decision"] = "rejected"
        write_ticket(ticket, "VR-0001", self.tickets_dir)
        result = self.open_case()
        self.assertEqual(result.stdout, "VR-0001: not recorded: only an approved, closed ticket can exit\n")
        self.assertNotIn("exit", read_ticket("VR-0001", self.tickets_dir))

    def test_a_blank_quote_and_a_missing_owner_do_not_open_an_exit(self):
        blank = self.offboard("--open", "--reason", "normal", "--quote", "   ",
                              "--by", self.case["opened_by"], "--at", self.case["opened_at"])
        self.assertEqual(blank.stdout, "VR-0001: not recorded: the owner's exact words are required\n")
        ticket = read_ticket("VR-0001", self.tickets_dir)
        ticket["intake"]["business_owner"]["value"] = " "
        write_ticket(ticket, "VR-0001", self.tickets_dir)
        missing = self.open_case()
        self.assertEqual(missing.stdout, "VR-0001: not recorded: no business owner on this ticket; record one first\n")
        self.assertNotIn("KeyError", missing.stdout + missing.stderr)
        self.assertNotIn("exit", read_ticket("VR-0001", self.tickets_dir))

    def test_proof_and_sign_off_reject_bots_placeholders_strangers_and_the_sole_prover(self):
        self.assertEqual(self.open_case().returncode, 0)
        grok = self.offboard("--done", "1", "--proof", "Okta admin log", "--by", "Grok",
                             "--at", self.case["proved_at"])
        self.assertEqual(grok.stdout, "VR-0001: not recorded: not a named person: 'Grok'\n")
        placeholder = self.offboard("--done", "1", "--proof", ".", "--by", self.case["proof_by"],
                                    "--at", self.case["proved_at"])
        self.assertEqual(placeholder.stdout, "VR-0001: not recorded: proof needs a real record, not a placeholder\n")
        stranger = self.offboard("--done", "1", "--proof", "Okta admin log", "--by", "Random Person",
                                 "--at", self.case["proved_at"])
        self.assertEqual(stranger.stdout,
                         "VR-0001: not recorded: not a person who can record exit proof: Random Person\n")
        self.assertIsNone(read_ticket("VR-0001", self.tickets_dir)["exit"]["items"][0]["proof"])
        early = self.offboard("--done", "1", "--proof", self.case["proofs"][0], "--by", self.case["proof_by"],
                              "--at", "2026-11-01T10:00:00-08:00")
        self.assertIn("before the last recorded time", early.stdout)
        for number in range(1, 12):
            self.assertEqual(self.done(number).returncode, 0)
        words = self.offboard("--sign", "--by", self.case["signer"], "--quote", ".", "--at", self.case["signed_at"])
        self.assertEqual(words.stdout, "VR-0001: not recorded: sign-off needs the signer's exact words\n")
        config = load_config()
        role = config["lifecycle"]["exit_signoff_role"]
        other = self.offboard("--sign", "--by", "Random Person", "--quote", self.case["quote"],
                              "--at", self.case["signed_at"])
        self.assertEqual(other.stdout, "VR-0001: not recorded: exit sign-off must be the "
                         f"{role} approver ({config['approvers'][role]})\n")
        ticket = read_ticket("VR-0001", self.tickets_dir)
        for item in ticket["exit"]["items"]:
            item["by"] = self.case["signer"]
        write_ticket(ticket, "VR-0001", self.tickets_dir)
        sole = self.offboard("--sign", "--by", self.case["signer"], "--quote", self.case["quote"],
                             "--at", self.case["signed_at"])
        self.assertEqual(sole.stdout, "VR-0001: not recorded: the person who recorded every proof cannot also sign\n")
        self.assertIsNone(read_ticket("VR-0001", self.tickets_dir)["exit"]["signed_off"])


if __name__ == "__main__":
    unittest.main()
