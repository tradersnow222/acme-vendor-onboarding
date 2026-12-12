# Unused vendor offboarding

This path starts from spend and usage. It is separate from `scripts.offboard`, which is the exit checklist for a vendor that was already approved.

The bot asks and plays answers back. Scripts decide every gate. The ticket file under `offboards/` is the audit record. Research uses the same Cursor cloud agent API as onboarding, and it is a dry run unless you pass `--live`. Approver names come from `config/company.json`. The business owner name comes from the usage record when that owner is active. When the owner has departed or was never assigned, the business owner approver is the company role in `orphan_owner_role` (the demo uses `manager`).

Samples are synthesized and live in `data/samples/offboard/`. No card numbers, bank details, or tax identifiers.

## Commands

```bash
python3 -m scripts.usage_audit
python3 -m scripts.offboard_route --vendor lumen-notes
python3 -m scripts.offboard_route --vendor lumen-notes --play
python3 -m scripts.offboard_ticket --vendor lumen-notes --at 2026-12-01T08:00:00-08:00
python3 -m scripts.owner_checkin --ticket VO-0001 --ask --at 2026-12-01T09:00:00-08:00
python3 -m scripts.owner_checkin --ticket VO-0001 --decision disuse \
  --by "Priya Raman [SYNTHESIZED]" --quote "Genuine disuse. Cancel after the grace window." \
  --at 2026-12-01T10:00:00-08:00
python3 -m scripts.offboard_followup --ticket VO-0001
python3 -m scripts.offboard_stale --now 2026-12-02T05:00:00-08:00
python3 -m scripts.launch_offboard_research --ticket VO-0001
python3 -m scripts.fetch_offboard_pack --ticket VO-0001 --reply-file reply.md --at 2026-12-15T09:00:00-08:00
python3 -m scripts.check_offboard_pack --pack packs/VO-0001/offboard_pack.json --fetch-log packs/VO-0001/fetch_log.csv
python3 -m scripts.offboard_approve --ticket VO-0001 --request --at 2026-12-15T10:00:00-08:00
python3 -m scripts.offboard_approve --ticket VO-0001 --role finance \
  --name "Nora Ellis [SYNTHESIZED], Finance Controller" --decision approved \
  --quote "Stop the card and the renewal." --at 2026-12-15T12:00:00-08:00
python3 -m scripts.offboard_teardown --ticket VO-0001
python3 -m scripts.offboard_teardown --ticket VO-0001 --close --at 2026-12-15T17:30:00-08:00
python3 -m scripts.offboard_status --ticket VO-0001
python3 -m scripts.offboard_digest --now 2026-12-15T18:00:00-08:00
python3 -m scripts.offboard_run lumen
```

`offboard_run` also accepts `harbor`, `pixel`, and `north`.

## What the scripts decide

Flags, from `config/offboarding.json`:

- Dormant: billed, active users at or under the configured count (0 in the demo), and at least `dormant_days` since last use.
- Severely underused: billed, paid seats, seat use under `underused_seat_percent`, for at least `underused_days`.
- Orphaned: the business owner is departed, unassigned, or has no name.
- Duplicate: `approved_primary` names another vendor in the same job.
- Renewal notice risk: `auto_renew` is true, the renewal date is within `renewal_notice_days`, and usage is low. Low usage here means dormant, severely underused, or billed seat use under the percent even when the 90-day window is not met yet.

Recommendation:

- `offboard_standard` or `offboard_high_risk` when any of dormant, orphaned, duplicate, or renewal notice risk is set. High risk wins the route when the vendor holds customer or regulated data, has an active SSO, SCIM, OAuth, or API integration, or has `termination_clause` set. A service account is on the teardown list and does not by itself make the route high risk.
- `rightsize` when the only flag is severely underused. Cancellation approvals are refused.
- `keep` otherwise.

An exemption (`seasonal`, `compliance`, or `archive`) changes the recommendation to keep. `--close-exempt` records `exempted`. `--close` then refuses.

Approvals are refused until the owner confirmed disuse, the grace window has ended, and the pack check passed. Standard route: business owner and finance. High risk adds security and legal.

The pack needs rows C1 through C6 (cancellation terms, notice window, data export, retention and deletion, access teardown, billing). Each row needs a status of `found` or `not_found`, a label of PUBLIC, SYNTHESIZED, or ASSUMPTION, a source URL, and a date. `not_found` means the value is `not found`. A found row's URL needs HTTP 200 in the fetch log. A login-only or NDA-only fact stays `not_found`. The pack check does not waive the deletion certificate. A person still records that proof when the vendor holds customer or regulated data.

Each approval stores a hash of the vendor snapshot, the classification, the check-in, and the pack. If that packet changes, the approval goes back to waiting and has to be asked again. A nudge does not approve.

Close as offboarded is refused until every applicable teardown step has proof:

- data exported, plus a deletion certificate when the vendor holds customer or regulated data
- SSO, SCIM, OAuth, API keys, and service accounts revoked, or a confirmation that none existed
- a written cancellation or non-renewal with a confirmation id and an end date
- corporate card or AP billing stopped, when the vendor is billed
- the vendor marked offboarded, with annual savings equal to the recoverable figure

Recoverable annual savings for an offboard is the full annual spend. For rightsizing it is the unused-seat share. Both are labeled `[ASSUMPTION]` because they are monthly spend times 12, and the rightsizing share is our math.

## Bot duties

Show the script output. Ask the question from `owner_checkin --ask` or `offboard_followup`. Play `offboard_route --play` before opening a ticket. Pass a person's own words to `owner_checkin` and `offboard_approve`. Do not invent an approver, a recommendation, a proof, or a close.
