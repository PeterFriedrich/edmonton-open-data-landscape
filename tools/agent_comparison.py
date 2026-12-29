#!/usr/bin/env python3
"""Run and score the agent comparison (T-37, docs/PLAN_agent_comparison.md).

    python -m tools.agent_comparison check                     # locked list and key agree
    python -m tools.agent_comparison search-only               # step 2, no Claude usage
    python -m tools.agent_comparison schedule --phase pilot --models A,B,C [--repeats 2]
    python -m tools.agent_comparison run --phase pilot [--limit N]
    python -m tools.agent_comparison score --phase pilot
    python -m tools.agent_comparison judge-page --phase pilot            # after score; publish the file it writes
    python -m tools.agent_comparison verdicts --phase pilot --store F    # F: the page's `verdicts` collection

Questions, answers and raw output are private until the runs end, so they live in
PRIVATE, never in this repo; tests use made-up questions. The key file is a
machine-readable copy of the locked list, and `check` (which every other command
runs first) stops if the two differ or the locked file's hash isn't in the plan.

Nothing is overwritten: a schedule is written once, and a repeated run gets the
next attempt folder. A run that dies (usage limit, outage) stops the batch and is
repeated by the next `run`; a run that hits the time limit counts as no answer.
"""
import argparse
import collections
import datetime
import hashlib
import json
import math
import os
import random
import re
import signal
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.records import SOURCES, load_raw, snapshot_dirs  # noqa: E402

PLAN = ROOT / "docs/PLAN_agent_comparison.md"
PRIVATE = Path("/home/opc/research/edmonton-open-data-landscape")
LOCKED = "agent_comparison_answers_LOCKED_2026-12-29.md"
KEY = "agent_comparison_key.json"
JUDGE_PAGE = ROOT / "tools/judging_page.html"
RUNS = "agent-comparison"
SERVER_CLONE = Path.home() / "edmonton-open-data-landscape-mcp"

PROMPT = ("A question about Edmonton, Alberta: {question}\n\nName the open datasets that answer this, best first, at most 5, each with its id or link. "
          "If none is published, say so. End with one line that starts with \"Datasets:\" and holds only those ids or links, "
          "or \"Datasets: none\".")
SERVER, SERVER_URL = "open-data-search", "http://127.0.0.1:8765/mcp"
SEARCH_TOOL = f"mcp__{SERVER}__search_datasets"
AGENTS = {"web": {"tools": ["WebFetch", "WebSearch"], "servers": []},
          "search": {"tools": ["WebFetch", "WebSearch", SEARCH_TOOL], "servers": [SERVER]}}
TIME_LIMIT = 600
MAX_NAMED = 5
OUR_PAGES = ("edmonton-open-data-landscape", "alberta-open-data-landscape", "peterfriedrich.github.io")
CATALOGUE_API = ("api.us.socrata.com", "data.edmonton.ca/api/")
PORTAL_HOSTS = ("data.edmonton.ca", "api.us.socrata.com")

ID = re.compile(r"(?<![\w-])[a-z0-9]{4}-[a-z0-9]{4}(?![\w-])")
# Where a dataset id sits in a portal link; elsewhere a word like "open-data" has the same shape.
ID_PLACE = re.compile(r"/(?:d|resource|api/views|api/v3/views|stories/s/[^/]+|(?!stories/)[^/]+/[^/]+)/([a-z0-9]{4}-[a-z0-9]{4})(?![\w-])")
TOKENS = ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens")
URL = re.compile(r"https?://[^\s<>\"'`|\])}]+")


# ---- the locked list and its key ----

def locked_rows(text):
    """{question number: (type, question, phrases, needed ids, other ids)} from the locked list's table."""
    rows = {}
    for line in text.splitlines():
        if re.match(r"\| \d+ \|", line):
            n, kind, q, phrase, needed, also = [c.strip() for c in line.strip("|").split("|")]
            rows[n] = (kind, q, phrase.split(" / "), set(ID.findall(needed)), set(ID.findall(also)))
    return rows


def group_ids(needed):
    return {i for group in needed for alt in group for i in alt if not i.startswith("url:")}


def key_problems(text, key):
    """Where the key differs from the locked list. Pilot questions (P1...) aren't in its table."""
    rows, out = locked_rows(text), []
    counted = {n: k for n, k in key.items() if not n.startswith("P")}
    if set(rows) != set(counted):
        out.append(f"questions differ: {sorted(set(rows) ^ set(counted))}")
    for n in sorted(set(rows) & set(counted), key=int):
        k = counted[n]
        mine = (k["type"], k["question"], k["phrases"], group_ids(k["needed"]),
                set(k["fine"]) | set(k["judge"]) | set(k["wrong"]))
        for name, a, b in zip(("type", "question", "phrases", "needed", "other ids"), rows[n], mine):
            if a != b:
                out.append(f"question {n}: {name} differs: locked {a}, key {b}")
        if bool(k["needed"]) == k["nothing"]:
            out.append(f"question {n}: needs either datasets or nothing=true")
        if k.get("needed_by_link") and len(k["needed"]) != 1:
            out.append(f"question {n}: needed_by_link works with one group only")
    return out


def load_key(private):
    text = (private / LOCKED).read_text()
    digest = hashlib.sha256(text.encode()).hexdigest()
    if digest not in PLAN.read_text():
        raise SystemExit(f"{LOCKED} has SHA-256 {digest}, which is not in {PLAN.name}: it changed after the lock")
    key = json.loads((private / KEY).read_text())
    if problems := key_problems(text, key):
        raise SystemExit("key differs from the locked list:\n" + "\n".join(problems))
    return key


# ---- running ----

def make_schedule(phase, key, models, repeats, seed):
    qs = [n for n in key if n.startswith("P") == (phase == "pilot")]
    runs = [{"question": q, "agent": a, "model": m, "repeat": r + 1}
            for q in qs for a in AGENTS for m in models for r in range(repeats)]
    random.Random(seed).shuffle(runs)
    return [{"order": i + 1, **r} for i, r in enumerate(runs)]


def command(agent, model):
    tools = AGENTS[agent]["tools"]
    cmd = ["claude", "-p", "--model", model, "--setting-sources", "", "--strict-mcp-config",
           "--tools", "WebSearch,WebFetch", "--allowedTools", ",".join(tools),
           "--output-format", "stream-json", "--verbose", "--no-session-persistence"]
    if AGENTS[agent]["servers"]:
        cmd += ["--mcp-config", json.dumps({"mcpServers": {SERVER: {"type": "http", "url": SERVER_URL}}})]
    return cmd


def events(path):
    """Parsed lines of a run's raw output. A killed run can end mid-line; that line is dropped and counted."""
    out, bad = [], 0
    for line in path.read_text(errors="replace").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            bad += bool(line.strip())
    return out, bad


def first(evs, **want):
    return next((e for e in evs if all(e.get(k) == v for k, v in want.items())), None)


def isolation_problems(init, agent, model):
    want = AGENTS[agent]
    got_servers = [(s.get("name"), s.get("status")) for s in init.get("mcp_servers", [])]
    out = []
    if sorted(init.get("tools", [])) != sorted(want["tools"]):
        out.append(f"tools {init.get('tools')}, expected {want['tools']}")
    if got_servers != [(s, "connected") for s in want["servers"]]:
        out.append(f"servers {got_servers}, expected {want['servers']} connected")
    if init.get("model") != model:
        out.append(f"model {init.get('model')}, expected {model}")
    return out


def run_status(evs, exit_code, timed_out, agent, model):
    """(status, reason). `isolation` and `failed` runs are never scored."""
    init, result = first(evs, type="system", subtype="init"), first(evs, type="result")
    if init and (problems := isolation_problems(init, agent, model)):
        return "isolation", "; ".join(problems)
    if timed_out:
        return ("timeout", f"hit {TIME_LIMIT} s") if init else ("failed", "timed out before starting")
    if not init or not result:
        return "failed", f"exit {exit_code}, no {'result' if init else 'first'} record"
    if exit_code or result.get("is_error"):
        return "failed", f"exit {exit_code}, {result.get('subtype')}: {str(result.get('result'))[:300]}"
    return "ok", ""


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def one_run(run, key, folder):
    """Runs one agent, leaves stdout.jsonl, stderr.txt and record.json in `folder`, returns the record."""
    folder.mkdir(parents=True)
    prompt = PROMPT.format(question=key[run["question"]]["question"])
    cmd = command(run["agent"], run["model"])
    # The parent session's variables (session id, effort, messaging socket) must not reach the agent.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "AI_AGENT", "ANTHROPIC_"))}
    record = {**run, "prompt": prompt, "command": cmd, "started": now(), "load": os.getloadavg()[0]}
    with tempfile.TemporaryDirectory(prefix="agent-") as cwd, \
            open(folder / "stdout.jsonl", "wb") as out, open(folder / "stderr.txt", "wb") as err:
        p = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=out, stderr=err, start_new_session=True)
        timed_out = False
        try:
            p.communicate(prompt.encode(), timeout=TIME_LIMIT)
        except subprocess.TimeoutExpired:
            timed_out = True
        finally:
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()
    evs, _ = events(folder / "stdout.jsonl")
    status, reason = run_status(evs, p.returncode, timed_out, run["agent"], run["model"])
    init = first(evs, type="system", subtype="init") or {}
    record |= {"ended": now(), "exit_code": p.returncode, "status": status, "reason": reason,
               "claude_code": init.get("claude_code_version"), "tools": init.get("tools"),
               "servers": init.get("mcp_servers"), "session_model": init.get("model")}
    (folder / "record.json").write_text(json.dumps(record, indent=1))
    return record


def run_folder(base, run):
    return base / f"{run['order']:03d}_q{run['question']}_{run['agent']}_{run['model']}_r{run['repeat']}"


def attempts(folder):
    """Records of a run's attempts, oldest first. A folder without a record (the script was killed) counts as failed."""
    out = []
    for d in sorted(folder.glob("attempt*"), key=lambda d: int(d.name[7:])):
        f = d / "record.json"
        out.append((d, json.loads(f.read_text()) if f.exists() else {"status": "failed", "reason": "no record"}))
    return out


def finished(folder):
    return next(((d, r) for d, r in attempts(folder) if r["status"] in ("ok", "timeout")), None)


def batch_info():
    commit = subprocess.run(["git", "-C", str(SERVER_CLONE), "rev-parse", "HEAD"], capture_output=True, text=True)
    return {"started": now(), "server_commit": commit.stdout.strip() or commit.stderr.strip(),
            "snapshots": {s: snapshot_dirs(s)[-1].name for s in SOURCES if snapshot_dirs(s)}, "load": os.getloadavg()}


def cmd_run(base, key, limit):
    schedule = json.loads((base / "schedule.json").read_text())
    todo = [r for r in schedule if not finished(run_folder(base, r))][:limit]
    batch = batch_info()
    with open(base / "batches.jsonl", "a") as f:
        f.write(json.dumps({**batch, "planned": [r["order"] for r in todo]}) + "\n")
    for i, run in enumerate(todo):
        folder = run_folder(base, run)
        record = one_run(run, key, folder / f"attempt{len(attempts(folder)) + 1}")
        print(f"{i + 1}/{len(todo)} {folder.name}: {record['status']} {record['reason']}", flush=True)
        if record["status"] not in ("ok", "timeout"):
            raise SystemExit("batch stopped: read the run's output before starting it again")


# ---- reading an answer ----

def is_portal(url):
    host = urllib.parse.urlsplit(url).hostname or ""
    return host in PORTAL_HOSTS


def final_list(answer):
    """The last "Datasets:" line, or None when there isn't one. Only this is scored: the prose also names datasets
    the agent ruled out. A list broken over lines ends at a blank line or at "Sources:", which web search asks for."""
    found = list(re.finditer(r"^[\s*_#>-]*Datasets[*_]*:", answer, re.M | re.I))
    return re.split(r"\n\s*\n|\n\W*Sources\b", answer[found[-1].end():].lstrip(" *_\n"))[0] if found else None


def named_items(answer, known):
    """What a text names, in order: known dataset ids, ids the catalogue snapshot doesn't have, links elsewhere.
    Plain words of the same shape ("open-data", "2011-2022") are not ids, so an unknown one counts
    only in a portal link, or when it mixes digits and letters."""
    items, elsewhere = [], set()

    def add(kind, value):
        if (kind, value) not in items:
            items.append((kind, value))

    for m in re.finditer(f"{URL.pattern}|{ID.pattern}", answer):
        text = m.group().rstrip(".,;:*_")
        if not text.startswith("http"):
            if text in known:
                if text not in elsewhere:
                    add("id", text)
            elif re.search(r"\d", text) and re.search(r"[a-z]", text) and text not in elsewhere:
                add("unknown", text)
        elif is_portal(text):
            place = ID_PLACE.match(urllib.parse.urlsplit(text).path)
            ids = [i for i in ID.findall(text) if i in known or place and i == place[1]]
            for i in ids:
                add("id" if i in known else "unknown", i)
            if not ids:
                add("link", text)
        else:
            elsewhere.update(ID.findall(text))
            add("link", text)
    return items


def read_run(evs):
    """The final answer, the route and the work, from a run's raw events."""
    result = first(evs, type="result") or {}
    calls = [c for e in evs if e.get("type") == "assistant"
             for c in e["message"].get("content", []) if c.get("type") == "tool_use"]
    fetched = [c["input"].get("url", "") for c in calls if c["name"] == "WebFetch"]
    raw = json.dumps(evs).lower()
    usage = result.get("modelUsage", {})
    return {"answer": result.get("result") or "", "calls": [{"tool": c["name"], "input": c["input"]} for c in calls],
            "n_calls": len(calls), "used_our_search": any(c["name"] == SEARCH_TOOL for c in calls),
            "reached_api": any(a in u for u in fetched for a in CATALOGUE_API),
            "opened_ours": sorted({u for u in fetched if any(p in u.lower() for p in OUR_PAGES)}),
            "mentions_ours": [p for p in OUR_PAGES if p in raw],
            "tokens": {m: sum(u.get(k, 0) for k in TOKENS) for m, u in usage.items()},
            "output_tokens": sum(u.get("outputTokens", 0) for u in usage.values()),
            "list_price_usd": result.get("total_cost_usd"), "minutes": round(result.get("duration_ms", 0) / 60000, 2)}


# ---- scoring ----

def meets(alt, ids, links):
    return all(any(re.search(want[4:], u) for u in links) if want.startswith("url:") else want in ids for want in alt)


def depends_on_wording(j):
    return j.count("|") == 2


def judging_id(question, item, answer=None):
    """The same item on the same question is judged once. When the wording decides, once per answer."""
    tail = "|" + hashlib.sha256(answer.encode()).hexdigest()[:12] if answer is not None else ""
    return f"{question}|{item}{tail}"


def score_answer(n, k, answer, known, verdicts, gone):
    """found (0 to 1, or None until judged), wrong, made_up and what the owner still has to judge.
    `gone` holds unknown ids the live portal says don't exist; other unknown ids go to the owner."""
    listed = final_list(answer)
    items = named_items(answer if listed is None else listed, known)[:MAX_NAMED]
    says_none_itself = listed is not None and not items and re.match(r"\W*none\b", listed, re.I)
    ids, links = {v for t, v in items if t == "id"}, [v for t, v in items if t == "link"]
    wrong, made_up, pending, judged_needed = [], [], [], False
    for kind, v in items:
        if v in group_ids(k["needed"]) or v in k["fine"] or (kind == "link" and any(
                meets([w], ids, [v]) for g in k["needed"] for alt in g for w in alt if w.startswith("url:"))):
            continue
        if v in k["wrong"]:
            wrong.append(v)
        elif kind == "unknown" and v in gone:
            made_up.append(v)
        else:
            j = judging_id(n, v, answer if v in k["judge"] else None)
            verdict = verdicts.get(j)
            if verdict is None:
                pending.append(j)
            elif verdict == "wrong":
                wrong.append(v)
            elif verdict == "needed" and k.get("needed_by_link"):
                judged_needed = True
            elif verdict != "fine":
                raise ValueError(f"verdict {verdict!r} for {j} isn't allowed here")
    if k["nothing"]:
        j = judging_id(n, "says-none", answer)
        says_none = "yes" if says_none_itself else verdicts.get(j) if answer.strip() else "no"
        if says_none is None:
            pending.append(j)
        elif says_none not in ("yes", "no"):
            raise ValueError(f"verdict {says_none!r} for {j} must be yes or no")
        found = 0.0 if says_none == "no" or wrong or made_up else None if pending else 1.0
    else:
        met = [any(meets(alt, ids, links) for alt in group) or judged_needed for group in k["needed"]]
        found = sum(met) / len(met)
        if k.get("needed_by_link") and found < 1 and pending:
            found = None
    return {"found": found, "wrong": wrong, "made_up": made_up, "pending": pending, "no_list": listed is None,
            "named": [v for _, v in items]}


def sign_test(wins, losses):
    """Two-sided exact p-value; ties are left out."""
    n = wins + losses
    if not n:
        return 1.0
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(max(wins, losses), n + 1)) / 2 ** n)


def compare(rows, key):
    """Per model: each question's mean for both agents, then wins, ties and losses for the search agent."""
    out = {}
    for model in sorted({r["model"] for r in rows}):
        by = collections.defaultdict(list)
        for r in rows:
            if r["model"] == model and not r["excluded"] and r["found"] is not None:
                by[r["question"], r["agent"]].append(r["found"])
        pairs, dropped = {}, []
        for n in {r["question"] for r in rows if r["model"] == model}:
            if by[n, "web"] and by[n, "search"]:
                pairs[n] = tuple(sum(by[n, a]) / len(by[n, a]) for a in ("web", "search"))
            else:
                dropped.append(n)
        types = collections.defaultdict(lambda: [0, 0, 0])
        for n, (web, ours) in pairs.items():
            types[key[n]["type"]][0 if ours > web else 1 if ours == web else 2] += 1
        w, t, l = (sum(v[i] for v in types.values()) for i in range(3))
        out[model] = {"pairs": pairs, "dropped": sorted(dropped), "wins": w, "ties": t, "losses": l,
                      "by_type": dict(types), "p": sign_test(w, l)}
    return out


def exists_live(i):
    """Whether the portal has this id. None when it can't be told (an outage isn't a made-up id)."""
    try:
        with urllib.request.urlopen(f"https://data.edmonton.ca/api/views/{i}.json", timeout=20):
            return True
    except urllib.error.HTTPError as e:
        return {404: False, 403: True}.get(e.code)
    except OSError:
        return None


def run_snapshot(base):
    """The Edmonton snapshot the runs used. Scoring against a later one would call a withdrawn dataset made up."""
    names = {json.loads(line)["snapshots"]["edmonton"] for line in (base / "batches.jsonl").read_text().splitlines()}
    if len(names) != 1:
        raise SystemExit(f"the batches used different Edmonton snapshots: {sorted(names)}")
    return next(d for d in snapshot_dirs("edmonton") if d.name in names)


def cmd_score(base, key):
    known = {a["resource"]["id"] for a in load_raw(run_snapshot(base))}
    f = base / "verdicts.json"
    verdicts = json.loads(f.read_text()) if f.exists() else {}
    schedule, rows, missing = json.loads((base / "schedule.json").read_text()), [], 0
    for run in schedule:
        done = finished(run_folder(base, run))
        if not done:
            missing += 1
            continue
        got = read_run(events(done[0] / "stdout.jsonl")[0])
        gone = {v for t, v in named_items(final_list(got["answer"]) or got["answer"], known) if t == "unknown" and exists_live(v) is False}
        if done[1]["status"] == "timeout":  # killed before it reported its work, so 0 would read as fast and cheap
            got |= {"minutes": TIME_LIMIT / 60, "tokens": None, "list_price_usd": None}
        rows.append({**run, "status": done[1]["status"], **got,
                     **score_answer(run["question"], key[run["question"]], got["answer"], known, verdicts, gone),
                     "excluded": run["agent"] == "web" and bool(got["opened_ours"])})
    (base / "scores.json").write_text(json.dumps(rows, indent=1))
    pending = sorted({j for r in rows for j in r["pending"]})
    # No agent, model or run number: the judge must not see who answered.
    answers = {j: next(r["answer"] for r in rows if j in r["pending"]) for j in pending}
    (base / "to_judge.json").write_text(json.dumps(
        [{"id": j, "question": key[j.split("|")[0]]["question"], "item": j.split("|")[1],
          # An answer's wording often gives its agent away, so it goes along only where the verdict depends on it.
          "answer": answers[j] if depends_on_wording(j) else None} for j in pending], indent=1))
    print(f"{len(rows)} of {len(schedule)} runs scored, {missing} not run, {sum(r['excluded'] for r in rows)} left out "
          f"(opened our pages), {sum(r['status'] == 'timeout' for r in rows)} timed out, "
          f"{sum(r['no_list'] and r['status'] == 'ok' for r in rows)} without a final list, {len(pending)} items to judge")
    if pending or missing:
        print("PROVISIONAL: not every run is in or judged")
    for model, c in compare(rows, key).items():
        print(f"\n{model}: search agent better on {c['wins']}, same on {c['ties']}, worse on {c['losses']} questions, "
              f"p = {c['p']:.3f}" + (f"; no pair yet for {', '.join(c['dropped'])}" if c["dropped"] else ""))
        for kind, (w, t, l) in c["by_type"].items():
            print(f"  {kind}: {w} better, {t} same, {l} worse")
        for agent in AGENTS:
            rs = [r for r in rows if r["model"] == model and r["agent"] == agent and not r["excluded"]]
            if not rs:
                continue
            timed = sum(r["tokens"] is None for r in rs)

            def mean(f):
                vals = [f(r) for r in rs if r["tokens"] is not None]
                return sum(vals) / len(vals) if vals else float("nan")
            print(f"  {agent}: {len(rs)} runs, {sum(len(r['wrong']) for r in rs)} wrong, "
                  f"{sum(len(r['made_up']) for r in rs)} made up; {sum(r['minutes'] for r in rs) / len(rs):.1f} min per run; "
                  f"per finished run ({timed} timed out) {mean(lambda r: r['n_calls']):.1f} tool calls, "
                  f"{mean(lambda r: sum(r['tokens'].values())):,.0f} tokens, "
                  f"${mean(lambda r: r['list_price_usd'] or 0):.2f} at API list price; "
                  f"used our search in {sum(r['used_our_search'] for r in rs)}, reached the API in {sum(r['reached_api'] for r in rs)}")


# ---- judging by the owner ----

def choices(j, key):
    n, item = j.split("|")[:2]
    if item == "says-none":
        return ["yes", "no"]
    return ["fine", "wrong"] + (["needed"] if key[n].get("needed_by_link") else [])


def live_view(i):
    """What the portal says about an id our snapshot lacks, {} if it's missing or private. An outage stops the page:
    the owner would judge a bare id, wrongly labelled as outside the catalogue."""
    try:
        with urllib.request.urlopen(f"https://data.edmonton.ca/api/views/{i}.json", timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code in (403, 404):
            return {}
        raise


def page_items(to_judge, key, assets, live=live_view):
    """What the judging page shows: the question, what is already accepted, and the item from the catalogue.
    Nothing about who named it."""
    out = []
    for t in to_judge:
        (n, item), k = t["id"].split("|")[:2], key[t["id"].split("|")[0]]
        row = {"id": t["id"], "doc": hashlib.sha256(t["id"].encode()).hexdigest()[:16], "question": t["question"],
               "accepted": [{"id": i, "title": assets[i]["resource"]["name"] if i in assets else i}
                            for i in sorted(group_ids(k["needed"])) + k["fine"]]
               + [{"id": w, "title": f"a link matching {w[4:]}"} for g in k["needed"] for alt in g for w in alt if w.startswith("url:")],
               "nothing": k["nothing"],
               "choices": choices(t["id"], key), "answer": t["answer"], "url": None, "columns": []}
        if item == "says-none":
            row |= {"title": "Does this answer say that nothing is published?", "kind": ""}
        elif item in assets:
            r = assets[item]["resource"]
            row |= {"title": r["name"], "kind": r["type"], "url": assets[item]["link"], "description": r["description"],
                    "updated": (r.get("data_updated_at") or "")[:10],
                    "columns": [c for c, f in zip(r["columns_name"], r["columns_field_name"]) if not f.startswith(":@")]}
        elif item.startswith("http"):
            row |= {"title": item, "kind": "web page or file", "url": item}
        else:
            v = live(item)
            row |= {"title": v.get("name", item), "kind": "not in the public catalogue", "url": f"https://data.edmonton.ca/d/{item}",
                    "description": v.get("description", "")}
        out.append(row)
    return out


def cmd_judge_page(base, key):
    assets = {a["resource"]["id"]: a for a in load_raw(run_snapshot(base))}
    items = page_items(json.loads((base / "to_judge.json").read_text()), key, assets)
    f = base / "judging_page.html"
    f.write_text(JUDGE_PAGE.read_text().replace("__ITEMS__", json.dumps(items).replace("<", "\\u003c")))
    print(f"{len(items)} items, saved {f}")


def read_verdicts(docs, ids, key):
    """({judging id: verdict, None if cleared}, ids that no longer wait for one) from the page's store."""
    out, stale = {}, []
    for d in docs:
        if d["id"] not in ids:
            stale.append(d["id"])
        elif d["verdict"] is not None and d["verdict"] not in choices(d["id"], key):
            raise SystemExit(f"verdict {d['verdict']!r} for {d['id']} isn't one of {choices(d['id'], key)}")
        else:
            out[d["id"]] = d["verdict"]
    return out, stale


def cmd_verdicts(base, key, store):
    f, docs = base / "verdicts.json", [json.loads(line)["data"] for line in store.read_text().splitlines() if line.strip()]
    waiting = {t["id"] for t in json.loads((base / "to_judge.json").read_text())}
    before = json.loads(f.read_text()) if f.exists() else {}
    new, stale = read_verdicts(docs, waiting | set(before), key)
    got = {j: v for j, v in (before | new).items() if v is not None}  # an export of part of the store loses nothing
    with open(base / f"verdicts_store_{now().replace(':', '')[:17]}.json", "x") as raw:  # with each verdict's time
        json.dump(docs, raw, indent=1)
    f.write_text(json.dumps(got, indent=1))
    print(f"{len(got)} verdicts saved ({len(set(before) - set(new))} from before, not in this export), "
          f"{len(waiting - set(got))} still waiting; now run score again")
    if stale:
        print(f"left out, no longer waiting for a verdict: {', '.join(stale)}")


# ---- step 2: the two searches without an agent ----

def portal_top(phrase, k):
    q = urllib.parse.urlencode({"domains": "data.edmonton.ca", "search_context": "data.edmonton.ca", "q": phrase, "limit": k})
    with urllib.request.urlopen(f"https://api.us.socrata.com/api/catalog/v1?{q}", timeout=30) as r:
        return [x["resource"]["id"] for x in json.load(r)["results"]]


def cmd_search_only(private, key, k=5):
    from src import search
    model, snap = search.load_model(), snapshot_dirs("edmonton")[-1]
    _, index = search.build_index("edmonton", snap, model, False)
    out = []
    for n, q in key.items():
        if n.startswith("P") or q["nothing"]:
            continue
        ours = [r["id"] for p in q["phrases"] for _, r in search.query_hits(p, {"e": index}, model, k)["e"]]
        portal = [i for p in q["phrases"] for i in portal_top(p, k)]
        share = lambda ids: sum(any(meets(a, ids, []) for a in g) for g in q["needed"]) / len(q["needed"])  # noqa: E731
        out.append({"question": n, "type": q["type"], "phrases": q["phrases"], "portal": portal, "ours": ours,
                    "portal_found": share(portal), "ours_found": share(ours)})
        print(f"question {n} ({q['type']}): portal {out[-1]['portal_found']:.2f}, ours {out[-1]['ours_found']:.2f}")
    w, l = (sum(f(r["ours_found"], r["portal_found"]) for r in out) for f in (lambda a, b: a > b, lambda a, b: a < b))
    print(f"ours better on {w}, same on {len(out) - w - l}, worse on {l} of {len(out)}")
    f = private / RUNS / f"search_only_{now().replace(':', '')[:17]}.json"
    f.parent.mkdir(exist_ok=True)
    f.write_text(json.dumps({"ran": now(), "snapshot": snap.name, "k": k, "rows": out}, indent=1))
    print(f"saved {f}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--private", type=Path, default=PRIVATE)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    sub.add_parser("search-only")
    for name in ("schedule", "run", "score", "judge-page", "verdicts"):
        p = sub.add_parser(name)
        p.add_argument("--phase", choices=["pilot", "main"], required=True)
        if name == "schedule":
            p.add_argument("--models", required=True, help="full model ids, comma-separated")
            p.add_argument("--repeats", type=int, default=1)
            p.add_argument("--seed", type=int, default=37)
        if name == "verdicts":
            p.add_argument("--store", type=Path, required=True, help="the page's verdicts collection, one document per line")
        if name == "run":
            p.add_argument("--limit", type=int, help="at most this many runs, then stop")
    args = ap.parse_args(argv)
    key = load_key(args.private)
    if args.cmd == "check":
        print(f"{len(key)} questions; the key matches the locked list")
    elif args.cmd == "search-only":
        cmd_search_only(args.private, key)
    else:
        base = args.private / RUNS / args.phase
        if args.cmd == "schedule":
            base.mkdir(parents=True, exist_ok=True)
            runs = make_schedule(args.phase, key, args.models.split(","), args.repeats, args.seed)
            with open(base / "schedule.json", "x") as f:  # "x": a schedule is never replaced
                json.dump(runs, f, indent=1)
            print(f"{len(runs)} runs scheduled in {base}")
        elif args.cmd == "run":
            cmd_run(base, key, args.limit)
        elif args.cmd == "judge-page":
            cmd_judge_page(base, key)
        elif args.cmd == "verdicts":
            cmd_verdicts(base, key, args.store)
        else:
            cmd_score(base, key)


if __name__ == "__main__":
    main()
