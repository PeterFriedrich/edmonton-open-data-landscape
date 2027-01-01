# Plan: draw each family as one dot (T-55)

**Status 2026-12-30: the mock-up is approved and the owner made the three choices below.** Both PRs are built (2026-12-31), after PR 1 of `docs/PLAN_survey_lists.md` (T-53) went live. They go live together, once the owner has tried PR 2 on a phone.
Numbers are from the 2026-12-25 data.

## In short

81 confirmed families (226 dots, 359 datasets) are versions or parts of one thing. Each becomes one ringed dot that opens into its members on click, so the
map goes from 916 dots to 771. No dataset leaves the map's data, the search or the lists. The build is two pull requests: the data, then the page.

Approved in the [mock-up](https://claude.ai/artifact/Wu9XgD3ecu3ZhZitLQfVS1) (private): one dot by default, the ring, the handling of near misses, and a second click to close. `TODO.md`
T-55 has the sizes and distances.

## The owner's choices (2026-12-30: all three as proposed)

1. **What do the counts say?** As now: every member counts (916). The lists still name each member, so the numbers match what you can scroll through. Counting a family
   once gives 771, but then "4 datasets" could sit above 9 rows. Cost: a filter can say 12 and show 9 dots; the key's "Several versions or parts" explains it.
2. **Does the "Families: one dot / separate" switch ship?** No. It was for comparing. Search, the lists and a click reach every member, and with the switch each
   feature would need testing twice.
3. **Another family in "Most similar": one line or several?** One line, its best match. Today 214 of the 916 top fives name two or more members of one other family, such as
   the same census table by ward and by neighbourhood. This wasn't in the mock-up.

## The data (PR 1)

- **`map.json` gets a `families` list:** `{"kind": "versions" or "parts", "dots": [keys]}`, the dot that stands for the family first. No new file for the page to load. Only the
  dots' keys and the kind are published.
- **`src/site_build.py` makes it** from `data/families/reviewed.csv` and `kinds.csv`. First comes the most downloaded member not marked deprecated; the newest wins a tie.
- **A dataset's own family leaves its "Most similar" list**, and the next matches move up. This changes 138 top fives. It is done in the build, as for datasets of the same programme
  (`docs/DECISIONS.md`, 2026-11-20). The mock-up did it in the page.
- **The family also leaves the same-programme list**, or 90 dots could name the same datasets twice, once in each list.
- **Choice 3 has to be made here too:** folding only the ten matches the page now gets would leave 19 datasets with fewer than five.
- **`data/site/` is rebuilt.** The present page ignores the new field, so this PR can go live alone; only the lists change.
  **Until PR 2 is live, a dataset's details don't name the rest of its family anywhere:** it has left both lists, and the page doesn't draw the new field yet.
- **As built, with T-53's survey lists:** 327 top fives change. 138 held the dataset's own family, and 228 named another family twice (214 before T-53).

**With T-53:** its survey lists replace the matrix for 285 surveys, then the same family rules apply to both kinds of list. That is why T-53 goes first. Its hand check of 20
surveys then judges T-53's change alone.

**Week to week:**

| What happens | What the build does |
|---|---|
| A new dataset belongs to a family | It stays a separate dot until you review it |
| A member is gone, or a series was renamed | The family is drawn without it, and the weekly update names it |
| Fewer than two members are left | No ring; the update says so |
| A confirmed family has no kind | The build stops |

## The page (PR 2)

- **From the mock-up, rewritten and reviewed:** the ring, opening and closing, the near-miss rule, the family's list in the details, "Back to the ...", and the key's extra entry. Its
  code still fits the page after the "More filters" change (all 38 edits find their place). The switch, the second look and the test hook stay out.
- **Colours with a filter on** (new): the mock-up colours a family by its largest member even when only a small one passes. In 47 of the 81 families the members fall in different size
  bands, so "Under 100 rows" could show a dot in the 100,000 colour. The owner chose (2026-12-30): only the members that pass set the colour.
- **Type colour:** two families mix types (the Climate Perception Surveys and a federal census pair). They take the colour of their first dot.
- **A link to any member** opens the family with that member chosen, as search does.
- **The saved list:** a saved member marks its family's dot; "Show only these" shows the family if any member is saved.
- **"How the map works"** gets a short paragraph on families. Its example map and the "about four in ten" sentence keep using all 916 positions, which don't move.

- **As built, different from the mock-up:** on a phone the key says "Several datasets", because the longer text made the key 39 px taller; an opened dot stays inside the
  map's edge; choosing any member of the family you left ends "Back to the ..."; and with a filter on, a click opens the first member that passes, which the pointer's label names, and a second
  click there closes the family; for half a second after a family opens, clicks on the map do nothing, so a double-click can't move on to another dataset.
- **Added after the owner tried it (2026-12-31):** the family's dots covered its related datasets, or those lay in a pile, so many couldn't be clicked. While a family is open they now
  move to the nearest free place, clear of the family, of each other and of the phone's details sheet. To reach a dot underneath, close the family.
- **Then for every dataset on a phone (owner, 2026-12-31):** with no hover, every look at a dot is a tap. While a dataset is open there, only its related datasets and its family take taps, until a
  tap on empty map or on the dataset itself closes it. On a computer other dots still open. On both, the half second after any dataset opens takes no click on the map, so a double-click can't open a second one.
- **Then a look before you go (owner, 2027-01-01):** blocking the other dots didn't let you look through the related ones, since a tap still opened each. On a phone the first tap on one now shows its name and the
  second opens it; see the "first tap shows the name" row in `docs/DECISIONS.md`.

## Tests

Each is broken on purpose once to see it go red.

| What could go wrong | Test |
|---|---|
| A dot in two families, a family of one, an unknown key or a missing kind | made-up families; and a check of the committed `data/site/` |
| A lost member goes unnoticed | the build's report names it |
| A family member stays in either list, or a list falls under five | made-up data, and all lists of the rebuilt data |
| A member can't be reached | every one of the 226 opens from its link and shows its family (browser) |
| A near miss opens another dataset | the mock-up's click test, by mouse and touch (browser) |
| A related dataset can't be clicked while a family is open | a click on each one, for all 81 families (browser) |
| On a phone, a tap leaves the open dataset for an unrelated one, or can't close it | taps on related dots, other dots, empty map and the dataset itself, across the 690 datasets with no family and the 81 families (browser; `ALL=1` taps every related dot) |
| On a phone, a tap opens a related dataset instead of naming it, or the name hides the others | one tap after another on every related dot and member, for one dataset in three and all 81 families (browser) |
| Colours, filters and the saved list with families closed | one check for each colouring, each menu and a saved member (browser) |
| The key grows on a phone, or covers dots on a computer | its size at 390, 1000 and 1280 px (browser) |

The browser checks go in `tools/check_site.mjs`, which runs here and not in CI. The click test needs dot positions, so it works them out from the page's canvas and `map.json`
or the page exposes them; whichever is simpler, nothing for tests alone ships. (As built: the check adds one line to its own copy of `app.js`, which keeps the positions the page hands to its drawing hook.)

## Order

1. T-53, PR 1, after the 2027-01-01 run.
2. This plan's PR 1, then PR 2. You try PR 2 on your phone before merging it.

The weekly job needs no change of its own: it runs `src/site_build.py` once PR 4 of `docs/PLAN_site_updates.md` is in.

## Not in this plan

Finding new families, reviewing the ones not yet decided, families in the search for agents, and topic groups (T-25 step 5).
