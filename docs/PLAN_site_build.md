# Plan: build `site/` from the preview (T-49)

**Status 2026-12-29: done, the site is live (#254).** **Approved; the owner said yes to all five choices below (`docs/DECISIONS.md`). PR 1 (data) and PR 2 (pages) are merged. From PR 3, the stamping step (`src/stamp_site.py`) was written ahead; the launch PR carries the rest, on the 2026-12-25 data instead of the 2027-01-01 data (owner, 2026-12-29).** Source: `output/site-preview-2026-12-28/` (the map) and
`output/site-about-2026-12-28/` ("How the map works"), both git-ignored, main clone only.

## What changes for a visitor

The design is the preview's, unchanged. On top of it:

- "How this works" becomes a page of the site (`site/how.html`); in the preview it links to a private claude.ai page.
- The footer says "Catalogue as of <date>". The preview shows that date nowhere, though "Past week" is counted from it.
- Search also matches tags and column names, and the details list both (agreed by the owner 2026-12-28, not in the preview). Title matches come first.
  A row found by its column says which one.
- A link to any dataset of a series opens its dot. A link to a dataset that has left the portal, or is now a filter or map there, says so, with the date we last saw it.
- One line says download counts include automated downloads. The v0 page had it; the preview lost it.

## Three PRs

Work happens in the worktree `~/edmonton-open-data-landscape-site`; the main clone stays on `master` until the 2027-01-01 run (T-43).

1. **Data** (`src/site_build.py`). Add to the output: the ids of every series member, tags, column names, removed datasets, counterparts (choice 2), and
   the names drawn on the map. The topic list moves from `topics.js` to `data/topics.csv`, and its drawing rule to Python, so CI can test it.
   `open-data-scape-labels` keeps the wording (T-46) and is told before the file moves. Every new key goes through the allow-lists. v0's files stay until PR 2.
2. **Pages** (`site/`). `index.html`, `how.html`, CSS, JS and the Overpass font as files, with no Google Fonts and nothing left over from claude.ai. Remove
   the clusters (no colour uses them, so T-42 closes) and, on choice 1, the regions.
3. **Launch.** A stdlib step that copies `site/` and stamps each asset with its content hash (`docs/WEB_CACHE_BUSTING.md`), a Pages workflow that runs it, the site's link in
   `README.md` (the new README itself went in on 2026-12-28), and data built from the 2026-12-25 snapshot. **Merging this PR publishes the site:** GitHub Pages is already set to
   deploy from a workflow (checked 2026-12-29), so there is no later switch. It waits for T-10's checklist and the owner's look at the built site.

The 2026-12-25 coordinates were redrawn from embeddings for the launch (T-40); before that, every committed week was the old map.

## Tests

| What could go wrong | Check |
|---|---|
| The whole map turns white (S51) | `css()` run in node from pytest, with the browser's style call faked: the fault forced, light and dark |
| A page ships without the licence line or the unofficial note | every built page is read, not only `index.html` |
| Private text gets out | allow-lists; no description text in any built file |
| A series member's link opens nothing | every member id in the snapshot resolves to a dot |
| A removed dataset's link shows a bare map | removed ids are listed with the date last seen |
| A topic name sits where it doesn't belong | the drawing rule (5 datasets, half together, 40% of the dots around it) on made-up points |
| New page, old script | every CSS and JS link carries its file's current hash |
| An outside request | no built page loads a script, style or font from another site |

Each is broken on purpose once to see it go red. A browser script, run here and not in CI, repeats the preview's checks: 1280 light and dark, 390 light, no
script errors, no sideways scroll, and dot-coloured pixels on the canvas.

## T-9's "Left for v1" list against the preview

| Entry | At launch |
|---|---|
| Owner feedback | Done: S47 to S53 |
| The City's page in a frame under the map | Choice 3 |
| Join partners ("shares a column name") | Later; column names in the details cover part of it |
| Family folding | Later (T-25) |
| Reviewed cluster labels | Not needed: the preview has no clusters |
| Insight Community block | Partly: the block is named and topic names divide it; a survey's matches can still be other surveys |
| Weekly layout | Done: in the cron job |
| Column names and tags | In, PR 1 and 2 |
| Top-level category | Later; the preview filters by the City's own categories |
| Counterparts line | Choice 2 |
| "The City has 2 maps and 1 chart of this" | Later |
| External datasets and files (39 on 2026-12-25) | Not on the map; `how.html` says so |
| Vendored libraries | None needed: the map is plain canvas |
| A sortable table | Replaced by the side list, which reaches every dataset |

## The five choices (owner: yes to all, 2026-12-29)

1. **Drop the 16 region names (T-33)?** Proposed: yes. The City's categories and our topic names already label the map, and the preview never used the
   regions. There would be nothing to name after 2027-01-01, and the weekly region step can go after that run. Reverses the 2026-12-14 decision.
2. **Show "Also counted by Statistics Canada"?** Proposed: yes. The list is approved (17 pairs) and it touches 24 dots.
3. **Leave the City's page in a frame out of the launch?** Proposed: yes. The settled layout fills the screen, so nothing fits under the map, and the button already opens
   the page. Framing was never tested in a browser. Amends the 2026-12-12 T-27 decision.
4. **"Too new or unknown" as a hollow dot?** Proposed: yes, as in v0. Two dots in the preview's data; today they look filtered out.
5. **Leave survey columns out of the column search?** Proposed: yes. Their columns are the survey's questions, and the shared background ones would match nearly every survey ("age": 304 of 309). Without them the names add about 39 KB
   (compressed), with them about 165 KB; the map data is 47 KB. "ward" finds 55 titles, and 89 more datasets by column (first written as 215, which counted boundary columns the portal adds itself; those are left out). Loaded only when
   someone starts a search. `how.html` says survey questions aren't searched.

## Not in this plan

How the site stays current is T-50 (`docs/PLAN_site_updates.md`). One finding for it: the weekly job doesn't run `src/programmes.py`, which the site build needs.
