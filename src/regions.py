"""v1: named regions on the landscape map, found from the map's own coordinates.

Regions are Ward clusters of the 2-D layout, not cuts of the similarity tree:
average linkage on similarity chains into one 412-unit region plus singletons at
k=10, while Ward on the map gives regions of 43-145 that match what a reader sees
(2026-12-14, `docs/DECISIONS.md`). Candidate words per region are the top TF-IDF
title terms; the shown name is the owner's, from `data/regions/labels.csv`.

Region ids stay put from week to week: each new region is matched to last week's
by member overlap (Jaccard, one-to-one). A match at or above CARRY_MIN keeps the old
id, and its name with it; anything else gets a fresh id and `needs_review`, so a
name is never carried onto a region that has become something else.

Writes `data/regions/<date>/` (committed, like the layout: next week's ids come
from it; unit ids, region ids and title words only):

- `regions.csv`     unit, region
- `candidates.csv`  region, size, words, examples, closest_prev, overlap, needs_review

    python -m src.regions DATE [--k 12] [--prev DIR] [--out-root data/regions]
"""
import argparse
import csv
import json
import logging
import re
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment
from sklearn.cluster import AgglomerativeClustering
from sklearn.feature_extraction.text import TfidfVectorizer

from src.clustering import NAME_STOPWORDS

ROOT = Path(__file__).resolve().parents[1]
log = logging.getLogger("regions")
CARRY_MIN = 0.5
STOPWORDS = sorted(NAME_STOPWORDS | {"edmonton", "insight", "community"})


def find(xy, k):
    return AgglomerativeClustering(n_clusters=k, linkage="ward").fit_predict(xy)


def words(titles, labels, n=6):
    groups = sorted(set(labels))
    docs = [" ".join(re.sub(r"\d+", " ", t) for t, l in zip(titles, labels) if l == g) for g in groups]
    v = TfidfVectorizer(stop_words=list(set(STOPWORDS) | set(TfidfVectorizer(stop_words="english").get_stop_words())),
                        sublinear_tf=True)
    X = v.fit_transform(docs).toarray()
    terms = np.array(v.get_feature_names_out())
    return {g: list(terms[np.argsort(-X[i], kind="stable")[:n]]) for i, g in enumerate(groups)}


def carry(new, prev):
    """new, prev: {region: set(units)}. Returns {new_region: (id, closest_prev, overlap)}."""
    nk, pk = list(new), list(prev)
    J = np.zeros((len(nk), len(pk)))
    for i, a in enumerate(nk):
        for j, b in enumerate(pk):
            J[i, j] = len(new[a] & prev[b]) / len(new[a] | prev[b])
    out, used = {}, {int(p[1:]) for p in pk}
    if pk:
        for i, j in zip(*linear_sum_assignment(-J)):
            if J[i, j] >= CARRY_MIN:
                out[nk[i]] = (pk[j], pk[j], round(float(J[i, j]), 3))
    nxt = max(used, default=0) + 1
    for i, a in enumerate(nk):
        if a not in out:
            best = int(np.argmax(J[i])) if pk else None
            out[a] = (f"r{nxt}", pk[best] if best is not None and J[i, best] > 0 else "",
                      round(float(J[i, best]), 3) if best is not None else 0.0)
            nxt += 1
    return out


def run(units, coords, k, prev=None):
    """units: [{unit, name}]; coords: {unit: (x, y)}; prev: {unit: region} or None."""
    missing = sorted(u["unit"] for u in units if u["unit"] not in coords)
    keep = [u for u in units if u["unit"] in coords]
    xy = np.array([coords[u["unit"]] for u in keep])
    raw = find(xy, k)
    order = sorted(set(raw), key=lambda g: (-(raw == g).sum(), g))
    new = {g: {u["unit"] for u, l in zip(keep, raw) if l == g} for g in order}
    prev_sets = {}
    for unit, r in (prev or {}).items():
        prev_sets.setdefault(r, set()).add(unit)
    ids = carry(new, prev_sets) if prev else {g: (f"r{i + 1}", "", 0.0) for i, g in enumerate(order)}
    w = words([u["name"] for u in keep], raw)
    assign = {u["unit"]: ids[l][0] for u, l in zip(keep, raw)}
    cands = []
    for g in order:
        rid, came, ov = ids[g]
        members = [u["name"] for u, l in zip(keep, raw) if l == g]
        cands.append({"region": rid, "size": len(members), "words": ";".join(w[g]),
                      "examples": " | ".join(members[:8]), "closest_prev": came, "overlap": ov,
                      "needs_review": int(bool(prev) and came != rid)})
    return assign, cands, missing


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fields):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("date")
    ap.add_argument("--k", type=int, default=12)
    ap.add_argument("--prev", help="last run's dir (default: newest earlier one under --out-root)")
    ap.add_argument("--out-root", default=str(ROOT / "data/regions"))
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    units = read_csv(ROOT / f"data/processed/similarity/{args.date}/units.csv")
    coords = {r["unit"]: (float(r["x"]), float(r["y"])) for r in read_csv(ROOT / f"data/layout/{args.date}/coords.csv")}
    root = Path(args.out_root)
    prev_dir = Path(args.prev) if args.prev else next(
        (d for d in sorted(root.glob("20*"), reverse=True) if d.name < args.date), None)
    prev = {r["unit"]: r["region"] for r in read_csv(prev_dir / "regions.csv")} if prev_dir else None

    assign, cands, missing = run(units, coords, args.k, prev)
    out = root / args.date
    out.mkdir(parents=True, exist_ok=True)
    write_csv(out / "regions.csv", [{"unit": u, "region": r} for u, r in sorted(assign.items())], ["unit", "region"])
    write_csv(out / "candidates.csv", cands, list(cands[0]))
    if missing:
        log.warning("%d units have no coordinates and no region: %s", len(missing), json.dumps(missing))
    review = [c["region"] for c in cands if c["needs_review"]]
    if review:
        log.warning("regions needing a name review: %s", review)
    log.info("%d units in %d regions (prev: %s) -> %s", len(assign), len(cands), prev_dir, out)


if __name__ == "__main__":
    main()
