"""Run a fork's config end to end.

tests/__init__.py pins the shipped demo config for the demo-data tests and keeps the
config you set (VENDOR_MANAGEMENT_CONFIG, or the older VENDOR_ONBOARDING_CONFIG) as
FORK_CONFIG. These tests run the need check and the whole lifecycle on that file, or on
examples/company.sample.json when you set none.
"""
import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def fork_env():
    env = {k: v for k, v in os.environ.items() if k != "CURSOR_API_KEY"}
    env["VENDOR_MANAGEMENT_CONFIG"] = os.environ.get("FORK_CONFIG") or str(REPO / "examples" / "company.sample.json")
    return env


class ForkConfigTest(unittest.TestCase):
    def run_module(self, *args):
        return subprocess.run([sys.executable, "-m", *args], cwd=REPO, capture_output=True, text=True, env=fork_env())

    def test_lifecycle_passes_on_the_fork_config(self):
        result = self.run_module("scripts.lifecycle_check")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertRegex(result.stdout.splitlines()[-1], r"lifecycle check: (\d+) of \1 PASS")

    def test_both_need_check_samples_pass_on_the_fork_config(self):
        for name, want in (("figma", "buy"), ("otter", "skip")):
            with self.subTest(sample=name):
                result = self.run_module("scripts.need_vendor", name)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertTrue(result.stdout.splitlines()[0].endswith(f": {want}"))


if __name__ == "__main__":
    unittest.main()
