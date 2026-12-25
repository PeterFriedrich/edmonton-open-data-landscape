#!/usr/bin/env bash
# Weekly catalogue snapshot (M1b), run from the opc crontab (installed by the
# `server` session; line recorded in TODO.md M1b). Any failing step must exit non-zero: cron's
# `|| gh issue create` is the only way a failure reaches a human.
#
# Runs in its own worktree on origin/master, so it never touches whatever branch
# a session has checked out in the main clone. Raw snapshot -> private repo;
# reduced copy -> this repo's master through a self-merged PR (owner decision 2026-11-30;
# straight to master until then).
set -euo pipefail

REPO="${EODL_REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
WT="$REPO/.cron-worktree"
PRIVATE="$REPO/data/raw/private-snapshots"
PY="$REPO/.venv/bin/python"

# First pass, from whatever the main clone has checked out: take the lock, update the
# worktree, then hand over to origin/master's copy of this script (T-43). `exec` keeps the
# lock (fd 9) and the exit code.
if [ -z "${EODL_REPO:-}" ]; then
  exec 9>"${EODL_LOCK:-/tmp/eodl-snapshot.lock}"
  flock -n 9 || { echo "$(date -u +%FT%TZ) another run holds the lock; skipping"; exit 0; }

  cd "$REPO"
  if [ -f .env ]; then set -a; . ./.env; set +a; fi
  echo "$(date -u +%FT%TZ) weekly snapshot start"

  git fetch -q origin master
  if [ -d "$WT" ]; then
    git -C "$WT" checkout -q --detach origin/master
    git -C "$WT" reset -q --hard origin/master
  else
    git worktree add -q --detach "$WT" origin/master
  fi
  # A copy from before the hand-over (this change unmerged, or reverted) would take the
  # worktree for the main clone and die before the harvest: a week's snapshot is lost for good.
  if grep -q EODL_REPO "$WT/scripts/weekly_snapshot.sh"; then
    EODL_REPO="$REPO" exec bash "$WT/scripts/weekly_snapshot.sh"
  fi
  echo "origin/master's copy has no hand-over; carrying on with the main clone's"
fi
echo "$(date -u +%FT%TZ) running $(git -C "$WT" rev-parse --short HEAD)"

git -C "$PRIVATE" pull -q --ff-only
# The warm step below runs master's src/search.py here; point it at the main clone's
# snapshots and search cache, which the MCP service reads (same symlinks as its worktree).
ln -sfn "$PRIVATE" "$WT/data/raw/private-snapshots"
ln -sfn "$REPO/data/processed/search" "$WT/data/processed/search"

DATE="$(date -u +%F)"
cd "$WT"
"$PY" -m src.harvest --out "$PRIVATE" --date "$DATE"
"$PY" -m src.reduce_snapshot "$PRIVATE/$DATE" --out "$WT/data/snapshots"

git -C "$PRIVATE" add "$DATE"
git -C "$PRIVATE" commit -q -m "Snapshot $DATE (weekly cron)"
git -C "$PRIVATE" push -q origin HEAD

# The other portals: raw copies only, in the private repo (nothing from them is published).
# One being down must not cost Edmonton or the other; the run fails at the end instead.
# Capped, since the harvester waits as long as a server's Retry-After asks (a run takes ~1 min).
missed=""
harvest_other() {  # NAME (also its subfolder) MODULE [ARGS...]
  local name="$1"; shift
  { timeout "${EODL_HARVEST_TIMEOUT:-15m}" "$PY" -m "$@" --out "$PRIVATE" --date "$DATE" &&
    git -C "$PRIVATE" add "$name/$DATE" &&
    git -C "$PRIVATE" commit -q -m "Snapshot $name $DATE (weekly cron)" &&
    git -C "$PRIVATE" push -q origin HEAD; } || missed="$missed $name"
}
harvest_other calgary src.harvest --source calgary
harvest_other alberta src.harvest_ckan
# The harvester keeps a snapshot whose category tree failed, and only logs it (src/harvest.py).
[ -f "$PRIVATE/$DATE/categories.json" ] || missed="$missed edmonton(categories)"
[ ! -d "$PRIVATE/calgary/$DATE" ] || [ -f "$PRIVATE/calgary/$DATE/categories.json" ] || missed="$missed calgary(categories)"

# The map's coordinates and regions for this week; next week starts from them. A failure
# (the layout gate, say) must not cost the snapshot: drop the partial output, land the
# snapshot without it, and fail the run at the end.
build_map() {
  "$PY" -m src.inventory "$PRIVATE/$DATE" &&
    "$PY" -m src.similarity "$PRIVATE/$DATE" &&
    "$PY" -m src.embeddings "$PRIVATE/$DATE" &&
    "$PY" -m src.layout "data/processed/similarity/$DATE" &&
    "$PY" -m src.regions "$DATE"
}
map=0
review=0
if build_map; then
  git -C "$WT" add "data/layout/$DATE" "data/regions/$DATE"
  review="$("$PY" -c 'import csv,sys; print(sum(r["needs_review"] == "1" for r in csv.DictReader(open(sys.argv[1], encoding="utf-8"))))' "data/regions/$DATE/candidates.csv")" || review=1
else
  map=1
  rm -rf "data/layout/$DATE" "data/regions/$DATE"
fi

git -C "$WT" add "data/snapshots/$DATE"
git -C "$WT" commit -q -m "Weekly reduced snapshot $DATE"
# Master's required checks bind admins, so the reduced copy lands through a PR the
# script merges itself (owner decision 2026-11-30). A failure is held until the warm
# below has run, then still fails the run so the cron opens an issue.
land=0
"$WT/scripts/land_snapshot_pr.sh" "bot/snapshot-$DATE" "Weekly reduced snapshot $DATE" \
  "Reduced catalogue snapshot, with the map's coordinates and regions when they built, from the weekly cron (\`scripts/weekly_snapshot.sh\`). The script merges this PR itself once the required checks pass." \
  || land=$?

# Embed the new snapshot here, not in the MCP service: it never embeds inside a request
# (src/mcp_server.py) and serves the previous snapshot until this has run. <1 GB.
# The service reads the main clone's private snapshots, so this doesn't wait on master.
"$PY" -m src.search --source edmonton --include-hidden warm > /dev/null
echo "$(date -u +%FT%TZ) search cache warmed: edmonton $DATE"
for name in calgary alberta; do
  "$PY" -m src.search --source "$name" --include-hidden warm > /dev/null || missed="$missed $name(warm)"
done
[ "$land" -eq 0 ] || { echo "$(date -u +%FT%TZ) reduced snapshot NOT on master (land exit $land)"; exit "$land"; }
[ "$map" -eq 0 ] || { echo "$(date -u +%FT%TZ) snapshot landed, but the map did NOT build for $DATE"; exit 1; }
# Nobody reads the log: a region that may have outgrown its name goes to an issue.
if [ "$review" -gt 0 ]; then
  gh issue create -t "Map regions need a name review ($DATE)" \
    -b "$review region(s) changed too much to keep their name unchecked: rows with needs_review=1 in data/regions/$DATE/candidates.csv."
fi
[ -z "$missed" ] || { echo "$(date -u +%FT%TZ) Edmonton is done, but these failed (harvest, push, categories or search warm):$missed; see data/DATA.md to fill the gap by hand"; exit 1; }

echo "$(date -u +%FT%TZ) weekly snapshot done: $DATE"
