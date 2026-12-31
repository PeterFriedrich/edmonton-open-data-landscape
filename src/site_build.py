"""M4: build the landscape site's data files from one snapshot's derived outputs.

Reads only derived files (unit ids, titles, categories, coordinates,
programmes, the embedding similarity matrix) and the public reduced snapshots
(download counts, refresh dates) and the row counts (`src/row_counts.py`), never the raw catalogue, so no description text
can reach the output. Every record written goes through an
allow-list of keys (`MAP_KEYS`, `PANEL_KEYS`, `NEIGHBOUR_KEYS`), the same idea as
`src/reduce_snapshot.py`.

Neighbours follow `docs/DECISIONS.md`: embeddings only (2026-11-20 outcome), and
same-programme siblings never appear in the neighbour list; the panel lists them
separately, ranked by the same similarity (2026-11-20). The Edmonton Insight Community
surveys take their list from `src/survey_lists.py` instead (T-53); their siblings don't.
A dataset's confirmed family (T-55, `docs/PLAN_family_dots.md`) is in neither list, and another
family takes one line of the neighbours, its best match.

Panels are written in 16 shards keyed by the first hex digit of the unit's file
key, not one file per unit: an artifact publish takes at most 255 files, and 16
small files still load on demand (2026-10-15 decision: no generated per-dataset
pages).

Writes `<out>/`:
- the pages, styles, scripts and font, copied from `site/`
- `map.json`          `families` (see `family_dots`), and one row per unit: key, id, title, x, y, category, programme, downloads, refreshed,
                      first_listed (see `activity`), ids, tags, geo (see `facts`), source (see `source`),
                      rows (its largest member's, for the colours; left out when any member is uncounted, as
                      that one may be the largest, see `sizes`)
- `names.json`        the names drawn on the map: City categories and our topics (`data/topics.csv`)
- `columns.json`      unit key -> column names, for the search box; surveys are left out
- `removed.json`      id -> title, last snapshot and current type, for former datasets (see `removed`)
                      and any current one that has no dot (type `dataset`)
- `panels/<h>.json`   unit key -> neighbours, siblings, columns, counterparts, the City's maps and charts (see `city_views`)
                      and rows (see `sizes`)
- `summary.json`      counts, every unit dropped for a missing input, topics not drawn, and the dataset most
                      repeated in the surveys' lists (see `most_repeated`)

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
from collections import Counter
from pathlib import Path

import numpy as np

from src.inventory import CITY_ATTRIBUTION, normalise_custom
from src.stamp_site import clear

ROOT = Path(__file__).resolve().parents[1]
log = logging.getLogger("site_build")

PORTAL = "https://data.edmonton.ca/d/{}"
MAP_KEYS = ("key", "id", "title", "x", "y", "category", "programme", "n_members",
            "downloads", "refreshed", "first_listed", "ids", "tags", "geo", "source", "rows")
NAME_KEYS = ("name", "kind", "x", "y", "n")
REMOVED_KEYS = ("title", "last_seen", "now")
PANEL_KEYS = ("neighbours", "siblings", "n_siblings", "columns", "counterparts", "views", "rows")
COUNTERPART_KEYS = ("key", "source", "look_for")
NEIGHBOUR_KEYS = ("key", "score")
FAMILY_KEYS = ("kind", "dots")
FAMILY_KINDS = ("versions", "parts")
VIEW_KEYS = ("id", "title", "kind")
ROW_KEYS = ("low", "high", "uncounted")
GEO = {"points": ("Point", "MultiPoint", "Location"), "lines": ("Line", "MultiLine"), "areas": ("Polygon", "MultiPolygon")}
DOWNLOAD_WEEKS = 12
# The only programme names the site shows. The `label` in families.csv is the shared evidence
# itself: for a `purpose:` family it is the City's Purpose text, which stays private.
INSIGHT = "suffix:edmonton insight community"
PROGRAMME_NAMES = {INSIGHT: "Edmonton Insight Community",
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


def source(found):
    """Who a unit's data comes from, if not the City alone: the attribution most of its members
    carry, as the catalogue spells it. "not stated" if none carries one but most are marked as
    not the City's own data. None for the City's, and when nothing says either way."""
    named = Counter(a for m in found if (a := (m.get("attribution") or "").strip()))
    if named:
        top = named.most_common(1)[0][0]
        # CITY_ATTRIBUTION also matches a shared credit ("City of Edmonton & Edmonton Public School Board").
        shared = re.match(r"(the )?city of edmonton\b(?!\s*(:|$))", top, re.I)
        return None if CITY_ATTRIBUTION.search(top) and not shared else top
    marks = [normalise_custom([{"key": k, "value": v} for k, v in (m.get("custom_fields") or {}).items()])[0]["internal_or_external"] for m in found]
    outside = sum(x in ("External", "Combined", "Crowdsourced") for x in marks)
    return "not stated" if outside > len(marks) / 2 else None


def facts(units, snap):
    """Per unit, over all its members: the other members' ids, the source, the kinds of location
    any member's columns hold, and the tags and column names in first-seen order. Members missing from `snap` are reported by `activity`.
    Fields starting with ":" are Socrata's own (`:@computed_region_*`, `data/DATA.md`): their
    names, such as "Edmonton Catholic School District Ward Boundaries", say nothing about the data."""
    out = {}
    for u in units:
        members = u["member_ids"].split(";")
        found = [snap[m] for m in members if m in snap]
        types = {t for a in found for t in a["columns_datatype"]}
        # Some keep the coordinates in two plain columns. "ward_latitude" and the like are a ward's middle, not a place.
        if any({"latitude", "longitude"} <= {c.strip().lower() for c in a["columns_name"]} for a in found):
            types.add("Point")
        out[u["unit"]] = {
            "ids": [m for m in members if m != u["representative_id"]],
            "source": source(found),
            "geo": [kind for kind, names in GEO.items() if types & set(names)],
            "tags": list(dict.fromkeys(t for a in found for t in a["domain_tags"])),
            "columns": list(dict.fromkeys(c for a in found
                                          for c, field in zip(a["columns_name"], a["columns_field_name"], strict=True)
                                          if not field.startswith(":"))),
        }
    return out


def city_views(units, snap):
    """unit -> the portal's own maps and charts of any member, maps first. A map can be made from a
    filter or another map, so its parents are followed up to a dataset. Returns (lists, ids of the
    maps and charts that lead to no unit)."""
    unit_of = {m: u["unit"] for u in units for m in u["member_ids"].split(";")}

    def reached(i, seen):
        if i in unit_of:
            return {unit_of[i]}
        if i in seen or i not in snap:
            return set()
        return {u for p in snap[i]["parent_fxf"] or [] for u in reached(p, seen | {i})}

    out, lost = {}, []
    for i, a in snap.items():
        if a["type"] not in ("map", "chart"):
            continue
        found = reached(i, frozenset())
        if not found:
            lost.append(i)
        for u in found:
            out.setdefault(u, []).append(only({"id": i, "title": a["name"], "kind": a["type"]}, VIEW_KEYS))
    for v in out.values():
        v.sort(key=lambda x: (x["kind"] != "map", x["title"].lower(), x["id"]))
    return out, sorted(lost)


def sizes(units, snap, counts):
    """unit -> the row counts of its smallest and largest member, and how many members have none. A unit
    with no counted member is left out, never shown as 0. `counts` is data/row_counts.csv by id.
    Returns (sizes, datasets without a count, datasets whose data moved since they were counted)."""
    out, missing, stale = {}, [], []
    for u in units:
        members = [m for m in u["member_ids"].split(";") if m in snap]
        rows = [int(counts[m]["rows"]) for m in members if m in counts]
        missing += [m for m in members if m not in counts]
        stale += [m for m in members if m in counts and counts[m]["data_updated_at"] != snap[m]["data_updated_at"]]
        if rows:
            out[u["unit"]] = only({"low": min(rows), "high": max(rows), "uncounted": len(members) - len(rows)}, ROW_KEYS)
    return out, sorted(missing), sorted(stale)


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


def read_families(reviewed, kinds, drawn):
    """The confirmed families (`data/families/reviewed.csv`, `kinds.csv`) as far as `drawn`, the units.csv rows with a dot, goes.
    A dataset that has joined a series since the review is found by its id, and brings the series' dot into the family.

    Returns ({family key: {"kind", "units"}}, members without a dot, units left alone in their family). A family
    needs two dots; the site shows the last one as an ordinary dataset."""
    kind = {r["family_key"]: r["kind"] for r in kinds}
    unit_of = {i: u["unit"] for u in drawn for i in [*u["member_ids"].split(";"), u["unit"]]}
    found, home, gone = {}, {}, []
    for r in reviewed:
        if r["decision"] != "confirmed":
            continue
        family, unit = r["family_key"], unit_of.get(r["unit"])
        if kind.get(family) not in FAMILY_KINDS:
            raise RuntimeError(f"confirmed family {family} has kind {kind.get(family)!r} in kinds.csv, not one of {FAMILY_KINDS}")
        if unit is None:
            gone.append(r["unit"])
        elif home.setdefault(unit, family) != family:
            raise RuntimeError(f"{unit} is in two confirmed families, {home[unit]} and {family}")
        elif unit not in found.setdefault(family, []):  # two members can share a series' dot
            found[family].append(unit)
    return ({f: {"kind": kind[f], "units": us} for f, us in found.items() if len(us) > 1},
            sorted(gone), sorted(us[0] for us in found.values() if len(us) == 1))


def family_dots(families, map_rows):
    """Each family's kind and its dots' keys. The first stands for the family: the most downloaded one not marked
    deprecated, and the most recently refreshed on a tie."""
    row = {m["key"]: m for m in map_rows}

    def rank(key):
        m = row[key]
        return ("deprecated" in m["title"].lower(), -(m.get("downloads") or 0), -int((m.get("refreshed") or "0").replace("-", "")), m["title"], key)
    return [only({"kind": f["kind"], "dots": sorted(map(unit_key, f["units"]), key=rank)}, FAMILY_KEYS) for f in families.values()]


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


def read_survey_lists(path, units, programmes):
    """survey unit -> [(neighbour unit, score), ...], closest first (`src/survey_lists.py`). Stops unless it covers
    exactly this snapshot's Insight Community surveys: the ordinary matrix would fill a gap with the same few questionnaires."""
    if not Path(path).exists():
        raise RuntimeError(f"{path} is missing; run src.survey_lists on the same snapshot first")
    # A re-run of src.similarity can change the texts and keep every unit's name.
    if Path(path).stat().st_mtime < Path(path).with_name("units.csv").stat().st_mtime:
        raise RuntimeError(f"{path} is older than units.csv beside it; run src.survey_lists again")
    out = {}
    for r in sorted(read_csv(path), key=lambda r: int(r["rank"])):
        out.setdefault(r["unit"], []).append((r["neighbour"], float(r["score"])))
    known = {u["unit"] for u in units}
    surveys = {u for u in known if programmes.get(u) == INSIGHT}
    strangers = {n for own in out.values() for n, _ in own} - known
    if set(out) != surveys or strangers:
        raise RuntimeError(f"{path} is not from this snapshot: {len(surveys - set(out))} surveys without a list, "
                           f"{len(set(out) - surveys)} lists for no survey, {len(strangers)} unknown neighbours")
    return out


def most_repeated(map_rows, panels, n=5):
    """The dataset in the most of the Insight Community surveys' first `n`, and the share of those lists holding it.
    None without such surveys. `src/publish_site.py` reports it when the lists drift back to one dataset."""
    firsts = [[x["key"] for x in panels[m["key"]]["neighbours"][:n]] for m in map_rows if m["programme"] == PROGRAMME_NAMES[INSIGHT]]
    if not firsts:
        return None
    key, count = Counter(x for own in firsts for x in own).most_common(1)[0]
    return {"title": next(m["title"] for m in map_rows if m["key"] == key), "share": round(count / len(firsts), 3)}


def build(units, coords, programmes, S,
          k=10, max_siblings=20, act=None, info=None, counterparts=None, views=None, rows=None, survey_lists=None, families=None):
    """units: units.csv rows in matrix order. `survey_lists` (`read_survey_lists`) replaces the neighbours
    of the units it names. `families`: see `read_families`. Returns (map_rows, panels, dropped)."""
    idx = {u["unit"]: i for i, u in enumerate(units)}
    dropped = {
        "no_coords": sorted(u["unit"] for u in units if u["unit"] not in coords),
        "coords_not_in_units": sorted(set(coords) - set(idx)),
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
        size = (rows or {}).get(u["unit"])
        map_rows.append(only({
            "key": keys[u["unit"]],
            "id": u["representative_id"],
            "title": u["name"],
            "x": round(x, 4),
            "y": round(y, 4),
            "category": u["category"] or None,
            "programme": PROGRAMME_NAMES.get(prog, UNNAMED_PROGRAMME) if prog else None,
            "n_members": int(u["n_members"]),
            **(act or {}).get(u["unit"], {}),
            **{key: f[key] for key in ("ids", "tags", "geo", "source") if f.get(key)},
            **({"rows": size["high"]} if size and not size["uncounted"] else {}),
        }, MAP_KEYS))

    family = {unit: f for f, own in (families or {}).items() for unit in own["units"]}

    def closest(unit, pairs):
        """The first `k` of (other unit, score), without `unit`'s own family and with one line for each other family."""
        out, seen = [], {family[unit]} if unit in family else set()
        for other, score in pairs:
            if len(out) == k:
                break
            if (f := family.get(other)) in seen:
                continue
            if f:
                seen.add(f)
            out.append(only({"key": keys[other], "score": score}, NEIGHBOUR_KEYS))
        return out

    panels = {}
    for u in keep:
        i = idx[u["unit"]]
        prog = programmes.get(u["unit"])
        row = S[i, kept_idx]
        order = kept_idx[np.argsort(-row, kind="stable")]
        others, sib = [], []
        for j in order:
            other = units[j]["unit"]
            if j == i:
                continue
            score = round(float(S[i, j]), 4)
            if not prog or programmes.get(other) != prog:
                others.append((other, score))
            elif u["unit"] not in family or family.get(other) != family[u["unit"]]:
                sib.append(only({"key": keys[other], "score": score}, NEIGHBOUR_KEYS))
        if u["unit"] in (survey_lists or {}):
            neigh = closest(u["unit"], [(n, score) for n, score in survey_lists[u["unit"]] if n in keys])
            if len(neigh) < k:
                raise RuntimeError(f"{u['unit']}: only {len(neigh)} of its survey list can be listed, {k} needed; raise src.survey_lists --k")
        else:
            neigh = closest(u["unit"], others)
        same = [only({"key": keys[c["unit"]], "source": c["source"], "look_for": c["look_for"]}, COUNTERPART_KEYS)
                for c in (counterparts or {}).get(u["unit"], []) if c["unit"] in keys]
        panels[keys[u["unit"]]] = only(
            {"neighbours": neigh, "siblings": sib[:max_siblings], "n_siblings": len(sib),
             "columns": (info or {}).get(u["unit"], {}).get("columns", []), "counterparts": same,
             "views": (views or {}).get(u["unit"], []), "rows": (rows or {}).get(u["unit"])},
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


def without_dot(map_rows, snap):
    """Datasets in the snapshot that no dot stands for: a link to one would open nothing."""
    linked = {i for m in map_rows for i in [m["id"], *m.get("ids", [])]}
    return sorted(i for i, a in snap.items() if a["type"] == "dataset" and i not in linked)


def far_share(map_rows, units, S, n=5):
    """Share of a dataset's `n` nearest dots that aren't among its `n` most similar datasets.
    `site/how.html` says "about four in ten"."""
    idx = {unit_key(u["unit"]): i for i, u in enumerate(units)}
    at = [idx[m["key"]] for m in map_rows]
    xy = np.array([(m["x"], m["y"]) for m in map_rows], dtype=float)
    dist = np.hypot(*(xy[:, None] - xy[None]).transpose(2, 0, 1))
    sim = np.array(S[np.ix_(at, at)], dtype=float)
    np.fill_diagonal(dist, np.inf)
    np.fill_diagonal(sim, -np.inf)
    near, alike = np.argsort(dist, axis=1)[:, :n], np.argsort(-sim, axis=1)[:, :n]
    return float(np.mean([1 - len(set(a) & set(b)) / n for a, b in zip(near, alike)]))


def member_titles(units, snap):
    """The own title of every dataset in a series, whose dot shows only one of them."""
    return {m: snap[m]["name"] for u in units if len(ids := u["member_ids"].split(";")) > 1 for m in ids if m in snap}


def redraw(layout, date):
    """Which from-scratch map (src/layout.py) `date`'s is a continuation of. Not the epoch number, which a
    second try at the same week's redraw shares."""
    anchor = json.loads((layout / date / "summary.json").read_text(encoding="utf-8"))["anchor_date"]
    return f"{anchor} {hashlib.sha256((layout / anchor / 'coords.csv').read_bytes()).hexdigest()[:12]}"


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
    prog_dir = ROOT / f"data/processed/programmes/{d}"
    programmes = {r["unit"]: r["programme_key"] for r in read_csv(prog_dir / "assignments.csv")
                  if r["programme_key"]}

    snaps = read_snapshots(ROOT / "data/snapshots", d)
    act, start, problems = activity(units, snaps, d)
    pairs, problems["counterpart_unknown"] = counterpart_lists(units, read_csv(ROOT / "data/families/counterparts.csv"))
    views, problems["view_without_dataset"] = city_views(units, snaps[d])
    counts = {r["id"]: r for r in read_csv(ROOT / "data/row_counts.csv")}
    rows, problems["row_count_missing"], problems["row_count_out_of_date"] = sizes(units, snaps[d], counts)
    families, problems["family_member_gone"], problems["alone_in_family"] = read_families(
        read_csv(ROOT / "data/families/reviewed.csv"), read_csv(ROOT / "data/families/kinds.csv"), [u for u in units if u["unit"] in coords])
    map_rows, panels, dropped = build(units, coords, programmes, S,
                                      k=args.k, max_siblings=args.max_siblings, act=act,
                                      info=facts(units, snaps[d]), counterparts=pairs, views=views, rows=rows,
                                      survey_lists=read_survey_lists(sim / "survey_lists.csv", units, programmes),
                                      families=families)
    dropped.update(problems, dataset_without_dot=without_dot(map_rows, snaps[d]))
    drawn, not_drawn = map_names(map_rows, read_csv(ROOT / "data/topics.csv"))

    out = Path(args.out)
    # The page says "in the catalogue, but no dot" for these, not "there is no such dataset".
    former = removed(snaps, d) | {i: only({"title": snaps[d][i]["name"], "last_seen": d, "now": "dataset"}, REMOVED_KEYS)
                                  for i in dropped["dataset_without_dot"]}
    clear(out)
    shutil.copytree(ROOT / "site", out)
    (out / "panels").mkdir()
    examples = re.findall(r'key: "([0-9a-f]{12})"', (out / "js/how.js").read_text(encoding="utf-8"))
    if not examples or not set(examples) <= set(panels):
        raise RuntimeError(f"an example dataset in site/js/how.js is not on the map: {examples}")
    (out / "map.json").write_text(json.dumps({"date": d, "downloads_from": start, "history_from": min(snaps),
                                              "families": family_dots(families, map_rows), "units": map_rows}, separators=(",", ":")))
    for name, data in (("names", drawn), ("columns", search_columns(map_rows, panels)), ("removed", former)):
        (out / f"{name}.json").write_text(json.dumps(data, separators=(",", ":")))
    for h, part in shard(panels).items():
        (out / "panels" / f"{h}.json").write_text(json.dumps(part, separators=(",", ":")))

    far = far_share(map_rows, units, S)
    if not .35 <= far <= .45:
        log.warning('%.0f%% of the nearest dots are not among the most similar: "about four in ten" in site/how.html is wrong', 100 * far)
    # src/publish_site.py makes a map redrawn from scratch wait, and names each dataset in its weekly report.
    summary = {"date": d, "redraw": redraw(ROOT / "data/layout", d), "member_titles": member_titles(units, snaps[d]),
               "n_units": len(units), "n_mapped": len(map_rows),
               "dropped": {k: {"n": len(v), "units": v} for k, v in dropped.items()},
               "k": args.k, "max_siblings": args.max_siblings, "near_dots_not_most_similar": round(far, 3), "topics_not_drawn": not_drawn,
               "most_repeated_in_survey_lists": most_repeated(map_rows, panels)}
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    for k_, v in dropped.items():
        if v:
            log.warning("%s: %d (listed in summary.json)", k_, len(v))
    log.info("mapped %d of %d units -> %s", len(map_rows), len(units), out)


if __name__ == "__main__":
    main()
