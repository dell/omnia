#!/usr/bin/env bash
# Copyright 2026 Dell Inc. or its subsidiaries. All Rights Reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# Sync origin/main into every origin/feature/* branch.
#
#   clean merge  -> pushed as a merge commit (MODE=merge) or only reported (MODE=check)
#   conflict     -> merge aborted, nothing pushed, one GitHub issue per branch
#                   (opened/updated, assigned to the last committer, auto-closed
#                   once the branch merges cleanly or is deleted)
#
# Env: MODE (merge|check), BRANCH_PREFIX, STALE_DAYS, EXCLUDE (space separated),
#      GH_TOKEN + GITHUB_REPOSITORY (for issues; skipped when absent),
#      SUMMARY_FILE (markdown report, default: $GITHUB_STEP_SUMMARY or ./sync-summary.md)
set -uo pipefail

MODE="${MODE:-merge}"
BRANCH_PREFIX="${BRANCH_PREFIX:-feature/}"
STALE_DAYS="${STALE_DAYS:-7}"
EXCLUDE="${EXCLUDE:-}"
BASE="${BASE:-main}"
LABEL="branch-sync-conflict"
SUMMARY_FILE="${SUMMARY_FILE:-${GITHUB_STEP_SUMMARY:-./sync-summary.md}}"
RUN_URL="${GITHUB_SERVER_URL:-https://github.com}/${GITHUB_REPOSITORY:-}/actions/runs/${GITHUB_RUN_ID:-}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

have_gh=false
if [[ -n "${GH_TOKEN:-}" && -n "${GITHUB_REPOSITORY:-}" ]] && command -v gh >/dev/null; then
  have_gh=true
fi

git config user.name "omnia-branch-sync[bot]"
git config user.email "omnia-branch-sync[bot]@users.noreply.github.com"

git fetch --prune --quiet origin "+refs/heads/*:refs/remotes/origin/*" || exit 1
base_sha="$(git rev-parse "origin/${BASE}")"

clean=() ; synced=() ; conflicts=() ; failed=() ; uptodate=() ; stale=()
rows=""

issue_title() { echo "Branch sync conflict: $1"; }

find_issue() {
  gh issue list --repo "$GITHUB_REPOSITORY" --label "$LABEL" --state open \
    --search "in:title \"$(issue_title "$1")\"" --json number,title \
    --jq ".[] | select(.title == \"$(issue_title "$1")\") | .number" | head -n1
}

branch_owner() {
  local login
  login="$(gh api "repos/${GITHUB_REPOSITORY}/commits/$(git rev-parse "origin/$1")" \
    --jq '.author.login // empty' 2>/dev/null || true)"
  [[ "$login" == *"[bot]" ]] && login=""
  echo "$login"
}

report_conflict() {
  local b="$1" files="$2" owner="" num body
  $have_gh || return 0
  owner="$(branch_owner "$b")"
  body="$WORK/body.md"
  {
    echo "Merging \`${BASE}\` (\`${base_sha:0:9}\`) into \`$b\` hit conflicts, so the nightly sync did **not** push anything."
    echo
    echo "**Conflicting files**"
    echo '```'
    echo "$files"
    echo '```'
    echo
    echo "**Resolve locally**"
    echo '```bash'
    echo "git fetch origin && git checkout $b"
    echo "git merge origin/${BASE}   # fix conflicts, then commit and push"
    echo '```'
    echo
    [[ -n "$owner" ]] && echo "Last committer: @${owner}"
    echo "Last checked: $(date -u +%F\ %H:%M) UTC - [workflow run](${RUN_URL})"
    echo "_This issue closes automatically once the branch syncs cleanly or is deleted._"
  } > "$body"
  num="$(find_issue "$b")"
  if [[ -n "$num" ]]; then
    # Edit only: no new notification every night while the conflict persists.
    gh issue edit "$num" --repo "$GITHUB_REPOSITORY" --body-file "$body" >/dev/null || true
  else
    gh label create "$LABEL" --repo "$GITHUB_REPOSITORY" --color B60205 \
      --description "Automated: main cannot be merged into this branch" --force >/dev/null 2>&1 || true
    local args=(--repo "$GITHUB_REPOSITORY" --title "$(issue_title "$b")" --body-file "$body" --label "$LABEL")
    [[ -n "$owner" ]] && args+=(--assignee "$owner")
    gh issue create "${args[@]}" >/dev/null 2>&1 \
      || gh issue create "${args[@]/--assignee*/}" >/dev/null 2>&1 || true
  fi
}

close_issue() {
  local b="$1" num reason="$2"
  $have_gh || return 0
  num="$(find_issue "$b")"
  [[ -n "$num" ]] && gh issue close "$num" --repo "$GITHUB_REPOSITORY" \
    --comment "$reason ([run](${RUN_URL}))." >/dev/null 2>&1 || true
}

# Close issues for branches that no longer exist.
if $have_gh; then
  while read -r num title; do
    b="${title#Branch sync conflict: }"
    git show-ref --verify --quiet "refs/remotes/origin/$b" || \
      gh issue close "$num" --repo "$GITHUB_REPOSITORY" \
        --comment "Branch \`$b\` no longer exists." >/dev/null 2>&1 || true
  done < <(gh issue list --repo "$GITHUB_REPOSITORY" --label "$LABEL" --state open \
             --limit 200 --json number,title --jq '.[] | "\(.number) \(.title)"')
fi

while read -r ref; do
  b="${ref#refs/remotes/origin/}"
  [[ " $EXCLUDE " == *" $b "* ]] && continue

  if git merge-base --is-ancestor "origin/${BASE}" "origin/$b"; then
    uptodate+=("$b")
    rows+="| \`$b\` | ✅ up to date | |"$'\n'
    close_issue "$b" "Branch is up to date with \`${BASE}\`"
    continue
  fi

  behind="$(git rev-list --count "origin/$b..origin/${BASE}")"
  oldest="$(git log --format=%ct "origin/$b..origin/${BASE}" | tail -n1)"
  age_days=$(( ( $(date +%s) - oldest ) / 86400 ))
  note="${behind} behind, ${age_days}d"
  if (( age_days > STALE_DAYS )); then
    stale+=("$b (${age_days}d)")
    note="⏰ $note"
  fi

  git checkout --quiet --detach "origin/$b"
  if git merge --no-ff --no-edit -m "sync: merge ${BASE} into ${b}" "origin/${BASE}" >"$WORK/merge.log" 2>&1; then
    if [[ "$MODE" == "merge" ]]; then
      if git push --quiet origin "HEAD:refs/heads/$b" 2>"$WORK/push.log"; then
        synced+=("$b")
        rows+="| \`$b\` | 🔄 synced (merge commit pushed) | $note |"$'\n'
        close_issue "$b" "Branch synced cleanly with \`${BASE}\`"
      else
        failed+=("$b")
        rows+="| \`$b\` | ⚠️ push failed | $(tr '\n' ' ' < "$WORK/push.log" | cut -c1-160) |"$'\n'
      fi
    else
      clean+=("$b")
      rows+="| \`$b\` | ✅ merges cleanly (check only) | $note |"$'\n'
      close_issue "$b" "Branch merges cleanly with \`${BASE}\`"
    fi
  else
    files="$(git diff --name-only --diff-filter=U)"
    [[ -z "$files" ]] && files="$(head -n 20 "$WORK/merge.log")"
    git merge --abort 2>/dev/null || git reset --hard --quiet
    conflicts+=("$b")
    rows+="| \`$b\` | ❌ **merge conflict** | $(echo "$files" | head -n 5 | tr '\n' ' ') |"$'\n'
    report_conflict "$b" "$files"
  fi
done < <(git for-each-ref --format='%(refname)' "refs/remotes/origin/${BRANCH_PREFIX}*")

{
  echo "## Sync \`${BASE}\` → \`${BRANCH_PREFIX}*\` (mode: ${MODE})"
  echo
  echo "| Branch | Result | Details |"
  echo "|---|---|---|"
  printf '%s' "$rows"
  echo
  echo "**Synced:** ${#synced[@]} · **Clean (check):** ${#clean[@]} · **Up to date:** ${#uptodate[@]} · **Conflicts:** ${#conflicts[@]} · **Push failed:** ${#failed[@]} · **Stale >${STALE_DAYS}d:** ${#stale[@]}"
} >> "$SUMMARY_FILE"

cat "$SUMMARY_FILE"

# Outputs for the notification step.
if [[ -n "${GITHUB_OUTPUT:-}" ]]; then
  {
    echo "conflicts=${#conflicts[@]}"
    echo "failed=${#failed[@]}"
    echo "conflict_list=${conflicts[*]:-}"
    echo "failed_list=${failed[*]:-}"
  } >> "$GITHUB_OUTPUT"
fi
exit 0
