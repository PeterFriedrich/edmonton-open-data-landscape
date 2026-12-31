"""Free-text search over catalogue metadata: which datasets bear on a question.

Ranks each source's records (`src/records.py`: title + tags + description, plus
column names) against a query by half embedding cosine, half TF-IDF cosine.
Each source is ranked on its own and prints its own top k; there is no merged
list (spec, Outputs, Search). The one exception: Edmonton's list also holds the few
datasets other publishers have about the city (`add_outside`), marked `source: outside`
with their publisher and terms. Vectors are cached per source per snapshot in
`data/processed/search/<source>/<date>/`, keyed by a hash of each record's text,
so a new snapshot embeds only what changed (a first run is ~4 min for Edmonton,
longer for the province). The cache is private: the vectors come from
description text (never publish them).

    python -m src.search "property tax by neighbourhood" ["another query" ...]
                         [--source edmonton,calgary,alberta|all] [-k 12]
                         [--include-hidden] [--json] [--peek] [--snapshot DIR]

Hidden publishers (Alberta Energy Regulator) are left out unless
--include-hidden; the number hidden is printed. --peek fetches 3 live rows of
each Socrata hit, to check that the columns needed are really there before
pulling the dataset; open.alberta.ca has no working row API.
"""
import argparse
import hashlib
import json
import os
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from src.records import SOURCES, build_records, load_raw, outside_records, search_text, snapshot_dirs

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data/processed/search"
MODEL = "BAAI/bge-small-en-v1.5"
# fastembed's default batch of 256 peaked at 10.2 GB RSS on a cold Edmonton embed; 16 peaked
# at 0.89 GB in the same 3m20s (2026-11-20). The box hung on the former.
EMBED_BATCH = 16
JSON_DESCRIPTION_CHARS = 300
PEEK_WORKERS = 4  # datasets fetched at once, from a public portal


def rank(query, units, E, qe, tfidf, X, k):
    s = 0.5 * (E @ qe) + 0.5 * (X @ tfidf.transform([query]).T).toarray().ravel()
    return [(float(s[i]), units[i]) for i in np.argsort(-s, kind="stable")[:k]]


def split_hidden(records, hidden, include_hidden):
    if include_hidden:
        return records, 0
    kept = [r for r in records if r["publisher"] not in hidden]
    return kept, len(records) - len(kept)


def text_hash(t):
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


class ColdCache(Exception):
    """Some texts have no cached vector and embedding was not allowed."""


def embed_cached(texts, source, snap_name, embed):
    """Vectors for `texts`, reusing any this source's earlier caches hold for the
    same text. `embed` maps a list of texts to an (n, d) array; None raises ColdCache
    instead of embedding. Only the newest readable cache made with MODEL is used: it
    holds what changed since older ones."""
    hashes = [text_hash(t) for t in texts]
    out = CACHE / source / snap_name
    known = {}
    for d in sorted(CACHE.glob(f"{source}/*/hashes.json"), reverse=True):
        try:
            V, meta = np.load(d.parent / "vectors.npy"), json.loads(d.read_text())
        except (OSError, ValueError):
            continue
        if meta.get("model") == MODEL and len(meta.get("hashes", [])) == len(V):
            known = dict(zip(meta["hashes"], V))
            break
    todo = [i for i, h in enumerate(hashes) if h not in known]
    if todo and embed is None:
        raise ColdCache(f"{len(todo)} of {len(texts)} {source} records from {snap_name} have no cached vector")
    if todo:
        print(f"embedding {len(todo)} of {len(texts)} {source} records from {snap_name}...", file=sys.stderr)
        V = np.asarray(embed([texts[i] for i in todo]), dtype=np.float32)
        V /= np.linalg.norm(V, axis=1, keepdims=True)
        known.update(zip((hashes[i] for i in todo), V))
    E = np.stack([known[h] for h in hashes]).astype(np.float32)
    if todo or not (out / "hashes.json").exists():
        out.mkdir(parents=True, exist_ok=True)
        np.save(out / "vectors.npy", E)
        (out / "hashes.json").write_text(json.dumps({"model": MODEL, "hashes": hashes}))
    return E


def has_row_api(record):
    return SOURCES.get(record["source"], {}).get("platform") == "socrata"  # "outside" is not in SOURCES


def peek(record, n=3):
    if not has_row_api(record):
        return "no row API for this source"
    url = f"https://{SOURCES[record['source']]['domain']}/resource/{record['id']}.json?$limit={n}"
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            return json.load(r)
    except Exception as e:  # report and carry on; one dead dataset shouldn't stop the list
        return f"peek failed: {e}"


def peek_all(records):
    """{(source, id): rows}, fetching each dataset once however many queries it answers."""
    todo = {(r["source"], r["id"]): r for r in records}
    with ThreadPoolExecutor(PEEK_WORKERS) as pool:
        return dict(zip(todo, pool.map(peek, todo.values())))


def parse_sources(arg):
    names = list(SOURCES) if arg == "all" else [s.strip() for s in arg.split(",") if s.strip()]
    bad = [s for s in names if s not in SOURCES]
    if bad or not names:
        raise SystemExit(f"unknown source(s) {bad}; known: {', '.join(SOURCES)}")
    return names


def print_hit(score, r, show_peek):
    series = f" (series of {r['n_members']})" if r["n_members"] > 1 else ""
    print(f"{score:.2f}  {r['id']}  [{r['category'] or '-'}]  {r['title']}{series}")
    print(f"      {r['url']}")
    if r["source"] == "outside":
        print(f"      NOT ON THE CITY'S PORTAL; publisher: {r['publisher']}; terms: {r['terms']}")
    if r["columns"]:
        print(f"      cols: {', '.join(r['columns'][:20])}{' ...' if len(r['columns']) > 20 else ''}")
    elif r["source"] != "outside":
        print(f"      publisher: {r['publisher'] or '-'}; formats: {', '.join(r['formats']) or '-'}")
    if show_peek:
        print("      rows: " + json.dumps(peek(r))[:600])


def load_model():
    from fastembed import TextEmbedding  # local env only; not in requirements-ci.txt
    return TextEmbedding(MODEL, cache_dir=str(Path.home() / ".cache/fastembed"))


def build_index(name, snap, model, include_hidden, embed=True):
    """(meta, index) for one source's snapshot; index is None when it has no records.
    embed=False raises ColdCache rather than embed uncached records."""
    records, dropped = build_records(load_raw(snap), name)
    records, n_hidden = split_hidden(records, SOURCES[name]["hidden"], include_hidden)
    texts = [search_text(r) for r in records]
    index = None
    if texts:
        E = embed_cached(texts, name, snap.name,
                         (lambda ts: list(model.embed(ts, batch_size=EMBED_BATCH))) if embed else None)
        tfidf = TfidfVectorizer(stop_words="english", sublinear_tf=True)
        index = (records, E, tfidf, tfidf.fit_transform(texts))
    meta = {"snapshot": snap.name, "n_records": len(records), "n_hidden": n_hidden,
            "hidden_publishers": sorted(SOURCES[name]["hidden"]) if n_hidden else [],
            "dropped": dropped}
    return meta, index


def outside_vectors(texts, model, embed):
    """The outside list's vectors, from one file per version of the list. The service and the
    weekly warm run can read different versions, so neither may replace the other's."""
    path = CACHE / "outside" / (text_hash(json.dumps([MODEL, texts])) + ".npy")
    if path.exists():
        return np.load(path)
    if not embed:
        raise ColdCache(f"the {len(texts)} datasets from other publishers have no cached vectors")
    V = np.asarray(list(model.embed(texts, batch_size=EMBED_BATCH)), dtype=np.float32)
    V /= np.linalg.norm(V, axis=1, keepdims=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{os.getpid()}.part.npy")
    np.save(part, V)
    os.replace(part, path)  # the service reads this folder on every call
    return V


def add_outside(meta, index, model, embed=True):
    """Edmonton's (meta, index) with the outside datasets to rank beside the City's.

    They have word weights of their own, fitted on both, so a word only they use ("arson")
    counts for them; the City's records keep theirs, and so their scores and order. With
    embed=False (the MCP server) a list that is uncached or won't load costs only its own
    entries, and `meta` says so. The command line and the weekly run stop instead."""
    if index is None:
        return meta, index
    try:
        outside = outside_records()
        if not outside:
            return {**meta, "outside": {"n_records": 0}}, index
        texts = [search_text(r) for r in outside]
        V = outside_vectors(texts, model, embed)
    except Exception as e:
        if embed:
            raise
        return {**meta, "outside": {"skipped": f"{type(e).__name__}: {e}"}}, index
    tfidf = TfidfVectorizer(stop_words="english", sublinear_tf=True).fit([search_text(r) for r in index[0]] + texts)
    return {**meta, "outside": {"n_records": len(outside)}}, (*index, (outside, V, tfidf, tfidf.transform(texts)))


def query_hits(q, indexes, model, k):
    qe = np.asarray(list(model.query_embed([q]))[0], dtype=np.float32)
    qe /= np.linalg.norm(qe)
    out = {}
    for name, ix in indexes.items():
        parts = [ix[:4], *ix[4:]] if ix else []  # a fifth item is the outside datasets' own index
        hits = [h for records, E, tfidf, X in parts for h in rank(q, records, E, qe, tfidf, X, k)]
        out[name] = sorted(hits, key=lambda h: -h[0])[:k]
    return out


def hits_json(hits, rows=None):
    return {name: [{"score": round(s, 4), **r, "description": r["description"][:JSON_DESCRIPTION_CHARS],
                    **({"rows": rows[r["source"], r["id"]]} if rows is not None else {})}
                   for s, r in hs] for name, hs in hits.items()}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("queries", nargs="+")
    ap.add_argument("--source", default="all", help="comma-separated sources, or all (default)")
    ap.add_argument("-k", type=int, default=12, help="hits per source")
    ap.add_argument("--include-hidden", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--peek", action="store_true")
    ap.add_argument("--snapshot", help="raw snapshot dir (one source only); default: each source's latest")
    args = ap.parse_args(argv)
    if args.k < 1:
        ap.error(f"-k must be at least 1, got {args.k}")
    names = parse_sources(args.source)
    if args.snapshot and len(names) != 1:
        raise SystemExit("--snapshot needs exactly one --source")

    model = load_model()
    indexes, meta = {}, {}
    for name in names:
        snaps = [Path(args.snapshot)] if args.snapshot else snapshot_dirs(name)[-1:]
        if not snaps:
            meta[name], indexes[name] = {"skipped": "no snapshot harvested"}, None
            continue
        meta[name], indexes[name] = build_index(name, snaps[0], model, args.include_hidden)
        if name == "edmonton":
            meta[name], indexes[name] = add_outside(meta[name], indexes[name], model)

    out = {"sources": meta, "queries": []}
    if not args.json:
        for name, m in meta.items():
            if "skipped" in m:
                print(f"{name}: skipped, {m['skipped']}")
                continue
            hid = (f", {m['n_hidden']} hidden ({'; '.join(m['hidden_publishers'])}; --include-hidden shows them)"
                   if m["n_hidden"] else "")
            print(f"{name}: snapshot {m['snapshot']}, {m['n_records']} records{hid}"
                  + (f", plus {m['outside']['n_records']} from other publishers" if "outside" in m else ""))
    for q in args.queries:
        hits = query_hits(q, indexes, model, args.k)
        if args.json:
            out["queries"].append({"query": q, "hits": hits_json(
                hits, peek_all(r for hs in hits.values() for _, r in hs) if args.peek else None)})
            continue
        print(f"\n== {q}")
        for name, hs in hits.items():
            print(f"-- {name}")
            for score, r in hs:
                print_hit(score, r, args.peek)
    if args.json:
        json.dump(out, sys.stdout, indent=1)
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
