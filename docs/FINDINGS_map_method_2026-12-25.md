# Findings: how the map places its dots (2026-12-25)

**Question.** The page says close dots are similar datasets. Does the map's method support that?

**Kind of audit.** Decision audit, top level first. Model `claude-opus-5-6`, the model that also wrote parts of the map.
**Data.** The 2026-12-18 snapshot (913 datasets), similarities rebuilt with sorted tags, against the committed map
`data/layout/2026-12-18/`. The 2026-12-11 matrices gave the same picture.
**Order.** The pass rule was committed (`d09cfdd`) before any label was matched to a map.
Scripts: `output/map-method-2026-12-25/` (ignored by git; run from the repo root with `.venv`).

"Map signal" below means what `src/layout.py` uses: the mean of TF-IDF text similarity and column-name similarity.
"Embeddings" means what the panel's match list uses.

## Verdicts

| Level | Verdict | Why |
|---|---|---|
| L0. May the page say close dots are similar? | CONDITIONAL | Nobody has hand-checked map neighbours. Settled by the hand-check below: **yes, for near dots** (outcome section). |
| L1. The signal | UNSOUND | Never chosen by a decision, half of it failed the spot-check, and it scores below embeddings on the owner's labels. |
| L2. Flattening to two dimensions (t-SNE) | CONDITIONAL | About 4 in 10 of a dataset's five nearest dots are not among its five closest, with either signal. |
| L3. Perplexity 30 | SOUND | From 5 to 50, the share of ten nearest kept moves by about 0.02. |
| L4. Random seed | CONDITIONAL | About a quarter of nearest-five dots change with the seed. The weekly warm start hides this between re-anchors. |
| L5. Regions | CONDITIONAL | Boundaries depend on the seed, and more on the signal. Name them only after the signal is settled. |
| L6. "Distance means similarity" | UNSOUND as worded | Holds for near dots only; across the whole map the link is weak. |

L1 being unsound doesn't close the audit: the fix (embeddings) keeps L2 to L6, which were measured for both signals.

## L1. The signal
- No row in `docs/DECISIONS.md` chooses the map's signal. The 2026-10-15 row settles how it moves from week to week. The
  spot-check outcome (2026-11-20) kept embeddings and ruled out the column-name list, for the panel only.
- Five closest datasets by each signal, before any map is drawn, for the 17 spot-check datasets outside programmes
  (85 slots, unsure = miss). The range covers every way the unlabelled pairs could fall:

| Signal | Labelled | Yes | Possible range |
|---|---|---|---|
| Map signal | 78 | 62 | 73% to 81% |
| Embeddings | 78 | 73 | 86% to 94% |

- **Sharpest argument against:** the map signal may still pass 70%, and columns could be worth showing for joins.
- **Would change it:** the hand-check scoring the current map at or above the candidate.

## L2 to L4. The drawing
Share of a dataset's nearest dots that are among its closest datasets by the map's own signal (seed 0):

| Map | Nearest 5 | Nearest 10 | Trustworthiness (k=10) |
|---|---|---|---|
| Live map, against its own signal | 0.630 | 0.525 | 0.930 |
| Live map, against embeddings | 0.338 | 0.315 | 0.855 |
| Fresh, map signal, perplexity 30 | 0.637 | 0.530 | 0.922 |
| Fresh, embeddings, perplexity 30 | 0.587 | 0.533 | 0.933 |

- The live map is as faithful as a fresh one, so the weekly warm start costs nothing measurable.
- Perplexity 5 to 50, nearest ten kept: 0.523 to 0.546 (map signal), 0.517 to 0.538 (embeddings). Keep 30.
- Two seeds share 76% (map signal) and 77% (embeddings) of nearest-five dots.
- Weekly movement with embeddings, 15 random arrivals, 3 runs on 2026-12-11: median 1.28 to 1.55%, p95 2.52 to 3.32%. All pass
  the 2.5% / 5% gate. The map signal gave 1.14 to 1.80% and 2.01 to 3.74%.

## L5. Regions
Agreement between two sets of 16 regions (adjusted Rand index; 1 = identical, 0 = chance):
- Same signal, different seed: 0.61 (map signal), 0.52 (embeddings).
- Live map against an embeddings map: 0.28 to 0.31.

So switching changes regions more than a new seed does, and even a new seed moves many boundaries.

## L6. The page's sentence
Rank correlation between dot distance and dissimilarity over all pairs: 0.36 against the map's own signal, 0.12 against
embeddings; 0.28 to 0.31 for an embeddings map. `site/index.html` says "distance means similarity". Say instead that dots close
together tend to be similar, and that far apart means nothing. Whether "tend to be similar" may stay depends on the hand-check.

## The hand-check
- **Candidate:** embeddings, perplexity 30, seed 0, fixed before scoring: `data/spotcheck/2026-12-25_map_candidate.csv`.
- **To label:** 55 pairs in `data/spotcheck/2026-12-25_map_pairs.csv`, shuffled, with no sign of which map each came from. They
  cover only the 17 datasets the rule scores. The other 3 sampled datasets are in programmes and don't count, so their
  11 new pairs were left out.
- **What existing labels say:** current map 47 good of 85 with 32 unlabelled (55% to 93%); candidate 56 of 85 with
  27 unlabelled (66% to 98%). Either could pass or fail. Unlabelled dots are ones neither list had in its top five, so expect
  them to score lower than the labelled ones.
- **Report beside the score:** while labelling, the owner asked what some datasets are, and `open-data-scape-labels` described the
  contents of `nmn5-5yzc`, `avu6-pknu`, `2976-zu3f`, `qqvh-dp5m`, `yjcb-se7a` and `wh44-4bkz` from the portal, and `54kn-d7z9` from
  general knowledge. Later also `5m95-3zyf`, `rx5y-e7fh` and `csnk-gpg7`, from the portal. Those answers rest on more than the titles. No answer was suggested, and nothing was said about how
  pairs were chosen (reported by that session, 2026-12-25).

## Outcome: the embeddings map wins (2026-12-25)
All 55 pairs are labelled (33 yes, 12 no, 10 unsure). Scored by the rule, 17 datasets, 85 dots per map, unsure = miss:

| Map | Good | No | Unsure | Share good | Datasets with no good dot | Rule |
|---|---|---|---|---|---|---|
| Current (TF-IDF plus column names) | 65 | 12 | 8 | 76.5% | 1 (Green Technology Directory) | passes |
| Embeddings | 74 | 6 | 5 | 87.1% | 0 | passes, higher: **replaces the current map** |

`tests/test_map_handcheck.py` recomputes this from the committed maps and labels.

- **Per dataset:** embeddings better on 7, equal on 9, worse on 1 (Business Census, 2 good against 3). Three of the 9 net extra good dots
  come from Green Technology Directory (3 against 0). Resampling the 17 datasets puts the gap between +2 and +20 points (95%).
- **Not one lucky seed:** embeddings maps with seeds 1 and 2 score at least 81% and 76% with every unlabelled dot counted as a miss,
  so no seed tried falls below the current map.
- **Described datasets:** 12 were described to the owner while labelling: the seven above plus `5m95-3zyf`, `rx5y-e7fh`,
  `csnk-gpg7`, `x84x-uttq` and `q2sn-xztr`. Counting as misses the 4 newly labelled good dots of the embeddings map that touch
  one, and leaving the current map's as they are, still gives 82.4% against 76.5%.
- **Deprecated status:** the owner was told to ignore it before `m042`. `m012` and `m042` (one dataset with a deprecated dataset
  and with its replacement) are both yes, and both count for the embeddings map only.
- **What the page may say:** dots close together tend to be similar. Not "distance means similarity" (L6).
- **Not covered:** datasets in programmes (3 sampled, not scored), and one labeller, each pair judged once.

## Making the switch
Built 2026-12-25, takes effect at the first weekly run after it merges (due 2027-01-01).
- The weekly job builds embeddings before the map (1m41s for 916 datasets). `src/layout.py` reads them and redraws the map from
  scratch when last week's map used another signal.
- On the 2026-12-18 data the new code gives the scored candidate's coordinates exactly.
- **Simulated on the 2026-12-25 data:** the 2027-01-01 run re-anchors (dots move 15.7% of the map's width at the median, 35% at p95,
  so readers will see a new map). The week after, on the same data, moves 1.1% and 1.9%, inside the 2.5% / 5% gate.
- The simulated 2027-01-01 map scores 81% to 95% on the owner's labels (12 of 85 dots unlabelled), so it passes the 70% rule at worst.
- The 91-day re-anchor falls on 2027-01-01, so switching then costs readers one reshuffle, not two.

## What this run got wrong
- The first pass used the 2026-12-11 matrices, built before tags were sorted, against a live map from 2026-12-18. Rebuilt on
  one snapshot. The map signal's best case moved from 80% to 81% and embeddings' worst case from 84% to 86%.
- The owner was told switching would redraw the regions "almost entirely". An index of about 0.3 is well above chance:
  many change, not nearly all.
- The hand-check favours neither map by design, but the labelled pairs came from the spot-check lists, embeddings among
  them. A dataset good on the map and in no list only gets credit from the new labels.
- One seed stands for each method. With about a quarter of near dots changing by seed, a small win may not repeat at the re-anchor.
