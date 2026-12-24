"""Guards on `data/families/counterparts.csv`, the owner-approved list of datasets on
the same subject from different sources (docs/DECISIONS.md, 2026-12-24).

Units are checked against every committed layout, not only the newest: a unit that
leaves the catalogue must not turn the weekly snapshot's PR red.
"""
import csv
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ["unit_a", "source_a", "unit_b", "source_b", "look_for"]


def read(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def problems(rows, known, family_of):
    out, seen = [], set()
    for r in rows:
        a, b = r["unit_a"], r["unit_b"]
        out += [f"unknown unit: {u}" for u in (a, b) if u not in known]
        if frozenset((a, b)) in seen:
            out.append(f"listed twice: {a} / {b}")
        seen.add(frozenset((a, b)))
        if family_of.get(a, a) == family_of.get(b, b):
            out.append(f"one family: {a} / {b}")
        if not r["source_a"] or not r["source_b"] or r["source_a"] == r["source_b"]:
            out.append(f"not two sources: {a} / {b}")
    return out


def test_the_committed_counterparts_fit():
    rows = read(ROOT / "data/families/counterparts.csv")
    assert rows and list(rows[0]) == FIELDS
    known = {r["unit"] for p in (ROOT / "data/layout").glob("*/coords.csv") for r in read(p)}
    family_of = {r["unit"]: r["family_key"] for r in read(ROOT / "data/families/reviewed.csv")
                 if r["decision"] == "confirmed"}
    assert problems(rows, known, family_of) == []


def pair(a, b, source_a="City of Edmonton", source_b="Statistics Canada"):
    return {"unit_a": a, "source_a": source_a, "unit_b": b, "source_b": source_b, "look_for": ""}


@pytest.mark.parametrize("rows, why", [
    ([pair("a", "gone")], "unknown unit: gone"),
    ([pair("a", "b"), pair("a", "b")], "listed twice: a / b"),
    ([pair("a", "b"), pair("b", "a", "Statistics Canada", "City of Edmonton")], "listed twice: b / a"),
    ([pair("a", "a2")], "one family: a / a2"),
    ([pair("a", "a")], "one family: a / a"),
    ([pair("a", "b", source_b="City of Edmonton")], "not two sources: a / b"),
    ([pair("a", "b", source_b="")], "not two sources: a / b"),
])
def test_a_counterpart_that_does_not_fit_is_refused(rows, why):
    assert problems(rows, {"a", "a2", "b"}, {"a": "f1", "a2": "f1"}) == [why]


def test_a_good_pair_passes():
    assert problems([pair("a", "b")], {"a", "b"}, {"a": "f1", "b": "f2"}) == []
