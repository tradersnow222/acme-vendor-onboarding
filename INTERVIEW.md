# Enterprise Vendor Management Automation

This is the original demo writeup. Acme is a demo company with synthesized people. A forking company should start with [README.md](README.md).

Enterprise Vendor Management is a governed vendor lifecycle in four stages: 1. do we even need a vendor? 2. onboard, 3. monitor usage and re-evaluate, 4. offboard or replace with Grok Bot. Built with Grok Bot and Grok Build (Cursor), using public and synthesized data only.

---

## The 5-minute version

**Problem:** Maya Chen (General Counsel) owns vendor onboarding. Current process takes 1-2 weeks (messy intake, manual research, late approvals). Leadership wants 1-2 days with clear audit trails. After the yes, reviews do not happen, and a vendor can keep access after the contract ends.

**How this solves it:** One path covers onboard, review, and exit. A script checks the request and routes it. A model can read public pages. A person approves in their own words. Later a person runs a review check, and the business owner decides to continue or leave. An exit stays open until each checklist item has proof and the exit approver has signed. Nothing runs those checks on a clock. The bot never approves, never signs, and never stores a secret.

**Flow:**

```mermaid
flowchart LR
    N[Need a vendor?<br/>PERSON then SCRIPT] --> A[Requester]
    A --> B[Intake and research<br/>SCRIPT and MODEL]
    B --> C[Approvers<br/>PERSON]
    C --> D[Recorded decision<br/>SCRIPT]
    D --> E[Record access<br/>PERSON]
    E --> F[Review check<br/>SCRIPT]
    F --> G[Continue or exit<br/>PERSON]
    G --> H[Proof and sign<br/>PERSON]
    H --> I[Close<br/>SCRIPT]
```

SCRIPT = code decides, MODEL = AI, PERSON = human decides

The RevenueCat demo (VR-0010) closed the same morning. The timeline is below. Review and exit are the next details block.

<details><summary>Onboarding flow, as first drawn</summary>

```mermaid
flowchart LR
    A[Requester] --> B[Grok Bot<br/>MODEL]
    B --> C[Research agent<br/>MODEL]
    C --> D[Manager + Security<br/>PERSON]
    D --> E[Recorded decision<br/>SCRIPT]
    E --> F[Status & digest<br/>SCRIPT]
    
    style A fill:#e1f5ff
    style B fill:#fff3e0
    style C fill:#fff3e0
    style D fill:#fce4ec
    style E fill:#e8f5e9
    style F fill:#e8f5e9
```

SCRIPT = code decides, MODEL = AI, PERSON = human decides

</details>

<details><summary>Who owns what</summary>

**Who cares about what:** Security cares about what agents can touch, LOB leaders care about cycle time and exception rate, and eng cares about integrations and ownership.

| Role | Owner | Notes |
|------|-------|-------|
| **Ops** | Maya Chen [SYNTHESIZED] | General Counsel; owns vendor onboarding process |
| **Security** | Lena Hoffmann [SYNTHESIZED] | Security & GRC Lead; approves when vendor touches customer data |
| **Eng** | Eng [SYNTHESIZED] | Repository owner; maintains automation |

</details>

<details><summary>How each step works</summary>

```mermaid
flowchart TD
    A[Requester] -->|message| B[Grok Bot<br/>Enterprise Vendor Management]
    B -->|validate fields| C[scripts/intake_check.py<br/>SCRIPT]
    C -->|complete| D[scripts/ticket.py<br/>SCRIPT]
    D -->|launch research| E[scripts/launch_research.py<br/>SCRIPT]
    E -->|via Cursor API| F[Cloud Agent<br/>build-research-pack<br/>MODEL]
    F -->|stop hook| G[scripts/notify_research_done.py<br/>SCRIPT]
    G -->|webhook POST| B
    B -.->|5-min fallback| H[scripts/fetch_pack.py<br/>SCRIPT]
    H -->|check pack| I[scripts/check_pack.py<br/>SCRIPT]
    I -->|route| J[scripts/route.py<br/>SCRIPT]
    J -->|request| K[scripts/request_approvals.py<br/>SCRIPT]
    K -->|notify| L[Manager PERSON<br/>Security PERSON]
    L -->|reply| B
    B -->|record| M[scripts/record_approval.py<br/>SCRIPT]
    M -->|close| N[scripts/ticket.py --close<br/>SCRIPT]
    N --> O[Status & Audit<br/>SCRIPT]
    
    style A fill:#e1f5ff
    style B fill:#fff4e6
    style C fill:#e8f5e9
    style D fill:#e8f5e9
    style E fill:#e8f5e9
    style F fill:#fff3e0
    style G fill:#e8f5e9
    style H fill:#e8f5e9
    style I fill:#e8f5e9
    style J fill:#e8f5e9
    style K fill:#e8f5e9
    style L fill:#fce4ec
    style M fill:#e8f5e9
    style N fill:#e8f5e9
    style O fill:#e8f5e9
```

**Label Legend:** SCRIPT = script runs locally | MODEL = cloud agent or bot | PERSON = human checkpoint

</details>

<details><summary>What happens, from the first message to a nudge</summary>

| You say | What runs | Who decides |
|---------|-----------|-------------|
| "Onboard Zendesk for 90-day pilot..." | Bot validates 5 fields (SCRIPT) | Requester answers follow-ups |
| "Launch research" | Cloud agent fetches public pages (MODEL) | None (public sources only) |
| (Pack ready) | Bot presents pack summary | Requester reviews |
| (Route for approval) | Bot notifies manager + Security if customer data (SCRIPT) | Manager + Security approve/reject |
| "Approved" or "Rejected" | Bot records decision with name + quote (SCRIPT) | None (recording only) |
| "Close ticket" | Bot closes when all approvers decided (SCRIPT) | None |
| "What's the status?" | Bot reads ticket + audit log (SCRIPT) | None |
| (Silence from approver) | Bot nudges after configured hours (SCRIPT) | Ops reviews |

</details>

<details><summary>All bot actions</summary>

| User Action | Script Run | Actor | Human Checkpoint |
|-------------|------------|-------|------------------|
| **Intake** | | | |
| Requester sends "Onboard Zendesk for 90-day pilot..." | `scripts/intake_check.py` validates five fields | SCRIPT | None (validation only) |
| Bot asks follow-up for missing fields (max 2 rounds) | `scripts/followup.py` picks questions | SCRIPT | Requester answers |
| Bot creates ticket when complete | `scripts/ticket.py` writes JSON | SCRIPT | None |
| **Research** | | | |
| Bot launches cloud agent via Cursor API | `scripts/launch_research.py` | SCRIPT → MODEL | None (dry run by default, --live flag required) |
| Cloud agent fetches public vendor pages | `.cursor/skills/build-research-pack` | MODEL | None (public sources only) |
| Agent stops → webhook notifies bot | `.cursor/hooks.json` → `scripts/notify_research_done.py` | SCRIPT | None |
| Bot falls back to polling every 5 min | `scripts/fetch_pack.py` checks agent status | SCRIPT | None |
| Bot validates pack against checklist | `scripts/check_pack.py` (R1-R11, source URLs) | SCRIPT | Requester reviews pack summary |
| **Approvals** | | | |
| Bot routes to manager (always) + Security (if customer data) | `scripts/route.py` | SCRIPT | None |
| Bot notifies each approver with pack summary | `scripts/request_approvals.py` | SCRIPT | Manager + Security review |
| Approver replies in their own words | Bot presents reply | BOT → PERSON | Bot never decides; person decides |
| Bot records decision with name + exact quote | `scripts/record_approval.py` | SCRIPT | None (recording only) |
| **Close-out** | | | |
| Requester withdraws request | `python3 -m scripts.ticket --withdraw <id> --by "<name>" --reason "<text>"` | PERSON | Requester's own words; script records it |
| Bot closes when all approvers decided | `scripts/ticket.py --close` | SCRIPT | None |
| **Status & Maintenance** | | | |
| Anyone asks bot "What's the status of VR-0001?" | `scripts/status.py` reads ticket + audit | SCRIPT | None |
| Bot nudges stale approvals (silence ≠ yes) | `scripts/stale_check.py` (configured hours) | SCRIPT | Approver gets reminder |
| Bot sends daily digest to Ops | `scripts/digest.py` lists open requests | SCRIPT | Ops reviews exceptions |
| **After approval** | | | |
| Record access, evidence, and the contract | `scripts/vendor_record.py` | PERSON | Named person records what was granted. An API key value is refused |
| Review check | `scripts/review.py --check` | SCRIPT | Opens a review when the schedule or a trigger says so. A person must run it |
| Review decision | `scripts/review.py --decide` | PERSON | Business owner only, in their own words |
| Open an exit | `scripts/offboard.py --open` | PERSON | Business owner only |
| Prove an exit item | `scripts/offboard.py --done` | PERSON | Business owner or a configured approver |
| Sign, then close | `scripts/offboard.py --sign`, then `--close` | PERSON, then SCRIPT | Sign-off is the exit role, and not the only person who recorded the proof |
| Register | `scripts/register.py` | SCRIPT | Lists approved vendors that have not exited |

</details>

<details><summary>What the bot can and can't do</summary>

The bot **CAN**:
- Collect the five required intake fields
- Ask follow-up questions (max 2 rounds) for missing or invalid fields
- Launch research via Cursor API with `--live` flag
- Present research pack summary to requester and approvers
- Record approver decisions with name, decision, timestamp, exact quote
- Generate status reports and daily digest

The bot **CANNOT**:
- Approve a vendor (only named people approve)
- Guess or invent missing intake fields
- Fill in approver name or decision on someone's behalf
- Send email on its own. The only email is the optional approval notice from `scripts/approval_notice.py`, off until the `APPROVAL_SMTP_*` settings are set
- Touch private data or vendor portals
- Run live research (research is a dry run unless --live)

</details>

<details><summary>Guardrails</summary>

- **Impossible:** Bot has no private data access. Email is opt-in (approval notices only, off by default) and an email reply never counts as an approval. Approvals stored with hash; changes invalidate.
- **Check:** Scripts validate 5 fields, check pack (R1/R3/R4/R10 + source URLs), gate routing, cross-check intake vs R3.
- **Rule:** `.cursor/rules/` define policy (5 fields, R1-R11, manager always + Security when customer data, public sources only).
- **Person:** Requester confirms before research. Manager + Security approve in their own words. Ops reviews digest.

</details>

<details><summary>Four-layer detail</summary>

**1. Impossible (technical blocks)**
- Email is opt-in: `scripts/approval_notice.py` sends an approval notice (vendor, decision needed, review link) only when the `APPROVAL_SMTP_*` settings are set. It never carries bank, tax, password or contract data, and approvals are never taken from an email reply
- Bot has no write access to private data sources
- Approval decisions stored with hash of intake + pack; changes invalidate approval

**2. Check (script validation before action)**
- `scripts/intake_check.py` validates all five fields before routing
- `scripts/check_pack.py` validates R1, R3, R4, R10 present and every row has source URL
- `scripts/route.py` gates on intake complete + pack complete + business owner is named person
- `scripts/route.py` cross-checks intake `touches_customer_data` vs pack R3 (mismatch routes to Security)

**3. Rule (documented policy in `.cursor/rules/`)**
- `intake-policy.mdc`: Five fields, valid values, max 2 follow-up rounds
- `research-checklist.mdc`: R1-R11 items, must-haves, public sources only
- `approval-policy.mdc`: Manager always, Security when customer data, silence never counts
- `data-boundaries.mdc`: Public sources only, no NDA content, no API keys in repo, cloud agent public URLs only

**4. Person (human decision point)**
- Requester confirms vendor and pilot details before research launches
- Requester reviews pack summary (especially "not found" items)
- Manager and Security approve or reject in their own words
- Ops reviews daily digest (open requests, exceptions, days open)

</details>

<details><summary>Full VR-0010 timeline</summary>

**Proof (VR-0010 RevenueCat):** Opened 10:37:41 PT, closed 10:45:00 PT (about 7 min). Requester: Matt Snow (demo requester, recorded as Support Lead). Pack: 10:37:50 to 10:41:29 (about 3.5 min), check PASS (12 rows, 0 not found). Approvals: Daniel Okafor + Lena Hoffmann (both approved_with_conditions). Audit: 7 rows (4 script, 1 model, 2 person). Exceptions: 0.



Request opened **2026-10-11 10:37:41 PT**, closed **10:45:00 PT** (~7 minutes).

**Requester:** Matt Snow (demo requester, recorded as Support Lead)  
**Vendor:** RevenueCat  

**Intake:** passed (5 fields).

**Research pack:** Built via cloud agent 10:37:50 to 10:41:29 (about 3.5 minutes). Pack check: **PASS** (12 rows, 0 not found).

**Routing:** Manager + Security (customer data = yes).

**Approvals:**
- **Daniel Okafor** [SYNTHESIZED], Director of Customer Support: **approved_with_conditions**, 2026-10-11 10:44 PT  
  - Condition: "AI sub-processors (OpenAI, Anthropic) reviewed before customer data goes in"
- **Lena Hoffmann** [SYNTHESIZED], Security & GRC Lead: **approved_with_conditions**, 2026-10-11 10:45 PT  
  - Condition: "Need to review subprocessors first"

**Audit log** (`runs/VR-0010/audit.csv`):
- 7 rows total: 4 script, 1 model, 2 person

**Days open:** 0.0 (same day).  
**Exceptions:** 0.

</details>

<details><summary>Keep and exit a vendor</summary>

Approval sits in the middle. Someone still has to record what the vendor can reach, notice when a review is due, and take the access back when you leave.

**Record.** A named person logs each access, the evidence and when it expires, the contract end, and the notice period. The access kinds the script accepts are `sso_app`, `oauth_scope`, `api_key`, and `integration`. An API key is stored by name. The value is refused.

**Review.** `review --check` opens a review when the months in `lifecycle.review_months` have passed. It also opens early when evidence has expired, the renewal notice window has started (`renewal_lead_days` before the notice date), the sub-processor names you pass differ from the saved list, or you pass an incident. The daily digest does not list a due review. `review --due` reads tickets and writes nothing. It lists open exits, reviews already open, and reviews whose scheduled date is today or earlier. It does not list an expired report or a renewal unless the schedule is due or a review is already open. A person runs `--check` to open one ticket.

**Decide.** Only the business owner records `continue`, `continue_with_conditions`, or `exit`, and the script requires their words. A condition is stored on that review. The status view does not chase it. If the trigger is still true, the next check can open another review. An `exit` decision opens the offboarding case. After that, another review decision is refused.

**Exit.** The checklist starts from the access list, plus data return, the contract notice, and any lines in `lifecycle.offboarding_by_tier` and `offboarding_adverse`. The business owner or a configured approver records proof on each item. Sign-off is the approver for `lifecycle.exit_signoff_role` (security when that key is absent). On the Acme demo that person is Lena Hoffmann. If one person recorded every proof, that person cannot also sign. `--close` refuses until every item has proof and the signature matches the checklist as it stands. Access added while the case is open adds a revoke item and clears the signature, so someone signs the list as it stands.

**The Zendesk sample** is the long case. A support tool holds customer email. A review opens when the SOC 2 report has expired and a new sub-processor appears. The owner keeps it, with a condition stored on the review. Later a notice says OAuth tokens were stolen, and the owner opens an adverse exit. **The Figma sample** is the short case. Internal mockups, manager only, approved the same day.

**Prove the demo.** `make eval` runs the real scripts on the samples in a scratch folder and prints `lifecycle check: 17 of 17 PASS` on the Acme config and on `examples/company.sample.json`. That count is 17 steps in one order. It is not a model grade. An approval is recorded only when the name is the person already on the route. Exit sign-off is recorded only from the approver for `lifecycle.exit_signoff_role` (security when that key is absent). On the Acme demo that signer is Lena Hoffmann. On the Northwind sample that signer is Evan Cho. The register step uses `company_name` from the config.

</details>

<details><summary>What is live, synthesized, or public</summary>

**Mocked / Synthesized / Live:**

| Component | Status | Notes |
|-----------|--------|-------|
| **Bot, scripts, cloud agent** | Live | Real Grok Bot, local Python scripts, Cursor API (`--live` flag) |
| **Sample requesters, approvers, pilot details** | Synthesized | Fictional Acme people labeled `[SYNTHESIZED]` in `data/samples/` |
| **Vendor websites, public pricing, trust pages** | Live | Real public pages (Zendesk, Figma, Asana, RevenueCat) |

<details><summary>Complete component status</summary>

| Component | Status | Notes |
|-----------|--------|-------|
| **Grok Bot intake** | Live | Enterprise Vendor Management bot; `make run` replays sample messages |
| **Field validation** | Live | `scripts/intake_check.py`, runs locally |
| **Follow-up picker** | Live | `scripts/followup.py`, runs locally |
| **Research pack template** | Live | `templates/research_pack.json` (R1-R11) |
| **Pack checker** | Live | `scripts/check_pack.py`, validates must-haves + source URLs |
| **Cloud agent (via API)** | Live | Cursor API with `--live` flag; dry run by default |
| **Public data sources** | Live | Real vendor websites, trust pages, pricing (public only) |
| **Webhook notification** | Live | `.cursor/hooks.json` stop hook → `scripts/notify_research_done.py` |
| **Sample requesters & approvers** | Synthesized | Fictional Acme people, labeled `[SYNTHESIZED]` in `data/samples/` |
| **Sample vendors** | Mixed | Real public companies (Zendesk, Figma, Asana, RevenueCat); pilot details synthesized |
| **Zendesk research pack** | Public | Hand-run from public pages 2026-10-08; kept as expected pack in samples |
| **Approval routing** | Live | `scripts/route.py`, runs locally |
| **Approval recorder** | Live | `scripts/record_approval.py`, runs locally |
| **Audit log** | Live | `scripts/status.py` appends rows, runs locally |
| **Status generator** | Live | `scripts/status.py` reads ticket + audit, runs locally |
| **Manager approvals in bot** | Live | Real humans in production; played by Matt in demo |
| **Security approvals in bot** | Live | Real Security team in production; played by Matt in demo |
| **Approvals in `make run`** | Live | Stops waiting on the approvers; `scripts/record_approval.py` records each named person's words |

</details>

</details>

---

## Reference

<details><summary>Folder Layout</summary>

```
enterprise-vendor-management/
├── scripts/                    # Python scripts (intake, routing, approvals, audit, status, Cursor API)
├── tests/                      # Unit tests (make test)
├── data/samples/               # Sample vendor requests (synthesized)
├── templates/                  # Research pack template
├── config/                     # Company name, approvers, stale hours, data-sensitivity rule
├── tickets/                    # One JSON file per request (output, git-ignored)
├── packs/                      # Research packs (output, git-ignored)
├── runs/                       # Audit logs and agent run files (output, git-ignored)
├── .cursor/
│   ├── rules/                  # Cursor rules (8 files)
│   ├── skills/                 # Skills (3)
│   └── hooks.json              # Stop hook → notify_research_done.py
├── Makefile                    # make setup, test, run, validate, route, status, audit, clean
├── AGENTS.md                   # Agent guidelines (git workflow, data boundaries, approval policy)
└── README.md                   # This file
```

</details>

<details><summary>Rules vs Scripts</summary>

**Rules explain policy** (`.cursor/rules/*.mdc`): five required fields, what counts as valid, who must approve, what "enough research" means, data boundaries.

**Scripts enforce the rules** (`scripts/*.py`): validate intake, check pack, route approvals, record decisions, generate audit log.

The bot reads the rules to word follow-up questions and pack summaries. The scripts are the source of truth for validation and routing.

</details>

<details><summary>How to Run</summary>

Python 3.9 or newer. No pip installs. Run every command from repo root.

### 1. Set up

```bash
make setup
```

Output: `✓ Project structure ready`

### 2. Test

```bash
make test
```

Without make: `python3 -m unittest discover -s tests -t . -v`. Last line should be `OK`. `make test-fork` runs the same suite with `VENDOR_MANAGEMENT_CONFIG=examples/company.sample.json`.

### 3. Stage 1: do we even need a vendor?

```bash
make need SAMPLE=figma   # buy
make need SAMPLE=otter   # skip: a meeting tool plus Grok Bot cover it
```

A renewal review asks the same question: pass `--need-check <sample or JSON>` with `scripts.review --decide`. A `skip` answer only allows `exit`.

### 3b. Trace one sample

```bash
make run SAMPLE=zendesk
make run SAMPLE=figma
make run SAMPLE=asana
```

Each step prints one numbered line, labeled `[script]`, `[model]`, or `[person]`.

- `zendesk`: Worked example (one follow-up round, manager + Security, approved with conditions)
- `figma`: Clean request (no follow-ups, manager only, approved)
- `asana`: Exception (missing business owner, chased in round 1)

`make run` is always a dry run: no network, no key. Temp folders printed in steps 3 and 8.

### 4. Step by step

These write to `tickets/`, `packs/`, and `runs/` (git-ignored).

```bash
python3 -m scripts.ticket zendesk
python3 -m scripts.launch_research --ticket VR-0001
python3 -m scripts.fetch_pack --ticket VR-0001 --reply-file <saved reply>
python3 -m scripts.status --ticket VR-0001
```

1. `scripts.ticket` writes `tickets/VR-0001.json`
2. `scripts.launch_research` prints Cursor API request (dry run)
3. `scripts.fetch_pack` pulls pack from agent reply into `packs/VR-0001/`, writes to ticket if pack check passes
4. `scripts.status` prints status from ticket and `runs/VR-0001/audit.csv`

### 5. Approvals, close-out, maintenance

```bash
python3 -m scripts.request_approvals --ticket VR-0001
python3 -m scripts.record_approval --ticket VR-0001 --role manager --name "<name>" --decision approved --quote "<exact words>"
python3 -m scripts.ticket --close VR-0001
python3 -m scripts.stale_check [--record]
python3 -m scripts.digest
```

1. `scripts.request_approvals` routes ticket, records when each request went out
2. `scripts.record_approval` only records decision a named person already gave. `--decision` is `approved`, `approved_with_conditions`, or `rejected`. Repeat `--condition` for each condition.
3. `scripts.ticket --close` records final decision once every approver decided
4. `scripts.stale_check` lists approvals due a nudge. Silence ≠ yes. `--record` writes nudges to ticket and audit log.
5. `scripts.digest` prints daily Ops digest of every open request

### 6. After approval: record, review, exit

These run only on an approved, closed ticket. `make eval` runs them for the samples and prints `lifecycle check: 17 of 17 PASS` on the Acme config and on `examples/company.sample.json`. The register step uses `company_name` from the config.

```bash
python3 -m scripts.vendor_record --ticket VR-0002 --by "<business owner>"
python3 -m scripts.review --ticket VR-0002 --check
python3 -m scripts.review --ticket VR-0002 --decide continue --by "<business owner>" --quote "<their words>"
python3 -m scripts.offboard --ticket VR-0002 --open --reason normal --by "<business owner>" --quote "<the owner's words>"
python3 -m scripts.offboard --ticket VR-0002 --done 1 --proof "<where the proof is>" --by "<business owner or configured approver>"
python3 -m scripts.offboard --ticket VR-0002 --sign --quote "<their words>" --by "<exit sign-off approver>"
python3 -m scripts.offboard --ticket VR-0002 --close
python3 -m scripts.register
```

Only the business owner records the review decision and opens the exit. The business owner or a configured approver records proof. Sign-off is the approver for `lifecycle.exit_signoff_role` (security when that key is absent). If one person recorded every proof, that person cannot also sign. `--close` refuses until every item has proof and the signature matches the checklist as it stands. A condition on a review is stored on that review. The digest does not list due reviews. `review --due` lists open exits, reviews already open, and reviews whose scheduled date is today or earlier. It does not list an expired report or a renewal unless the schedule is due or a review is already open.

Add `--help` to any command for options and examples.

### Dry run vs live

Dry run is default everywhere. `--live` is the only way to spend money. Key comes only from `CURSOR_API_KEY` environment variable, never from file or flag.

```bash
python3 -m scripts.launch_research --ticket VR-0001 --live
python3 -m scripts.fetch_pack --ticket VR-0001 --live
```

Run `launch_research --live`, wait for agent, then run `fetch_pack --live`. If `fetch_pack` exits code 3, agent still running; run again later.

### Research completion webhook

When research agent stops, webhook notifies vendor bot immediately instead of waiting for 5-minute polling check. Hook runs automatically via `.cursor/hooks.json`.

Set these environment variables as Cursor cloud agent secrets:

- `VENDOR_MANAGEMENT_WEBHOOK_URL`: Webhook endpoint URL
- `VENDOR_MANAGEMENT_WEBHOOK_SECRET`: Secret key sent in webhook header
- `VENDOR_MANAGEMENT_WEBHOOK_KEY_HEADER` (optional): Header name for secret (default: `X-Webhook-Key`)

The older `ACME_WEBHOOK_URL`, `ACME_WEBHOOK_SECRET` and `ACME_WEBHOOK_KEY_HEADER` are still read when the new names are unset.

Webhook POSTs JSON: `{"ticket_id": "VR-0001", "status": "completed"}`. Never sends pack contents. Hook always exits successfully, never fails agent run. If URL or secret not set, hook does nothing. 5-minute polling remains as fallback.

### Live flags

**Intake and routing:** Always live (local scripts, no API calls).

**Research:** `--live` required for Cursor API calls (costs money).

**Approvals in bot:** Live (real people respond). In `make run`: mocked (pre-set replies in samples).

</details>

<details><summary>Development Workflow</summary>

See `.cursor/rules/git-workflow.mdc` and `AGENTS.md` for full details.

**Summary:**
- Work on a new branch for every change
- Open a pull request for Matt to review
- Never commit or push directly to `main`
- Never merge your own pull request
- Never force-push
- Write small, focused commits with clear messages explaining **why**

</details>

---

## Tradeoffs and Next Steps

### Tradeoffs

**Condition tracking before start date**
- Built: Each approval condition has a status of `pending`, `complete`, or `waived`. `scripts/mark_condition.py` sets it. `scripts/status.py` and `scripts/stale_check.py` flag a ticket whose start date is within 3 days, or already past, while a condition is still pending.

**JSON tickets vs Jira/ServiceNow**
- Current: Local JSON files in `tickets/` (git-ignored), no external system integration
- Works for demo and pilot, but Ops likely wants one place for all vendor requests
- Next: Connect to Jira or ServiceNow as system of record, scripts read/write tickets there

**Key rotation**
- Built: `config/company.json` stores an optional `api_key_rotated_on` date (synthesized demo value). `scripts/digest.py` warns when that date is 80 or more days old, against a 90-day rotation policy.

**Pilot cost estimates**
- Current: Hand-calculated from public pricing (labeled `[ASSUMPTION]`)
- Already in place: `config/company.json` maps `tiering.extra_approvers.spend_threshold` to finance, and `scripts/tier.py` adds finance when that trigger fires on a high-tier request. No separate budget gate added.

**Duplicate vendor detection**
- Built: Creating a ticket checks `tickets/` for an open or approved request with the same vendor name, case-insensitive. A match prints a warning, sets `duplicate_of`, and adds an audit row. Creation is not blocked.

**Email notifications**
- Built: optional Slack and email approval notice (`scripts/approval_notice.py`), off until the `APPROVAL_*` settings are set. A failed send is logged and does not change the review
- Approvals are still recorded only from a named person's own words, never from an email reply

### Next Steps

1. **Validate with Maya:** Confirm five fields sufficient, research checklist complete, approval routing correct
2. **Run live pilot:** Pick 3-5 real vendor requests, run with `--live` flag, track cycle time and exceptions
3. **Connect Jira/ServiceNow:** Replace JSON tickets with external system integration
4. **Add condition tracking:** Built. Conditions can be marked pending, complete, or waived, and status and stale check flag a pending condition within 3 days of the start date.
5. **Rotate API key:** Built. Digest warns when `api_key_rotated_on` is 80 or more days old (90-day policy).
6. **Budget approval gate:** Already in place. `spend_threshold` routes to finance through `scripts/tier.py` and `config/company.json`. No separate gate added.
7. **Duplicate detection:** Built. Ticket creation warns when an open or approved ticket already exists for the same vendor.

---

## License

See [LICENSE](LICENSE) and [DATA-HANDLING.md](DATA-HANDLING.md).
