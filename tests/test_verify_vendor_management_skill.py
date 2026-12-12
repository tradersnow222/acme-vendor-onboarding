import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.lifecycle_check import Lifecycle, checks
from scripts.samples import list_samples, load_sample

REPO = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO / ".cursor" / "skills" / "verify-vendor-management"
SKILL = SKILL_DIR / "SKILL.md"
TICKETS_DIR = REPO / "tickets"
PATH_PATTERN = re.compile(r"(?:\.cursor|scripts|data|templates|config|tests)/[\w./-]*\w/?")
SECTIONS = ["Launch", "Doctor", "Drive", "Evidence", "Cleanup"]
FEATURE_H2S = ["Sub-features", "How to get to it (user POV)", "Driving it with make run", "Gotchas"]
STEP_LINE = re.compile(r"^[1-8]\. \[(script|model|person)\] ")


def end_state(text, label):
    return re.search(rf"^- {label}: (.+)$", text, re.M).group(1)


class VerifyVendorManagementSkillTest(unittest.TestCase):
    def setUp(self):
        self.text = SKILL.read_text()

    def test_frontmatter_and_length(self):
        frontmatter = self.text.split("---\n")[1]
        self.assertIn("name: verify-vendor-management\n", frontmatter)
        self.assertRegex(frontmatter, r"description: Prove .+ end to end from the command line.+ Use after any change and before a demo\.")
        self.assertLess(len(self.text.splitlines()), 60)

    def test_named_paths_exist(self):
        paths = set(PATH_PATTERN.findall(self.text))
        self.assertIn(".cursor/skills/verify-vendor-management/features/README.md", paths)
        self.assertIn("scripts/run.py", paths)
        for path in paths:
            self.assertTrue((REPO / path).exists(), path)

    def test_eval_count_matches_the_check(self):
        count = len(checks(Lifecycle("unused")))
        self.assertIn(f"lifecycle check: {count} of {count} PASS", self.text)

    def test_doctor_loop_covers_every_stage(self):
        loop = re.search(r"for m in (.+?); do", self.text).group(1).split()
        for module in ["need_vendor", "review", "usage_audit", "offboard", "offboard_run", "offboard_route",
                       "offboard_ticket", "offboard_approve", "offboard_teardown", "offboard_status"]:
            self.assertIn(module, loop)
        for module in loop:
            self.assertTrue((REPO / "scripts" / f"{module}.py").is_file(), module)

    def test_sections(self):
        headings = re.findall(r"^## (.+)$", self.text, re.M)
        self.assertEqual(headings, SECTIONS)

    def test_feature_files_match_samples(self):
        for name in list_samples():
            with self.subTest(sample=name):
                text = (SKILL_DIR / "features" / f"{name}.md").read_text()
                expected = load_sample(name)["expected"]
                self.assertEqual(re.findall(r"^## (.+)$", text, re.M), FEATURE_H2S)
                self.assertEqual(end_state(text, "Route"), ", ".join(expected["routing"]["route"]))
                self.assertEqual(end_state(text, "Decision"), expected["status"]["decision"])
                self.assertEqual(end_state(text, "Days open"), str(expected["status"]["days_open"]))

    def test_dry_run_for_each_sample(self):
        tickets_before = sorted(TICKETS_DIR.iterdir())
        env = {key: value for key, value in os.environ.items() if key != "CURSOR_API_KEY"}
        for name in list_samples():
            with self.subTest(sample=name), tempfile.TemporaryDirectory() as tmp:
                result = subprocess.run(
                    [sys.executable, "-m", "scripts.run", name],
                    cwd=REPO, capture_output=True, text=True, env={**env, "TMPDIR": tmp},
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                lines = result.stdout.splitlines()
                self.assertEqual(len(lines), 10)
                for number, line in enumerate(lines[:8], start=1):
                    self.assertRegex(line, STEP_LINE)
                    self.assertTrue(line.startswith(f"{number}. "), line)
        self.assertEqual(sorted(TICKETS_DIR.iterdir()), tickets_before)


if __name__ == "__main__":
    unittest.main()
