# Plan: datasets about Edmonton that aren't on the City's portal (T-56)

**Status 2026-12-31: the owner approved the three choices as proposed, through `open-data-scape-labels`. PR 1 (#329) is merged and live since 21:47 UTC the same day. PR 2 (the map) still needs its
mock-up approved.** Publishers were checked live on 2026-12-31. Scope: the city proper, whoever
publishes it, plus at most datasets that cross the boundary (`docs/DECISIONS.md`, 2026-12-31).

## In short

A short list kept by hand, 14 entries to start. PR 1 puts them in agent search, among the City's results and labelled with their publisher and terms. PR 2 puts them on
the map, visibly marked, after a mock-up. We keep only a description and a link, never the data. No ArcGIS adapter: it would serve one publisher.

## The owner's choices

1. **Mixed into the Edmonton results, or a list of their own?** Proposed: mixed in. A separate list always returns its best five, so every question about trees or snow
   would get five unrelated entries. Tried on 38 searches (with 15 entries, as the police's two layers were still separate):

   | | Separate list | Mixed in |
   |---|---|---|
   | 19 searches an outside dataset should answer | always shown, with unrelated ones | 17 have one in the top five |
   | 19 searches it shouldn't | unrelated entries every time | 1 has one ("garbage collection days") |
   | The City's own results | untouched | same order in all 38; an outside one can push the fifth out |

   I wrote the searches, so this shows the idea works, not how well. It departs from "each source is ranked on its own" (`docs/DECISIONS.md`, 2026-11-17), which was
   decided because the province's 1,682 records could crowd Edmonton out. 14 can't.
2. **Which entries?** Proposed: the table below.
3. **Are datasets without an open licence allowed in?** Proposed: yes, with the terms shown in every result. Otherwise the police data, which started this, is out.

## The first entries

| Publisher | Entry | Terms |
|---|---|---|
| Edmonton Police | Occurrences since 2023, one row per report | No open licence: no commercial use, and not to be used to compare areas for safety |
| City performance site | Recreation centre attendance | None stated |
| | Major attractions attendance | None stated |
| | Inflation, Edmonton metropolitan area | None stated |
| | Labour market status, yearly | None stated |
| | Employment, full and part time | None stated |
| | Small and medium businesses | None stated |
| Borealis (universities) | Edmonton Area Survey, 1977 to 1986 (10 datasets) | None or limited; says to contact the owner |
| | Profile of Edmonton Neighbourhoods, 1996 to 2016 (5 datasets) | 2016 is CC0; the others limited |
| | Calgary and Edmonton plebiscites, 1907 to 1998 | CC0 |
| | Edmonton Food Policy Council study, 1990 | None stated; says to contact the owner |
| | Victims of Crimes Survey, Edmonton, 1985 | Statistics Canada Open Licence |
| | Addresses, materials and heights of buildings, 1913 | None stated; says to contact the owner |
| | PurpleAir air quality sensors, 2024 to 2025 | CC0 |

**Left out:**

- **The police's "last 365 days" layer:** the longer one holds the same 81,101 reports for those dates. Its link goes in the entry.
- **Three raw tables on the performance site** (ConnectEdmonton Raw Data, CBP, PIPS_Database): two have no description, and the third is raw reporting data for managers.
- **Borealis:** annexation history and modelled NO2 (every file is locked), three old map sheets, video clips, ground resistivity readings, a set of six-city background
  papers, and personal histories from the Japanese community association.

The performance site's measures and stories stay with T-39.

## PR 1: the list and agent search

- **`data/outside/datasets.json`, by hand:** id, title, publisher, description, columns, link, terms, last updated, number of datasets, and the date someone checked it.
  Descriptions are written here, not copied, so no publisher's text is republished. The police entry names its occurrence types ("break and enter", "theft"), or searches
  for them miss.
- **`src/records.py`** reads it into the usual record plus `terms`. **`src/search.py`** adds those records to Edmonton's. The City's records keep their own word weights,
  which is what keeps their order the same. The outside entries are weighted on both lists together, or a word only they use ("arson") would count for nothing.
- **Each such result says so:** `source` is `outside`, with the publisher and terms. The City's results don't change shape. The tool's description explains the label.
- **Their vectors are cached apart from the City's.** The service never embeds, and skips a source it has no vectors for. In one cache, an edit to this list could switch
  off all Edmonton search. Apart, the City's results carry on and the reply says the outside entries are missing.
- **Peek:** none for the outside entries.
- **Built 2026-12-31 and tried on 54 new searches,** written by the session: 26 of the 30 an entry should answer have it in the top five (not "graffiti complaints", "how busy
  are swimming pools", "drug offences" or "assault statistics by neighbourhood"), and none of the other 24 has an outside entry there. The City's 916 kept their scores and
  order in all 54.
- **`python -m src.outside --check`** asks each link whether it still answers and lists entries not checked for a year. By hand at first.

| What could go wrong | Test (each broken on purpose once) |
|---|---|
| The City's results change order or score | made-up records: the same with and without the outside list |
| An uncached list switches Edmonton off | the City's results still come, and the reply says what is missing |
| An entry without publisher, link or terms | the build stops |
| An outside result passes for the City's | the result has `source: outside` and its terms |

**Deploy:** done 2026-12-31, before the weekly run of 2027-01-01: that run uses `src/search.py` from `master` only in its last step, after the snapshot has landed, so a failure there would cost a warm by hand and no data. After the merge `server` updates the search service, and a warm
run fills the cache. A later edit to the list is deployed the same way: the service keeps its own version,
still cached, until then. Tell `open-data-scape-labels`: T-37 measured the search without this.

## PR 2: the map

Mock-up first, for the owner to approve. Proposed:

- **A different shape, not only a colour,** and a line in the details: "Not on the City's portal", the publisher, the terms and the link.
- **Each sits among the City datasets it is most like, and no other dot moves.** The weekly layout doesn't know about them.
- **They stay out of "Most similar" and the counts.** 916 stays the City's number. This follows `docs/DECISIONS.md`, 2026-11-26: other sources never mix into a dataset's
  own neighbours.
- After T-53 and T-55, which change the same page.

## Not in this plan

Neighbouring municipalities, Statistics Canada tables, the other 262 Borealis datasets that mention Edmonton, and plotting any of this data. Whether each item also counts
as "held by another body" in T-16 is decided there.
