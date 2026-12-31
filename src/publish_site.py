"""Check a freshly built site and, if it is sound, make it the data the public site is built from.

`docs/PLAN_site_updates.md` has the reasoning. BUILT is a folder `src/site_build.py` wrote. Its data files
replace `data/site/`, the committed folder the deploy reads, only if every check passes; otherwise that
folder is left alone and the site keeps showing it. `summary.json`, the build's own report, is kept beside
the data to compare the next build with, and `src/stamp_site.py` never publishes it.

A map redrawn from scratch waits in `data/site-next/` first, so the owner can look. The first good build
at least GRACE_DAYS later goes out without being asked.

    python -m src.publish_site BUILT [--into data/site] [--waiting data/site-next] [--report FILE] [--accept]

Prints what changed as Markdown, with the result on the first line: `published`, `waiting` or `held`.
Exits 1 when held. `--accept` publishes in spite of the checks and without the wait: for a person who has looked.
"""
import argparse
import datetime as dt
import json
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

from src.site_build import PORTAL, PROGRAMME_NAMES
from src.stamp_site import DATA_FILES, assemble, clear

ROOT = Path(__file__).resolve().parents[1]
MAX_LOSS = .05
# One dataset was in 94% of the surveys' lists before T-53, and in 14% after it.
MAX_REPEAT = .3
# A week, less a day: a Friday run that failed and was repeated on Saturday still goes out the next Friday.
GRACE_DAYS = 6
# `site/how.html` says "about four in ten".
FOUR_IN_TEN = (.35, .45)
# In the build's report: a dataset the map would be missing, against one shown with "unknown" or without its counterpart, map, chart, size or family, or with an old size.
MISSING = ("no_coords", "coords_not_in_units", "dataset_without_dot")
UNKNOWN = ("not_in_snapshot", "download_count_fell", "counterpart_unknown", "view_without_dataset", "row_count_missing", "row_count_out_of_date",
           "family_member_gone", "alone_in_family")


def load(folder):
    """The parts of a built site the checks compare, or None if there is none there."""
    folder = Path(folder)
    if not (folder / "map.json").is_file():
        return None
    return {f: json.loads((folder / f"{f}.json").read_text(encoding="utf-8")) for f in ("map", "names", "removed", "summary")}


def fresh(new, old, what):
    """The ids `new` reports as `what` and `old` (or None) didn't. `old` may be from before the build reported it."""
    was = old["summary"]["dropped"].get(what, {"units": []}) if old else {"units": []}
    return sorted(set(new["summary"]["dropped"][what]["units"]) - set(was["units"]))


def problems(new, old):
    """Why `new` must not go out. `old` is what the site shows now, or None before the first publish.
    What `old` already lacks was accepted by a person, so it doesn't hold the next build again."""
    out = [f"{len(ids)} datasets: {what.replace('_', ' ')} ({', '.join(ids[:5])})"
           for what in MISSING if (ids := fresh(new, old, what))]
    group = {name: Counter(u["programme"] for u in new["map"]["units"])[name] for name in PROGRAMME_NAMES.values()}
    was = Counter(u["programme"] for u in old["map"]["units"]) if old else None
    out += [f"no dataset is in the {name} group: did the City reword its Purpose text?"
            for name, n in group.items() if not n and (old is None or was[name])]
    if old is None:
        return out
    if new["map"]["date"] < old["map"]["date"]:
        out.append(f"built from {new['map']['date']}, older than what the site shows ({old['map']['date']})")
    before, now = ({u["key"] for u in x["map"]["units"]} for x in (old, new))
    if len(before - now) > MAX_LOSS * len(before):
        out.append(f"{len(before - now)} of the {len(before)} dots on the site are gone")
    out += [f"the {name} group fell from {was[name]} to {n}" for name, n in group.items() if n and n < (1 - MAX_LOSS) * was[name]]
    return out


def looks(new, old):
    """What is fit to publish but worth a look. Only what is new since `old`, so one oddity isn't reported every week."""
    def off(x):
        return not FOUR_IN_TEN[0] <= x["summary"]["near_dots_not_most_similar"] <= FOUR_IN_TEN[1]
    out = [f"{len(ids)} datasets: {what.replace('_', ' ')} ({', '.join(ids[:5])})"
           for what in UNKNOWN if (ids := fresh(new, old, what))]
    if off(new) and not (old and off(old)):
        out.append(f"\"about four in ten\" in site/how.html is now {100 * new['summary']['near_dots_not_most_similar']:.0f}%")

    def repeated(x):
        # None in a build from before it was reported.
        top = x["summary"].get("most_repeated_in_survey_lists")
        return top if top and top["share"] > MAX_REPEAT else None
    if (top := repeated(new)) and not (old and repeated(old)):
        out.append(f"{top['title']} is in {100 * top['share']:.0f}% of the Insight Community surveys' lists")
    return out


def changes(new, old, most=10):
    """Markdown lines on what a visitor would see change."""
    def titles(x):
        # A series' dot carries the title of one member, so each member's own comes from the build's report.
        # None for a member the snapshot lacks.
        own = x["summary"]["member_titles"]
        return {i: own.get(i) if u.get("ids") else u["title"] for u in x["map"]["units"] for i in [u["id"], *u.get("ids", [])]}

    def section(head, lines):
        rest = [f"- and {len(lines) - most} more"] if len(lines) > most else []
        return ["", f"**{head}: {len(lines)}**", *lines[:most], *rest] if lines else []
    if old is None:
        return ["", f"First publish: {len(new['map']['units'])} dots."]
    a, b = titles(old), titles(new)
    gone = [f"- {a[i] or i} (`{i}`){', now a ' + r['now'] if (r := new['removed'].get(i, {})).get('now') else ''}" for i in sorted(a.keys() - b.keys())]
    names = [{n["name"] for n in x["names"]} for x in (old, new)]
    renamed = [f"- {t} → {b[i]}" for i, t in sorted(a.items()) if t and b.get(i) and b[i] != t]
    out = (section("New datasets", [f"- [{b[i] or i}]({PORTAL.format(i)})" for i in sorted(b.keys() - a.keys())])
           + section("No longer on the map", gone)
           + section("Renamed", renamed)
           + section("Names on the map that appeared", [f"- {n}" for n in sorted(names[1] - names[0])])
           + section("Names on the map that went", [f"- {n}" for n in sorted(names[0] - names[1])]))
    return out or ["", "No datasets added, removed or renamed."]


def copy(built, into):
    clear(into)
    (into / "panels").mkdir(parents=True)
    for f in (*DATA_FILES, "summary.json"):
        shutil.copy(built / f, into / f)
    for f in sorted((built / "panels").glob("*.json")):
        shutil.copy(f, into / "panels" / f.name)


def publish(built, into, waiting, pages=ROOT / "site", accept=False, today=None):
    """Returns (result, Markdown report). `into` and `waiting` change only as the result says."""
    today = today or dt.date.today()
    built, into, waiting = Path(built), Path(into), Path(waiting)
    # The deploy's own step, so data the pages can't use is refused here and not after the merge.
    with tempfile.TemporaryDirectory() as tmp:
        assemble(pages, built, Path(tmp) / "site")
    new, old, next_ = load(built), load(into), load(waiting)
    date = new["map"]["date"]
    held = problems(new, old)
    look = [f"- Look at: {x}" for x in looks(new, old)]
    if held and not accept:
        return "held", "\n".join([f"held: {date}", "", *(f"- {x}" for x in held), *look])

    if old and new["summary"]["redraw"] != old["summary"]["redraw"] and not accept:
        if next_ is None or next_["summary"]["redraw"] != new["summary"]["redraw"]:
            copy(built, waiting)
            # The day it was put up, not the data's date: a second try at the same week's redraw gets its own wait.
            next_ = {"summary": new["summary"] | {"waiting_since": today.isoformat()}}
            (waiting / "summary.json").write_text(json.dumps(next_["summary"], indent=2), encoding="utf-8")
        due = dt.date.fromisoformat(next_["summary"]["waiting_since"]) + dt.timedelta(days=GRACE_DAYS)
        if today < due:
            return "waiting", "\n".join([f"waiting: {date}, the map was redrawn from scratch; it goes out with the first good build from {due} on",
                                         *changes(new, old), "", *look])
    copy(built, into)
    if waiting.exists():
        clear(waiting)
    overruled = [f"- Published in spite of: {x}" for x in held]
    return "published", "\n".join([f"published: {date}, {len(new['map']['units'])} dots", *changes(new, old), "", *overruled, *look]).rstrip()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("built")
    ap.add_argument("--into", default=str(ROOT / "data/site"))
    ap.add_argument("--waiting", default=str(ROOT / "data/site-next"))
    ap.add_argument("--report", help="also write the Markdown here")
    ap.add_argument("--accept", action="store_true", help="publish in spite of the checks, and without the wait")
    args = ap.parse_args(argv)
    result, report = publish(args.built, args.into, args.waiting, accept=args.accept)
    report = report.replace("@", "@\u200b")  # it goes into a GitHub issue, where a title's "@name" would notify someone
    print(report)
    if args.report:
        Path(args.report).write_text(report + "\n", encoding="utf-8")
    return int(result == "held")


if __name__ == "__main__":
    sys.exit(main())
