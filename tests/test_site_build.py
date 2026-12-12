"""Guards for the M4 site build (src/site_build.py, site/index.html)."""
import json
import re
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
    clusters = {"a": 1, "b": 1, "c": 2}
    programmes = {"a": "suffix:eic", "b": "suffix:eic"}
    return units, coords, clusters, programmes, {"suffix:eic": "Edmonton Insight Community"}, S


def test_siblings_never_appear_as_neighbours_and_are_ranked_apart():
    units, coords, clusters, programmes, labels, S = fixture()
    _, panels, _ = sb.build(units, coords, clusters, programmes, labels, S, k=10)
    a = panels[sb.unit_key("a")]
    assert [n["key"] for n in a["neighbours"]] == [sb.unit_key("c"), sb.unit_key("Surveys|thing #")]
    assert [n["key"] for n in a["siblings"]] == [sb.unit_key("b")] and a["n_siblings"] == 1


def test_units_missing_an_input_are_reported_not_dropped_silently():
    units, coords, clusters, programmes, labels, S = fixture()
    rows, panels, dropped = sb.build(units, coords, clusters, programmes, labels, S)
    assert dropped["no_coords"] == ["nocoords"]
    assert dropped["coords_not_in_units"] == ["ghost"]
    assert sorted(dropped["no_cluster"]) == ["Surveys|thing #", "nocoords"]
    assert len(rows) == 4 and set(panels) == {r["key"] for r in rows}
    # a dropped unit never turns up as someone's neighbour either
    assert all(n["key"] != sb.unit_key("nocoords") for p in panels.values() for n in p["neighbours"])


def test_output_records_hold_only_allow_listed_keys():
    units, coords, clusters, programmes, labels, S = fixture()
    units[0]["description"] = "SECRET DESCRIPTION TEXT"
    rows, panels, _ = sb.build(units, coords, clusters, programmes, labels, S)
    blob = json.dumps([rows, panels])
    assert "SECRET" not in blob
    assert all(set(r) <= set(sb.MAP_KEYS) for r in rows)
    assert all(set(p) <= set(sb.PANEL_KEYS) for p in panels.values())
    with pytest.raises(ValueError):
        sb.only({"key": "x", "description": "y"}, sb.MAP_KEYS)


def test_unit_keys_are_safe_file_names():
    assert re.fullmatch(r"[0-9a-f]{12}", sb.unit_key("Surveys|food council # - edmonton insight community"))


def test_page_carries_the_licence_attribution_and_the_unofficial_note():
    html = (ROOT / "site/index.html").read_text(encoding="utf-8")
    text = re.sub(r"<[^>]+>", "", html)
    assert "Contains information licensed under the Open Government Licence – City of Edmonton." in text
    assert "msh8-if28" in html
    assert "not affiliated with or endorsed by the City of Edmonton" in text


def test_panels_fit_in_16_shard_files_and_each_unit_is_in_exactly_one():
    panels = {sb.unit_key(f"unit {i}"): {"neighbours": [], "siblings": [], "n_siblings": 0} for i in range(2000)}
    shards = sb.shard(panels)
    assert len(shards) <= 16 and all(len(h) == 1 for h in shards)
    seen = [k for part in shards.values() for k in part]
    assert sorted(seen) == sorted(panels)
    assert all(k[0] == h for h, part in shards.items() for k in part)
