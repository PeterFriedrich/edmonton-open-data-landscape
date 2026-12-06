"""Family detection (T-25 step 1): candidate families of units, each with its rule and evidence.

A family is a set of units that publish the same data in another form, for another
geography level or another period, or that the publisher says replace each other.
It is narrower than a programme (`src/programmes.py`): census tables from one
programme are many families. Candidates only; the owner confirms them on a review
page before anything folds. Works on the same units as `src/similarity.py` and writes
`data/processed/families/<date>/`:

- `candidates.csv` one row per (family, unit): rule, family key, unit, name, evidence
- `summary.json`   counts per rule, units covered, overlaps between rules, near misses

Each family comes from ONE rule. Families are never chained or merged across rules;
a unit in families from two rules is listed in both and the overlap is reported.

Rules (metadata only):
- `replaced_by`  a member's description says deprecated/replaced/superseded and names
                 another dataset id in the catalogue. Family = the named unit plus every
                 unit pointing at it.
- `forms`        titles equal once form words drop (polygon, centroid, map, ...).
- `geography`    titles equal once geography levels and numbers drop, with members at
                 two or more levels (Citywide / Ward / Neighbourhood).
- `period`       titles equal once years and period words drop (current, historical, ...),
                 with column overlap reported per family; a family is kept only if
                 its members' columns overlap enough, or have no columns to compare.
- `embedding`    backstop: unit pairs whose embedding cosine is at least EMBED_MIN, that
                 no other rule already put together and that are not siblings in one
                 programme (the programme fold already groups those; they are counted).

    python -m src.families RAW_SNAPSHOT_DIR [--inventory CSV] [--similarity DIR]
                           [--programmes CSV] [--out DIR]
"""
import argparse
import collections
import csv
import gzip
import hashlib
import json
import logging
import re
import sys
from pathlib import Path

import numpy as np

from src.inventory import series_match
from src.similarity import build_units

log = logging.getLogger("families")

ROOT = Path(__file__).resolve().parents[1]
# Socrata ids carry a letter; "2009-2014" is a year range.
ID_RE = re.compile(r"(?<![a-z0-9-])(?=[a-z0-9-]{0,8}[a-z])([a-z0-9]{4}-[a-z0-9]{4})(?![a-z0-9-])")
REPLACED_RE = re.compile(r"deprecat|replaced (?:by|with)|superseded|no longer (?:be )?(?:updated|maintained)"
                         r"|retired|use instead|please use")
FORM_WORDS = {"polygon", "polygons", "centroid", "centroids", "geometry", "spatial", "lens",
              "map", "boundaries", "boundary", "deprecated"}
GEO_WORDS = {"citywide", "ward", "neighbourhood", "neighborhood"}
PERIOD_PHRASES = re.compile(r"\b(?:calendar year|council term)\b")
PERIOD_WORDS = {"current", "historical", "history", "historic", "archive", "archived",
                "previous", "future", "onward", "onwards", "for", "and"}
# Share of the smaller member's columns found in the other (shared / min). Starting
# guess: the Residential Building Permits year split shares 28 of 30.
PERIOD_MIN_OVERLAP = 0.8
EMBED_MIN = 0.97
NEAR_EMBED = (0.93, 0.95)
CANDIDATE_FIELDS = ["family_key", "rule", "n_units", "unit", "name", "evidence"]


def words(name):
    """Lower-case words of a title, punctuation dropped, each word's plural s folded."""
    return series_match(re.sub(r"[^a-z0-9#/' -]+", " ", name.lower()).replace("/", " ").replace("-", " ")).split()


def numbers_out(name):
    return re.sub(r"\d+", "#", name.lower())


def forms_key(name):
    w = [x for x in words(name) if series_match(x) not in {series_match(f) for f in FORM_WORDS}]
    return " ".join(w)


def geography_key(name):
    ws = words(re.sub(r"\bcity[ -]wide\b", "citywide", numbers_out(name)))
    geo = {series_match(g) for g in GEO_WORDS}
    levels = frozenset(x for x in ws if x in geo)
    return " ".join(x for x in ws if x not in geo and x != "#"), levels


def period_key(name):
    s = PERIOD_PHRASES.sub(" ", numbers_out(name))
    drop = {series_match(p) for p in PERIOD_WORDS} | {"#"}
    return " ".join(x for x in words(s) if x not in drop)


def years(u, by_id):
    ys = sorted({y for i in u["member_ids"].split(";")
                 for y in re.findall(r"\b(?:19|20)\d\d\b", by_id[i]["resource"]["name"])})
    return f"({ys[0]}-{ys[-1]})" if len(ys) > 1 else f"({ys[0]})" if ys else ""


def short_hash(s):
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:8]


def overlap(a, b):
    a, b = set(a), set(b)
    if not a or not b:
        return None
    return len(a & b) / min(len(a), len(b))


def detect(raw, inventory, embed_sim=None, embed_units=None, programme_of=None):
    by_id = {a["resource"]["id"]: a for a in raw}
    units = build_units(raw, inventory)
    unit_of = {i: u["unit"] for u in units for i in u["member_ids"].split(";")}
    by_unit = {u["unit"]: u for u in units}
    families, near = [], []

    def add(rule, key_text, members, evidence):
        members = sorted(members)
        families.append({"family_key": f"{rule}:{short_hash(key_text)}", "rule": rule,
                         "label": key_text, "units": members, "evidence": evidence})

    # replaced_by: grouped by the unit that is pointed at.
    pointed = collections.defaultdict(lambda: collections.defaultdict(list))
    unresolved = []
    for u in units:
        for i in u["member_ids"].split(";"):
            desc = (by_id[i]["resource"].get("description") or "").lower()
            if not REPLACED_RE.search(desc):
                continue
            for target in sorted(set(ID_RE.findall(desc)) - {i}):
                if target in unit_of and unit_of[target] != u["unit"]:
                    pointed[unit_of[target]][u["unit"]].append(f"{i} names {target}")
                elif target not in unit_of:
                    unresolved.append({"unit": u["unit"], "names": target,
                                       "in_catalogue": target in by_id})
    for target, sources in sorted(pointed.items()):
        add("replaced_by", target, [target, *sources],
            "; ".join(e for _, es in sorted(sources.items()) for e in es))

    # Title rules: group by key, keep groups of 2+ units.
    groups = {"forms": collections.defaultdict(list), "geography": collections.defaultdict(list),
              "period": collections.defaultdict(list)}
    for u in units:
        fk = forms_key(u["name"])
        if fk:
            groups["forms"][fk].append(u)
        gk, levels = geography_key(u["name"])
        if gk:
            groups["geography"][gk].append((u, levels))
        pk = period_key(u["name"])
        if pk:
            groups["period"][pk].append(u)

    for key, us in sorted(groups["forms"].items()):
        if len(us) < 2:
            continue
        titles = sorted({u["name"] for u in us})
        if len({u["name"].lower() for u in us}) < 2:
            # Same title in two units (different categories): not a form difference.
            near.append({"rule": "forms", "label": key, "why": "identical titles",
                         "units": sorted(u["unit"] for u in us)})
            continue
        add("forms", key, [u["unit"] for u in us], " | ".join(titles))

    for key, pairs in sorted(groups["geography"].items()):
        if len(pairs) < 2:
            continue
        levels = {lv for _, lv in pairs}
        if len(levels) < 2 or not any(levels):
            continue
        # A unit is a series, so show each member's levels and years.
        add("geography", key, [u["unit"] for u, _ in pairs],
            " | ".join(sorted(f"{'+'.join(sorted(lv)) or '(none)'} {years(u, by_id)}" for u, lv in pairs)))

    for key, us in sorted(groups["period"].items()):
        if len(us) < 2 or len({u["name"].lower() for u in us}) < 2:
            continue
        # Geography splits are the geography rule's, not periods.
        if len({geography_key(u["name"])[1] for u in us}) > 1:
            near.append({"rule": "period", "label": key, "units": sorted(u["unit"] for u in us),
                         "why": "members differ in geography level"})
            continue
        ovs = [overlap(a["fields"], b["fields"]) for i, a in enumerate(us) for b in us[i + 1:]]
        known = [o for o in ovs if o is not None]
        ev = (f"column overlap min {min(known):.2f} max {max(known):.2f}" if known
              else "no columns to compare")
        row = {"rule": "period", "label": key, "units": sorted(u["unit"] for u in us), "why": ev}
        if known and min(known) < PERIOD_MIN_OVERLAP:
            near.append(row)
            continue
        add("period", key, [u["unit"] for u in us], ev + " | " + " | ".join(sorted(u["name"] for u in us)))

    # Embedding backstop: pairs not already in one family together.
    together = set()
    for f in families:
        for a in f["units"]:
            for b in f["units"]:
                together.add((a, b))
    embed_counts, same_programme = {}, collections.Counter()
    missing_programme = None
    if programme_of is not None:
        missing_programme = sorted(u for u in by_unit if u not in programme_of)
        if missing_programme:
            log.warning("%d units have no programme row (stale assignments?); their sibling "
                        "pairs are not filtered, e.g. %s", len(missing_programme), missing_programme[:3])
    programme_of = programme_of or {}
    if embed_sim is not None:
        idx = {u: k for k, u in enumerate(embed_units)}
        missing = [u for u in by_unit if u not in idx]
        extra = [u for u in embed_units if u not in by_unit]
        if missing or extra:
            raise RuntimeError(f"embedding rows don't match the units: {len(missing)} units without a row "
                               f"(e.g. {missing[:3]}), {len(extra)} rows for no unit (e.g. {extra[:3]}); "
                               "rebuild the similarity outputs for this snapshot")
        S = np.array(embed_sim, dtype=float)
        n = len(embed_units)
        iu = np.triu_indices(n, 1)
        vals = S[iu]
        for t in (*NEAR_EMBED, EMBED_MIN):
            embed_counts[str(t)] = int((vals >= t).sum())
        for k in np.argsort(-vals):
            if vals[k] < NEAR_EMBED[0]:
                break
            a, b = embed_units[iu[0][k]], embed_units[iu[1][k]]
            if (a, b) in together:
                continue
            if programme_of.get(a) and programme_of.get(a) == programme_of.get(b):
                same_programme["at_or_above_embed_min" if vals[k] >= EMBED_MIN else "near"] += 1
                continue
            row = {"rule": "embedding", "label": f"{a} {b}", "units": sorted([a, b]),
                   "why": f"cosine {vals[k]:.3f}"}
            if vals[k] >= EMBED_MIN:
                add("embedding", f"{min(a, b)} {max(a, b)}", [a, b],
                    f"cosine {vals[k]:.3f} | {by_unit[a]['name']} | {by_unit[b]['name']}")
            else:
                near.append(row)

    rows = []
    for f in families:
        f["n_units"] = len(f["units"])
        for u in f["units"]:
            rows.append({"family_key": f["family_key"], "rule": f["rule"], "n_units": f["n_units"],
                         "unit": u, "name": by_unit[u]["name"], "evidence": f["evidence"]})

    rules_of = collections.defaultdict(set)
    for f in families:
        for u in f["units"]:
            rules_of[u].add(f["rule"])
    overlaps = collections.Counter()
    for rs in rules_of.values():
        rs = sorted(rs)
        for i, a in enumerate(rs):
            for b in rs[i + 1:]:
                overlaps[f"{a}+{b}"] += 1
    summary = {
        "n_units": len(units),
        "families_by_rule": dict(collections.Counter(f["rule"] for f in families)),
        "units_by_rule": {r: len({u for f in families if f["rule"] == r for u in f["units"]})
                          for r in ("replaced_by", "forms", "geography", "period", "embedding")},
        "units_in_any_family": len(rules_of),
        "units_in_several_rules": sum(1 for rs in rules_of.values() if len(rs) > 1),
        "rule_overlaps": dict(overlaps),
        "embedding_pairs_at_or_above": embed_counts,
        "embedding_pairs_left_to_programme_fold": dict(same_programme),
        "units_without_programme_row": missing_programme,
        "replaced_by_unresolved_ids": unresolved,
        "settings": {"period_min_overlap": PERIOD_MIN_OVERLAP, "embed_min": EMBED_MIN,
                     "near_embed_from": NEAR_EMBED[0]},
        "near": near,
    }
    return rows, families, summary


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("raw_dir")
    ap.add_argument("--inventory", help="default: data/processed/inventory/<snapshot date>.csv")
    ap.add_argument("--similarity", help="folder with embed_sim.npy and units.csv; "
                    "default: data/processed/similarity/<snapshot date>; the embedding rule "
                    "is skipped (and logged) when absent")
    ap.add_argument("--programmes", help="programme assignments.csv; default: "
                    "data/processed/programmes/<snapshot date>/assignments.csv")
    ap.add_argument("--out", default=str(ROOT / "data/processed/families"))
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    raw_dir = Path(args.raw_dir)
    inv_path = Path(args.inventory or ROOT / f"data/processed/inventory/{raw_dir.name}.csv")
    with gzip.open(raw_dir / "catalog.json.gz", "rt", encoding="utf-8") as f:
        raw = json.load(f)
    with open(inv_path, newline="", encoding="utf-8") as f:
        inventory = list(csv.DictReader(f))
    sim_dir = Path(args.similarity or ROOT / f"data/processed/similarity/{raw_dir.name}")
    embed_sim = embed_units = None
    if (sim_dir / "embed_sim.npy").exists():
        embed_sim = np.load(sim_dir / "embed_sim.npy")
        with open(sim_dir / "units.csv", newline="", encoding="utf-8") as f:
            embed_units = [r["unit"] for r in csv.DictReader(f)]
    else:
        log.warning("no embed_sim.npy in %s: embedding rule skipped", sim_dir)

    prog_path = Path(args.programmes or ROOT / f"data/processed/programmes/{raw_dir.name}/assignments.csv")
    programme_of = None
    if prog_path.exists():
        with open(prog_path, newline="", encoding="utf-8") as f:
            programme_of = {r["unit"]: r["programme_key"] for r in csv.DictReader(f)}
    else:
        log.warning("no programme assignments at %s: embedding pairs are not filtered by programme", prog_path)

    rows, families, summary = detect(raw, inventory, embed_sim, embed_units, programme_of)
    out = Path(args.out) / raw_dir.name
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "candidates.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CANDIDATE_FIELDS)
        w.writeheader()
        w.writerows(rows)
    summary = {"snapshot": raw_dir.name, **summary}
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    log.info("families path=%s %s", out, json.dumps({k: v for k, v in summary.items()
                                                     if k not in ("near", "replaced_by_unresolved_ids")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
