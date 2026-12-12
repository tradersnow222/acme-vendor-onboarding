# Enterprise Vendor Management

One governed record for a vendor's whole life: should we even buy it, who approved it, is it still worth paying for, and how we got out. Scripts decide, named people approve in their own words, and every step lands in an audit log.

Acme is a demo company with synthesized people. Northwind Goods is the fork sample config, also with synthesized people. Vendor facts come from public pages. Python 3.9 or newer, standard library only, no pip installs.

![Dry run of the real scripts across all four stages: need check, onboard, usage audit and review, offboard](docs/demo/demo.gif)

A real terminal recording of the real scripts, run against the fork sample config. Nothing is sent, no API key is read, and it costs nothing. Recording script: [`docs/demo/record-demo.sh`](docs/demo/record-demo.sh).

## The lifecycle in four stages

| Stage | Question | Who decides | Main commands |
|---|---|---|---|
| 1. Do we even need a vendor? | Does an existing tool, an internal build, or an AI agent like Grok Bot already cover it? | A named owner: `skip`, `partly` or `buy` | `scripts.need_vendor` |
| 2. Onboard | What does it touch, which tier, who must sign? | Scripts route; named approvers decide | `scripts.run`, `scripts.tier`, `scripts.record_approval`, `scripts.ticket --close` |
| 3. Monitor usage and re-evaluate | Is it still used, still safe, still needed? | The business owner, at each review | `scripts.usage_audit`, `scripts.review` (asks the stage 1 question again) |
| 4. Offboard or replace with Grok Bot | Revoke, export, cancel, prove it | Owner opens; a named approver signs | `scripts.offboard`, `scripts.offboard_run` |

## Quickstart

Run from the repo root. Every command is a dry run on synthesized data.

```bash
# 1. Do we even need a vendor?
make need SAMPLE=figma     # buy: nothing we have gives designers a shared canvas
make need SAMPLE=otter     # skip: the meeting tool already transcribes, Grok Bot writes the summary

# 2. Onboard
make run SAMPLE=figma      # low risk: manager only; stops at the approver
make run SAMPLE=zendesk    # customer data: manager and security
make run SAMPLE=otter      # the one Security rejects

# 3. Monitor usage and re-evaluate
python3 -m scripts.usage_audit                       # rank dormant and underused paid vendors
python3 -m scripts.review --ticket <id> --check      # open a review when due or a trigger fires
python3 -m scripts.review --ticket <id> --decide continue --by <owner> --quote <words> --need-check figma

# 4. Offboard or replace with Grok Bot
python3 -m scripts.offboard_run lumen                # replay a dormant vendor to a proven teardown
python3 -m scripts.offboard --ticket <id> --open --reason normal --by <owner> --quote <words>

# Prove all of it
make test                  # unit tests (they pin the shipped demo config)
make test-fork             # the same suite with VENDOR_MANAGEMENT_CONFIG=examples/company.sample.json
make eval                  # lifecycle check: 19 of 19 PASS, with the real scripts
```

## Stage 1: do we even need a vendor?

Before a request is onboarded, and again at every renewal review, a named person weighs three alternatives and records one decision:

- **existing tool**, **internal build**, and **AI agent** (for example Grok Bot), each with an option, a verdict (`covers`, `partly`, `no`) and a reason;
- a decision of `skip`, `partly` or `buy`, a named approver, and a rationale in their words.

The script refuses a missing alternative, a missing or bot approver, a thin rationale, a `buy` when something already covers the need, and a `skip` when nothing does. `--log` writes one audit row. At a review, `--need-check` attaches the same answer to the decision, and a `skip` answer only allows `exit`. The two samples live in `data/samples/need/`: an honest `buy` (Figma) and a `skip` that a meeting tool plus Grok Bot replace (Otter.ai).

## How it works

The bot talks. The agent researches. Scripts decide. People approve.

1. **Need check.** A named owner answers stage 1. (person, then script)
2. **Ask.** The Grok Bot takes the request. A script checks five intake fields and will not route an incomplete one. (bot, then script)
3. **Research.** A cloud agent reads the vendor's public pages, and a script checks the pack. (model, then script)
4. **Tier and route.** A script scores 11 factual answers and picks the tier and the approvers. The requester never picks a tier. (script)
5. **Approve.** A named person decides in their own words. Placeholder quotes like `.` are refused. (person, then script)
6. **Watch.** Reviews open on a schedule, or early on expired evidence, a renewal window, a sub-processor change, or an incident. The usage audit ranks idle spend. (person, then script)
7. **Exit.** Each recorded access becomes a revoke line. Close waits for proof on every line and a named signature. (person, then script)

Every audit row is labeled `script`, `model` or `person`. [INTERVIEW.md](INTERVIEW.md) has the diagrams and the long write-up.

## Pairs with the Grok Bot template

The Enterprise Vendor Management Grok Bot template is the front door: it talks to requesters and approvers in chat and calls these scripts. This repo is the system of record: the rules, the tickets, the audit log, and the checks. The bot plays the scripts' answers back. It never picks a tier, approves a vendor, marks a proof, or signs an exit.

## Risk tiers

| | Low | Medium | High |
|---|---|---|---|
| What puts it here | No data, or internal data only. | Personal data, SSO or OAuth or a write API, spend at or over the threshold, sub-processors, or an unapproved country. | Regulated data, privileged access, AI training on our data, or critical impact. |
| Who approves | Manager | Manager and Security | Manager, Security, Legal and Privacy |
| Review schedule (demo) | 24 months | 12 months | 12 months |

A blank or "not sure" answer moves the tier up, never down. Auto-decide is off by default. The company sets the policy in `config/company.json`.

## Safety

- **Dry run by default.** Research reads public pages. Nothing is sent unless you pass `--live` with `CURSOR_API_KEY` set.
- **A human for anything irreversible.** The bot never approves, never signs, and never stores a bank detail, tax ID, SSN, password or API key value. Silence is never a yes.
- **Trace everything.** Who, when, what they saw, and what it cost, in `runs/<id>/audit.csv`.
- **Real data stays out.** See [DATA-HANDLING.md](DATA-HANDLING.md).

To run one review with your own company, follow [PILOT.md](PILOT.md).

## Setup and reference

<details><summary>Set it up for your company</summary>

A company can fork this repo and run Enterprise Vendor Management on its own machine: check intake, open a ticket, launch a research pack, route an approval, and record the decision. The same scripts then record access, a review, and an exit. No extra services. Python 3.9 or newer and the standard library only.

### Quickstart

Prerequisites: Python 3.9 or newer, git, and make. No pip installs. Run every command from the repo root.

### Environment variables

The sample walk below needs none of them. Slack and email notices stay off until the `APPROVAL_` variables in [DATA-HANDLING.md](DATA-HANDLING.md) are set.

| Variable | When |
|---|---|
| `VENDOR_MANAGEMENT_CONFIG` | Path to your company JSON. The older `VENDOR_ONBOARDING_CONFIG` is still read when this is unset. Default is `config/company.json`. See [PILOT.md](PILOT.md). |
| `VENDOR_MANAGEMENT_REPO` | Repo URL the research agent clones. The older `VENDOR_ONBOARDING_REPO` is still read when this is unset. Default is `git remote get-url origin`, with any credentials removed. |
| `CURSOR_API_KEY` | Only if you pass `--live`. Dry run is the default and sends nothing. |
| `APPROVAL_SLACK_WEBHOOK_URL` | Slack incoming webhook for an approval notice. Unset skips Slack. |
| `APPROVAL_SMTP_HOST` | SMTP host for an approval notice. Unset skips email. Port, user, password, and from are in [DATA-HANDLING.md](DATA-HANDLING.md). |
| `APPROVAL_REVIEW_BASE_URL` | Prefix of the review link in an approval notice. |
| `VENDOR_MANAGEMENT_WEBHOOK_URL`, `VENDOR_MANAGEMENT_WEBHOOK_SECRET`, `VENDOR_MANAGEMENT_WEBHOOK_KEY_HEADER` | Research-done webhook for the cloud agent hook. The older `ACME_WEBHOOK_*` names are still read when these are unset. |

### Set your company

Edit `config/company.json`:

- `company_name`
- `approvers`. One string per role: `Name [SYNTHESIZED], Title`. Include manager, security, and any other role you use.
- `approver_emails`. Optional address per role, used when email notices are on. The demo uses `@example.com` placeholders.
- `always_route`. Roles that always approve. The demo is `["manager"]`. Add a role here when it should approve every vendor.
- `stale_after_hours`. Hours of silence before a nudge. Silence is never a yes.
- `data_sensitivity`. Which intake field and pack flag add `security_role`. The demo adds security when `touches_customer_data` is true or the pack flag `r3_shows_personal_data` is true.
- `lifecycle`. Review schedule and exit checklist. `review_months` is the months between reviews for each tier (demo: 24 for low, 12 for medium and high), counted from approval or the last continue. `renewal_lead_days` is how many days before the contract notice date a check opens a review early (demo: 30). `offboarding_by_tier` and `offboarding_adverse` are extra exit lines. `exit_signoff_role` is who signs an exit. When that key is absent, the role is security. On the Acme demo that person is Lena Hoffmann. On the Northwind sample that person is Evan Cho. Evidence dates are not in this file. Record them on the ticket with `vendor_record --evidence` (the report name, the date it was issued, and the date it expires). An expired date is one reason a check opens a review. If `lifecycle` is missing, the scripts fall back with no warning: tier medium, 12 months, 30 days, and no extra exit lines.

`examples/company.sample.json` has a `_comments` note on each of these. Scripts ignore `_comments`.

Rows written for access, evidence, a contract, sub-processors, a review, and an exit take `people_label` from the config when that label is PUBLIC, SYNTHESIZED, or ASSUMPTION. Approval, close-out, and withdraw still write `SYNTHESIZED`. Close-out and withdraw leave out what was seen and who else could do the step.

A ticket is created from a sample name (`figma`, `zendesk`, `asana`, `otter`). There is no command that turns a fresh sentence into a ticket. To practice with another vendor, copy a file in `data/samples/`, keep the same JSON shape, and pass its short name to `python3 -m scripts.ticket`.

`make test` checks the shipped Acme demo and pins it, so a config you export does not break the demo-data tests; `tests/test_fork_config.py` runs your exported config (or `examples/company.sample.json`) through the need check and the whole lifecycle. `make test-fork` runs the suite with the sample set. `make eval` is 19 of 19 on that demo and on `examples/company.sample.json`. The register step uses `company_name` from the config.

</details>

<details><summary>Run one vendor end to end</summary>

The sample start date is 2026-10-26, so these commands pin the clock to 2026-10-09. Research stays a dry run. The pack is the committed sample, loaded through `--reply-file`.

```bash
make setup
python3 -m scripts.intake_check figma --today 2026-10-09
python3 -m scripts.ticket figma
python3 -m scripts.launch_research --ticket VR-0002
python3 - <<'PY'
import json
from pathlib import Path
sample = json.loads(Path("data/samples/vr-0002-figma.json").read_text())
pack = {"request_id": sample["request_id"], "rows": sample["expected"]["pack"]["rows"]}
log = Path("data/samples/vr-0002-figma-fetch-log.csv").read_text()
path = Path("runs/quickstart")
path.mkdir(parents=True, exist_ok=True)
(path / "reply.md").write_text(
    "```json\n" + json.dumps(pack, indent=2) + "\n```\n\n```csv\n" + log + "```\n"
)
PY
python3 -m scripts.fetch_pack --ticket VR-0002 --reply-file runs/quickstart/reply.md
python3 -m scripts.request_approvals --ticket VR-0002 --at 2026-10-09T14:00:00-07:00 --today 2026-10-09
python3 -m scripts.record_approval --ticket VR-0002 --role manager \
  --name "Daniel Okafor [SYNTHESIZED]" --decision approved \
  --quote "Approved for the 90-day pilot." --at 2026-10-09T14:50:00-07:00
python3 -m scripts.ticket --close VR-0002 --at 2026-10-09T14:51:00-07:00
python3 -m scripts.status --ticket VR-0002
```

Use your approver's own name and words. The script only records a decision a named person already gave.

`make run SAMPLE=<name>` traces a sample up to its approvers and stops there. It prints the `record_approval` and `ticket --close` commands for that run's scratch folders. Nothing is decided until a named person's words are recorded. `make run SAMPLE=otter` is the case Security rejects.

Once a vendor is approved, record what it was given, its security evidence, and its contract term. Offboarding needs the access list to know what to revoke:

```bash
python3 -m scripts.vendor_record --ticket VR-0002 --by "Marcus Bell [SYNTHESIZED]" \
  --access sso_app "Figma SAML app in Okta" --evidence "SOC 2 Type II report" 2026-06-30 2027-06-30 \
  --contract 2027-01-24 30
```

Record an API key by its name, never the key itself. The access kinds the script accepts are `sso_app`, `oauth_scope`, `api_key`, and `integration`.

The sample decision times are 2026-10-09. A ticket created on a later day and closed at that sample time can show a negative days-open. The recorded decision is still `approved`.

Tickets land in `tickets/`, packs in `packs/`, and the audit log at `runs/<id>/audit.csv`. See [DATA-HANDLING.md](DATA-HANDLING.md). The longer demo writeup is in [INTERVIEW.md](INTERVIEW.md).

</details>

<details><summary>Keep a vendor: review and register</summary>

`python3 -m scripts.review --ticket <id> --check` opens a review when one is due. The schedule is `lifecycle.review_months` by tier in the config (demo: 24 months for low, 12 for medium and high), counted from approval or the last review. A check opens the review early when:

- evidence has expired;
- the renewal notice date is within `renewal_lead_days`;
- the sub-processor names passed with `--subprocessor` differ from the snapshot saved with `vendor_record --subprocessor`;
- an `--incident` is given.

Every opened review also asks the stage 1 question again. Pass `--need-check <sample or JSON>` with `--decide` to record the answer on the review. A `skip` answer refuses `continue`: the only decision left is `exit`.

Only the business owner records the outcome, in their own words: `--decide continue`, `continue_with_conditions` (with `--condition`), or `exit` (with `--reason normal|adverse`). An exit opens the offboarding case. Once an exit case exists, every review decision is refused.

A condition on `continue_with_conditions` is stored on that review. The status view does not chase it. If the evidence is still expired, or the renewal window is still open, the next `--check` can open another review. `digest` and `stale_check` do not list due reviews. `python3 -m scripts.review --due` reads the tickets and writes nothing. It lists open exits, reviews already open, and reviews whose scheduled date is today or earlier. It does not list an expired report or a renewal on its own. Those show up only when the schedule is due or a review is already open.

`python3 -m scripts.register` lists every approved vendor that has not exited, with its tier, owner, next review date, and renewal date.

`make eval` drives the samples through the whole lifecycle with the real scripts in a scratch folder. It covers a need check ending in buy and one ending in skip, a real approve, a real reject, reviews ending in continue and in exit, a due list, and an exit case that stays open until every proof and the sign-off are in, even when access is added or a proof is replaced after signing. A non-owner cannot open an exit, and a review cannot be decided once an exit exists. It ends with `lifecycle check: 19 of 19 PASS` on the shipped Acme config and on `examples/company.sample.json`. The register step uses `company_name` from the config. It does not grade a model. An approval is recorded only when the name is the person already on the route. Exit sign-off is recorded only from the approver for `lifecycle.exit_signoff_role` (security when that key is absent). On the Acme demo that signer is Lena Hoffmann. On the Northwind sample that signer is Evan Cho.

</details>

<details><summary>End a vendor: offboarding</summary>

1. Open. `python3 -m scripts.offboard --ticket <id> --open --reason normal|adverse --by <name> --quote <the owner's words>` opens an exit case on an approved vendor. Only the business owner can open it. The checklist has one revoke item per recorded access entry, data return or deletion, and the contract notice. `lifecycle.offboarding_by_tier` in the config adds items by tier, and `offboarding_adverse` adds items for an adverse exit.
2. Prove. The business owner or a configured approver records each item with `--done <n> --proof <where the proof is>`.
3. Sign. The approver for `lifecycle.exit_signoff_role` signs with `--sign --quote <their words>`. Security is that role when the key is absent. If one person recorded every proof, that person cannot also sign. The bot never signs.
4. Close. `--close` refuses until every item has proof and the sign-off is in. Access recorded while the case is open adds a revoke item, and any new item or changed proof clears the sign-off, so the signer signs the checklist as it stands. Access cannot be recorded once the case is closed.

</details>

<details><summary>Risk tier details: questions, sanctions, auto-decide, undo</summary>

`config/company.json` holds a tiering policy the company sets, under `tiering`. The script applies the triggers, score bands, routes, and lists in that file.

<details><summary>Inherent risk and residual risk</summary>

Inherent risk picks the route. Residual risk is the named person's accept, reject, or conditions. A SOC 2 report does not drop the tier.

</details>

<details><summary>Questions, sanctions, and what raises the tier</summary>

The five intake fields still gate the request. Tiering adds 11 factual questions (purpose, data, AI training, SSO or OAuth, access, impact, spend, country, subprocessors, and a named budget owner). The script never asks the requester to name a tier. The bot runs the sanctions screen from the lists in the config. It does not call the network.

Any one hard trigger blocks Low. Blank, missing, or "not sure" on the data questions moves the ticket up. Medium triggers are configurable (`enabled` true or false), not only the spend threshold. High adds Legal and Privacy. Spend at or over `spend_threshold` (demo default 10000) is at least Medium.

</details>

<details><summary>The low fast lane</summary>

Low is a fast lane: one named approver who is not the requester, and a clock. `fast_lane_hours` defaults to `stale_after_hours` (20 in the Acme demo). The research note of 2 business days is unverified; set `fast_lane_hours` to 48 to use two 24-hour days. When the clock runs out, the ticket escalates to Security. Silence is not a yes, and a timeout never auto-approves.

</details>

<details><summary>Auto-decide, the kill switch, and undo</summary>

Before any auto-approve or auto-reject, two checks the company configures re-read the evidence file (`runs/<id>/evidence.json`: each intake answer, the sanctions result, and which vendor docs were checked). They do not see the triage notes. They look for contradictions, such as OAuth scopes or a privacy policy that describe data the intake said was absent. Each writes PASS or FAIL, pinned to a hash of that snapshot. If the answers or the docs change, those verdicts are void and the check runs again.

`auto_decide` defaults to false. That flag is the kill switch: every auto-decision goes back to a named human. With it on, an auto-decision still needs the rule checks and both verifiers to agree with triage. Disagreement or missing docs escalates one tier. After 3 failed rounds the ticket stops on a human route.

Auto-approve is only for Low. The named owner gets a notice and an objection window (`objection_hours`, default 24, a stand-in for 1 business day) before `python3 -m scripts.tier --apply-pending` lets it take effect. Auto-reject is only a confirmed sanctions match that both verifiers confirm on their own. A banned category, a refused processing location, or a potential sanctions match goes to a named human.

Re-check with `python3 -m scripts.tier --ticket <id> --renew` or new `--answer` values when data, users, SSO, AI use, subprocessors, geography, or spend change. `python3 -m scripts.tier --mix` prints the Low, Medium, and High share. A weekly sample of auto-decisions, and a sample of Low files, are listed for a person to review (`auto_sample_percent`, `low_sample_percent`).

Every verdict, evidence hash, and verifier reason is a row in the audit CSV. A wrong call has one undo: `python3 -m scripts.tier --ticket <id> --revert`. Then add the missed fact to `tiering` and a case in `data/samples/tier-cases.json` with a test, so the same miss fails the suite next time.

</details>

</details>

<details><summary>Data handling and what not to type</summary>

Tickets land in `tickets/`, packs in `packs/`, and the audit log at `runs/<id>/audit.csv`. See [DATA-HANDLING.md](DATA-HANDLING.md). Do not type bank details, a tax ID, an SSN, a password, or an API key value. The longer demo writeup is in [INTERVIEW.md](INTERVIEW.md).

</details>

<details><summary>Retire an unused vendor</summary>

This path is separate from the exit checklist above. That checklist revokes access on a vendor that was already approved. This one starts from spend and usage.

The bot asks and plays the script's answer back. Scripts decide the recommendation, the route, the grace window, and whether a close is allowed. People approve in their own words. Approver names come from `config/company.json`. The business owner name comes from the usage record when that owner is still active, and from the company `manager` when the owner has departed or was never assigned.

Thresholds and routes are in `config/offboarding.json`. In the demo, dormant means zero active users for 60 days while the vendor is billed. Severely underused means under 15 percent of paid seats for 90 days. A renewal notice risk is an auto-renewal within 45 days with low usage. A disuse check-in starts a 14-day grace window. Silence only nudges.

1. `python3 -m scripts.usage_audit` ranks dormant and underused paid vendors. Annual spend is monthly spend times 12 and is labeled `[ASSUMPTION]`.
2. `python3 -m scripts.offboard_route --vendor lumen-notes` prints the flags and the route. Add `--play` to show the same text without writing a ticket.
3. `python3 -m scripts.offboard_ticket --vendor lumen-notes` opens the ticket. `python3 -m scripts.owner_checkin --ticket VO-0001 --ask` asks the owner. `scripts.offboard_followup` prints the next question. After two rounds with no decision, it stops asking.
4. A disuse answer starts the grace window. A seasonal, compliance, or archive exemption closes as `exempted` and does not cancel the vendor. Rightsizing does not open a cancellation.
5. `python3 -m scripts.launch_offboard_research --ticket VO-0001` is a dry run unless you pass `--live`. `scripts.fetch_offboard_pack --reply-file reply.md` stores the pack. `scripts.check_offboard_pack` must pass before anyone is asked to approve. A fact that is only behind a login or an NDA stays `not found`.
6. `scripts.offboard_approve --request` asks the route. Standard is the business owner and finance. High risk (customer or regulated data, an active SSO, SCIM, OAuth, or API integration, or a termination clause) adds security and legal. Each approval stores a hash of the packet. A change to the check-in or the pack clears those approvals. Silence is not a yes.
7. `scripts.offboard_teardown --close` waits until every applicable step has proof: data exported (and a deletion certificate when the vendor holds customer or regulated data), access revoked, a cancellation notice with a confirmation id and an end date, billing stopped, and registry savings that match the recoverable annual figure.
8. `scripts.offboard_status` and `scripts.offboard_digest` show the decision and the savings.

`python3 -m scripts.offboard_run lumen` replays the dormant sample through those commands. `harbor` is the high-risk sample, `pixel` is rightsizing, and `north` is the seasonal exemption. The samples are synthesized and live in `data/samples/offboard/`. Commands and the rules the scripts enforce are in [docs/offboarding.md](docs/offboarding.md).

For an Enterprise Vendor Management bot, call these scripts and show their text. Ask the check-in question the script prints, play the route back before opening a ticket, and pass a person's exact words to `owner_checkin` and `offboard_approve`. Do not classify a vendor, pick an approver, mark a teardown proof, or close a ticket.

</details>

<details><summary>What is not built yet</summary>

Later, and not in this version: choosing a cheaper or stronger research model by tier (today `--model` is set per run), extra intake questions that depend on the tier (today every request gets the same 11), a hash-chained audit file, a business-day calendar, a live sanctions pull, reading scope out of the research pack, a fourth tier, a formal waiver, near-threshold sampling, and SIG/CAIQ tracking.

Also not built: a connector to Jira or ServiceNow, a way to reassign the business owner on an onboarding ticket, and a command that turns a fresh request or live intake answers straight into an onboarding ticket (today a ticket is created from a sample name, so for another vendor you copy a file in `data/samples/`, keep the same JSON shape, and pass its short name to `python3 -m scripts.ticket`, as described above). Unused-vendor tickets are opened from a usage file instead, as described above.

</details>

Built by Matt Snow on Grok Bot.