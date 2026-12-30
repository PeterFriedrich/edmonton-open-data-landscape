# Assumptions index

One row per premise a published number rests on that no guard proves. Use it to
come back to an assumption, and read it before scoping an audit. **This is an
index, not an argument:** each row points at the place that holds the evidence,
and the reasoning stays there. A row copies no figures, so it can't drift from
its source. Only a rough size is kept here, for ranking.

How this differs from the other docs:
- `docs/DECISIONS.md` records *choices*. An `[unverifiable]` decision row is
  not a premise; add one here only if a published number rests on it.
- `docs/DATA_ISSUES.md` records *defects* in other people's data. One belongs
  here only once a number rests on working around it.
- `docs/AUDIT_LEDGER.md` records *what has been checked*.
- This index records *what we take as true without having proven it*.

Rules:
- **Add a row when a number starts depending on something unproven.** That
  includes a "looks like" or "probably" inference written in `data/DATA.md`.
- **Point at the machine-readable source when there is one** (a data file's
  field, a notebook row), not at prose that describes it. Prose about a field
  goes stale while the field moves.
- **Update a row in place when its status changes; never reuse an ID.** A row a
  test now proves becomes `VERIFIED`, naming the test. A premise found wrong
  gets a test before it gets a new status.
- **Keep the pointer live.** When the evidence moves, move the pointer.
- **Add a completeness test once the project keeps a register of its own** (a
  verified notebook's sized rows, a `confidence` field in a data file): it fails
  when a register entry has no row here. The template can't write it, because
  every project's registers differ.

Status values:
- `VERIFIED`: a guard proves it; the row names the test.
- `SUPPORTED`: the evidence agrees, but doesn't cover every year or member the
  row applies to.
- `UNVERIFIED`: taken on trust.
- `ACCEPTED`: known to be off by a measured amount, and used anyway by decision.

`scripts/check_assumptions.py` fails on an unknown status, a VERIFIED row with
no existing test, a row other than VERIFIED with no size, a row with no evidence,
or a repeated ID. `scripts/check_doc_citations.py` checks the `.md` pointers.
Extra columns (`Build`, `Lens`) and several tables are fine: columns are found
by header name, and any table with a `Status` column is part of the index.

| ID | Assumption | Status | If wrong (rough size) | Evidence and test |
|----|------------|--------|-----------------------|-------------------|
| A1 | Spot-check: leaving "unsure" verdicts unscored favours no signal over another | UNVERIFIED (no longer relied on: since 2026-11-20 `score` counts unsure as a miss, `test_unsure_is_a_miss_in_the_headline_and_dropped_in_the_second_bound`; the full labels show unsure falling unevenly, so the premise looks false) | Larger than the gap between signals it is used to judge | `docs/FINDINGS_spotcheck_2026-11-13.md`, L3 |
| A2 | Spot-check: a pooled precision over the 20 sampled units stands for the catalogue, although units in a detected programme are sampled well below their share | UNVERIFIED | Large for programme units (close to half the catalogue); unknown for the pooled figure | `docs/FINDINGS_spotcheck_2026-11-13.md`, L1 and L2 |
| A3 | Spot-check: the one labeller's verdicts are repeatable, and seeing each pair's signal and the running tally doesn't shift them | UNVERIFIED | Unknown; no pair has been labelled twice | `docs/FINDINGS_spotcheck_2026-11-13.md`, L3 |
| A4 | Embedding neighbour lists treat units fairly whatever their text length: a short-text unit is as likely as a long one to be shown as a neighbour, and its own list is as good | UNVERIFIED (measured false for appearance; precision effect waiting on 30 unlabelled pairs) | Large for the ~230 units with 25 or fewer text terms: they turn up in others' lists about half as often as the longest | `docs/FINDINGS_text_length_2026-11-28.md`, §2–§4 |
| A5 | Map: dots close together are similar datasets, by a reader's judgement | SUPPORTED (17 datasets outside programmes, one labeller; `test_map_handcheck_score`. Not checked for datasets in programmes) | Large: it is the map's main claim | `docs/FINDINGS_map_method_2026-12-25.md`, L0 and the outcome |
| A6 | Row counts: a dataset whose `data_updated_at` hasn't moved still has the row count we saved, so it isn't asked again | UNVERIFIED | Unknown; the portal documents no such promise, and one that changed quietly would show an old size | `src/row_counts.py`; `docs/PLAN_dataset_facts.md`, PR B |
