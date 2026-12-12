import argparse
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

from scripts.approvals import audit_data_label, load_config
from scripts.review import ASK_NEED
from scripts.samples import load_sample
from scripts.status import read_audit
from scripts.tier import same_person

REPO = Path(__file__).resolve().parent.parent


class CheckFailed(Exception):
    pass


def expect(condition, message):
    if not condition:
        raise CheckFailed(message)


class Lifecycle:
    def __init__(self, base):
        self.base = base
        self.dirs = ["--tickets-dir", f"{base}/tickets", "--runs-dir", f"{base}/runs"]

    def sh(self, *args, ok=True):
        result = subprocess.run([sys.executable, "-m", *args], cwd=REPO, capture_output=True, text=True)
        if ok:
            expect(result.returncode == 0, f"{' '.join(args[:3])} exited {result.returncode}: "
                                           f"{(result.stdout + result.stderr).strip()}")
        return result.stdout.splitlines()

    def script(self, module, request_id, *args, ok=True):
        return self.sh(f"scripts.{module}", "--ticket", request_id, *self.dirs, *args, ok=ok)

    def line_starting(self, lines, prefix):
        found = [line for line in lines if line.startswith(prefix)]
        expect(len(found) == 1, f"expected one line starting {prefix!r}, saw {found}")
        return found[0]

    def signer_name(self, case):
        config = load_config()
        role = (config.get("lifecycle") or {}).get("exit_signoff_role") or "security"
        approver = (config.get("approvers") or {}).get(role) or ""
        if same_person(approver, case["signer"]):
            return case["signer"]
        return approver.split(",")[0].strip()

    def need(self, name, want):
        lines = self.sh("scripts.need_vendor", name, "--log", "--runs-dir", f"{self.base}/runs")
        expect(lines[0].endswith(f": {want}"), f"need check printed {lines[0]!r}, expected {want}")
        expect(len(lines) == 6 and lines[4].startswith("decided by "), f"need check summary differs: {lines}")
        return f"{lines[0]}; {lines[4].split(':', 1)[0]}"

    def onboard(self, name):
        sample = load_sample(name)
        request_id, status = sample["request_id"], sample["expected"]["status"]
        lines = self.sh("scripts.run", name, "--dir", self.base)
        approvals = self.line_starting(lines, "7. [person] Approvals:")
        record = shlex.split(self.line_starting(lines, "next: ").removeprefix("next: "))[2:9]
        close = shlex.split(self.line_starting(lines, "then: ").removeprefix("then: "))[2:]
        expect(approvals.startswith("7. [person] Approvals: waiting on "), f"make run did not stop: {approvals}")
        for reply in sample["approver_replies"]:
            conditions = [arg for c in reply["conditions"] for arg in ("--condition", c)]
            self.sh(*record, "--role", reply["role"], "--name", reply["approver"], "--decision", reply["decision"],
                    "--quote", reply["note"] or reply["decision"], "--at", reply["time"], *conditions)
        self.sh(*close, "--at", status["decided_at"])
        shown = self.script("status", request_id, "--now", status["decided_at"])
        expect(shown[0] == f"{request_id}: {status['decision']}", f"status says {shown[0]!r}")
        expect(f"days open: {status['days_open']}" in shown, f"days open differs: {shown}")
        decided = "; ".join(f"{r['role']} {r['approver']} {r['decision']}" for r in sample["approver_replies"])
        return f"{request_id} closed {status['decision']}; {decided}"

    def record_vendor(self, name):
        sample = load_sample(name)
        record = sample["vendor_record"]
        args = ["--by", record["by"], "--at", record["at"], "--contract", *record["contract"]]
        args += [arg for kind, value in record["access"] for arg in ("--access", kind, value)]
        args += [arg for item in record["evidence"] for arg in ("--evidence", *item)]
        args += [arg for value in record["subprocessors"] for arg in ("--subprocessor", value)]
        self.script("vendor_record", sample["request_id"], *args)
        return (f"{sample['request_id']} {len(record['access'])} access, {len(record['evidence'])} evidence, "
                f"contract, {len(record['subprocessors'])} sub-processors")

    def review(self, name, index):
        sample = load_sample(name)
        request_id, review = sample["request_id"], sample["reviews"][index]
        args = ["--check", "--at", review["at"]]
        args += [arg for value in review["subprocessors"] for arg in ("--subprocessor", value)]
        args += ["--incident", review["incident"]] if review["incident"] else []
        opened = self.script("review", request_id, *args)
        want = [f"{request_id}: review opened"] + [f"- {reason}" for reason in review["expected_reasons"]] + [ASK_NEED]
        expect(opened == want, f"review check printed {opened}, expected {want}")
        args = ["--decide", review["decision"], "--by", review["by"], "--quote", review["quote"],
                "--at", review["decided_at"]]
        args += [arg for c in review["conditions"] for arg in ("--condition", c)]
        args += ["--need-check", review["need_check"]] if review.get("need_check") else []
        if review["decision"] == "exit":
            args += ["--reason", review["reason"], "--note", review["incident"]]
        decided = self.script("review", request_id, *args)[0]
        if review["decision"] != "exit":
            expect(decided.endswith(f"next review {review['expected_next_review']}"), decided)
        need = "; need check " + review["need_check"] if review.get("need_check") else ""
        return f"{request_id} {len(review['expected_reasons'])} trigger(s){need}; " + decided.split(": ", 1)[1]

    def exit_only_owner(self):
        sample = load_sample("zendesk")
        case, review = sample["exit_case"], sample["reviews"][1]
        owner = sample["expected"]["intake"]["fields"]["business_owner"]["value"]
        refused = self.script("offboard", "VR-0001", "--open", "--reason", "normal", "--by", "Random Person",
                              "--at", case["opened_at"], ok=False)
        expect(refused == [f"VR-0001: not recorded: only the business owner ({owner}) can open an exit"],
               f"non-owner opened the exit: {refused}")
        refused = self.script("review", "VR-0001", "--decide", "continue", "--by", review["by"],
                              "--quote", "Keep it.", "--at", review["decided_at"], ok=False)
        expect(refused == [f"VR-0001: not recorded: vendor is exiting since {case['opened_at']}"],
               f"continue recorded after the exit opened: {refused}")
        shown = self.script("offboard", "VR-0001")
        expect(shown[0] == "VR-0001 exit (adverse, tier medium): open" and shown[-1] == "sign-off: none", shown)
        return "VR-0001 non-owner exit refused; continue refused once the exit is open"

    def due_list(self):
        at = "2027-01-20T10:00:00-08:00"
        lines = self.sh("scripts.review", "--due", "--at", at, "--tickets-dir", f"{self.base}/tickets")
        want = ["due reviews and open exits: 1",
                "VR-0001 exit open since 2027-01-20T10:00:00-08:00 (adverse)"]
        expect(lines == want, f"due list printed {lines}")
        return "VR-0001 exit open; VR-0002 not due"

    def exit_checklist(self):
        case = load_sample("zendesk")["exit_case"]
        lines = self.script("offboard", "VR-0001")
        expect([line.split("] ", 1)[1] for line in lines[1:-1]] == case["expected_checklist"],
               f"checklist differs: {lines}")
        return f"VR-0001 {len(case['expected_checklist'])} items, one per recorded access plus tier and adverse items"

    def exit_gate(self):
        case = load_sample("zendesk")["exit_case"]
        last = len(case["proofs"])
        close = ["--close", "--at", case["signed_at"]]
        expect(self.script("offboard", "VR-0001", *close, ok=False)[0].startswith(
            "VR-0001: not recorded: cannot close exit: no proof for item 1,"), "closed with no proof")
        for number, proof in enumerate(case["proofs"], start=1):
            if number == last:
                refused = self.script("offboard", "VR-0001", *close, ok=False)[0]
                expect(refused == f"VR-0001: not recorded: cannot close exit: no proof for item {last}; "
                                  "no named sign-off", refused)
            self.script("offboard", "VR-0001", "--done", str(number), "--proof", proof,
                        "--by", case["proof_by"], "--at", case["proved_at"])
        refused = self.script("offboard", "VR-0001", *close, ok=False)[0]
        expect(refused == "VR-0001: not recorded: cannot close exit: no named sign-off", refused)
        return f"VR-0001 close refused with no proof, with item {last} missing, and with no sign-off"

    def sign(self, case, at):
        self.script("offboard", "VR-0001", "--sign", "--by", self.signer_name(case),
                    "--quote", case["quote"], "--at", at)

    def exit_late_access(self):
        case = load_sample("zendesk")["exit_case"]
        late = case["late_access"]
        self.sign(case, case["signed_at"])
        self.script("vendor_record", "VR-0001", "--by", late["by"], "--at", late["at"], "--access", *late["access"])
        shown = self.script("offboard", "VR-0001")
        item = f"12. [ ] Revoke {' '.join(late['access'])}"
        expect(shown[-2:] == [item, "sign-off: none"], f"late access did not reopen the checklist: {shown[-2:]}")
        refused = self.script("offboard", "VR-0001", "--close", "--at", late["at"], ok=False)[0]
        expect(refused == "VR-0001: not recorded: cannot close exit: no proof for item 12; no named sign-off", refused)
        self.script("offboard", "VR-0001", "--done", "12", "--proof", late["proof"], "--by", case["proof_by"],
                    "--at", late["proved_at"])
        return "VR-0001 access recorded after sign-off added revoke item 12 and cleared the sign-off"

    def exit_proof_replaced(self):
        case = load_sample("zendesk")["exit_case"]
        replaced = case["replaced_proof"]
        self.sign(case, case["late_access"]["signed_at"])
        shown = self.script("offboard", "VR-0001", "--done", str(replaced["item"]), "--proof", replaced["proof"],
                            "--by", case["proof_by"], "--at", replaced["at"])
        expect(shown[-1] == "sign-off: none", f"sign-off kept after proof changed: {shown[-1]}")
        refused = self.script("offboard", "VR-0001", "--close", "--at", replaced["at"], ok=False)[0]
        expect(refused == "VR-0001: not recorded: cannot close exit: no named sign-off", refused)
        return f"VR-0001 proof on item {replaced['item']} replaced after sign-off cleared the sign-off"

    def exit_close(self):
        case = load_sample("zendesk")["exit_case"]
        at = case["final_signed_at"]
        signer = self.signer_name(case)
        self.sign(case, at)
        closed = self.script("offboard", "VR-0001", "--close", "--at", at)
        expect(closed[0].endswith(f"closed at {at}"), closed[0])
        expect(closed[-1] == f"sign-off: {signer} at {at}", f"close reports an old sign-off: {closed[-1]}")
        shown = self.script("status", "VR-0001", "--now", at)[-1]
        expect(shown == f"exit: closed at {at} (adverse), signed by {signer}", shown)
        return f"VR-0001 signed again by {signer} at {at}"

    def access_after_exit(self):
        case = load_sample("zendesk")["exit_case"]
        late = case["late_access"]
        refused = self.script("vendor_record", "VR-0001", "--by", late["by"], "--at", case["final_signed_at"],
                              "--access", "api_key", "late sync token", ok=False)
        want = f"VR-0001: not recorded: exit case closed at {case['final_signed_at']}; no new access can be recorded"
        expect(refused == [want], f"access accepted after exit closed: {refused}")
        return "VR-0001 new access refused once the exit is closed"

    def register(self):
        company = load_config()["company_name"]
        lines = self.sh("scripts.register", "--tickets-dir", f"{self.base}/tickets")
        want = [f"{company} vendor register: 1 approved vendor(s)", load_sample("figma")["expected"]["register"]]
        expect(lines == want, f"register printed {lines}, expected {want}")
        return f"{company} vendor register: VR-0002 listed; exited VR-0001 and rejected VR-0004 left out"

    def audit_columns(self):
        label = audit_data_label(load_config())
        steps = {"Access granted", "Evidence", "Contract", "Sub-processors", "Review opened",
                 "Review decision", "Exit opened", "Exit item", "Exit sign-off", "Exit closed", "Exit checklist"}
        seen = set()
        for request_id in ("VR-0001", "VR-0002"):
            for row in read_audit(request_id, f"{self.base}/runs"):
                if row["step"] not in steps:
                    continue
                seen.add(row["step"])
                expect(row.get("what_they_saw"), f"{request_id} {row['step']} has no what_they_saw")
                expect(row.get("could_be_done_by"), f"{request_id} {row['step']} has no could_be_done_by")
                expect(row.get("data_label") == label,
                       f"{request_id} {row['step']} label {row.get('data_label')!r}, expected {label}")
        expect(steps <= seen, f"missing lifecycle steps {sorted(steps - seen)}")
        return f"lifecycle rows record what was seen, who else could act, label {label}"


def checks(life):
    return [
        ("need a vendor: buy", lambda: life.need("figma", "buy")),
        ("need a vendor: skip", lambda: life.need("otter", "skip")),
        ("real approve", lambda: life.onboard("figma")),
        ("real approve with conditions", lambda: life.onboard("zendesk")),
        ("real reject", lambda: life.onboard("otter")),
        ("vendor record", lambda: life.record_vendor("zendesk") + "; " + life.record_vendor("figma")),
        ("review continue", lambda: life.review("figma", 0)),
        ("review continue with conditions", lambda: life.review("zendesk", 0)),
        ("review exit", lambda: life.review("zendesk", 1)),
        ("exit only owner", life.exit_only_owner),
        ("due list", life.due_list),
        ("exit checklist", life.exit_checklist),
        ("exit gate", life.exit_gate),
        ("exit late access", life.exit_late_access),
        ("exit proof replaced", life.exit_proof_replaced),
        ("exit closed", life.exit_close),
        ("access after exit", life.access_after_exit),
        ("register", life.register),
        ("audit columns", life.audit_columns),
    ]


def run_checks(base):
    steps = checks(Lifecycle(base))
    for passed, (name, check) in enumerate(steps):
        try:
            detail = check()
        except CheckFailed as error:
            print(f"FAIL {name}: {error}")
            print(f"lifecycle check: {passed} of {len(steps)} PASS")
            return 1
        print(f"PASS {name}: {detail}")
    print(f"lifecycle check: {len(steps)} of {len(steps)} PASS")
    return 0


def main(argv):
    parser = argparse.ArgumentParser(
        description="Drive the samples through onboarding, review and offboarding with the real scripts.")
    parser.add_argument("--dir", help="keep the tickets and audit logs in this folder (default: a temporary one)")
    args = parser.parse_args(argv)
    if args.dir:
        return run_checks(args.dir)
    with tempfile.TemporaryDirectory() as base:
        return run_checks(base)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
