"""Check the hand-kept list of datasets about Edmonton that aren't on the City's portal.

    .venv/bin/python -m src.outside --check

Asks each link in `data/outside/datasets.json` whether it still answers, and lists the
entries nobody has checked for a year. Exits 1 if there is anything to look at. Run by
hand. A dead link is reported, never removed. `src/records.py` turns the list into search
records; `docs/PLAN_outside_datasets.md` says what belongs in it.
"""
import argparse
import datetime
import sys
import urllib.request

from src.records import load_outside

MAX_AGE_DAYS = 365


def answers(url):
    """None if the link answers, else what went wrong."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30):
            return None
    except Exception as e:  # report and carry on; one dead link shouldn't stop the check
        return f"{type(e).__name__}: {e}"


def problems(entries, today):
    out = []
    for e in entries:
        links = [e["url"], *(w for w in e.get("note", "").replace(",", " ").split() if w.startswith("https://"))]
        out += [f"{e['id']}: {link} {why}" for link in links if (why := answers(link))]
        age = (today - datetime.date.fromisoformat(e["checked"])).days
        if age > MAX_AGE_DAYS:
            out.append(f"{e['id']}: last checked {e['checked']}, {age} days ago")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", required=True)
    ap.parse_args(argv)
    entries = load_outside()
    found = problems(entries, datetime.date.today())
    for p in found:
        print(p)
    print(f"{len(entries)} entries, {len(found)} to look at")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
