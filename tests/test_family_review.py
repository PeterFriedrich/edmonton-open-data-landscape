"""Guards for the family review export (T-25 step 3): no store decision is silently dropped."""
import json

import pytest

from src import family_review
from src.family_review import (KINDS_CSV, REVIEWED_FIELDS, check_kinds, export_rows, group_key,
                               load_kinds, load_splits)

FAMS = {"period:a": {"rule": "period", "near": False, "units": ["u1", "u2", "u3"], "evidence": {}},
        "near:embedding:b": {"rule": "embedding", "near": True, "units": ["u4", "u5"], "evidence": {}}}


def test_confirm_with_drop_and_reject():
    rows, undecided = export_rows(FAMS, {
        "period:a": {"decision": "confirm", "dropped": ["u3"], "at": "t1"},
        "near:embedding:b": {"decision": "reject", "dropped": [], "at": "t2"}})
    got = {(r["family_key"], r["unit"]): r["decision"] for r in rows}
    kept = group_key(["u1", "u2"])
    assert got == {(kept, "u1"): "confirmed", (kept, "u2"): "confirmed",
                   ("period:a", "u3"): "dropped", ("near:embedding:b", "u4"): "rejected",
                   ("near:embedding:b", "u5"): "rejected"}
    assert undecided == 0
    assert all(list(r) == REVIEWED_FIELDS for r in rows)


def test_undecided_counted_not_written():
    rows, undecided = export_rows(FAMS, {"period:a": {"decision": None, "dropped": ["u1"]}})
    assert rows == [] and undecided == 2  # u4/u5's card was never clicked, so it has no document


@pytest.mark.parametrize("store, msg", [
    ({"gone:x": {"decision": "confirm", "dropped": []}}, "not a group"),
    ({"period:a": {"decision": "confirm", "dropped": ["zz"]}}, "not in the family"),
    ({"period:a": {"decision": "maybe", "dropped": []}}, "unknown decision"),
    ({"near:embedding:b": {"decision": "confirm", "dropped": ["u4"]}}, "1 member"),
])
def test_unplaceable_documents_refused(store, msg):
    with pytest.raises(ValueError, match=msg):
        export_rows(FAMS, store)


def test_links_sharing_a_unit_merge_into_one_group_and_no_unit_is_lost():
    from src.family_review import group_families
    fams = {"replaced_by:a": {"rule": "replaced_by", "near": False, "units": ["u1", "u2"]},
            "forms:b": {"rule": "forms", "near": False, "units": ["u2", "u3", "u4"]},
            "embedding:c": {"rule": "embedding", "near": False, "units": ["u5", "u6"]},
            "near:period:d": {"rule": "period", "near": True, "units": ["u6", "u7"]},
            "geography:e": {"rule": "geography", "near": False, "units": ["u8", "u9"]}}
    groups = group_families(fams)
    by_units = {tuple(g["units"]): g for g in groups.values()}
    assert set(by_units) == {("u1", "u2", "u3", "u4"), ("u5", "u6", "u7"), ("u8", "u9")}
    assert by_units[("u1", "u2", "u3", "u4")]["rule"] == "replaced_by+forms"
    assert by_units[("u5", "u6", "u7")]["possible"] is True
    assert by_units[("u1", "u2", "u3", "u4")]["possible"] is False
    assert sorted(k for g in groups.values() for k in g["links"]) == sorted(fams)
    # the key depends on membership, not on the order families arrive in
    assert set(group_families(dict(reversed(list(fams.items()))))) == set(groups)


CARD = {"g:card": {"rule": "period", "units": ["c1", "c2", "p1", "p2", "solo"]}}
CONFIRMED = {"g:card": {"decision": "confirm", "dropped": ["solo"], "at": "t1"}}
SPLIT = [("Catholic", "c1"), ("Catholic", "c2"), ("Public", "p1"), ("Public", "p2")]


def test_a_split_card_exports_one_family_per_part():
    rows, _ = export_rows(CARD, CONFIRMED, {"g:card": SPLIT})
    fam = {r["unit"]: r["family_key"] for r in rows}
    assert fam["c1"] == fam["c2"] == group_key(["c1", "c2"])
    assert fam["p1"] == fam["p2"] == group_key(["p1", "p2"])
    assert fam["c1"] != fam["p1"]
    assert {r["unit"]: r["decision"] for r in rows} == {
        "c1": "confirmed", "c2": "confirmed", "p1": "confirmed", "p2": "confirmed", "solo": "dropped"}
    assert fam["solo"] == "g:card"


@pytest.mark.parametrize("store, split, msg", [
    (CONFIRMED, SPLIT[:3], "no part: .'p2'"),
    (CONFIRMED, SPLIT + [("Other", "solo")], "not kept on the card: .'solo'"),
    (CONFIRMED, SPLIT + [("Public", "zz")], "not kept on the card: .'zz'"),
    (CONFIRMED, SPLIT + [("Public", "c1")], "more than once: .'c1'"),
    (CONFIRMED, SPLIT[:3] + [("Other", "p2")], "fewer than two units: .'Other', 'Public'"),
    ({"g:card": {"decision": "reject"}}, SPLIT, "not confirmed"),
    ({}, SPLIT, "not confirmed"),
])
def test_a_split_that_does_not_place_every_kept_unit_is_refused(store, split, msg):
    with pytest.raises(ValueError, match=msg):
        export_rows(CARD, store, {"g:card": split})


def test_splits_file_is_read_and_a_missing_one_is_an_error(tmp_path):
    f = tmp_path / "splits.csv"
    with pytest.raises(FileNotFoundError):
        load_splits(f)
    f.write_text("group_key,part,unit\ng:card,Catholic,c1\ng:card,Public,p1\n", encoding="utf-8")
    assert load_splits(f) == {"g:card": [("Catholic", "c1"), ("Public", "p1")]}


TWO_CARDS = {**CARD, "g:other": {"rule": "period", "near": False, "units": ["t1", "t2"], "evidence": {}}}
BOTH = {**CONFIRMED, "g:other": {"decision": "confirm", "dropped": [], "at": "t2"}}
MOVE = [("Travel", "t1"), ("Travel", "t2"), ("Travel", "solo")]


def test_a_unit_dropped_on_its_own_card_can_join_another_cards_family():
    rows, _ = export_rows(TWO_CARDS, BOTH, {"g:other": MOVE})
    got = {(r["family_key"], r["unit"]): r["decision"] for r in rows}
    travel = group_key(["t1", "t2", "solo"])
    assert {k: d for k, d in got.items() if k[0] == travel} == {
        (travel, "t1"): "confirmed", (travel, "t2"): "confirmed", (travel, "solo"): "confirmed"}
    assert got[("g:card", "solo")] == "dropped"
    assert len(rows) == len(got) == 8


@pytest.mark.parametrize("card, splits, msg", [
    ({"decision": "confirm", "dropped": []}, {"g:other": MOVE}, "not dropped on another card.*'solo'"),
    ({"decision": "reject", "dropped": ["solo"]}, {"g:other": MOVE}, "not dropped on another card.*'solo'"),
    ({"decision": None, "dropped": ["solo"]}, {"g:other": MOVE}, "not dropped on another card.*'solo'"),
    (CONFIRMED["g:card"], {"g:other": MOVE[1:]}, "no part: .'t1'"),
    (CONFIRMED["g:card"], {"g:other": MOVE, "g:third": [("X", "v1"), ("X", "v2"), ("X", "solo")]},
     "more than one card: .'solo'"),
])
def test_a_move_that_is_not_released_or_not_unique_is_refused(card, splits, msg):
    fams = {**TWO_CARDS, "g:third": {"rule": "period", "near": False, "units": ["v1", "v2"], "evidence": {}}}
    store = {**BOTH, "g:card": card, "g:third": {"decision": "confirm", "dropped": []}}
    with pytest.raises(ValueError, match=msg):
        export_rows(fams, store, splits)


def test_a_moved_unit_counts_toward_the_two_a_family_needs():
    store = {**BOTH, "g:other": {"decision": "confirm", "dropped": ["t2"], "at": "t2"}}
    rows, _ = export_rows(TWO_CARDS, store, {"g:other": [("Travel", "t1"), ("Travel", "solo")]})
    fam = group_key(["t1", "solo"])
    assert {r["unit"] for r in rows if r["family_key"] == fam} == {"t1", "solo"}


KIND_ROWS = [{"family_key": k, "unit": "u", "decision": d} for k, d in
             [("g:a", "confirmed"), ("g:a", "dropped"), ("g:b", "confirmed"), ("g:no", "rejected"),
              ("g:split", "dropped")]]


def test_labels_fit_confirmed_families_and_the_rest_are_reported():
    assert check_kinds([("g:a", "parts")], KIND_ROWS) == {"g:b"}
    assert check_kinds([], KIND_ROWS) == {"g:a", "g:b"}


@pytest.mark.parametrize("kinds, msg", [
    ([("g:old", "parts")], "not a confirmed family: .'g:old'"),
    ([("g:no", "parts")], "not a confirmed family: .'g:no'"),
    ([("g:split", "parts")], "not a confirmed family: .'g:split'"),
    ([("g:a", "parts"), ("g:a", "versions")], "more than once: .'g:a'"),
    ([("g:a", "part")], "kinds other than .*: .'part'"),
])
def test_a_label_that_does_not_fit_is_refused(kinds, msg):
    with pytest.raises(ValueError, match=msg):
        check_kinds(kinds, KIND_ROWS)


def test_a_label_does_not_survive_a_drop_and_the_error_shows_the_new_key():
    card = {"g:c": {"rule": "period", "units": ["a", "b", "c"]}}
    rows = [export_rows(card, {"g:c": {"decision": "confirm", "dropped": d}})[0] for d in ([], ["c"])]
    assert check_kinds([("g:c", "parts")], rows[0]) == set()
    with pytest.raises(ValueError, match=f"not a confirmed family: .'g:c'(?s:.*){group_key(['a', 'b'])}: a, b"):
        check_kinds([("g:c", "parts")], rows[1])


def test_export_writes_nothing_when_a_label_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(family_review, "load_groups", lambda _: CARD)
    (tmp_path / "groups").mkdir()
    (tmp_path / "groups" / "g:card.json").write_text(json.dumps(CONFIRMED["g:card"]), encoding="utf-8")
    splits, kinds, out = tmp_path / "s.csv", tmp_path / "k.csv", tmp_path / "out.csv"
    splits.write_text("group_key,part,unit\n", encoding="utf-8")
    argv = ["export", "x", str(tmp_path), "--splits", str(splits), "--kinds", str(kinds), "--out", str(out)]
    assert family_review.main(argv) == 1 and not out.exists()  # no file is an error, not "no labels"
    kinds.write_text("family_key,kind\ng:gone,parts\n", encoding="utf-8")
    assert family_review.main(argv) == 1 and not out.exists()
    kept = group_key(["c1", "c2", "p1", "p2"])
    kinds.write_text(f"family_key,kind\n{kept},parts\n", encoding="utf-8")
    assert family_review.main(argv) == 0 and out.exists()


def test_the_committed_labels_file_loads():
    load_kinds(KINDS_CSV)
