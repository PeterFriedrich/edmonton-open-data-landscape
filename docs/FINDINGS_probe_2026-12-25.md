# Findings: the expected-neighbour probe (2026-12-25)

**Question.** For 20 datasets, the owner named others that belong beside them. Which method finds more of them: TF-IDF or
embeddings? The rule was locked before scoring (`docs/DECISIONS.md` 2026-11-27, amended 2026-12-24).

**Data.** All 20 cards, 107 picks, read from the page's store on 2026-12-25: `data/spotcheck/2026-10-02_probe_cards.json`, keyed by
unit. Ranked on the 2026-10-02 similarity matrices with `spotcheck.probe_score`.

## Result: embeddings stay, on both lines
Share of picks in the top 5, on datasets outside programmes:

| Box | Cards | TF-IDF | Embeddings | Gap | Rule |
|---|---|---|---|---|---|
| Same topic | 17 | 51.0% | 44.1% | TF-IDF +6.9 points | needs +10 to replace |
| Related | 16 | 11.5% | 11.5% | 0 | needs +10 to replace |

| Box | Top 10, TF-IDF | Top 10, embeddings | Median rank, TF-IDF | Median rank, embeddings |
|---|---|---|---|---|
| Same topic | 74.5% | 67.6% | 6 | 7 |
| Related | 26.0% | 27.1% | 24 | 47.5 |

- Same topic, card by card: TF-IDF better on 7, embeddings on 3, level on 7.
- The 3 cards in programmes are apart, as the rule says, and too few to read.
- **Neither method finds related datasets.** About 1 in 9 of the owner's "I'd open this next" picks reaches the top 5. The match list
  can be called "similar datasets"; it can't be called "what to open next".

## Limits
- Picks on cards 6 to 20 mostly follow Claude's suggestions, found by word searches. That may favour TF-IDF, so its lead could be
  smaller than it looks.
- Two council cards are near-copies. With one dropped: same topic 52.1% against 44.8%, related 12.2% each. Same outcome.
- 17 cards. One card moves a headline by up to 6 points.

## What this run got wrong
- The first run stopped: three cards are stored under a dataset id, not a unit key. The S42 handoff had said so; it was read
  after the error. They are now mapped through `member_ids`.
- The score came from a script, not a command. Since then `src/spotcheck.py` has a `probe` command, and on the same files its
  output is identical to the script's:
  `python -m src.spotcheck probe data/spotcheck/2026-10-02_probe_cards.json data/processed/similarity/2026-10-02 --programmes data/processed/programmes/2026-10-02/assignments.csv`
