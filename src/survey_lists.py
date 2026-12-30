"""T-53: the "Most similar datasets" lists of the Edmonton Insight Community surveys.

Their descriptions are nearly all copied wording, so by the ordinary embeddings 268 of the 285 list
the same questionnaire. These lists are made from what is each survey's own (`docs/PLAN_survey_lists.md`):

1. a sentence that more than RARE_TEXT_MAX_UNITS units share (numbers and months ignored) is left out of
   the text, and so are the panel's name and its tags: in a text this short they outweigh the subject
2. every unit's text is embedded again, with the same model
3. a dataset close to everything is marked down (CSLS)
4. no survey is listed, whatever category the City files it under

Reads the raw snapshot, so no text may reach the output. Writes `survey_lists.csv` next to the
matrices: unit, rank, neighbour, score. `score` is the CSLS value: it orders one list and can't be
compared with the cosines in `embed_neighbours.csv`.

    python -m src.survey_lists RAW_SNAPSHOT_DIR [--inventory CSV] [--sim-dir DIR]
                               [--programmes CSV] [--k 30]
"""
import argparse
import csv
import gzip
import json
import logging
import re
import sys
from collections import Counter
from pathlib import Path

import numpy as np

from src.embeddings import DEFAULT_MODEL, EMBED_BATCH, check_unit_order, cosine_dense
from src.similarity import RARE_TEXT_MAX_UNITS, build_units, clean_text, sorted_tags
from src.site_build import INSIGHT, is_survey, read_csv

log = logging.getLogger("survey_lists")

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("unit", "rank", "neighbour", "score")
CSLS_K = 10
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
# "Open from November 3-10, 2020." is one standard sentence, whatever the dates.
DATE_WORD = re.compile(r"\d+|\b(january|february|march|april|may|june|july|august|september|october|november|december)\b")
PANEL_NAME = re.compile(r"\s*-?\s*\bedmonton insight community\b", re.I)
PANEL_TAGS = {"edmonton insight community", "insight community", "insight", "survey", "surveys", "edmonton"}


def own_texts(units, raw, programmes):
    """Title, tags and the description's sentences that at most RARE_TEXT_MAX_UNITS units use, without
    what an Insight Community survey carries for being one."""
    by_id = {a["resource"]["id"]: a for a in raw}

    def key(sentence):
        return DATE_WORD.sub("#", sentence.lower()).strip(" .")

    def heading(u, asset):
        if programmes.get(u["unit"]) != INSIGHT:
            return [u["name"], *sorted_tags(asset)]
        return [PANEL_NAME.sub("", u["name"]), *(t for t in sorted_tags(asset) if t.lower() not in PANEL_TAGS)]

    assets = [by_id[u["representative_id"]] for u in units]
    sentences = [SENTENCE_END.split(clean_text(a["resource"].get("description"))) for a in assets]
    used_by = Counter(k for own in sentences for k in {key(s) for s in own})
    return [clean_text(" ".join([*heading(u, a), *(s for s in own if used_by[key(s)] <= RARE_TEXT_MAX_UNITS)]))
            for u, a, own in zip(units, assets, sentences, strict=True)]


def csls(S, k=CSLS_K):
    """Each score, less how close its column's dataset is to its own k nearest: one near everything drops."""
    k = min(k, len(S) - 1)
    T = S.copy()
    np.fill_diagonal(T, -np.inf)
    return 2 * S - np.sort(T, axis=1)[:, -k:].mean(axis=1)[None, :]


def lists(units, programmes, S, k):
    """The rows of survey_lists.csv, from the similarity matrix of `own_texts`."""
    scores = csls(S)
    listable = np.array([programmes.get(u["unit"]) != INSIGHT and not is_survey({"category": u["category"], "title": u["name"]})
                         for u in units])
    rows = []
    for i, u in enumerate(units):
        if programmes.get(u["unit"]) != INSIGHT:
            continue
        order = [j for j in np.argsort(-scores[i], kind="stable") if listable[j]][:k]
        rows += [{"unit": u["unit"], "rank": rank, "neighbour": units[j]["unit"], "score": round(float(scores[i, j]), 4)}
                 for rank, j in enumerate(order, start=1)]
    if not rows:
        # Not a stop: src/publish_site.py holds a site whose group is empty, and a person can overrule it.
        log.warning("no unit is in the programme %r, so there are no lists", INSIGHT)
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("raw_dir")
    ap.add_argument("--inventory", help="default: data/processed/inventory/<snapshot date>.csv")
    ap.add_argument("--sim-dir", help="default: data/processed/similarity/<snapshot date>")
    ap.add_argument("--programmes", help="default: data/processed/programmes/<snapshot date>/assignments.csv")
    ap.add_argument("--k", type=int, default=30, help="longer than the page shows: site_build skips datasets without a dot")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    from fastembed import TextEmbedding  # local env only; not in requirements-ci.txt

    raw_dir = Path(args.raw_dir)
    date = raw_dir.name
    sim_dir = Path(args.sim_dir or ROOT / f"data/processed/similarity/{date}")
    with gzip.open(raw_dir / "catalog.json.gz", "rt", encoding="utf-8") as f:
        raw = json.load(f)
    units = build_units(raw, read_csv(args.inventory or ROOT / f"data/processed/inventory/{date}.csv"))
    check_unit_order(units, sim_dir / "units.csv")
    programmes = {r["unit"]: r["programme_key"] for r in
                  read_csv(args.programmes or ROOT / f"data/processed/programmes/{date}/assignments.csv")}

    model = TextEmbedding(DEFAULT_MODEL, cache_dir=str(Path.home() / ".cache/fastembed"))
    S = cosine_dense(np.asarray(list(model.embed(own_texts(units, raw, programmes), batch_size=EMBED_BATCH)), dtype=np.float32))
    rows = lists(units, programmes, S, args.k)
    with open(sim_dir / "survey_lists.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    log.info("%d surveys, %d rows -> %s", len({r["unit"] for r in rows}), len(rows), sim_dir / "survey_lists.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
