import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from scripts.approvals import load_config
from scripts.offboard_criteria import ASK_QUESTION, load_offboard_config
from scripts.sensitive import find_sensitive

REPO = Path(__file__).resolve().parent.parent
OFFBOARD = REPO / "data" / "samples" / "offboard"
USAGE = OFFBOARD / "usage.json"
THRESHOLDS = OFFBOARD / "thresholds.json"


def run(module, *args, env=None):
    return subprocess.run(
        [sys.executable, "-m", f"scripts.{module}", *args],
        cwd=REPO, capture_output=True, text=True, env=env,
    )


class UsageAuditTest(unittest.TestCase):
    def test_ranked_report_matches_the_sample(self):
        result = run("usage_audit", "--usage", str(USAGE))
        self.assertEqual(result.returncode, 0, result.stderr)
        company = load_config()["company_name"]
        saved = (OFFBOARD / "audit.txt").read_text()
        body = saved.split("\n", 1)[1]
        self.assertTrue(saved.startswith("Acme unused-vendor audit as of 2026-12-01 [SYNTHESIZED]\n"))
        self.assertEqual(result.stdout, f"{company} unused-vendor audit as of 2026-12-01 [SYNTHESIZED]\n" + body)
        self.assertIn("recoverable annual savings $[ASSUMPTION] 48720", result.stdout)
        self.assertIn("upcoming notice deadlines: 2", result.stdout)
        self.assertLess(
            result.stdout.index("1. Harbor Desk"),
            result.stdout.index("2. Pixel Board"),
        )
        self.assertLess(result.stdout.index("2. Pixel Board"), result.stdout.index("6. Echo Tasks"))
        self.assertIn("notice: Harbor Desk 2026-11-20 past due", result.stdout)
        self.assertIn("notice: Echo Tasks 2027-01-02 upcoming", result.stdout)

    def test_route_matches_catalog(self):
        catalog = json.loads((OFFBOARD / "catalog.json").read_text())
        self.assertEqual(catalog["question"], ASK_QUESTION)
        company = load_config()
        for vendor_id, expected in catalog["vendors"].items():
            with self.subTest(vendor=vendor_id):
                result = run("offboard_route", "--usage", str(USAGE), "--vendor", vendor_id)
                self.assertEqual(result.returncode, 0, result.stderr)
                lines = result.stdout.splitlines()
                flags = ", ".join(expected["flags"]) or "none"
                route = ", ".join(expected["route"]) or "none"
                self.assertIn(f"recommendation: {expected['recommendation']}", lines)
                self.assertIn(f"flags: {flags}", lines)
                self.assertIn(f"route: {route}", lines)
                self.assertIn(f"high_risk: {'yes' if expected['high_risk'] else 'no'}", lines)
                self.assertIn(f"annual_spend: {expected['annual_spend']}", lines)
                self.assertIn(f"recoverable_annual: {expected['recoverable_annual']}", lines)
                self.assertIn(f"days_since_use: {expected['days_since_use']}", lines)
                self.assertIn(f"seat_utilization_percent: {expected['seat_utilization_percent']}", lines)
                self.assertIn(f"notice_deadline: {expected['notice_deadline']}", lines)
                self.assertIn(f"ask: {catalog['question']}", lines)
                for role in expected["route"]:
                    if role == "business_owner" and expected.get("owner"):
                        self.assertIn(f"business_owner: {expected['owner']}", lines)
                    elif role == "business_owner":
                        source = expected["owner_from"]
                        self.assertIn(f"business_owner: {company['approvers'][source]}", lines)
                    else:
                        self.assertIn(f"{role}: {company['approvers'][role]}", lines)

    def test_playback_records_nothing(self):
        result = run("offboard_route", "--usage", str(USAGE), "--vendor", "lumen-notes", "--play")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("nothing recorded", result.stdout.splitlines())
        self.assertFalse((REPO / "offboards" / "VO-0001.json").exists())

    def test_threshold_cases(self):
        raw = json.loads(THRESHOLDS.read_text())
        for vendor in raw["vendors"]:
            expected = vendor["expected"]
            with self.subTest(vendor=vendor["vendor_id"]):
                result = run("offboard_route", "--usage", str(THRESHOLDS), "--vendor", vendor["vendor_id"])
                self.assertEqual(result.returncode, 0, result.stderr)
                lines = result.stdout.splitlines()
                flags = ", ".join(expected["flags"]) or "none"
                route = ", ".join(expected["route"]) or "none"
                self.assertIn(f"recommendation: {expected['recommendation']}", lines)
                self.assertIn(f"flags: {flags}", lines)
                self.assertIn(f"route: {route}", lines)
                self.assertIn(f"high_risk: {'yes' if expected['high_risk'] else 'no'}", lines)
                if "days_since_use" in expected:
                    self.assertIn(f"days_since_use: {expected['days_since_use']}", lines)
                if "seat_utilization_percent" in expected:
                    self.assertIn(f"seat_utilization_percent: {expected['seat_utilization_percent']}", lines)
                if "recoverable_annual" in expected:
                    self.assertIn(f"recoverable_annual: {expected['recoverable_annual']}", lines)
                if expected.get("owner_from"):
                    name = load_config()["approvers"][expected["owner_from"]]
                    self.assertIn(f"business_owner: {name}", lines)

    def test_policy_file_matches_config(self):
        policy = json.loads((OFFBOARD / "policy.json").read_text())
        config = load_offboard_config()
        limits = config["thresholds"]
        for key in ("grace_days", "stale_after_hours", "max_followup_rounds", "dormant_days",
                    "underused_seat_percent", "underused_days", "renewal_notice_days"):
            self.assertEqual(limits[key], policy[key])
        self.assertEqual(config["routes"]["standard"], policy["standard_route"])
        self.assertEqual(config["routes"]["high_risk"], policy["high_risk_route"])
        self.assertEqual(policy["question"], ASK_QUESTION)

    def test_sample_files_have_no_sensitive_values(self):
        for path in OFFBOARD.rglob("*"):
            if path.is_file() and path.suffix in {".json", ".txt", ".csv", ".md"}:
                with self.subTest(path=path.name):
                    self.assertEqual(find_sensitive(path.read_text()), [])

    def test_harbor_names_follow_the_company_config(self):
        env = os.environ.copy()
        env["VENDOR_ONBOARDING_CONFIG"] = str(REPO / "examples" / "company.sample.json")
        result = run("offboard_route", "--usage", str(USAGE), "--vendor", "harbor-desk", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("security: Evan Cho [SYNTHESIZED], Security Lead", result.stdout)
        self.assertNotIn("Lena Hoffmann", result.stdout)


if __name__ == "__main__":
    unittest.main()
