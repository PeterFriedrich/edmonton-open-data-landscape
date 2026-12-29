"""Guards for the publish step (src/stamp_site.py)."""
import hashlib
import json
import re
import shutil
from pathlib import Path

import pytest

from src import stamp_site as ss

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = re.findall(r'key: "(\w+)"', (ROOT / "site/js/how.js").read_text(encoding="utf-8"))


@pytest.fixture
def data(tmp_path):
    d = tmp_path / "data"
    (d / "panels").mkdir(parents=True)
    for f in (*ss.DATA_FILES, "summary.json"):
        (d / f).write_text("{}")
    keys = ["0123456789ab", *EXAMPLES]
    (d / "map.json").write_text(json.dumps({"units": [{"key": k} for k in keys]}))
    for h in {k[0] for k in keys}:
        (d / f"panels/{h}.json").write_text(json.dumps({k: {} for k in keys if k[0] == h}))
    (d / "index.html").write_text("an old copy of the page")
    return d


@pytest.fixture
def pages(tmp_path):
    return Path(shutil.copytree(ROOT / "site", tmp_path / "pages"))


def test_every_asset_link_carries_its_files_current_hash(data, tmp_path):
    out = ss.assemble(ROOT / "site", data, tmp_path / "out")
    seen = set()
    for f in [*out.rglob("*.html"), *out.rglob("*.css")]:
        text = f.read_text(encoding="utf-8")
        links = re.findall(r"""["'(]([^"'()\s]+\.(?:css|js|woff2)[^"'()\s]*)""", text)
        for link in links:
            name, _, version = link.partition("?v=")
            target = (f.parent / name).resolve()
            assert version == hashlib.sha256(target.read_bytes()).hexdigest()[:10], (f.name, link)
            seen.add(target)
    assert seen == {p.resolve() for p in out.rglob("*") if p.suffix in (".css", ".js", ".woff2")}
    assert len(seen) >= 8


def test_a_changed_font_changes_the_style_link_too(data, pages, tmp_path):
    def link(out):
        return re.search(r"css/fonts\.css\?v=\w+", (out / "index.html").read_text(encoding="utf-8"))[0]
    before = link(ss.assemble(pages, data, tmp_path / "a"))
    (pages / "fonts/overpass-latin.woff2").write_bytes(b"new font")
    assert link(ss.assemble(pages, data, tmp_path / "b")) != before


def test_only_the_data_files_are_taken_from_the_build(data, tmp_path):
    out = ss.assemble(ROOT / "site", data, tmp_path / "out")
    assert "an old copy" not in (out / "index.html").read_text(encoding="utf-8")
    assert not (out / "summary.json").exists()
    assert (out / "panels/0.json").exists() and all((out / f).exists() for f in ss.DATA_FILES)


@pytest.mark.parametrize("old,new,says", [
    ('src="js/app.js"', 'src="js/gone.js"', "isn't a file"),
    ('<script src="js/app.js"></script>', "", "app.js, so it would ship unstamped"),
    ("<script src=", "<script data-src=", "no script link"),
])
def test_a_page_that_drifted_from_its_files_fails(data, pages, tmp_path, old, new, says):
    page = pages / "index.html"
    html = page.read_text(encoding="utf-8")
    assert old in html
    page.write_text(html.replace(old, new), encoding="utf-8")
    with pytest.raises(RuntimeError, match=re.escape(says)):
        ss.assemble(pages, data, tmp_path / "out")


@pytest.mark.parametrize("gone,says", [("columns.json", "lacks columns.json"), ("panels/0.json", "no details or no dot for 1 datasets (0123456789ab)")])
def test_a_missing_data_file_fails(data, tmp_path, gone, says):
    (data / gone).unlink()
    with pytest.raises(RuntimeError, match=re.escape(says)):
        ss.assemble(ROOT / "site", data, tmp_path / "out")


def test_an_example_the_data_lacks_fails(data, pages, tmp_path):
    js = pages / "js/how.js"
    js.write_text(js.read_text(encoding="utf-8").replace(EXAMPLES[0], "0000000000ff"), encoding="utf-8")
    with pytest.raises(RuntimeError, match="0000000000ff"):
        ss.assemble(pages, data, tmp_path / "out")


@pytest.mark.parametrize("out", [".", "data", "pages", "data/out", "pages/out", "mine"])
def test_a_mistyped_out_deletes_nothing(data, pages, tmp_path, out):
    (tmp_path / "mine").mkdir()
    (tmp_path / "mine/notes.txt").write_text("keep")
    (tmp_path / "map.json").write_text("{}")
    before = sorted(tmp_path.rglob("*"))
    with pytest.raises(RuntimeError, match="--out"):
        ss.assemble(pages, data, tmp_path / out)
    assert sorted(tmp_path.rglob("*")) == before


def test_the_site_build_clears_its_folder_the_same_way():
    source = (ROOT / "src/site_build.py").read_text(encoding="utf-8")
    assert "    clear(out)\n" in source and "rmtree" not in source


def test_an_earlier_stamped_site_is_replaced(data, tmp_path):
    out = ss.assemble(ROOT / "site", data, tmp_path / "out")
    (out / "old.html").write_text("left over")
    assert not (ss.assemble(ROOT / "site", data, out) / "old.html").exists()


def test_the_scripts_ask_for_fresh_data_every_load():
    calls = [c for p in (ROOT / "site/js").glob("*.js") for c in re.findall(r"\bfetch\(.*", p.read_text(encoding="utf-8"))]
    assert len(calls) == 2
    assert all('{ cache: "no-cache" }' in c for c in calls), calls
