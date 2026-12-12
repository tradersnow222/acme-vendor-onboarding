"""Stage 1: do we even need a vendor?

Before onboarding, and again at a renewal review, a named person weighs three
alternatives (an existing tool, an internal build, an AI agent such as Grok Bot)
and decides skip, partly, or buy. The script checks the answer is complete and
consistent, prints it, and can log it. It never decides for anyone.
"""
import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from scripts.approvals import audit_data_label, load_config, require_named_person
from scripts.sensitive import SensitiveDataError
from scripts.status import RUNS_DIR, append_audit_row, audit_row

NEED_DIR = Path(__file__).resolve().parent.parent / "data" / "samples" / "need"
ALTERNATIVES = ("existing_tool", "internal_build", "ai_agent")
LABELS = {"existing_tool": "existing tool", "internal_build": "internal build", "ai_agent": "AI agent"}
VERDICTS = ("covers", "partly", "no")
DECISIONS = ("skip", "partly", "buy")
MIN_WORDS = 4
EXAMPLE = "example: python3 -m scripts.need_vendor figma   (or a path to your own need-check JSON)"
EPILOG = """examples:
  python3 -m scripts.need_vendor figma            buy: nothing we have covers it
  python3 -m scripts.need_vendor otter            skip: an existing tool and Grok Bot cover it
  python3 -m scripts.need_vendor path/to/need.json --log   also write one audit row to runs/<id>/audit.csv
  python3 -m scripts.review --ticket VR-0002 --decide continue --by <owner> --quote <words> --need-check figma
      ask the same question at a renewal review"""


def real_words(text, minimum=MIN_WORDS):
    return len(re.findall(r"[A-Za-z][A-Za-z'-]+", text or "")) >= minimum


def list_need_samples():
    return sorted(path.stem.split("-")[0] for path in NEED_DIR.glob("*.json"))


def need_path(name_or_path):
    path = Path(name_or_path)
    if path.suffix == ".json":
        return path
    found = sorted(NEED_DIR.glob(f"{name_or_path}-*.json"))
    if len(found) != 1:
        raise ValueError(f"no need-check sample {name_or_path!r}; samples: {', '.join(list_need_samples())}")
    return found[0]


def load_need(name_or_path):
    path = need_path(name_or_path)
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"cannot read {path}: {error}")


def validate(need):
    """Raise ValueError unless the need check is complete and its decision follows from it."""
    for key in ("request_id", "vendor", "need"):
        if not str(need.get(key) or "").strip():
            raise ValueError(f"missing {key}")
    alternatives = need.get("alternatives") or {}
    missing = [LABELS[key] for key in ALTERNATIVES if key not in alternatives]
    if missing:
        raise ValueError(f"missing alternative(s): {', '.join(missing)}; weigh all three before deciding")
    verdicts = {}
    for key in ALTERNATIVES:
        entry = alternatives[key] or {}
        if not real_words(entry.get("option"), 1):
            raise ValueError(f"{LABELS[key]}: name the option you looked at")
        if entry.get("verdict") not in VERDICTS:
            raise ValueError(f"{LABELS[key]}: verdict must be one of {', '.join(VERDICTS)}")
        if not real_words(entry.get("why")):
            raise ValueError(f"{LABELS[key]}: say why in at least {MIN_WORDS} words")
        verdicts[key] = entry["verdict"]
    decision = need.get("decision")
    if decision not in DECISIONS:
        raise ValueError(f"decision must be one of {', '.join(DECISIONS)}: {decision!r}")
    approver = need.get("approver")
    if not approver:
        raise ValueError("missing approver: a named person owns this decision")
    require_named_person(approver)
    if not real_words(need.get("rationale"), 6):
        raise ValueError("rationale is too thin: give the approver's reason in at least 6 words")
    if decision == "skip" and "covers" not in verdicts.values():
        raise ValueError("skip needs at least one alternative that covers the need")
    if decision == "buy" and "covers" in verdicts.values():
        covered = [LABELS[k] for k, v in verdicts.items() if v == "covers"]
        raise ValueError(f"buy refused: {', '.join(covered)} already covers the need")
    if decision == "partly" and "partly" not in verdicts.values() and "covers" not in verdicts.values():
        raise ValueError("partly needs at least one alternative that covers part of the need")
    at = need.get("decided_at")
    try:
        if not at or datetime.fromisoformat(at).tzinfo is None:
            raise ValueError
    except ValueError:
        raise ValueError(f"decided_at needs an ISO 8601 time with a UTC offset: {at!r}")
    return need


def next_step(need):
    return {
        "buy": "onboard: open the request with python3 -m scripts.ticket <sample>",
        "partly": "onboard a smaller scope; the rest stays with the alternatives above",
        "skip": "no vendor; use the alternative that covers it and close the ask",
    }[need["decision"]]


def summary(need):
    lines = [f"{need['request_id']} {need['vendor']}: {need['decision']}"]
    for key in ALTERNATIVES:
        entry = need["alternatives"][key]
        lines.append(f"- {LABELS[key]}: {entry['option']}: {entry['verdict']}")
    lines.append(f'decided by {need["approver"]}: "{need["rationale"]}"')
    lines.append(f"next: {next_step(need)}")
    return lines


def audit_entry(need, config=None):
    verdicts = "; ".join(f"{LABELS[k]} {need['alternatives'][k]['verdict']}" for k in ALTERNATIVES)
    return audit_row("Need a vendor", "person", need["approver"], need["decided_at"],
                     f'{need["decision"]}: "{need["rationale"]}"', verdicts,
                     "business owner or budget owner", audit_data_label(config))


def main(argv):
    parser = argparse.ArgumentParser(
        description="Stage 1: check a named person's skip, partly or buy decision against three alternatives.",
        epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("need", nargs="?", help=f"sample name ({', '.join(list_need_samples())}) or a JSON path")
    parser.add_argument("--log", action="store_true", help="also append one audit row to runs/<id>/audit.csv")
    parser.add_argument("--runs-dir", default=RUNS_DIR, help="folder the audit logs live in")
    args = parser.parse_args(argv)
    if not args.need:
        print(f"give a need-check sample or file\n{EXAMPLE}", file=sys.stderr)
        return 2
    try:
        need = validate(load_need(args.need))
        if args.log:
            append_audit_row(need["request_id"], audit_entry(need, load_config()), args.runs_dir)
    except (ValueError, SensitiveDataError) as error:
        print(f"{args.need}: not recorded: {error}")
        return 1
    print("\n".join(summary(need)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
