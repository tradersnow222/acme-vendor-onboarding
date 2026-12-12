import json
from datetime import date, timedelta
from pathlib import Path

from scripts.approvals import load_config

# data-boundaries.mdc: usage figures are synthesized or labeled assumptions.
# approval-policy.mdc: approver names come from config, not from this script.

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "offboarding.json"
OFFBOARD_SAMPLES = Path(__file__).resolve().parent.parent / "data" / "samples" / "offboard"
USAGE_PATH = OFFBOARD_SAMPLES / "usage.json"
FLAG_ORDER = ("dormant", "severely_underused", "orphaned", "duplicate", "renewal_notice_risk")
HIGH_RISK_KINDS = {"sso", "scim", "oauth", "api"}
TEARDOWN_KINDS = ("sso", "scim", "oauth", "api", "service_account")
ASK_QUESTION = "Is this genuine disuse, or a seasonal, compliance, or archive exemption?"
KIND_LABELS = {"sso": "SSO", "scim": "SCIM", "oauth": "OAuth", "api": "API keys", "service_account": "service accounts"}

DEFAULTS = {
    "integrations": [],
    "sso_logins_90d": 0,
    "api_calls_90d": 0,
    "touches_customer_data": False,
    "regulated_data": False,
    "termination_clause": False,
    "auto_renew": False,
    "approved_primary": "",
    "billed": True,
    "notice_days": 30,
    "payment": "corporate_card",
    "category": "",
    "low_usage_since": None,
    "last_active_date": None,
    "renewal_date": None,
}


def load_offboard_config():
    return json.loads(CONFIG_PATH.read_text())


def whole(value):
    value = round(float(value), 2)
    if value == int(value):
        return int(value)
    return value


def fmt(value):
    if isinstance(value, float) and not float(value).is_integer():
        return f"{value:.2f}"
    return str(int(value))


def fmt_pct(value):
    if isinstance(value, float) and not float(value).is_integer():
        return f"{value:.1f}%"
    return f"{int(value)}%"


def parse_day(value):
    if not value:
        return None
    return date.fromisoformat(str(value)[:10])


def normalize_vendor(vendor):
    raw = {key: value for key, value in vendor.items() if key != "expected"}
    filled = dict(DEFAULTS)
    filled.update(raw)
    for key in ("vendor_id", "request_id", "name", "legal_name", "website", "monthly_spend",
                "paid_seats", "active_seats", "active_users", "business_owner"):
        if filled.get(key) in (None, ""):
            raise ValueError(f"{vendor.get('vendor_id', '?')} is missing {key}")
    owner = filled["business_owner"]
    if not isinstance(owner, dict):
        raise ValueError(f"{filled['vendor_id']} business_owner must be an object")
    filled["monthly_spend"] = whole(filled["monthly_spend"])
    filled["paid_seats"] = int(filled["paid_seats"])
    filled["active_seats"] = int(filled["active_seats"])
    filled["active_users"] = int(filled["active_users"])
    filled["sso_logins_90d"] = int(filled["sso_logins_90d"] or 0)
    filled["api_calls_90d"] = int(filled["api_calls_90d"] or 0)
    filled["notice_days"] = int(filled["notice_days"])
    filled["billed"] = bool(filled["billed"])
    filled["integrations"] = list(filled["integrations"] or [])
    return filled


def load_usage(path=USAGE_PATH):
    data = json.loads(Path(path).read_text())
    return date.fromisoformat(data["as_of"]), [normalize_vendor(vendor) for vendor in data["vendors"]]


def find_vendor(vendors, key):
    folded = key.casefold()
    for vendor in vendors:
        if folded in (vendor["vendor_id"].casefold(), vendor["request_id"].casefold(), vendor["name"].casefold()):
            return vendor
    raise KeyError(key)


def integration_kinds(vendor):
    found = set()
    for item in vendor["integrations"]:
        kind = item.get("kind")
        if item.get("active") and kind in TEARDOWN_KINDS:
            found.add(kind)
    if vendor["sso_logins_90d"] > 0:
        found.add("sso")
    if vendor["api_calls_90d"] > 0:
        found.add("api")
    return found


def seat_percent(vendor):
    if vendor["paid_seats"] <= 0:
        return None
    return whole(round(100 * vendor["active_seats"] / vendor["paid_seats"], 1))


def is_high_risk(vendor, kinds):
    if vendor["touches_customer_data"] or vendor["regulated_data"]:
        return True
    if kinds & HIGH_RISK_KINDS:
        return True
    return bool(vendor["termination_clause"])


def notice_facts(vendor, as_of, window_days):
    renewal = parse_day(vendor["renewal_date"])
    if renewal is None:
        return None, "none", None
    deadline = renewal - timedelta(days=vendor["notice_days"])
    if deadline < as_of:
        state = "past_due"
    elif deadline <= as_of + timedelta(days=window_days):
        state = "upcoming"
    else:
        state = "later"
    return deadline.isoformat(), state, (renewal - as_of).days


def classify_vendor(vendor, as_of, config=None):
    config = config or load_offboard_config()
    limits = config["thresholds"]
    vendor = normalize_vendor(vendor)
    flags = []
    last_active = parse_day(vendor["last_active_date"])
    days_idle = (as_of - last_active).days if last_active else None
    billed = vendor["billed"] and vendor["monthly_spend"] > 0
    if (billed and vendor["active_users"] <= limits["dormant_active_users"]
            and days_idle is not None and days_idle >= limits["dormant_days"]):
        flags.append("dormant")
    util = seat_percent(vendor)
    low_since = parse_day(vendor["low_usage_since"])
    low_days = (as_of - low_since).days if low_since else 0
    if (billed and util is not None and util < limits["underused_seat_percent"]
            and low_days >= limits["underused_days"]):
        flags.append("severely_underused")
    owner = vendor["business_owner"]
    if owner.get("status") in ("departed", "unassigned") or not str(owner.get("name") or "").strip():
        flags.append("orphaned")
    if str(vendor.get("approved_primary") or "").strip():
        flags.append("duplicate")
    deadline, notice_state, days_to_renewal = notice_facts(vendor, as_of, limits["renewal_notice_days"])
    low_usage = ("dormant" in flags or "severely_underused" in flags
                 or (billed and util is not None and util < limits["underused_seat_percent"]))
    if (vendor["auto_renew"] and days_to_renewal is not None
            and 0 <= days_to_renewal <= limits["renewal_notice_days"] and low_usage):
        flags.append("renewal_notice_risk")
    flags = [flag for flag in FLAG_ORDER if flag in flags]
    kinds = integration_kinds(vendor)
    high = is_high_risk(vendor, kinds)
    offboard = bool(set(flags) & {"dormant", "orphaned", "duplicate", "renewal_notice_risk"})
    if offboard:
        recommendation = "offboard_high_risk" if high else "offboard_standard"
    elif "severely_underused" in flags:
        recommendation = "rightsize"
    else:
        recommendation = "keep"
    annual = whole(vendor["monthly_spend"] * 12)
    if recommendation.startswith("offboard"):
        recoverable = annual
    elif recommendation == "rightsize" and vendor["paid_seats"] > 0:
        recoverable = whole(round(annual * (vendor["paid_seats"] - vendor["active_seats"]) / vendor["paid_seats"], 2))
    else:
        recoverable = 0
    routes = config["routes"]
    route = list(routes["high_risk" if high else "standard"]) if recommendation.startswith("offboard") else []
    return {
        "flags": flags,
        "recommendation": recommendation,
        "high_risk": high,
        "route": route,
        "annual_spend": annual,
        "recoverable_annual": recoverable,
        "days_since_use": days_idle,
        "seat_utilization_percent": util,
        "notice_deadline": deadline,
        "notice_state": notice_state,
        "active_kinds": [kind for kind in TEARDOWN_KINDS if kind in kinds],
    }


def business_owner_name(vendor, company=None, config=None):
    company = company or load_config()
    config = config or load_offboard_config()
    owner = vendor.get("business_owner") or {}
    if owner.get("status") == "active" and str(owner.get("name") or "").strip():
        return owner["name"].strip()
    role = config["orphan_owner_role"]
    raw = (company.get("approvers") or {}).get(role)
    if not raw:
        raise ValueError(f"no approver configured for orphaned owners ({role})")
    return raw


def names_for(vendor, result, company=None, config=None):
    company = company or load_config()
    config = config or load_offboard_config()
    names = {}
    for role in result["route"]:
        if role == "business_owner":
            names[role] = business_owner_name(vendor, company, config)
            continue
        key = (config.get("company_roles") or {}).get(role, role)
        raw = (company.get("approvers") or {}).get(key)
        if not raw:
            raise ValueError(f"no approver configured for {role}")
        names[role] = raw
    return names


def rank_vendors(vendors, as_of, config=None):
    ranked = [{"vendor": vendor, "result": classify_vendor(vendor, as_of, config)} for vendor in vendors]
    ranked.sort(key=lambda item: (-item["result"]["recoverable_annual"], item["vendor"]["name"]))
    return ranked


def idle_text(days):
    if days is None:
        return "never"
    return f"{days} day" if days == 1 else f"{days} days"


def format_route(vendor, result, names):
    lines = [
        f"{vendor['request_id']} {vendor['name']}",
        f"recommendation: {result['recommendation']}",
        f"flags: {', '.join(result['flags']) or 'none'}",
        f"route: {', '.join(result['route']) or 'none'}",
        f"high_risk: {'yes' if result['high_risk'] else 'no'}",
        f"annual_spend: {fmt(result['annual_spend'])}",
        f"recoverable_annual: {fmt(result['recoverable_annual'])}",
        f"days_since_use: {result['days_since_use'] if result['days_since_use'] is not None else 'none'}",
        f"seat_utilization_percent: {fmt_pct(result['seat_utilization_percent']).rstrip('%') if result['seat_utilization_percent'] is not None else 'none'}",
        f"notice_deadline: {result['notice_deadline'] or 'none'}",
    ]
    for role in result["route"]:
        lines.append(f"{role}: {names[role]}")
    lines.append(f"ask: {ASK_QUESTION}")
    return "\n".join(lines)


def format_audit(company, as_of, ranked):
    total = whole(sum(item["result"]["recoverable_annual"] for item in ranked))
    due = [item for item in ranked if item["result"]["notice_state"] in ("past_due", "upcoming")]
    lines = [
        f"{company} unused-vendor audit as of {as_of.isoformat()} [SYNTHESIZED]",
        (f"vendors: {len(ranked)}; recoverable annual savings $[ASSUMPTION] {fmt(total)}; "
         f"upcoming notice deadlines: {len(due)}"),
        "",
    ]
    for rank, item in enumerate(ranked, start=1):
        vendor, result = item["vendor"], item["result"]
        if result["seat_utilization_percent"] is None:
            seats = "n/a"
        else:
            seats = (f"{vendor['active_seats']}/{vendor['paid_seats']} "
                     f"({fmt_pct(result['seat_utilization_percent'])})")
        if result["notice_deadline"] is None:
            notice = "none"
        else:
            notice = f"{result['notice_deadline']} {result['notice_state'].replace('_', ' ')}"
        lines.append(f"{rank}. {vendor['name']} | {vendor['request_id']} | {result['recommendation']}")
        lines.append(f"   flags: {', '.join(result['flags']) or 'none'}")
        lines.append(
            f"   spend: ${fmt(vendor['monthly_spend'])}/mo, ${fmt(result['annual_spend'])}/yr [ASSUMPTION]; "
            f"recoverable ${fmt(result['recoverable_annual'])} [ASSUMPTION]"
        )
        lines.append(f"   idle: {idle_text(result['days_since_use'])}; seats: {seats}")
        lines.append(f"   notice deadline: {notice}")
        lines.append(f"   route: {', '.join(result['route']) or 'none'}")
        lines.append("")
    for item in due:
        state = item["result"]["notice_state"].replace("_", " ")
        lines.append(f"notice: {item['vendor']['name']} {item['result']['notice_deadline']} {state}")
    return "\n".join(lines).rstrip() + "\n"
