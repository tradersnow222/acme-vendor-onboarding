import hashlib
import json
from datetime import datetime, timedelta

from scripts.approvals import audit_data_label, exact_words, load_config, overall_decision, require_named_person
from scripts.offboard_criteria import (
    ASK_QUESTION, KIND_LABELS, business_owner_name, load_offboard_config, names_for, whole,
)
from scripts.status import audit_row
from scripts.ticket import read_ticket, ticket_path
from scripts.tier import same_person

# approval-policy.mdc: a decision is a named person's words, hash-locked to the packet.
# Silence is not an approval. The script never decides for them.

OFFBOARDS_DIR = __import__("pathlib").Path(__file__).resolve().parent.parent / "offboards"
APPROVED = {"approved", "approved_with_conditions"}


class OffboardStop(Exception):
    def __init__(self, message, rows):
        super().__init__(message)
        self.rows = rows
SNAPSHOT_KEYS = (
    "vendor_id", "request_id", "name", "legal_name", "website", "category",
    "monthly_spend", "paid_seats", "active_seats", "active_users",
    "last_active_date", "low_usage_since", "sso_logins_90d", "api_calls_90d",
    "integrations", "business_owner", "renewal_date", "notice_days", "auto_renew",
    "touches_customer_data", "regulated_data", "termination_clause", "billed",
    "payment", "approved_primary",
)


def snapshot_vendor(vendor):
    copied = {key: vendor[key] for key in SNAPSHOT_KEYS}
    copied["integrations"] = [
        {"kind": item.get("kind"), "name": item.get("name"), "active": bool(item.get("active"))}
        for item in vendor["integrations"]
    ]
    copied["business_owner"] = dict(vendor["business_owner"])
    return copied


def packet_body(ticket):
    checkin = ticket["checkin"]
    return {
        "vendor": ticket["vendor"],
        "classification": ticket["classification"],
        "checkin": {
            "decision": checkin.get("decision"),
            "exemption_kind": checkin.get("exemption_kind"),
            "quote": checkin.get("quote"),
            "by": checkin.get("by"),
            "at": checkin.get("at"),
            "grace_ends_at": checkin.get("grace_ends_at"),
        },
        "pack": (ticket.get("research") or {}).get("pack"),
    }


def packet_hash(ticket):
    blob = json.dumps(packet_body(ticket), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()


def effective_recommendation(ticket):
    if ticket["checkin"].get("decision") == "exempt":
        return "keep"
    return ticket["classification"]["recommendation"]


def effective_recoverable(ticket):
    if ticket["checkin"].get("decision") == "exempt" or ticket.get("final_decision") == "exempted":
        return 0
    recommendation = ticket["classification"]["recommendation"]
    if recommendation.startswith("offboard") or recommendation == "rightsize":
        return ticket["classification"]["recoverable_annual"]
    return 0


def access_task(kinds):
    ordered = [kind for kind in ("sso", "scim", "oauth", "api", "service_account") if kind in kinds]
    if not ordered:
        return "Confirm no SSO, SCIM, OAuth, API keys, or service accounts"
    return "Revoke " + ", ".join(KIND_LABELS[kind] for kind in ordered)


def build_teardown(vendor, classification):
    if not classification["recommendation"].startswith("offboard"):
        return []
    customer = vendor["touches_customer_data"] or vendor["regulated_data"]
    data_task = "Export or archive vendor data"
    if customer:
        data_task += " and verify a deletion certificate"
    billed = vendor["billed"] and vendor["monthly_spend"] > 0
    return [
        {"id": "data", "task": data_task, "applicable": True, "needs_certificate": customer,
         "proof": None, "by": None, "at": None, "certificate": None},
        {"id": "access", "task": access_task(classification["active_kinds"]), "applicable": True,
         "proof": None, "by": None, "at": None},
        {"id": "notice", "task": "Send written cancellation or non-renewal and confirm it",
         "applicable": True, "proof": None, "by": None, "at": None,
         "confirmation_id": None, "end_date": None},
        {"id": "billing", "task": "Stop corporate card or AP billing and verify it",
         "applicable": billed, "proof": None, "by": None, "at": None},
        {"id": "registry", "task": "Mark the vendor offboarded and record annual savings",
         "applicable": True, "proof": None, "by": None, "at": None, "savings": None},
    ]


def teardown_shape(items):
    return [(item.get("id"), item.get("applicable"), item.get("needs_certificate")) for item in items]


def blank_approver(name):
    return {"name": name, "decision": "waiting", "at": None, "conditions": [], "hash": None,
            "requested_at": None, "nudged_at": None}


def new_ticket(vendor, classification, at):
    names = names_for(vendor, classification)
    return {
        "request_id": vendor["request_id"],
        "kind": "spend_offboard",
        "created_at": at,
        "vendor": snapshot_vendor(vendor),
        "classification": classification,
        "checkin": {
            "status": "waiting", "requested_at": None, "decision": None, "exemption_kind": None,
            "quote": None, "by": None, "at": None, "grace_ends_at": None, "nudged_at": None, "rounds": 0,
        },
        "research": {"status": None, "agent_id": None, "agent_url": None, "run_id": None,
                     "pack": None, "pack_check": None, "pack_path": None, "fetched_at": None},
        "route": list(classification["route"]),
        "approvers": {role: blank_approver(names[role]) for role in classification["route"]},
        "teardown": {"items": build_teardown(vendor, classification)},
        "closed_at": None,
        "final_decision": None,
        "counts": {"nudges": 0},
    }


def recorded_times(ticket):
    found = [ticket.get("created_at"), ticket.get("closed_at")]
    checkin = ticket.get("checkin") or {}
    found += [checkin.get("requested_at"), checkin.get("at"), checkin.get("nudged_at"), checkin.get("last_reply_at")]
    for entry in (ticket.get("approvers") or {}).values():
        found += [entry.get("requested_at"), entry.get("at"), entry.get("nudged_at")]
    for item in (ticket.get("teardown") or {}).get("items") or []:
        found.append(item.get("at"))
    found.append((ticket.get("research") or {}).get("fetched_at"))
    found.append((ticket.get("research") or {}).get("launched_at"))
    return [value for value in found if value]


def require_later(ticket, at):
    moment = datetime.fromisoformat(at)
    latest = latest_text = None
    for text in recorded_times(ticket):
        current = datetime.fromisoformat(text)
        if latest is None or current > latest:
            latest, latest_text = current, text
    if latest is not None and moment < latest:
        raise ValueError(f"time {at} is before the last recorded time {latest_text}")


def load_offboard_ticket(request_id, tickets_dir):
    path = ticket_path(request_id, tickets_dir)
    if not path.is_file():
        raise ValueError(f"no ticket {request_id} in {tickets_dir}")
    ticket = read_ticket(request_id, tickets_dir)
    if ticket.get("kind") != "spend_offboard":
        raise ValueError(f"{request_id} is not an offboarding ticket")
    return ticket


def label_for(config=None):
    return audit_data_label(config or load_config())


def cancel_stale(ticket):
    current = packet_hash(ticket)
    cancelled = []
    for role, entry in ticket.get("approvers", {}).items():
        if entry.get("decision") in APPROVED and entry.get("hash") not in (None, current):
            cancelled.append(role)
            entry.update(decision="waiting", at=None, conditions=[], hash=None, requested_at=None)
    return cancelled


def cancel_rows(ticket, cancelled, at):
    current = packet_hash(ticket)[:12]
    rows = []
    for role in cancelled:
        rows.append(audit_row(
            "Approval cancelled", "script", "scripts.offboard_approve", at,
            f"packet changed; {role} back to waiting", f"packet {current}", role, label_for(),
        ))
    return rows


def ask_checkin(ticket, at):
    if ticket.get("closed_at"):
        raise ValueError("ticket is closed")
    if ticket["checkin"].get("decision"):
        raise ValueError("check-in already recorded")
    require_later(ticket, at)
    if not ticket["checkin"].get("requested_at"):
        ticket["checkin"]["requested_at"] = at
    owner = business_owner_name(ticket["vendor"])
    return audit_row(
        "Owner check-in asked", "script", "scripts.owner_checkin", at,
        f"asked {owner}", ASK_QUESTION, "business owner", label_for(),
    )


def note_reply(ticket, reply, by, at):
    if ticket.get("closed_at"):
        raise ValueError("ticket is closed")
    if ticket["checkin"].get("decision"):
        raise ValueError("check-in already recorded")
    require_named_person(by)
    owner = business_owner_name(ticket["vendor"])
    if not same_person(by, owner):
        raise ValueError(f"only the business owner ({owner}) can check in")
    words = exact_words(reply, "the reply needs the owner's words")
    require_later(ticket, at)
    checkin = ticket["checkin"]
    checkin["rounds"] = int(checkin.get("rounds") or 0) + 1
    checkin["last_reply"] = words
    checkin["last_reply_at"] = at
    return audit_row(
        "Owner check-in reply", "person", by, at,
        f"round {checkin['rounds']}: no decision", words, "business owner", label_for(),
    )


def record_checkin(ticket, by, decision, quote, at, kind=None):
    if ticket.get("closed_at"):
        raise ValueError("ticket is closed")
    require_named_person(by)
    owner = business_owner_name(ticket["vendor"])
    if not same_person(by, owner):
        raise ValueError(f"only the business owner ({owner}) can check in")
    if decision not in ("disuse", "exempt"):
        raise ValueError("decision must be disuse or exempt")
    words = exact_words(quote, "the owner's exact words are required")
    kinds = load_offboard_config()["exemption_kinds"]
    if decision == "exempt" and kind not in kinds:
        raise ValueError("exemption kind must be seasonal, compliance, or archive")
    require_later(ticket, at)
    checkin = ticket["checkin"]
    checkin.update(decision=decision, quote=words, by=by, at=at, status=decision,
                   exemption_kind=kind if decision == "exempt" else None)
    if decision == "disuse":
        ends = datetime.fromisoformat(at) + timedelta(days=load_offboard_config()["thresholds"]["grace_days"])
        checkin["grace_ends_at"] = ends.isoformat(timespec="seconds")
    else:
        checkin["grace_ends_at"] = None
    cancelled = cancel_stale(ticket)
    row = audit_row(
        "Owner check-in", "person", by, at, f'{decision}: "{words}"',
        f"grace ends {checkin['grace_ends_at']}" if checkin.get("grace_ends_at") else f"exemption {kind}",
        "business owner", label_for(),
    )
    return [row, *cancel_rows(ticket, cancelled, at)], cancelled


def followup_state(ticket):
    checkin = ticket["checkin"]
    if checkin.get("decision"):
        return {"questions": [], "exception": False}
    rounds = int(checkin.get("rounds") or 0)
    if rounds >= load_offboard_config()["thresholds"]["max_followup_rounds"]:
        return {"questions": [], "exception": True}
    return {"questions": [ASK_QUESTION], "exception": False}


def item_by_id(ticket, item_id):
    for item in ticket["teardown"]["items"]:
        if item["id"] == item_id:
            return item
    raise ValueError(f"no teardown item {item_id}")


def item_done(item):
    if not item["applicable"]:
        return True
    if not (item.get("proof") or "").strip():
        return False
    if item.get("needs_certificate") and not (item.get("certificate") or "").strip():
        return False
    if item["id"] == "notice" and not (item.get("confirmation_id") and item.get("end_date")):
        return False
    if item["id"] == "registry" and item.get("savings") is None:
        return False
    return True


def allowed_actor(name, ticket):
    require_named_person(name)
    if same_person(name, business_owner_name(ticket["vendor"])):
        return
    for approver in (load_config().get("approvers") or {}).values():
        if same_person(name, approver):
            return
    raise ValueError(f"not a person who can record this: {name}")


def mark_teardown(ticket, item_id, proof, by, at, certificate=None, confirmation_id=None, end_date=None, savings=None):
    if ticket.get("closed_at"):
        raise ValueError("ticket is closed")
    if not effective_recommendation(ticket).startswith("offboard_"):
        raise ValueError(f"recommendation is {effective_recommendation(ticket)}")
    allowed_actor(by, ticket)
    words = exact_words(proof, "proof needs a real record, not a placeholder")
    require_later(ticket, at)
    item = item_by_id(ticket, item_id)
    if not item["applicable"]:
        raise ValueError(f"{item_id} is not applicable")
    if item.get("needs_certificate") and not (certificate or "").strip():
        raise ValueError("data needs a deletion certificate")
    if item_id == "notice":
        if not (confirmation_id or "").strip() or not (end_date or "").strip():
            raise ValueError("notice needs a confirmation id and an end date")
        try:
            datetime.fromisoformat(str(end_date)[:10])
        except ValueError as error:
            raise ValueError("end date must be YYYY-MM-DD") from error
        item["confirmation_id"] = confirmation_id.strip()
        item["end_date"] = str(end_date)[:10]
    if item_id == "registry":
        if savings is None:
            raise ValueError("registry savings are required")
        item["savings"] = whole(savings)
    if certificate:
        item["certificate"] = certificate.strip()
    item.update(proof=words, by=by, at=at)
    return audit_row(
        "Teardown item", "person", by, at, f"{item_id}: {words}", item["task"], "business owner", label_for(),
    )


def approval_block(ticket, at):
    if ticket.get("closed_at"):
        raise ValueError("ticket is closed")
    recommendation = effective_recommendation(ticket)
    if not recommendation.startswith("offboard_"):
        raise ValueError(f"cannot request approvals: recommendation is {recommendation}")
    if ticket["checkin"].get("decision") != "disuse":
        raise ValueError("cannot request approvals: owner check-in is not a disuse confirmation")
    grace_ends = ticket["checkin"].get("grace_ends_at")
    if grace_ends and datetime.fromisoformat(at) < datetime.fromisoformat(grace_ends):
        raise ValueError(f"cannot request approvals: grace window ends {grace_ends}")
    pack = (ticket.get("research") or {}).get("pack_check") or {}
    if not pack.get("passed"):
        raise ValueError("cannot request approvals: pack check has not passed")


def request_approval_rows(ticket, at):
    require_later(ticket, at)
    approval_block(ticket, at)
    cancelled = cancel_stale(ticket)
    rows = cancel_rows(ticket, cancelled, at)
    asked = []
    for role, entry in ticket["approvers"].items():
        if entry["decision"] == "waiting" and not entry.get("requested_at"):
            entry["requested_at"] = at
            entry["name"] = names_for(ticket["vendor"], ticket["classification"])[role]
            asked.append(role)
            rows.append(audit_row(
                "Approval requested", "script", "scripts.offboard_approve", at,
                f"asked {role} ({entry['name']})", f"packet {packet_hash(ticket)[:12]}", role, label_for(),
            ))
    return rows, cancelled, asked


def record_approval(ticket, role, name, decision, quote, at, conditions):
    if ticket.get("closed_at"):
        raise ValueError("ticket is closed")
    require_named_person(name)
    if role not in ticket["approvers"]:
        raise ValueError(f"role {role!r} is not in the route")
    if decision not in ("approved", "approved_with_conditions", "rejected"):
        raise ValueError(f"unknown decision: {decision!r}")
    words = exact_words(quote, "the approver's exact words are required")
    require_later(ticket, at)
    cancelled = cancel_stale(ticket)
    rows = cancel_rows(ticket, cancelled, at)
    if role in cancelled:
        raise OffboardStop("packet changed after approval; ask again", rows)
    entry = ticket["approvers"][role]
    routed = entry.get("name") or names_for(ticket["vendor"], ticket["classification"]).get(role)
    if not same_person(name, routed):
        raise ValueError(f"approver must be the routed {role} ({routed})")
    if entry["decision"] != "waiting":
        raise ValueError(f"cannot move {role} from {entry['decision']} to {decision}")
    if decision == "approved_with_conditions" and not conditions:
        raise ValueError("approved_with_conditions needs at least one condition")
    entry.update(name=routed, decision=decision, at=at, conditions=list(conditions), hash=packet_hash(ticket))
    outcome = f'{decision}: "{words}"'
    if conditions:
        outcome += f"; conditions: {'; '.join(conditions)}"
    row = audit_row(
        "Approval", "person", name, at, outcome, f"packet {packet_hash(ticket)[:12]}", role, label_for(),
    )
    return [*rows, row]


def close_gaps(ticket, at):
    recommendation = effective_recommendation(ticket)
    if not recommendation.startswith("offboard_"):
        return [f"recommendation is {recommendation}"]
    if ticket["checkin"].get("decision") != "disuse":
        return ["owner check-in is not a disuse confirmation"]
    grace_ends = ticket["checkin"].get("grace_ends_at")
    if not grace_ends or datetime.fromisoformat(at) < datetime.fromisoformat(grace_ends):
        return [f"grace window ends {grace_ends or 'never'}"]
    pack = (ticket.get("research") or {}).get("pack_check") or {}
    if not pack.get("passed"):
        return ["pack check has not passed"]
    current = packet_hash(ticket)
    stale = [role for role, entry in ticket["approvers"].items()
             if entry.get("decision") in APPROVED and entry.get("hash") != current]
    if stale:
        return ["packet changed after approval"]
    overall = overall_decision(ticket["approvers"])
    if overall not in APPROVED:
        return [f"approvals are {overall}"]
    if teardown_shape(ticket["teardown"]["items"]) != teardown_shape(
            build_teardown(ticket["vendor"], ticket["classification"])):
        return ["teardown items do not match the vendor and classification"]
    gaps = []
    for item in ticket["teardown"]["items"]:
        if not item["applicable"] or item_done(item):
            continue
        if not (item.get("proof") or "").strip():
            gaps.append(f"no proof for {item['id']}")
        elif item.get("needs_certificate"):
            gaps.append("data needs a deletion certificate")
        elif item["id"] == "notice":
            gaps.append("notice needs a confirmation id and an end date")
        elif item["id"] == "registry":
            gaps.append("registry savings are required")
    for item in ticket["teardown"]["items"]:
        if item["id"] == "registry" and item.get("savings") is not None:
            want = ticket["classification"]["recoverable_annual"]
            if whole(item["savings"]) != whole(want):
                gaps.append(f"registry savings {fmt_savings(item['savings'])} do not match recoverable {fmt_savings(want)}")
    return gaps


def fmt_savings(value):
    from scripts.offboard_criteria import fmt
    return fmt(value)


def close_offboard(ticket, at):
    if ticket.get("closed_at"):
        raise ValueError("ticket is closed")
    require_later(ticket, at)
    cancelled = cancel_stale(ticket)
    if cancelled:
        names = ", ".join(cancelled)
        raise OffboardStop(
            f"cannot close: packet changed after approval; {names} set back to waiting",
            cancel_rows(ticket, cancelled, at),
        )
    gaps = close_gaps(ticket, at)
    if gaps:
        raise ValueError("cannot close: " + "; ".join(gaps))
    savings = ticket["classification"]["recoverable_annual"]
    ticket["registry"] = {"status": "offboarded", "annual_savings": savings, "at": at, "label": "[ASSUMPTION]"}
    ticket["final_decision"] = "offboarded"
    ticket["closed_at"] = at
    row = audit_row(
        "Offboard closed", "script", "scripts.offboard_teardown", at,
        f"offboarded; savings {fmt_savings(savings)} [ASSUMPTION]",
        "teardown verified", "script", "ASSUMPTION",
    )
    return [row]


def close_exempt(ticket, at):
    if ticket.get("closed_at"):
        raise ValueError("ticket is closed")
    require_later(ticket, at)
    if ticket["checkin"].get("decision") != "exempt":
        raise ValueError("cannot close exempt: owner check-in is not an exemption")
    cancelled = cancel_stale(ticket)
    ticket["final_decision"] = "exempted"
    ticket["closed_at"] = at
    kind = ticket["checkin"].get("exemption_kind")
    row = audit_row(
        "Offboard exempted", "script", "scripts.offboard_teardown", at,
        f"exempted ({kind})", ticket["checkin"].get("quote") or kind, "script", label_for(),
    )
    return [row, *cancel_rows(ticket, cancelled, at)]


def format_teardown(ticket):
    items = ticket["teardown"]["items"]
    if not items:
        return f"{ticket['request_id']} teardown: not an offboarding"
    lines = [f"{ticket['request_id']} teardown"]
    for item in items:
        if not item["applicable"]:
            lines.append(f"- [na] {item['id']}: {item['task']}")
            continue
        mark = "x" if item_done(item) else " "
        extra = f' proof: "{item["proof"]}"' if item.get("proof") else ""
        lines.append(f"- [{mark}] {item['id']}: {item['task']}{extra}")
    return "\n".join(lines)


def format_status(ticket):
    vendor = ticket["vendor"]
    recommendation = effective_recommendation(ticket)
    checkin = ticket["checkin"]
    if checkin.get("decision") == "disuse":
        check_line = f"check-in: disuse at {checkin['at']}; grace ends {checkin['grace_ends_at']}"
    elif checkin.get("decision") == "exempt":
        check_line = f"check-in: exempt ({checkin.get('exemption_kind')}) at {checkin['at']}"
    elif checkin.get("requested_at"):
        check_line = f"check-in: waiting since {checkin['requested_at']}"
    else:
        check_line = "check-in: not asked"
    research = ticket.get("research") or {}
    pack = research.get("pack_check") or {}
    if pack.get("passed"):
        pack_line = f"pack: PASS ({pack['rows']} rows, {pack['not_found']} not_found)"
    elif pack:
        pack_line = "pack: FAIL"
    else:
        pack_line = "pack: none"
    if ticket["approvers"]:
        approval_line = "approvals: " + "; ".join(
            f"{role} {entry['decision']}" for role, entry in ticket["approvers"].items()
        )
    else:
        approval_line = "approvals: none"
    items = ticket["teardown"]["items"]
    if not items:
        tear_line = "teardown: not an offboarding"
    else:
        applicable = [item for item in items if item["applicable"]]
        verified = sum(item_done(item) for item in applicable)
        bits = []
        for item in items:
            if not item["applicable"]:
                bits.append(f"{item['id']}: not applicable")
            elif item_done(item):
                bits.append(f"{item['id']}: verified")
            else:
                bits.append(f"{item['id']}: open")
        tear_line = f"teardown: {verified}/{len(applicable)} verified; " + "; ".join(bits)
    if ticket.get("final_decision"):
        decision = ticket["final_decision"]
    elif ticket["approvers"] and overall_decision(ticket["approvers"]) == "rejected":
        decision = "rejected"
    else:
        decision = "waiting"
    lines = [
        f"{ticket['request_id']} {vendor['name']}: {recommendation}",
        f"flags: {', '.join(ticket['classification']['flags']) or 'none'}",
        check_line,
        pack_line,
        approval_line,
        tear_line,
        f"decision: {decision}",
        f"packet: {packet_hash(ticket)[:12]}",
    ]
    if ticket.get("final_decision") == "offboarded":
        lines.append(f"savings: {fmt_savings(ticket['registry']['annual_savings'])}")
    stale = [role for role, entry in ticket["approvers"].items()
             if entry.get("decision") in APPROVED and entry.get("hash") not in (None, packet_hash(ticket))]
    if stale:
        lines.append("stale approvals: " + ", ".join(stale))
    return "\n".join(lines)


def has_offset(value):
    try:
        return datetime.fromisoformat(value).tzinfo is not None
    except ValueError:
        return False


def commit_change(request_id, tickets_dir, runs_dir, mutate):
    import sys

    from scripts.sensitive import SensitiveDataError
    from scripts.write_back import commit_ticket_and_audit, ticket_lock

    if not ticket_path(request_id, tickets_dir).is_file():
        print(f"no ticket {request_id} in {tickets_dir}", file=sys.stderr)
        return 2
    lock = ticket_lock(request_id, tickets_dir)
    try:
        ticket = load_offboard_ticket(request_id, tickets_dir)
        try:
            rows, message = mutate(ticket)
        except OffboardStop as stop:
            if stop.rows:
                commit_ticket_and_audit(request_id, ticket, stop.rows, tickets_dir, runs_dir)
            print(f"{request_id}: not recorded: {stop}")
            return 1
        except (ValueError, SensitiveDataError) as error:
            print(f"{request_id}: not recorded: {error}")
            return 1
        if rows:
            try:
                commit_ticket_and_audit(request_id, ticket, rows, tickets_dir, runs_dir)
            except (ValueError, SensitiveDataError) as error:
                print(f"{request_id}: not recorded: {error}")
                return 1
        print(message)
        return 0
    finally:
        lock.close()


def format_digest(tickets, now, company):
    open_tickets = [ticket for ticket in tickets if not ticket.get("closed_at")]
    offboarded = [ticket for ticket in tickets if ticket.get("final_decision") == "offboarded"]
    exempted = [ticket for ticket in tickets if ticket.get("final_decision") == "exempted"]
    recoverable = whole(sum(effective_recoverable(ticket) for ticket in open_tickets))
    realized = whole(sum(ticket["registry"]["annual_savings"] for ticket in offboarded))
    lines = [
        (f"{company} offboarding digest {now[:10]}: {len(open_tickets)} open, "
         f"{len(offboarded)} offboarded, {len(exempted)} exempted"),
        f"recoverable annual savings $[ASSUMPTION] {fmt_savings(recoverable)}",
        f"realized annual savings $[ASSUMPTION] {fmt_savings(realized)}",
    ]
    for ticket in open_tickets:
        if not ticket["checkin"].get("decision"):
            who = "check-in"
        else:
            waiting = [role for role, entry in ticket["approvers"].items()
                       if entry["decision"] == "waiting" and entry.get("requested_at")]
            who = ", ".join(waiting) or "nobody"
        notice = ticket["classification"].get("notice_deadline")
        state = ticket["classification"].get("notice_state")
        extra = ""
        if state in ("past_due", "upcoming") and notice:
            extra = f", notice {notice} {state.replace('_', ' ')}"
        lines.append(
            f"{ticket['request_id']} {ticket['vendor']['name']}: {effective_recommendation(ticket)}, "
            f"waiting on {who}{extra}"
        )
    for ticket in offboarded:
        lines.append(
            f"{ticket['request_id']} {ticket['vendor']['name']}: offboarded, "
            f"savings {fmt_savings(ticket['registry']['annual_savings'])}"
        )
    return "\n".join(lines)
