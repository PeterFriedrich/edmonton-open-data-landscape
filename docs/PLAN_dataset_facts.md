# Plan: size, location and the City's own maps in a dataset's details (T-52)

**Status 2026-12-29: approved by the owner, with the three choices as proposed. PRs A and B are built; C is left.** Numbers are from the 2026-12-25 snapshot.

## In short

A dataset's details get three new facts, for people choosing a dataset for a project:

| Fact | Example | Datasets | New requests to the portal? |
|---|---|---|---|
| The City's own maps and charts of it | "The City has 2 maps and 1 chart of this", with links | 238 of the 916 dots | No |
| Whether it has locations | "Has locations: points" | 290 of the 916 dots | No |
| Size | "439,778 rows, 17 columns" | nearly all | Yes, one small one per dataset |

## PR A: maps, charts and locations

- **From the snapshot we already save.** All 280 maps and 179 charts trace back to a dataset through `parent_ids`, some through another map or a filter.
- `src/site_build.py`: a `geo` field per dot (points, lines or areas, from the column types; since the code review also 8 dots with plain Latitude and Longitude columns) and a `views` list in the panel files (id, title, map or chart).
  Both go on the allow-lists.
- **A series** lists the maps of every member. It has locations if any member does (279 of the 282 have them in every member).
- **Long lists fold.** 6 dots have more than 5 maps and charts; one survey has 67. Show 5, the rest behind "+N more", as the tags do.
- `site/js/core.js`: a row for locations, and a block for the maps under the buttons. `data/site/` is rebuilt.
- Doesn't touch `scripts/weekly_snapshot.sh` or `src/layout.py`, so it can go in before the 2027-01-01 run.

## PR B: row counts

- **New module `src/row_counts.py`:** asks `/resource/{id}.json?$select=count(*)` for each of the 1,429 datasets, one request every 5 seconds (planned as about 2 hours; the first run took 2 h 51 min and got 1,425).
- **Output `data/row_counts.csv`:** id, rows, date counted, and the dataset's `data_updated_at` at that time. Only counts, so it can be public.
- **Later runs** ask only for datasets whose `data_updated_at` moved: about 440 a week.
- **No silent gaps:** a dataset that fails keeps its old count and date, or shows no size, and the run lists it. A run in which more than 5% of all datasets go unanswered is an error.
- **On the site:** "439,778 rows, 17 columns". A series shows its smallest and largest member ("385 to 402 rows each").

**Tried 2026-12-29, 12 datasets:** 11 answered, 9 of them within 5 seconds and the slowest in 5.8; one has 3.4 million rows. One (`ctwr-tvrd`, bus trips)
gave no answer in 30 seconds, then answered in 8.5 a few minutes later. So the module waits up to 60 seconds, tries the failures once more at the end of the run,
and stops after 5 failures in a row or at any "slow down" (429).

**Do we need to ask the City?** No: it is the portal's public API. Without an app token, requests share a pool per IP address and may be slowed down
(sources and wording: `data/DATA.md`, "Row counts and request limits"; no number given). At this rate we don't need a token.

## PR C: weekly

The count step joins the weekly job after `docs/PLAN_site_updates.md` PR 4, so not before the 2027-01-01 run. A failed count never costs the snapshot or holds the site.

## The owner's choices (all as proposed, 2026-12-29)

1. **Counting rows asks the dataset itself, not only the catalogue.** So far everything came from the catalogue. Proposed: yes, for counts only. It gets a `docs/DECISIONS.md` row.
2. **A "Has locations" menu in "Show only"?** Proposed: not yet. It takes 37 px from a phone's screen, which was just freed for the map, and the computer's bar is full. The fact goes in the details first. **Built 2026-12-30** behind a "More filters" button (`docs/DECISIONS.md`).
3. **Colour or filter the map by size?** Proposed: later, once the counts are in and we know how they spread. **Colour: built 2026-12-30** (`docs/DECISIONS.md`). **Filter: built 2026-12-30**, behind "More filters".

## Checks

- Python: a map of a map reaches its dataset; a missing parent is reported; a failed count is never shown as 0; an unchanged dataset isn't asked again.
- `tools/check_site.mjs`: the three facts show for a known dataset, the long list folds, and nothing scrolls sideways on a phone.
- Each is broken on purpose once.
