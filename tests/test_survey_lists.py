"""Guards for the Insight Community surveys' lists (src/survey_lists.py, and how src/site_build.py uses them)."""
import csv
import json
import os
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from src import site_build as sb
from src import survey_lists as sl

ROOT = Path(__file__).resolve().parents[1]
COPIED = "The Edmonton Insight Community answered {} questions."


def unit(name, category="Surveys"):
    return {"unit": name, "representative_id": name, "name": name, "category": category, "n_members": "1", "member_ids": name}


def catalogue():
    units = [unit("Golf"), unit("Parks"), unit("Park Usage Survey", "Recreation"), unit("Golf Courses", "Recreation"), unit("Trees", "Environment")]
    programmes = {"Golf": sb.INSIGHT, "Parks": sb.INSIGHT}
    S = np.array([[0, .9, .8, .7, .3],
                  [.9, 0, .8, .4, .6],
                  [.8, .8, 0, .2, .2],
                  [.7, .4, .2, 0, .2],
                  [.3, .6, .2, .2, 0]], dtype=np.float32)
    return units, programmes, S


def test_no_survey_is_listed_whatever_its_category():
    units, programmes, S = catalogue()
    got = {}
    for r in sl.lists(units, programmes, S, k=5):
        got.setdefault(r["unit"], []).append(r["neighbour"])
    assert got == {"Golf": ["Golf Courses", "Trees"], "Parks": ["Trees", "Golf Courses"]}


def test_a_renamed_panel_still_builds_so_the_publish_check_can_hold_it(tmp_path):
    units, _, S = catalogue()
    assert sl.lists(units, {}, S, k=5) == []
    (tmp_path / "units.csv").touch()
    assert sb.read_survey_lists(write(tmp_path / "survey_lists.csv", {}), units, {}) == {}


def asset(i, description, tags=()):
    return {"resource": {"id": i, "description": description}, "classification": {"domain_tags": list(tags)}}


def test_copied_sentences_leave_the_text_and_rare_ones_stay():
    names = ["a", "b", "c", "d"]
    raw = [asset(n, COPIED.format(i) + (" Only about golf." if n == "a" else ""), ["z", "y"]) for i, n in enumerate(names)]
    texts = sl.own_texts([unit(n) for n in names], raw, {})
    # The numbers differ, so only a key that ignores them sees four copies.
    assert texts == ["a y z Only about golf.", "b y z", "c y z", "d y z"]
    # Three is still rare, and a sentence one dataset repeats counts once.
    three = [asset(n, COPIED.format(1) + " " + COPIED.format(2)) for n in names[:3]]
    assert all("Insight Community" in t for t in sl.own_texts([unit(n) for n in names[:3]], three, {}))


def test_a_standard_sentence_is_copied_whatever_its_month():
    raw = [asset(n, f"Open from {m} 3-10.") for n, m in zip("abcd", ("March", "May", "June", "July"))]
    assert sl.own_texts([unit(n) for n in "abcd"], raw, {}) == ["a", "b", "c", "d"]


def test_the_panels_name_and_tags_leave_its_surveys_and_nobody_elses():
    names = ["Dog Parks - Edmonton Insight Community", "Survey List - Edmonton Insight Community"]
    raw = [asset(n, "", ["insight community", "Survey", "dogs"]) for n in names]
    assert sl.own_texts([unit(n) for n in names], raw, {names[0]: sb.INSIGHT}) == [
        "Dog Parks dogs", "Survey List - Edmonton Insight Community Survey dogs insight community"]


def asked(i, *columns):
    return {**asset(i, ""), "resource": {"id": i, "description": "", "columns_name": list(columns)}}


def test_a_survey_gains_its_own_questions_and_not_the_shared_ones_or_codes():
    # A background answer four surveys carry, typed four ways, is shared; three is still rare.
    other = ("Other (please specify)", "Other, please specify:", "Other - Please specify", "other please specify 4")
    raw = [asked(n, f"Q9_{o}", f"Q4_Cat{n}Strategy", "ResponseDate", *([f"Q2_Cats_I have seen {n} cats"] if n != "d" else []),
                 *(["Q3_Do you own one?"] if n != "d" else [])) for n, o in zip("abcd", other)]
    # "a" to "c" are one letter apart, so each cat question is its own; "d" keeps nothing but its name.
    texts = sl.own_texts([unit(n) for n in "abcd"], raw, dict.fromkeys("abcd", sb.INSIGHT))
    assert texts == [f"{n} I have seen {n} cats. Do you own one?" for n in "abc"] + ["d"]


def test_only_a_panel_survey_gains_questions():
    raw = [asked("a", "Q1_I own a cat"), asked("b", "Q1_I own a dog")]
    assert sl.own_texts([unit("a"), unit("b")], raw, {"a": sb.INSIGHT}) == ["a I own a cat.", "b"]


def test_questions_are_in_name_order_whatever_the_catalogues_and_stop_at_the_cap():
    columns = [f"Q{i}_{'word ' * 29}{chr(97 + i)}" for i in range(4)]
    one, two = (sl.own_texts([unit("a")], [asked("a", *c)], {"a": sb.INSIGHT})[0] for c in (columns, columns[::-1]))
    assert one == two and len(one.split()) == 1 + 60 and "word b." in one and "word c." not in one


def survey_text(*columns):
    return sl.own_texts([unit("a")], [asked("a", *columns)], {"a": sb.INSIGHT})[0]


def test_question_2_comes_before_question_10():
    assert survey_text("Q10_Third in the list", "Q2_First in the list", "Q2a_Second in the list") == "a First in the list. Second in the list. Third in the list."


def test_a_grid_question_keeps_its_item_and_not_its_short_answer():
    assert survey_text("Q6_Volunteers_Root for Trees_Newsletters", "Q6_Volunteers_Root for Trees_Email") == "a Root for Trees."


def test_columns_about_the_browser_are_not_questions():
    assert survey_text("PluginType_No Detectable Plugin", "Q1_I own a cat") == "a I own a cat."


def test_a_series_gains_the_questions_of_all_its_surveys():
    series = {**unit("a"), "member_ids": "a;b"}
    raw = [asked("a", "Q1"), asked("b", "Q1_I own a cat")]
    assert sl.own_texts([series], raw, {"a": sb.INSIGHT}) == ["a I own a cat."]


def test_a_dataset_close_to_everything_is_marked_down():
    # Column 0 is near all; column 3 is near row 1 only, and slightly less so.
    S = np.array([[0, .80, .80, .80], [.80, 0, .10, .78], [.80, .10, 0, .10], [.80, .78, .10, 0]], dtype=np.float32)
    C = sl.csls(S, k=3)
    assert S[1, 0] > S[1, 3] and C[1, 3] > C[1, 0]


def built(survey_lists, k=2):
    units, programmes, S = catalogue()
    coords = {u["unit"]: (i, i) for i, u in enumerate(units)}
    return sb.build(units, coords, programmes, S, k=k, survey_lists=survey_lists)


LISTS = {"Golf": [("Golf Courses", .5), ("Trees", .1)], "Parks": [("Trees", .4), ("Golf Courses", .2)]}


def test_only_the_surveys_named_in_the_file_change():
    before, after = built(None)[1], built(LISTS)[1]
    mine = {sb.unit_key(u) for u in LISTS}
    assert {k: v for k, v in before.items() if k not in mine} == {k: v for k, v in after.items() if k not in mine}
    golf = sb.unit_key("Golf")
    assert after[golf]["neighbours"] == [{"key": sb.unit_key("Golf Courses"), "score": .5}, {"key": sb.unit_key("Trees"), "score": .1}]
    assert before[golf]["neighbours"] != after[golf]["neighbours"] and before[golf]["siblings"] == after[golf]["siblings"]


def test_a_list_too_short_for_the_page_stops_the_build():
    with pytest.raises(RuntimeError, match="only 2 of its survey list"):
        built(LISTS, k=3)


def write(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=sl.FIELDS)
        w.writeheader()
        w.writerows({"unit": u, "rank": rank, "neighbour": n, "score": s} for u, own in rows.items() for rank, (n, s) in reversed(list(enumerate(own, 1))))
    return path


def test_the_file_is_read_in_rank_order_and_stops_the_build_when_it_does_not_fit(tmp_path):
    units, programmes, _ = catalogue()
    f = tmp_path / "survey_lists.csv"
    (tmp_path / "units.csv").touch()
    with pytest.raises(RuntimeError, match="is missing"):
        sb.read_survey_lists(f, units, programmes)
    assert sb.read_survey_lists(write(f, LISTS), units, programmes) == LISTS
    for bad in ({"Golf": LISTS["Golf"]}, {**LISTS, "Trees": [("Golf", .1)]}, {**LISTS, "Golf": [("Gone", .1)]}):
        with pytest.raises(RuntimeError, match="not from this snapshot"):
            sb.read_survey_lists(write(f, bad), units, programmes)
    write(f, LISTS)
    os.utime(f, (1, 1))
    with pytest.raises(RuntimeError, match="older than units.csv"):
        sb.read_survey_lists(f, units, programmes)


def test_the_committed_lists_name_no_survey_and_the_page_states_their_numbers():
    rows = json.loads((ROOT / "data/site/map.json").read_text(encoding="utf-8"))["units"]
    panels = {k: p for f in (ROOT / "data/site/panels").glob("*.json") for k, p in json.loads(f.read_text(encoding="utf-8")).items()}
    by = {m["key"]: m for m in rows}
    surveys = [m["key"] for m in rows if m["programme"] == sb.PROGRAMME_NAMES[sb.INSIGHT]]
    assert surveys and all(len(panels[k]["neighbours"]) == 10 for k in surveys)
    assert not [by[n["key"]]["title"] for k in surveys for n in panels[k]["neighbours"] if sb.is_survey(by[n["key"]])]
    top = sb.most_repeated(rows, panels)
    count = Counter(n["key"] for k in surveys for n in panels[k]["neighbours"][:5]).most_common(1)[0][1]
    assert top["share"] == round(count / len(surveys), 3)
    assert f'u.programme === "{sb.PROGRAMME_NAMES[sb.INSIGHT]}"' in (ROOT / "site/js/core.js").read_text(encoding="utf-8")
    # The page's figures are dated, so they are held to the data only while it is from that date.
    text = (ROOT / "site/similarity.html").read_text(encoding="utf-8")
    if json.loads((ROOT / "data/site/map.json").read_text(encoding="utf-8"))["date"] == "2026-12-25":
        assert f"“{top['title']}”, is now in {count} of the {len(surveys)}" in text
