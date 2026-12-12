.PHONY: help setup need validate research route status audit clean test test-fork run eval

help:
	@echo "Enterprise Vendor Management - Available Commands"
	@echo ""
	@echo "  make help       - Show this help message"
	@echo "  make setup      - Set up project structure"
	@echo "  make need SAMPLE=<figma|otter> - Stage 1: do we even need a vendor? (skip, partly or buy)"
	@echo "  make validate SAMPLE=<zendesk|figma|asana|otter> - Check the five intake fields"
	@echo "  make research TICKET=<id> - Dry run of the research agent launch"
	@echo "  make route SAMPLE=<zendesk|figma|asana|otter>    - Show who must approve"
	@echo "  make status TICKET=<id>   - Show request status"
	@echo "  make audit TICKET=<id>    - Print runs/<id>/audit.csv"
	@echo "  make clean      - Remove generated files"
	@echo "  make run SAMPLE=<zendesk|figma|asana|otter> [DIR=<folder>] - Trace one sample up to its approvers, then print the record and close commands"
	@echo "  make test       - Run the unit tests (they pin the shipped demo config)"
	@echo "  make test-fork  - Run them with VENDOR_MANAGEMENT_CONFIG=examples/company.sample.json"
	@echo "  make eval       - Drive the samples through need check, approve, reject, review and exit with the real scripts"
	@echo ""
	@echo "Approval commands (no make target; add --help for options):"
	@echo "  python3 -m scripts.request_approvals --ticket <id> - Ask each approver on the route"
	@echo "  python3 -m scripts.record_approval --ticket <id> --role <role> --name <name> --decision <decision> --quote <words>"
	@echo "      - Record a decision a named person already gave in their own words"
	@echo "  python3 -m scripts.ticket --close <id> - Close out a decided request"
	@echo "  python3 -m scripts.vendor_record --ticket <id> --by <name> --access <kind> <name> --evidence <item> <dated> <expires> --contract <term_end> <notice_days>"
	@echo "      - Record access granted, security evidence dates, and the contract term"
	@echo "  python3 -m scripts.offboard --ticket <id> --open --reason <normal|adverse> --by <name>"
	@echo "      - Open an exit case; then --done <n> --proof <text>, --sign --quote <words>, and --close"
	@echo "  python3 -m scripts.usage_audit - Rank dormant and underused paid vendors by recoverable savings"
	@echo "  python3 -m scripts.offboard_run <lumen|harbor|pixel|north> - Replay one unused-vendor sample"
	@echo "  python3 -m scripts.review --ticket <id> --check [--subprocessor <name>] [--incident <text>]"
	@echo "      - Open a review when one is due or a trigger fires; then --decide <continue|continue_with_conditions|exit> --by <owner> --quote <words>"
	@echo "  python3 -m scripts.register - List approved vendors: tier, owner, next review, renewal"
	@echo "  python3 -m scripts.stale_check [--record] - List approvals due a nudge"
	@echo "  python3 -m scripts.digest - Print the daily Ops digest"
	@echo "  python3 -m scripts.tier --ticket <id> --answer <field>=<value> --oauth <scope> --privacy <text>"
	@echo "      - Record the 11 factual answers, screen sanctions, and run the two verifiers"
	@echo "  python3 -m scripts.tier --mix --tickets-dir tickets - Print the low/medium/high share and the weekly sample"

setup:
	@echo "Setup: Creating necessary directories..."
	@mkdir -p packs runs data/samples
	@echo "✓ Project structure ready"

validate:
	@test -n "$(SAMPLE)" || { echo "usage: make validate SAMPLE=<zendesk|figma|asana|otter>   e.g. make validate SAMPLE=zendesk" >&2; exit 2; }
	@python3 -m scripts.intake_check $(SAMPLE)

research:
	@test -n "$(TICKET)" || { echo "usage: make research TICKET=<id>   e.g. make research TICKET=VR-0001" >&2; exit 2; }
	@python3 -m scripts.launch_research --ticket $(TICKET)

route:
	@test -n "$(SAMPLE)" || { echo "usage: make route SAMPLE=<zendesk|figma|asana|otter>   e.g. make route SAMPLE=zendesk" >&2; exit 2; }
	@python3 -m scripts.route $(SAMPLE)

status:
	@test -n "$(TICKET)" || { echo "usage: make status TICKET=<id>   e.g. make status TICKET=VR-0001" >&2; exit 2; }
	@python3 -m scripts.status --ticket $(TICKET)

audit:
	@test -n "$(TICKET)" || { echo "usage: make audit TICKET=<id>   e.g. make audit TICKET=VR-0001" >&2; exit 2; }
	@cat runs/$(TICKET)/audit.csv

clean:
	@echo "Cleaning generated files..."
	@rm -rf packs/* runs/*
	@find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	@find . -type f -name "*.pyc" -delete 2>/dev/null || true
	@echo "✓ Clean complete"

test:
	cd "$(dir $(abspath $(firstword $(MAKEFILE_LIST))))" && python3 -m unittest discover -s tests -t . -v

test-fork:
	VENDOR_MANAGEMENT_CONFIG="$(dir $(abspath $(firstword $(MAKEFILE_LIST))))examples/company.sample.json" $(MAKE) test

need:
	@test -n "$(SAMPLE)" || { echo "usage: make need SAMPLE=<figma|otter>   e.g. make need SAMPLE=figma" >&2; exit 2; }
	@python3 -m scripts.need_vendor $(SAMPLE)

run:
	@python3 -m scripts.run $(SAMPLE) $(if $(DIR),--dir $(DIR))

eval:
	@python3 -m scripts.lifecycle_check
