"""Guards on family detection (`src/families.py`).

Each rule finds its own kind of family and nothing else; a period split whose
columns don't overlap is reported as a near miss, not silently dropped or kept;
embedding pairs between programme siblings are counted, not listed.
"""
import numpy as np
import pytest

from src import families as fam


def asset(id_, name, fields=("a", "b", "c"), description=""):
    return {"resource": {"id": id_, "name": name, "description": description,
                         "columns_field_name": list(fields),
                         "columns_datatype": ["Text"] * len(fields)},
            "classification": {"domain_tags": [], "domain_metadata": []}}


def run(assets, **kw):
    inventory = [{"id": a["resource"]["id"], "name": a["resource"]["name"], "role": "candidate",
                  "series_key": "", "category": "Transportation", "data_updated_at": "2026-01-01"}
                 for a in assets]
    return fam.detect(assets, inventory, **kw)


def by_rule(families, rule):
    return [sorted(f["units"]) for f in families if f["rule"] == rule]


def test_form_words_group_one_layer():
    _, families, _ = run([asset("aaaa-0001", "Roadway Maintenance Area"),
                          asset("aaaa-0002", "Roadway Maintenance Area Centroid"),
                          asset("aaaa-0003", "Roadway Maintenance Areas - Deprecated"),
                          asset("aaaa-0004", "Roadway Maintenance Yard Locations")])
    assert by_rule(families, "forms") == [["aaaa-0001", "aaaa-0002", "aaaa-0003"]]


def test_geography_levels_need_two_levels():
    _, families, _ = run([asset("bbbb-0001", "2016 Census - Population by Age (Ward)"),
                          asset("bbbb-0002", "2016 Census - Population by Age (Neighbourhood/Ward)"),
                          asset("bbbb-0003", "2016 Census - Population by Age (Citywide)"),
                          asset("bbbb-0004", "2016 Census - Population by Income (Ward)"),
                          asset("bbbb-0005", "2019 Census - Population by Income (Ward)")])
    # One level in two years is a period split, not geography levels.
    assert by_rule(families, "geography") == [["bbbb-0001", "bbbb-0002", "bbbb-0003"]]
    assert by_rule(families, "period") == [["bbbb-0004", "bbbb-0005"]]


def test_period_split_is_gated_on_column_overlap_and_reported_when_it_fails():
    _, families, summary = run([
        asset("cccc-0001", "Current Parkade Data", fields=("a", "b", "c", "d", "e")),
        asset("cccc-0002", "Historical Parkade Data", fields=("a", "b", "c", "d", "e")),
        asset("cccc-0003", "Street Cleaning Schedule", fields=("a", "b", "c")),
        asset("cccc-0004", "Street Cleaning Schedule (Historical)", fields=("x", "y", "c"))])
    assert by_rule(families, "period") == [["cccc-0001", "cccc-0002"]]
    near = [n for n in summary["near"] if n["rule"] == "period"]
    assert [n["units"] for n in near] == [["cccc-0003", "cccc-0004"]]


def test_replaced_by_needs_the_word_and_a_catalogue_id():
    _, families, summary = run([
        asset("dddd-0001", "Old Layer", description="Deprecated. Use dddd-0002 instead."),
        asset("dddd-0002", "New Layer"),
        asset("dddd-0003", "Other", description="See dddd-0002 for context."),
        asset("dddd-0004", "Gone", description="Replaced by zzzz-9999.")])
    assert by_rule(families, "replaced_by") == [["dddd-0001", "dddd-0002"]]
    assert summary["replaced_by_unresolved_ids"] == [
        {"unit": "dddd-0004", "names": "zzzz-9999", "in_catalogue": False}]


def test_embedding_backstop_skips_pairs_already_grouped_and_programme_siblings():
    assets = [asset("eeee-0001", "Sports Fields"), asset("eeee-0002", "Sports Fields (Polygons)"),
              asset("eeee-0003", "Survey A"), asset("eeee-0004", "Survey B"),
              asset("eeee-0005", "Water Use 2016"), asset("eeee-0006", "Water Use Multi-Year Totals")]
    units = [a["resource"]["id"] for a in assets]
    S = np.eye(6)
    for i, j in ((0, 1), (2, 3), (4, 5)):
        S[i, j] = S[j, i] = 0.99
    _, families, summary = run(assets, embed_sim=S, embed_units=units,
                               programme_of={"eeee-0003": "suffix:x", "eeee-0004": "suffix:x"})
    assert by_rule(families, "embedding") == [["eeee-0005", "eeee-0006"]]
    assert by_rule(families, "forms") == [["eeee-0001", "eeee-0002"]]
    assert summary["embedding_pairs_left_to_programme_fold"] == {"at_or_above_embed_min": 1}
    assert len(summary["units_without_programme_row"]) == 4


def test_embedding_rows_must_match_the_units_both_ways():
    assets = [asset("gggg-0001", "A"), asset("gggg-0002", "B")]
    with pytest.raises(RuntimeError, match="1 rows for no unit"):
        run(assets, embed_sim=np.eye(3), embed_units=["gggg-0001", "gggg-0002", "gone-0003"])


def test_replaced_by_ignores_year_ranges_and_plain_replacement_prose():
    _, families, summary = run([
        asset("hhhh-0001", "Old", description="Deprecated (covered 2009-2014); see hhhh-0002."),
        asset("hhhh-0002", "New"),
        asset("hhhh-0003", "Trees", description="Part of the tree replacement program, see hhhh-0002.")])
    assert by_rule(families, "replaced_by") == [["hhhh-0001", "hhhh-0002"]]
    assert summary["replaced_by_unresolved_ids"] == []


def test_a_unit_in_two_rules_is_listed_in_both_not_merged():
    rows, families, summary = run([
        asset("ffff-0001", "Yard Map - Deprecated", description="Deprecated; see ffff-0002."),
        asset("ffff-0002", "Yard Map")])
    assert sorted(f["rule"] for f in families) == ["forms", "replaced_by"]
    assert summary["rule_overlaps"] == {"forms+replaced_by": 2}
    assert {r["unit"] for r in rows} == {"ffff-0001", "ffff-0002"}
