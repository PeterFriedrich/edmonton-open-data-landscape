"""The 2026-12-25 map hand-check, recomputed from the committed maps and labels.

Protects the DECISIONS 2026-12-25 outcome: the embeddings map passes the rule and beats
the map built from TF-IDF plus column names.
"""
import csv
import math
from pathlib import Path

import pytest

from src.spotcheck import GATE_MAX_UNITS_NO_GOOD, GATE_MIN_PRECISION

ROOT = Path(__file__).resolve().parents[1]
SPOT = ROOT / "data/spotcheck"
MAPS = {"current": ROOT / "data/layout/2026-12-18/coords.csv", "candidate": SPOT / "2026-12-25_map_candidate.csv"}
# The 3 sampled units in a programme, which the rule leaves out. The assignments are
# gitignored, so they are named here.
IN_PROGRAMMES = {"Census|# census - dwelling unit by structure type and occupancy (citywide)", "ksf2-dty2", "t6uf-8aus"}


def read(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def verdicts():
    out = {}
    for stem in ("2026-10-02", "2026-12-25_map"):
        labels = {r["pair_id"]: r["verdict"] for r in read(SPOT / f"{stem}_labels.csv")}
        out.update({(p["unit"], p["neighbour"]): labels[p["pair_id"]] for p in read(SPOT / f"{stem}_pairs.csv")})
    return out


def handcheck(coords_csv):
    """(good dots, all dots, units with no good dot) over each unit's 5 nearest dots."""
    xy = {r["unit"]: (float(r["x"]), float(r["y"])) for r in read(coords_csv)}
    sampled = {p["unit"] for p in read(SPOT / "2026-10-02_pairs.csv")}
    assert IN_PROGRAMMES < sampled
    verdict, good = verdicts(), []
    for u in sorted(sampled - IN_PROGRAMMES):
        near = sorted((v for v in xy if v != u), key=lambda v: math.dist(xy[u], xy[v]))[:5]
        good.append(sum(verdict[u, v] == "yes" for v in near))  # KeyError = an unlabelled dot
    return sum(good), 5 * len(good), good.count(0)


@pytest.mark.parametrize("name, expected", [("current", (65, 85, 1)), ("candidate", (74, 85, 0))])
def test_map_handcheck_score(name, expected):
    yes, dots, none_good = handcheck(MAPS[name])
    assert (yes, dots, none_good) == expected
    assert yes / dots >= GATE_MIN_PRECISION and none_good <= GATE_MAX_UNITS_NO_GOOD


def test_embeddings_map_beats_the_current_one():
    assert handcheck(MAPS["candidate"])[0] > handcheck(MAPS["current"])[0]
