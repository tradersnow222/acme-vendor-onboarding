# Sample requests

Four vendor requests that the scripts (intake check, research pack, routing, status, audit) must handle. Each file is plain JSON, so Python's standard `json` module can read it. Each one also works as a pass/fail test case.

Vendors are real public companies. Every Acme person, message, time, and approver reply is made up and labeled **[SYNTHESIZED]**. Acme is fictional.

| File | Vendor | Case | Expected outcome |
|---|---|---|---|
| `vr-0001-zendesk.json` | Zendesk, Inc. | Worked example (hand-run on Oct 8, 2026) | Intake asks for a start date and confirms the customer-data answer (1 round). Customer data yes, so the route is **manager + Security**. Ends **approved with conditions**, about 1.1 days open, 3 exceptions. |
| `vr-0002-figma.json` | Figma, Inc. | Clean request, no customer data | All five fields in the first message, **0 follow-up rounds**. Route is **manager only**. Ends **approved**, about 0.2 days open. Pack: 12 rows, 0 not found. |
| `vr-0003-asana.json` | Asana, Inc. | Exception: business owner left out | Intake asks **only for the business owner** (round 1 of max 2), and routing is blocked until it's filled. Route is **manager only**. Ends **approved**, about 0.9 days open. Pack: 12 rows, 0 not found. |
| `vr-0004-otter.json` | Otter.ai, Inc. | Rejected vendor | All five fields in the first message. Customer calls, so **manager + Security**. The manager approves and Security rejects, so it ends **rejected**, about 1.0 days open, 3 exceptions. Pack: 12 rows, 2 not found, with fetch log `vr-0004-otter-fetch-log.csv`. |
| `vr-0001-zendesk-audit.csv` | Zendesk, Inc. | Expected audit log from the hand-run | 18 rows: 10 script, 4 model, 4 person. |
| `tier-cases.json` | Synthesized scope answers | Tiering cases, not a full vendor request | A free tool that asks for Google Drive, and a cheap AI note-taker that records calls, are not Low. |

## What's in each file
- `people`: requester, manager, and Security reviewer (only when needed).
- `messages`: the conversation in order. `round` 0 is the first request; round 1 is the bot's follow-up and the reply.
- `approver_replies`: each approver's synthesized decision and words. `make run` does not replay them. It stops waiting on the approvers, and the decision is recorded with `scripts.record_approval` (see `tests/test_run.py`).
- `vendor_record` (Zendesk and Figma): synthesized access granted, evidence dates, and contract term for `scripts.vendor_record`.
- `reviews` (Zendesk and Figma): synthesized periodic reviews with the triggers each should raise and the owner's decision, for `scripts.review` and `make eval`.
- `exit_case` (Zendesk only): a synthesized adverse exit with one proof per checklist item and a named sign-off, for `scripts.offboard`.
- `expected`: what the scripts should produce.
  - `intake`: which fields to ask for, confirm, or fill from research after the first message; rounds used; the final five fields, each with `value`, `raw_text`, `from` (requester or research), and `confirmed`.
  - `pack`: all three samples carry a full pack (rows R1 to R11, each with `source_urls`, `checked_date`, and `status` = found or not_found). The Zendesk pack was hand-run. The Figma and Asana packs were fetched by a cloud agent; their fetch logs are `vr-0002-figma-fetch-log.csv` and `vr-0003-asana-fetch-log.csv`.
  - `routing`: who must approve and why.
  - `status`: final decision, named approvers and times, days open, and exceptions.

## Notes
- Days open runs from the first requester message to the last required named approval.
- Exceptions = missing intake fields + "not found" pack rows + rejections. Every sample now has a number for `not_found_pack_rows` and `total`: Zendesk 3, Figma 0, Asana 1.
- The Zendesk pack has 14 rows (12 found, 2 not found).
- Audit timestamps follow one synthesized timeline that starts with the request at 9:12 AM PT on Oct 8. The research content in the hand-run is real and public.
