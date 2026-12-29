"""Guards for the publish step (src/stamp_site.py)."""
import hashlib
import re
import shutil
from pathlib import Path

import pytest

from src import stamp_site as ss

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def data(tmp_path):
    d = tmp_path / "data"
    (d / "panels").mkdir(parents=True)
    for f in (*ss.DATA_FILES, "summary.json", "panels/0.json"):
        (d / f).write_text("{}")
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


@pytest.mark.parametrize("gone", ["columns.json", "panels/0.json"])
def test_a_missing_data_file_fails(data, tmp_path, gone):
    (data / gone).unlink()
    with pytest.raises(RuntimeError, match="lacks"):
        ss.assemble(ROOT / "site", data, tmp_path / "out")


def test_the_scripts_ask_for_fresh_data_every_load():
    calls = [c for p in (ROOT / "site/js").glob("*.js") for c in re.findall(r"\bfetch\(.*", p.read_text(encoding="utf-8"))]
    assert len(calls) == 2
    assert all('{ cache: "no-cache" }' in c for c in calls), calls
