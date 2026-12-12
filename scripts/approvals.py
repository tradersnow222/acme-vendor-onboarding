import hashlib
import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "company.json"
# A fork sets this to its own JSON file. Unset, scripts read the demo config.
CONFIG_ENV = "VENDOR_MANAGEMENT_CONFIG"
LEGACY_CONFIG_ENV = "VENDOR_ONBOARDING_CONFIG"  # older name, still read when the new one is unset

TRANSITIONS = {
    "waiting": {"approved", "approved_with_conditions", "rejected"},
    "approved": set(),
    "approved_with_conditions": set(),
    "rejected": set(),
}

BLOCKED_NAME_WORDS = {
    "anonymous", "bot", "agent", "grok", "assistant", "ai",
    "claude", "cursor", "chatgpt", "gpt", "llm", "openai",
}


def load_config(path=None):
    if not path:
        path = (os.environ.get(CONFIG_ENV, "").strip() or os.environ.get(LEGACY_CONFIG_ENV, "").strip()
                or CONFIG_PATH)
    return json.loads(Path(path).read_text())


def require_named_person(name):
    words = set(re.findall(r"[a-z]+", (name or "").lower()))
    if not words or words & BLOCKED_NAME_WORDS:
        raise ValueError(f"not a named person: {name!r}")


def audit_data_label(config=None):
    config = config or load_config()
    token = str(config.get("people_label") or "").strip().strip("[]").strip().upper()
    if token in ("PUBLIC", "SYNTHESIZED", "ASSUMPTION"):
        return token
    return "SYNTHESIZED"


def exact_words(text, message):
    if not re.search(r"[A-Za-z]{2,}", text or ""):
        raise ValueError(message)
    return str(text).strip()


def record_decision(approvers, role, name, decision, at, conditions):
    require_named_person(name)
    if role not in approvers:
        raise ValueError(f"role {role!r} is not in the route")
    if decision not in TRANSITIONS:
        raise ValueError(f"unknown decision: {decision!r}")
    current = approvers[role]["decision"]
    if decision not in TRANSITIONS[current]:
        raise ValueError(f"cannot move {role} from {current} to {decision}")
    entry = {"name": name, "decision": decision, "at": at, "conditions": list(conditions)}
    return {**approvers, role: entry}


def content_hash(ticket):
    pack_path = ticket["research"].get("pack_path")
    pack = json.loads(Path(pack_path).read_text()) if pack_path else None
    blob_obj = {"intake": ticket["intake"], "pack": pack}
    if "scope" in ticket:
        blob_obj["scope"] = ticket["scope"]
    if "vendor_docs" in ticket:
        blob_obj["vendor_docs"] = ticket["vendor_docs"]
    blob = json.dumps(blob_obj, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()


def cancel_changed_approvals(approvers, current_hash):
    cancelled = []
    for role, entry in approvers.items():
        if entry["decision"] in ("approved", "approved_with_conditions") and entry.get("hash") not in (None, current_hash):
            cancelled.append((role, entry))
            approvers[role] = {"name": entry["name"], "decision": "waiting", "at": None, "conditions": []}
    return cancelled


def overall_decision(approvers):
    decisions = [approver["decision"] for approver in approvers.values()]
    if "rejected" in decisions:
        return "rejected"
    if decisions and all(d in ("approved", "approved_with_conditions") for d in decisions):
        return "approved_with_conditions" if "approved_with_conditions" in decisions else "approved"
    return "waiting"


def is_stale(approver, waiting_since, now, config):
    waited = datetime.fromisoformat(now) - datetime.fromisoformat(waiting_since)
    return approver["decision"] == "waiting" and waited >= timedelta(hours=config["stale_after_hours"])
