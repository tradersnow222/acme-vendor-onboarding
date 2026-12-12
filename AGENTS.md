# Agent Guidelines

Guidance for AI agents working on the enterprise-vendor-management repository.

## Git workflow

1. Work on a new feature branch cut from `main`. Never commit or push to `main`.
2. Open a pull request for every change, however small.
3. Never merge your own pull request. The repo owner reviews and merges.
4. Never force-push. Address feedback with a new commit.
5. No co-author trailers on commits.

These are working rules, not a GitHub setting: `main` has no branch protection today and the repository ruleset is disabled, so nothing technical stops a direct push. Follow the rules anyway. `.cursor/rules/git-workflow.mdc` says the same.

Before you hand off: run `make test` and `make eval` once on the final commit, and paste the last lines in the pull request.

## What the repo is

Enterprise Vendor Management is a governed vendor lifecycle in four stages:

1. **Do we even need a vendor?** `scripts/need_vendor.py` checks a named owner's `skip`, `partly` or `buy` decision against three alternatives: an existing tool, an internal build, and an AI agent such as Grok Bot.
2. **Onboard.** Intake check, research pack, risk tier, routing, and approvals in a named person's own words.
3. **Monitor usage and re-evaluate.** `scripts/usage_audit.py` ranks idle spend. `scripts/review.py` opens reviews and asks the stage 1 question again (`--need-check`).
4. **Offboard or replace with Grok Bot.** `scripts/offboard.py` and the `offboard_*` scripts revoke, export, cancel and prove it.

The company name, approvers, and policy live in `config/company.json`, which ships with demo values for Acme, a fictional company with synthesized people. A fork points `VENDOR_MANAGEMENT_CONFIG` at its own file (the older `VENDOR_ONBOARDING_CONFIG` still works).

Built with Grok Bot (the front door for requesters and approvers), Cursor (rules, skills and scripts), and Cursor cloud agents (research packs).

## Verify

Use the `.cursor/skills/verify-vendor-management/` skill. It runs the doctor loop over every stage's scripts and expects `lifecycle check: 19 of 19 PASS`.

## Data boundaries

- Public data only for vendor facts: websites, trust pages, public pricing and docs.
- Synthesized people, clearly labeled `[SYNTHESIZED]`.
- No real customer data, secrets, or a forking company's confidential information in the repo.

## Approval policy

- Manager approval for every vendor; Security when the data-sensitivity rule says so; more roles by tier.
- Named person only. Silence is never approval. Placeholder quotes such as `.` are refused.
- Every decision records who, when, what they saw, and the cost in `runs/<id>/audit.csv`.
