"""Guards for the check between a built site and the public one (src/publish_site.py)."""
import datetime as dt
import json
import re
from pathlib import Path

import pytest

from src import publish_site as ps
from src import site_build as sb

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = re.findall(r'key: "(\w+)"', (ROOT / "site/js/how.js").read_text(encoding="utf-8"))
SURVEYS, CENSUS = sb.PROGRAMME_NAMES.values()


def build(folder, date="2027-01-08", redraw="a", edit=None):
    """A built site of 100 dots: 30 surveys, 20 census tables. `edit(units, summary)` changes it."""
    units = [{"key": k, "id": f"id{n:02}", "title": f"Dataset {n}", "ids": [f"more{n}"] if n == 99 else [],
              "programme": SURVEYS if n < 30 else CENSUS if n < 50 else None}
             for n, k in enumerate([f"{n:012x}" for n in range(100 - len(EXAMPLES))] + EXAMPLES)]
    summary = {"redraw": redraw, "member_titles": {"id99": "Dataset 99", "more99": "Member 99"}, "near_dots_not_most_similar": .42,
               "dropped": {w: {"n": 0, "units": []} for w in ps.MISSING + ps.UNKNOWN}}
    names = [{"name": "Transit"}]
    if edit:
        names = edit(units, summary) or names
    (folder / "panels").mkdir(parents=True)
    for f, data in (("map", {"date": date, "units": units}), ("names", names), ("columns", {}), ("summary", summary),
                    ("removed", {"id60": {"title": "Dataset 60", "last_seen": date, "now": "filter"}})):
        (folder / f"{f}.json").write_text(json.dumps(data))
    for h in {u["key"][0] for u in units}:
        (folder / f"panels/{h}.json").write_text(json.dumps({u["key"]: {} for u in units if u["key"][0] == h}))
    (folder / "index.html").write_text("a page")
    (folder / "raw.json").write_text("private")
    return folder


def files(folder):
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()} if folder.exists() else {}


@pytest.fixture
def run(tmp_path):
    into, waiting = tmp_path / "site", tmp_path / "site-next"

    def go(name, accept=False, today=None, date="2027-01-08", **kw):
        built = build(tmp_path / name, date=date, **kw)
        return (*ps.publish(built, into, waiting, accept=accept, today=dt.date.fromisoformat(today or date)), built)
    go.into, go.waiting = into, waiting
    assert go("first", date="2027-01-01")[0] == "published"
    return go


def drop(what, *ids):
    ids = ids or ("abcd-1234",)
    return lambda units, summary: summary["dropped"].update({what: {"n": len(ids), "units": list(ids)}})


def lose(first, n):
    def edit(units, summary):
        del units[first:first + n]
    return edit


def rename_group(units, summary):
    for u in units:
        if u["programme"] == CENSUS:
            u["programme"] = sb.UNNAMED_PROGRAMME


def shrink_group(units, summary):
    for u in units[:2]:
        u["programme"] = None


def test_a_sound_build_replaces_the_data_and_takes_only_the_named_files(run):
    result, report, built = run("next", edit=lose(60, 1))
    assert result == "published", report
    got = files(run.into)
    assert set(got) == {*ps.DATA_FILES, "summary.json", *(f"panels/{p.name}" for p in (built / "panels").iterdir())}
    assert all(body == (built / f).read_bytes() for f, body in got.items())


@pytest.mark.parametrize("edit,says", [
    (drop("no_coords"), "no coords"),
    (drop("coords_not_in_units"), "coords not in units"),
    (drop("dataset_without_dot"), "dataset without dot"),
    (lose(60, 6), "6 of the 100 dots on the site are gone"),
    (rename_group, f"no dataset is in the {CENSUS} group"),
    (shrink_group, f"the {SURVEYS} group fell from 30 to 28"),
])
def test_a_bad_build_leaves_the_data_as_it_was_unless_a_person_accepts_it(run, edit, says):
    before = files(run.into)
    result, report, _ = run("bad", edit=edit)
    assert result == "held" and says in report
    assert files(run.into) == before and not run.waiting.exists()
    result, report, built = run("again", edit=edit, accept=True)
    assert result == "published" and f"in spite of: " in report and says in report
    assert files(run.into)["map.json"] == (built / "map.json").read_bytes()
    # Accepting it holds for the weeks after, too.
    assert run("the week after", date="2027-01-15", edit=edit)[0] == "published"


def test_accepting_one_missing_dataset_does_not_let_the_next_one_through(run):
    assert run("one", edit=drop("no_coords"), accept=True)[0] == "published"
    result, report, _ = run("two", edit=drop("no_coords", "abcd-1234", "wxyz-5678"))
    assert result == "held" and "1 datasets: no coords (wxyz-5678)" in report


def test_the_first_publish_is_checked_too(tmp_path):
    result, _ = ps.publish(build(tmp_path / "b", edit=rename_group), tmp_path / "site", tmp_path / "next")
    assert result == "held" and not (tmp_path / "site").exists()


def test_an_older_build_never_replaces_a_newer_one(run):
    before = files(run.into)
    result, report, _ = run("old", date="2026-12-25")
    assert result == "held" and "older than what the site shows" in report
    assert files(run.into) == before


def test_data_the_pages_cannot_use_is_refused(run, tmp_path):
    before = files(run.into)
    built = build(tmp_path / "torn")
    next((built / "panels").iterdir()).unlink()
    with pytest.raises(RuntimeError):
        ps.publish(built, run.into, run.waiting)
    assert files(run.into) == before


def test_a_redrawn_map_waits_a_week_then_goes_out_unasked(run):
    before = files(run.into)
    result, _, first = run("redrawn", date="2027-04-02", redraw="b")
    assert result == "waiting"
    assert files(run.into) == before
    assert files(run.waiting)["map.json"] == (first / "map.json").read_bytes()
    # A run in between neither publishes it nor restarts the wait.
    assert run("midweek", date="2027-04-05", redraw="b")[0] == "waiting"
    result, _, later = run("next friday", date="2027-04-09", redraw="b")
    assert result == "published" and not run.waiting.exists()
    assert files(run.into)["map.json"] == (later / "map.json").read_bytes()


def test_a_held_build_does_not_end_the_wait_and_another_redraw_restarts_it(run):
    assert run("redrawn", date="2027-04-02", redraw="b")[0] == "waiting"
    assert run("bad", date="2027-04-09", redraw="b", edit=lose(60, 6))[0] == "held"
    assert run.waiting.exists()
    assert run("again", date="2027-04-16", redraw="c")[0] == "waiting"
    assert run("accepted", date="2027-04-17", redraw="c", accept=True)[0] == "published"
    assert not run.waiting.exists()


def test_a_second_try_at_the_same_weeks_redraw_gets_its_own_wait(run):
    before = files(run.into)
    assert run("redrawn", date="2027-04-02", redraw="b")[0] == "waiting"
    result, _, second = run("another seed", date="2027-04-02", today="2027-04-07", redraw="c")
    assert result == "waiting" and files(run.waiting)["map.json"] == (second / "map.json").read_bytes()
    assert run("two days later", date="2027-04-09", redraw="c")[0] == "waiting"
    assert files(run.into) == before
    assert run("its own week later", date="2027-04-16", redraw="c")[0] == "published"


def test_the_report_says_what_a_visitor_would_see_change(run):
    def edit(units, summary):
        units[60]["id"], units[60]["title"] = "new1-0000", "Tree Planting"
        units[61]["title"] = "A better title"
        units[99]["title"] = "Another member of the same series"
        units[99]["ids"] = ["more99", "tab1-2027"]
        summary["member_titles"]["tab1-2027"] = "The 2027 table"
        return [{"name": "Trees"}]
    report = run("next", edit=edit)[1]
    assert "**New datasets: 2**\n- [Tree Planting](https://data.edmonton.ca/d/new1-0000)\n- [The 2027 table](https://data.edmonton.ca/d/tab1-2027)" in report
    assert "**No longer on the map: 1**\n- Dataset 60 (`id60`), now a filter" in report
    assert "**Renamed: 1**\n- Dataset 61 → A better title" in report
    assert "appeared: 1**\n- Trees" in report and "went: 1**\n- Transit" in report
    assert "No datasets added, removed or renamed." in run("same", edit=edit)[1]
    # `more99` and `tab1-2027` leave the series: each under its own title, not the dot's.
    report = run("smaller", edit=lambda units, summary: edit(units, summary) and units[99].update(ids=["more98"]))[1]
    assert "- Member 99 (`more99`)" in report and "- The 2027 table (`tab1-2027`)" in report


def test_a_series_member_without_a_known_title_is_not_reported_as_renamed(run):
    def edit(units, summary):
        del summary["member_titles"]["more99"]
    assert "No datasets added, removed or renamed." in run("unknown", edit=edit)[1]
    assert "No datasets added, removed or renamed." in run("known again")[1]


def test_a_long_list_says_how_many_it_leaves_out(run):
    def edit(units, summary):
        for u in units[50:65]:
            u["title"] += "!"
    report = run("next", edit=edit)[1]
    assert "**Renamed: 15**" in report and report.count("→") == 10 and "- and 5 more" in report


def test_a_report_line_the_published_build_did_not_have_yet_counts_as_new(run):
    path = run.into / "summary.json"
    old = json.loads(path.read_text())
    del old["dropped"]["view_without_dataset"]
    path.write_text(json.dumps(old))
    result, report, _ = run("next", edit=drop("view_without_dataset"))
    assert result == "published" and "view without dataset (abcd-1234)" in report


def test_a_dataset_that_left_its_family_is_named_in_the_report(run):
    def edit(units, summary):
        drop("family_member_gone", "abcd-1234")(units, summary)
        drop("alone_in_family", "efgh-5678")(units, summary)
    result, report, _ = run("next", edit=edit)
    assert result == "published" and "family member gone (abcd-1234)" in report and "alone in family (efgh-5678)" in report


def test_an_oddity_is_published_and_reported_once(run):
    def edit(units, summary):
        summary["near_dots_not_most_similar"] = .6
        drop("download_count_fell")(units, summary)
    result, report, _ = run("odd", edit=edit)
    assert result == "published" and "is now 60%" in report and "download count fell (abcd-1234)" in report
    assert "Look at" not in run("odd again", edit=edit)[1]


def test_survey_lists_drifting_back_to_one_dataset_are_reported_once(run):
    def repeat(share):
        return lambda units, summary: summary.update(most_repeated_in_survey_lists={"title": "Trees", "share": share})
    assert "Look at" not in run("usual", edit=repeat(ps.MAX_REPEAT))[1]
    result, report, _ = run("drifted", edit=repeat(.31))
    assert result == "published" and "Look at: Trees is in 31% of" in report
    assert "Look at" not in run("still", edit=repeat(.7))[1]


def test_held_exits_1_and_the_report_mentions_nobody(tmp_path, capsys):
    def edit(units, summary):
        units[70]["title"] = "Ask @someone"
    first, bad = build(tmp_path / "a"), build(tmp_path / "b", edit=rename_group)
    where = ["--into", str(tmp_path / "site"), "--waiting", str(tmp_path / "next"), "--report", str(tmp_path / "r.md")]
    assert ps.main([str(first), *where]) == 0
    assert ps.main([str(build(tmp_path / "c", edit=edit)), *where]) == 0
    assert "Ask @\u200bsomeone" in (tmp_path / "r.md").read_text(encoding="utf-8")
    assert ps.main([str(bad), *where]) == 1
    assert capsys.readouterr().out.splitlines()[-3].startswith("held: ")


def fields(folder):
    """Every field name the data uses, file by file."""
    def read(f):
        return json.loads((folder / f).read_text(encoding="utf-8"))
    def keys(name):
        return {k for p in panels for item in p[name] for k in item}
    panels = [p for f in (folder / "panels").glob("*.json") for p in read(f"panels/{f.name}").values()]
    return {"map.json": set(read("map.json")), "map.json units": {k for u in read("map.json")["units"] for k in u},
            "families": {k for f in read("map.json")["families"] for k in f},
            "names.json": {k for n in read("names.json") for k in n}, "removed.json": {k for r in read("removed.json").values() for k in r},
            "panels": {k for p in panels for k in p}, "neighbours": keys("neighbours") | keys("siblings"),
            # No approved pair on the map means no names to check.
            "counterparts": keys("counterparts") or set(sb.COUNTERPART_KEYS), "views": keys("views"),
            "rows": {k for p in panels if p.get("rows") for k in p["rows"]},
            "summary.json": {"redraw", "member_titles"} & set(read("summary.json"))}


@pytest.mark.parametrize("folder", ["data/site", "data/site-next"])
def test_the_committed_data_fits_the_pages_and_the_current_build(tmp_path, folder):
    """A change to the build's fields must rebuild data/site/ in the same pull request, or the live site breaks until Friday."""
    data = ROOT / folder
    if folder == "data/site-next" and not data.exists():
        pytest.skip("no redrawn map is waiting")
    ps.assemble(ROOT / "site", data, tmp_path / "out")
    assert fields(data) == {"map.json": {"date", "downloads_from", "history_from", "families", "units"}, "map.json units": set(sb.MAP_KEYS), "families": set(sb.FAMILY_KEYS),
                            "names.json": set(sb.NAME_KEYS), "removed.json": set(sb.REMOVED_KEYS), "panels": set(sb.PANEL_KEYS),
                            "neighbours": set(sb.NEIGHBOUR_KEYS), "counterparts": set(sb.COUNTERPART_KEYS), "views": set(sb.VIEW_KEYS), "rows": set(sb.ROW_KEYS),
                            "summary.json": {"redraw", "member_titles"}}
