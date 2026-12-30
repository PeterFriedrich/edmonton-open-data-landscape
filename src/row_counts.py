"""Ask the portal how many rows each dataset has: one `count(*)` per dataset, no rows read.

The dataset list and each one's `data_updated_at` come from the newest reduced snapshot. A dataset is asked only
if it has no count yet or its data has moved since, so a second run is short and a stopped one carries on.
Reasoning: docs/PLAN_dataset_facts.md; the API's limits: data/DATA.md, "Row counts and request limits".

    python -m src.row_counts [--out data/row_counts.csv]

Writes one row per counted dataset: id, rows, counted_on (the UTC date
the run started), data_updated_at (the snapshot's, when it was asked).
The file is saved after every answer. A dataset that fails is tried once more at the end; if that fails too
it keeps its old count and date, or has no row, and is listed. Datasets that left the catalogue lose their row.

Exits 1 if it stopped early (5 failures in a row, or status 429) or if over 5% of all datasets went unanswered.
When it has 5% or fewer to ask, failures in a row don't stop it: those are mostly the ones that failed last time.

Env: SOCRATA_APP_TOKEN (optional, sent as X-App-Token).
"""
import argparse
import csv
import datetime as dt
import http.client
import logging
import os
import sys
import time
import urllib.error
import zlib
from pathlib import Path

from src.harvest import MAX_CONSECUTIVE_FAILURES, PACE_S, http_get_json
from src.site_build import read_csv, read_snapshots

ROOT = Path(__file__).resolve().parents[1]
log = logging.getLogger("row_counts")

COUNT_URL = "https://data.edmonton.ca/resource/{}.json?$select=count(*)"
FIELDS = ("id", "rows", "counted_on", "data_updated_at")
MAX_FAILED = .05


class Stop(RuntimeError):
    """The portal wants us to go away, or is down: ask nothing more."""


def ask(fetch, i):
    """The dataset's row count, or None if there was no usable answer. Never 0 for a failure."""
    try:
        answer = fetch(COUNT_URL.format(i))
        [record] = answer
        [value] = record.values()
        return int(value)
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise Stop(f"status 429 (slow down) at {i}") from e
        why = e
    # EOFError and zlib.error: a compressed answer that was cut off.
    except (OSError, EOFError, zlib.error, http.client.HTTPException, ValueError, TypeError, AttributeError) as e:
        why = e
    log.warning("no_count id=%s error=%r", i, why)
    return None


def update(datasets, counts, fetch, save, today, sleep=time.sleep):
    """Bring `counts` (id -> row) up to date with `datasets` (id -> data_updated_at), calling `save(counts)`
    after every answer. Returns (ids asked, ids left without an answer, why it stopped early or None)."""
    todo = [i for i, moved in sorted(datasets.items()) if i not in counts or counts[i]["data_updated_at"] != moved]
    left, asked = list(todo), 0
    few = len(todo) <= MAX_FAILED * len(datasets)
    try:
        for last_try in (False, True):
            in_a_row = 0
            for i in list(left):
                if asked:
                    sleep(PACE_S)
                asked += 1
                rows = ask(fetch, i)
                if rows is None:
                    in_a_row += 1
                    # The second pass is made of failures, and so is a short list: a run of them there says nothing new.
                    if in_a_row == MAX_CONSECUTIVE_FAILURES and not last_try and not few:
                        raise Stop(f"{in_a_row} failures in a row, the last at {i}")
                    continue
                in_a_row = 0
                left.remove(i)
                counts[i] = {"id": i, "rows": rows, "counted_on": today, "data_updated_at": datasets[i]}
                save(counts)
                if asked % 100 == 0:
                    log.info("asked %d, %d to go", asked, len(left))
    except Stop as e:
        return todo, left, str(e)
    return todo, left, None


def write(path, counts):
    tmp = path.with_name(path.name + ".partial")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(counts[i] for i in sorted(counts))
    tmp.replace(path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=ROOT / "data/row_counts.csv")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    # Always the newest: an older one would delete the counts of newer datasets and ask again for current ones.
    snapshots = ROOT / "data/snapshots"
    date = max(p.parent.name for p in snapshots.glob("*/catalog_reduced.json.gz"))
    snap = read_snapshots(snapshots, date)[date]
    datasets = {i: a["data_updated_at"] for i, a in snap.items() if a["type"] == "dataset"}
    if not datasets:
        raise RuntimeError(f"no datasets in the {date} snapshot")
    counts = {r["id"]: r for r in read_csv(args.out)} if args.out.exists() else {}
    if gone := sorted(counts.keys() - datasets.keys()):
        log.info("no longer datasets, rows removed: %s", ", ".join(gone))
        for i in gone:
            del counts[i]
        write(args.out, counts)

    token = os.environ.get("SOCRATA_APP_TOKEN") or None
    todo, left, stopped = update(datasets, counts, lambda url: http_get_json(url, token),
                                 lambda c: write(args.out, c), dt.datetime.now(dt.timezone.utc).date().isoformat())
    log.info("%d datasets, %d needed a count, %d answered", len(datasets), len(todo), len(todo) - len(left))
    if left:
        log.warning("no answer for %d: %s", len(left), ", ".join(f"{i} ({'old count kept' if i in counts else 'no count'})" for i in left))
    if stopped:
        log.error("stopped early: %s", stopped)
    return int(bool(stopped) or len(left) > MAX_FAILED * len(datasets))


if __name__ == "__main__":
    sys.exit(main())
