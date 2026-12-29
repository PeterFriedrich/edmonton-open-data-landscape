# Plan: keep the live site current (T-50)

**Status 2026-12-29: approved; the owner's answers to the three choices are below (`docs/DECISIONS.md`). PRs 1 to 3 are merged and the site is live. PR 4 (weekly job) is left.** Companion to `docs/PLAN_site_build.md`, whose PR 3 puts the site online.

## In short

The weekly job already refreshes the catalogue copy and the map's coordinates every Friday at 08:00 UTC. It gets two more steps: build the
site's data and check it, then confirm that the public site shows it. If the new data fails a check, the site keeps last week's and an issue is filed.

## What happens each Friday

1. **Harvest, matches, map:** as today.
2. **Build the site's data:** `src/programmes.py` (which the job doesn't run today), then `src/site_build.py`. About 5 seconds together.
3. **Check it** (next section). If it passes, it replaces `data/site/`, the one committed folder the site is built from. If not, the folder stays as it was.
4. **Land it** through the pull request the job already opens and merges itself, as its own commit after the snapshot's. Undoing the site's data then
   leaves the snapshot alone.
5. **GitHub publishes.** The Pages workflow (PR 3) runs on every push to `master` that touches `site/`, `data/site/`, `src/stamp_site.py` or the workflow itself.
6. **Confirm.** After the search step, the job fetches the public `map.json` until it is the file it just landed, for at most 15 minutes. If it never is, the
   run fails. A failed or switched-off publish shows up here, and nowhere else that the job can see.

The snapshot always comes first: nothing about the site can cost a week's snapshot, which can't be recovered later.

## What stops a bad build

| Check | Why | If it fails |
|---|---|---|
| The map or the site build errors | The map already stops if dots move too far in a normal week. The build already refuses a "How the map works" example that left the map, and mismatched inputs | site held |
| A dataset has no coordinates, or no dot | It would be missing from the map without a word | site held |
| More than 5% fewer dots than the site shows now | A half-read catalogue. The most ever lost in a week is 1 dataset of 1,426 | site held |
| The survey or the census group shrinks by more than 5% | The census group's key is a hash of the City's own Purpose text. If they reword it, 85 datasets become "Unnamed programme" | site held |
| A download count fell, a counterpart is gone | Already handled as "unknown" or left out | published, in the update |
| "About four in ten" in `how.html` is no longer true (outside 35 to 45%) | One sentence is off, not the map | published, in the update |
| The map was redrawn from scratch | The dots move much more than in a normal week | waits a week, issue filed (choice 2) |

**Held** means the old data stays online, the run fails, and the issue points at the log, which names the check. If the change is real (the City did remove 100 datasets), one command
accepts it by hand, and what was accepted doesn't hold the weeks after.

CI also gets a check that the committed `data/site/` and the pages fit together, on every pull request. Without it, a change to the pages that needs a new field could merge
while the committed data is still the old shape, and the live site would break until Friday.

## What tells us when it fails

| Failure | How we hear |
|---|---|
| A step fails, the site is held, or the publish never shows up | The run fails and cron files a GitHub issue (exists) |
| The job never ran, or the server is down | healthchecks.io emails the owner (exists) |
| Published, but something needs a look | A line in the weekly update, the first week only |

## By hand, between Fridays

- **A change to the pages** needs nothing: merging it publishes.
- **A change to the topic names or the counterpart list** reaches the site on the next Friday, or the same day with the same build-and-check command and a pull request. It
  has to run on this server, since the matches and the raw snapshots aren't in the public repo.
- **Undo a bad week:** revert the "Site data <date>" commit; merging that publishes the week before. If the cause isn't fixed by Friday, the job publishes it again, so
  the fix goes in first.

## What it costs

Measured on the 2026-12-11 and 2026-12-25 data: the folder is 1.9 MB, and replacing it adds about 0.25 MB to the git history, or about 13 MB in a year. The repo is
30 MB now, and each weekly snapshot adds 0.7 MB. Every dot moves slightly each week, so the coordinates always change, even when no dataset does.

## The three choices (owner, 2026-12-29)

1. **Update every week with nobody approving it: yes, with an update each week.** The catalogue changes little (12 weeks: 10 datasets
   added, 2 removed), so approving each week would be a chore that mostly finds nothing. The update lists datasets added, removed and renamed, and names that came or went on the map.
2. **A map redrawn from scratch: warn, wait, then publish by itself.** This happens about every 3 months; the next is 2027-03-26, 91 days after the launch map. The new map goes to `data/site-next/` and an issue
   says so. The first good build at least 6 days later goes out (6 days from when it was put up, and a second try at the redraw starts its own wait), so normally the next Friday's. Until then the site keeps the old map and the old data. The Pages workflow also publishes the waiting copy
   at `/next/`, so the owner can open it on a phone. To stop it, or publish it sooner, the owner says so in a session.
3. **Tell visitors when the copy is old: yes.** When the catalogue date in the footer is more than 3 weeks ago, it adds "This copy hasn't been updated for N weeks."

## How the update reaches the owner

GitHub sends no email about issues filed from your own account, and the job uses the owner's. Another repo on this server already solves this (from the `server` session, 2026-12-29): a small
workflow has GitHub's own bot comment on the issue and mention the owner, and that does send an email.

- **Weekly update:** a comment each Friday on one long-lived issue, "Weekly map update".
- **Redraw warning:** its own issue, so it stands out and can be closed.
- **"Weekly snapshot failed":** gets the email too. Today that issue emails nobody; only healthchecks.io does.

The workflow only acts on what the owner's account posts, because anyone can comment on a public repo. It is tested once, and the owner says whether the email came.

## Four pull requests

1. **Build and check** (merged, #252): `src/publish_site.py` runs the checks, copies only the data files into `data/site/`, holds a redraw back and writes the update. With the CI
   check and choice 3's line. It doesn't touch the weekly job.
2. **Email** (merged, #253): the workflow above. Tested 2026-12-29: the owner got the email.
3. **Launch** (merged, #254, 2026-12-29, on the 2026-12-25 data; PR 3 of `docs/PLAN_site_build.md`): makes the first `data/site/` with that module, and adds the Pages workflow, `/next/` included.
   **Merging it publishes the site**, so the owner looks first.
4. **Weekly job** (after the launch, before Friday 2027-01-08): the two steps and the update in `scripts/weekly_snapshot.sh`, and the region step comes out (T-33). It can't merge before the
   2027-01-01 run, because the job uses whatever is on `master`. If it misses 2027-01-08, the site is a week behind and nothing else happens.
   **Also here, before the 2027-03-26 redraw:** `src/layout.py` writes the redraw's id and carries it forward. Today `redraw` in `src/site_build.py` reads the redrawn week's file as it is now, so if that week is
   laid out again after a later week was, the later week gets the new id with the old dots, and the new map could go out without its own wait. Until then, lay out the later weeks again too, before building.

## Tests

Each is broken on purpose once to see it go red.

| What could go wrong | Test |
|---|---|
| A bad build replaces good data | each "held" row above, on made-up data: the folder is unchanged byte for byte |
| A site failure costs the snapshot | the weekly script with a stub build that fails: the snapshot and the map still land, and the run fails |
| The publish fails silently | the weekly script with a stub site that keeps serving the old file: the run fails |
| Private text gets out | only the named data files are copied, and the build's allow-lists already cover their fields |
| New pages with old data | the committed data has the fields the current build writes, and `src/stamp_site.py` runs on it |

**Not testable before launch:** the real publish and step 6 against the real address. Merges by the job do start workflows (its 2026-12-25 merge ran the tests on `master`), and
Pages accepts deployments from `master` (checked 2026-12-29).

## Not in this plan

Calgary and the province on the site, updates more often than weekly, and the Haiku summaries (T-51).
