"""Guards for the row counts (src/row_counts.py). No network: every answer is faked."""
import csv
import json
import urllib.error
import zlib

import pytest

from src import row_counts as rc


def run(datasets, answers, counts=None):
    """`answers`: id -> list of answers in order; an exception is raised. Returns (result, counts, ids asked, saves)."""
    asked, saves, counts = [], [], dict(counts or {})
    answers = {i: list(a) for i, a in answers.items()}

    def fetch(url):
        i = url.split("/resource/")[1][:9]
        asked.append(i)
        a = answers[i].pop(0)
        if isinstance(a, Exception):
            raise a
        return a
    result = rc.update(datasets, counts, fetch, lambda c: saves.append(len(c)), "2026-12-29", sleep=lambda s: None)
    return result, counts, asked, saves


def ids(n):
    return [f"aaaa-{k:04}" for k in range(n)]


def http(code):
    return urllib.error.HTTPError("u", code, "x", {}, None)


def test_only_datasets_whose_data_moved_or_that_have_no_count_are_asked():
    a, b, c = ids(3)
    old = {i: {"id": i, "rows": "5", "counted_on": "2026-12-01", "data_updated_at": "t1"} for i in (a, b)}
    (todo, left, stopped), counts, asked, saves = run({a: "t1", b: "t2", c: "t1"}, {b: [[{"count": "7"}]], c: [[{"count": "0"}]]}, old)
    assert asked == todo == [b, c] and not left and stopped is None
    assert counts[a] == old[a]
    assert counts[b] == {"id": b, "rows": 7, "counted_on": "2026-12-29", "data_updated_at": "t2"}
    assert counts[c]["rows"] == 0  # a real answer
    assert len(saves) == 2  # after every answer, so a stopped run keeps what it has


@pytest.mark.parametrize("bad", [TimeoutError(), http(404), http(500), [], [{}], {"error": True}, [{"count": None}], [{"count": "x"}], json.JSONDecodeError("x", "", 0), EOFError(), zlib.error()])
def test_a_failure_is_tried_once_more_and_never_becomes_a_zero(bad):
    a, b = ids(2)
    old = {a: {"id": a, "rows": "5", "counted_on": "2026-12-01", "data_updated_at": "t1"}}
    (_, left, stopped), counts, asked, _ = run({a: "t2", b: "t1"}, {a: [bad, bad], b: [bad, [{"count": "3"}]]}, old)
    assert asked == [a, b, a, b] and left == [a] and stopped is None
    assert counts[a] == old[a] and counts[b]["rows"] == 3
    (_, left, _), counts, _, _ = run({b: "t1"}, {b: [bad, bad]})
    assert left == [b] and counts == {}


def test_it_stops_at_a_slow_down_and_after_five_failures_in_a_row():
    seven = ids(7)
    (_, left, stopped), counts, asked, _ = run(dict.fromkeys(seven, "t"), {seven[0]: [[{"count": "1"}]], seven[1]: [http(429)]})
    assert "429" in stopped and asked == seven[:2] and left == seven[1:] and list(counts) == seven[:1]
    (_, _, stopped), _, asked, _ = run(dict.fromkeys(seven, "t"), {i: [TimeoutError()] for i in seven})
    assert "in a row" in stopped and asked == seven[:5]


def test_a_second_run_over_the_few_that_failed_before_is_not_an_outage():
    many = ids(200)
    done = {i: {"id": i, "rows": "5", "counted_on": "2026-12-01", "data_updated_at": "t"} for i in many[6:]}
    (todo, left, stopped), _, asked, _ = run(dict.fromkeys(many, "t"), {i: [http(404)] * 2 for i in many[:6]}, done)
    assert stopped is None and left == todo == many[:6] and len(asked) == 12


@pytest.mark.parametrize("failing,code", [(1, 0), (2, 1)])
def test_over_5_percent_of_all_unanswered_is_an_error_and_a_dataset_that_left_loses_its_row(tmp_path, monkeypatch, failing, code):
    all_ids = ids(20)
    snap = {i: {"id": i, "type": "dataset", "data_updated_at": "t"} for i in all_ids} | {"mmmm-0001": {"id": "mmmm-0001", "type": "map", "data_updated_at": "t"}}
    for d in ("2026-12-18", "2026-12-25"):
        (tmp_path / "data/snapshots" / d).mkdir(parents=True)
        (tmp_path / "data/snapshots" / d / "catalog_reduced.json.gz").touch()
    monkeypatch.setattr(rc, "ROOT", tmp_path)
    monkeypatch.setattr(rc, "read_snapshots", lambda root, date: {date: snap if date == "2026-12-25" else {}})
    monkeypatch.setattr(rc.time, "sleep", lambda s: None)
    monkeypatch.setattr(rc, "update", lambda *a, real=rc.update: real(*a, sleep=lambda s: None))

    def fetch(url, token):
        if url.split("/resource/")[1][:9] in all_ids[:failing]:
            raise TimeoutError
        return [{"count": "12"}]
    monkeypatch.setattr(rc, "http_get_json", fetch)
    out = tmp_path / "row_counts.csv"
    rc.write(out, {"gone-0001": {"id": "gone-0001", "rows": 1, "counted_on": "2026-12-01", "data_updated_at": "t"}})
    assert rc.main(["--out", str(out)]) == code
    assert rc.main(["--out", str(out)]) == code  # asking only the failures again gives the same verdict
    rows = list(csv.DictReader(out.open()))
    assert [r["id"] for r in rows] == all_ids[failing:]
    assert rows[0] == {"id": all_ids[failing], "rows": "12", "counted_on": rows[0]["counted_on"], "data_updated_at": "t"}
