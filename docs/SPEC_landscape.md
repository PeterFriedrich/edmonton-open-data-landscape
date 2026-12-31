# SPEC — Alberta Open Data Landscape (formerly Edmonton)

Starter spec, 2026-09-30. Candidates to test, not commitments — nothing here is
locked until it has a row in `docs/DECISIONS.md`.

## Purpose

Map the structure of Alberta's open data catalogues as a whole, so datasets can
be explored by how they relate to each other rather than one at a time.

**Scope widened 2026-11-16 (owner; `docs/DECISIONS.md`):** from Edmonton's
catalogue alone to several Alberta catalogues: data.edmonton.ca, data.calgary.ca
(Socrata, 413 datasets on 2026-11-16) and open.alberta.ca (CKAN, `opendata` type,
3,021 records), with StatCan's table list (WDS, 8,283 tables) as a later source.
The repo is to be renamed `alberta-open-data-landscape` as a separate, coordinated
step (Scope and naming). **Edmonton stays the deepest case:** the spot-check, the
programme work and the M4 site are Edmonton-first, and nothing in flight is
dropped. The other catalogues come in first as **search sources** (Outputs) and
as the reference for core question 3; full landscape treatment for them is not
committed.

- **In scope:** similarity between datasets, metrics across the catalogue, and
  the meta-structure (clusters, gaps, links).
- **Non-goal:** plotting or comparing the datasets' own data as you browse, as
  the City's tools do (311 Explorer, the portal's built-in previews). The front
  end centres on the landscape map; a dataset's panel can show anything *about*
  the dataset (relationships, metadata, catalogue-entry fields such as source,
  coverage, key fields, limitations and uses), and the City's own page embedded
  or linked (owner, 2026-12-12, T-27). The agent-facing backend is the MCP search.
- **Audience (owner, 2026-10-14):** primarily technical people looking for a
  dataset to start a project. Secondarily, management-level people who want to
  see what's available, or to vibe-code something with an AI assistant. Not
  aimed at the general public.

## Core questions

1. Which datasets are most alike, and by what measure (topic, schema, geography,
   time coverage)?
2. What clusters emerge, and how do they compare with the portal's own categories?
3. Where is the catalogue dense or sparse, and what looks missing?
   *Needs an external reference — see pitfall 7.* Calgary's catalogue and the
   province's are now in scope as that reference (2026-11-16).
4. How are size, update frequency, age and column counts distributed?
5. Which datasets share fields or keys, and so could be joined?
6. How does the catalogue change over time (additions, removals, updates)?

## Data sources

### Other catalogues (added 2026-11-16)

Harvested per source; each source keeps its own raw snapshots, in the same
private repo: Edmonton's at the root (moving into `edmonton/` with the rename),
every other source in its own subfolder (`calgary/<date>/`, `alberta/<date>/`).
Measured from this server on 2026-11-16; Calgary and open.alberta.ca first
harvested 2026-11-17 (`data/DATA.md`), StatCan not yet:

| Source | Platform | Size | Notes |
|---|---|---|---|
| data.calgary.ca | Socrata (same Discovery API as Edmonton) | 935 assets, 412 datasets | `python -m src.harvest --source calgary`. Its categories won't match Edmonton's (pitfall 7). |
| open.alberta.ca | CKAN (`/api/3/action/package_search`, no key) | 37,654 records: 3,021 `opendata`, 34,614 `publications` (almost all PDF) | `opendata` only at first. Alberta Energy Regulator holds 1,339 of the 3,021, so it is hidden from search by default. CKAN holds no column schemas: text only, and checking contents means downloading a file. `python -m src.harvest_ckan`. Licence: mostly OGL–Alberta (per `alberta-regional-viz`), not yet checked per record. |
| StatCan WDS | REST (`getAllCubesList`) | 8,283 tables | Later. Dimensions stand in for columns. Census Profile is outside WDS. |

Licence, privacy and snapshot-storage rules below apply to every source: raw
snapshots stay private and the public repo gets reduced fields only. Each
source's licence and attribution string is confirmed before anything from it
is published.

### data.edmonton.ca

data.edmonton.ca (Socrata): SODA API plus catalogue metadata.

- **Pull:** name, description, category, tags, column names and types, row
  counts, update frequency, created/updated dates, licence **per asset** (some
  may not fall under the City licence — matters for publishing).
- **Snapshots:** store each harvest with its date. The catalogue API keeps no
  history, so an unsnapshotted week is lost for good — snapshots start right
  after the first harvest (manual weekly pulls until cron exists), not after
  the analysis milestones. Each snapshot records the publisher's own
  data-updated and metadata-updated timestamps plus a cheap fingerprint (row
  count + column summary), so a real change can be told from an automated
  refresh that only bumps the timestamp. After the first pull, estimate
  snapshot size and set a retention rule.
  *Owner, 2026-10-02:* snapshots start **metadata only** (Discovery listing,
  ~21 requests). Until the per-asset statistics pull is decided (`TODO.md`),
  the fingerprint is timestamps + a hash of the column list + the
  `Automated or Manual` field, with no row count.
  *Owner, 2026-12-29:* row counts may be collected with `count(*)`, one request
  per dataset (`src/row_counts.py`, `docs/PLAN_dataset_facts.md`). Still no rows.
- **Snapshot storage (owner, 2026-10-01):** full raw snapshots go to a
  **private** GitHub repo. This repo is public, so it gets only *reduced*
  snapshots (ids, titles, categories, tags, column names/types, counts, dates,
  licence class; no `cachedContents.top`/`smallest`/`largest`, and no dataset
  or column descriptions) and derived outputs. Reasons: column summaries can
  hold personal names and addresses (e.g. Business Licences), which the
  licence does not cover; and whether the licence covers the catalogue's own
  prose is unclear (owner, 2026-10-02: keep anything uncertain private).
- **Privacy:** never publish per-column top values or min/max unless the column
  is on an allow-list of clearly non-personal columns (ward, category codes).
- **Backfill:** checked 2026-10-02: the Wayback Machine has no captures of
  `data.edmonton.ca/data.json`, so change history starts with the first
  snapshot (2026-10-02).
- **Attribution (confirmed 2026-12-12, T-11):** the licence field says "See Terms
  of Use" on most assets (1,873 of 2,088 on 2026-12-06), and the portal's Terms of
  Use link goes to the Open Government Licence – City of Edmonton, **version 1.0,
  July 2022** (based on OGL–Canada 2.0; it replaces the January 2016 Terms). Its
  required statement, used on every page: "Contains information licensed under
  the Open Government Licence – City of Edmonton.", with a link to the licence
  where possible. It grants no right to Personal Information, third-party rights,
  or the City's names, crests and logos, and forbids suggesting official status or
  endorsement. Third-party assets (e.g. OGL–Alberta, OGL–Canada, Environment
  Canada) carry their own terms, often only in the description, so classify each
  asset's licence before publishing. Whether catalogue metadata itself is licensed
  "Information" is still unconfirmed, so descriptions stay private; asking the
  City is optional (`TODO.md` T-12).
- **Status:** unofficial; built on City of Edmonton open data, not affiliated
  with the City.

## Harvest pitfalls (from spec review — confirm in milestone 1)

Based on general Socrata knowledge. Pitfalls 1, 3 and 4 were partly checked by
the 2026-10-01 probe (`data/DATA.md` has the field table); the rest are unchecked.

1. **Catalogue ≠ datasets.** Filtered views, maps, charts, stories and external
   links sit alongside the datasets they come from. Derived views share their
   parent's columns and description, so they would dominate nearest-neighbour
   results. Filter by asset type and link each view to its parent before any
   similarity work. *Probe:* the Discovery API's `parent_fxf` gives the parent
   (37 of the first 100 assets have one). Maps carry no columns of their own.
   **Community views** (user-created, `provenance` ≠ `official`) carry
   user-edited titles and descriptions that the City hasn't reviewed. Keep
   them apart from official assets.
2. **Yearly series** ("Property Assessment 2019 / 2020 / …") form trivial tight
   clusters. Collapse to one entry per series, or flag them.
3. **Field locations.** *Probe confirmed:* the Discovery API
   (`api.us.socrata.com/api/catalog/v1`) carries name, description, category,
   tags, columns, data/metadata-updated dates, licence, parent link and custom
   fields, but not row counts. `/api/views/{id}.json` has no row-count field
   either; a column summary's `count` stands in for one (SODA `count(*)` to
   check). "Update frequency" is a publisher-entered custom field: treat it as
   *claimed*. The same custom fields also give `Period of Coverage` (free text)
   and `Automated or Manual`. Measure *actual* frequency from the publisher timestamps recorded
   in each snapshot (weekly diffs alone can't resolve sub-weekly updates),
   checked against the fingerprint.
4. **Column summaries as a middle ground — for coverage, not keys.** The views
   API often exposes per-column summaries (null counts, min/max, top values).
   Min/max gives time coverage without rows. Top values are capped to a short
   list (*probe: capped at 20*, and not every column has a summary), so they
   can't show overlap on high-cardinality keys (IDs, addresses,
   permit numbers). Join-key overlap needs **targeted row access on candidate
   key columns only**: SODA `select distinct` / `count(distinct)` — cheap for
   low-cardinality keys like neighbourhood (~400) or ward (12).
5. **Generic column names** (`id`, `latitude`, `longitude`, `location`, `year`)
   swamp schema similarity. Weight rare columns up (IDF-style). A shared name is
   not a shared key, and a real key often appears under different names
   (`neighbourhood` vs `neighbourhood_name`). Normalise names, then decide on
   value overlap (pitfall 4) — this guards both false joins and missed ones.
   Embedding column descriptions is the fallback.
6. **Geographic coverage** is rarely in the metadata and almost everything is
   city-wide. Infer the spatial unit from columns (point, polygon, neighbourhood,
   ward) instead — that is what decides joinability anyway.
7. **"What's missing" needs a reference**: another city's catalogue (Calgary also
   runs Socrata) or a standard list of expected municipal datasets. So the
   city-comparison work is a dependency of core question 3, not a side project.
8. **Small n.** Likely hundreds to low thousands of real datasets once views are
   removed. A small local embedding model runs fine on the ARM CPU; cluster
   quality metrics will be noisy, so agreement with portal categories (ARI/NMI)
   is the more honest measure than silhouette. The categories are a coarse,
   noisy **reference, not ground truth** (some assets may be uncategorised):
   report bootstrap intervals, and treat the disagreements as the finding.

## Approach

Metadata first; row-level access only where a question can't be answered
without it (join-key overlap, pitfall 4). Build several similarity signals,
then combine and compare them.

**"Real dataset"** (M1c, `src/inventory.py`) = Discovery type `dataset` with no
`parent_fxf`. Everything else gets a role (`derived` with a link to its parent,
or `non_tabular`) and an exclusion reason. All Discovery assets are `official`;
community assets aren't listed at all. **Series:** datasets in the same
category whose names match once every number is replaced and each word's
trailing plural "s" is dropped ("Speed Check Sign - DFS041", "2016 Census -
Dwelling Unit …" and "2014 Census - Dwelling Units …") share a `series_key`.
Members are kept, and counts are reported both ways. 2026-10-02: 1421 real
datasets, **913** with each of the 116 series counted once (920 and 119 before
the plural fold, 2026-11-28).

1. Text similarity: embed titles, descriptions and tags.
2. Schema similarity: IDF-weighted overlap in column names and types. Location-only
   columns (geometry types, bare coordinates, `:@computed_region_*`) are left out: with
   them in, every mapped dataset looked alike (M3a, 2026-10-02).
   Clusters (M3b) are compared with portal categories twice: all categorised units, and
   without categories holding more than 10% of units (Surveys, Census), which form
   clusters of their own and inflate ARI from ~0.25 to ~0.88. ARI carries a 95%
   interval from 80% subsets without replacement; AMI and NMI are point values only.
3. Operational metrics: size, claimed vs. measured update frequency, age,
   column counts.
4. Coverage: time extent from date-column min/max; spatial unit from columns.
5. Structure: cluster on the signals, build a graph (datasets as nodes,
   similarity or shared fields as edges), compare with portal categories.

## Outputs

- **Landscape view:** 2D map of all datasets, coloured by cluster.
- **Graph view:** datasets linked by similarity or shared fields.
- **Metrics view:** distributions of size, freshness, age, schema width.
- **Neighbours:** closest relatives of any dataset — a lookup into the
  landscape, not a replacement for the City's tools. Success check: a
  hand-labelled sample of ~20 datasets with their expected neighbours,
  scored before any neighbour output is shown. **Scored 2026-11-20** (210 pairs, 17 units
  outside programmes, unsure = miss): embeddings 91.8%, TF-IDF 85.9%, schema
  63.0%. Embeddings stay the text signal; schema similarity's neighbour list
  is not shown (gate: 70%). Join partners are separate and still rest on value
  overlap. Provisional on the expected-neighbour probe and the programme
  units' redraw (`docs/DECISIONS.md`).
- **Cross-portal matches (owner, 2026-11-26):** each source's landscape (neighbours,
  map, clusters) is computed on that source alone, so adding a source never changes
  Edmonton's lists or invalidates its labels. Matches in the other portals are a
  separate list per dataset ("nearest in Calgary", "nearest in open.alberta.ca"),
  from embeddings only: an embedding depends on its own text alone, while TF-IDF and
  schema weights are fitted on the pool. Never mixed into a dataset's own neighbours.
  Why: in one joint pool (search text, 2026-11-17/20 snapshots) 91% of Edmonton's
  top-5 neighbours are Edmonton datasets against 31% by chance, and the province's
  97%; with place names stripped, Edmonton's cross-portal share rises only from 8.9%
  to 14.3%, so a joint map would mostly be three islands. 8 of 9 same-title pairs
  across portals (Fire Stations, Development Permits, …) already find each other.
  Proposed, not locked: strip place names from the text for this layer only.
- **Change log:** added / removed / updated between snapshots.
- **Search (agent-facing, 2026-11-16):** free-text search across all sources,
  ranked by embedding plus TF-IDF similarity, for Claude sessions in other
  projects to shortlist datasets before pulling data. One record format for every
  source (`source, id, title, publisher, description, tags, columns, formats,
  updated, url`), one adapter per platform (Socrata, CKAN, later WDS), one index
  per source per snapshot. A command line first (`src/search.py`; Edmonton, Calgary and
  open.alberta.ca since 2026-11-17), then a small MCP server over the same function so the model stays
  loaded; registering it for all sessions is the `server` session's call.
  *Layout (owner, 2026-11-17):*
  - The record also carries `category` and `n_members` (series size), which
    the Edmonton output already prints.
  - Each source is ranked on its own and prints its own top `k`; there is no
    merged list. A merged list lets the larger provincial catalogue crowd out
    Edmonton hits, and its TF-IDF half would have to be fitted across sources,
    which changes Edmonton's rankings. One exception since 2026-12-31: the few
    datasets in `data/outside/datasets.json`, which other publishers hold about
    the city, are ranked among Edmonton's and marked `source: outside`
    (`docs/PLAN_outside_datasets.md`).
  - `--source` defaults to every harvested source. Hidden publishers (Alberta
    Energy Regulator) are left out by default, with the number hidden printed.
  - Modules stay flat in `src/`: `harvest.py` (Socrata, `--source`),
    `harvest_ckan.py`, `records.py` (source registry and one adapter per
    platform), `search.py` (`--source`, `--json`). Search vectors are cached
    per source per snapshot, keyed by a hash of the text so a new snapshot
    embeds only what changed.
  - In M6 the new sources get raw private snapshots only: no reduced public
    copy, since nothing from them is published yet. The weekly cron harvests
    them too since T-30 (2026-12-23), because change history can't be recovered
    later.
  *MCP server (owner, 2026-11-19):* `src/mcp_server.py`, stdio transport, one
  tool `search_datasets` that returns the same object as `--json`. The model and
  indexes load on the first call and stay loaded; each call picks up a newer
  snapshot. Its default `k` is 5, not 12: at 12 a query is about 10k tokens,
  Claude Code's warning level for tool output. From the owner's laptop the
  registered command is this one run over ssh, so no port is opened.
  *Shared HTTP mode (owner via `server`, 2026-11-20):* `--transport http` serves
  the same tool at `http://127.0.0.1:8765/mcp` (`--port` to change; the host is
  fixed to loopback), stateless, so one long-running process (a `server`-owned
  systemd unit) serves every session on this box instead of one process each.
  stdio stays the default and is still the laptop's path over ssh.
  *No embedding inside a request (`server`'s request after the 2026-11-20 hang):*
  the first search on that day's new snapshot embedded it inside the HTTP
  service; memory went from 6.8 to 16 GB and stayed there, and with other jobs
  the box ran out of memory and was rebooted. The service now runs under a 1 GB
  cap and never embeds. If the newest snapshot's vectors aren't cached it serves
  the newest snapshot that is, and names the cold one and the warm command under
  `cache_cold`; with no warm snapshot the source is `skipped` with that command.
  `scripts/weekly_snapshot.sh` warms Edmonton after each harvest; a manual
  harvest of another source runs the same command. Embedding runs in batches of
  16: fastembed's default of 256 peaked at 10.2 GB RSS on a cold Edmonton embed,
  16 at 0.89 GB, in the same 3m20s, with vectors matching to 6e-4.
  *Replies an agent can read (owner, 2026-12-29, T-48):* a tool reply stays under
  45,000 characters by showing fewer hits, the same number for every query, and
  says so under `shortened`. Column lists are cut at 3,000 characters, with the number
  under `columns_left_out`. `--json` on the command line stays whole. `peek` cuts
  long values, map shapes and extra columns, and fetches only the hits shown.

Notebooks first; a shareable static site later. Keep outputs as data files so a
site can read them.

**Page structure (owner, 2026-10-14): search is the way in, not the destination.**
A search box and results table alone would duplicate the portal's own search (out
of scope). So each result opens what the portal doesn't have:
- the dataset's closest neighbours;
- the datasets it joins with on shared fields (neighbourhood, ward, address);
- its theme (cluster) and that theme's place on the map;
- its actual update rate against the publisher's claim.

For the technical audience, the payoff is "this dataset, plus the ones you can
join it to". The theme overview and the map are the management audience's way in.

- **Join partners are labelled "shares a column name"** until a targeted
  `distinct` query confirms the values overlap (pitfalls 4–5; M3 joinability).
  A shared name is not a shared key.
- **Per-dataset data is built as one small JSON file per unit, loaded on demand**,
  not as about 920 generated pages. Decided 2026-10-15 with the M4 stack (`docs/DECISIONS.md`).
- **A "For AI" export** (`catalog.json`: ids, titles, API URLs, relationships)
  serves the vibe-coding audience. It holds reduced fields only.

**Approved 2026-11-03 (proposed 2026-10-16; `docs/DECISIONS.md`): show the portal's own structure, and keep it out of the neighbours.**
The spot-check's graffiti survey shows the problem. Its top-5 neighbours on all
three signals are other Edmonton Insight Community surveys (Photo Radar, Golfing, …),
matched on shared title wording, boilerplate and demographic columns. The two
Graffiti Audit datasets rank around 300 of 920. The catalogue has structure the
portal never presents, and today it swamps the neighbour lists instead of being shown.
- **Programmes:** families wider than a series (a series is the same name once
  numbers are replaced). Evidence in data already harvested: a shared title suffix
  (283 units end "- Edmonton Insight Community"; no other suffix reaches 5), copied
  Purpose boilerplate (561 of 790 filled; Speed Check Sign 264, census ~170, monthly
  survey 88), identical column sets, tags, and parent/derived links. The title
  suffix alone finds only the survey panel, so detection needs the other signals.
- **The panel gets two parts:** "where it sits" (category, programme, series, and
  how many siblings, each browsable) and "what the structure misses" (neighbours and
  join partners). A sibling from the same programme is not shown as a neighbour.
- **Browse and filter by structure:** category, programme, series and update rate,
  as facets on search. This also answers core question 2 for readers: how the
  portal is actually organised compared with its categories.
- **Neighbours are computed with programme boilerplate removed** (shared title
  suffix, Purpose text used on more than 3 datasets, demographic columns that
  occur only within a programme), then re-scored on the spot-check labels.

## Scope and naming

- **Renaming to `alberta-open-data-landscape` (owner, 2026-11-16).** This
  reverses the earlier plan ("if city comparison grows, split into its own
  project rather than renaming this one"): the multi-portal search and core
  question 3 both need the other catalogues next to Edmonton's, so they share
  one repo. The rename is a separate step after this scope change: GitHub repo,
  local folder, cron path, tmux session and auto-memory folder move together,
  with the `server` session for the shared files (`TODO.md`).
- Name check for `alberta-open-data-landscape`: still to do (PyPI, npm, GitHub, web).
- Any cross-catalogue comparison needs a category mapping — Calgary's and the
  province's categories won't match Edmonton's.

## Tech stack

Python; requests (Socrata), pandas, scikit-learn, a sentence-embedding model,
networkx. Storage: dated snapshot files (gzipped JSON raw, Parquet derived).
Front end undecided; notebooks first.

## Milestones

1a. Harvest a first catalogue metadata snapshot (with timestamps, fingerprint,
    per-asset licence).
1b. Start weekly snapshots — manual until cron exists. Moved up from last-but-one:
    change history can't be recovered later.
1c. Inventory by asset type; parent/derived and series de-duplication.
2. Descriptive metrics and an exploratory notebook.
3. Similarity signals and clustering (incl. targeted key-column row access).
4. Graph and landscape visualisation.
5. Publish, with attribution and an unofficial-status note.
6. Multi-source search (added 2026-11-16): Calgary and open.alberta.ca harvests,
   the shared record format, search across sources, then the MCP server.
   Independent of M4–M5.

## Open questions (with proposed answers — not locked)

| Question | Proposal |
|---|---|
| Metadata only, or sample rows? | Metadata + column summaries for coverage; targeted `distinct` queries on candidate key columns for joinability (pitfall 4). No general row sampling. |
| Text vs. schema similarity, or weighted? | Keep separate first; report where they disagree (same topic/different schema and vice versa) — that is a finding. Weight later. |
| Snapshot cadence? | Weekly from M1b. Full raw snapshots go to a private repo; this public repo gets reduced snapshots (see Data sources). Weekly is enough because publisher timestamps are recorded (pitfall 3). Revisit size/retention after the first pull. |
| Notebooks or static site? | Notebooks through milestone 4; outputs as data files. |
| ~~Where does city comparison live, when does it split?~~ | Settled 2026-11-16: here, in the renamed repo (Scope and naming). |
| Licence wording? | Confirmed on the live page 2026-12-12 (Data sources). Open: whether catalogue prose is covered; optionally ask the City (email drafted 2026-10-01). |
| GitHub name conflicts? | To check. |

## Review log

Responses to outside reviews, so settled points don't come back.

**2026-10-01, Claude web review 1.** Accepted: snapshots moved to M1b;
publisher timestamps per snapshot; pitfall 4 narrowed to coverage, key overlap
via targeted row access; name-variant keys; categories as reference with
bootstrap intervals; neighbour spot-check; per-asset licence; snapshot
size/retention; cross-city category mapping. Adjusted:
- Key overlap isn't uniformly hard — low-cardinality keys (neighbourhood, ward)
  are one cheap `distinct` query each; only high-cardinality keys need care.
- Publisher timestamps alone can over-count updates (automated refresh bumps
  them without content change), hence the fingerprint.
- Proposed DECISIONS rows not added: neither is locked yet, and one lacked a
  test or `[unverifiable]` tag. Both live here as spec revisions.
Added: Wayback Machine backfill check for `data.json`.

**2026-10-01, Claude web reply on probe licensing**
(`research/edmonton-open-data-landscape/harvest_licence_reply_2026-10-01.md`).
Accepted: a 4-request probe is fine; the licence binds at publishing, not
harvesting; record the licence text from the probe; pace requests, send a
User-Agent, use an app token if rate-limited; read the portal's Terms of Use
before publishing. Adjusted: the reply assumed the City licence, but the probe
found "See Terms of Use" on most assets, so the Terms of Use is the main
document to read. The reply also called publishing M6; it is M5.

**2026-10-01, Claude web research report on licence, harvest and publishing**
(`research/edmonton-open-data-landscape/licence_harvest_publish_reply_2026-10-01.md`). Accepted: the licence is the Alberta-template OGL – City of Edmonton
behind "See Terms of Use"; working attribution string; non-endorsement
disclaimer, no City branding; per-asset licence classes (City / third-party /
community view); provenance filter; suppress top/min/max in anything
published; full raw snapshots in a private repo with reduced public ones
(owner decision); `X-App-Token`, about 1 request/s, back off on 429; email the
City with the report's 5 questions (drafted, owner sends); show short titles
plus links rather than full descriptions; record the licence version in force
per snapshot. Adjusted:
- The User-Agent names the repo URL, not an email address (owner).
- "Fetch views only for changed assets" applies to weekly runs; the first
  harvest fetches all assets that have columns.
- Neither the licence text nor the attribution string has been checked
  against the live page. Both stay "to confirm".

**2026-10-13, Claude web research on the front-end stack and similar projects**
(`research/edmonton-open-data-landscape/stack_reply_2026-10-13.md`; checked the
same day by the `edmonton-civic-map` session against the repo and live registries).
Nothing locked yet; the owner picks the stack. Proposed: Python + Jinja2 static
HTML with vendored deck.gl, sigma.js + graphology and Observable Plot, no npm,
on GitHub Pages; Quarto + OJS as the fallback; layout computed in Python with
t-SNE initialised from last week plus Procrustes; cluster labels from titles,
tags and categories only; publish coordinates, cluster ids and top-k neighbours,
never vectors, vocabulary or matrices. Adjusted:
- The layout parameters as given don't stabilise the map: sklearn's default
  early exaggeration undoes the initialisation. `early_exaggeration=1` and a
  short run did (measurements in `TODO.md`, M4). `init="pca"` is rejected
  with a precomputed metric.
- The reply assumed this repo already vendors deck.gl and builds the way tax-viz
  does. It vendors nothing, and tax-viz is one hand-edited HTML file, not
  Jinja2 templates, so the build is new work.
- Its repo name `edmonton-catalogue-map` and tree are illustrative. "Push with a
  deploy key, not GITHUB_TOKEN" is already the case: the cron pushes from the
  server.
- Its page order (search first, map secondary) rests mainly on one 6-person
  study (DataLens). It's a design proposal for the owner, not a finding.
- Unchecked: the quoted studies, opendataedmonton.ca and the "no comparable
  catalogue map exists" claim.

