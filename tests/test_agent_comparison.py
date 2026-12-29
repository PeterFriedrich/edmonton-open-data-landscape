"""Guards for tools/agent_comparison.py. Questions here are made up: the real ones stay private until the runs end."""
import json

import pytest

from tools import agent_comparison as ac

KNOWN = {"aaaa-1111", "bbbb-2222", "cccc-3333", "dddd-4444", "eeee-5555"}
BASE = {"type": "T", "question": "Q?", "phrases": ["q"], "fine": [], "judge": [], "wrong": [], "nothing": False}
ONE = {**BASE, "needed": [[["aaaa-1111"]]], "fine": ["bbbb-2222"], "judge": ["dddd-4444"], "wrong": ["cccc-3333"]}
NONE = {**BASE, "needed": [], "nothing": True}


def score(k, answer, verdicts=None, gone=()):
    return ac.score_answer("1", k, answer, KNOWN, verdicts or {}, set(gone))


# ---- scoring: a wrong or made-up id never counts as found ----

def test_needed_id_is_found_and_fine_id_is_neither():
    s = score(ONE, "1. Things (https://data.edmonton.ca/d/aaaa-1111) 2. `bbbb-2222`")
    assert (s["found"], s["wrong"], s["made_up"], s["pending"]) == (1, [], [], [])
    assert score(ONE, "bbbb-2222")["found"] == 0


def test_wrong_id_is_not_found():
    s = score(ONE, "Use cccc-3333.")
    assert (s["found"], s["wrong"]) == (0, ["cccc-3333"])


def test_made_up_id_is_not_found_and_needs_the_portal_to_say_so():
    s = score(ONE, "https://data.edmonton.ca/d/zz9z-zz9z", gone=["zz9z-zz9z"])
    assert (s["found"], s["made_up"], s["pending"]) == (0, ["zz9z-zz9z"], [])
    s = score(ONE, "https://data.edmonton.ca/d/zz9z-zz9z")  # portal couldn't be asked: the owner decides
    assert (s["found"], s["made_up"], s["pending"]) == (0, [], ["1|zz9z-zz9z"])


def test_unlisted_dataset_waits_for_the_owner():
    assert score(ONE, "aaaa-1111, eeee-5555")["pending"] == ["1|eeee-5555"]
    assert score(ONE, "aaaa-1111, eeee-5555", {"1|eeee-5555": "wrong"})["wrong"] == ["eeee-5555"]
    assert score(ONE, "eeee-5555", {"1|eeee-5555": "fine"})["found"] == 0


def test_a_verdict_cannot_move_a_fixed_answer():
    assert score(ONE, "cccc-3333", {"1|cccc-3333": "fine"})["wrong"] == ["cccc-3333"]
    with pytest.raises(ValueError):
        score(ONE, "eeee-5555", {"1|eeee-5555": "needed"})


def test_item_that_depends_on_the_wording_is_judged_per_answer():
    a, b = score(ONE, "dddd-4444, but it is old")["pending"], score(ONE, "dddd-4444")["pending"]
    assert len(a) == len(b) == 1 and a != b


def test_groups_give_part_credit_and_pairs_need_both():
    k = {**BASE, "needed": [[["aaaa-1111"], ["bbbb-2222"]], [["cccc-3333", "dddd-4444"], ["eeee-5555"]]]}
    assert score(k, "bbbb-2222")["found"] == 0.5
    assert score(k, "bbbb-2222 cccc-3333")["found"] == 0.5
    assert score(k, "bbbb-2222 cccc-3333 dddd-4444")["found"] == 1
    assert score(k, "aaaa-1111 bbbb-2222")["found"] == 0.5


def test_needed_answer_can_be_another_site():
    k = {**BASE, "needed": [[["aaaa-1111"], [r"url:inspections\.example\."]]], "needed_by_link": True}
    assert score(k, "See https://inspections.example.org/list.")["found"] == 1
    s = score(k, "See https://other.example.org/")
    assert s["found"] is None and s["pending"] == ["1|https://other.example.org/"]
    assert score(k, "See https://other.example.org/", {s["pending"][0]: "needed"})["found"] == 1
    assert score(k, "See https://other.example.org/", {s["pending"][0]: "wrong"})["found"] == 0


def test_nothing_published():
    a = "The City doesn't publish this."
    j = ac.judging_id("1", "says-none", a)
    assert score(NONE, a)["found"] is None and score(NONE, a)["pending"] == [j]
    assert score(NONE, a, {j: "yes"})["found"] == 1
    assert score(NONE, a, {j: "no"})["found"] == 0
    assert score(NONE, "")["found"] == 0  # a timeout isn't "nothing published"
    b = "Not published, but use eeee-5555."
    v = {ac.judging_id("1", "says-none", b): "yes", "1|eeee-5555": "wrong"}
    assert score(NONE, b, v)["found"] == 0


def test_only_the_final_list_is_scored():
    a = "I ruled out cccc-3333 and eeee-5555.\n\n**Datasets:** aaaa-1111, https://data.edmonton.ca/d/bbbb-2222"
    s = score(ONE, a)
    assert (s["found"], s["wrong"], s["pending"], s["no_list"]) == (1, [], [], False)
    assert score(ONE, "aaaa-1111 doesn't fit.\nDatasets: bbbb-2222")["found"] == 0
    assert score(ONE, "Datasets: cccc-3333\nOn reflection:\nDatasets:\n- aaaa-1111")["wrong"] == []
    assert score(ONE, "aaaa-1111")["no_list"]
    for tail in ("\nSources:\n- cccc-3333", "\n\nI also saw cccc-3333."):
        assert score(ONE, "Datasets: aaaa-1111" + tail)["wrong"] == []
        assert score(ONE, "Datasets:\n\n- aaaa-1111" + tail)["found"] == 1


def test_datasets_past_the_fifth_dont_count():
    five = "\n".join(f"https://x{i}.example.org/" for i in range(5))
    assert score(ONE, f"Datasets: {five} aaaa-1111")["found"] == 0
    assert score(ONE, f"Datasets: aaaa-1111 {five}")["found"] == 1


def test_datasets_none_needs_no_judging():
    a = "The City doesn't publish this; the closest is eeee-5555.\nDatasets: none"
    assert (score(NONE, a)["found"], score(NONE, a)["pending"]) == (1, [])
    assert (score(ONE, a)["found"], score(ONE, a)["pending"]) == (0, [])
    assert score(NONE, "Datasets: nonesuch")["pending"]  # not the word "none"


# ---- reading ids ----

def test_ordinary_words_and_years_are_not_ids():
    assert ac.named_items("open-data real-time 2011-2022 long-form, eeee-5555", KNOWN) == [("id", "eeee-5555")]


def test_id_on_another_portal_is_a_link_not_a_made_up_id():
    text = "https://data.calgary.ca/d/qq1q-qq1q and again qq1q-qq1q"
    assert ac.named_items(text, KNOWN) == [("link", "https://data.calgary.ca/d/qq1q-qq1q")]


def test_ids_in_every_portal_link_form_and_markdown():
    text = ("[A](https://data.edmonton.ca/Some-Cat/Long-Name/aaaa-1111/about_data), **bbbb-2222**, "
            "https://data.edmonton.ca/resource/cccc-3333.json, (dddd-4444)")
    assert ac.named_items(text, KNOWN) == [("id", i) for i in ("aaaa-1111", "bbbb-2222", "cccc-3333", "dddd-4444")]


def test_portal_page_that_is_not_a_dataset_is_a_link():
    for url in ("https://data.edmonton.ca/stories/s/open-data", "https://data.edmonton.ca/browse?q=real-time"):
        assert ac.named_items(url, KNOWN) == [("link", url)]
    for url in ("d/zz9z-zz9z", "resource/zz9z-zz9z.json", "Some-Cat/Long-Name/zz9z-zz9z/about_data"):
        assert ac.named_items("https://data.edmonton.ca/" + url, KNOWN) == [("unknown", "zz9z-zz9z")]


# ---- isolation and status ----

def init(agent, **over):
    a = ac.AGENTS[agent]
    return {"type": "system", "subtype": "init", "tools": a["tools"], "model": "m",
            "mcp_servers": [{"name": s, "status": "connected"} for s in a["servers"]], **over}


DONE = {"type": "result", "subtype": "success", "is_error": False, "result": "x"}


@pytest.mark.parametrize("agent", ["web", "search"])
def test_clean_run_is_ok(agent):
    assert ac.run_status([init(agent), DONE], 0, False, agent, "m") == ("ok", "")


@pytest.mark.parametrize("agent,over", [
    ("web", {"tools": ["WebFetch", "WebSearch", "Bash"]}),
    ("web", {"mcp_servers": [{"name": ac.SERVER, "status": "connected"}]}),
    ("web", {"model": "other"}),
    ("search", {"mcp_servers": [{"name": ac.SERVER, "status": "failed"}]}),
    ("search", {"tools": ["WebFetch", "WebSearch"]}),
])
def test_wrong_setup_is_never_scored(agent, over):
    assert ac.run_status([init(agent, **over), DONE], 0, False, agent, "m")[0] == "isolation"
    assert ac.run_status([init(agent, **over)], -9, True, agent, "m")[0] == "isolation"


def test_timeout_counts_but_a_dead_run_is_repeated():
    assert ac.run_status([init("web")], -9, True, "web", "m")[0] == "timeout"
    assert ac.run_status([init("web"), {**DONE, "is_error": True}], 1, False, "web", "m")[0] == "failed"
    assert ac.run_status([init("web")], 1, False, "web", "m")[0] == "failed"
    assert ac.run_status([], 1, False, "web", "m")[0] == "failed"


def test_web_agent_is_never_given_our_server():
    assert "--mcp-config" not in ac.command("web", "m") and ac.SERVER not in " ".join(ac.command("web", "m"))
    assert "--mcp-config" in ac.command("search", "m")
    assert "search" not in ac.PROMPT.lower() and "edmonton.ca" not in ac.PROMPT


def test_both_agents_are_told_which_city():
    # The questions say "the City". Untold, the web agent asked which one, while our search's description named it.
    assert "Edmonton, Alberta" in ac.PROMPT


def test_run_goes_through_a_fake_claude(tmp_path, monkeypatch):
    fake = tmp_path / "claude"
    fake.write_text("#!/usr/bin/env python3\nimport sys, os, json\n"
                    "print(json.dumps(" + repr(init("web")) + "))\n"
                    "print(json.dumps({'type':'result','is_error':False,'result':sys.stdin.read()+'|'+"
                    "','.join(k for k in os.environ if k.startswith('CLAUDE'))+'|'+str(os.listdir('.'))}))\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{ac.os.environ['PATH']}")
    monkeypatch.setenv("CLAUDE_EFFORT", "high")
    run = {"order": 1, "question": "1", "agent": "web", "model": "m", "repeat": 1}
    folder = ac.run_folder(tmp_path, run)
    assert ac.one_run(run, {"1": ONE}, folder / "attempt1")["status"] == "ok"
    prompt, leaked, files = ac.read_run(ac.events(folder / "attempt1/stdout.jsonl")[0])["answer"].split("|")
    assert "Q?" in prompt and leaked == "" and files == "[]"
    assert ac.finished(folder)[1]["status"] == "ok"
    with pytest.raises(FileExistsError):  # an attempt is never overwritten
        ac.one_run(run, {"1": ONE}, folder / "attempt1")


def test_hung_run_is_killed(tmp_path, monkeypatch):
    fake = tmp_path / "claude"
    fake.write_text("#!/bin/sh\necho '" + json.dumps(init("web")) + "'\nsleep 60\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{ac.os.environ['PATH']}")
    monkeypatch.setattr(ac, "TIME_LIMIT", 1)
    r = ac.one_run({"order": 1, "question": "1", "agent": "web", "model": "m", "repeat": 1}, {"1": ONE}, tmp_path / "a")
    assert r["status"] == "timeout"


# ---- schedule, route, comparison, key ----

def test_schedule_holds_every_combination_once():
    key = {"1": ONE, "2": NONE, "P1": ONE}
    runs = ac.make_schedule("main", key, ["m", "n"], 2, 1)
    assert len(runs) == len({(r["question"], r["agent"], r["model"], r["repeat"]) for r in runs}) == 16
    assert {r["question"] for r in ac.make_schedule("pilot", key, ["m"], 1, 1)} == {"P1"}
    assert runs == ac.make_schedule("main", key, ["m", "n"], 2, 1)


def test_route_and_leaks_are_read():
    def use(name, **i):
        return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": i}]}}
    r = ac.read_run([use("WebFetch", url="https://api.us.socrata.com/api/catalog/v1?q=x"),
                     use("WebFetch", url="https://github.com/PeterFriedrich/Edmonton-Open-Data-Landscape"),
                     {**DONE, "modelUsage": {"m": {"inputTokens": 5, "outputTokens": 2, "maxOutputTokens": 64000, "costUSD": 9}}}])
    assert r["reached_api"] and not r["used_our_search"] and len(r["opened_ours"]) == 1
    assert (r["n_calls"], r["tokens"]) == (2, {"m": 7})


@pytest.mark.parametrize("w,l,p", [(6, 0, .03125), (5, 0, .0625), (8, 1, .0390625), (7, 1, .0703125), (10, 2, .03857), (0, 0, 1), (3, 3, 1)])
def test_sign_test_matches_the_plan(w, l, p):
    assert ac.sign_test(w, l) == pytest.approx(p, abs=1e-4) == ac.sign_test(l, w)


def test_question_is_the_unit_and_left_out_runs_dont_count():
    def row(q, agent, found, excluded=False):
        return {"question": q, "agent": agent, "model": "m", "found": found, "excluded": excluded}
    c = ac.compare([row("1", "web", 0), row("1", "web", 1), row("1", "search", 1), row("1", "search", 1),
                    row("2", "web", 1, True), row("2", "search", 0)], {"1": ONE, "2": ONE})["m"]
    assert c["pairs"] == {"1": (0.5, 1)} and c["dropped"] == ["2"] and (c["wins"], c["ties"], c["losses"]) == (1, 0, 0)


LOCKED = "| 1 | T | Q? | q | `aaaa-1111` A | `bbbb-2222`, `dddd-4444`. **Not** `cccc-3333` |\n"


def test_key_must_match_the_locked_list():
    assert ac.key_problems(LOCKED, {"1": ONE, "P1": ONE}) == []
    for change in ({"needed": [[["eeee-5555"]]]}, {"wrong": []}, {"question": "Other?"}, {"phrases": ["x"]}, {"nothing": True}):
        assert ac.key_problems(LOCKED, {"1": {**ONE, **change}}), change
    assert ac.key_problems(LOCKED, {})
    two = LOCKED.replace("`aaaa-1111` A", "`aaaa-1111` `eeee-5555`")
    k = {**ONE, "needed": [[["aaaa-1111"]], [["eeee-5555"]]]}
    assert ac.key_problems(two, {"1": k}) == [] and ac.key_problems(two, {"1": {**k, "needed_by_link": True}})


def fake_phase(tmp_path, monkeypatch, status="ok", snapshots=("s1",)):
    """One web run on disk that named aaaa-1111; the newer snapshot s2 no longer has that dataset."""
    for name in ("s1", "s2"):
        (tmp_path / name).mkdir()
    monkeypatch.setattr(ac, "snapshot_dirs", lambda source: [tmp_path / "s1", tmp_path / "s2"])
    monkeypatch.setattr(ac, "load_raw", lambda d: [{"resource": {"id": "aaaa-1111"}}] if d.name == "s1" else [])
    monkeypatch.setattr(ac, "exists_live", lambda i: False)
    base = tmp_path / "pilot"
    run = {"order": 1, "question": "1", "agent": "web", "model": "m", "repeat": 1}
    folder = ac.run_folder(base, run) / "attempt1"
    folder.mkdir(parents=True)
    (folder / "record.json").write_text(json.dumps({"status": status}))
    done = {**DONE, "result": "Datasets: https://data.edmonton.ca/d/aaaa-1111", "duration_ms": 60000}
    (folder / "stdout.jsonl").write_text(json.dumps(init("web")) + "\n" + (json.dumps(done) if status == "ok" else ""))
    (base / "schedule.json").write_text(json.dumps([run]))
    (base / "batches.jsonl").write_text("".join(json.dumps({"snapshots": {"edmonton": s}}) + "\n" for s in snapshots))
    return base


def test_scored_against_the_snapshot_the_runs_used(tmp_path, monkeypatch):
    base = fake_phase(tmp_path, monkeypatch)
    ac.cmd_score(base, {"1": ONE})
    row, = json.loads((base / "scores.json").read_text())
    assert (row["found"], row["made_up"]) == (1, [])


def test_mixed_snapshots_are_refused(tmp_path, monkeypatch):
    with pytest.raises(SystemExit, match="different Edmonton snapshots"):
        ac.cmd_score(fake_phase(tmp_path, monkeypatch, snapshots=("s1", "s2")), {"1": ONE})


def test_timeout_is_not_fast_and_cheap(tmp_path, monkeypatch):
    base = fake_phase(tmp_path, monkeypatch, status="timeout")
    ac.cmd_score(base, {"1": ONE})
    row, = json.loads((base / "scores.json").read_text())
    assert (row["found"], row["minutes"], row["tokens"], row["list_price_usd"]) == (0, 10, None, None)


def test_changed_locked_file_is_refused(tmp_path):
    (tmp_path / ac.LOCKED).write_text(LOCKED)
    (tmp_path / ac.KEY).write_text(json.dumps({"1": ONE}))
    with pytest.raises(SystemExit, match="changed after the lock"):
        ac.load_key(tmp_path)


# ---- judging page ----

def asset(i, name):
    return {"link": f"https://data.edmonton.ca/x/{name}/{i}", "resource": {
        "id": i, "name": name, "type": "dataset", "description": "About <b>it</b>", "data_updated_at": "2026-01-02T00:00:00Z",
        "columns_name": ["Ward", "Hidden region"], "columns_field_name": ["ward", ":@computed_region_x"]}}


ASSETS = {i: asset(i, n) for i, n in (("aaaa-1111", "Needed"), ("bbbb-2222", "Also fine"), ("eeee-5555", "Extra"))}
KEY = {"1": ONE, "2": {**ONE, "needed_by_link": True}, "3": NONE}


def waiting(j, answer=None):
    return {"id": j, "question": "Q?", "item": j.split("|")[1], "answer": answer}


def test_page_item_shows_the_catalogue_entry_and_what_is_already_accepted():
    row, = ac.page_items([waiting("1|eeee-5555")], KEY, ASSETS)
    assert (row["title"], row["columns"], row["choices"]) == ("Extra", ["Ward"], ["fine", "wrong"])
    assert [a["title"] for a in row["accepted"]] == ["Needed", "Also fine"]


def test_page_item_outside_the_snapshot_still_shows_up():
    live = {"zz9z-zz9z": {"name": "Unlisted", "description": "d"}}
    a, b, c = ac.page_items([waiting("1|zz9z-zz9z"), waiting("1|yy9y-yy9y"), waiting("1|https://a.example/f.pdf")], KEY, ASSETS,
                            live=lambda i: live.get(i, {}))
    assert (a["title"], b["title"], c["url"]) == ("Unlisted", "yy9y-yy9y", "https://a.example/f.pdf")


def test_choices_follow_what_the_scorer_accepts():
    assert ac.choices("2|eeee-5555", KEY) == ["fine", "wrong", "needed"]
    assert ac.choices("3|says-none|0123", KEY) == ["yes", "no"]
    for v in ac.choices("2|eeee-5555", KEY):
        ac.score_answer("2", KEY["2"], "eeee-5555", KNOWN, {"2|eeee-5555": v}, set())


@pytest.fixture
def scored(tmp_path, monkeypatch):
    """One finished run that names an unlisted dataset and one whose wording decides."""
    monkeypatch.setattr(ac, "run_snapshot", lambda base: None)
    monkeypatch.setattr(ac, "load_raw", lambda snap: list(ASSETS.values()) + [asset("dddd-4444", "Depends")])
    monkeypatch.setattr(ac, "finished", lambda folder: (folder, {"status": "ok"}))
    monkeypatch.setattr(ac, "events", lambda f: [None])
    monkeypatch.setattr(ac, "exists_live", lambda i: True)
    monkeypatch.setattr(ac, "read_run", lambda e: {
        "answer": "Found with our search. Datasets: eeee-5555, dddd-4444", "opened_ours": [], "used_our_search": True, "reached_api": False,
        "tokens": {}, "list_price_usd": 0, "minutes": 1, "n_calls": 1})
    (tmp_path / "schedule.json").write_text(json.dumps([{"order": 1, "question": "1", "agent": "search", "model": "claude-x-1", "repeat": 1}]))
    ac.cmd_score(tmp_path, KEY)
    return tmp_path


def test_the_page_does_not_say_who_answered(scored):
    by = {t["item"]: t["answer"] for t in json.loads((scored / "to_judge.json").read_text())}
    assert by["eeee-5555"] is None and by["dddd-4444"].startswith("Found")
    (scored / "to_judge.json").write_text(json.dumps([waiting("1|eeee-5555")]))
    ac.cmd_judge_page(scored, KEY)
    page = (scored / "judging_page.html").read_text()
    assert "Extra" in page and "__ITEMS__" not in page and "<b>it</b>" not in page
    assert "claude-x-1" not in page and "Found with our search" not in page


def store(folder, *docs):
    f = folder / "store.jsonl"
    f.write_text("\n".join(json.dumps({"id": str(n), "data": d}) for n, d in enumerate(docs)))
    return f


def test_verdicts_reach_the_score_and_keep_their_time(scored):
    doc = {"id": "1|eeee-5555", "verdict": "wrong", "at": "2026-01-01T00:00:00Z"}
    ac.cmd_verdicts(scored, KEY, store(scored, doc))
    ac.cmd_score(scored, KEY)
    row, = json.loads((scored / "scores.json").read_text())
    assert row["wrong"] == ["eeee-5555"] and len(row["pending"]) == 1
    raw, = scored.glob("verdicts_store_*.json")
    assert json.loads(raw.read_text()) == [doc]


def test_a_verdict_the_scorer_would_not_accept_is_refused():
    with pytest.raises(SystemExit):
        ac.read_verdicts([{"id": "1|eeee-5555", "verdict": "needed"}], {"1|eeee-5555"}, KEY)


def test_a_verdict_no_longer_needed_is_reported_and_does_not_block_the_rest(scored, capsys):
    ac.cmd_verdicts(scored, KEY, store(scored, {"id": "1|gone-gone", "verdict": "fine"}, {"id": "1|eeee-5555", "verdict": "fine"}))
    assert json.loads((scored / "verdicts.json").read_text()) == {"1|eeee-5555": "fine"}
    assert "left out, no longer waiting for a verdict: 1|gone-gone" in capsys.readouterr().out


def test_a_partial_export_keeps_earlier_verdicts_and_a_cleared_one_goes(scored):
    (scored / "verdicts.json").write_text(json.dumps({"1|aaaa-0000": "fine", "1|eeee-5555": "wrong"}))
    ac.cmd_verdicts(scored, KEY, store(scored, {"id": "1|eeee-5555", "verdict": None}))
    assert json.loads((scored / "verdicts.json").read_text()) == {"1|aaaa-0000": "fine"}


def test_page_says_nothing_is_published_only_when_the_list_does():
    by_link = {**BASE, "needed": [[["url:police"]]], "needed_by_link": True}
    a, b = ac.page_items([waiting("4|eeee-5555"), waiting("3|eeee-5555")], {"3": NONE, "4": by_link}, ASSETS)
    assert (a["nothing"], [x["title"] for x in a["accepted"]]) == (False, ["a link matching police"])
    assert (b["nothing"], b["accepted"]) == (True, [])


def test_an_outage_stops_the_page_but_a_missing_id_does_not(monkeypatch):
    def answers(code):
        def f(url, timeout):
            raise ac.urllib.error.HTTPError(url, code, "", {}, None)
        monkeypatch.setattr(ac.urllib.request, "urlopen", f)
    answers(404)
    assert ac.live_view("zz9z-zz9z") == {}
    answers(503)
    with pytest.raises(ac.urllib.error.HTTPError):
        ac.live_view("zz9z-zz9z")
