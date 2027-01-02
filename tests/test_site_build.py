"""Guards for the M4 site build (src/site_build.py, site/)."""
import json
import re
import subprocess
from pathlib import Path

import numpy as np
import pytest

from src import site_build as sb

ROOT = Path(__file__).resolve().parents[1]


def fixture():
    units = [
        {"unit": "a", "representative_id": "aaaa-0001", "name": "Graffiti Survey - Edmonton Insight Community", "category": "Surveys", "n_members": "1"},
        {"unit": "b", "representative_id": "aaaa-0002", "name": "Golf Survey - Edmonton Insight Community", "category": "Surveys", "n_members": "1"},
        {"unit": "c", "representative_id": "aaaa-0003", "name": "Graffiti Audit", "category": "Environmental", "n_members": "1"},
        {"unit": "Surveys|thing #", "representative_id": "aaaa-0004", "name": "Thing 2020", "category": "", "n_members": "3"},
        {"unit": "nocoords", "representative_id": "aaaa-0005", "name": "No Coords", "category": "", "n_members": "1"},
    ]
    S = np.array([
        [1.0, 0.95, 0.80, 0.10, 0.2],
        [0.95, 1.0, 0.30, 0.20, 0.2],
        [0.80, 0.30, 1.0, 0.40, 0.2],
        [0.10, 0.20, 0.40, 1.0, 0.2],
        [0.2, 0.2, 0.2, 0.2, 1.0],
    ])
    coords = {"a": (0, 0), "b": (1, 0), "c": (0, 1), "Surveys|thing #": (1, 1), "ghost": (2, 2)}
    programmes = {"a": "suffix:edmonton insight community", "b": "suffix:edmonton insight community"}
    return units, coords, programmes, S


def test_siblings_never_appear_as_neighbours_and_are_ranked_apart():
    units, coords, programmes, S = fixture()
    _, panels, _ = sb.build(units, coords, programmes, S, k=10)
    a = panels[sb.unit_key("a")]
    assert [n["key"] for n in a["neighbours"]] == [sb.unit_key("c"), sb.unit_key("Surveys|thing #")]
    assert [n["key"] for n in a["siblings"]] == [sb.unit_key("b")] and a["n_siblings"] == 1


def test_units_missing_an_input_are_reported_not_dropped_silently():
    units, coords, programmes, S = fixture()
    rows, panels, dropped = sb.build(units, coords, programmes, S)
    assert dropped["no_coords"] == ["nocoords"]
    assert dropped["coords_not_in_units"] == ["ghost"]
    assert len(rows) == 4 and set(panels) == {r["key"] for r in rows}
    # a dropped unit never turns up as someone's neighbour either
    assert all(n["key"] != sb.unit_key("nocoords") for p in panels.values() for n in p["neighbours"])


def test_output_records_hold_only_allow_listed_keys():
    units, coords, programmes, S = fixture()
    units[0]["description"] = "SECRET DESCRIPTION TEXT"
    rows, panels, _ = sb.build(units, coords, programmes, S)
    blob = json.dumps([rows, panels])
    assert "SECRET" not in blob
    assert all(set(r) <= set(sb.MAP_KEYS) for r in rows)
    assert all(set(p) <= set(sb.PANEL_KEYS) for p in panels.values())
    with pytest.raises(ValueError):
        sb.only({"key": "x", "description": "y"}, sb.MAP_KEYS)


def test_a_programme_shows_only_a_name_we_gave_it():
    units, coords, programmes, S = fixture()
    programmes["c"] = "purpose:0badc0de"
    rows, _, _ = sb.build(units, coords, programmes, S)
    shown = {r["title"]: r["programme"] for r in rows}
    assert shown["Golf Survey - Edmonton Insight Community"] == "Edmonton Insight Community"
    assert shown["Graffiti Audit"] == sb.UNNAMED_PROGRAMME and shown["Thing 2020"] is None


def test_unit_keys_are_safe_file_names():
    assert re.fullmatch(r"[0-9a-f]{12}", sb.unit_key("Surveys|food council # - edmonton insight community"))


PAGES = sorted((ROOT / "site").rglob("*.html"))


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_every_page_carries_the_licence_attribution_and_the_unofficial_note(page):
    html = page.read_text(encoding="utf-8")
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html))
    assert "Contains information licensed under the Open Government Licence – City of Edmonton" in text
    assert "msh8-if28" in html
    assert "not affiliated with or endorsed by the City of Edmonton" in text
    assert "Some datasets come from other publishers and have their own terms." in text


def test_the_similarity_page_states_the_numbers_its_data_holds_and_no_description():
    """The examples are dated and written by tools/similarity_example.py; the City's descriptions stay out of this repo (DECISIONS 2026-10-02)."""
    script = (ROOT / "site/js/similarity-data.js").read_text(encoding="utf-8")
    data = json.loads(script.split("const DATA = ")[1].rstrip(";\n"))
    assert set(data) == {"date", "examples", "check", "dots"}
    assert all(set(e) == {"at", "id", "tags", "words", "meaning", "shared", "bars", "middle", "vector"} for e in data["examples"])
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", (ROOT / "site/similarity.html").read_text(encoding="utf-8")))
    good = [sum(r[i] for r in data["check"]) for i in range(1, 7)]
    assert f"For {len(data['check'])} datasets" in text and f"By meaning, {good[0]} of {good[1]} were good" in text
    assert f"with {good[2]} of {good[3]}" in text and f"scored {good[4]} of {good[5]}" in text
    assert f"as of {data['date']}" in text and f"leaves {len(data['dots'])} dots" in text
    assert f"{len(data['dots']) * (len(data['dots']) - 1) // 2:,} pairs" in text


def test_no_page_loads_anything_from_another_site():
    assert [p.name for p in PAGES] == ["how.html", "index.html", "similarity.html"]
    for p in (ROOT / "site").rglob("*"):
        if p.suffix not in (".html", ".css", ".js"):
            continue
        text = p.read_text(encoding="utf-8")
        assert "claude.ai" not in text, p.name
        loads = [u for tag in re.findall(r"<(?:link|script|img|iframe|source)\b[^>]*>", text)
                 for u in re.findall(r"""(?:href|src|srcset)=["']([^"']+)""", tag)]
        loads += re.findall(r"""(?:url\(|@import|fetch\(|getJSON\(|import\()\s*["'`]?([^"'`)\s]+)""", text)
        assert not [u for u in loads if re.match(r"(?:https?:)?//", u)], p.name
        if p.suffix != ".js":
            base = p.parent
            assert all((base / u).exists() for u in loads), (p.name, loads)


def run_core(script, dark=False, fault=False):
    """Run `script` after site/js/core.js in node, with the few browser calls it makes on load faked.
    `fault` is the S51 browser: any element's style other than the page's own gives the text colour."""
    root = re.search(r"--k0:\s*(light-dark\([^;]+)", (ROOT / "site/css/map.css").read_text(encoding="utf-8")).group(1)
    fake = f"""
      const props = {{"--k0": {json.dumps(root)}, "--nested": "light-dark(rgb(1, 2, 3), light-dark(red, #abcdef))", "--plain": " #123456 "}};
      const document = {{ documentElement: "root", body: "body", addEventListener() {{}},
        createElement: () => ({{ style: {{}}, remove() {{}} }}) }};
      const matchMedia = (q) => ({{ matches: q.includes("dark") && {json.dumps(dark)}, addEventListener() {{}} }});
      const getComputedStyle = (el) => el === "root" ? {{ getPropertyValue: (v) => props[v] }}
        : {{ color: {json.dumps("rgb(19, 36, 46)" if fault else "")}, fontFamily: "Overpass", getPropertyValue: () => "" }};
    """
    code = fake + (ROOT / "site/js/core.js").read_text(encoding="utf-8") + f"\nconsole.log(JSON.stringify({script}));"
    done = subprocess.run(["node", "-"], input=code, capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@pytest.mark.parametrize("dark,expected", [(False, ["#257de0", "rgb(1, 2, 3)", "#123456"]), (True, ["#338ced", "#abcdef", "#123456"])])
def test_map_colours_come_from_the_pages_settings_not_a_helper_element(dark, expected):
    # S51: read through a helper element, every colour was the text colour and the map turned white.
    assert run_core('["--k0", "--nested", "--plain"].map(css)', dark=dark, fault=True) == expected


def test_the_page_says_so_when_its_copy_is_more_than_3_weeks_old():
    note = lambda now: run_core(f'staleNote("2027-01-01", Date.parse("{now}"))')
    assert note("2027-01-08") == note("2027-01-22T23:00:00Z") == ""
    assert note("2027-01-23") == "This copy hasn’t been updated for 3 weeks."
    assert note("2027-02-20") == "This copy hasn’t been updated for 7 weeks."


def test_search_ranks_titles_then_tags_then_columns_and_says_which():
    u = {"key": "k", "title": "Trees by Ward", "tags": ["urban forest", "parks"]}
    cols = {"k": ["Species Name", "planted_date"]}
    ask = lambda q, columns=cols: run_core(f"match({json.dumps(u)}, {json.dumps(q)}, {json.dumps(columns)})")
    assert ask("") == ask("ward TREE") == {"rank": 0, "why": ""}
    assert ask("forest") == {"rank": 1, "why": "Tag: urban forest"}
    assert ask("trees species") == {"rank": 2, "why": "Column: Species Name"}
    assert ask("planted") == {"rank": 2, "why": "Column: planted_date"}
    assert ask("species planted") is None      # two columns, neither has both words
    u["title"] = "Mayor's Expenses (Semi-Detached) 2015-2017"
    for q in ("mayor's", "mayor’s", "semi-detached", "2015-2017", "2017 expenses"):
        assert ask(q) == {"rank": 0, "why": ""}, q
    u["title"] = "Trees by Ward"
    assert ask("ree") is None                  # a word matches from its start
    assert ask("species", None) is None        # before the column names have loaded
    u["title"] = "Tree Permit"                 # a plural finds the singular, as a whole word only
    assert ask("trees") == ask("Permits TREES") == {"rank": 0, "why": ""}
    assert ask("forests") == {"rank": 1, "why": "Tag: urban forest"}
    u["title"] = "Parking News, Glas, New Bu"
    assert ask("parks") == {"rank": 1, "why": "Tag: parks"}  # not "Parking"
    for q in ("glass", "bus", "permits"):      # "ss" and short words keep their "s"
        assert ask(q) is None, q


def test_the_list_puts_the_most_first_and_the_unknown_last():
    us = [{"n": "none", "downloads": 9}, {"n": "empty", "rows": 0}, {"n": "big", "rows": 1000, "refreshed": "2026-01-31"},
          {"n": "tie", "rows": 20, "downloads": 1, "refreshed": "2026-12-01"}, {"n": "tie, used more", "rows": 20, "downloads": 5}]
    order = lambda key: run_core(f"{json.dumps(us)}.sort(byMost({json.dumps(key)})).map((u) => u.n)")
    assert order("rows") == ["big", "tie, used more", "tie", "empty", "none"]
    assert order("refreshed")[:3] == ["tie", "big", "none"]
    assert order("downloads")[:3] == ["none", "tie, used more", "tie"]


def test_a_dataset_no_dot_stands_for_is_reported():
    rows = [{"id": "aaaa-0001", "ids": ["aaaa-0002"]}]
    snap = {i: {"type": t} for i, t in (("aaaa-0001", "dataset"), ("aaaa-0002", "dataset"), ("lost-0001", "dataset"), ("filt-0001", "filter"))}
    assert sb.without_dot(rows, snap) == ["lost-0001"]


def test_far_share_counts_near_dots_that_are_not_the_most_similar():
    units = [{"unit": u} for u in "abcd"]
    rows = [{"key": sb.unit_key(u), "x": float(x), "y": 0.0} for u, x in zip("abcd", (0, 1, 10, 11))]
    pairs = np.array([[1, .9, .1, .1], [.9, 1, .1, .1], [.1, .1, 1, .9], [.1, .1, .9, 1]])
    assert sb.far_share(rows, units, pairs, n=1) == 0
    pairs[0] = [1, .1, .9, .1]
    assert sb.far_share(rows[::-1], units, pairs, n=1) == .25


def test_a_second_try_at_the_same_weeks_redraw_is_another_map(tmp_path):
    for d, xy in (("2027-04-02", "1,2"), ("2027-04-09", "1,3")):
        (tmp_path / d).mkdir()
        (tmp_path / d / "coords.csv").write_text(xy)
        (tmp_path / d / "summary.json").write_text('{"epoch": 3, "anchor_date": "2027-04-02"}')
    first = sb.redraw(tmp_path, "2027-04-02")
    assert sb.redraw(tmp_path, "2027-04-09") == first  # a warm week continues it
    (tmp_path / "2027-04-02/coords.csv").write_text("5,6")
    assert sb.redraw(tmp_path, "2027-04-02") != first


def test_every_member_of_a_series_keeps_its_own_title_in_the_builds_report():
    units = [{"member_ids": "aaaa-0001;aaaa-0002"}, {"member_ids": "bbbb-0001"}]
    snap = {i: {"name": f"Title {i}"} for i in ("aaaa-0001", "aaaa-0002", "bbbb-0001")}
    assert sb.member_titles(units, snap) == {"aaaa-0001": "Title aaaa-0001", "aaaa-0002": "Title aaaa-0002"}


def test_panels_fit_in_16_shard_files_and_each_unit_is_in_exactly_one():
    panels = {sb.unit_key(f"unit {i}"): {"neighbours": [], "siblings": [], "n_siblings": 0} for i in range(2000)}
    shards = sb.shard(panels)
    assert len(shards) <= 16 and all(len(h) == 1 for h in shards)
    seen = [k for part in shards.values() for k in part]
    assert sorted(seen) == sorted(panels)
    assert all(k[0] == h for h, part in shards.items() for k in part)


def snap(**assets):
    """id -> (download_count, data_updated_at); underscores stand in for the ids' dashes."""
    return {i.replace("_", "-"): {"download_count": n, "data_updated_at": f"{day}T10:00:00.000Z"}
            for i, (n, day) in assets.items()}


def activity_fixture():
    units = [{"unit": "series", "member_ids": "aaaa-0001;aaaa-0002"},
             {"unit": "late", "member_ids": "bbbb-0001"}]
    snaps = {
        "2026-01-02": snap(aaaa_0001=(100, "2020-01-01")),
        "2026-01-09": snap(aaaa_0001=(110, "2020-01-01"), aaaa_0002=(50, "2025-05-05")),
        "2026-01-16": snap(aaaa_0001=(130, "2020-01-01"), aaaa_0002=(55, "2025-05-05"), bbbb_0001=(7, "2026-01-15")),
        "2026-01-23": snap(aaaa_0001=(160, "2020-01-01"), aaaa_0002=(61, "2025-05-05"), bbbb_0001=(9, "2026-01-22")),
    }
    return units, snaps


def test_a_series_counts_its_busiest_member_not_the_sum():
    units, snaps = activity_fixture()
    rows, start, problems = sb.activity(units, snaps, "2026-01-23", weeks=12)
    assert start == "2026-01-02"
    assert rows["series"]["downloads"] == 60  # 160 - 100; the sum would be 71
    assert rows["series"]["refreshed"] == "2025-05-05"
    assert not any(problems.values())


def test_downloads_count_from_the_window_start_not_the_first_snapshot():
    units, snaps = activity_fixture()
    rows, start, _ = sb.activity(units, snaps, "2026-01-23", weeks=2)
    assert start == "2026-01-09"
    assert rows["series"]["downloads"] == 50


def test_first_listed_is_the_first_snapshot_seen_and_none_when_that_is_our_first():
    units, snaps = activity_fixture()
    rows, _, _ = sb.activity(units, snaps, "2026-01-23", weeks=12)
    assert rows["late"] == {"downloads": 2, "refreshed": "2026-01-22", "first_listed": "2026-01-16"}
    assert rows["series"]["first_listed"] is None  # one member joined later; the series isn't new


def test_missing_members_and_falling_counts_are_reported_not_counted():
    units, snaps = activity_fixture()
    del snaps["2026-01-23"]["bbbb-0001"]
    snaps["2026-01-23"]["aaaa-0001"]["download_count"] = 3
    rows, _, problems = sb.activity(units, snaps, "2026-01-23", weeks=12)
    assert problems == {"not_in_snapshot": ["bbbb-0001"], "download_count_fell": ["aaaa-0001"]}
    assert rows["late"]["downloads"] is None and rows["late"]["refreshed"] is None
    assert rows["series"]["downloads"] is None  # the other member's 11 isn't the busiest's


def test_a_dataset_in_its_first_snapshot_has_no_download_gain_yet():
    units, snaps = activity_fixture()
    rows, _, problems = sb.activity(units, snaps, "2026-01-16", weeks=12)
    assert rows["late"] == {"downloads": None, "refreshed": "2026-01-15", "first_listed": "2026-01-16"}
    assert rows["series"]["downloads"] == 30 and not any(problems.values())


def test_snapshots_after_the_build_date_are_ignored_and_a_missing_one_fails():
    snaps = sb.read_snapshots(ROOT / "data/snapshots", "2026-10-10")
    assert sorted(snaps) == ["2026-10-02", "2026-10-10"]
    with pytest.raises(RuntimeError):
        sb.read_snapshots(ROOT / "data/snapshots", "2026-10-11")


def test_activity_reaches_the_map_rows():
    units, coords, programmes, S = fixture()
    act = {"a": {"downloads": 5, "refreshed": "2026-01-01", "first_listed": None}}
    rows, _, _ = sb.build(units, coords, programmes, S, act=act)
    assert rows[0]["downloads"] == 5 and rows[0]["refreshed"] == "2026-01-01" and rows[0]["first_listed"] is None


def details_fixture():
    units = [{"unit": "series", "member_ids": "aaaa-0001;aaaa-0002", "representative_id": "aaaa-0002"},
             {"unit": "bbbb-0001", "member_ids": "bbbb-0001", "representative_id": "bbbb-0001"}]
    snap = {"aaaa-0001": {"columns_datatype": ["MultiPolygon", "Number", "Number"], "domain_tags": ["ward", "census"], "columns_name": ["Ward", "Age", "Catholic School Boundaries"],
                          "columns_field_name": ["ward", "age", ":@computed_region_abcd_1234"]},
            "aaaa-0002": {"columns_datatype": ["Point", "Number"], "domain_tags": ["census", "age"], "columns_name": ["Ward", "Count"], "columns_field_name": ["ward", "count"]},
            "bbbb-0001": {"columns_datatype": ["Text"], "domain_tags": [], "columns_name": ["Name"], "columns_field_name": ["name"]}}
    return units, snap


def test_a_series_carries_every_members_id_tags_and_own_columns_once():
    units, snap = details_fixture()
    f = sb.facts(units, snap)
    assert f["series"] == {"ids": ["aaaa-0001"], "source": None, "geo": ["points", "areas"], "tags": ["ward", "census", "age"], "columns": ["Ward", "Age", "Count"]}
    assert f["bbbb-0001"]["ids"] == [] and f["bbbb-0001"]["geo"] == []


@pytest.mark.parametrize("names, expected", [(["Latitude", "Longitude"], ["points"]), (["Latitude", "Age"], []), (["ward_latitude", "ward_longitude"], [])])
def test_a_plain_latitude_and_longitude_pair_counts_as_points(names, expected):
    units, snap = details_fixture()
    snap["bbbb-0001"] |= {"columns_name": names, "columns_field_name": names, "columns_datatype": ["Number", "Text"]}
    assert sb.facts(units, snap)["bbbb-0001"]["geo"] == expected


def test_a_map_reaches_its_dataset_through_other_maps_and_filters_and_a_lost_one_is_reported():
    units, _ = details_fixture()
    def asset(kind, name, *parents):
        return {"type": kind, "name": name, "parent_fxf": list(parents) or None}
    snap = {"aaaa-0001": asset("dataset", "D1"), "aaaa-0002": asset("dataset", "D2"), "bbbb-0001": asset("dataset", "D3"),
            "ffff-0001": asset("filter", "F", "aaaa-0001"), "cccc-0001": asset("chart", "A chart", "ffff-0001"),
            "mmmm-0001": asset("map", "Z map", "aaaa-0002"), "mmmm-0002": asset("map", "Map of a map", "mmmm-0001", "aaaa-0002"),
            "lost-0001": asset("map", "Parent gone", "gone-0001"), "lost-0002": asset("chart", "No parent"),
            "loop-0001": asset("map", "Loop", "loop-0002"), "loop-0002": asset("filter", "Loop", "loop-0001")}
    views, lost = sb.city_views(units, snap)
    assert lost == ["loop-0001", "lost-0001", "lost-0002"]
    assert views == {"series": [{"id": "mmmm-0002", "title": "Map of a map", "kind": "map"}, {"id": "mmmm-0001", "title": "Z map", "kind": "map"},
                                {"id": "cccc-0001", "title": "A chart", "kind": "chart"}]}


def test_locations_and_the_citys_maps_reach_the_output():
    units, coords, programmes, S = fixture()
    view = {"id": "mmmm-0001", "title": "A map", "kind": "map"}
    rows, panels, _ = sb.build(units, coords, programmes, S, info={"a": {"geo": ["points"]}}, views={"a": [view]})
    assert [r.get("geo") for r in rows] == [["points"], None, None, None]
    assert [panels[r["key"]]["views"] for r in rows] == [[view], [], [], []]


def test_a_dataset_without_a_count_is_reported_and_never_shown_as_empty():
    units, snap = details_fixture()
    for a in snap.values():
        a["data_updated_at"] = "t2"
    def count(rows, moved="t2"):
        return {"rows": rows, "data_updated_at": moved}
    counts = {"aaaa-0001": count("402"), "aaaa-0002": count("385", "t1"), "gone-0001": count("9")}
    assert sb.sizes(units, snap, counts) == ({"series": {"low": 385, "high": 402, "uncounted": 0}}, ["bbbb-0001"], ["aaaa-0002"])
    del counts["aaaa-0002"]
    assert sb.sizes(units, snap, counts | {"bbbb-0001": count("0")}) == (
        {"series": {"low": 402, "high": 402, "uncounted": 1}, "bbbb-0001": {"low": 0, "high": 0, "uncounted": 0}}, ["aaaa-0002"], [])


def test_sizes_reach_the_panels_and_a_dot_takes_its_largest_member():
    units, coords, programmes, S = fixture()
    size, empty = {"low": 1, "high": 2, "uncounted": 0}, {"low": 0, "high": 0, "uncounted": 0}
    partial = {"low": 40, "high": 80, "uncounted": 1}  # the uncounted member may be the largest: no colour
    rows, panels, _ = sb.build(units, coords, programmes, S, rows={"a": size, "b": empty, "c": partial})
    assert [panels[r["key"]]["rows"] for r in rows] == [size, empty, partial, None]
    assert [r.get("rows", "no count") for r in rows] == [2, 0, "no count", "no count"]


OUTSIDE = {"General-Information_Internal-or-External": "Externally Sourced Data"}


@pytest.mark.parametrize("members, expected", [
    ([{"attribution": "EPCOR"}], "EPCOR"),
    ([{"attribution": "The City of Edmonton"}], None),
    ([{"attribution": "Parks and Roads Services"}], None),
    ([{"attribution": "City of Edmonton & Edmonton Public School Board"}], "City of Edmonton & Edmonton Public School Board"),
    ([{"attribution": "City of Edmonton and EPCOR"}], "City of Edmonton and EPCOR"),
    ([{"attribution": "City of Edmonton, Statistics Canada"}], "City of Edmonton, Statistics Canada"),
    ([{"attribution": "City of Edmonton : Mayor's Office"}], None),
    ([{"attribution": "City of Edmonton"}] * 2 + [{"attribution": "driver feedback sign"}] + [{"attribution": None}] * 5, None),
    ([{"attribution": " Statistics Canada "}, {"attribution": ""}], "Statistics Canada"),
    ([{"attribution": None, "custom_fields": OUTSIDE}], "not stated"),
    ([{"attribution": "City of Edmonton", "custom_fields": OUTSIDE}], None),
    ([{"attribution": None, "custom_fields": {}}], None),
])
def test_the_source_shows_only_when_it_is_not_the_city_alone(members, expected):
    assert sb.source(members) == expected


def test_every_member_id_and_its_details_reach_the_output():
    units, coords, programmes, S = fixture()
    info = {"Surveys|thing #": {"ids": ["aaaa-0014", "aaaa-0024"], "source": "EPCOR", "tags": ["thing"], "columns": ["Ward"]}}
    rows, panels, _ = sb.build(units, coords, programmes, S, info=info)
    row = next(r for r in rows if r["title"] == "Thing 2020")
    assert {row["id"], *row["ids"]} == {"aaaa-0004", "aaaa-0014", "aaaa-0024"} and row["tags"] == ["thing"]
    assert row["source"] == "EPCOR" and not any("source" in r for r in rows if r is not row)
    assert panels[row["key"]]["columns"] == ["Ward"]


def test_counterparts_show_on_both_sides_with_the_other_sides_source():
    units, coords, programmes, S = fixture()
    for u in units:
        u["member_ids"] = u["representative_id"]
    units[3]["member_ids"] = "aaaa-0004;aaaa-0014"
    pairs = [{"unit_a": "Surveys|thing #", "source_a": "City of Edmonton", "unit_b": "aaaa-0003", "source_b": "Statistics Canada", "look_for": "Rent"},
             {"unit_a": "zzzz-9999", "source_a": "City of Edmonton", "unit_b": "aaaa-0003", "source_b": "Statistics Canada", "look_for": ""}]
    lists, unknown = sb.counterpart_lists(units, pairs)
    assert unknown == ["zzzz-9999 / aaaa-0003"]
    _, panels, _ = sb.build(units, coords, programmes, S, counterparts=lists)
    series, c = sb.unit_key("Surveys|thing #"), sb.unit_key("c")
    assert panels[series]["counterparts"] == [{"key": c, "source": "Statistics Canada", "look_for": "Rent"}]
    assert panels[c]["counterparts"] == [{"key": series, "source": "City of Edmonton", "look_for": None}]


def test_a_former_dataset_is_listed_with_when_it_was_last_seen_and_what_it_is_now():
    def a(name, kind="dataset"):
        return {"name": name, "type": kind}
    snaps = {"2026-01-02": {"x": a("Old name"), "m": a("Map", "map"), "back": a("Back"), "f": a("Bylaws"), "g": a("Gone")},
             "2026-01-09": {"x": a("New name"), "g": a("Gone", "filter")},
             "2026-01-16": {"back": a("Back"), "f": a("Bylaws", "filter")}}
    assert sb.removed(snaps, "2026-01-16") == {
        "x": {"title": "New name", "last_seen": "2026-01-09", "now": None},
        "f": {"title": "Bylaws", "last_seen": "2026-01-16", "now": "filter"},
        "g": {"title": "Gone", "last_seen": "2026-01-09", "now": None}}


def test_survey_questions_stay_out_of_the_search_columns():
    rows = [{"key": k, "category": c, "title": n} for k, c, n in (
        ("s", "Surveys", "Pets"), ("blank", None, "Waste - Edmonton Insight Community"),
        ("filed", "City Administration", "2012 Budget Consultation Survey - Taxes"),
        ("speed", "Vehicle Speed", "Speed Survey Locations"), ("p", None, "Parks"), ("none", "Census", "Empty"))]
    panels = {r["key"]: {"columns": [] if r["key"] == "none" else ["Age"]} for r in rows}
    assert sb.search_columns(rows, panels) == {"speed": ["Age"], "p": ["Age"]}


def dots(n, x, title, category=None, step=.1):
    return [{"x": x + i * step, "y": 0.0, "title": title, "category": category} for i in range(n)]


def drawn(rows, scope="", pattern="tree"):
    names, left = sb.map_names(rows, [{"scope": scope, "name": "Trees", "pattern": pattern}])
    return [n["name"] for n in names if n["kind"] == "topic"], left


def test_a_topic_is_named_only_where_enough_of_it_sits_together_and_stands_out():
    far = dots(6, 1000, "Other")
    assert drawn(dots(5, 0, "Tree map") + far) == (["Trees"], [])
    assert drawn(dots(4, 0, "Tree map") + far)[0] == []                                          # too few
    assert drawn(dots(6, 0, "Tree map", step=20) + far)[0] == []                                 # scattered
    assert drawn(dots(5, 0, "Tree map") + dots(8, 0, "Bus stops") + far)[0] == []                # 5 of 13 there: outnumbered
    assert drawn(dots(5, 0, "Tree map") + dots(7, 0, "Bus stops") + far)[0] == ["Trees"]         # 5 of 12
    _, left = drawn(dots(4, 0, "Tree map") + far)
    assert left == [{"scope": "", "name": "Trees", "n": 4, "together": 1.0, "pure": 1.0}]


def test_a_topic_name_goes_to_the_half_that_sits_together_not_to_a_tight_clump_elsewhere():
    rows = dots(4, 0, "Tree map") + [{"x": 100 + x, "y": float(y), "title": "Tree map", "category": None}
                                     for x, y in ((0, 0), (5, 0), (-5, 0), (0, 5), (0, -5), (3.5, 3.5))]
    names, _ = sb.map_names(rows, [{"scope": "", "name": "Trees", "pattern": "tree"}])
    assert [n["x"] > 50 for n in names] == [True]


def test_a_topic_only_counts_datasets_in_its_scope():
    rows = dots(5, 0, "Tree survey", "Surveys") + dots(5, 1000, "Tree map", "Parks")
    assert drawn(rows, "Surveys")[0] == ["Trees"]
    names, _ = sb.map_names(rows, [{"scope": "", "name": "Trees", "pattern": "tree"}])
    assert [n["x"] for n in names if n["kind"] == "topic"] == [1000.0]


def test_a_category_is_named_only_where_half_of_it_sits_together():
    rows = dots(5, 0, "a", "Parks") + dots(5, 500, "b", "Roads", step=100) + dots(4, 900, "c", "Pets")
    names, _ = sb.map_names(rows, [])
    assert [(n["name"], n["kind"], n["n"]) for n in names] == [("Parks", "category", 5)]


def test_the_committed_topics_are_usable():
    topics = sb.read_csv(ROOT / "data/topics.csv")
    assert len(topics) >= 40 and len({(t["scope"], t["name"]) for t in topics}) == len(topics)
    for t in topics:
        assert t["scope"] in ("", "Surveys", "Census") and t["name"].strip()
        re.compile(t["pattern"])
        assert t["pattern"] == re.sub(r"[A-Z]", "", t["pattern"]), "titles are lower-cased before matching"


# --- Families (T-55, docs/PLAN_family_dots.md) ---

def reviewed(*rows):
    return [{"family_key": f, "unit": u, "decision": d} for f, u, d in rows]


def on_map(*names, **series):
    return [{"unit": n, "member_ids": n} for n in names] + [{"unit": n, "member_ids": ids} for n, ids in series.items()]


KINDS = [{"family_key": "g:1", "kind": "versions"}, {"family_key": "g:2", "kind": "parts"}]


def test_only_confirmed_families_are_read_and_a_lost_or_lone_member_is_reported():
    rows = reviewed(("g:1", "a", "confirmed"), ("g:1", "b", "confirmed"), ("g:1", "gone", "confirmed"), ("g:1", "c", "dropped"),
                    ("g:2", "d", "confirmed"), ("g:2", "gone too", "confirmed"), ("g:3", "e", "rejected"), ("g:3", "f", "rejected"))
    families, gone, alone = sb.read_families(rows, KINDS, on_map(*"abcdef"))
    assert families == {"g:1": {"kind": "versions", "units": ["a", "b"]}}
    assert gone == ["gone", "gone too"] and alone == ["d"]


@pytest.mark.parametrize("kinds", [KINDS[1:], [{"family_key": "g:1", "kind": "copies"}]])
def test_a_confirmed_family_without_a_known_kind_stops_the_build(kinds):
    with pytest.raises(RuntimeError, match="g:1 has kind"):
        sb.read_families(reviewed(("g:1", "a", "confirmed"), ("g:1", "b", "confirmed")), kinds, on_map("a", "b"))


def test_a_dataset_in_two_families_stops_the_build():
    with pytest.raises(RuntimeError, match="a is in two confirmed families, g:1 and g:2"):
        sb.read_families(reviewed(("g:1", "a", "confirmed"), ("g:2", "a", "confirmed")), KINDS, on_map("a"))


def test_a_member_that_joined_a_series_brings_its_dot_into_the_family_once():
    rows = reviewed(("g:1", "a", "confirmed"), ("g:1", "b", "confirmed"), ("g:1", "c", "confirmed"))
    families, gone, alone = sb.read_families(rows, KINDS, on_map("c", series="a;b;new"))
    assert families == {"g:1": {"kind": "versions", "units": ["series", "c"]}} and not gone and not alone


def test_the_most_downloaded_member_stands_for_the_family_unless_deprecated_and_the_newest_wins_a_tie():
    def row(unit, title, downloads, refreshed):
        return {"key": sb.unit_key(unit), "title": title, "downloads": downloads, "refreshed": refreshed}
    rows = [row("old", "Roads (Deprecated)", 900, "2026-12-01"), row("tie", "Roads 2024", 50, "2024-01-01"),
            row("new", "Roads 2026", 50, "2026-01-01"), row("few", "Roads 2027", 10, "2026-12-30"), row("none", "Roads 1999", None, None)]
    got = sb.family_dots({"g:1": {"kind": "versions", "units": ["old", "none", "few", "tie", "new"]}}, rows)
    assert got == [{"kind": "versions", "dots": [sb.unit_key(u) for u in ("new", "tie", "few", "none", "old")]}]


def test_a_family_leaves_its_members_lists_and_takes_one_line_in_everyone_elses():
    names = ["census", "census by ward", "census survey", "roads 2025", "roads 2026", "trees"]
    units = [{"unit": n, "representative_id": n, "name": n, "category": "", "n_members": "1"} for n in names]
    S = np.array([[1, .9, .8, .5, .6, .4], [.9, 1, .7, .3, .2, .1], [.8, .7, 1, .3, .2, .1],
                  [.5, .3, .3, 1, .9, .2], [.6, .2, .2, .9, 1, .3], [.4, .1, .1, .2, .3, 1]])
    programmes = {"census": "p", "census by ward": "p", "census survey": "p"}
    families = {"g:1": {"kind": "versions", "units": ["census", "census by ward"]}, "g:2": {"kind": "versions", "units": ["roads 2025", "roads 2026"]}}

    def lists(k=2, **more):
        panels = sb.build(units, {n: (0, 0) for n in names}, programmes, S, k=k, families=families, **more)[1]
        return {n: ([x["key"] for x in p["neighbours"]], [x["key"] for x in p["siblings"]], p["n_siblings"]) for n in names for p in [panels[sb.unit_key(n)]]}

    def keys(*units):
        return [sb.unit_key(u) for u in units]
    got = lists()
    # Its best match stands for the other family, and the next match moves up.
    assert got["census"] == (keys("roads 2026", "trees"), keys("census survey"), 1)
    assert got["census survey"][1:] == (keys("census", "census by ward"), 2)
    assert got["roads 2026"][0] == keys("census", "trees")
    # A survey's own list (src/survey_lists.py) follows the same rules, and must still fill the page.
    survey = {"trees": [("roads 2025", .9), ("roads 2026", .8), ("census", .7)]}
    assert lists(survey_lists=survey)["trees"][0] == keys("roads 2025", "census")
    with pytest.raises(RuntimeError, match="only 2 of its survey list"):
        lists(k=3, survey_lists=survey)


def test_the_committed_families_fit_the_committed_dots_and_lists():
    folder = ROOT / "data/site"
    data = json.loads((folder / "map.json").read_text(encoding="utf-8"))
    panels = {k: p for f in (folder / "panels").glob("*.json") for k, p in json.loads(f.read_text(encoding="utf-8")).items()}
    dots = [k for f in data["families"] for k in f["dots"]]
    assert dots and len(dots) == len(set(dots)) and set(dots) <= {u["key"] for u in data["units"]}
    assert all(len(f["dots"]) > 1 and f["kind"] in sb.FAMILY_KINDS for f in data["families"])
    home = {k: i for i, f in enumerate(data["families"]) for k in f["dots"]}
    for key, p in panels.items():
        near = [home[n["key"]] for n in p["neighbours"] if n["key"] in home]
        assert len(p["neighbours"]) == 10 and len(near) == len(set(near)), key
        assert home.get(key, -1) not in near + [home.get(n["key"]) for n in p["siblings"]], key
