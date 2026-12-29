# Plan: finding datasets with and without our search (T-37)

**Status 2026-12-29: questions and answers locked, pilot run (18 of 18 finished), judged and scored; main runs on 2026-12-31, on Haiku, Sonnet and Opus.** Covers the agent half of T-37; the "people" half (the map beside data.edmonton.ca) needs its own
plan. `open-data-scape-labels` does all of it with the owner: questions, answers, runs, judging and score (owner, 2026-12-28; the first version had
`open-data-scape-main` run it).

## What it answers

1. What does an agent get when it looks for Edmonton open data on its own: how does it search, what does it find, what does it miss?
2. Does `search_datasets` change that: more of the right datasets, fewer wrong ones, less work?
3. A "before" for the search changes (T-21, T-22, T-24), so it runs before them.

The result is published whichever way it goes, including where our search loses or makes no difference.

## The two agents

Same model within a pair (full id pinned), same effort, same prompt, fresh session per run, started in an empty folder outside `/home/opc`.

| | Web only | Web + our search |
|---|---|---|
| Web search and page fetch | yes | yes |
| `search_datasets` | no | yes, never mentioned in the prompt |
| Shell, files | no | no |

**Prompt:** "A question about Edmonton, Alberta:" and the question, then: "Name the open datasets that answer this, best first, at most 5, each with its id or link. If none is
published, say so. End with one line that starts with "Datasets:" and holds only those ids or links, or "Datasets: none"." It doesn't name
the portal. The last sentence was added 2026-12-28, before any run: a trial answer also named datasets it had ruled out, and only the final list
is scored. The city was added the same day, after 3 pilot runs: the questions say "the City", so the web-only agent asked which one and stopped, while
the other agent learned it from our search's description. That pilot was stopped and kept, and the pilot started over.

**Isolation, checked 2026-12-28** with Claude Code 2.1.358 and Haiku 5.5:

- Both: `claude -p --setting-sources "" --strict-mcp-config --tools WebSearch,WebFetch --output-format stream-json --verbose`.
  The second adds `--mcp-config` with `http://127.0.0.1:8765/mcp`. Allow the same tools with `--allowedTools`.
- The web-only session listed two tools, no MCP server, and said nothing it was given mentions Edmonton or open data.
- **Don't use `--safe-mode`.** It drops our server even when `--mcp-config` names it, so both agents would be the same.
- The run script checks each run's first record (tools, servers) and stops if it isn't what that agent should have.
- Page fetch can read the City's catalogue API (`api.us.socrata.com`), cut at 100,000 characters. The portal's own search page comes back
  without results, because they load by script. So the web-only agent has a real route in, if it thinks of it.

**Limit to state:** no shell. A coding agent with one could query the API directly and might do better. A shell on this machine could also
reach our files and server, so testing that needs a separate sandbox.

## Questions and answers

- **14 counted questions**, plus 3 for the pilot that never count: 3 worded like the City, 4 worded differently, 2 needing several datasets,
  2 where the date matters, 1 whose answer is another publisher's, 2 where nothing is published.
- **The owner writes or replaces at least half.** The drafts came from a session that knows this catalogue.
- **None is taken from a search failure or success we already know** (T-21's swimming and pet licence examples). Those belong in a separate
  regression list.
- **The answer list is fixed before any run,** by reading the snapshot's titles, descriptions and columns with plain word filters, the City's own pages, and the
  owner's knowledge. Never from `search_datasets`, the map or the match list. "Nothing published" needs a second word list to back it.
- Each question gets its *needed* datasets and any *also fine* ones. Copies in a reviewed family labelled *versions* count as one
  (`data/families/kinds.csv`), unless the question asks for a particular year or area.
- **This repo is public, so questions and answers stay out of it until the runs end:** an agent on the web could find them. They live in
  `/home/opc/research/edmonton-open-data-landscape/`. Commit the locked file's SHA-256 here first, and the file itself afterwards.

## Steps

1. **Lock** questions, answers and the rules below (owner approves). Commit the hash.
   **Done for questions and answers, 2026-12-28:** `agent_comparison_answers_LOCKED_2026-12-28.md` in the private folder, SHA-256
   `5bd2f4781902b01b40b2d6298f5551f00f53330abdc59a88e00066b1e9d9255e`. A correction
   goes in a new dated file with its own hash.
   **Corrected 2026-12-29, before any main run:** one "also fine" dataset added, no needed one changed. The list in force is
   `agent_comparison_answers_LOCKED_2026-12-29.md`, SHA-256 `ce84cbbc79971adac603987602389e1ba0c9d59c1aea0af25d30015376bb9309`.
2. **Search-only check.** No agents and no Claude usage: a short search phrase per question, written at step 1, goes to the portal's own
   search (the catalogue API's `q`) and to ours, Edmonton only, top 5 each. It separates "better search" from "better agent".
3. **Pilot:** 3 questions × 2 agents × 3 models (Haiku, Sonnet, Opus) = 18 runs (owner, 2026-12-28; was one model, 6 runs). Check isolation, that
   answers can be scored, and the usage each run takes per model. The owner then picks the models for the main runs, names one of them the headline,
   and says go.
   **After the pilot, 2026-12-29:** replies from `search_datasets` were too long to read in 6 of 9 runs, so their length is fixed before the main runs
   (owner; T-48). Ranking is unchanged. The write-up says the tool was changed after the pilot and why.
   **Models, owner 2026-12-29:** `claude-haiku-5-5`, `claude-sonnet-5-6` and `claude-opus-5-6`; the headline is `claude-sonnet-5-6`.
   **Answer lists checked against the data, 2026-12-29:** a pilot answer scored 0 though it was right, because the lists were built from titles,
   descriptions and columns only. The category values inside every Edmonton dataset were then searched with word lists written first. No needed
   dataset changed.
4. **Main runs:** 14 × 2 agents × 2 repeats = 56 per model, 168 in all, one at a time, in shuffled order, 10-minute limit each. A run that hits the limit counts as
   no answer. A run that dies from a usage limit or outage is repeated and logged.
   Finish within one week, between two Friday 08:00 UTC snapshots, so the catalogue doesn't change: the owner chose 2026-12-31, on the
   2026-12-25 snapshot the answers were built from, so no re-check is needed. All runs end before 2027-01-01 08:00 UTC. Run in batches, because the runs share the owner's Claude usage with the other sessions. Ask
   `open-data-scape-main` to hold search deploys before the first run, and tell it when the last one ends.
5. **Judge.** A named dataset that isn't on the answer list goes to the owner on a page that hides which agent named it: fine or wrong. Fixed
   answers don't move. After `score`: `judge-page` writes the page into the private folder, the owner judges on the published private copy, and
   `verdicts` brings the saved verdicts back for the next `score`. The page shows the catalogue entry, not the answer, because an answer's wording
   often gives its agent away. The exception is a verdict that depends on the wording: there the answer is shown, so that verdict may not be blind.
6. **Score, write up,** and send the text to `portfolio`.

## What gets recorded

Everything, for every run, including pilot, failed, timed-out and repeated ones. Nothing is deleted or overwritten.

- **Per run:** the full raw output (every search, page fetched, tool reply and the final answer), the error output, and a small record: question id,
  agent, repeat, order, start and end time, exit status, exact command and prompt, Claude Code version, model ids, the tools and servers the
  session listed, tokens per model, tool calls.
- **Per batch:** snapshot date of each source, the search server's commit, machine load.
- **Judging:** every verdict with its time, and the hidden agent for each, joined only after judging ends.
- **Where:** raw files in the private `/home/opc/research/edmonton-open-data-landscape/agent-comparison/`, because they hold catalogue
  descriptions. At the pilot, check that they are really committed there and how big they are. The derived table (ids, titles, counts) is
  committed here after the runs.

## Measures

Per run, then averaged over the two repeats:

- **Needed datasets found**, as a share of the needed list. For "nothing published", 1 if it says so and offers no dataset as the answer, else 0.
  **This is the headline.**
- **Wrong datasets named**, and separately **made-up ones** (the id or link isn't on the portal).
- **Work:** tool calls, tokens for every model used (page fetch may use a second one), minutes. Minutes are a rough guide only: they depend on load.
- **Route:** what it searched, whether it reached the API, where it stopped. For the web + search agent, whether it used our tool at all.

**Leak check:** search every transcript for this repo's name and our pages. A web-only run that opened them is reported and left out of the headline.

## What we may claim (fixed before the runs)

The question is the unit, not the run: 14 pairs, not 56 results.

- The test below is for the headline model only, named before the main runs. Other models are reported as counts, with no significance claim.
- "Finds more" (or less) only if a two-sided sign test on the questions that differ gives p < 0.05: for example 6 to 0, 8 to 1 or 10 to 2.
- Otherwise "no clear difference in what it found", followed by the counts. Then the work measures, described without a significance claim.
- Always give wins, ties and losses by question type. Never a percentage without its count.
- Every write-up says: which models and which was the headline, one city, 14 questions chosen by the people who built the tool.

## The write-up

One page: the question asked, one table (found, wrong, made-up, work), wins/ties/losses by type, two or three questions side by side with
each agent's route, where our search lost, the limits, and how to repeat it.

Public: questions, answers, ids, titles, counts. Private: raw transcripts, which hold catalogue descriptions (`docs/DECISIONS.md`
2026-10-02); see "What gets recorded".

## Afterwards

- **T-21, T-22, T-24:** repeat step 2 on the same saved snapshot (`python -m src.search --source edmonton --snapshot <dir>`), old code against
  new. Repeat the agent runs only if that moves clearly.
- **T-38:** repeat with the installable version when it exists.
- **The site's search box:** the same phrases give a first check of what titles-only search misses.

## To build

One script, `tools/agent_comparison.py` (run, extract, score), with tests on saved example transcripts, and one judging page. The scorer's
tests must fail when a wrong or made-up id is counted as found.

## Owner decides

1. The questions and answer list. 2. The models and the headline one, after the pilot. 3. Whether the pilot's usage is
acceptable for 56 runs per model.
