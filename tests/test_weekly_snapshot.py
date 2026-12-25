"""scripts/weekly_snapshot.sh: the snapshot lands whether or not the map builds.

Runs the real script in a throwaway repo with a local bare origin. A stub python
stands in for each `src.*` step and writes that step's output; a stub landing
script pushes to origin's master; a stub `gh` records its calls.
"""
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent

PY = r"""#!/usr/bin/env bash
[ "$1" = "-m" ] || exec "$REAL_PY" "$@"
D=$(date -u +%F)
STEP="$2"; [ "$3" != "--source" ] || STEP="$2:$4"
echo "$STEP" >> "$CALLS"
[ "$STEP" != "$FAIL" ] || exit 1
[ "$STEP" != "$HANG" ] || exec sleep 100
case "$STEP" in
  src.harvest) mkdir -p "$4/$D"; echo raw > "$4/$D/catalog"
    [ "$NO_TREE" = edmonton ] || echo tree > "$4/$D/categories.json" ;;
  src.harvest:calgary) mkdir -p "$6/calgary/$D"; echo raw > "$6/calgary/$D/catalog"
    [ "$NO_TREE" = calgary ] || echo tree > "$6/calgary/$D/categories.json" ;;
  src.harvest_ckan) mkdir -p "$4/alberta/$D"; echo raw > "$4/alberta/$D/catalog" ;;
  src.reduce_snapshot) mkdir -p "$5/$D"; echo reduced > "$5/$D/catalog" ;;
  src.embeddings) touch embedded ;;
  src.layout) [ -e embedded ] || exit 1; mkdir -p "data/layout/$D"; echo xy > "data/layout/$D/coords.csv" ;;
  src.regions) mkdir -p "data/regions/$D"
    printf 'region,needs_review\r\nr1,0\r\nr2,%s\r\n' "$REVIEW" > "data/regions/$D/candidates.csv" ;;
esac
"""


def _run(tmp_path, fail="", review="0", hang="", no_tree="", stale_clone=False, old_master=False):
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}

    def git(*a, cwd):
        return subprocess.run(["git", *a], cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout

    def exe(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(0o755)

    repo, private = tmp_path / "repo", tmp_path / "repo/data/raw/private-snapshots"
    for name, where in (("origin", repo), ("private", private)):
        git("init", "-q", "--bare", "-b", "master", str(tmp_path / f"{name}.git"), cwd=tmp_path)
        git("init", "-q", "-b", "master", str(where), cwd=tmp_path)
        git("remote", "add", "origin", str(tmp_path / f"{name}.git"), cwd=where)
        (where / "a").write_text("a")
        if name == "origin":
            (repo / ".gitignore").write_text(".venv\n.cron-worktree\ndata/raw\ndata/processed/*\n!data/processed/.keep\n")
            for keep in ("data/processed/.keep",):
                (repo / keep).parent.mkdir(parents=True)
                (repo / keep).write_text("")
            (repo / "scripts").mkdir()
            shutil.copy(ROOT / "scripts/weekly_snapshot.sh", repo / "scripts")
            exe(repo / "scripts/land_snapshot_pr.sh", "#!/usr/bin/env bash\ngit push -q origin HEAD:master\n")
        git("add", "-A", cwd=where)
        git("commit", "-q", "-m", "base", cwd=where)
        git("push", "-q", "-u", "origin", "master", cwd=where)
    # A fresh worktree has no data/raw; the real one has it from tracked files.
    git("worktree", "add", "-q", "--detach", str(repo / ".cron-worktree"), "origin/master", cwd=repo)
    (repo / ".cron-worktree/data/raw").mkdir(parents=True)

    if stale_clone:  # the main clone is behind: its copies differ from origin/master's
        weekly = repo / "scripts/weekly_snapshot.sh"
        weekly.write_text(weekly.read_text().replace("build_map() {", "build_map() {\n  echo STALE weekly"))
        exe(repo / "scripts/land_snapshot_pr.sh", "#!/usr/bin/env bash\necho STALE land\ngit push -q origin HEAD:master\n")

    if old_master:  # origin/master's copy predates the hand-over; the main clone's doesn't
        weekly = repo / "scripts/weekly_snapshot.sh"
        new = weekly.read_text()
        weekly.write_text("exit 99\n")
        git("commit", "-q", "-am", "old", cwd=repo)
        git("push", "-q", "origin", "master", cwd=repo)
        weekly.write_text(new)

    exe(repo / ".venv/bin/python", PY)
    exe(tmp_path / "bin/gh", '#!/usr/bin/env bash\necho "gh $*" >> "$CALLS"\n')
    calls = tmp_path / "calls"
    env.update(PATH=f"{tmp_path / 'bin'}:{env['PATH']}", CALLS=str(calls), FAIL=fail, REVIEW=review, HANG=hang, NO_TREE=no_tree, EODL_HARVEST_TIMEOUT="1",
               REAL_PY=sys.executable, EODL_LOCK=str(tmp_path / "lock"))
    r = subprocess.run(["bash", str(repo / "scripts/weekly_snapshot.sh")], env=env,
                       capture_output=True, text=True, timeout=60)
    landed = git("ls-tree", "-r", "--name-only", "master", cwd=tmp_path / "origin.git")
    kept = git("ls-tree", "-r", "--name-only", "master", cwd=tmp_path / "private.git").split()
    r.private = {f.split("/")[0] if f.count("/") == 2 else "edmonton" for f in kept if "/" in f}
    return r, {k for k in ("snapshots", "layout", "regions") if f"data/{k}/" in landed}, calls.read_text()


def test_a_good_week_lands_the_snapshot_and_the_map_and_files_nothing(tmp_path):
    r, landed, calls = _run(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert landed == {"snapshots", "layout", "regions"}
    assert "issue create" not in calls
    assert r.private == {"edmonton", "calgary", "alberta"}
    assert all(f"src.search:{s}" in calls for s in ("edmonton", "calgary", "alberta"))


@pytest.mark.parametrize("how", ["fail", "hang"])
@pytest.mark.parametrize("step, down", [("src.harvest:calgary", "calgary"), ("src.harvest_ckan", "alberta")])
def test_another_portal_being_down_costs_only_its_own_snapshot_then_fails_the_run(tmp_path, step, down, how):
    r, landed, calls = _run(tmp_path, review="1", **{how: step})
    assert r.returncode != 0 and f"categories or search warm): {down};" in r.stdout
    assert landed == {"snapshots", "layout", "regions"}
    assert r.private == {"edmonton", "calgary", "alberta"} - {down}
    assert "src.search:alberta" in calls and "issue create -t Map regions" in calls


def test_another_portals_failed_warm_still_warms_the_rest_and_files_the_review(tmp_path):
    r, landed, calls = _run(tmp_path, fail="src.search:calgary", review="1")
    assert r.returncode != 0 and "calgary(warm)" in r.stdout
    assert landed == {"snapshots", "layout", "regions"}
    assert "src.search:alberta" in calls and "issue create -t Map regions" in calls


@pytest.mark.parametrize("source", ["edmonton", "calgary"])
def test_a_missing_category_tree_keeps_every_snapshot_then_fails_the_run(tmp_path, source):
    r, landed, calls = _run(tmp_path, no_tree=source)
    assert r.returncode != 0 and f"categories or search warm): {source}(categories);" in r.stdout
    assert landed == {"snapshots", "layout", "regions"}
    assert r.private == {"edmonton", "calgary", "alberta"}
    assert "src.search:alberta" in calls


@pytest.mark.parametrize("step", ["src.inventory", "src.similarity", "src.embeddings", "src.layout", "src.regions"])
def test_a_failed_map_step_still_lands_the_snapshot_then_fails_the_run(tmp_path, step):
    r, landed, calls = _run(tmp_path, fail=step)
    assert r.returncode != 0
    assert landed == {"snapshots"}
    assert "src.search" in calls  # the search cache is warmed all the same


def test_a_region_flagged_for_review_files_an_issue(tmp_path):
    r, landed, calls = _run(tmp_path, review="1")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "issue create -t Map regions need a name review" in calls and "1 region(s)" in calls


def test_the_run_uses_masters_scripts_not_the_main_clones(tmp_path):
    r, landed, calls = _run(tmp_path, stale_clone=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "STALE" not in r.stdout
    assert landed == {"snapshots", "layout", "regions"}


def test_a_master_without_the_hand_over_still_gets_its_snapshot(tmp_path):
    r, landed, calls = _run(tmp_path, old_master=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert landed == {"snapshots", "layout", "regions"}
