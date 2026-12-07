#!/usr/bin/env bash
# Plays the dry-run demo shown in the README GIF. Every command below really runs
# against the repo, in a throwaway copy. Nothing is sent, no API key is read, no cost.
# Record it: asciinema rec --cols 104 --rows 30 -c "bash docs/demo/record-demo.sh" docs/demo/demo.cast
set -e
SRC="$(cd "$(dirname "$0")/../.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
git -C "$SRC" ls-files -z | (cd "$SRC" && xargs -0 cp --parents -t "$WORK")
cd "$WORK"
export PYTHONDONTWRITEBYTECODE=1

green=$'\033[1;32m'; dim=$'\033[2m'; off=$'\033[0m'
say()  { printf '%s%s%s\n' "$dim" "$1" "$off"; }
type_cmd() {
  printf '%s$ %s' "$green" "$off"
  local s="$1" i
  for ((i = 0; i < ${#s}; i++)); do printf '%s' "${s:i:1}"; sleep 0.01; done
  printf '\n'
}
run() { type_cmd "$1"; sleep 0.3; eval "${2:-$1}"; sleep "${3:-1.5}"; }

# The 11 factual answers for each synthesized request. The script picks the tier from them.
COMMON=(--tickets-dir demo/tickets --runs-dir demo/runs --checked oauth_scopes --checked privacy_policy)
low_answers=(--privacy "Stores internal mockups only."
  --answer "q1_purpose=Internal design mockups" --answer q2_handles_data=no --answer q3_data_types=
  --answer q4_ai_training=no --answer q5_sso_or_oauth=no --answer q6_access=none
  --answer q7_critical_impact=no --answer q8_spend=0 --answer q9_countries=US
  --answer q10_subprocessors=no --answer "q11_budget_owner=Riley Quinn [SYNTHESIZED]")
medium_answers=(--privacy "Holds customer support email." --oauth https://www.googleapis.com/auth/drive.readonly
  --answer "q1_purpose=Customer support desk" --answer q2_handles_data=yes
  --answer "q3_data_types=customer personal data" --answer q4_ai_training=no
  --answer q5_sso_or_oauth=yes --answer q6_access=read-only --answer q7_critical_impact=no
  --answer q8_spend=3576 --answer q9_countries=US --answer q10_subprocessors=yes
  --answer "q11_budget_owner=Priya Raman [SYNTHESIZED]")
high_answers=(--privacy "Records calls and trains models."
  --answer "q1_purpose=AI call recorder" --answer q2_handles_data=yes
  --answer "q3_data_types=customer personal data, PHI" --answer q4_ai_training=yes
  --answer q5_sso_or_oauth=yes --answer q6_access=privileged --answer q7_critical_impact=yes
  --answer q8_spend=50000 --answer q9_countries=US --answer q10_subprocessors=yes
  --answer "q11_budget_owner=Marisol Vega [SYNTHESIZED]")

printf '\033[2J\033[H'
say "# Dry run. No network, no API key, no spend. People in the data are synthesized."
sleep 1.5
say "# 1. One request, start to finish up to the approvers"
run "make run SAMPLE=zendesk DIR=demo 2>&1 | head -7" "make -s run SAMPLE=zendesk DIR=demo 2>&1 | head -7" 2.5
say "# 2. Three requests, three tiers. Each tier picks its approvers."
make -s run SAMPLE=figma DIR=demo >/dev/null 2>&1
make -s run SAMPLE=otter DIR=demo >/dev/null 2>&1
say "#    (the 11 --answer flags are cut from the screen; see docs/demo/record-demo.sh)"
run "python3 -m scripts.tier --ticket VR-0002 --answer ... # internal mockups, no data" \
    'python3 -m scripts.tier --ticket VR-0002 "${COMMON[@]}" "${low_answers[@]}"' 1.2
run "python3 -m scripts.tier --ticket VR-0001 --answer ... # customer data, SSO" \
    'python3 -m scripts.tier --ticket VR-0001 "${COMMON[@]}" "${medium_answers[@]}"' 1.2
run "python3 -m scripts.tier --ticket VR-0004 --answer ... # health data, trains AI" \
    'python3 -m scripts.tier --ticket VR-0004 "${COMMON[@]}" "${high_answers[@]}"' 2.5
say "# 3. The whole lifecycle with the real scripts: approve, reject, review, exit"
run "make eval | tail -3" "make -s eval 2>&1 | tail -3" 3
