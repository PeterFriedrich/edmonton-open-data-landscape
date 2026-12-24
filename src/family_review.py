"""Family review (T-25 steps 2-3): the review page's data, and the owner's decisions back out.

The page reviews GROUPS, not single rule cards (owner, 2026-12-10): every candidate
family and near miss from `src/families.py` output is a link, and links that share a
unit merge into one group (connected components), so a layer found by three rules is
one card. The generator still keeps each rule's families apart; merging happens here,
for review only, and a wrong link is undone by dropping the member on the card.
Groups where every link is an embedding pair or a near miss are marked possible.
Titles and evidence only, no descriptions; the file goes to the page, never into git.

`page` builds `families.json` for the review artifact. `export` turns the page's store
(collection `groups`, one document per decided group, saved with ArtifactData `list` +
`out_dir`) into `data/families/reviewed.csv`, one row per (group, unit): confirmed,
dropped or rejected. A group's key hashes its sorted units, so it holds across reruns
while membership holds; a decision on a group that no longer exists is refused. It refuses, rather than
skips, a store document it cannot place: an unknown family key, a dropped unit that
is not a member, an unknown decision, or a confirmed family left with fewer than two
members. Families with no decision yet are counted, not written.

A confirmed card can hold several families: `data/families/splits.csv` (committed,
`group_key,part,unit`) names the part each kept unit belongs to, and each part is written
as its own family. It is a file, not a store field, because the page replaces a card's
whole document on every click. A split that doesn't place every kept unit exactly once,
in parts of two or more, is refused; a unit that stands alone is dropped on the page.
A split may also name a unit dropped on another confirmed card, which moves it: the unit
keeps its `dropped` row under its own card and gets a `confirmed` row in the new family.

`data/families/kinds.csv` (committed, `family_key,kind`) labels a confirmed family
`versions` (the same data again, one is usually enough) or `parts` (pieces of a set,
you want them all). A confirmed family's key hashes the units it keeps, so any split,
drop or move changes it (dropped and rejected rows stay under the card's key):
`export` refuses a label whose key is no longer a confirmed family, and counts the
confirmed families with no label. Labels are not copied into `reviewed.csv`.

    python -m src.family_review page FAMILIES_DIR UNITS_CSV OUT_JSON
    python -m src.family_review export FAMILIES_DIR STORE_DIR [--splits CSV] [--kinds CSV] [--out CSV]
"""
import argparse
import csv
import json
import logging
import pathlib
import sys
from collections import Counter

from src.families import short_hash

log = logging.getLogger("family_review")

RULE_ORDER = ["replaced_by", "forms", "geography", "period", "embedding"]
POSSIBLE_RULES = {"embedding"}
DECISIONS = {"confirm", "reject"}
REVIEWED_FIELDS = ["family_key", "rule", "unit", "decision", "decided_at"]
DEFAULT_OUT = pathlib.Path(__file__).resolve().parents[1] / "data" / "families" / "reviewed.csv"
SPLITS = DEFAULT_OUT.with_name("splits.csv")
KINDS_CSV = DEFAULT_OUT.with_name("kinds.csv")
KINDS = {"versions", "parts"}


def near_key(item):
    return f"near:{item['rule']}:{short_hash('|'.join(sorted(item['units'])))}"


def load_families(families_dir):
    """All reviewable families, candidates then near misses: {key: {rule, near, units, evidence}}."""
    d = pathlib.Path(families_dir)
    fams = {}
    for r in csv.DictReader(open(d / "candidates.csv", encoding="utf-8")):
        f = fams.setdefault(r["family_key"], {"rule": r["rule"], "near": False, "units": [], "evidence": {}})
        f["units"].append(r["unit"])
        f["evidence"][r["unit"]] = r["evidence"]
    for item in json.load(open(d / "summary.json", encoding="utf-8"))["near"]:
        k = near_key(item)
        if k in fams:
            raise ValueError(f"two near misses share key {k}")
        fams[k] = {"rule": item["rule"], "near": True, "units": sorted(item["units"]),
                   "evidence": {}, "why": item["why"], "label": item["label"]}
    return fams


def group_key(units):
    return f"g:{short_hash('|'.join(sorted(units)))}"


def group_families(fams):
    """Merge families that share a unit: {group key: {rule, units, links: [family keys]}}.

    `rule` joins the rules found in the group (RULE_ORDER), so reviewed.csv says how it
    was found. Every unit of every family lands in exactly one group."""
    parent = {}

    def root(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for f in fams.values():
        for u in f["units"][1:]:
            parent[root(u)] = root(f["units"][0])
        root(f["units"][0])
    members = {}
    for u in parent:
        members.setdefault(root(u), []).append(u)
    links = {}
    for k, f in fams.items():
        links.setdefault(root(f["units"][0]), []).append(k)
    groups = {}
    for r, us in members.items():
        us = sorted(us)
        ks = sorted(links[r])
        rules = sorted({fams[k]["rule"] for k in ks}, key=RULE_ORDER.index)
        groups[group_key(us)] = {
            "rule": "+".join(rules), "units": us, "links": ks,
            "possible": all(fams[k]["near"] or fams[k]["rule"] in POSSIBLE_RULES for k in ks)}
    return groups


def load_groups(families_dir):
    return group_families(load_families(families_dir))


def page_data(families_dir, units_csv):
    units = {u["unit"]: u for u in csv.DictReader(open(units_csv, encoding="utf-8"))}
    fams = load_families(families_dir)
    out = []
    for k, g in group_families(fams).items():
        missing = [u for u in g["units"] if u not in units]
        if missing:
            raise ValueError(f"{k}: units not in {units_csv}: {missing}")
        links = []
        for fk in g["links"]:
            f = fams[fk]
            ev = sorted(set(f["evidence"].values()))
            links.append({"r": f["rule"], "p": f["near"] or f["rule"] in POSSIBLE_RULES,
                          "w": f.get("why") or "; ".join(ev),
                          "u": sorted(f["units"], key=lambda u: units[u]["name"].lower())})
        links.sort(key=lambda l: (l["p"], RULE_ORDER.index(l["r"])))
        out.append({
            "k": k, "rs": g["rule"].split("+"), "possible": g["possible"], "l": links,
            "m": [{"u": u, "id": units[u]["representative_id"], "n": units[u]["name"],
                   "c": units[u]["category"], "s": int(units[u]["n_members"])}
                  for u in sorted(g["units"], key=lambda u: units[u]["name"].lower())],
        })
    out.sort(key=lambda e: (e["possible"], -len(e["m"]), e["m"][0]["n"].lower()))
    return out


def load_store(store_dir):
    """{doc_id: data} from ArtifactData's out_dir layout (`<dir>/groups/<id>.json` or `<dir>/<id>.json`)."""
    d = pathlib.Path(store_dir)
    if (d / "groups").is_dir():
        d = d / "groups"
    return {p.stem: json.load(open(p, encoding="utf-8")) for p in sorted(d.glob("*.json"))}


def load_splits(path):
    """{group key: [(part, unit), ...]}. A missing file is an error: read as "no splits",
    it would fold every split card back into one family without a word."""
    out = {}
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            out.setdefault(r["group_key"], []).append((r["part"], r["unit"]))
    return out


def split_problems(pairs, kept):
    """What stops `pairs` from placing each kept or moved-in unit in exactly one part of two or more."""
    units, parts = [u for _, u in pairs], {}
    for part, u in pairs:
        parts.setdefault(part, set()).add(u)
    out = [(sorted(set(units) - set(kept)), "split units not dropped on another card and not kept on the card"),
           (sorted(set(kept) - set(units)), "kept units with no part"),
           (sorted({u for u in units if units.count(u) > 1}), "units split more than once"),
           (sorted(p for p, us in parts.items() if len(us) < 2), "parts with fewer than two units")]
    return [f"{msg}: {bad}" for bad, msg in out if bad]


def export_rows(families, store, splits=None):
    splits = splits or {}
    # A card nobody has clicked has no document in the store.
    rows, problems, undecided = [], [], len(set(families) - set(store))
    for key in splits:
        if (store.get(key) or {}).get("decision") != "confirm":
            problems.append(f"{key}: split, but the card is not confirmed")
    free = {u for key, doc in store.items() if key in families and doc.get("decision") == "confirm"
            for u in doc.get("dropped") or []}
    cards = Counter(u for pairs in splits.values() for u in {u for _, u in pairs})
    twice = sorted(u for u, n in cards.items() if n > 1)
    if twice:
        problems.append(f"units split on more than one card: {twice}")
    for key, doc in store.items():
        f = families.get(key)
        if f is None:
            problems.append(f"{key}: not a group in this run")
            continue
        dropped = doc.get("dropped") or []
        bad = [u for u in dropped if u not in f["units"]]
        if bad:
            problems.append(f"{key}: dropped units not in the family: {bad}")
        decision = doc.get("decision")
        if decision is None:
            undecided += 1
            continue
        if decision not in DECISIONS:
            problems.append(f"{key}: unknown decision {decision!r}")
            continue
        kept = [u for u in f["units"] if u not in dropped]
        moved = sorted({u for _, u in splits.get(key, [])} & free - set(f["units"])) if decision == "confirm" else []
        if decision == "confirm" and len(kept) + len(moved) < 2:
            problems.append(f"{key}: confirmed with {len(kept)} member(s) left")
            continue
        family_of = {}
        if decision == "confirm" and key in splits:
            bad = split_problems(splits[key], kept + moved)
            if bad:
                problems += [f"{key}: {b}" for b in bad]
                continue
            parts = {}
            for part, u in splits[key]:
                parts.setdefault(part, []).append(u)
            family_of = {u: group_key(us) for us in parts.values() for u in us}
        elif decision == "confirm" and dropped:
            family_of = {u: group_key(kept) for u in kept}
        for u in sorted(f["units"]) + moved:
            state = "rejected" if decision == "reject" else ("dropped" if u in dropped else "confirmed")
            rows.append({"family_key": family_of.get(u, key), "rule": f["rule"], "unit": u,
                         "decision": state, "decided_at": doc.get("at", "")})
    if problems:
        raise ValueError("store documents that can't be placed:\n  " + "\n  ".join(problems))
    rows.sort(key=lambda r: (r["family_key"], r["unit"]))
    return rows, undecided


def load_kinds(path):
    """[(family key, kind), ...]. A missing file is an error, as for `load_splits`."""
    with open(path, newline="", encoding="utf-8") as fh:
        return [(r["family_key"], r["kind"]) for r in csv.DictReader(fh)]


def check_kinds(kinds, rows):
    """Refuse labels that don't fit the exported `rows`; return the confirmed families with none."""
    confirmed = {}
    for r in rows:
        if r["decision"] == "confirmed":
            confirmed.setdefault(r["family_key"], []).append(r["unit"])
    keys = [k for k, _ in kinds]
    out = [(sorted(set(keys) - set(confirmed)), "labels whose key is not a confirmed family"),
           (sorted({k for k in keys if keys.count(k) > 1}), "families labelled more than once"),
           (sorted({kind for _, kind in kinds} - KINDS), f"kinds other than {sorted(KINDS)}")]
    bad = [f"{msg}: {b}" for b, msg in out if b]
    if out[0][0]:  # nothing is written, so this is the only place the new keys show
        bad += ["confirmed families with no label:"] + [
            f"  {k}: {', '.join(us)}" for k, us in sorted(confirmed.items()) if k not in keys]
    if bad:
        raise ValueError("family labels that can't be used:\n  " + "\n  ".join(bad))
    return set(confirmed) - set(keys)


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("page"); p.add_argument("families_dir"); p.add_argument("units_csv"); p.add_argument("out_json")
    e = sub.add_parser("export"); e.add_argument("families_dir"); e.add_argument("store_dir")
    e.add_argument("--splits", default=str(SPLITS))
    e.add_argument("--kinds", default=str(KINDS_CSV))
    e.add_argument("--out", default=str(DEFAULT_OUT))
    a = ap.parse_args(argv)
    if a.cmd == "page":
        data = page_data(a.families_dir, a.units_csv)
        pathlib.Path(a.out_json).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        log.info("page groups=%d possible=%d out=%s", len(data), sum(e["possible"] for e in data), a.out_json)
        return 0
    try:
        splits = load_splits(a.splits)
        rows, undecided = export_rows(load_groups(a.families_dir), load_store(a.store_dir), splits)
        unlabelled = check_kinds(load_kinds(a.kinds), rows)
    except (ValueError, FileNotFoundError) as err:
        log.error("%s", err)
        return 1
    out = pathlib.Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=REVIEWED_FIELDS, lineterminator="\n")
        w.writeheader(); w.writerows(rows)
    log.info("export groups=%d rows=%d undecided=%d split_cards=%d unlabelled=%d out=%s",
             len({r["family_key"] for r in rows}), len(rows), undecided, len(splits), len(unlabelled), out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
