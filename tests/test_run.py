import csv
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.samples import list_samples, load_sample

REPO_ROOT = Path(__file__).resolve().parent.parent
TICKETS_DIR = REPO_ROOT / "tickets"
RUNS_DIR = REPO_ROOT / "runs"
MAKEFILE = REPO_ROOT / "Makefile"


def run_sample(*args, tmpdir):
    return subprocess.run(
        [sys.executable, "-m", "scripts.run", *args],
        cwd=REPO_ROOT, capture_output=True, text=True, env={**os.environ, "TMPDIR": tmpdir},
    )


class RunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tickets_before = sorted(TICKETS_DIR.iterdir())
        self.runs_before = sorted(RUNS_DIR.iterdir())

    def tearDown(self):
        self.tmp.cleanup()

    def test_trace_for_each_sample(self):
        pack_lines = {}
        for name in list_samples():
            pack = load_sample(name)["expected"]["pack"]
            pack_lines[name] = (
                f"5. [script] Pack check: PASS ({len(pack['rows'])} rows, {pack['check']['not_found']} not_found)"
            )
        want = {
            "zendesk": (
                "2. [script] Follow-up questions: round 1 asked target_start_date, touches_customer_data, "
                "business_owner; complete after 1 round(s)",
                pack_lines["zendesk"],
                "6. [script] Routing: VR-0001: route = manager, security",
                "7. [person] Approvals: waiting on manager Daniel Okafor [SYNTHESIZED], "
                "security Lena Hoffmann [SYNTHESIZED]",
                "waiting, days open 0.0, exceptions 3, steps 5 script, 1 model, 1 person",
            ),
            "figma": (
                "2. [script] Follow-up questions: none needed",
                pack_lines["figma"],
                "6. [script] Routing: VR-0002: route = manager",
                "7. [person] Approvals: waiting on manager Aisha Karim [SYNTHESIZED]",
                "waiting, days open 0.0, exceptions 0, steps 5 script, 1 model, 1 person",
            ),
            "asana": (
                "2. [script] Follow-up questions: round 1 asked business_owner; complete after 1 round(s)",
                pack_lines["asana"],
                "6. [script] Routing: VR-0003: route = manager",
                "7. [person] Approvals: waiting on manager Rachel Adeyemi [SYNTHESIZED]",
                "waiting, days open 0.0, exceptions 1, steps 5 script, 1 model, 1 person",
            ),
            "otter": (
                "2. [script] Follow-up questions: none needed",
                pack_lines["otter"],
                "6. [script] Routing: VR-0004: route = manager, security",
                "7. [person] Approvals: waiting on manager Marisol Vega [SYNTHESIZED], "
                "security Lena Hoffmann [SYNTHESIZED]",
                "waiting, days open 0.0, exceptions 2, steps 5 script, 1 model, 1 person",
            ),
        }
        self.assertEqual(sorted(want), sorted(list_samples()))
        for name, (followup_line, pack_line, route_line, approvals_line, counts) in want.items():
            with self.subTest(sample=name):
                sample = load_sample(name)
                request_id = sample["request_id"]
                result = run_sample(name, tmpdir=self.tmp.name)
                self.assertEqual(result.returncode, 0, result.stderr)
                lines = result.stdout.splitlines()
                self.assertEqual(len(lines), 10)
                self.assertEqual(lines[0], "1. [script] Intake check: complete")
                self.assertEqual(lines[1], followup_line)
                self.assertEqual(
                    lines[3],
                    f"4. [model] Research: dry run, nothing sent; "
                    f"live: python3 -m scripts.launch_research --ticket {request_id} --live",
                )
                self.assertEqual(lines[4], pack_line)
                self.assertEqual(lines[5], route_line)
                self.assertEqual(lines[6], approvals_line)

                ticket = Path(lines[2].removeprefix("3. [script] Ticket: wrote "))
                self.assertEqual(ticket.name, f"{request_id}.json")
                self.assertEqual(ticket.parent.parent, Path(self.tmp.name))
                self.assertTrue(ticket.parent.name.startswith("acme-tickets-"))
                self.assertTrue(ticket.is_file())

                prefix = f"8. [script] Status and audit: {counts}; audit "
                self.assertTrue(lines[7].startswith(prefix), lines[7])
                audit = Path(lines[7].removeprefix(prefix))
                self.assertEqual(audit.relative_to(self.tmp.name).parts[1:], (request_id, "audit.csv"))
                self.assertTrue(audit.parent.parent.name.startswith("acme-runs-"))
                with open(audit, newline="") as f:
                    rows = list(csv.DictReader(f))
                self.assertEqual(rows[0]["step"], "Request received")
                self.assertNotIn("Approval", [row["step"] for row in rows])

                dirs = f"--ticket {request_id} --tickets-dir {ticket.parent} --runs-dir {audit.parent.parent}"
                self.assertEqual(
                    lines[8],
                    f"next: python3 -m scripts.record_approval {dirs} "
                    f"--role <{'|'.join(sample['expected']['routing']['route'])}> --name \"<approver name>\" "
                    "--decision <approved|approved_with_conditions|rejected> --quote \"<their exact words>\"",
                )
                self.assertEqual(
                    lines[9],
                    f"then: python3 -m scripts.ticket --close {request_id} --dir {ticket.parent} "
                    f"--runs-dir {audit.parent.parent}",
                )
        self.assertEqual(sorted(TICKETS_DIR.iterdir()), self.tickets_before)
        self.assertEqual(sorted(RUNS_DIR.iterdir()), self.runs_before)

    def test_printed_commands_record_each_samples_real_decision(self):
        for name in list_samples():
            with self.subTest(sample=name):
                sample = load_sample(name)
                lines = run_sample(name, tmpdir=self.tmp.name).stdout.splitlines()
                record = shlex.split(lines[8].removeprefix("next: "))[:9]
                close = shlex.split(lines[9].removeprefix("then: "))
                for reply in sample["approver_replies"]:
                    recorded = subprocess.run(
                        [*record, "--role", reply["role"], "--name", reply["approver"],
                         "--decision", reply["decision"], "--quote", reply["note"] or reply["decision"],
                         "--at", reply["time"], *sum((["--condition", c] for c in reply["conditions"]), [])],
                        cwd=REPO_ROOT, capture_output=True, text=True,
                    )
                    self.assertEqual(recorded.returncode, 0, recorded.stdout + recorded.stderr)
                status = sample["expected"]["status"]
                closed = subprocess.run([*close, "--at", status["decided_at"]],
                                        cwd=REPO_ROOT, capture_output=True, text=True)
                self.assertEqual(closed.stdout.splitlines()[0],
                                 f"{sample['request_id']}: closed {status['decision']} at {status['decided_at']}")
                shown = subprocess.run(
                    [sys.executable, "-m", "scripts.status", *record[3:9], "--now", status["decided_at"]],
                    cwd=REPO_ROOT, capture_output=True, text=True,
                ).stdout.splitlines()
                self.assertEqual(shown[0], f"{sample['request_id']}: {status['decision']}")
                self.assertIn(f"days open: {status['days_open']}", shown)
                self.assertTrue(shown[len(sample["approver_replies"]) + 2].startswith(
                    f"exceptions: {status['exceptions']['total']} "))

    def test_missing_sample_prints_usage_and_fails(self):
        result = run_sample(tmpdir=self.tmp.name)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertEqual(
            result.stderr, "usage: make run SAMPLE=<zendesk|figma|asana|otter> [DIR=<folder>]   e.g. make run SAMPLE=zendesk\n"
        )


class MakefileTest(unittest.TestCase):
    def test_targets_call_real_scripts(self):
        makefile = MAKEFILE.read_text()
        self.assertNotIn("not built yet", makefile)
        want = {"validate": "intake_check", "route": "route", "research": "launch_research", "status": "status"}
        for target, module in want.items():
            with self.subTest(target=target):
                recipe = re.search(rf"^{target}:\n((?:\t.*\n)+)", makefile, re.M).group(1)
                self.assertIn(f"python3 -m scripts.{module} ", recipe)
                self.assertTrue((REPO_ROOT / "scripts" / f"{module}.py").is_file())
        audit = re.search(r"^audit:\n((?:\t.*\n)+)", makefile, re.M).group(1)
        self.assertIn("runs/$(TICKET)/audit.csv", audit)

    @unittest.skipUnless(shutil.which("make"), "make is not installed")
    def test_test_target_finds_tests_from_any_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            recipe = subprocess.run(["make", "-s", "-n", "-f", str(MAKEFILE), "test"],
                                    cwd=tmp, capture_output=True, text=True).stdout.strip()
            result = subprocess.run(f"{recipe} -k test_lists_all_samples", shell=True,
                                    cwd=tmp, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Ran 1 test", result.stderr)


if __name__ == "__main__":
    unittest.main()
