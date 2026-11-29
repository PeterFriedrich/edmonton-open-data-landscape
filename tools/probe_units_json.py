"""Build the expected-neighbour probe page's units.json (its search list).

One entry per similarity unit: u (unit key, what a pick stores), id (representative
dataset), n, c, m (other member titles), t (union of members' tags), d (description,
whitespace collapsed). Sorted by title, case-folded. Descriptions come from the
private raw snapshot, so the output is published to the page only, never committed.

    .venv/bin/python tools/probe_units_json.py UNITS_CSV RAW_CATALOG_GZ OUT_JSON
"""
import csv, gzip, json, sys
units_csv, raw_path, out = sys.argv[1:4]
raw = {a["resource"]["id"]: a for a in json.load(gzip.open(raw_path, "rt"))}
rows = []
for u in csv.DictReader(open(units_csv, encoding="utf-8")):
    rep = u["representative_id"]; a = raw[rep]
    others = sorted({raw[m]["resource"]["name"] for m in u["member_ids"].split(";")} - {u["name"]})
    rows.append({"u": u["unit"], "id": rep, "n": u["name"], "c": u["category"], "m": others,
                 "t": sorted({t for m in u["member_ids"].split(";") for t in raw[m]["classification"].get("domain_tags") or []}),
                 "d": " ".join((a["resource"].get("description") or "").split())})
rows.sort(key=lambda r: r["n"].lower())
json.dump(rows, open(out, "w", encoding="utf-8"), ensure_ascii=False)
print(len(rows))
