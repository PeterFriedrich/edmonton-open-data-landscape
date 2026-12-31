"""MCP server over `src.search`, so the embedding model stays loaded between searches
instead of reloading on every command-line run.

    .venv/bin/python -m src.mcp_server                      # stdio, one process per client
    .venv/bin/python -m src.mcp_server --transport http     # shared, http://127.0.0.1:8765/mcp

One tool, `search_datasets`, returning the same object as `python -m src.search --json`,
except that it is kept short enough to read: long column lists and peeked rows are cut, and
a reply over MAX_REPLY_CHARS shows fewer hits per query and says so under `shortened`.
Claude Code shows an agent only the start of a longer one, or none of it.
The model and each source's index load on the first call that needs them; every call
checks for a newer snapshot and rebuilds only that source. The server never embeds
records: an in-request embed of a new snapshot took the box to 23 of 24 GB and hung it
(2026-11-20), and the service now runs under a 1 GB cap. If the newest snapshot's vectors
are not cached, it serves the newest snapshot that is and says so under `cache_cold`; if
none is, the source is skipped with the command that warms it (`WARM`, which
`scripts/weekly_snapshot.sh` runs after each harvest). Registering the server with
Claude Code is the `server` session's call; from another machine, run the stdio command
over ssh (no open port, no tunnel).

Edmonton's results include a few datasets about the city from other publishers
(`search.add_outside`). They are added on every call, so once their vectors are cached they
show without a restart; until then the City's results come alone and `outside` says why.

HTTP binds to loopback only, with no option to change it: this box has public ports.
It is stateless (no MCP session ids), so a client keeps working across a service restart.

Everything printed to stdout is protocol: progress goes to stderr (`embed_cached`).
"""
import argparse
import json
import sys
import threading
import traceback

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from src import search

MAX_K = 25
MAX_REPLY_CHARS = 45_000  # Claude Code 2.1.358 showed a reply of 47,900 characters and cut those over 50,000
HOST, PORT, HTTP_PATH = "127.0.0.1", 8765, "/mcp"
HTTP_APP = {"streamable_http_path": HTTP_PATH, "stateless_http": True}

# What one hit may take of a reply, as indented JSON. A map shape can run to 100,000 characters,
# and a survey can have 500 columns.
COLUMNS_CHARS = 3_000
ROW_CHARS = 500
VALUE_CHARS = 80

server = MCPServer(
    "open-data-search",
    instructions=(
        "Search Alberta open-data catalogues (data.edmonton.ca, data.calgary.ca, open.alberta.ca) "
        "by metadata to shortlist datasets before pulling data. Each source is ranked separately. "
        "Edmonton's results include a few datasets from other publishers, marked `source: outside` with their terms."),
)

_lock = threading.Lock()
_model = None
_indexes = {}  # (source, include_hidden) -> (snapshot name, meta, index)
WARM = ".venv/bin/python -m src.search --source {} --include-hidden warm"  # --include-hidden caches both views


def _index(name, include_hidden):
    """Newest snapshot whose vectors are all cached; never embeds (module docstring)."""
    snaps = search.snapshot_dirs(name)
    if not snaps:
        return {"skipped": "no snapshot harvested"}, None
    cached = _indexes.get((name, include_hidden))
    if cached and cached[0] == snaps[-1].name:
        return cached[1], cached[2]
    cold = []
    for snap in reversed(snaps):
        if cached and cached[0] == snap.name:
            meta, index = cached[1], cached[2]
        else:
            try:
                meta, index = search.build_index(name, snap, _model, include_hidden, embed=False)
            except search.ColdCache as e:
                cold.append(str(e))
                continue
        if cold:
            meta = {**meta, "cache_cold": {"newest_snapshot": snaps[-1].name, "reason": cold[0],
                                           "warm_with": WARM.format(name)}}
        _indexes[(name, include_hidden)] = (snap.name, meta, index)
        return meta, index
    return {"skipped": f"cache cold: {cold[0]}; warm it with `{WARM.format(name)}`"}, None


def _short_columns(hit):
    """The hit with its column names cut at COLUMNS_CHARS, saying how many were left out."""
    used, columns = 0, hit["columns"]
    for i, name in enumerate(columns):
        used += len(json.dumps(name, ensure_ascii=False)) + 16  # the line's indent, comma and newline
        if used > COLUMNS_CHARS:
            return {**hit, "columns": columns[:i], "columns_left_out": len(columns) - i}
    return hit


def _short_row(row):
    """A live row that takes at most ROW_CHARS of the reply, saying what was cut."""
    out, used = {}, 90  # 90: the row's braces and the "..." line
    for i, (name, v) in enumerate(row.items()):
        if isinstance(v, str):
            v = v if len(v) <= VALUE_CHARS else v[:VALUE_CHARS] + "..."
        elif len(json.dumps(v)) > VALUE_CHARS:
            v = f"({v.get('type', 'object') if isinstance(v, dict) else 'list'} left out)"
        lines = json.dumps({name: v}, indent=2, ensure_ascii=False).splitlines()[1:-1]
        used += sum(len(line) + 16 for line in lines)  # 16: the row's own indent, comma and newline
        if used > ROW_CHARS:
            out["..."] = f"{len(row) - i} more columns"
            break
        out[name] = v
    return out


def _stand_in(record):
    """Something as long as the record's rows can be, without fetching them."""
    if search.has_row_api(record):
        return "x" * (3 * ROW_CHARS + 20)
    return search.peek(record)  # no row API: a fixed message


def _fit(meta, ranked, k, rows=None, most=None):
    """(reply, hits shown per query and source): the most hits, the same for every query,
    that keep the reply under MAX_REPLY_CHARS."""
    for shown in range(most or k, 0, -1):
        reply = {"sources": meta}
        if shown < k:
            reply["shortened"] = (f"the best {shown} hits per query and source, not the {k} asked for, "
                                  "to keep the reply readable; send fewer queries or sources to see more")
        reply["queries"] = [
            {"query": q, "hits": {s: [_short_columns(h) for h in hs] for s, hs in search.hits_json(
                {s: hs[:shown] for s, hs in hits.items()}, rows).items()}}
            for q, hits in ranked]
        if len(json.dumps(reply, indent=2, ensure_ascii=False)) <= MAX_REPLY_CHARS:  # the SDK sends it indented by 2
            return reply, shown
    raise ToolError(f"{len(ranked)} queries make a reply too long to read even at 1 hit each; send fewer")


@server.tool()
def search_datasets(queries: list[str], sources: str = "all", k: int = 5,
                    include_hidden: bool = False, peek: bool = False) -> dict:
    """Rank catalogue datasets against free-text queries (embedding + TF-IDF over title,
    tags, description and column names). Returns per-source snapshot info and, per query,
    the top k hits of each source with id, title, publisher, url, columns, category and a
    300-character description.

    Edmonton's hits can include a dataset that isn't on the City's portal, such as the
    police's crime reports: its `source` is "outside", and `publisher` and `terms` say whose it
    is and how it may be used. Some have no open licence, so read `terms` before using one.

    queries: one or more search phrases.
    sources: comma-separated subset of edmonton, calgary, alberta, or "all".
    k: hits per source per query (1-25); each hit is about 1.5 KB of JSON. If the reply would be
        too long to read, every query shows fewer hits and `shortened` says how many.
    include_hidden: also show hidden publishers (Alberta Energy Regulator).
    peek: fetch 3 live rows of each Socrata hit, long values and extra columns cut (slower;
        open.alberta.ca and outside datasets have no row API).
    """
    global _model
    if not queries or not all(q.strip() for q in queries):
        raise ToolError("queries must hold at least one non-blank phrase")
    if not 1 <= k <= MAX_K:
        raise ToolError(f"k must be between 1 and {MAX_K}")
    try:
        names = search.parse_sources(sources)
    except SystemExit as e:  # parse_sources exits for the CLI; here it must not end the server
        raise ToolError(str(e)) from None
    meta, indexes = {}, {}
    with _lock:  # only loading is serialised; built indexes are read-only, so ranking and peeks run outside it
        try:
            if _model is None:
                _model = search.load_model()
            for name in names:
                meta[name], indexes[name] = _index(name, include_hidden)
                if name == "edmonton":
                    meta[name], indexes[name] = search.add_outside(meta[name], indexes[name], _model, embed=False)
                    if "ColdCache" in meta[name].get("outside", {}).get("skipped", ""):
                        meta[name]["outside"]["warm_with"] = WARM.format(name)
        except Exception as e:  # the SDK hides an unexpected error's text from the caller
            traceback.print_exc(file=sys.stderr)
            raise ToolError(f"loading the search index failed: {type(e).__name__}: {e}") from e
        model = _model
    ranked = [(q, search.query_hits(q, indexes, model, k)) for q in queries]
    if not peek:
        return _fit(meta, ranked, k)[0]
    # Fit with stand-in rows first, so only hits that will be shown are fetched.
    stand_in = {(r["source"], r["id"]): _stand_in(r) for _, hits in ranked for hs in hits.values() for _, r in hs}
    shown = _fit(meta, ranked, k, stand_in)[1]
    rows = search.peek_all(r for _, hits in ranked for hs in hits.values() for _, r in hs[:shown])
    rows = {key: [_short_row(row) for row in v] if isinstance(v, list) else v for key, v in rows.items()}
    return _fit(meta, ranked, k, rows, shown)[0]


def main(argv=None):
    p = argparse.ArgumentParser(description="MCP server over src.search")
    p.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    p.add_argument("--port", type=int, default=PORT, help=f"http only (default {PORT}); always on {HOST}")
    a = p.parse_args(argv)
    if a.transport == "stdio":
        server.run("stdio")
    else:
        server.run("streamable-http", host=HOST, port=a.port, **HTTP_APP)


if __name__ == "__main__":
    main()
