"""Guards on the M3c neighbour spot-check (`src/spotcheck.py`).

A neighbour found by both signals is ONE pair carrying both ranks, so a label
counts toward both signals' precision. `unsure` counts as a miss in the headline
precision and is dropped in the second bound (DECISIONS 2026-11-20); the gate is
judged on units outside programmes only and never passes while a pair in its
scope is unlabelled. A label for a pair outside the sample is an error. Extending
with a later signal must keep every existing pair id, so labels stay attached.
"""
import json

import numpy as np
import pytest

from src import spotcheck as sc


def unit(key, category="Transit", members=1):
    return {"unit": key, "name": key.title(), "representative_id": f"id-{key}",
            "category": category, "n_members": str(members)}


def nb(u, signal, rank, v, score=0.5, shared=""):
    return {"unit": u, "signal": signal, "rank": str(rank), "neighbour": v,
            "score": str(score), "shared_fields": shared}


def test_shared_neighbour_is_one_pair_with_both_ranks():
    units = [unit("a", "A"), unit("b", "B"), unit("c", "C")]  # one per category: all sampled
    neighbours = [nb("a", "text", 1, "b"), nb("a", "text", 2, "c"),
                  nb("a", "schema", 1, "b", shared="route_id"), nb("a", "text", 6, "c")]
    pairs = [p for p in sc.build_pairs(units, neighbours, k=5) if p["unit"] == "a"]
    assert len(pairs) == 2
    b = next(p for p in pairs if p["neighbour"] == "b")
    assert (b["text_rank"], b["schema_rank"], b["shared_fields"]) == (1, 1, "route_id")


def test_each_sampled_unit_appears_once_per_stratum():
    units = [unit(f"s{i}", "Surveys") for i in range(5)] + [unit(f"t{i}") for i in range(5)]
    picked = sc.pick_units(units, seed=0)
    keys = [u["unit"] for _, u in picked]
    assert len(keys) == len(set(keys))
    assert sum(1 for s, _ in picked if s == "Surveys") == 2


def pair(pid, u, stratum="category:Transit", **ranks):
    p = {"pair_id": pid, "unit": u, "stratum": stratum,
         "text_rank": "", "schema_rank": "", "embed_rank": ""}
    p.update({f"{k}_rank": v for k, v in ranks.items()})
    return p


def lab(*pv):
    return [{"pair_id": p, "verdict": v} for p, v in pv]


def test_unsure_is_a_miss_in_the_headline_and_dropped_in_the_second_bound():
    pairs = [pair("p001", "a", text=1, schema=1), pair("p002", "a", text=2),
             pair("p003", "a", text=3, schema=2), pair("p004", "a", text=4)]
    out = sc.score(pairs, lab(("p001", "yes"), ("p002", "no"), ("p003", "unsure")), {"a": ""})
    t = out["signals"]["text"]
    assert (t["labelled"], t["yes"], t["no"], t["unsure"], t["unlabelled"]) == (3, 1, 1, 1, 1)
    assert t["precision"] == 0.333 and t["precision_unsure_dropped"] == 0.5
    s = out["signals"]["schema"]
    assert s["precision"] == 0.5 and s["precision_unsure_dropped"] == 1.0
    assert "judged" not in t  # it meant yes + no; removed rather than redefined


def test_a_pair_of_a_unit_with_itself_is_reported_and_not_scored():
    pairs = [pair("p001", "a", text=1), pair("p002", "a", text=2), pair("p003", "a", text=3)]
    pairs[0]["neighbour"], pairs[1]["neighbour"], pairs[2]["neighbour"] = "a", "b", "c"
    out = sc.score(pairs, lab(("p001", "yes"), ("p002", "yes"), ("p003", "no")), {"a": ""})
    assert out["self_pairs_excluded"] == ["p001"]
    assert out["pairs"] == 2 and out["labelled"] == 2
    t = out["signals"]["text"]
    assert (t["yes"], t["no"]) == (1, 1) and t["precision"] == 0.5


def test_a_unit_whose_labels_are_all_unsure_has_no_good_neighbour():
    pairs = [pair("p001", "a", text=1), pair("p002", "a", text=2), pair("p003", "b", text=1)]
    t = sc.score(pairs, lab(("p001", "unsure"), ("p002", "unsure"), ("p003", "yes")),
                 {"a": "", "b": ""})["signals"]["text"]
    assert t["units_with_no_good_neighbour"] == 1 and t["units_all_unsure"] == 1
    assert t["precision_unsure_dropped"] == 1.0


def test_a_partly_labelled_unit_is_not_yet_one_with_no_good_neighbour():
    pairs = [pair("p001", "a", text=1), pair("p002", "a", text=2)]
    t = sc.score(pairs, lab(("p001", "no")), {"a": ""})["signals"]["text"]
    assert (t["units_partly_labelled"], t["units_with_no_good_neighbour"]) == (1, 0)
    t = sc.score(pairs, lab(("p001", "no"), ("p002", "no")), {"a": ""})["signals"]["text"]
    assert (t["units_partly_labelled"], t["units_with_no_good_neighbour"]) == (0, 1)


def test_the_gate_says_no_pairs_when_a_signal_has_none_in_scope():
    pairs = [pair("p001", "a", text=1)]
    out = sc.score(pairs, lab(("p001", "yes")), {"a": ""})
    assert out["outside_programmes"]["schema"]["gate"] == {"status": "no_pairs"}
    assert out["outside_programmes"]["text"]["gate"] == {"status": "pass"}


def test_a_unit_with_no_neighbours_from_a_signal_is_not_a_unit_with_no_good_one():
    pairs = [pair("p001", "a", text=1), pair("p002", "b", text=1, schema=1)]
    s = sc.score(pairs, lab(("p001", "yes"), ("p002", "yes")), {"a": "", "b": ""})["signals"]["schema"]
    assert (s["units"], s["units_with_no_neighbours"], s["units_with_no_good_neighbour"]) == (2, 1, 0)


def gate_case(n_yes, n_miss, n_units_no_good):
    """Units outside programmes: n_units_no_good units with one "no" each, the rest of
    the misses as "unsure" on a unit that also has a yes, and one programme unit with
    only "no" labels, which the gate must not see."""
    pairs, labels, programmes, i = [], [], {"prog": "suffix:x"}, 0

    def add(u, verdict):
        nonlocal i
        i += 1
        pairs.append(pair(f"p{i:03d}", u, text=1))
        labels.append({"pair_id": f"p{i:03d}", "verdict": verdict})
        programmes[u] = programmes.get(u, "")
    for k in range(n_units_no_good):
        add(f"bad{k}", "no")
    for _ in range(n_yes):
        add("good", "yes")
    for _ in range(n_miss - n_units_no_good):
        add("good", "unsure")
    for _ in range(5):
        add("prog", "no")
    programmes["prog"] = "suffix:x"
    return pairs, labels, programmes


@pytest.mark.parametrize("n_yes,n_miss,n_bad,status", [
    (7, 3, 3, "pass"),   # 70% and 3 units: both at the limit
    (69, 31, 3, "fail"),  # 69%
    (8, 4, 4, "fail"),   # 67% and 4 units
    (96, 4, 4, "fail"),  # 96% but 4 units with no good neighbour
])
def test_gate_on_units_outside_programmes_at_70_percent_and_3_units(n_yes, n_miss, n_bad, status):
    pairs, labels, programmes = gate_case(n_yes, n_miss, n_bad)
    out = sc.score(pairs, labels, programmes)
    assert (out["gate"]["min_precision"], out["gate"]["max_units_no_good"]) == (0.70, 3)
    assert out["outside_programmes"]["text"]["gate"]["status"] == status
    assert out["in_programmes"]["text"]["gate"]["status"] == "pending_redraw"
    assert out["in_programmes"]["text"]["no"] == 5


def test_gate_is_incomplete_while_a_pair_in_scope_is_unlabelled():
    pairs, labels, programmes = gate_case(7, 3, 3)
    pairs.append(pair("p999", "good", text=2))
    g = sc.score(pairs, labels, programmes)["outside_programmes"]["text"]["gate"]
    assert g == {"status": "incomplete", "unlabelled": 1}
    pairs, labels, programmes = gate_case(7, 3, 3)
    pairs.append(pair("p999", "prog", text=2))  # unlabelled, but outside the gate's scope
    assert sc.score(pairs, labels, programmes)["outside_programmes"]["text"]["gate"]["status"] == "pass"


def test_by_stratum_pools_the_one_unit_category_strata():
    pairs = [pair("p001", "a", "category:Transit", text=1), pair("p002", "b", "category:Parks", text=1),
             pair("p003", "c", "Surveys", text=1)]
    out = sc.score(pairs, lab(("p001", "yes"), ("p002", "no")), {"a": "", "b": "", "c": "suffix:x"})
    assert set(out["by_stratum"]) == {"category", "Surveys"}
    assert out["by_stratum"]["category"]["text"]["units"] == 2
    assert out["by_stratum"]["category"]["text"]["precision"] == 0.5


def test_a_unit_missing_from_the_programme_assignments_is_an_error():
    with pytest.raises(ValueError):
        sc.score([pair("p001", "a", text=1)], lab(("p001", "yes")), {})


def test_label_outside_sample_is_an_error():
    with pytest.raises(ValueError):
        sc.score([pair("p001", "a", text=1)], lab(("p999", "yes")), {"a": ""})


def test_extend_keeps_pair_ids_and_appends_new_neighbours():
    units = [unit("a", "A"), unit("b", "B"), unit("c", "C"), unit("d", "D")]
    pairs = [p for p in sc.build_pairs(units, [nb("a", "text", 1, "b")], k=5) if p["unit"] == "a"]
    before = [(p["pair_id"], p["neighbour"]) for p in pairs]
    out = sc.extend([dict(p) for p in pairs], units,
                    [nb("a", "embed", 1, "c"), nb("a", "embed", 2, "b"), nb("a", "embed", 6, "d"),
                     nb("z", "embed", 1, "b")], "embed", k=5)
    assert [(p["pair_id"], p["neighbour"]) for p in out[:len(pairs)]] == before
    assert out[0]["embed_rank"] == 2
    new = out[len(pairs):]
    assert [(p["neighbour"], p["embed_rank"], p["text_rank"]) for p in new] == [("c", 1, "")]
    assert new[0]["pair_id"] == f"p{len(pairs) + 1:03d}"
    with pytest.raises(ValueError):
        sc.extend(out, units, [nb("a", "embed", 1, "c")], "embed")


# --- the expected-neighbour probe (DECISIONS 2026-11-27, 2026-12-24) ---------

PROGS = {"u": "", "v": "", "p1": "P", "p2": "P", "p3": "P"}
OTHERS = [f"o{i}" for i in range(12)]


def _rank(unit, *front):
    rest = [x for x in list(PROGS) + OTHERS if x != unit and x not in front]
    return list(front) + rest


def _topic(picks):
    return {u: {"topic": ps or [], "related": [], "none": ps is None} for u, ps in picks.items()}


def test_probe_siblings_leave_the_list_and_are_reported_apart():
    # p2 sits ahead of o0 in the raw list; once siblings are removed o0 is rank 1.
    picks = {"p1": ["p2", "o0"]}
    r = sc.probe_score(_topic(picks), {"m": {"p1": _rank("p1", "p2", "p3", "o0")}}, PROGS, [])["methods"]["m"]["topic"]
    assert r["structure_picks"] == 1
    assert r["in_programmes"]["median_rank"] == 1.0 and r["in_programmes"]["status"] == "pending_redraw"
    assert r["outside_programmes"]["units"] == 0


def test_probe_headline_is_top5_share_outside_programmes_averaged_within_unit_first():
    # u: 3 picks, 1 in top 5 -> 1/3; v: 1 pick in top 5 -> 1. Mean of units = 2/3, not 2/4.
    rank_u = _rank("u", "o0", *OTHERS[1:])           # o0 rank 1, o6 rank 7, o9 rank 10
    rank_v = _rank("v", "o1")
    picks = {"u": ["o0", "o6", "o9"], "v": ["o1"], "p1": ["o0"]}
    r = sc.probe_score(_topic(picks), {"m": {"u": rank_u, "v": rank_v, "p1": _rank("p1", "o0")}},
                       PROGS, [])["methods"]["m"]["topic"]["outside_programmes"]
    assert r["units"] == 2 and r["top5"] == round(2 / 3, 3)
    assert r["top10"] == 1.0
    assert r["median_rank"] == 4.0                    # median of unit medians 7 and 1


def test_probe_self_pick_and_none_are_not_scored():
    picks = {"u": ["u"], "v": None}
    out = sc.probe_score(_topic(picks), {"m": {"u": _rank("u"), "v": _rank("v")}}, PROGS, [])
    assert out["units_none"] == ["v"]
    assert out["methods"]["m"]["topic"]["self_picks"] == 1
    assert out["methods"]["m"]["topic"]["outside_programmes"]["units"] == 0


def test_probe_pick_missing_from_a_ranking_is_an_error():
    with pytest.raises(ValueError, match="not in its ranking"):
        sc.probe_score(_topic({"u": ["zz"]}), {"m": {"u": _rank("u")}}, PROGS, [])


def _fam(key, *units, decision="confirmed"):
    return [{"family_key": key, "unit": u, "decision": decision} for u in units]


def test_probe_confirmed_family_leaves_the_list_and_is_reported_apart():
    # Four relatives fill the front of u's list; without the removal o0 is rank 5, not 1,
    # and o4 is rank 9, outside the top 5.
    reviewed = _fam("g:1", "u", "o8", "o9", "o10", "o11") + _fam("g:2", "v", "o0")
    ranking = {"m": {"u": _rank("u", "o8", "o9", "o10", "o11", "o0", "o1", "o2", "o3", "o4")}}
    r = sc.probe_score(_topic({"u": ["o9", "o0", "o4"]}), ranking, PROGS, reviewed)["methods"]["m"]["topic"]
    assert r["family_picks"] == 1 and r["structure_picks"] == 0
    assert r["outside_programmes"]["top5"] == 1.0
    assert r["outside_programmes"]["median_rank"] == 3.0     # ranks 1 and 5; o9 isn't scored


def test_probe_only_confirmed_family_rows_are_removed():
    # A rejected card and a unit dropped from a confirmed one both stay in the list.
    reviewed = (_fam("g:1", "u", "o0", decision="rejected") + _fam("g:2", "u", "o5")
                + _fam("g:2", "o1", decision="dropped"))
    r = sc.probe_score(_topic({"u": ["o0", "o1"]}), {"m": {"u": _rank("u", "o0", "o1")}},
                       PROGS, reviewed)["methods"]["m"]["topic"]
    assert r["family_picks"] == 0 and r["outside_programmes"]["median_rank"] == 1.5


def test_probe_lists_confirmed_units_the_snapshot_does_not_have():
    out = sc.probe_score(_topic({"u": ["o0"]}), {"m": {"u": _rank("u", "o0")}},
                         PROGS | {o: "" for o in OTHERS}, _fam("g:1", "u", "gone"))
    assert out["family_units_unknown"] == ["gone"]


def test_probe_names_a_unit_whose_picks_are_all_reported_apart():
    # u's only pick is family, so it leaves the headline's unit count; it must be named.
    ranking = {"m": {"u": _rank("u", "o0"), "v": _rank("v", "o1")}}
    r = sc.probe_score(_topic({"u": ["o0"], "v": ["o1"]}), ranking, PROGS, _fam("g:1", "u", "o0"))["methods"]["m"]["topic"]
    assert r["units_all_picks_apart"] == ["u"] and r["outside_programmes"]["units"] == 1


def test_probe_topic_picks_leave_the_list_before_related_picks_are_ranked():
    # Five same-topic picks fill the front; without the removal o5 is rank 6, outside the top 5.
    card = {"topic": ["o0", "o1", "o2", "o3", "o4"], "related": ["o5"]}
    m = sc.probe_score({"u": card}, {"m": {"u": _rank("u", *OTHERS)}}, PROGS, [])["methods"]["m"]
    assert m["related"]["outside_programmes"]["median_rank"] == 1.0
    assert m["related"]["outside_programmes"]["top5"] == 1.0
    assert m["topic"]["outside_programmes"]["median_rank"] == 3.0  # topic picks keep their own ranks


def test_probe_a_topic_picks_family_leaves_the_list_before_related_picks_are_ranked():
    # o0 is the topic pick; its relatives o1-o5 fill the front, so without the removal o6 is rank 6.
    # o7's family was rejected, so o7 stays and o8 is rank 3.
    reviewed = _fam("g:1", "o0", "o1", "o2", "o3", "o4", "o5") + _fam("g:2", "o0", "o7", decision="rejected")
    card = {"topic": ["o0"], "related": ["o6", "o8"]}
    m = sc.probe_score({"u": card}, {"m": {"u": _rank("u", *OTHERS)}}, PROGS, reviewed)["methods"]["m"]
    assert m["related"]["outside_programmes"]["median_rank"] == 2.0  # ranks 1 and 3
    assert m["topic"]["outside_programmes"]["median_rank"] == 1.0


def test_probe_a_related_pick_in_a_topic_picks_family_is_reported_apart():
    card = {"topic": ["o0"], "related": ["o1", "o2"]}
    m = sc.probe_score({"u": card}, {"m": {"u": _rank("u", *OTHERS)}}, PROGS, _fam("g:1", "o0", "o1"))["methods"]["m"]
    assert (m["related"]["topic_family_picks"], m["related"]["family_picks"]) == (1, 0)
    assert m["related"]["outside_programmes"]["median_rank"] == 1.0  # o2; o1 isn't scored
    assert m["topic"]["topic_family_picks"] == 0


def test_probe_an_empty_box_is_not_averaged_and_each_box_counts_its_cards():
    cards = {"u": {"topic": ["o0"], "related": []}, "v": {"topic": ["o11"], "related": ["o1"]}}
    out = sc.probe_score(cards, {"m": {u: _rank(u, *OTHERS) for u in cards}}, PROGS, [])
    assert out["cards"] == {"topic": 2, "related": 1}
    m = out["methods"]["m"]
    assert m["topic"]["outside_programmes"]["top5"] == 0.5
    assert m["related"]["outside_programmes"]["units"] == 1 and m["related"]["outside_programmes"]["top5"] == 1.0


def test_probe_drafts_and_old_picks_are_listed_not_scored():
    cards = {"u": {"topic": ["o0"], "related": ["o1"], "draft": True}, "v": {"picks": ["o1"]}}
    out = sc.probe_score(cards, {"m": {}}, PROGS, [])
    assert out["units_draft"] == ["u"] and out["units_unanswered"] == ["v"]
    assert out["cards"] == {"topic": 0, "related": 0}


def test_probe_related_sibling_and_family_picks_stay_apart():
    cards = {"p1": {"related": ["p2"]}, "u": {"related": ["o0"]}}
    r = sc.probe_score(cards, {"m": {u: _rank(u) for u in cards}}, PROGS, _fam("g:1", "u", "o0"))["methods"]["m"]["related"]
    assert (r["structure_picks"], r["family_picks"], r["units_all_picks_apart"]) == (1, 1, ["p1", "u"])


@pytest.mark.parametrize("card, why", [({"topic": ["o0"], "related": ["o0"]}, "in both boxes"),
                                       ({"topic": ["o0"], "none": True}, "marked none")])
def test_probe_a_card_that_contradicts_itself_is_an_error(card, why):
    with pytest.raises(ValueError, match=why):
        sc.probe_score({"u": card}, {"m": {"u": _rank("u")}}, PROGS, [])


def _probe_files(tmp_path, text, embed):
    """Seven units outside programmes; each matrix row 0 is u0's similarity to every unit."""
    keys = [f"u{i}" for i in range(7)]
    (tmp_path / "units.csv").write_text("unit\n" + "\n".join(keys) + "\n")
    for name, row in (("text", text), ("embed", embed)):
        S = np.zeros((len(row), len(row)))
        S[0] = row
        np.save(tmp_path / f"{name}_sim.npy", S)
    (tmp_path / "assignments.csv").write_text("unit,programme_key\n" + "".join(f"{k},\n" for k in keys))
    (tmp_path / "reviewed.csv").write_text("family_key,rule,unit,decision,decided_at\n")
    (tmp_path / "cards.json").write_text(json.dumps({"u0": {"topic": ["u6"], "related": []}}))
    return ["probe", str(tmp_path / "cards.json"), str(tmp_path),
            "--programmes", str(tmp_path / "assignments.csv"), "--reviewed", str(tmp_path / "reviewed.csv")]


def test_probe_command_ranks_each_method_by_its_own_matrix(tmp_path, capsys):
    # u6 is the closest other unit by text and the farthest by embeddings.
    argv = _probe_files(tmp_path, text=[1, .1, .2, .3, .4, .5, .9], embed=[1, .9, .8, .7, .6, .5, .1])
    assert sc.main(argv) == 0
    m = json.loads(capsys.readouterr().out)["methods"]
    rank = {k: v["topic"]["outside_programmes"]["median_rank"] for k, v in m.items()}
    assert rank == {"text": 1.0, "embed": 6.0}


def test_probe_command_refuses_a_matrix_for_other_units(tmp_path):
    argv = _probe_files(tmp_path, text=[1, .5, .4], embed=[1, .5, .4])
    with pytest.raises(ValueError, match="for 7 units"):
        sc.main(argv)


def test_full_ranking_leaves_the_unit_out_even_when_another_ties_with_it():
    # A near-copy can score 1.0 too, so the unit isn't always first in its own row.
    S = np.array([[.5, .2, .9], [1, 1, 0], [0, 0, 1]])
    assert sc.full_rankings(["a", "b", "c"], S, {"a", "b"}) == {"a": ["c", "b"], "b": ["a", "c"]}


def test_probe_command_refuses_programmes_from_another_snapshot(tmp_path):
    argv = _probe_files(tmp_path, text=[1, .1, .2, .3, .4, .5, .9], embed=[1, .9, .8, .7, .6, .5, .1])
    f = tmp_path / "assignments.csv"
    f.write_text(f.read_text().replace("u3,\n", "newer,\n"))
    with pytest.raises(ValueError, match="same snapshot"):
        sc.main(argv)


def test_two_labels_for_one_pair_are_an_error():
    with pytest.raises(ValueError, match="more than one label.*p001"):
        sc.score([pair("p001", "a", text=1)], lab(("p001", "yes"), ("p001", "no")), {"a": ""})
