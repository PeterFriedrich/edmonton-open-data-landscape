"""scripts/land_snapshot_pr.sh: the weekly cron lands its snapshot through a PR.

Runs the real script against a local bare repo as origin, with a stub `gh` on
PATH. The stub's `pr merge` pushes HEAD to origin/master (or not, to fake a
merge that didn't land) and its `pr checks` replays a scripted sequence.
"""
import os
import pathlib
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "land_snapshot_pr.sh"

STUB = r"""#!/usr/bin/env bash
d="$STUB_DIR"
echo "$*" >> "$d/calls"
case "$1 $2" in
  "pr view") cat "$d/state" 2>/dev/null; [ -s "$d/state" ] ;;
  "pr create") echo OPEN > "$d/state" ;;
  "pr checks")
    n=$(cat "$d/n" 2>/dev/null || echo 0); n=$((n + 1)); echo "$n" > "$d/n"
    line=$(sed -n "${n}p" "$d/checks"); [ -n "$line" ] || line=$(tail -n 1 "$d/checks")
    [ "$line" = "-" ] || echo "$line" ;;
  "pr merge")
    [ "$MERGE_LANDS" = 1 ] && git push -q origin HEAD:master
    echo MERGED > "$d/state" ;;
  "api -X") ;;
esac
"""


def _run(tmp_path, checks, merge_lands=True):
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    git = lambda *a, cwd: subprocess.run(["git", *a], cwd=cwd, env=env, check=True,
                                         capture_output=True)
    origin, work, stub = tmp_path / "origin.git", tmp_path / "work", tmp_path / "stub"
    git("init", "-q", "--bare", "-b", "master", str(origin), cwd=tmp_path)
    git("init", "-q", "-b", "master", str(work), cwd=tmp_path)
    git("remote", "add", "origin", str(origin), cwd=work)
    (work / "a").write_text("a")
    git("add", "a", cwd=work); git("commit", "-q", "-m", "base", cwd=work)
    git("push", "-q", "origin", "master", cwd=work)
    (work / "snap").write_text("s")
    git("add", "snap", cwd=work); git("commit", "-q", "-m", "snapshot", cwd=work)
    head = git("rev-parse", "HEAD", cwd=work).stdout.decode().strip()

    stub.mkdir()
    (stub / "gh").write_text(STUB)
    (stub / "gh").chmod(0o755)
    (stub / "checks").write_text("\n".join(checks) + "\n")
    env.update(PATH=f"{stub}:{env['PATH']}", STUB_DIR=str(stub),
               MERGE_LANDS="1" if merge_lands else "0",
               LAND_WAIT_SECS="2", LAND_POLL_SECS="0")
    r = subprocess.run(["bash", str(SCRIPT), "bot/snapshot-x", "T"], cwd=work, env=env,
                       capture_output=True, text=True, timeout=60)
    calls = (stub / "calls").read_text()
    on_master = subprocess.run(["git", "merge-base", "--is-ancestor", head, "master"],
                               cwd=origin, env=env).returncode == 0
    return r, calls, on_master


def test_waits_through_unregistered_and_pending_checks_then_merges(tmp_path):
    r, calls, on_master = _run(tmp_path, ["-", "pending", "pass"])
    assert r.returncode == 0, r.stderr
    assert "pr create" in calls and "pr merge bot/snapshot-x --merge" in calls
    assert on_master


def test_a_failed_check_exits_nonzero_without_merging(tmp_path):
    r, calls, on_master = _run(tmp_path, ["-", "pending", "fail"])
    assert r.returncode != 0
    assert "required check failed" in r.stderr
    assert "pr merge" not in calls and not on_master


def test_checks_that_never_finish_time_out(tmp_path):
    r, calls, _ = _run(tmp_path, ["pending"])
    assert r.returncode != 0
    assert "timed out" in r.stderr
    assert "pr merge" not in calls


def test_a_merge_that_does_not_reach_master_exits_nonzero(tmp_path):
    r, _, on_master = _run(tmp_path, ["pass"], merge_lands=False)
    assert r.returncode != 0
    assert "not on origin/master" in r.stderr
    assert not on_master


def test_the_cron_no_longer_pushes_straight_to_master():
    text = (ROOT / "scripts" / "weekly_snapshot.sh").read_text()
    assert "HEAD:master" not in text
    assert "land_snapshot_pr.sh" in text
