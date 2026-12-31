"""Guards on the datasets about Edmonton that other publishers hold: the hand-kept list,
how search adds it to Edmonton's results, and the link check. The model is the fake from
`test_search.py`."""
import datetime
import json
import shutil

import numpy as np
import pytest

from src import mcp_server, outside, records, search
from test_mcp_server import call, catalogue, warm  # noqa: F401  (catalogue is a fixture)
from test_records import asset
from test_search import FakeModel


def entry(**kw):
    return {"id": "eps", "title": "Police reports", "publisher": "Edmonton Police", "description": "Crime.",
            "columns": ["reported_date"], "url": "https://example.org/eps", "terms": "No commercial use",
            "updated": "2026-12-31", "n_datasets": 1, "checked": "2026-12-31", **kw}


@pytest.fixture
def listed(monkeypatch, tmp_path):
    """Write the outside list for a test."""
    path = tmp_path / "datasets.json"
    monkeypatch.setattr(records, "OUTSIDE", path)
    return lambda *entries: path.write_text(json.dumps(entries))


def test_the_committed_list_loads_and_names_whose_each_entry_is():
    rs = records.outside_records()
    assert rs and all(r["source"] == "outside" and r["publisher"] and r["terms"] for r in rs)
    assert all(r["url"].startswith("https://") for r in rs)


@pytest.mark.parametrize("field", ["publisher", "url", "terms"])
def test_an_entry_without_publisher_link_or_terms_stops_the_build(listed, field):
    for nothing in (" ", None):
        listed(entry(**{field: nothing}))
        with pytest.raises(ValueError, match=rf"entry 1 \(eps\): no text in \['{field}'\]"):
            records.outside_records()
    e = entry()
    del e[field]
    listed(e)
    with pytest.raises(ValueError, match=rf"missing or unknown fields \['{field}'\]"):
        records.outside_records()


@pytest.mark.parametrize("bad", [{"columns": None}, {"columns": "date"}, {"n_datasets": None}, {"n_datasets": 0}, {"n_datasets": "5"}])
def test_columns_and_n_datasets_of_the_wrong_kind_stop_the_build(listed, bad):
    listed(entry(**bad))
    with pytest.raises(ValueError, match=next(iter(bad))):
        records.outside_records()


def test_an_id_used_twice_stops_the_build(listed):
    listed(entry(), entry(title="Another"))
    with pytest.raises(ValueError, match="entry 2 .*used twice"):
        records.outside_records()


def test_the_citys_results_keep_their_order_and_scores(listed, monkeypatch, tmp_path):
    """Word weights fitted on the outside texts too would move the City's scores."""
    monkeypatch.setattr(search, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(search, "load_raw", lambda snap: [
        asset(f"c{i}", name=t, description=t) for i, t in enumerate(["Bus stops", "Police stations", "Crime map", "Tree crime"])])
    listed(entry(), entry(id="b", title="Police crime reports", description="Crime crime police"))
    model = FakeModel()
    meta, city = search.build_index("edmonton", tmp_path / "2026-12-25", model, False)
    both_meta, both = search.add_outside(meta, city, model)
    assert both_meta["n_records"] == 4 and both_meta["outside"] == {"n_records": 2}
    for q in ("police crime", "bus", "tree"):
        hits = search.query_hits(q, {"city": city, "both": both}, model, 10)
        assert len(hits["both"]) == 6
        assert [(s, r["id"]) for s, r in hits["both"] if r["source"] == "edmonton"] == [(s, r["id"]) for s, r in hits["city"]]
        assert [s for s, _ in hits["both"]] == sorted((s for s, _ in hits["both"]), reverse=True)


def test_a_word_only_the_outside_list_uses_counts(listed, monkeypatch, tmp_path):
    """With the City's word list, "arson" and "assault" were worth nothing for the police entry."""
    monkeypatch.setattr(search, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(search, "load_raw", lambda snap: [asset("c1")])
    listed(entry(), entry(id="b", description="Arson."))
    model = FakeModel()
    _, both = search.add_outside(*search.build_index("edmonton", tmp_path / "2026-12-25", model, False), model)
    rs, V, tfidf, X = both[4]
    (best, r), (second, _) = search.rank("arson", rs, V, np.zeros(2, np.float32), tfidf, X, 2)
    assert r["id"] == "b" and best > 0 and second == 0


@pytest.fixture
def edmonton(catalogue, listed):  # noqa: F811
    catalogue["edmonton"] = {"2026-12-25": [asset("d1"), asset("d2", name="Fire stations")]}
    listed(entry())
    return catalogue


def test_an_outside_result_says_so_and_a_city_result_is_unchanged(edmonton):
    warm("edmonton")
    err, text = call({"queries": ["police reports"], "sources": "edmonton", "peek": False})
    out = json.loads(text)
    hits = {h["id"]: h for h in out["queries"][0]["hits"]["edmonton"]}
    assert not err and set(hits) == {"d1", "d2", "eps"}
    assert (hits["eps"]["source"], hits["eps"]["publisher"], hits["eps"]["terms"]) == (
        "outside", "Edmonton Police", "No commercial use")
    assert hits["d1"]["source"] == "edmonton" and "terms" not in hits["d1"]


def test_the_command_line_marks_an_outside_result(edmonton, capsys):
    warm("edmonton")
    capsys.readouterr()
    assert search.main(["police reports", "--source", "edmonton"]) == 0
    text = capsys.readouterr().out
    assert "2 records, plus 1 from other publishers" in text
    assert text.count("NOT ON THE CITY'S PORTAL; publisher: Edmonton Police; terms: No commercial use") == 1


def test_an_uncached_list_leaves_the_citys_results_and_says_what_is_missing(edmonton, listed, tmp_path):
    warm("edmonton")
    listed(entry(description="Edited after the last warm run."))
    FakeModel.calls = []
    err, text = call({"queries": ["police"], "sources": "edmonton"})
    out = json.loads(text)
    assert not err and {h["id"] for h in out["queries"][0]["hits"]["edmonton"]} == {"d1", "d2"}
    assert "1 datasets from other publishers have no cached vectors" in out["sources"]["edmonton"]["outside"]["skipped"]
    assert out["sources"]["edmonton"]["outside"]["warm_with"] == mcp_server.WARM.format("edmonton")
    assert FakeModel.calls == []  # the server never embeds

    warm("edmonton")  # and it shows without a restart or a new snapshot
    out = json.loads(call({"queries": ["police"], "sources": "edmonton"})[1])
    assert "eps" in {h["id"] for h in out["queries"][0]["hits"]["edmonton"]}
    assert out["sources"]["edmonton"]["outside"] == {"n_records": 1}


def test_warming_an_edited_list_leaves_the_deployed_one_warm(edmonton, listed):
    """The service reads its own checkout's list; the weekly run warms master's."""
    warm("edmonton")
    listed(entry(description="Edited on master, not deployed yet."))
    warm("edmonton")
    listed(entry())
    out = json.loads(call({"queries": ["police"], "sources": "edmonton"})[1])
    assert out["sources"]["edmonton"]["outside"] == {"n_records": 1}


def test_a_broken_list_costs_the_server_only_its_own_entries(edmonton, listed):
    warm("edmonton")
    listed(entry(terms=""))
    err, text = call({"queries": ["police"], "sources": "edmonton,alberta"})
    out = json.loads(text)
    assert not err and len(out["queries"][0]["hits"]["alberta"]) == 5
    assert {h["id"] for h in out["queries"][0]["hits"]["edmonton"]} == {"d1", "d2"}
    assert "no text in ['terms']" in out["sources"]["edmonton"]["outside"]["skipped"]
    assert "warm_with" not in out["sources"]["edmonton"]["outside"]
    with pytest.raises(ValueError, match="no text"):  # the weekly run stops, so someone hears of it
        warm("edmonton")


def test_an_empty_list_is_edmonton_alone(edmonton, listed):
    listed()
    warm("edmonton")
    out = json.loads(call({"queries": ["police"], "sources": "edmonton"})[1])
    assert out["sources"]["edmonton"]["outside"] == {"n_records": 0}
    assert {h["id"] for h in out["queries"][0]["hits"]["edmonton"]} == {"d1", "d2"}


def test_a_warm_list_does_not_hide_that_edmonton_is_cold(edmonton, tmp_path):
    warm("edmonton")
    shutil.rmtree(tmp_path / "cache/edmonton")
    out = json.loads(call({"queries": ["police"], "sources": "edmonton"})[1])
    assert out["sources"]["edmonton"]["skipped"].startswith("cache cold")
    assert out["queries"][0]["hits"]["edmonton"] == []


def test_the_other_sources_get_no_outside_results(edmonton):
    out = json.loads(call({"queries": ["police"], "sources": "alberta"})[1])
    assert "outside" not in out["sources"]["alberta"]
    assert {h["source"] for h in out["queries"][0]["hits"]["alberta"]} == {"alberta"}


def test_peek_asks_no_portal_for_an_outside_dataset(edmonton, monkeypatch):
    warm("edmonton")
    asked = []
    monkeypatch.setattr(search.urllib.request, "urlopen", lambda url, timeout: asked.append(url) or 1 / 0)
    err, text = call({"queries": ["police"], "sources": "edmonton", "peek": True})
    rows = {h["id"]: h["rows"] for h in json.loads(text)["queries"][0]["hits"]["edmonton"]}
    assert not err and rows["eps"] == "no row API for this source"
    assert len(asked) == 2 and not any("eps" in url for url in asked)


def test_the_check_reports_dead_links_and_old_entries(monkeypatch):
    monkeypatch.setattr(outside, "answers", lambda url: "HTTP 404" if "dead" in url else None)
    today = datetime.date(2027, 6, 1)
    entries = [entry(), entry(id="gone", url="https://example.org/dead"),
               entry(id="old", checked="2026-05-01"), entry(id="noted", note="Also https://example.org/dead2")]
    assert outside.problems(entries, today) == [
        "gone: https://example.org/dead HTTP 404",
        "old: last checked 2026-05-01, 396 days ago",
        "noted: https://example.org/dead2 HTTP 404"]
