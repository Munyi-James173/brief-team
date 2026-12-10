# Brief Team

A small team of five AI agents that turns raw notes, links and threads into a sourced, executive-ready
**Client/Project Brief & Action Plan**, then stops and waits for your approval before anything leaves.
Built on Google ADK 2.x (graph workflow) with Gemini 4 Neon.

## What it solves

You gather scattered notes, emails and links, then spend hours turning them into a brief. The team does the
gathering and drafting. You spend about two minutes on a scorecard and approve, reject or ask for changes.

- **Lead** (you talk only to Lead) plans the run, routes work, owns the approval gate and the log.
- **Harvester** and **Researcher** work in parallel: your own notes vs. live web sources.
- **Writer** drafts the brief in your voice with a citation on every claim.
- **Checker** audits every claim against the sources. A claim whose quote is not in the sources cannot pass.
  If it fails, the exact fixes go back to the right agent. Max 2 rounds, then it comes to you with what is wrong.

## Install in 3 steps

```powershell
# 1. Create the environment and install (Python 3.11+, uv)
uv venv; uv pip install -e ".[dev]"

# 2. Set your key in your own shell. It is read from the environment only, never stored.
$env:GEMINI_API_KEY = "<your key>"

# 3. Check the graph, then run a task
.\.venv\Scripts\brief-team.exe inspect-graph
.\.venv\Scripts\brief-team.exe run --request "Brief for Acme" --notes briefs\sample_inputs\acme_adk_migration_notes.md --url https://adk.dev/graphs/routes/
```

`run` prints every node's output and the Checker score, then pauses with the Quick-Approve Scorecard. Reply
`approve`, `reject` or `revise: <feedback>`. Only `approve` saves the brief to `briefs/`. Delivery is local
Markdown by default; `--delivery gmail_draft|gdoc` only prepares a payload file and never sends.

## Use it inside Google Antigravity instead

Open this folder as the workspace. The five skills in `.agents/skills/` (`brief-lead`, `brief-harvester`,
`brief-researcher`, `brief-writer`, `brief-checker`) load automatically. Ask Antigravity to run the brief team on your notes.

## The weekly improvement loop

`brief-team weekly-review` reads `runs.jsonl` and reports first-pass approval rate, average Checker score, the
weakest agent and ONE proposed prompt change. It also carries forward every open `[TBD]` item, unresolved flag and
`[PROPOSED]` date. It edits nothing: you say yes or no.

## What is inside

| Part | Where |
|---|---|
| ADK 2.x graph (fan-out, join, routing, loop-back capped at 2, human pause) | `src/brief_team/graph.py` |
| Deterministic tools (live URL fetch, claim verification, pre-check, scorecard, log) | `src/brief_team/tools.py` |
| Agent prompts (JOB, INPUT, OUTPUT, DONE WELL, NEVER) | `src/brief_team/prompts.py` |
| Team memory read before every run | `memory.md` |
| Run log, one JSON line per run | `runs.jsonl` |
| Example runs v1, v2, v3 on the same task | `briefs/` |

## Settings

`BRIEF_TEAM_MODEL` (default `gemini-4-neon`), `BRIEF_TEAM_CHECKER_MODEL` (run the Checker on a different model),
`BRIEF_TEAM_SCORECARD=off` (disable the scorecard), `BRIEF_TEAM_WORKSPACE_CACHE` (folder with Gmail/Docs exports).

## Honest status

The graph, the tools and the safety rules are covered by 29 tests that run the real ADK Workflow and Runner with the
four LLM calls stubbed. The live Gemini call path (`single_turn` agents with structured output, Google Search
grounding) has been built and compile-checked but not yet run end to end with a real key. Gmail and Docs are hooks
that read local exports until you connect the plugins.
