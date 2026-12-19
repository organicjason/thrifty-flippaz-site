#!/usr/bin/env bash
# No model, no recovery, no queue mutation. Only this run's exact candidate is disposable.
set -euo pipefail
finish() {
  local result="$1" reason="$2"
  printf '%s: %s\n' "$result" "$reason" | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"
  [[ "$result" == completed ]]
}
if [[ -z "$SLUG" || -z "$SAVED_HEAD" ]]; then
  finish failed 'no candidate persisted'; exit $?
fi
[[ "$SLUG" =~ ^[a-z0-9]+([a-z0-9-]*[a-z0-9])?$ && "$SAVED_HEAD" =~ ^[a-f0-9]{40}$ && "$GITHUB_RUN_ID" =~ ^[0-9]+$ ]] || { finish failed 'invalid candidate identity'; exit $?; }
branch="deepseek/guide-$SLUG-$GITHUB_RUN_ID"
ref="refs/heads/$branch"
# Explicit ref absence is distinguishable from a network/auth failure.
remote="$(git ls-remote --heads origin "$ref")"
if [[ -n "$remote" && "$remote" != "$SAVED_HEAD"$'\t'"$ref" ]]; then
  finish failed 'candidate head changed; preserved foreign changes'; exit $?
fi
prs="$(gh pr list --repo "$GH_REPO" --state all --base production/cloudflare --head "$branch" --json number,state,headRefOid,headRefName,isCrossRepository)"
# Scope-check every result before mutation; only one run-owned candidate is allowed.
[[ "$(jq length <<<"$prs")" -le 1 ]] || { finish failed 'ambiguous candidate'; exit $?; }
state=NONE
if [[ "$(jq length <<<"$prs")" == 1 ]]; then
  jq -e --arg head "$SAVED_HEAD" --arg branch "$branch" '.[0] | .headRefOid == $head and .headRefName == $branch and .isCrossRepository == false' <<<"$prs" >/dev/null
  state="$(jq -r '.[0].state' <<<"$prs")"
  number="$(jq -r '.[0].number' <<<"$prs")"
  if [[ "$state" == OPEN ]]; then
    gh pr close "$number" --repo "$GH_REPO"
    [[ "$(gh pr view "$number" --repo "$GH_REPO" --json state --jq .state)" == CLOSED ]]
  fi
fi
if [[ -n "$remote" ]]; then
  git push --force-with-lease="$ref:$SAVED_HEAD" origin ":$ref"
  [[ -z "$(git ls-remote --heads origin "$ref")" ]]
fi
if [[ "$state" == MERGED && "$PROMOTED" == success ]]; then
  finish completed 'candidate merged; staging ref removed'
else
  finish failed 'candidate discarded or promotion failed'
fi
