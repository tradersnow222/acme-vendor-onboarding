# otter (VR-0004)

Expected end state:
- Route: manager, security
- Decision: rejected
- Days open: 1.0

## Sub-features
- Intake check where all five fields arrive complete in the first message.
- Research pack check on a full pack with two `not_found` rows, against its fetch log.
- Routing to Security as well as the manager, because Otter would record calls with Acme customers.
- A real rejection: the manager approves, Security rejects, so the request closes rejected.

## How to get to it (user POV)
A requester asks the bot for an AI notetaker on sales calls. The manager approves. Security rejects because Otter trains its own AI on recordings and transcripts, and SSO needs a 100-seat Enterprise plan.

## Driving it with make run
Run `make run SAMPLE=otter`. It stops waiting on both approvers and prints the `record_approval` and `ticket --close` commands. Record each `approver_replies` entry with those commands, then close.

## Gotchas
- One rejection makes the whole request rejected, even after the manager approved.
- The rejection counts as an exception: 2 `not_found` rows plus 1 rejection is 3.
