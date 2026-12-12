import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CASES = REPO / "data" / "samples" / "offboard" / "cases"


def run_sample(name, env=None):
    env = dict(os.environ if env is None else env)
    env.setdefault("VENDOR_ONBOARDING_REPO", "https://github.com/example-co/vendor-onboarding")
    with tempfile.TemporaryDirectory() as base:
        result = subprocess.run(
            [sys.executable, "-m", "scripts.offboard_run", name, "--dir", base],
            cwd=REPO, capture_output=True, text=True, env=env,
        )
        return result


class OffboardRunTest(unittest.TestCase):
    def assert_sample(self, name, env=None):
        case = json.loads((CASES / f"{name}.json").read_text())
        result = run_sample(name, env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        expected = case["expected"]
        self.assertIn(expected["final_line"], result.stdout)
        if expected.get("decision"):
            self.assertIn(f"decision: {expected['decision']}", result.stdout)
        if expected.get("digest_contains"):
            self.assertIn(expected["digest_contains"], result.stdout)
        if expected.get("request_refused"):
            self.assertIn(expected["request_refused"], result.stdout)
        if expected.get("close_refused"):
            self.assertIn(expected["close_refused"], result.stdout)
        return result

    def test_lumen_standard_offboard(self):
        self.assert_sample("lumen")

    def test_harbor_high_risk_offboard(self):
        self.assert_sample("harbor")

    def test_pixel_rightsize_does_not_offboard(self):
        self.assert_sample("pixel")

    def test_north_archive_exemption(self):
        self.assert_sample("north")

    def test_harbor_under_the_sample_company_config(self):
        env = os.environ.copy()
        env["VENDOR_ONBOARDING_CONFIG"] = str(REPO / "examples" / "company.sample.json")
        result = self.assert_sample("harbor", env)
        self.assertIn("Evan Cho [SYNTHESIZED], Security Lead", result.stdout)
        self.assertNotIn("Lena Hoffmann", result.stdout)


if __name__ == "__main__":
    unittest.main()
