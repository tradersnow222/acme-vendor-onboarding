#!/usr/bin/env bash
# Plays the dry-run demo shown in the README GIF: the four lifecycle stages with the real
# scripts, on the fork sample config (Northwind Goods), in a throwaway copy of the repo.
# Nothing is sent, no API key is read, no cost.
# Record it: asciinema rec --cols 104 --rows 30 -c "bash docs/demo/record-demo.sh" docs/demo/demo.cast
# Render it: agg --font-size 16 docs/demo/demo.cast docs/demo/demo.gif
set -e
SRC="$(cd "$(dirname "$0")/../.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
git -C "$SRC" ls-files -z | (cd "$SRC" && xargs -0 cp --parents -t "$WORK")
cd "$WORK"
export PYTHONDONTWRITEBYTECODE=1
export VENDOR_MANAGEMENT_CONFIG="$WORK/examples/company.sample.json"
unset CURSOR_API_KEY
export VENDOR_MANAGEMENT_REPO="https://github.com/example-co/vendor-management"  # the throwaway copy has no git remote

green=$'\033[1;32m'; dim=$'\033[2m'; bold=$'\033[1m'; off=$'\033[0m'
say()  { printf '%s%s%s\n' "$dim" "$1" "$off"; }
stage() { printf '\033[2J\033[H%s%s%s\n' "$bold" "$1" "$off"; say "$2"; }
type_cmd() {
  printf '%s$ %s' "$green" "$off"
  local s="$1" i
  for ((i = 0; i < ${#s}; i++)); do printf '%s' "${s:i:1}"; sleep 0.012; done
  printf '\n'
}
run() { type_cmd "$1"; sleep 0.3; eval "$1"; sleep "${2:-2}"; }

stage "Enterprise Vendor Management: four stages, real scripts" \
      "# Dry run on the fork sample config (Northwind Goods). People are synthesized."
sleep 2
stage "1. Do we even need a vendor?" "# Weigh an existing tool, an internal build, and an AI agent. A named owner decides."
run "make need SAMPLE=otter" 3
run "make need SAMPLE=figma | head -1" 2.5
stage "2. Onboard" "# Figma is low risk: the script picks the tier and stops at the named approver."
run "make run SAMPLE=figma DIR=demo | head -8 | cut -c1-100" 3.5
stage "3. Monitor usage and re-evaluate" "# Rank paid vendors nobody uses. Reviews ask the stage 1 question again."
run "python3 -m scripts.usage_audit | head -9" 3.5
stage "4. Offboard or replace with Grok Bot" "# Lumen Notes is dormant: export, revoke, cancel, stop billing, each with proof."
run "python3 -m scripts.offboard_run lumen | tail -5 | cut -c1-100" 3
say "# The whole lifecycle, checked end to end"
run "make eval | tail -3" 4
