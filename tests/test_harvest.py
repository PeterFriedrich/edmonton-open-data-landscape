"""Offline guards on the catalogue harvester and the public reduction.

No network: the fetch function is a fake over fixture pages. What they pin:
Socrata pages and caps silently, so a short or shifted listing must fail the
run, not write a smaller snapshot; and the public reduced snapshot must never
carry descriptions (docs/DECISIONS.md, 2026-10-02).
"""
import gzip
import json
import urllib.error

import pytest

from src import harvest as hv
from src import reduce_snapshot as rs


def asset(i, description="Some prose", purpose="Prose purpose"):
    return {
        "resource": {"id": f"id-{i:04d}", "name": f"Asset {i}", "type": "dataset", "provenance": "official",
                     "description": description, "columns_name": ["A"], "columns_field_name": ["a"],
                     "columns_datatype": ["text"], "columns_description": ["col prose"], "parent_fxf": [],
                     "data_updated_at": "2026-09-30T10:38:10.000Z"},
        "classification": {"domain_category": "Transportation", "domain_tags": ["t"],
                           "domain_metadata": [{"key": "Time-Frame_Update-Frequency", "value": "Daily"},
                                               {"key": "General-Information_Purpose", "value": purpose}]},
        "metadata": {"domain": "data.edmonton.ca", "license": "See Terms of Use"},
        "permalink": f"https://data.edmonton.ca/d/id-{i:04d}",
    }


def fake_fetch(assets, reported=None):
    calls = []

    def fetch(url):
        calls.append(url)
        offset = int(url.split("offset=")[1].split("&")[0])
        return {"resultSetSize": len(assets) if reported is None else reported,
                "results": assets[offset:offset + hv.PAGE_SIZE]}
    return fetch, calls


def no_sleep(_):
    pass


def test_harvest_pages_through_whole_listing():
    assets = [asset(i) for i in range(250)]
    fetch, calls = fake_fetch(assets)
    results, stats = hv.harvest(fetch, sleep=no_sleep)
    assert len(results) == 250 and stats["pages"] == 3 and len(calls) == 3
    assert stats["n_unique_ids"] == stats["result_set_size"] == 250


def test_harvest_fails_hard_when_listing_is_short():
    fetch, _ = fake_fetch([asset(i) for i in range(250)], reported=300)
    with pytest.raises(hv.HarvestError, match="250 unique ids, server reports 300"):
        hv.harvest(fetch, sleep=no_sleep)


def test_harvest_fails_when_the_api_reports_nothing():
    # 0 reported, 0 returned: the unique-ids check alone would pass this.
    fetch, _ = fake_fetch([])
    with pytest.raises(hv.HarvestError, match="below the floor of 1"):
        hv.harvest(fetch, sleep=no_sleep)


def test_harvest_fails_below_the_floor():
    fetch, _ = fake_fetch([asset(i) for i in range(150)])
    with pytest.raises(hv.HarvestError, match="only 150 assets, below the floor of 200"):
        hv.harvest(fetch, sleep=no_sleep, min_assets=200)


def test_floor_is_half_the_latest_earlier_snapshot(tmp_path):
    assert hv.asset_floor(tmp_path, "2026-10-02") == 1
    for date, n in [("2026-10-02", 2088), ("2026-10-10", 2090), ("2026-10-23", 10)]:
        (tmp_path / date).mkdir()
        (tmp_path / date / "manifest.json").write_text(json.dumps({"n_unique_ids": n}))
    assert hv.asset_floor(tmp_path, "2026-10-16") == 1045  # 2026-10-10, not the later one


def test_harvest_fails_hard_on_duplicates_from_shifting_pages():
    assets = [asset(i) for i in range(150)]
    assets[120] = asset(5)  # order shifted between pages: one id seen twice, one never
    fetch, _ = fake_fetch(assets)
    with pytest.raises(hv.HarvestError, match="149 unique ids"):
        hv.harvest(fetch, sleep=no_sleep)


def test_pages_ask_for_a_stable_order():
    # Without it Socrata orders by relevance and offset paging can skip an id (issue #26).
    assert "order=dataset_id" in hv.page_url(0, "data.edmonton.ca")


def test_harvest_paces_between_requests():
    slept = []
    fetch, _ = fake_fetch([asset(i) for i in range(250)])
    hv.harvest(fetch, sleep=slept.append)
    assert slept == [hv.PACE_S, hv.PACE_S]


def http_error(code, retry_after=None):
    headers = {"Retry-After": retry_after} if retry_after else {}
    return urllib.error.HTTPError("u", code, "err", headers, None)


def test_retry_honours_retry_after_then_succeeds():
    slept, attempts = [], iter([http_error(429, "30"), {"ok": 1}])

    def fetch(url):
        r = next(attempts)
        if isinstance(r, Exception):
            raise r
        return r
    assert hv.fetch_with_retry(fetch, "u", slept.append) == {"ok": 1}
    assert slept == [30.0]


def test_retry_stops_after_consecutive_failures():
    slept = []

    def fetch(url):
        raise http_error(503)
    with pytest.raises(hv.HarvestError, match="consecutive failures"):
        hv.fetch_with_retry(fetch, "u", slept.append)
    assert len(slept) == hv.MAX_CONSECUTIVE_FAILURES
    assert slept == sorted(slept)  # backs off, never speeds up


def test_client_error_is_not_retried():
    def fetch(url):
        raise http_error(404)
    with pytest.raises(hv.HarvestError, match="HTTP 404"):
        hv.fetch_with_retry(fetch, "u", no_sleep)


def make_raw_snapshot(tmp_path, assets):
    stats = {"n_unique_ids": len(assets)}
    return hv.write_snapshot(tmp_path / "raw", "2026-10-02", assets, {"domain": "data.edmonton.ca", **stats})


def test_write_snapshot_layout_and_no_overwrite(tmp_path):
    snap = make_raw_snapshot(tmp_path, [asset(1)])
    assert sorted(p.name for p in snap.iterdir()) == ["catalog.json.gz", "manifest.json"]
    with pytest.raises(hv.HarvestError, match="refusing to overwrite"):
        make_raw_snapshot(tmp_path, [asset(1)])


def all_keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from all_keys(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from all_keys(v)


def test_reduced_snapshot_carries_no_descriptions(tmp_path):
    raw = make_raw_snapshot(tmp_path, [asset(i, description="SECRET-PROSE", purpose="SECRET-PURPOSE")
                                       for i in range(3)])
    out = rs.reduce_snapshot(raw, tmp_path / "public")
    text = gzip.decompress((out / "catalog_reduced.json.gz").read_bytes()).decode()
    reduced = json.loads(text)
    assert not [k for k in all_keys(reduced) if "description" in k.lower()]
    assert "SECRET" not in text
    assert reduced[0]["custom_fields"] == {"Time-Frame_Update-Frequency": "Daily"}
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["dropped_custom_fields"] == {"General-Information_Purpose": 3}  # dropped, but counted


def test_reduced_snapshot_keeps_every_asset(tmp_path):
    raw = make_raw_snapshot(tmp_path, [asset(i) for i in range(5)])
    manifest = json.loads((raw / "manifest.json").read_text())
    manifest["n_unique_ids"] = 6
    (raw / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(RuntimeError, match="5 reduced assets vs 6"):
        rs.reduce_snapshot(raw, tmp_path / "public")


def test_main_refuses_existing_snapshot_before_any_request(tmp_path, monkeypatch):
    (tmp_path / "2026-10-02").mkdir()

    def no_network(*a, **k):
        raise AssertionError("made a request despite an existing snapshot")
    monkeypatch.setattr(hv, "http_get_json", no_network)
    with pytest.raises(hv.HarvestError, match="refusing to overwrite"):
        hv.main(["--out", str(tmp_path), "--date", "2026-10-02"])


TREE = [{"properties": [{"name": "Demographics", "value": {"enabled": True}},
                        {"name": "Census", "value": {"parent": "Demographics", "enabled": True}}]}]


def run_main(tmp_path, monkeypatch, *argv, tree=TREE):
    urls = []

    def fetch(url, token=None):
        urls.append(url)
        if "view_categories" in url:
            if isinstance(tree, Exception):
                raise tree
            return tree
        return {"resultSetSize": 2, "results": [asset(1), asset(2)]}
    monkeypatch.setattr(hv, "http_get_json", fetch)
    monkeypatch.setattr(hv, "PACE_S", 0)
    hv.main(["--out", str(tmp_path), "--date", "2026-11-17", *argv])
    return urls


def test_default_source_is_edmonton_at_the_snapshot_root(tmp_path, monkeypatch):
    # The weekly cron passes no --source and the private repo's history sits at the root.
    urls = run_main(tmp_path, monkeypatch)
    assert all("domains=data.edmonton.ca" in u or "//data.edmonton.ca/" in u for u in urls)
    assert json.loads((tmp_path / "2026-11-17/manifest.json").read_text())["domain"] == "data.edmonton.ca"


def test_named_source_is_asked_for_and_kept_in_its_own_folder(tmp_path, monkeypatch):
    # An earlier Edmonton snapshot at the root must not set Calgary's floor.
    (tmp_path / "2026-11-13").mkdir()
    (tmp_path / "2026-11-13/manifest.json").write_text(json.dumps({"n_unique_ids": 2095}))
    urls = run_main(tmp_path, monkeypatch, "--source", "calgary")
    assert urls and all("domains=data.calgary.ca" in u or "//data.calgary.ca/" in u for u in urls)
    assert json.loads((tmp_path / "calgary/2026-11-17/manifest.json").read_text())["domain"] == "data.calgary.ca"
    assert not (tmp_path / "2026-11-17").exists()


def test_the_category_tree_is_saved_as_served(tmp_path, monkeypatch):
    run_main(tmp_path, monkeypatch)
    assert json.loads((tmp_path / "2026-11-17/categories.json").read_text()) == TREE


@pytest.mark.parametrize("tree", [http_error(404), ValueError("HTML, not JSON"), [], [{"properties": []}],
                                  [{"properties": [{"name": "Census"}]}], {"error": True},
                                  [{"properties": [{"name": "\ud800", "value": {}}]}]])
def test_a_failed_category_tree_never_costs_the_listing(tmp_path, monkeypatch, tree):
    run_main(tmp_path, monkeypatch, tree=tree)
    assert sorted(p.name for p in (tmp_path / "2026-11-17").iterdir()) == ["catalog.json.gz", "manifest.json"]


def test_a_category_server_asking_for_a_long_wait_does_not_hold_the_listing(tmp_path):
    # The weekly run commits the listing only after this returns, and Calgary's is killed at 15 minutes.
    slept = []

    def fetch(url):
        raise http_error(503, "3600")
    hv.save_category_tree(tmp_path, fetch, "data.edmonton.ca", slept.append)
    assert sum(slept) <= 30 and not list(tmp_path.iterdir())


def test_a_category_fetch_that_recovers_is_saved(tmp_path):
    answers = iter([http_error(503), TREE])

    def fetch(url):
        r = next(answers)
        if isinstance(r, Exception):
            raise r
        return r
    hv.save_category_tree(tmp_path, fetch, "data.edmonton.ca", no_sleep)
    assert [p.name for p in tmp_path.iterdir()] == ["categories.json"]
