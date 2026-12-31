# Plan: better "Most similar datasets" lists for the surveys (T-53)

**Status 2026-12-30: approved by the owner, with the three choices as proposed. PR 1 is live since 2026-12-31 (#316). It shipped before the owner's 20-survey comparison, which comes later (owner, 2026-12-31).** It didn't have to wait for the
2027-01-01 run, as this plan first said: the weekly job doesn't run `src/site_build.py`. Numbers are from the 2026-12-25 snapshot
unless a line says otherwise.

**Changed while building (2026-12-30, from the code review):** step 1 now also drops the panel's name ("Edmonton Insight Community"), its tags and month variants of standard sentences. With a
median of 14 words left, they still steered the lists. **Built figures: 41 lists hold the most repeated dataset ("Rooflines") and 310 datasets are used, not 137 and 256.** So the weekly update
speaks up at 30% of the lists, not 60%.

**Changed again 2026-12-31, from the owner's first comparison (Cat Strategy: both lists were poor): the survey's own questions are added, from its column names.** The plan had missed them; there was
no reason on record. The earlier reason for leaving column names out was the background questions nearly every survey repeats (age, income), and the same more-than-three rule drops those.
- **What is used:** each part of a column name between underscores with 3 words or more, asked by at most three surveys, in question order, up to 80 words. A series uses all its surveys' columns, and columns about the browser are left out. 221 of the 285 surveys gain some; the rest have only codes
  such as `Q4_CigLitter`. No request to the portal: the weekly snapshot has the column names.
- **Figures:** the most repeated dataset ("SafeCityYEG Data") is in 32 lists, 320 datasets are used, 288 are in nobody's top five. A dataset's typical text is 30 words; a survey's was 6 and is now 59.
- **Tried:** 40, 80, 150 words and no cap give 30, 34, 41 and 38 lists for the most repeated dataset (before the code review's four fixes, which took 80 words from 34 to 32). Averaging the title's score with the questions' was no clear gain: of 23 lists one session read, 6 were
  better without it, 5 with it.
- **It costs some lists:** "Illegal Cabs" keeps one vehicle-for-hire dataset of three, and "Liquor Store Separation Distances" loses Alcohol Sales Licences, because their answers are about signs and places.
- **Column descriptions too, 2026-12-31 (the owner asked, about Ad Awareness Survey).** The weekly snapshot has them and nothing read them. For about half the surveys they hold the full question, where the column name is a code. The
  instructions and answer choices around it are dropped, then the same rules apply. They only fill what the column names leave of the 80 words. **Figures now: 37 lists, 320 datasets, 286 in nobody's top five, typical text 75 words; 259 of the 285 surveys gain wording,
  was 221.** The code review found six ways the wording was cut wrong or instructions got through; all fixed, and 15 more lists changed. Putting descriptions first, or in column order, gave 40 and 38 lists and changed about 145. One session read 30 of the 90 lists a near-identical trial changed: better where there was only a title (Communal Waste Collection, Aquatics Programming, both on encampments, two on property assessment), worse for On Street Parking, which loses the parkade data,
  and Commercial Vehicle Enforcement Unit. Ad Awareness Survey still gets bike datasets, because its questions are about a bike safety ad.
- **The comparison starts over again** with 20 other surveys and a "both are bad" choice, which is recorded but isn't a win.

The table and "What stays weak" below describe the version before this.

## In short

285 of the 916 dots are Edmonton Insight Community surveys, and nearly all of them list the same few questionnaires as most similar. They get lists made another way, which
name datasets on the survey's subject where the City has any. The other 631 lists and the map stay as they are.

| Top five of the 285 surveys | Now | Proposed |
|---|---|---|
| Lists holding the most repeated dataset | 268 | 137 |
| Different datasets used | 25 | 256 |
| Places that changed from 2026-12-11 to 2026-12-25, of 5 | 0.56 | 0.06 |

The third row may flatter the proposal: the 2026-12-11 lists on the "now" side were made before tags were sorted (2026-12-23), which moved lists by itself.

## How a survey's list is made

1. **Drop copied sentences.** A sentence that more than `RARE_TEXT_MAX_UNITS` dots share (numbers ignored) is left out of the text. For the surveys that leaves the title and the tags.
2. **Compare again** with the same language model.
3. **Mark down datasets that are close to everything** (CSLS, k=10, a standard correction for this; `docs/FINDINGS_text_length_2026-11-28.md`).
4. **Leave out every other survey**, not only the Insight Community ones.

**Found while planning:** the tested version recognised surveys by the City's category, which misses 8, such as "Edmontonians' Perception Survey - Park Usage" (in 60 lists).
`is_survey` in `src/site_build.py` catches them. That is why this table says 137 and 256 where `TODO.md` says 122 and 250: the freed places went partly to SafeCityYEG Data.

## What stays weak

- **SafeCityYEG Data is in 137 of the 285 lists**, and "Annual Collision Report - Objects" in 82.
- **A survey on a subject the City has no data on still gets five datasets** (Gift Shops). Choice 1.
- **No labels.** One session read 10 random lists. The older hand check left these surveys out.

## The build

**PR 1: the lists**
- **New module `src/survey_lists.py`:** reads the raw snapshot, the inventory, the unit list and the programmes; writes `data/processed/similarity/<date>/survey_lists.csv`
  (unit, rank, neighbour, score). No description text in the output. It takes about 95 seconds and 0.9 GB of memory.
- **`src/site_build.py`** uses that file for the 285 and the present matrix for everyone else. It stops if the file is missing, or if a survey has no list.
- **Page text:** "How the map works" and "How similarity works" both say these lists say little. Both get the new method and its limits, and the panel of these surveys gets a line
  saying their list is made differently.
- **`data/site/` is rebuilt**, and the PR shows old and new lists for a sample.
- `docs/DECISIONS.md` row, citing the tests below.

**PR 2: the weekly job**, together with PR 4 of `docs/PLAN_site_updates.md`, before Friday 2027-01-08. The order is programmes, survey lists, site build. If the new step fails, the
site keeps last week's data and an issue is filed, as for any other site step; the snapshot has already landed. PR 1 must be in first.

## Tests

Each is broken on purpose once to see it go red.

| What could go wrong | Test |
|---|---|
| A survey appears in one of the 285 lists | made-up data with a survey filed under another category |
| Another dataset's list changes | the 631 are identical with and without the new file |
| The new file is missing, partial or from another snapshot | the build stops |
| Copied sentences stay in | a sentence shared by many dots doesn't change the text; a rare one does |
| The lists drift back to one dataset | the build notes it in the weekly update when one dataset is in more than 60% of the lists (now 48%) |

## The owner's choices (all as proposed, 2026-12-30)

1. **Surveys with no good match.** Proposed: show the five anyway, with the line in the panel. A cut-off ("no close match") needs a score limit, and nothing has been labelled to set one.
2. **A hand check before it goes live.** Proposed: yes, a short one. 20 random surveys, old and new list side by side, and you say which is better. If the new one doesn't win on
   at least 12, it doesn't ship. **Changed 2026-12-31 (owner): it ships first and the check comes later.** The page holds fixed copies of both lists, so later changes don't affect it. Under 12 wins reopens the question.
3. **The page text above.** Proposed: yes. The present sentences would be wrong once the lists change.

## Not in this plan

The other 631 lists, the map, search, and the "Text-length lean" item in `TODO.md`, which would apply the same method to every dataset and needs new labels first.
