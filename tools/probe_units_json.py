"""Build the expected-neighbour probe page's units.json (its search list).

One entry per similarity unit: u (unit key, what a pick stores), id (representative
dataset), n, c, m (other member titles), t (union of members' tags), d (description,
whitespace collapsed), p (programme_key, "" when in none; the page folds a card's
same-programme siblings, which `spotcheck.probe_score` removes before ranking, along with
confirmed family members, not marked here). Sorted by title, case-folded. Descriptions come from the
private raw snapshot, so the output is published to the page only, never committed.

    .venv/bin/python tools/probe_units_json.py UNITS_CSV RAW_CATALOG_GZ PROGRAMMES_CSV OUT_JSON
"""
import csv, gzip, json, sys
units_csv, raw_path, prog_csv, out = sys.argv[1:5]
prog = {r["unit"]: r["programme_key"] for r in csv.DictReader(open(prog_csv, encoding="utf-8"))}
raw = {a["resource"]["id"]: a for a in json.load(gzip.open(raw_path, "rt"))}
rows = []
for u in csv.DictReader(open(units_csv, encoding="utf-8")):
    if u["unit"] not in prog:
        raise SystemExit(f"unit missing from {prog_csv}: {u['unit']}")
    rep = u["representative_id"]; a = raw[rep]
    others = sorted({raw[m]["resource"]["name"] for m in u["member_ids"].split(";")} - {u["name"]})
    rows.append({"u": u["unit"], "id": rep, "n": u["name"], "c": u["category"], "m": others,
                 "t": sorted({t for m in u["member_ids"].split(";") for t in raw[m]["classification"].get("domain_tags") or []}),
                 "d": " ".join((a["resource"].get("description") or "").split()),
                 "p": prog[u["unit"]]})
rows.sort(key=lambda r: r["n"].lower())
json.dump(rows, open(out, "w", encoding="utf-8"), ensure_ascii=False)
print(len(rows))
