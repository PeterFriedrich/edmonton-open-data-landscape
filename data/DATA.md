# Data Sources

Reference for raw input files. Update this file when you discover column name
quirks, encoding issues, or anything unexpected. Do not rely on memory — write it
down here. A defect in the *publisher's* data goes to the central register
(`docs/DATA_ISSUES.md` says how); how we read around it stays here, with a link
to the issue.

**Download completeness:** an API that pages or caps (`$limit` on Socrata, for
instance) truncates *silently* — it returns exactly that many rows with no
error. Every downloader verifies its row count against the live server count
and fails hard on a mismatch. A matching count can still be empty (the API
reports 0 and returns nothing), so the catalogue harvest also fails below half the
latest earlier snapshot's asset count (`asset_floor` in `src/harvest.py`, 2026-10-21).

**Vintage:** record, per source, the dataset id, the retrieval timestamp and
the publisher's own last-updated stamp. A guard must measure the DATA (row
counts, max date in the file), never a metadata string that can go stale
while the guard stays green.

## Sources

### data.edmonton.ca catalogue metadata (Socrata)
- **Publisher / URL:** City of Edmonton, https://data.edmonton.ca. Two endpoints:
  Discovery API `https://api.us.socrata.com/api/catalog/v1?domains=data.edmonton.ca`
  (paged with `limit`/`offset` and `order=dataset_id`), and per asset `https://data.edmonton.ca/api/views/{id}.json`.
- **Retrieved:** first full listing **2026-10-02 04:31–04:32 UTC**, by
  `python -m src.harvest`: 21 pages × 100, 2088 unique ids = `resultSetSize`, no
  duplicates, no app token. Raw: private repo
  `PeterFriedrich/edmonton-open-data-landscape-snapshots`, `2026-10-02/` (cloned at
  `data/raw/private-snapshots/`). Public reduced copy: `data/snapshots/2026-10-02/`.
  The manifest's `code_sha` is the master commit the harvester branch started from;
  the harvester itself was not yet committed. Earlier probe (2026-10-01, 1 Discovery
  page + 3 views calls) is kept locally in `data/raw/probe_2026-10-01/`.
- **Paging needs an explicit order.** The default order is relevance, which shifts
  between requests. The 2026-10-09 cron run got `9rqj-xqy4` on two pages and lost
  one id (2087 unique of 2088), and the harvester's guard failed the run (issue #26).
  `order=dataset_id` gives a sorted and complete listing (checked 2026-10-10:
  2088 of 2088, ascending).
- **Size:** raw listing 1.72 MB gzipped (~14 MB raw); reduced public copy 0.67 MB
  gzipped. Weekly that is ~90 MB/yr private and ~35 MB/yr public. Views responses
  (not harvested) were 5–56 KB each in the probe.
- **Retention (proposed):** keep every weekly snapshot in both repos; revisit if
  the private repo passes 1 GB.
- **Wayback Machine:** the CDX index has **no captures** of
  `data.edmonton.ca/data.json` (checked 2026-10-02, any status). No pre-project
  history to backfill from that source.

**Whole-catalogue survey (2026-10-02 snapshot, 2088 assets):**
- **Types:** dataset 1421, map 279, chart 179, filter 108, story 61, href 21,
  file 18, calendar 1. Columns only on datasets (1421) and filters (108).
- **Parents:** 606 assets have `parent_fxf` (19 have more than one); no dataset
  has one. 31 parent ids are not in the listing (private or deleted parents).
- **`provenance`:** all 2088 are `official`. The Discovery API may leave out
  community assets by default; unchecked (M1c).
- **Licence (`metadata.license`):** "See Terms of Use" 1873, none 203, "Canada
  Open Government Licence" 12. 75 descriptions mention a licence.
- **Attribution:** City of Edmonton 1389, none 469, EPCOR 72, Statistics Canada 31,
  Alberta Health Services 24, Environment Canada 11, others.
- **Categories:** Surveys 463, Vehicle Speed 341, Census 212, none 174, City
  Administration 131, Externally Sourced Datasets 107, … The three biggest look
  like yearly/per-site series (pitfall 2), so the "real dataset" count will be far
  below 1421 once M1c collapses series.
- **Category tree:** the listing carries only an asset's own category (`Census`), not
  what it sits under (`Demographics`). The portal serves the tree at
  `https://data.edmonton.ca/api/configurations.json?type=view_categories&defaultOnly=true&merge=true`
  (undocumented; `properties[].value.parent`). The harvest saves it as `categories.json` in
  each raw snapshot (first weekly run due 2026-12-25), and the inventory's `category_parent` reads it.
  2026-12-24: 49 categories, 26 with a parent; 1,210 of 2,099 assets sit in one that has a
  parent, and the 40 categories in use roll up to 22. `Data Sharing` (3 assets) isn't in
  the tree. Earlier snapshots have no file, so their `category_parent` is blank; the
  config's own `updatedAt` was 2024-08-21, before our first snapshot. Calgary's tree has 12
  categories and no nesting. If a weekly run reports `edmonton(categories)`, save that URL's
  JSON as `<date>/categories.json` in the private repo by hand (Calgary: `calgary/<date>/`).
- **Custom-field fill (of 2088):** Update Frequency 2008, Automated or Manual
  1829, Primary Dataset or View 1820, Duplicates Removed 1716, Verified for
  Accuracy 1713, Internal or External 1440, Purpose 1169, Period of Coverage
  1105, Coordinate System 953, Date Made Public 853, KPI Field 2 309, Date
  Updated 264, Dataset Dependencies 199, Datum 196, Job Scheduling 138, Date
  Created 112, plus rare story/admin keys.
- **Claimed update frequency:** Not Updated (Historical Only) 1025, Weekly 373,
  When Necessary 210 (+14 "When necessary"), Daily 155, Monthly 74, Annually 73
  (+19 "Annual"), X times per day 24, Hourly 22, Quarterly 9, Near Real-Time 7,
  Bi-Weekly 2.
- **Actual data updates (datasets, `data_updated_at`):** 438 within 7 days, 439
  within 14, 450 within 30, 552 within 365. The frequent updaters are a stable
  set of ~440.
- **Columns per dataset:** median 17, mean 20.8, none empty.

**Inventory (M1c, `python -m src.inventory <raw snapshot>`, 2026-10-02):**
written to gitignored `data/processed/inventory/<date>.csv` + `_summary.json`.
- **Roles:** 1421 candidate (real) datasets; 606 derived (map 279, chart 179,
  filter 108 incl. 7 with a missing parent, story 39 incl. 22 missing, calendar 1);
  61 non-tabular (standalone story 22, href 21, file 18).
- **Series:** 116 series cover 624 datasets (Speed Check Sign, one dataset per
  sign: 309). Real datasets with each series counted once: **913**.
  Names are matched with each word's trailing plural "s" dropped (2026-11-28): the
  census tables switch between "Dwelling Unit" (2009, 2016) and "Dwelling Units"
  (2012, 2014), and Edmonton Service Centre(s) varies the same way. Before the fold
  it was 119 series, 620 datasets, 920 units; the fold merged 14 units into 7. A
  merged series keeps the smallest of its members' own stems as its key, so every
  series without a plural mismatch kept its key. Figures elsewhere in this file
  that say "920 units" were measured before the fold.
- **Licence class** (candidates): city 1235, third-party 132, unknown 54 (no
  attribution and no Internal/External field). Signals on third-party ones:
  non-City attribution 116, External/Combined/Crowdsourced 115, category
  "Externally Sourced Datasets" 50, description phrase 37, licence field 3.
  A bare "licence" or "Terms of Use" in a description is not a signal; both
  usually mean business licences or the City's own terms.
- 7 datasets with no parent are marked "View" by the publisher.

**Quirks (full listing):**
- **Column field names are mostly unique:** 8715 of 10576 distinct field names on
  real datasets occur once. The shared ones are location columns (`geometry_point`,
  `location`, `the_geom`, `latitude`/`longitude`), the Speed Check Sign schema (~311
  datasets) and the Insight Community profiling questions (`q*_study_profiling_
  questionnaire_2014`, ~210 survey datasets).
- **`:@computed_region_<xxxx>_<xxxx>` columns** (977 on 174 real datasets) are added
  by Socrata to point datasets: the polygon of a boundary dataset (wards,
  neighbourhoods, school wards) each point falls in. The suffix is the boundary
  dataset's id. Not publisher content; `src/similarity.py` ignores them.
- **Custom-field values are inconsistent:** trailing spaces ("Internal " 198 vs
  "Internal" 175), synonyms ("Internally Sourced Data " vs "Internal", "Annual" vs
  "Annually"), case ("When Necessary"/"When necessary"), and a stray key
  `Quality-Indicators_Verified-for-Accuracy?`. Normalise in M1c; never compare
  raw strings.
- **`domain_tags` comes back in a different order from week to week** with the same
  tags in it (Edmonton 2026-12-11 → 2026-12-18: 645 of 913 search texts changed, 9
  with tags sorted). Always read tags through `sorted_tags` (`src/similarity.py`)
  when order can matter. open.alberta.ca returns its tags sorted (2026-11-17).
- **The reduced public copy drops** custom keys outside its allow-list
  (`src/reduce_snapshot.py`); its manifest counts each one. Date Made Public /
  Date Updated / Date Created are factual and could be added to the allow-list.

**Where each field lives** (corrects spec pitfall 3). Discovery, `resource.*`
unless noted:

| Need | Discovery API | `/api/views/{id}.json` |
|---|---|---|
| name, description, attribution | `name`, `description`, `attribution` | `name`, `description` |
| category / tags | `classification.domain_category`, `.domain_tags` (`categories`/`tags` empty) | `category`, `tags` |
| columns | `columns_field_name` / `_name` / `_datatype` / `_description` / `_format` | `columns[]` |
| data / metadata updated | `data_updated_at`, `metadata_updated_at` (ISO) | `rowsUpdatedAt`, `viewLastModified` (epoch s) |
| created / published | `createdAt`, `publication_date` | `createdAt`, `publicationDate` |
| parent of a derived view | `parent_fxf` (list; 37 of 100 non-empty on p0) | `modifyingViewUid` (`parentUid` was null) |
| licence | `metadata.license` | `license.name`, `licenseId` |
| custom fields | `classification.domain_metadata` (flat `Section_Key` pairs) | `metadata.custom_fields` (nested) |
| usage | `page_views.*`, `download_count` | `viewCount`, `downloadCount` |
| **row count** | **absent** | **no field**; `cachedContents.count` on a column (e.g. `row_id` = 247010) |
| column summaries | absent | `columns[].cachedContents`: `non_null`, `null`, `count`, `cardinality`, `smallest`, `largest`, `top` |

**Quirks:**
- **Custom fields hold more than update frequency.** "Time Frame" has
  `Update Frequency` (claimed), `Period of Coverage` (free text, e.g. "January 1,
  2009 to present") and `Automated or Manual`. "General Information" has
  `Primary Dataset or View`, `Purpose` and `Internal or External`. "Quality
  Indicators" has `Duplicates Removed` and `Verified for Accuracy`. "Spatial" has
  `Datum` and `Coordinate System`. Coverage varies a lot between assets.
- **Top values are capped at 20** (the largest `top` list seen was 20, on a
  column with cardinality 247010). Spec pitfall 4 holds.
- **Not every column has a summary**: 24 of 34 columns on `24uj-dj8v`, 1 of 2 on
  `8jwm-dd74`.
- **Discovery and views column lists differ.** Discovery listed 38 columns for
  `24uj-dj8v` and views listed 34. The extra four are `location_address/_city/
  _state/_zip`, the sub-fields of a location column.
- **Maps have no columns** (`ex39-rsw7`: 0 in both endpoints). Their schema has
  to come from the parent (`parent_fxf` / `modifyingViewUid`).
- **External data is in the catalogue.** The `ex39-rsw7` map is "COVID-19 in
  Alberta" (custom field `Internal or External: External`), and there is a
  category "Externally Sourced Datasets".
- **The owner field is a placeholder:** `owner.display_name` = "Beta Test Site"
  on `24uj-dj8v`. Don't use it to identify a publisher.
- **Programme boilerplate (`src/programmes.py`, 2026-10-02 snapshot, 920 units).**
  At the unit level (series counted once), Speed Check Sign's 264 datasets are 4
  units, the census Purpose text covers 89 units and the monthly-survey Purpose text
  84. Copied Purpose text has **near-duplicate variants**: four census texts
  ("Census information is used by every municipal department…") differ slightly and
  cover 3 units each, so exact matching misses them; two "To better describe
  (visually) the areas…" texts are separate families sharing 4 units. 83 of the 84
  monthly-survey units are also "- Edmonton Insight Community" units. A series's
  members can carry different Purpose texts (20 units).
  **Insight Community title variants:** three surveys end "- Insight Community"
  (f7ax-babe, pwej-zwwc) or "- Edmonton Insight Survey" (gdrb-rdf9), not
  "- Edmonton Insight Community". All three describe themselves as one topic of an
  Insight Community Mixed Topic survey, link to edmontoninsightcommunity.ca and carry
  the panel's 15–16 profiling-questionnaire columns, so `SUFFIX_ALIASES` in
  `src/programmes.py` maps both endings to the family (2026-11-20; 407 → 410 units).
  Not merged: the 7 "Measuring Progress Questionnaire - …" units, which share a title
  start that detection doesn't look at; whether they are Insight surveys is unchecked.

**Licence (per asset):** on Discovery page 0, `metadata.license` was
**"See Terms of Use"** for 88 assets, **"Canada Open Government Licence"** for 5,
and missing for 7. The views API gives `licenseId` `SEE_TERMS_OF_USE` or null.
No asset on page 0 named the "Open Government Licence – City of Edmonton" that
the spec assumes. "See Terms of Use" points to the portal story
`data.edmonton.ca/stories/s/City-of-Edmonton-Open-Data-Terms-of-Use/msh8-if28/`.
Per the 2026-10-01 research report (`docs/SPEC_landscape.md` Review log), that
page holds the Open Government Licence – City of Edmonton. Neither has been
read live yet.
- **Third-party licences show up only in descriptions** (e.g. "licensed under
  the Open Government Licence – Alberta"). The licence field can't tell City
  assets from third-party ones. Other signals: category "Externally Sourced
  Datasets", custom field `Internal or External`, `attribution`.
- **`provenance`** (Discovery `resource.provenance`, views `provenance`):
  `official` vs community (user-created) views. All 2088 harvested assets are
  `official`, and a `provenance=community` query returned **0** (2026-10-02).
  Community views, if any exist, aren't listed by Discovery.
- **Personal information in column summaries:** `cachedContents.top` and
  `smallest`/`largest` can hold individuals' names and addresses (e.g. Business
  Licences rental-licence holders). Never publish them unfiltered (spec, Data
  sources).
- **Usage counts (`page_views.*`, `download_count`) are lifetime totals**, so history
  starts at our first snapshot: weekly per-asset activity exists only from 2026-10-02
  (10 weekly snapshots to 2026-12-04). Over those 9 weeks (2,088 assets in both):
  views +663,912, downloads +84,496.
  **Page views look inflated by automated traffic** (inference, not proved): **every**
  asset gained views (median 63), including obscure filters such as the 2012/2013/2014
  "Animals Admitted" views (8,500–11,000 views each, 0–1 downloads); catalogue-wide
  weekly views rose from ~37k (to 11-06) to 74k (11-13) and 132–138k a week from 11-20,
  with Pet Licenses by Neighbourhood (`5squ-mg4w`) newly on top. Whether our own
  Discovery-API harvest counts as page views is unchecked.
  **Downloads are a better use signal than views, but carry automated traffic too**
  (corrected 2026-12-24). The 540 assets that gained none to 12-04 are all maps, charts,
  stories, filters and links; **every** dataset gained some. From 2026-10-02 to 12-18
  (1,419 datasets, +100,023 downloads) the median gain is 22 and the 90th percentile 58.
  Traffic Disruptions (`k4tx-5k8p`) alone took 42,001 (42%), a steady ~3–4k a week, about
  23 an hour, which looks like a script polling it. In some weeks almost no dataset
  gained zero (11-20: 11, 11-27: 0; other weeks 90–692), which looks like bulk
  downloaders (both inferences, not proved). So rank by download gain or use a log
  scale, and read small differences as noise.
  **Site Analytics: Public Asset Access (`5m95-3zyf`) is the same counter, broken down**
  (checked 2026-12-11 by SoQL aggregates; 1,693,164 rows, rolling last 6 months, so
  2026-06-06 to 2026-12-07 when read; columns `timestamp` (hourly), `value`, `asset_uid`,
  `user_segment` anonymous / site_member / community_user, `access_type`, `derived_view`).
  Over 2026-10-02 to 12-04 its `download` total is 84,372 against our download delta of
  84,496 (per-asset Spearman 1.00), and primer + grid + visualization + story views track
  `page_views_total` week by week. It is not an independent signal, but it splits the
  views: the jump is **anonymous primer page views** only, ~3–4k a day until 11-09, then
  8k on 11-10 and 12–21k a day from 11-11. Grid, visualization, story views and
  downloads stay flat. Signed-in users are a few hundred views in 6 months.
  It also has **API reads**, which the catalogue doesn't count: 8.37 million over the
  9 weeks (12× all views), 61% on 10 assets, 1.53 million in the week to 12-04.
  Use: downloads, or views without anonymous primer page views, per asset. History
  older than 6 months is gone unless we keep copies (TODO T-32).

### Row counts and request limits on data.edmonton.ca (SODA API, read 2026-12-29)

- **A row count is one request:** `https://data.edmonton.ca/resource/<id>.json?$select=count(*)`, no app token needed. Tried on 12 datasets: 11 answered within 6 s,
  including 3,395,420 rows (`mv2c-zidh`). `ctwr-tvrd` gave nothing in 30 s, then 96,062 in 8.5 s on a second try, so one timeout doesn't mean a dataset can't be counted.
- **Request limits, from Socrata's own pages:** without an app token, requests share a pool per IP address, with "a much lower throttling limit", and too many
  "may be subject to throttling". With a token each application has its own pool and isn't throttled unless "abusive or malicious". Being throttled is status 429.
  No number is given for either. They ask users to be "deliberate" because the platform is shared.
  Sources: https://dev.socrata.com/docs/app-tokens.html and https://dev.socrata.com/docs/response-codes.html. The limits can change, so read them again before a larger pull.
- **Our counts are in `data/row_counts.csv`**, written by `src/row_counts.py`: `id`, `rows`, `counted_on` (UTC date the run started), `data_updated_at` (the snapshot's value
  when it was asked; a dataset is asked again only when that moves). A dataset with no answer has no row, never a 0.
- **First full run, 2026-12-29 22:52 to 2026-12-30 01:43 UTC:** 1,425 of 1,429 answered, no "slow down". It took 2 h 51 min, because the speed-sign tables have about
  3 million rows each. Without a count: `2xsv-ny7e`, `9amg-7r7p` and `h2v4-zkmj` gave nothing in 60 s, twice; `hygp-5fnr` is broken (data-issues [#25](https://github.com/PeterFriedrich/data-issues/issues/25)).
  11 datasets really have 0 rows: asked again for one row, the portal returned none.

### data.calgary.ca catalogue metadata (Socrata)
- **Publisher / URL:** City of Calgary, https://data.calgary.ca. Same Discovery
  API as Edmonton, `domains=data.calgary.ca`.
- **Retrieved:** first full listing **2026-11-17 00:41–00:42 UTC**, by
  `python -m src.harvest --source calgary`: 10 pages, 935 unique ids =
  `resultSetSize`, no duplicates, no app token. Raw only: private repo,
  `calgary/2026-11-17/` (0.53 MB gzipped). In the weekly cron since T-30
  (first run due 2026-12-25); no public reduced copy yet.
- **Types:** dataset 412, map 280, chart 146, filter 55, story 23, file 17,
  href 2. All `official`. 504 assets have a parent.
- **Through Edmonton's inventory and units code, unchanged:** 412 candidates,
  504 derived, 19 non-tabular; 333 units, 22 of them series (largest: Census By
  Ward, 21 members). Every unit has text and columns.
- ⚠️ **`licence_class` and the custom-field columns are wrong for Calgary.**
  `src/inventory.py` knows Edmonton's attribution names and metadata keys, so it
  calls 827 of 935 assets `third_party` and leaves update frequency empty
  (Calgary's key is `Time/Date_Update-Frequency`). Roles and series don't depend
  on either. Don't publish or count on those columns for Calgary.
- **Licence (`metadata.license`):** "See Terms of Use" 869, none 60, "Canada Open
  Government Licence" 6. Calgary's terms are not yet read; nothing from this
  source is published.
- **Categories:** Transportation/Transit 151, Environment 143, Government 136,
  Demographics 112, … They don't match Edmonton's.

### open.alberta.ca catalogue metadata (CKAN)
- **Publisher / URL:** Government of Alberta, https://open.alberta.ca. CKAN
  `api/3/action/package_search`, no key, `fq=type:opendata`, `sort=id asc`,
  `rows=1000` (CKAN's cap), paged with `start`.
- **Retrieved:** first full listing **2026-11-17 17:39–17:40 UTC**, by
  `python -m src.harvest_ckan`: 4 pages, 3,021 unique ids = `count`, no
  duplicates, ids ascending. Raw only: private repo, `alberta/2026-11-17/`
  (3.4 MB gzipped, ~26 MB raw). In the weekly cron since T-30 (first run due
  2026-12-25); no public reduced copy.
- ⚠️ **The API can be down:** on 2026-12-23 every `package_search` call and
  `/opendata` returned HTTP 500 from this server. The cron then keeps the other
  sources and fails at the end, so an issue is filed. To fill the gap the same day:
  `python -m src.harvest_ckan` (Calgary: `python -m src.harvest --source calgary`), commit and push in the private repo, then warm
  the search cache (`CLAUDE.md`, Session Management).
- **Scope:** `opendata` records only. The other 34,614 records are
  `publications`, almost all PDF, and out of scope (`docs/SCOPE.md`).
- **Contents:** all 3,021 `active`, none `private`. Every package has an
  organisation and a description (`notes`); 10 have no tags, 2 no resources.
  No column schemas: a package's resources are files (XML, HTML, XLSX, CSV, …)
  with format, size and URL only. 306 packages have a resource with
  `datastore_active`, but the row API doesn't work: `datastore_search` on two
  of them returned HTTP 500 (2026-11-17). So `src.search --peek` skips this source.
- **Search records** (`src/records.py`): one per package, `url` =
  `https://open.alberta.ca/opendata/<name>` (checked 200), `category` = the
  `topic` list joined (empty for 1,460), `updated` = `metadata_modified`.
- **Publishers:** Alberta Energy Regulator 1,339 (hidden from search by
  default), Environment and Parks 405, Health 385, Treasury Board and Finance
  313, Agriculture and Forestry 167, …
- **Licence (`license_id`):** OGLA 3,019, OGNL 2. Not yet checked against the
  licence pages; nothing from this source is published.

## Derived data committed to the repo

### `data/layout/<date>/` (map coordinates, `src/layout.py`)
- `coords.csv`: `unit, x, y, epoch, is_new`; one row per similarity unit. `summary.json`: mode (`anchor` / `warm` / `new_topic`), `signal` (`embed`; absent before the 2026-12-25 switch, when it was the mean of TF-IDF text and column names), move and cumulative drift as % of map extent, new and removed unit ids.
- **Committed on purpose**, unlike `data/processed/`: next week's layout starts from it, so losing it reshuffles the map. It holds unit ids and numbers only, never description text.
- `<date>` is the similarity snapshot's date. Units come from `data/processed/similarity/<date>/units.csv`, and coordinates are in arbitrary t-SNE units (only nearness means anything).
- **The map moves a little even when nothing changed:** a warm run on identical input moved 0.74% median, 1.75% p95 (2026-12-11, measured 2026-12-23), because 250 iterations do not settle it. Read a weekly move under about 1% as no change.
- 2026-10-02 is the first anchor (epoch 1, seed 0, 920 units). It predates the 2026-11-28 plural fold (913 units): the next run sees the 7 merged series as new units and the 14 they replace as removed.

### `data/regions/` (map regions, `src/regions.py`)
- `<date>/regions.csv`: `unit, region`; every unit with layout coordinates, one region each (ids `r1`, `r2`, …). `<date>/candidates.csv`: per region its size, top title words, example titles, `closest_prev` (last run's region with the most overlap), `overlap` (Jaccard) and `needs_review`.
- `labels.csv`: `region, name`, the owner's names, the only names the map shows. Between map re-anchors every unit keeps its region, so ids and names hold; a region flagged `needs_review` (overlap with last week under 0.5) keeps its name but needs a look. On a re-anchor the map is clustered afresh: an id carries at overlap ≥ 0.5, and any other region gets a fresh id and no name until the owner gives one.
- **Committed on purpose**, like the layout: next week's ids come from the last run. Holds unit ids, region ids and title words only.
- Built after the layout: `python -m src.regions <date>` (`--prev` defaults to the newest earlier run; k=16 applies only when clustering). The weekly cron runs inventory, similarity, embeddings, layout and regions, and commits `data/layout/<date>/` and `data/regions/<date>/` with the snapshot.

### `data/spotcheck/<date>_labels.csv` (owner's spot-check labels)
- `pair_id, verdict, at, updated_at, version`; one row per labelled pair in `<date>_pairs.csv`, sorted by `pair_id`. `verdict` is `yes` / `no` / `unsure`.
- **A snapshot of the labelling page's `labels` collection** (artifact `Ts8cWLqtyQCGJMkkm4SYaA`), which is the live copy. Python can't reach it: a session reads the collection with ArtifactData and rewrites this file after each labelling sitting. It also serves as the backup.
- `at` is the page's clock when the verdict was set; `updated_at` and `version` are the database's. `version` > 1 means the verdict was changed after it was first set. `at` separates labels made before and after the 2026-10-16 rule, the 2026-11-03 programme tag and the 2026-11-20 blind page. Four relabels a session wrote at the owner's request (p001, p005, p008, p198) carry the round `at` `2026-10-16T04:30:00.000Z`.
- 2026-11-20 snapshot (second, after that day's sitting): all 210 pairs labelled (142 yes, 44 no, 24 unsure); `at` dates 47 on 2026-10-02, 15 on 2026-10-16, 148 on 2026-11-20. Since the first snapshot that day, p147 and p148 changed unsure → no and p149 was set to yes again.

### `data/spotcheck/2026-10-02_probe_cards.json` (owner's expected neighbours)
- unit key -> `topic` and `related`, each a list of unit keys, best first. A copy of the probe page's `expected` collection, read 2026-12-25. The page stores series cards under a dataset id; here they are unit keys.

### `data/spotcheck/2026-12-25_map_pairs.csv` and `_map_candidate.csv` (map hand-check)
- `_map_pairs.csv`: 55 blind pairs, shuffled, no sign of which map each came from. Ids run `m001` to `m055`. Pairs already in the 2026-10-02 spot-check are left out: they keep their verdict.
- `_map_candidate.csv`: `unit, x, y` for the embeddings map being tested (2026-12-18 snapshot). Not a weekly layout, so it stays out of `data/layout/`.
- Rule and method: `docs/DECISIONS.md` 2026-12-25, `docs/FINDINGS_map_method_2026-12-25.md`.

### data/topics.csv (our topic names on the map)
- Columns `scope,name,pattern`: `scope` is `Surveys`, `Census`, or blank for everything else; `pattern` is a
  regular expression matched against the lower-cased title. 47 rows copied from the site preview on
  2026-12-29, then edited with the owner the same day (48 rows).
- Our wording, not the City's (T-46). Which names are drawn is worked out per map by `map_names` in
  `src/site_build.py`; `summary.json` in the built site lists the ones that aren't, with why.

### data/outside/datasets.json (datasets about Edmonton from other publishers)
- Kept by hand. One entry per dataset, or per run of datasets (`n_datasets`): `id` (ours), `title`, `publisher`,
  `description`, `columns`, `url`, `terms`, `updated` (the publisher's date), `checked` (when someone last read the
  page), and an optional `note` that search doesn't show. Descriptions are written here, not copied.
- Which entries belong: `docs/PLAN_outside_datasets.md`. All 14 were read live on 2026-12-31.
- `.venv/bin/python -m src.outside --check` tests the links and lists entries not checked for a year. After an edit,
  deploy the search service and run the warm command (`CLAUDE.md`, "The search MCP server is deployed").

### data/families/counterparts.csv (owner-approved list)
- Pairs of units on the same subject from different sources (`docs/DECISIONS.md`, 2026-12-24).
  Columns `unit_a,source_a,unit_b,source_b,look_for`: units are unit keys, not dataset ids;
  source is the catalogue's `attribution`; `look_for` names the question to find in the
  `characteristics` column of `9325-erna` (the 2021 federal long form, many questions in one
  table), without its leading "Total - " and its ending. Blank for every other table.
- 17 rows on 2026-12-24, covering 11 City census subjects, approved by the owner through
  `open-data-scape-labels`. Checked the same day: every unit is in the 2026-12-18 layout, both
  sources match `attribution` on every member dataset (2026-12-18 snapshot), and each
  `look_for` is in the live table.
- Matched by title, column names and answer categories. **No numbers were compared**, so a
  pair says "compare these", not "these agree".
- Left out: `ccp5-inyd` (2019 Age Range and Gender Report, Ward; blank `attribution`); the
  City's language tables (dwellings by language, where the federal table counts people);
  `cdsz-i2q3` (2016 Employment Type: occupation and employment income).
