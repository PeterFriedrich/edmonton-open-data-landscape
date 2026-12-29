"""Assemble the site to publish: the pages in `site/` plus the built data, with every asset link stamped.

GitHub Pages lets browsers keep each file for 10 minutes or more, so after a deploy a new page can run
with an old script (`docs/WEB_CACHE_BUSTING.md`). Here each script, style and font link gets its file's
content hash (`js/core.js?v=1a2b3c4d5e`), which changes only when the file does. The data files aren't
stamped: the scripts fetch them with `cache: "no-cache"`, which checks for a newer copy on every load.

Standard library only, so a deploy workflow needs nothing installed. DATA is a folder that
`src/site_build.py` wrote; only its data files are read, never its copy of the pages. `summary.json` is
the build's own report and stays out.

    python -m src.stamp_site DATA [--out output/site-stamped]
"""
import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_FILES = ("map.json", "names.json", "columns.json", "removed.json")
IN_CSS = re.compile(r"""(url\(\s*["']?)([^"')\s]+)""")
IN_HTML = re.compile(r"""(<(?:link|script)\b[^>]*?\s(?:href|src)=["'])([^"']+)""")


def stamp(path, pattern):
    """Add the content hash to every asset link `pattern` finds in `path`; returns the files linked."""
    linked = []

    def add(m):
        target = path.parent / m[2]
        if not target.is_file():
            raise RuntimeError(f"{path.name} links to {m[2]}, which isn't a file of the site")
        linked.append(target.resolve())
        return f"{m[1]}{m[2]}?v={hashlib.sha256(target.read_bytes()).hexdigest()[:10]}"

    path.write_text(pattern.sub(add, path.read_text(encoding="utf-8")), encoding="utf-8")
    return linked


def clear(out):
    """Delete an earlier built site, and nothing else a mistyped --out might name."""
    if out.exists():
        if not (out / "map.json").is_file():
            raise RuntimeError(f"--out {out} exists and isn't a built site, so it isn't cleared")
        shutil.rmtree(out)


def assemble(pages, data, out):
    pages, data, out = Path(pages), Path(data), Path(out)
    shards = sorted((data / "panels").glob("*.json"))
    missing = [f for f in DATA_FILES if not (data / f).is_file()] + ([] if shards else ["panels/"])
    if missing:
        raise RuntimeError(f"{data} lacks {', '.join(missing)}: run src.site_build first")
    # Every dataset, and every example on how.html, opens from its panel: one missing would only show as a failed click.
    panels = {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in shards}
    keys = {u["key"] for u in json.loads((data / "map.json").read_text(encoding="utf-8"))["units"]}
    examples = set(re.findall(r'key: "([0-9a-f]{12})"', (pages / "js/how.js").read_text(encoding="utf-8")))
    lost = sorted(k for k in keys | examples if k not in panels.get(k[0], {}) or k not in keys)
    if lost or not examples:
        raise RuntimeError(f"no details or no dot for {len(lost)} datasets ({', '.join(lost[:5])}); {len(examples)} examples in js/how.js")
    o = out.resolve()
    for kept in (pages.resolve(), data.resolve()):
        if o == kept or o in kept.parents or kept in o.parents:
            raise RuntimeError(f"--out {out} overlaps {kept}")
    clear(out)
    shutil.copytree(pages, out)
    for f in DATA_FILES:
        shutil.copy(data / f, out / f)
    (out / "panels").mkdir()
    for f in shards:
        shutil.copy(f, out / "panels" / f.name)

    # Styles before pages: stamping a font link changes the style's own hash.
    linked = set()
    for css in sorted(out.rglob("*.css")):
        linked.update(stamp(css, IN_CSS))
    for page in sorted(out.rglob("*.html")):
        found = stamp(page, IN_HTML)
        if not {".css", ".js"} <= {f.suffix for f in found}:
            raise RuntimeError(f"{page.name}: no style or no script link found to stamp")
        linked.update(found)
    unlinked = [f.name for f in out.rglob("*") if f.suffix in (".css", ".js", ".woff2") and f.resolve() not in linked]
    if unlinked:
        raise RuntimeError(f"no page or style links to {', '.join(sorted(unlinked))}, so it would ship unstamped")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("data")
    ap.add_argument("--out", default=str(ROOT / "output/site-stamped"))
    args = ap.parse_args(argv)
    print(f"stamped site -> {assemble(ROOT / 'site', args.data, args.out)}")


if __name__ == "__main__":
    main()
