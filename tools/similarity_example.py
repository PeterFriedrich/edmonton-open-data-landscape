"""Write `site/js/similarity-data.js`, the dated worked examples on `site/similarity.html`.

Run by hand when the examples should move to a newer catalogue; the page states DATE. Needs the
private raw snapshot, the similarity matrices and the embedding model, so it runs on the server only.
Writes titles, tags, scores, coordinates and the examples' vectors, never description text
(`docs/DECISIONS.md` 2026-10-02).

    .venv/bin/python tools/similarity_example.py
"""
import csv
import gzip
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.embeddings import DEFAULT_MODEL  # noqa: E402
from src.similarity import build_units  # noqa: E402
from src.site_build import unit_key  # noqa: E402

DATE, CHECKED = "2026-12-25", "2026-10-02"
EXAMPLES = ["City of Edmonton - Payroll Codes", "Weed Identification", "Bike Counter Locations (Eco Counter)",
            "General Building Permits", "Spray Parks"]


def rows(path):
    with open(ROOT / path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def in_programme(date):
    return {r["unit"] for r in rows(f"data/processed/programmes/{date}/assignments.csv") if r["programme_key"]}


def hand_check():
    """[title, good and shown by meaning, by shared words, by column names] for the 17 datasets outside programmes."""
    verdict = {r["pair_id"]: r["verdict"] for r in rows(f"data/spotcheck/{CHECKED}_labels.csv")}
    skip, out = in_programme(CHECKED), {}
    for p in rows(f"data/spotcheck/{CHECKED}_pairs.csv"):
        if p["unit"] in skip:
            continue
        r = out.setdefault(p["unit"], [p["unit_name"], 0, 0, 0, 0, 0, 0])
        for at, signal in ((1, "embed"), (3, "text"), (5, "schema")):
            if p[f"{signal}_rank"]:
                r[at] += verdict[p["pair_id"]] == "yes"
                r[at + 1] += 1
    return sorted(out.values(), key=lambda r: (-r[1], -r[3], -r[5]))


def main():
    from fastembed import TextEmbedding

    with gzip.open(ROOT / f"data/raw/private-snapshots/{DATE}/catalog.json.gz", "rt", encoding="utf-8") as f:
        units = build_units(json.load(f), rows(f"data/processed/inventory/{DATE}.csv"))
    sim = f"data/processed/similarity/{DATE}"
    if [u["unit"] for u in units] != [r["unit"] for r in rows(f"{sim}/units.csv")]:
        raise RuntimeError(f"units differ from {sim}/units.csv")
    by_meaning, by_words = np.load(ROOT / sim / "embed_sim.npy"), np.load(ROOT / sim / "text_sim.npy")
    site = {m["key"]: m for m in json.loads((ROOT / "data/site/map.json").read_text(encoding="utf-8"))["units"]}
    dots = [site[unit_key(u["unit"])] for u in units]
    skip = in_programme(DATE)
    at = [next(i for i, u in enumerate(units) if u["name"] == name) for name in EXAMPLES]
    if any(units[i]["unit"] in skip for i in at):
        raise RuntimeError("an example is in a programme, so the site's list would differ from the plain top five")
    vectors = np.array(list(TextEmbedding(DEFAULT_MODEL, cache_dir=str(Path.home() / ".cache/fastembed"))
                            .embed([units[i]["text"] for i in at], batch_size=len(at))))
    if np.abs((vectors @ vectors.T - by_meaning[np.ix_(at, at)])[~np.eye(len(at), dtype=bool)]).max() > 2e-3:
        raise RuntimeError("the examples' vectors don't give the scores in embed_sim.npy")

    def top(S, i):
        return [[int(j), round(float(S[i, j]), 3)] for j in np.argsort(-S[i], kind="stable")[:5]]

    examples = []
    for i, vector in zip(at, vectors):
        others = np.delete(by_meaning[i], i)
        bars = np.histogram(others, bins=np.arange(.3, 1.0001, .02))[0]
        if bars.sum() != len(units) - 1:
            raise RuntimeError("a score falls outside the chart")
        examples.append({"at": i, "id": dots[i]["id"], "tags": dots[i].get("tags", []), "words": len(units[i]["text"].split()),
                         "meaning": top(by_meaning, i), "shared": top(by_words, i), "bars": bars.tolist(),
                         "middle": round(float(np.median(others)), 3), "vector": np.round(vector * 1000).astype(int).tolist()})
    kind = {"Surveys": 1, "Census": 2}
    data = {"date": DATE, "examples": examples, "check": hand_check(),
            "dots": [[d["title"], round(d["y"], 1), round(d["x"], 1), kind.get(d["category"], 0)] for d in dots]}
    out = ROOT / "site/js/similarity-data.js"
    out.write_text("// Written by tools/similarity_example.py; don't edit.\nconst DATA = "
                   + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    print(f"{out.relative_to(ROOT)}: {out.stat().st_size} bytes")


if __name__ == "__main__":
    main()
