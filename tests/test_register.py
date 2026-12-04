import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.samples import load_sample
from scripts.ticket import create_ticket, read_ticket
from scripts.write_back import write_ticket

REPO_ROOT = Path(__file__).resolve().parent.parent
FIGMA = "VR-0002 Figma, Inc.: tier medium, owner Marcus Bell [SYNTHESIZED], Product Design Lead, next review "


class RegisterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, name, **fields):
        sample = load_sample(name)
        ticket = create_ticket(sample["request_id"], sample["expected"]["intake"]["fields"], self.dir)
        ticket.update({"closed_at": sample["expected"]["status"]["decided_at"],
                       "final_decision": sample["expected"]["status"]["decision"], **fields})
        write_ticket(ticket, sample["request_id"], self.dir)

    def register(self):
        return subprocess.run([sys.executable, "-m", "scripts.register", "--tickets-dir", str(self.dir)],
                              cwd=REPO_ROOT, capture_output=True, text=True).stdout.splitlines()

    def test_lists_approved_vendors_with_their_state(self):
        self.add("figma", contract={"term_end": "2028-01-24", "notice_days": 60})
        self.add("otter")
        self.add("asana", closed_at=None, final_decision=None)
        self.assertEqual(self.register(), [
            "Acme vendor register: 1 approved vendor(s)",
            FIGMA + "2027-10-09, renewal 2028-01-24 (notice by 2027-11-25), active",
        ])
        ticket = read_ticket("VR-0002", self.dir)
        ticket["reviews"] = [{"opened_at": "2027-10-12T09:00:00-07:00", "decision": None}]
        write_ticket(ticket, "VR-0002", self.dir)
        self.assertTrue(self.register()[1].endswith(", review open"))
        ticket["exit"] = {"opened_at": "2027-10-13T09:00:00-07:00", "closed_at": None}
        write_ticket(ticket, "VR-0002", self.dir)
        self.assertEqual(self.register()[1], FIGMA + "-, renewal 2028-01-24 (notice by 2027-11-25), exiting")
        ticket["exit"]["closed_at"] = "2027-10-20T09:00:00-07:00"
        write_ticket(ticket, "VR-0002", self.dir)
        self.assertEqual(self.register(), ["Acme vendor register: 0 approved vendor(s)"])

    def test_a_missing_owner_is_skipped(self):
        self.add("figma")
        ticket = read_ticket("VR-0002", self.dir)
        ticket["intake"]["business_owner"]["value"] = ""
        write_ticket(ticket, "VR-0002", self.dir)
        result = subprocess.run([sys.executable, "-m", "scripts.register", "--tickets-dir", str(self.dir)],
                                cwd=REPO_ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("VR-0002 has no business owner; skipped", result.stderr)
        self.assertNotIn("KeyError", result.stderr)
        self.assertEqual(result.stdout, "Acme vendor register: 0 approved vendor(s)\n")


if __name__ == "__main__":
    unittest.main()
