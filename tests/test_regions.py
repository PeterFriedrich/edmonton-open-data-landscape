"""Guards for map regions (src/regions.py) and how the site build uses them."""
import json

import numpy as np

from src import regions as rg
from src import site_build as sb


def blobs(n=4, per=10, seed=0):
    rng = np.random.default_rng(seed)
    units, coords = [], {}
    for b in range(n):
        for i in range(per):
            u = f"b{b}u{i}"
            units.append({"unit": u, "name": f"topic{b} thing {i}"})
            coords[u] = (b * 100 + rng.normal(), rng.normal())
    return units, coords


def test_every_unit_with_coordinates_gets_exactly_one_region_and_the_rest_are_reported():
    units, coords = blobs()
    units.append({"unit": "lost", "name": "No coords"})
    assign, cands, missing = rg.run(units, coords, k=4)
    assert missing == ["lost"]
    assert set(assign) == set(coords)
    assert sum(c["size"] for c in cands) == len(coords)
    assert len({c["region"] for c in cands}) == 4


def test_region_ids_carry_over_by_overlap_and_a_changed_region_gets_a_new_id_for_review():
    units, coords = blobs()
    first, _, _ = rg.run(units, coords, k=4)
    # same map next week: every region keeps its id and nothing needs review
    again, cands, _ = rg.run(units, coords, k=4, prev=first, recluster=True)
    assert again == first and not any(c["needs_review"] for c in cands)
    # blob 3 moves onto blob 0: last week's two regions become one, and the k-th region is new
    moved = dict(coords, **{f"b3u{i}": (coords[f"b3u{i}"][0] - 300, coords[f"b3u{i}"][1]) for i in range(10)})
    moved.update({f"new{i}": (500 + i * 0.1, 0.0) for i in range(10)})
    units2 = units + [{"unit": f"new{i}", "name": "fresh"} for i in range(10)]
    third, cands, _ = rg.run(units2, moved, k=4, prev=first, recluster=True)
    assert third["b1u0"] == first["b1u0"] and third["b2u0"] == first["b2u0"]
    fresh = third["new0"]
    assert fresh not in set(first.values())
    review = {c["region"] for c in cands if c["needs_review"]}
    assert fresh in review and first["b1u0"] not in review


def test_a_kept_week_moves_no_unit_between_regions_and_places_new_ones_by_their_neighbours():
    units, coords = blobs()
    first, _, _ = rg.run(units, coords, k=4)
    # the map shifts so that clustering afresh would cut it differently
    moved = dict(coords, **{f"b3u{i}": (coords[f"b3u{i}"][0] - 300, coords[f"b3u{i}"][1]) for i in range(10)})
    moved["new"] = (100.5, 0.0)
    assign, cands, _ = rg.run(units + [{"unit": "new", "name": "fresh"}], moved, k=4, prev=first)
    assert {u: r for u, r in assign.items() if u != "new"} == first
    assert assign["new"] == first["b1u0"]
    assert not any(c["needs_review"] for c in cands)


def test_a_kept_region_swamped_by_new_units_is_flagged_for_review():
    units, coords = blobs()
    first, _, _ = rg.run(units, coords, k=4)
    new = {f"new{i}": (0.1 * i, 0.0) for i in range(15)}
    _, cands, _ = rg.run(units + [{"unit": u, "name": "fresh"} for u in new], dict(coords, **new), k=4, prev=first)
    assert [c["region"] for c in cands if c["needs_review"]] == [first["b0u0"]]


def test_a_reanchored_map_is_clustered_afresh_and_a_normal_week_is_not(monkeypatch, tmp_path):
    units, coords = blobs()
    monkeypatch.setattr(rg, "ROOT", tmp_path)
    epochs = {"2026-01-01": 1, "2026-01-08": 1, "2026-01-15": 2}
    for d, e in epochs.items():
        sim, lay = tmp_path / f"data/processed/similarity/{d}", tmp_path / f"data/layout/{d}"
        sim.mkdir(parents=True), lay.mkdir(parents=True)
        rg.write_csv(sim / "units.csv", units, ["unit", "name"])
        rg.write_csv(lay / "coords.csv", [{"unit": u, "x": x, "y": y} for u, (x, y) in coords.items()], ["unit", "x", "y"])
        (lay / "summary.json").write_text(json.dumps({"epoch": e}))
    seen = []
    real = rg.run
    monkeypatch.setattr(rg, "run", lambda u, c, k, prev, recluster: seen.append(recluster) or real(u, c, k, prev, recluster))
    for d in epochs:
        rg.main([d, "--k", "4", "--out-root", str(tmp_path / "data/regions")])
    assert seen == [False, False, True]


def test_only_named_regions_carry_a_name_and_units_without_a_region_are_reported():
    units = [{"unit": u, "representative_id": u, "name": u, "category": "", "n_members": "1"} for u in "abc"]
    S = np.eye(3)
    coords = {"a": (0, 0), "b": (1, 0), "c": (5, 5)}
    rows, _, dropped = sb.build(units, coords, {}, {}, {}, S, regions={"a": "r1", "b": "r1"})
    assert dropped["no_region"] == ["c"]
    reg = sb.region_rows(rows, {"r1": "Surveys"})
    assert reg == {"r1": {"name": "Surveys", "x": 0.0, "y": 0.0, "size": 2}}
    assert sb.region_rows(rows, {})["r1"]["name"] is None
