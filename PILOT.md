# Pilot: one vendor review for your company

This walkthrough is for someone who forked the repo and wants one completed vendor review with their own company config. You do not edit code. You do not need an API key. The research step is a dry run and sends nothing.

Acme in `config/company.json` is the demo company. This path uses a different fictional company, Northwind Goods, until you replace the names.

## What you need

Python 3.9 or newer, git, and make. No pip installs. Run every command from the repo root, after you clone your fork.

## 1. Point the scripts at your company

Pick one. Do not do both.

**Use it for real.** Copy the sample over the demo config and edit the copy:

```bash
cp examples/company.sample.json config/company.json
```

Then change `company_name`, `approvers`, `approver_emails`, and `stale_after_hours` in `config/company.json`. Leave `VENDOR_ONBOARDING_CONFIG` unset so the scripts read that file.

**Try the sample unchanged.** Keep the Acme demo file and point at the sample:

```bash
export VENDOR_MANAGEMENT_CONFIG="$PWD/examples/company.sample.json"
```

`examples/company.sample.json` is ordinary JSON. Loading it needs no code change. Each field has a note under `_comments`. Scripts ignore `_comments`.

Fill these fields:

| Field | What to put |
|---|---|
| `company_name` | Your company's name. The digest prints it. |
| `demo` | `false` for a real company. |
| `note` | One line about this file. |
| `people_label` | `[SYNTHESIZED]` while names are examples. |
| `stale_after_hours` | Hours of silence before a nudge. Silence is never a yes. |
| `always_route` | Roles that approve every vendor. Keep `manager`. |
| `approvers` | One string per role: `Name [SYNTHESIZED], Title`. |
| `approver_emails` | Optional address per role, used only when email notices are on. The sample uses `@example.com` placeholders. Replace them before you turn email on. |
| `data_sensitivity` | When to add the security role. The notes in the sample say what each key does. |
| `tiering` | A tiering policy the company sets. Thresholds, which triggers are on, routes, and the sanctions lists live here. `auto_decide` false is the kill switch. The sample `fast_lane_hours` is 48, matching `stale_after_hours`. |
| `lifecycle` | Review schedule and exit checklist. `review_months` is months between reviews by tier. `renewal_lead_days` opens a review that many days before the contract notice date. `offboarding_by_tier` and `offboarding_adverse` are extra exit lines. Evidence dates are not in this file. Record them on the ticket with `vendor_record --evidence` (report name, issued date, expires date). The notes under `_comments` say what each key does. A missing `lifecycle` block falls back with no warning: tier medium, 12 months, 30 days, and no extra exit lines. |

The sample manager string, which the command below records, is `Priya Shah [SYNTHESIZED], Head of Operations`. If you edit `approvers.manager`, use your string in that command instead.

Other environment variables, only if you need them:

| Variable | When |
|---|---|
| `VENDOR_ONBOARDING_CONFIG` | Path to your company JSON. Unset means `config/company.json`. |
| `VENDOR_MANAGEMENT_REPO` | Repo URL the research agent would clone. The older `VENDOR_ONBOARDING_REPO` is still read when this is unset. Default is `git remote get-url origin`, with any credentials removed. Leave it unset for this pilot. |
| `CURSOR_API_KEY` | Only for `--live`. Do not set it for this walkthrough. |
| `APPROVAL_SLACK_WEBHOOK_URL` | Slack incoming webhook. Placeholder: `https://hooks.slack.com/services/EXAMPLE/EXAMPLE/EXAMPLE`. Unset skips Slack. Leave unset for this walkthrough. |
| `APPROVAL_SMTP_HOST` | SMTP host. Placeholder: `smtp.example.com`. Unset skips email. |
| `APPROVAL_SMTP_PORT` | SMTP port. Placeholder: `587`. |
| `APPROVAL_SMTP_USER` | SMTP username. Placeholder: `notices@example.com`. |
| `APPROVAL_SMTP_PASSWORD` | SMTP password. Placeholder: `replace-me`. |
| `APPROVAL_SMTP_FROM` | From address. Placeholder: `notices@example.com`. |
| `APPROVAL_REVIEW_BASE_URL` | Review link prefix. Placeholder: `https://reviews.example.com`. The link is this prefix plus the request id. |

Email stays off until host, port, user, password, and from are all set. Leave every `APPROVAL_` variable unset for this walkthrough, so nothing is sent.

## 2. What you may type, and what you must not

A review may hold a vendor name, a contact (the named business owner), the product, the use case, and review notes (the approver's words and any conditions).

Never give it bank details, EIN/tax IDs, SSNs, passwords, contract PDFs, or customer data. Intake rejects a bank account number, a routing number, an EIN, a TIN, or an SSN and stores nothing. That rejection is covered by `tests/test_sensitive.py`. A reference such as `W-9 received` is the right substitute. See [DATA-HANDLING.md](DATA-HANDLING.md).

An approval notice, when Slack or email is on, carries the vendor name, the decision needed, the review link, and the approver name and address. It never carries bank details, EIN/tax IDs, SSNs, passwords, or contract contents.

## 3. Run one review

These commands review the committed Figma sample. The clock is pinned to 2026-10-09 because that sample's start date is 2026-10-26. Research stays a dry run. The pack is the committed sample, loaded through `--reply-file`.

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
python3 -m scripts.digest --now 2026-10-09T14:10:00-07:00
python3 -m scripts.record_approval --ticket VR-0002 --role manager \
  --name "Priya Shah [SYNTHESIZED], Head of Operations" --decision approved \
  --quote "Approved for the 90-day pilot." --at 2026-10-09T14:50:00-07:00
python3 -m scripts.ticket --close VR-0002 --at 2026-10-09T14:51:00-07:00
python3 -m scripts.status --ticket VR-0002
```

Use your approver's own name and words when this is a real decision. The script only records a decision a named person already gave. It never approves on its own.

Tickets land in `tickets/`, packs in `packs/`, and the audit log at `runs/VR-0002/audit.csv`. Those folders are git-ignored. Do not commit them.

## 4. What success looks like

Intake prints `VR-0002: intake complete`.

The launch step prints `Dry run: nothing was sent.`

While the ticket is still open, the digest starts with your company name, not Acme:

```text
Northwind Goods vendor digest 2026-10-09: 1 open request(s)
```

After close-out, status starts:

```text
VR-0002: approved
manager: Priya Shah [SYNTHESIZED], Head of Operations, approved, 2026-10-09T14:50:00-07:00
```

If you edited the config, the digest shows your `company_name` and the manager line shows your `approvers.manager` string.

The sample decision time is 2026-10-09. A ticket created on a later day and closed at that time can show a negative days-open. The decision is still `approved`.

## 5. Keep the vendor, then leave

Section 3 approves the committed Figma sample and stops. This section records what that vendor was given, opens a review when the contract notice window starts, and walks an exit. You still do not edit code.

`python3 -m scripts.ticket` opens a ticket only from a file already in `data/samples/`. The short names are `figma`, `zendesk`, `asana`, and `otter`. A fork cannot type a new request and get a ticket. To practice with another vendor, copy one sample file, keep the same JSON shape, and pass the new short name to `ticket`. This walk uses `figma`.

The business owner on that sample is `Marcus Bell [SYNTHESIZED], Product Design Lead`. Your manager approves the request in section 3. Marcus records the review and opens the exit. If you edit `approvers.manager`, change the name in section 3 only. Leave Marcus's name in the commands below. He is the owner stored on the sample ticket.

Nothing runs the review check for you. The digest does not list a due review.

<details><summary>Record access, evidence, and the contract</summary>

```bash
python3 -m scripts.vendor_record --ticket VR-0002 \
  --by "Marcus Bell [SYNTHESIZED], Product Design Lead" \
  --at 2026-10-26T10:00:00-07:00 \
  --access sso_app "Figma SAML app in Okta" \
  --evidence "SOC 2 Type II report" 2026-06-30 2027-06-30 \
  --contract 2027-01-24 30
```

You should see three lines: access granted, evidence dated 2026-06-30 and expiring 2027-06-30, and a contract that ends 2027-01-24 with 30 days notice.

Record an API key by its name, never the key itself. The access kinds the script accepts are `sso_app`, `oauth_scope`, `api_key`, and `integration`.

</details>

<details><summary>Open a review when the notice window starts</summary>

A check on 2026-11-01 is too early. The next scheduled review is 2027-10-09, and the notice window has not started.

```bash
python3 -m scripts.review --ticket VR-0002 --check --at 2026-11-01T09:00:00-08:00
```

You should see `VR-0002: no review due; next review 2027-10-09`.

The contract notice date is 2026-12-25. `renewal_lead_days` is 30, so a check on 2026-11-25 opens a review. The SOC 2 report does not expire until 2027-06-30, so this check is the renewal, not the expired report.

```bash
python3 -m scripts.review --ticket VR-0002 --check --at 2026-11-25T09:00:00-08:00
```

You should see:

```text
VR-0002: review opened
- renewal notice window: notice due 2026-12-25, term ends 2027-01-24
```

Other reasons that open a review early: evidence whose expires date is today or earlier, a `--subprocessor` name that differs from the list saved with `vendor_record`, or an `--incident` string. This walk uses the renewal only.

The manager cannot record the decision. This is refused:

```bash
python3 -m scripts.review --ticket VR-0002 --decide continue \
  --by "Priya Shah [SYNTHESIZED], Head of Operations" \
  --quote "Keep it." --at 2026-11-25T09:30:00-08:00
```

You should see `only the business owner (Marcus Bell [SYNTHESIZED], Product Design Lead) records the review decision`.

The owner keeps the vendor and names a condition. The script stores the condition on this review. Status does not chase it. If the notice window is still open, the next `--check` can open another review.

```bash
python3 -m scripts.review --ticket VR-0002 --decide continue_with_conditions \
  --by "Marcus Bell [SYNTHESIZED], Product Design Lead" \
  --quote "Keep Figma. Ask for the new SOC 2 report by August." \
  --condition "New SOC 2 report by 2027-08-01" \
  --at 2026-11-25T10:00:00-08:00
```

You should see `review decision continue_with_conditions` and `next review 2027-11-25`.

</details>

<details><summary>Read the register</summary>

```bash
python3 -m scripts.register
```

With the sample config untouched, you should see:

```text
Northwind Goods vendor register: 1 approved vendor(s)
VR-0002 Figma, Inc.: tier medium, owner Marcus Bell [SYNTHESIZED], Product Design Lead, next review 2027-11-25, renewal 2027-01-24 (notice by 2026-12-25), active
```

The first line uses your `company_name`. `make eval` uses it too. With this config the register step prints `Northwind Goods vendor register`, and the run ends with `lifecycle check: 19 of 19 PASS`. `make test` still expects the Acme demo.

</details>

<details><summary>Open an exit, prove it, and close it</summary>

```bash
python3 -m scripts.offboard --ticket VR-0002 --open --reason normal \
  --by "Marcus Bell [SYNTHESIZED], Product Design Lead" \
  --quote "The pilot is over. We leave Figma." \
  --note "Pilot ended." --at 2026-12-01T09:00:00-08:00
```

The checklist has five lines: revoke the SSO app, return or delete data, log the contract notice, stop data flows, and cancel the renewal. The last two come from `lifecycle.offboarding_by_tier.medium`. Sign-off is `none`.

Close is refused before the proof and the signature:

```bash
python3 -m scripts.offboard --ticket VR-0002 --close --at 2026-12-01T12:00:00-08:00
```

You should see `cannot close exit: no proof for item 1, 2, 3, 4, 5; no named sign-off`.

Marcus records where each proof is. Evan Cho signs. Sign-off is the approver for `lifecycle.exit_signoff_role`. That role is security when the key is absent, and Evan Cho is the security approver on this sample. If one person recorded every proof, that person cannot also sign.

```bash
python3 -m scripts.offboard --ticket VR-0002 --done 1 \
  --proof "Okta admin log: Figma SAML app removed" \
  --by "Marcus Bell [SYNTHESIZED], Product Design Lead" --at 2026-12-01T15:00:00-08:00
python3 -m scripts.offboard --ticket VR-0002 --done 2 \
  --proof "Figma admin: workspace deleted" \
  --by "Marcus Bell [SYNTHESIZED], Product Design Lead" --at 2026-12-01T15:00:00-08:00
python3 -m scripts.offboard --ticket VR-0002 --done 3 \
  --proof "Notice emailed to the vendor on 2026-12-01" \
  --by "Marcus Bell [SYNTHESIZED], Product Design Lead" --at 2026-12-01T15:00:00-08:00
python3 -m scripts.offboard --ticket VR-0002 --done 4 \
  --proof "SSO and the design library disconnected" \
  --by "Marcus Bell [SYNTHESIZED], Product Design Lead" --at 2026-12-01T15:00:00-08:00
python3 -m scripts.offboard --ticket VR-0002 --done 5 \
  --proof "Billing page: auto-renew turned off" \
  --by "Marcus Bell [SYNTHESIZED], Product Design Lead" --at 2026-12-01T15:00:00-08:00
python3 -m scripts.offboard --ticket VR-0002 --sign \
  --by "Evan Cho [SYNTHESIZED], Security Lead" \
  --quote "Each Figma grant is revoked and the notice is sent." \
  --at 2026-12-01T16:00:00-08:00
python3 -m scripts.offboard --ticket VR-0002 --close --at 2026-12-01T16:05:00-08:00
```

The last command prints `closed at 2026-12-01T16:05:00-08:00`. A closed exit drops off `python3 -m scripts.register`. The bot never signs. The script records the signature a named person already gave.

</details>

## Limits

- The Figma pack text was written for the Acme demo, so a few sentences in the pack still say Acme. Your company name is the one in the config. The digest is where you see it.
- Slack and email notices stay off unless the `APPROVAL_` variables above are set. This walkthrough leaves them unset, so nothing is sent. A failed send does not stop the review.
- Do not pass `--live`. Dry run is the whole research step.
- The nudge timer is `stale_after_hours` from your config (48 in the sample, 20 in the Acme demo). Silence only nudges. It never counts as approval.
- Tiering is a tiering policy the company sets. The checks that re-read the evidence are checks the company configures. A Low timeout escalates and never auto-approves. With `auto_decide` left false, nothing is auto-approved or auto-rejected.
- A ticket is created from a sample file in `data/samples/` (`figma`, `zendesk`, `asana`, `otter`). There is no other way to open one.
- `make test` proves the Acme demo config (the tests pin it; `make test-fork` runs them with this sample set). `make eval` on this sample config ends with `lifecycle check: 19 of 19 PASS`. The register line uses `company_name`, so it prints `Northwind Goods vendor register`.
- Rows written for access, evidence, a contract, sub-processors, a review, and an exit take `people_label` from the config when that label is PUBLIC, SYNTHESIZED, or ASSUMPTION. Approval, close-out, and withdraw still write `SYNTHESIZED`. Close-out and withdraw leave out what was seen and who else could do the step.
- Exit sign-off must be the approver for `lifecycle.exit_signoff_role` (security when that key is absent). On this sample that is Evan Cho. If one person recorded every proof, that person cannot also sign. Close still needs proof on every item and a signature of the list as it stands.
