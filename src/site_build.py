"""M4: build the landscape site's data files from one snapshot's derived outputs.

Reads only derived files (unit ids, titles, categories, coordinates, clusters,
programmes, the embedding similarity matrix) and the public reduced snapshots
(download counts, refresh dates), never the raw catalogue, so no description text
can reach the output. Every record written goes through an
allow-list of keys (`MAP_KEYS`, `PANEL_KEYS`, `NEIGHBOUR_KEYS`), the same idea as
`src/reduce_snapshot.py`.

Neighbours follow `docs/DECISIONS.md`: embeddings only (2026-11-20 outcome), and
same-programme siblings never appear in the neighbour list; the panel lists them
separately, ranked by the same similarity (2026-11-20).

Panels are written in 16 shards keyed by the first hex digit of the unit's file
key, not one file per unit: an artifact publish takes at most 255 files, and 16
small files still load on demand (2026-10-15 decision: no generated per-dataset
pages).

Writes `<out>/`:
- `index.html`        copied from `site/index.html`
- `map.json`          one row per unit: key, id, title, x, y, cluster, category, programme,
                      downloads, refreshed, first_listed (see `activity`), ids, tags (see `facts`)
- `names.json`        the names drawn on the map: City categories and our topics (`data/topics.csv`)
- `columns.json`      unit key -> column names, for the search box; surveys are left out
- `removed.json`      id -> title, last snapshot and current type, for former datasets (see `removed`)
- `clusters.json`     cluster id -> name words, size (labels are unreviewed)
- `regions.json`      region id -> owner's name (or null), label point, size; only
                      named regions are drawn (`data/regions/labels.csv`)
- `panels/<h>.json`   unit key -> neighbours, siblings, columns and counterparts
- `summary.json`      counts, every unit dropped for a missing input, topics not drawn

    python -m src.site_build DATE [--out output/site] [--k 10] [--max-siblings 20]
"""
import argparse
import csv
import datetime as dt
import gzip
import hashlib
import json
import logging
import re
import shutil
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
log = logging.getLogger("site_build")

PORTAL = "https://data.edmonton.ca/d/{}"
MAP_KEYS = ("key", "id", "title", "x", "y", "cluster", "region", "category", "programme", "n_members",
            "downloads", "refreshed", "first_listed", "ids", "tags")
NAME_KEYS = ("name", "kind", "x", "y", "n")
REMOVED_KEYS = ("title", "last_seen", "now")
REGION_KEYS = ("name", "x", "y", "size")
PANEL_KEYS = ("neighbours", "siblings", "n_siblings", "columns", "counterparts")
COUNTERPART_KEYS = ("key", "source", "look_for")
NEIGHBOUR_KEYS = ("key", "score")
CLUSTER_SIGNAL = "combined"  # mean of text and schema; the map itself is drawn from embeddings (TODO T-42)
DOWNLOAD_WEEKS = 12
# The only programme names the site shows. The `label` in families.csv is the shared evidence
# itself: for a `purpose:` family it is the City's Purpose text, which stays private.
PROGRAMME_NAMES = {"suffix:edmonton insight community": "Edmonton Insight Community",
                   "purpose:f0a008b3": "Edmonton census"}
UNNAMED_PROGRAMME = "Unnamed programme"


def unit_key(unit):
    # Series units have keys like "Surveys|food council # - ...", unusable as names.
    return hashlib.sha1(unit.encode("utf-8")).hexdigest()[:12]


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def only(d, keys):
    extra = set(d) - set(keys)
    if extra:
        raise ValueError(f"keys outside the allow-list: {sorted(extra)}")
    return d


def read_snapshots(root, date):
    """Reduced snapshots up to and including `date`: {date: {asset id: record}}."""
    out = {}
    for p in sorted(Path(root).glob("*/catalog_reduced.json.gz")):
        if p.parent.name <= date:
            with gzip.open(p, "rt", encoding="utf-8") as f:
                out[p.parent.name] = {a["id"]: a for a in json.load(f)}
    if date not in out:
        raise RuntimeError(f"no reduced snapshot for {date} in {root}")
    return out


def activity(units, snaps, date, weeks=DOWNLOAD_WEEKS):
    """Usage and recency per unit, from the weekly snapshots.

    Returns (rows, start, problems). `start` is the snapshot downloads are counted from:
    the newest one at least `weeks` old, or the first we have. Each row holds
    - downloads     gain since `start` (or since listed, if later) of the unit's busiest
                    member; a sum would rank a series by how many members it has.
                    None if a member is missing or its count fell (the busiest is then
                    unknown), or if no member has been in two snapshots yet
    - refreshed     newest `data_updated_at` among the members, as a date
    - first_listed  first snapshot holding any member; None if that is our very first
                    snapshot, which says nothing about when it was listed. Not
                    `createdAt`, which can be weeks or years earlier.
    """
    dates = sorted(snaps)
    cutoff = (dt.date.fromisoformat(date) - dt.timedelta(weeks=weeks)).isoformat()
    start = max((d for d in dates if d <= cutoff), default=dates[0])
    window = [d for d in dates if start <= d <= date]
    now = snaps[date]
    rows, problems = {}, {"not_in_snapshot": [], "download_count_fell": []}
    for u in units:
        members = u["member_ids"].split(";")
        gains, unknown = [], False
        for m in members:
            if m not in now:
                problems["not_in_snapshot"].append(m)
                unknown = True
                continue
            since = next(d for d in window if m in snaps[d])
            if since == date:
                continue  # its first week: nothing to subtract from
            gain = now[m]["download_count"] - snaps[since][m]["download_count"]
            if gain < 0:
                problems["download_count_fell"].append(m)
                unknown = True
            gains.append(gain)
        listed = next((d for d in dates if any(m in snaps[d] for m in members)), None)
        rows[u["unit"]] = {
            "downloads": None if unknown else max(gains, default=None),
            "refreshed": max((now[m]["data_updated_at"][:10] for m in members if m in now), default=None),
            "first_listed": None if listed == dates[0] else listed,
        }
    return rows, start, problems


def facts(units, snap):
    """Per unit, over all its members: the other members' ids, and the tags and column
    names in first-seen order. Members missing from `snap` are reported by `activity`.
    Fields starting with ":" are Socrata's own (`:@computed_region_*`, `data/DATA.md`): their
    names, such as "Edmonton Catholic School District Ward Boundaries", say nothing about the data."""
    out = {}
    for u in units:
        members = u["member_ids"].split(";")
        found = [snap[m] for m in members if m in snap]
        out[u["unit"]] = {
            "ids": [m for m in members if m != u["representative_id"]],
            "tags": list(dict.fromkeys(t for a in found for t in a["domain_tags"])),
            "columns": list(dict.fromkeys(c for a in found
                                          for c, field in zip(a["columns_name"], a["columns_field_name"], strict=True)
                                          if not field.startswith(":"))),
        }
    return out


def counterpart_lists(units, pairs):
    """unit -> its counterparts, from both sides of each approved pair. A pair names a unit
    by its key or by a member's id. `look_for` is the question to find in unit_b, so only the
    entry pointing there carries it. Returns (lists, pairs that name an unknown unit)."""
    unit_of = {i: u["unit"] for u in units for i in [*u["member_ids"].split(";"), u["unit"]]}
    out, unknown = {}, []
    for p in pairs:
        a, b = unit_of.get(p["unit_a"]), unit_of.get(p["unit_b"])
        if a is None or b is None:
            unknown.append(f"{p['unit_a']} / {p['unit_b']}")
            continue
        for me, other, source, hint in ((a, b, p["source_b"], p["look_for"]), (b, a, p["source_a"], None)):
            out.setdefault(me, []).append({"unit": other, "source": source, "look_for": hint or None})
    return out, unknown


def removed(snaps, date):
    """Ids that were a dataset in an earlier snapshot and aren't one now, so have no dot: a link
    to one must say so. `now` is the asset's type if it is still on the portal as something
    else (a filter, say), or None if it has left; `last_seen` counts any type."""
    out, once = {}, set()
    for d in sorted(snaps):
        for i, a in snaps[d].items():
            if a["type"] == "dataset":
                once.add(i)
            if i in once:
                out[i] = {"title": a["name"], "last_seen": d, "now": a["type"] if d == date else None}
    return {i: only(r, REMOVED_KEYS) for i, r in out.items() if r["now"] != "dataset"}


# How close, in map units, a category's datasets must sit to count as together.
CATEGORY_RADIUS = {"Surveys": 30, "Census": 16}
OTHER_RADIUS = 9
TOPIC_RADIUS, TOPIC_CORE = 7, 3


def map_names(map_rows, topics):
    """The names drawn on the map, biggest first within each kind. Returns (names, not drawn).

    A City category is named if it has at least 5 datasets and at least half sit together,
    at the dataset with the most of its own around it. A topic (ours: a title pattern within
    Surveys, Census or everything else) follows the same rule, and at least 40% of all the
    dots right around its name must have that topic. Its name goes to the densest spot inside
    the half that sits together, not to a tight clump elsewhere.
    """
    xy = np.array([(m["x"], m["y"]) for m in map_rows], dtype=float)
    dist = np.hypot(*(xy[:, None] - xy[None]).transpose(2, 0, 1))
    cats = np.array([m["category"] or "" for m in map_rows])
    titles = [m["title"].lower() for m in map_rows]

    def name(label, kind, at, n):
        return only({"name": label, "kind": kind, "x": map_rows[at]["x"], "y": map_rows[at]["y"], "n": n}, NAME_KEYS)

    city, ours, left = [], [], []
    for c in dict.fromkeys(cats):
        own = np.flatnonzero(cats == c)
        if not c or len(own) < 5:
            continue
        near = (dist[np.ix_(own, own)] < CATEGORY_RADIUS.get(c, OTHER_RADIUS)).sum(1)
        if near.max() / len(own) >= .5:
            city.append(name(c, "category", own[near.argmax()], len(own)))
    for t in topics:
        pool = cats == t["scope"] if t["scope"] else ~np.isin(cats, ("Surveys", "Census"))
        own = np.array([i for i in np.flatnonzero(pool) if re.search(t["pattern"], titles[i])], dtype=int)
        together = pure = 0.0
        if len(own):
            d = dist[np.ix_(own, own)]
            share = (d < TOPIC_RADIUS).sum(1) / len(own)
            together = float(share.max())
            core = np.where(share >= min(.5, together), (d < TOPIC_CORE).sum(1), 0)
            at = own[core.argmax()]
            pure = float(core.max() / (dist[at] < TOPIC_CORE).sum())
        if len(own) >= 5 and together >= .5 and pure >= .4:
            ours.append(name(t["name"], "topic", at, len(own)))
        else:
            left.append({"scope": t["scope"], "name": t["name"], "n": len(own),
                         "together": round(together, 2), "pure": round(pure, 2)})
    return [n for kind in (city, ours) for n in sorted(kind, key=lambda n: -n["n"])], left


def build(units, coords, clusters, programmes, S,
          k=10, max_siblings=20, regions=None, act=None, info=None, counterparts=None):
    """units: units.csv rows in matrix order. Returns (map_rows, panels, dropped)."""
    idx = {u["unit"]: i for i, u in enumerate(units)}
    dropped = {
        "no_coords": sorted(u["unit"] for u in units if u["unit"] not in coords),
        "coords_not_in_units": sorted(set(coords) - set(idx)),
        "no_cluster": sorted(u["unit"] for u in units if u["unit"] not in clusters),
        "no_region": sorted(u["unit"] for u in units if regions is not None and u["unit"] not in regions),
    }
    keep = [u for u in units if u["unit"] in coords]
    kept_idx = np.array([idx[u["unit"]] for u in keep], dtype=int)
    keys = {u["unit"]: unit_key(u["unit"]) for u in keep}
    if len(set(keys.values())) != len(keys):
        raise RuntimeError("unit key collision")

    map_rows = []
    for u in keep:
        f = (info or {}).get(u["unit"], {})
        x, y = coords[u["unit"]]
        prog = programmes.get(u["unit"])
        map_rows.append(only({
            "key": keys[u["unit"]],
            "id": u["representative_id"],
            "title": u["name"],
            "x": round(x, 4),
            "y": round(y, 4),
            "cluster": clusters.get(u["unit"]),
            "region": (regions or {}).get(u["unit"]),
            "category": u["category"] or None,
            "programme": PROGRAMME_NAMES.get(prog, UNNAMED_PROGRAMME) if prog else None,
            "n_members": int(u["n_members"]),
            **(act or {}).get(u["unit"], {}),
            **{key: f[key] for key in ("ids", "tags") if f.get(key)},
        }, MAP_KEYS))

    panels = {}
    for u in keep:
        i = idx[u["unit"]]
        prog = programmes.get(u["unit"])
        row = S[i, kept_idx]
        order = kept_idx[np.argsort(-row, kind="stable")]
        neigh, sib = [], []
        for j in order:
            other = units[j]["unit"]
            if j == i:
                continue
            item = only({"key": keys[other], "score": round(float(S[i, j]), 4)}, NEIGHBOUR_KEYS)
            if prog and programmes.get(other) == prog:
                sib.append(item)
            elif len(neigh) < k:
                neigh.append(item)
        same = [only({"key": keys[c["unit"]], "source": c["source"], "look_for": c["look_for"]}, COUNTERPART_KEYS)
                for c in (counterparts or {}).get(u["unit"], []) if c["unit"] in keys]
        panels[keys[u["unit"]]] = only(
            {"neighbours": neigh, "siblings": sib[:max_siblings], "n_siblings": len(sib),
             "columns": (info or {}).get(u["unit"], {}).get("columns", []), "counterparts": same},
            PANEL_KEYS)
    return map_rows, panels, dropped


def search_columns(map_rows, panels):
    """Column names the search box matches. A survey's columns are its questions, and the
    background ones (age, gender, income) would match nearly every survey."""
    return {m["key"]: panels[m["key"]]["columns"] for m in map_rows
            if not is_survey(m) and panels[m["key"]]["columns"]}


def is_survey(row):
    """The City files some surveys elsewhere or nowhere, so the title counts too. A "speed
    survey" is a traffic count."""
    return row["category"] == "Surveys" or (
        row["category"] != "Vehicle Speed" and re.search(r"\bsurvey|insight community", row["title"].lower()) is not None)


def region_rows(map_rows, names):
    """Label point per region: the member nearest the members' median, so the name
    sits on the region even when it is not convex."""
    out = {}
    for r in sorted({m["region"] for m in map_rows if m["region"]}):
        pts = np.array([(m["x"], m["y"]) for m in map_rows if m["region"] == r])
        c = pts[np.argmin(((pts - np.median(pts, 0)) ** 2).sum(1))]
        out[r] = only({"name": names.get(r) or None, "x": float(c[0]), "y": float(c[1]), "size": len(pts)},
                      REGION_KEYS)
    return out


def shard(panels):
    """Group panels by the first hex digit of their key: at most 16 files."""
    shards = {}
    for key, p in panels.items():
        shards.setdefault(key[0], {})[key] = p
    return shards


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("date")
    ap.add_argument("--out", default=str(ROOT / "output/site"))
    ap.add_argument("--k", type=int, default=10)
    ap.add_argument("--max-siblings", type=int, default=20)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    d = args.date
    sim = ROOT / f"data/processed/similarity/{d}"
    units = read_csv(sim / "units.csv")
    S = np.load(sim / "embed_sim.npy")
    if S.shape != (len(units), len(units)):
        raise RuntimeError(f"embed_sim.npy {S.shape} vs {len(units)} units")
    coords = {r["unit"]: (float(r["x"]), float(r["y"]))
              for r in read_csv(ROOT / f"data/layout/{d}/coords.csv")}
    col = f"cluster_{CLUSTER_SIGNAL}"
    clusters = {r["unit"]: int(r[col]) for r in read_csv(ROOT / f"data/processed/clustering/{d}/assignments.csv")
                if r[col] not in ("", None)}
    cluster_rows = [r for r in read_csv(ROOT / f"data/processed/clustering/{d}/clusters.csv")
                    if r["signal"] == CLUSTER_SIGNAL]
    prog_dir = ROOT / f"data/processed/programmes/{d}"
    programmes = {r["unit"]: r["programme_key"] for r in read_csv(prog_dir / "assignments.csv")
                  if r["programme_key"]}

    reg_file = ROOT / f"data/regions/{d}/regions.csv"
    regions = {r["unit"]: r["region"] for r in read_csv(reg_file)} if reg_file.exists() else None
    if regions is None:
        log.warning("no %s: the map is built without regions", reg_file)
    labels_file = ROOT / "data/regions/labels.csv"
    names = {r["region"]: r["name"].strip() for r in read_csv(labels_file)} if labels_file.exists() else {}

    snaps = read_snapshots(ROOT / "data/snapshots", d)
    act, start, problems = activity(units, snaps, d)
    pairs, problems["counterpart_unknown"] = counterpart_lists(units, read_csv(ROOT / "data/families/counterparts.csv"))
    map_rows, panels, dropped = build(units, coords, clusters, programmes, S,
                                      k=args.k, max_siblings=args.max_siblings, regions=regions, act=act,
                                      info=facts(units, snaps[d]), counterparts=pairs)
    dropped.update(problems)
    drawn, not_drawn = map_names(map_rows, read_csv(ROOT / "data/topics.csv"))

    out = Path(args.out)
    if out.exists():
        shutil.rmtree(out)
    (out / "panels").mkdir(parents=True)
    shutil.copy(ROOT / "site/index.html", out / "index.html")
    (out / "map.json").write_text(json.dumps({"date": d, "downloads_from": start, "history_from": min(snaps), "units": map_rows}, separators=(",", ":")))
    (out / "clusters.json").write_text(json.dumps(
        {r["cluster"]: {"words": r["name_words"].split(";"), "size": int(r["size"])} for r in cluster_rows},
        separators=(",", ":")))
    (out / "regions.json").write_text(json.dumps(region_rows(map_rows, names), separators=(",", ":")))
    for name, data in (("names", drawn), ("columns", search_columns(map_rows, panels)), ("removed", removed(snaps, d))):
        (out / f"{name}.json").write_text(json.dumps(data, separators=(",", ":")))
    for h, part in shard(panels).items():
        (out / "panels" / f"{h}.json").write_text(json.dumps(part, separators=(",", ":")))

    summary = {"date": d, "n_units": len(units), "n_mapped": len(map_rows),
               "dropped": {k: {"n": len(v), "units": v} for k, v in dropped.items()},
               "k": args.k, "max_siblings": args.max_siblings, "cluster_signal": CLUSTER_SIGNAL, "topics_not_drawn": not_drawn}
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    for k_, v in dropped.items():
        if v:
            log.warning("%s: %d (listed in summary.json)", k_, len(v))
    log.info("mapped %d of %d units -> %s", len(map_rows), len(units), out)


if __name__ == "__main__":
    main()
