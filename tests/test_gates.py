import fcntl
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.samples import load_sample
from scripts.sensitive import SensitiveDataError
from scripts.status import audit_path, read_audit
from scripts.ticket import create_ticket, read_ticket, ticket_path
from scripts.write_back import commit_ticket_and_audit, write_ticket

REPO_ROOT = Path(__file__).resolve().parent.parent


class CommitOrderTest(unittest.TestCase):
    def test_a_refused_audit_row_leaves_the_ticket_bytes_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            tickets = Path(tmp) / "tickets"
            runs = Path(tmp) / "runs"
            sample = load_sample("figma")
            create_ticket("VR-0002", sample["expected"]["intake"]["fields"], tickets)
            path = ticket_path("VR-0002", tickets)
            before = path.read_bytes()
            ticket = read_ticket("VR-0002", tickets)
            ticket["counts"]["nudges"] = 1
            row = {
                "step": "Approval", "actor_type": "person", "actor": "Priya Shah [SYNTHESIZED]",
                "timestamp_pt": "2026-10-09T14:50:00-07:00", "outcome": "EIN 12-3456789 on file",
                "data_label": "SYNTHESIZED",
            }
            with self.assertRaises(SensitiveDataError):
                commit_ticket_and_audit("VR-0002", ticket, [row], tickets, runs)
            self.assertEqual(path.read_bytes(), before)
            self.assertFalse(audit_path("VR-0002", runs).exists())
            bad = {**row, "outcome": "approved", "actor_type": "nope"}
            with self.assertRaises(ValueError):
                commit_ticket_and_audit("VR-0002", ticket, [bad], tickets, runs)
            self.assertEqual(path.read_bytes(), before)
            self.assertFalse(audit_path("VR-0002", runs).exists())


class AuditLabelTest(unittest.TestCase):
    def test_the_data_label_comes_from_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root / "company.json"
            config.write_text(json.dumps({
                "people_label": "[PUBLIC]", "company_name": "Northwind Goods",
                "approvers": {}, "lifecycle": {},
            }))
            tickets = root / "tickets"
            runs = root / "runs"
            sample = load_sample("zendesk")
            ticket = create_ticket("VR-0001", sample["expected"]["intake"]["fields"], tickets)
            ticket.update(closed_at=sample["expected"]["status"]["decided_at"],
                          final_decision=sample["expected"]["status"]["decision"])
            write_ticket(ticket, "VR-0001", tickets)
            env = os.environ.copy()
            env["VENDOR_MANAGEMENT_CONFIG"] = str(config)
            result = subprocess.run(
                [sys.executable, "-m", "scripts.vendor_record", "--ticket", "VR-0001",
                 "--tickets-dir", str(tickets), "--runs-dir", str(runs),
                 "--by", sample["vendor_record"]["by"], "--at", sample["vendor_record"]["at"],
                 "--access", "oauth_scope", "read"],
                cwd=REPO_ROOT, capture_output=True, text=True, env=env,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            row = read_audit("VR-0001", runs)[-1]
            self.assertEqual(row["data_label"], "PUBLIC")
            self.assertEqual(row["what_they_saw"], "oauth_scope read")
            self.assertEqual(row["could_be_done_by"], "business owner")


class LockTest(unittest.TestCase):
    def test_a_second_writer_waits_for_the_ticket_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            tickets = Path(tmp) / "tickets"
            runs = Path(tmp) / "runs"
            sample = load_sample("figma")
            create_ticket("VR-0002", sample["expected"]["intake"]["fields"], tickets)
            lock_path = tickets / "VR-0002.lock"
            handle = open(lock_path, "a+")
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            proc = subprocess.Popen(
                [sys.executable, "-m", "scripts.record_approval", "--ticket", "VR-0002",
                 "--tickets-dir", str(tickets), "--runs-dir", str(runs), "--role", "manager",
                 "--name", "Aisha Karim [SYNTHESIZED]", "--decision", "approved",
                 "--quote", "Approved for the pilot.", "--at", "2026-10-09T14:50:00-07:00"],
                cwd=REPO_ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
            try:
                proc.communicate(timeout=3)
                self.fail("the approval did not wait for the lock")
            except subprocess.TimeoutExpired:
                pass
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            handle.close()
            out, err = proc.communicate(timeout=10)
            self.assertEqual(proc.returncode, 1, out + err)
            self.assertIn("approver must be the routed manager", out)


if __name__ == "__main__":
    unittest.main()
