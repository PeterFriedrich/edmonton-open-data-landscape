#!/usr/bin/env bash
# Land the current HEAD on master through a pull request: push it to BRANCH, open
# (or reuse) the PR, wait for the required checks, merge, then prove HEAD is on
# origin/master. Used by weekly_snapshot.sh, since master's required checks bind
# admins too (no direct push). Every failure exits non-zero so the cron's
# `|| gh issue create` fires; the branch and its PR stay for a human.
#
#   land_snapshot_pr.sh BRANCH TITLE [BODY]
#   LAND_WAIT_SECS (default 1800) caps the wait; LAND_POLL_SECS (default 30).
set -euo pipefail

BR="$1"; TITLE="$2"; BODY="${3:-}"
WAIT="${LAND_WAIT_SECS:-1800}"; POLL="${LAND_POLL_SECS:-30}"
HEAD="$(git rev-parse HEAD)"

# --force: a same-day rerun rebuilds the commit; the branch is the bot's own.
git push -q --force origin "HEAD:refs/heads/$BR"
if [ "$(gh pr view "$BR" --json state --jq .state 2>/dev/null || true)" != "OPEN" ]; then
  gh pr create --head "$BR" --base master --title "$TITLE" --body "$BODY" >/dev/null
fi

# Empty output means the checks haven't registered yet, not that there are none.
deadline=$(( $(date +%s) + WAIT ))
while :; do
  buckets="$(gh pr checks "$BR" --required --json bucket --jq '[.[].bucket]|join(" ")' 2>/dev/null || true)"
  ok=1
  for b in $buckets; do
    case "$b" in
      pass) ;;
      fail|cancel) echo "land: required check failed on $BR ($buckets); PR left open" >&2; exit 1 ;;
      *) ok=0 ;;
    esac
  done
  if [ -n "$buckets" ] && [ "$ok" = 1 ]; then break; fi
  if [ "$(date +%s)" -ge "$deadline" ]; then
    echo "land: timed out after ${WAIT}s waiting for checks on $BR (${buckets:-none reported}); PR left open" >&2
    exit 1
  fi
  sleep "$POLL"
done

gh pr merge "$BR" --merge --match-head-commit "$HEAD" >/dev/null
state="$(gh pr view "$BR" --json state --jq .state)"
git fetch -q origin master
if [ "$state" != "MERGED" ] || ! git merge-base --is-ancestor "$HEAD" origin/master; then
  echo "land: $BR not on origin/master after merge (PR state $state)" >&2
  exit 1
fi
# Landed; a branch left behind is litter, not a failure.
gh api -X DELETE "repos/{owner}/{repo}/git/refs/heads/$BR" >/dev/null 2>&1 \
  || echo "land: merged, but could not delete branch $BR" >&2
echo "land: $BR merged and on origin/master ($HEAD)"
