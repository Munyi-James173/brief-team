"""Tests run the REAL ADK 2.15.1 Workflow + InMemoryRunner. Only the four LLM agents are
swapped for deterministic stubs (via build_workflow overrides) so no API key is needed."""
import asyncio
import ast
import json
from pathlib import Path

import pytest

from brief_team import config
from brief_team.config import TeamPaths
from brief_team.graph import build_workflow
from brief_team.runtime import node_outputs, resume, start
from brief_team.schemas import TaskRequest
from brief_team.tools import append_run_log, compute_weekly_review
from brief_team.schemas import RunLogEntry

PKG = Path(__file__).parent.parent / "src" / "brief_team"


def passing(score=92):
    return {"score": score, "verdict": "PASS", "target_agent": "none", "fixes": [],
            "checks": [{"name": "source_grounding", "passed": True, "note": ""}]}


def failing(target, score=60, fixes=("fix it",)):
    return {"score": score, "verdict": "REVISE", "target_agent": target, "fixes": list(fixes),
            "checks": [{"name": "source_grounding", "passed": target != "writer", "note": ""}]}


def good_brief(n=1):
    return (f"# Brief v{n}\n\n## 1. Executive Summary\n- Kickoff is 3 Dec [S1].\n\n"
            "## 2. Context & Verified Findings\n- Kickoff 3 Dec is in the notes [S1].\n\n"
            "## 3. Decisions Needed\n1. Confirm kickoff. Recommend yes [S1].\n\n"
            "## 4. Action Plan\n| Action | Owner | Due | Dependencies |\n| :--- | :--- | :--- | :--- |\n"
            "| Confirm kickoff | Dana | Tue 1 Dec [PROPOSED] | none [S1] |\n"
            "| Name budget owner | [TBD] | [TBD] | finance [S1] |\n\n"
            "## 5. Risks, Gaps & Open Questions\n- **[MISSING] budget** [S1]\n\n"
            "## 6. Source Index\n- [S1] notes.md:1 (kickoff)\n")


class Stubs:
    """Deterministic stand-ins for the four LLM agents; record every call."""

    def __init__(self, reports, brief_fn=None):
        self.reports = list(reports)
        self.brief_fn = brief_fn or good_brief
        self.calls = {"harvester": 0, "researcher": 0, "writer": 0, "checker": 0}
        self.inputs = {"writer": [], "harvester": []}

    def overrides(self):
        def harvester(inp):
            self.calls["harvester"] += 1
            self.inputs["harvester"].append(inp)
            return {"facts": [{"id": "I1", "text": "Kickoff 3 Dec", "source": "notes.md:1"}], "flags": ["[MISSING] budget"]}

        def researcher(inp):
            self.calls["researcher"] += 1
            return {"findings": [{"id": "E1", "claim": "ADK 2 has graph workflows", "url": "https://adk.dev", "date": "2026-11-26"}]}

        def writer(inp):
            self.calls["writer"] += 1
            self.inputs["writer"].append(inp)
            return {"brief_markdown": self.brief_fn(self.calls["writer"]), "cover_note": "Hi",
                    "recommended_call": "Confirm the kickoff."}

        def checker(inp):
            self.calls["checker"] += 1
            return self.reports.pop(0)

        return {"harvester": harvester, "researcher": researcher, "writer": writer, "checker": checker}


@pytest.fixture
def env(tmp_path):
    paths = TeamPaths(root=tmp_path)
    paths.memory.write_text("# Memory\n- Voice: direct\n", encoding="utf-8")
    notes = tmp_path / "notes.md"
    notes.write_text("Kickoff 3 Dec\nBudget unknown\n", encoding="utf-8")
    req = TaskRequest(request="Brief for Acme", notes=[str(notes)], urls=["https://adk.dev"])
    return paths, req


def run(paths, req, stubs, *decisions):
    async def go():
        h = await start(build_workflow(paths, overrides=stubs.overrides(), fetch_live_urls=False), req)
        snapshots = [h.paused]
        for d in decisions:
            h = await resume(h, d)
            snapshots.append(h.paused)
        return h, await h.state(), snapshots
    return asyncio.run(go())


def log_rows(paths):
    return [json.loads(l) for l in paths.runs_log.read_text().splitlines() if l.strip()] if paths.runs_log.exists() else []


def test_no_deprecated_adk_agents():
    banned = {"SequentialAgent", "ParallelAgent", "LoopAgent"}
    for f in PKG.glob("*.py"):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | \
                {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)} | \
                {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
        assert not (names & banned), f"{f.name} uses {names & banned}"


def test_model_and_env_key_policy(monkeypatch):
    assert config.DEFAULT_MODEL == "gemini-4-neon"
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(config.MissingApiKeyError) as e:
        config.get_api_key()
    assert "GEMINI_API_KEY" in str(e.value)
    monkeypatch.setenv("GEMINI_API_KEY", "secret-123")
    assert config.get_api_key() == "secret-123"
    assert "secret-123" not in (PKG / "config.py").read_text() and "AIza" not in "".join(
        p.read_text(encoding="utf-8") for p in PKG.glob("*.py"))


def test_real_agents_graph_compiles(tmp_path):
    wf = build_workflow(TeamPaths(root=tmp_path))  # real ADK Agent nodes on gemini-4-neon
    names = {n.name for n in wf.graph.nodes}
    assert {"harvester", "researcher", "writer", "checker", "join_context", "user_approval",
            "deliver_and_log", "quality_router"} <= names


def test_parallel_join_then_pause_before_anything_leaves(env):
    paths, req = env
    stubs = Stubs([passing()])
    async def go():
        h = await start(build_workflow(paths, overrides=stubs.overrides(), fetch_live_urls=False), req)
        return h
    h = asyncio.run(go())
    outs = dict(node_outputs(h))
    assert h.paused and "approval" in h.interrupt_id
    assert set(outs["join_context"]) == {"harvester_done", "researcher_done"}  # joined both branches
    assert stubs.calls == {"harvester": 1, "researcher": 1, "writer": 1, "checker": 1}
    assert not paths.briefs_dir.exists() or not list(paths.briefs_dir.glob("*"))  # nothing saved yet
    assert log_rows(paths) == []
    assert "approve | reject | revise" in h.approval_message


def test_hitl_approve_delivers_and_logs(env):
    paths, req = env
    stubs = Stubs([passing(92)])
    h, state, snaps = run(paths, req, stubs, "approve")
    assert snaps == [True, False]
    rows = log_rows(paths)
    assert len(rows) == 1 and rows[0]["first_pass_approved"] is True and rows[0]["rounds"] == 0
    assert rows[0]["score"] == 92 and rows[0]["status"] == "approved" and rows[0]["model"] == "gemini-4-neon"
    saved = list(paths.briefs_dir.glob("*.md"))
    assert len(saved) == 1 and "Brief v1" in saved[0].read_text()


def test_quality_loop_writer_fix_then_pass(env):
    paths, req = env
    stubs = Stubs([failing("writer"), passing(90)])
    h, state, _ = run(paths, req, stubs, "approve")
    assert stubs.calls == {"harvester": 1, "researcher": 1, "writer": 2, "checker": 2}
    assert "fix it" in stubs.inputs["writer"][1] and "PREVIOUS DRAFT" in stubs.inputs["writer"][1]
    row = log_rows(paths)[0]
    assert row["rounds"] == 1 and row["first_pass_approved"] is False and row["failed_agent"] == "writer"


def test_targeted_revision_reruns_only_the_root_cause_agent(env):
    paths, req = env
    stubs = Stubs([failing("harvester", fixes=("add the budget fact",)), passing(90)])
    run(paths, req, stubs, "approve")
    assert stubs.calls == {"harvester": 2, "researcher": 1, "writer": 2, "checker": 2}  # researcher NOT re-run
    assert "add the budget fact" in stubs.inputs["harvester"][1]


def test_quality_loop_hard_cap_at_two_rounds_then_escalates(env):
    paths, req = env
    stubs = Stubs([failing("writer", 60), failing("writer", 65), failing("writer", 70), passing()])
    h, state, snaps = run(paths, req, stubs)
    assert stubs.calls["checker"] == 3 and stubs.calls["writer"] == 3  # round 0,1,2 only; never round 3
    assert h.paused and "ESCALATED" in h.approval_message and "fix it" in h.approval_message
    assert state["total_rounds"] == 2 and state["escalated"] is True
    assert log_rows(paths) == []  # still awaiting the human


def test_reject_sends_nothing_and_logs(env):
    paths, req = env
    run(paths, req, Stubs([passing()]), "reject: wrong client")
    assert not list(paths.briefs_dir.glob("*")) if paths.briefs_dir.exists() else True
    row = log_rows(paths)[0]
    assert row["status"] == "rejected" and row["first_pass_approved"] is False and row["brief_path"] is None


def test_user_revise_loops_back_then_approve(env):
    paths, req = env
    stubs = Stubs([passing(90), passing(95)])
    h, state, snaps = run(paths, req, stubs, "revise: shorten the summary", "approve")
    assert snaps == [True, True, False]
    assert "USER FEEDBACK: shorten the summary" in stubs.inputs["writer"][1]
    row = log_rows(paths)[0]
    assert row["user_revisions"] == 1 and row["first_pass_approved"] is False and row["score"] == 95


def test_workspace_delivery_is_prepared_never_sent(env):
    paths, req = env
    req = req.model_copy(update={"delivery": "gmail_draft"})
    run(paths, req, Stubs([passing()]), "approve")
    payload = json.loads(next(paths.briefs_dir.glob("*.workspace.json")).read_text())
    assert payload["status"] == "prepared_not_sent" and payload["target"] == "gmail_draft"


def test_empty_branch_is_skipped_but_graph_still_joins(env):
    paths, req = env
    req = req.model_copy(update={"urls": [], "questions": []})  # internal-only task
    stubs = Stubs([passing()])
    run(paths, req, stubs, "approve")
    assert stubs.calls["researcher"] == 0 and stubs.calls["harvester"] == 1 and len(log_rows(paths)) == 1


def test_weekly_review_metrics_and_read_only(tmp_path):
    log = tmp_path / "runs.jsonl"
    def entry(i, fp, score, failed):
        return RunLogEntry(run_id=str(i), timestamp=__import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).isoformat(), version="v1", score=score,
            rounds=len(failed), user_revisions=0, failed_agent=failed[0] if failed else None,
            failed_agents=failed, first_pass_approved=fp, review_minutes=3, execution_mode="t",
            status="approved", decision="approve", delivery="markdown", model="m")
    for e in [entry(1, True, 90, []), entry(2, False, 88, ["writer"]), entry(3, False, 86, ["writer", "researcher"]),
              entry(4, True, 94, [])]:
        append_run_log(e, log)
    before = log.read_text()
    r = compute_weekly_review(log)
    assert r["total_runs"] == 4 and r["first_pass_approval_rate"] == 50.0 and r["avg_score"] == 89.5
    assert r["weakest_agent"] == "writer" and r["failures_by_agent"] == {"writer": 2, "researcher": 1}
    assert "Writer" in r["proposal"]
    assert log.read_text() == before


def test_pending_runs_validate_and_do_not_distort_first_pass_rate(tmp_path):
    import datetime as dt
    log = tmp_path / "runs.jsonl"
    def entry(i, status, fp):
        return RunLogEntry(run_id=str(i), timestamp=dt.datetime.now(dt.timezone.utc).isoformat(),
                           version="v1", score=88, rounds=1, user_revisions=0, failed_agent="writer",
                           failed_agents=["writer"], first_pass_approved=fp, review_minutes=0,
                           execution_mode="antigravity_skills", status=status,
                           decision="pending" if status == "awaiting_user_approval" else "approve",
                           delivery="markdown", model="gemini-4-neon")
    append_run_log(entry(1, "awaiting_user_approval", False), log)
    r = compute_weekly_review(log)
    assert r["total_runs"] == 1 and r["pending_runs"] == 1 and r["first_pass_approval_rate"] is None
    append_run_log(entry(2, "approved", True), log)
    r = compute_weekly_review(log)
    assert r["pending_runs"] == 1 and r["first_pass_approval_rate"] == 100.0  # pending run ignored


# =============================== v2 + v3 =====================================
from brief_team.graph import make_agents  # noqa: E402
from brief_team.tools import (deterministic_pre_check, fetch_url_text, read_workspace_hook,  # noqa: E402
                              render_scorecard, strip_scorecard, verify_claim_audit)


def audit(quote, status="SUPPORTED", claim="Kickoff is 3 Dec"):
    return {"claim": claim, "cited_ids": ["S1"], "source_quote": quote, "status": status}


def with_audit(report, *entries):
    return {**report, "claim_audit": list(entries)}


def test_fake_quote_forces_revise_even_with_score_95(env):
    paths, req = env
    stubs = Stubs([with_audit(passing(95), audit("ADK covers every pain point natively")),
                   with_audit(passing(95), audit("Kickoff 3 Dec"))])
    run(paths, req, stubs, "approve")
    assert stubs.calls["checker"] == 2 and stubs.calls["writer"] == 2
    assert "Claim not supported by its source (UNSUPPORTED)" in stubs.inputs["writer"][1]
    assert log_rows(paths)[0]["rounds"] == 1


def test_checker_marked_overclaim_blocks_pass_even_with_valid_quote(env):
    paths, req = env
    stubs = Stubs([with_audit(passing(96), audit("Kickoff 3 Dec", status="OVERCLAIM")),
                   with_audit(passing(96), audit("Kickoff 3 Dec"))])
    run(paths, req, stubs, "approve")
    assert stubs.calls["writer"] == 2 and "(OVERCLAIM)" in stubs.inputs["writer"][1]


def test_pre_check_critical_issue_blocks_pass(env):
    paths, req = env
    broken = lambda n: good_brief(n).replace("[S1]", "[S9]", 1) if n == 1 else good_brief(n)  # noqa: E731
    stubs = Stubs([passing(95), passing(95)], brief_fn=broken)
    run(paths, req, stubs, "approve")
    assert stubs.calls["writer"] == 2
    assert "citations without a Source Index entry" in stubs.inputs["writer"][1]


def test_scorecard_is_on_top_computed_by_code_and_logged(env):
    paths, req = env
    stubs = Stubs([with_audit(passing(92), audit("Kickoff 3 Dec"))])
    h, state, _ = run(paths, req, stubs, "approve")
    text = next(paths.briefs_dir.glob("*.md")).read_text()
    assert text.index("## Quick-Approve Scorecard") < text.index("## 1. Executive Summary")
    assert "READY (Checker 92/100)" in text and "1/1 claims supported, 0 overclaims" in text
    assert "Recommended call:** Confirm the kickoff." in text and "Proposed dates 1" in text
    row = log_rows(paths)[0]
    assert row["proposed_dates"] == ["Confirm kickoff -> Tue 1 Dec [PROPOSED]"]
    assert any(i.startswith("TBD: Name budget owner") for i in row["unresolved_items"])
    assert any(i.startswith("FLAG: ") and "[MISSING]" in i for i in row["unresolved_items"])
    assert row["reading_minutes"] and row["reading_minutes"] > 0
    assert state["final_check"]["scorecard_ok"] is True


def test_escalated_scorecard_says_so(env):
    paths, req = env
    stubs = Stubs([failing("writer", 60), failing("writer", 65), failing("writer", 70)])
    h, state, _ = run(paths, req, stubs)
    assert "ESCALATED, defects remain" in h.approval_message


def test_independent_checker_model_temperature_and_search_tool():
    a = make_agents(model="gemini-4-neon", checker_model="gemini-4-hydrogen")
    assert a["checker"].model == "gemini-4-hydrogen" and a["writer"].model == "gemini-4-neon"
    assert a["checker"].generate_content_config.temperature == 0.0
    assert any(getattr(t, "name", "") == "google_search" for t in a["researcher"].tools)
    assert a["researcher"].output_schema is None and a["checker"].output_schema is not None


def test_pre_check_unit_flags_problems_and_extracts_tracker_items():
    bad = "# T\n## 1. Executive Summary\n- uncited claim\n## 2. Context & Verified Findings\n- ok [S5]\n"
    r = deterministic_pre_check(bad, {"flags": ["[MISSING] x"]}, {}, require_scorecard=True)
    joined = " ".join(r["critical_issues"])
    assert "missing sections" in joined and "without a citation" in joined
    assert "Scorecard missing" in joined or "Scorecard" in joined
    ok = deterministic_pre_check(good_brief(), {"flags": ["[MISSING] budget"]}, {})
    assert ok["critical_issues"] == [] and ok["decisions"] == 1 and len(ok["proposed_dates"]) == 1


def test_verify_claim_audit_downgrades_missing_quotes_only():
    corpus = "13: > We think a 6-week pilot is realistic, starting the week of 30 Nov."
    out = verify_claim_audit([audit("6-week pilot is realistic"), audit("a 12-week pilot"),
                              audit("", status="SUPPORTED"), audit("6-week pilot", status="OVERCLAIM")], corpus)
    assert [o["status"] for o in out] == ["SUPPORTED", "UNSUPPORTED", "UNSUPPORTED", "OVERCLAIM"]
    assert "not found" in out[1]["verification_note"]


def test_scorecard_helpers_are_idempotent():
    chk = deterministic_pre_check(good_brief(), {"flags": ["[MISSING] budget"]}, {})
    card = render_scorecard(good_brief(), chk, escalated=False, score=90, claim_audit=[], recommended_call="Go.")
    once = good_brief().replace("## 1.", card + "\n\n## 1.", 1)
    assert strip_scorecard(once) == good_brief() and "no claim audit returned" in card


def test_fetch_url_text_ok_error_and_non_http(monkeypatch):
    import requests

    class R:
        status_code = 200
        text = "<html><script>evil()</script><style>x{}</style><h1>Graphs &amp; loops</h1><p>RequestInput pauses</p></html>"

    monkeypatch.setattr(requests, "get", lambda *a, **k: R())
    ok = fetch_url_text("https://example.test/x")
    assert ok["status"] == "ok" and ok["text"] == "Graphs & loops RequestInput pauses" and ok["fetched_at"]

    def boom(*a, **k):
        raise requests.ConnectionError("no network")

    monkeypatch.setattr(requests, "get", boom)
    err = fetch_url_text("https://example.test/x")
    assert err["status"] == "error" and "ConnectionError" in err["error"] and err["text"] == ""
    assert fetch_url_text("file:///etc/passwd")["status"] == "error"


def test_workspace_hook_not_connected_then_cached_export(tmp_path):
    r = read_workspace_hook("gmail:thread-42", tmp_path)
    assert r["status"] == "not_connected" and "Customizations" in r["note"]
    (tmp_path / "gmail_thread-42.md").write_text("From Marcus: 6 weeks", encoding="utf-8")
    r2 = read_workspace_hook("gmail:thread-42", tmp_path)
    assert r2["status"] == "ok" and "6 weeks" in r2["text"]


def test_unconnected_workspace_source_becomes_missing_in_harvester_input(env):
    paths, req = env
    req = req.model_copy(update={"notes": req.notes + ["gmail:thread-42"]})
    stubs = Stubs([passing()])
    run(paths, req, stubs, "approve")
    assert "[MISSING] gmail:thread-42 is not connected" in stubs.inputs["harvester"][0]


def test_weekly_review_carries_unresolved_and_proposed_items(tmp_path):
    import datetime as dt
    log = tmp_path / "runs.jsonl"
    def entry(i, unresolved, proposed):
        return RunLogEntry(run_id=str(i), timestamp=dt.datetime.now(dt.timezone.utc).isoformat(), version="v3",
                           score=90, rounds=0, user_revisions=0, failed_agent=None, failed_agents=[],
                           first_pass_approved=True, review_minutes=1, execution_mode="t", status="approved",
                           decision="approve", delivery="markdown", model="m",
                           unresolved_items=unresolved, proposed_dates=proposed)
    append_run_log(entry(1, ["TBD: pick owner", "FLAG: budget"], ["kickoff -> Tue 1 Dec [PROPOSED]"]), log)
    append_run_log(entry(2, ["TBD: pick owner"], []), log)
    r = compute_weekly_review(log)
    assert r["open_unresolved_items"] == ["TBD: pick owner", "FLAG: budget"]  # de-duplicated, carried forward
    assert r["pending_proposed_dates"] == ["kickoff -> Tue 1 Dec [PROPOSED]"]


def test_best_excerpt_finds_the_relevant_passage_deep_in_a_long_page():
    from brief_team.tools import best_excerpt
    filler = " ".join(f"Navigation item number {i} is unrelated." for i in range(400))
    page = filler + " A cycle must contain at least one routed edge. " + filler
    ex = best_excerpt(page, "Can a loop cycle be capped with a routed edge?", 600)
    assert "A cycle must contain at least one routed edge." in ex and len(ex) <= 650


def test_evidence_files_feed_researcher_and_claim_verification(env):
    paths, req = env
    ev = paths.root / "evidence.md"
    ev.write_text("Gemini 4 Neon (`gemini-4-neon`) generally available (GA) on November 18, 2026.", encoding="utf-8")
    req = req.model_copy(update={"evidence_files": [str(ev)]})
    seen = {}
    stubs = Stubs([with_audit(passing(93), audit("gemini-4-neon generally available (GA)", claim="Neon is GA")),])
    base = stubs.overrides()
    orig = base["researcher"]
    base["researcher"] = lambda inp: (seen.setdefault("in", inp), orig(inp))[1]
    stubs.overrides = lambda: base
    run(paths, req, stubs, "approve")
    assert "CAPTURED EVIDENCE FILES" in seen["in"] and "generally available" in seen["in"]
    assert stubs.calls["checker"] == 1 and stubs.calls["writer"] == 1  # quote verified in the evidence file
