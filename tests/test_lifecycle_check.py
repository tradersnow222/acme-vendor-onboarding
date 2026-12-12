import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

WANT = [
    "PASS need a vendor: buy: NV-0001 Figma: buy; decided by Marcus Bell [SYNTHESIZED]",
    "PASS need a vendor: skip: NV-0002 Otter.ai: skip; decided by Tom Weller [SYNTHESIZED]",
    "PASS real approve: VR-0002 closed approved; manager Aisha Karim [SYNTHESIZED] approved",
    "PASS real approve with conditions: VR-0001 closed approved_with_conditions; "
    "manager Daniel Okafor [SYNTHESIZED] approved; security Lena Hoffmann [SYNTHESIZED] approved_with_conditions",
    "PASS real reject: VR-0004 closed rejected; manager Marisol Vega [SYNTHESIZED] approved; "
    "security Lena Hoffmann [SYNTHESIZED] rejected",
    "PASS vendor record: VR-0001 5 access, 2 evidence, contract, 9 sub-processors; "
    "VR-0002 1 access, 0 evidence, contract, 0 sub-processors",
    "PASS review continue: VR-0002 1 trigger(s); need check figma; review decision continue by Marcus Bell [SYNTHESIZED]; "
    "next review 2028-10-12",
    "PASS review continue with conditions: VR-0001 3 trigger(s); review decision continue_with_conditions by "
    "Priya Raman [SYNTHESIZED]; next review 2028-01-04",
    "PASS review exit: VR-0001 3 trigger(s); review decision exit by Priya Raman [SYNTHESIZED]; "
    "exit case opened (adverse, 11 checklist items)",
    "PASS exit only owner: VR-0001 non-owner exit refused; continue refused once the exit is open",
    "PASS due list: VR-0001 exit open; VR-0002 not due",
    "PASS exit checklist: VR-0001 11 items, one per recorded access plus tier and adverse items",
    "PASS exit gate: VR-0001 close refused with no proof, with item 11 missing, and with no sign-off",
    "PASS exit late access: VR-0001 access recorded after sign-off added revoke item 12 and cleared the sign-off",
    "PASS exit proof replaced: VR-0001 proof on item 6 replaced after sign-off cleared the sign-off",
    "PASS exit closed: VR-0001 signed again by Lena Hoffmann [SYNTHESIZED] at 2027-01-23T09:30:00-08:00",
    "PASS access after exit: VR-0001 new access refused once the exit is closed",
    "PASS register: Acme vendor register: VR-0002 listed; exited VR-0001 and rejected VR-0004 left out",
    "PASS audit columns: lifecycle rows record what was seen, who else could act, label SYNTHESIZED",
    "lifecycle check: 19 of 19 PASS",
]


class LifecycleCheckTest(unittest.TestCase):
    def test_make_eval_passes_every_lifecycle_stage(self):
        before = {d: sorted((REPO_ROOT / d).iterdir()) for d in ("tickets", "runs")}
        result = subprocess.run([sys.executable, "-m", "scripts.lifecycle_check"],
                                cwd=REPO_ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.splitlines(), WANT)
        self.assertEqual({d: sorted((REPO_ROOT / d).iterdir()) for d in before}, before)

    def test_eval_passes_on_the_sample_company(self):
        env = os.environ.copy()
        env["VENDOR_MANAGEMENT_CONFIG"] = str(REPO_ROOT / "examples" / "company.sample.json")
        result = subprocess.run([sys.executable, "-m", "scripts.lifecycle_check"],
                                cwd=REPO_ROOT, capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(result.stdout.splitlines()[-1].endswith("19 of 19 PASS"))
        self.assertIn("Northwind Goods vendor register", result.stdout)
        self.assertNotIn("Acme vendor register", result.stdout)

    def test_makefile_eval_runs_the_check(self):
        makefile = (REPO_ROOT / "Makefile").read_text()
        self.assertIn("eval:\n\t@python3 -m scripts.lifecycle_check\n", makefile)


if __name__ == "__main__":
    unittest.main()
