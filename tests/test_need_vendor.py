import copy
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.need_vendor import load_need, summary, validate
from scripts.review import renewal_need
from scripts.status import read_audit

REPO = Path(__file__).resolve().parent.parent
FIGMA_TICKET = {"intake": {"vendor_legal_name": {"value": "Figma, Inc."}}}


class NeedVendorTest(unittest.TestCase):
    def setUp(self):
        self.buy, self.skip = load_need("figma"), load_need("otter")

    def refused(self, change, message):
        need = copy.deepcopy(self.buy)
        change(need)
        with self.assertRaisesRegex(ValueError, message):
            validate(need)

    def test_buy_and_skip_samples_pass_with_all_three_alternatives(self):
        self.assertEqual(summary(validate(self.buy))[0], "NV-0001 Figma: buy")
        self.assertEqual(summary(validate(self.skip))[0], "NV-0002 Otter.ai: skip")
        self.assertEqual(self.skip["alternatives"]["ai_agent"]["option"], "Grok Bot")
        self.assertEqual(self.skip["alternatives"]["ai_agent"]["verdict"], "covers")

    def test_missing_alternative_is_refused(self):
        self.refused(lambda n: n["alternatives"].pop("ai_agent"), "missing alternative.*AI agent")
        self.refused(lambda n: n["alternatives"].pop("internal_build"), "internal build")

    def test_missing_or_bot_approver_is_refused(self):
        self.refused(lambda n: n.pop("approver"), "missing approver")
        self.refused(lambda n: n.update(approver="Grok Bot"), "not a named person")

    def test_trivial_rationale_or_reason_is_refused(self):
        for text in ("", ".", "...", "ok", "buy it now"):
            with self.subTest(text=text):
                self.refused(lambda n: n.update(rationale=text), "rationale is too thin")
        self.refused(lambda n: n["alternatives"]["existing_tool"].update(why="nope."), "say why")

    def test_decision_must_follow_from_the_alternatives(self):
        self.refused(lambda n: n["alternatives"]["existing_tool"].update(verdict="covers"), "buy refused")
        self.refused(lambda n: n.update(decision="skip"), "skip needs at least one alternative")
        self.refused(lambda n: n.update(decision="maybe"), "decision must be one of")

    def test_cli_logs_one_audit_row_and_refuses_a_bad_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            ok = subprocess.run([sys.executable, "-m", "scripts.need_vendor", "otter", "--log", "--runs-dir", tmp],
                                cwd=REPO, capture_output=True, text=True)
            self.assertEqual(ok.returncode, 0, ok.stderr)
            rows = read_audit("NV-0002", tmp)
            self.assertEqual([(r["step"], r["actor_type"]) for r in rows], [("Need a vendor", "person")])
            self.assertTrue(rows[0]["outcome"].startswith('skip: "The meeting tool'))
            bad = Path(tmp) / "bad.json"
            need = copy.deepcopy(self.skip)
            need["alternatives"].pop("existing_tool")
            bad.write_text(__import__("json").dumps(need))
            refused = subprocess.run([sys.executable, "-m", "scripts.need_vendor", str(bad)],
                                     cwd=REPO, capture_output=True, text=True)
            self.assertEqual(refused.returncode, 1)
            self.assertIn("not recorded: missing alternative(s): existing tool", refused.stdout)

    def test_renewal_review_keeps_only_with_a_buy_or_partly_answer(self):
        self.assertEqual(renewal_need(FIGMA_TICKET, self.buy, "continue")["decision"], "buy")
        self.assertIsNone(renewal_need(FIGMA_TICKET, None, "continue"))
        skip = copy.deepcopy(self.skip)
        skip["vendor"] = "Figma"
        with self.assertRaisesRegex(ValueError, "only decision is exit"):
            renewal_need(FIGMA_TICKET, skip, "continue")
        self.assertEqual(renewal_need(FIGMA_TICKET, skip, "exit")["decision"], "skip")
        with self.assertRaisesRegex(ValueError, "need check is for Otter.ai"):
            renewal_need(FIGMA_TICKET, self.skip, "exit")


class EnvFallbackTest(unittest.TestCase):
    def test_config_prefers_the_new_name_and_falls_back_to_the_old(self):
        from unittest import mock
        from scripts.approvals import load_config
        sample = str(REPO / "examples" / "company.sample.json")
        demo = str(REPO / "config" / "company.json")
        with mock.patch.dict(os.environ, {"VENDOR_MANAGEMENT_CONFIG": sample, "VENDOR_ONBOARDING_CONFIG": demo}):
            self.assertEqual(load_config()["company_name"], "Northwind Goods")
        with mock.patch.dict(os.environ, {"VENDOR_ONBOARDING_CONFIG": sample}):
            os.environ.pop("VENDOR_MANAGEMENT_CONFIG", None)
            self.assertEqual(load_config()["company_name"], "Northwind Goods")

    def test_webhook_settings_prefer_the_new_names_and_fall_back(self):
        from scripts.notify_research_done import webhook_setting
        both = {"VENDOR_MANAGEMENT_WEBHOOK_URL": "https://new.example", "ACME_WEBHOOK_URL": "https://old.example",
                "VENDOR_MANAGEMENT_WEBHOOK_SECRET": "new", "ACME_WEBHOOK_SECRET": "old",
                "VENDOR_MANAGEMENT_WEBHOOK_KEY_HEADER": "X-New", "ACME_WEBHOOK_KEY_HEADER": "X-Old"}
        self.assertEqual([webhook_setting(k, env=both) for k in ("url", "secret", "key_header")],
                         ["https://new.example", "new", "X-New"])
        old = {k: v for k, v in both.items() if k.startswith("ACME_")}
        self.assertEqual([webhook_setting(k, env=old) for k in ("url", "secret", "key_header")],
                         ["https://old.example", "old", "X-Old"])
        self.assertEqual(webhook_setting("key_header", "X-Webhook-Key", env={}), "X-Webhook-Key")


if __name__ == "__main__":
    unittest.main()
