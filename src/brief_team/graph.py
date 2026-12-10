"""The team as an ADK 2.x graph Workflow (no SequentialAgent / ParallelAgent / LoopAgent).

Nodes: lead_intake, gates, harvester, researcher, join_context (JoinNode), writer, checker,
quality_router, approval_packet, user_approval (human pause), deliver_and_log.
Edges carry typed handoffs; the quality loop is a loop-back edge capped at 2 rounds.
v2: independent Checker + deterministic claim verification, live fetch + Google Search for the
Researcher, workspace hooks for the Harvester, [PROPOSED] dates, decision tracking.
v3: a Quick-Approve Scorecard built by code above section 1.
"""
import json
import re
import time
from datetime import datetime, timezone
from typing import Any, Callable

from google.adk import Agent, Context, Event, Workflow
from google.adk.events import EventActions, RequestInput
from google.adk.tools import google_search
from google.adk.workflow import START, JoinNode, node
from google.genai import types

from .config import (CHECKER_MODEL, CHECKER_TEMPERATURE, DEFAULT_MODEL, MAX_QUALITY_ROUNDS,
                     PASS_SCORE_THRESHOLD, SCORECARD_ENABLED, TEAM_VERSION, TeamPaths)
from .prompts import (CHECKER_PROMPT, HARVESTER_PROMPT, RESEARCHER_PROMPT, WRITER_PROMPT,
                      load_memory)
from .schemas import (BriefDraft, CheckReport, ExternalEvidencePack, InternalContextPack,
                      RunLogEntry, TaskRequest, TaskSpec)
from .tools import (append_run_log, best_excerpt, build_corpus, deterministic_pre_check,
                    fetch_urls_batch, insert_scorecard, load_internal_text,
                    prepare_workspace_payload, read_local_sources, render_scorecard,
                    save_brief_markdown, strip_scorecard, verify_claim_audit)

AGENT_NAMES = ("harvester", "researcher", "writer", "checker")

# google_search and a response schema do not reliably combine, so the Researcher answers in JSON
# text that researcher_done validates against ExternalEvidencePack.
RESEARCHER_JSON_SUFFIX = (
    "\n\nReply with ONLY one JSON object matching this schema, no prose, no code fence:\n"
    + json.dumps(ExternalEvidencePack.model_json_schema())
)


def _dump(x: Any) -> Any:
    """Normalize an agent output (model, dict or JSON text) to plain data."""
    if hasattr(x, "model_dump"):
        return x.model_dump()
    if isinstance(x, str):
        s = re.sub(r"^```(?:json)?\s*|\s*```$", "", x.strip())
        try:
            return json.loads(s)
        except json.JSONDecodeError:
            m = re.search(r"\{.*\}", s, re.S)
            if not m:
                raise
            return json.loads(m.group(0))
    return x


def _j(x: Any) -> str:
    return json.dumps(x, indent=2, ensure_ascii=False)


def _take_fixes(ctx: Context, agent: str) -> list[str]:
    pending = dict(ctx.state.get("pending_fixes") or {})
    fixes = pending.pop(agent, [])
    ctx.state["pending_fixes"] = pending
    return fixes


def _parse_decision(raw: Any) -> tuple[str, str]:
    if isinstance(raw, dict):
        raw = raw.get("result") or raw.get("decision") or raw.get("text") or ""
    s = str(raw).strip()
    low = s.lower()
    for word in ("approve", "reject", "revise"):
        if low.startswith(word):
            return word, s[len(word):].lstrip(": ").strip()
    return "revise", s  # unknown free text = feedback; nothing ever leaves by accident


def make_agents(model: str = DEFAULT_MODEL, checker_model: str = CHECKER_MODEL) -> dict[str, Agent]:
    """The four LLM agents. The Checker can be a different model, at temperature 0."""
    return {
        "harvester": Agent(name="harvester", model=model, instruction=HARVESTER_PROMPT,
                           output_schema=InternalContextPack, mode="single_turn"),
        "researcher": Agent(name="researcher", model=model,
                            instruction=RESEARCHER_PROMPT + RESEARCHER_JSON_SUFFIX,
                            tools=[google_search], mode="single_turn"),
        "writer": Agent(name="writer", model=model, instruction=WRITER_PROMPT,
                        output_schema=BriefDraft, mode="single_turn"),
        "checker": Agent(name="checker", model=checker_model, instruction=CHECKER_PROMPT,
                         output_schema=CheckReport, mode="single_turn",
                         generate_content_config=types.GenerateContentConfig(temperature=CHECKER_TEMPERATURE)),
    }


def _override_node(name: str, fn: Callable[[Any], Any]):
    def _run(node_input):
        return fn(node_input)
    return node(_run, name=name)


def build_workflow(paths: TeamPaths, overrides: dict[str, Callable[[Any], Any]] | None = None,
                   model: str = DEFAULT_MODEL, now: Callable[[], float] = time.time,
                   fetch_live_urls: bool = True, checker_model: str = CHECKER_MODEL) -> Workflow:
    overrides = overrides or {}
    unknown = set(overrides) - set(AGENT_NAMES)
    if unknown:
        raise ValueError(f"unknown overrides: {unknown}")
    agents = make_agents(model, checker_model)
    cache_dir = paths.root / "workspace_cache"

    def pick(name: str):
        return _override_node(name, overrides[name]) if name in overrides else agents[name]

    harvester, researcher, writer, checker = (pick(n) for n in AGENT_NAMES)

    def internal_text(spec: dict) -> str:
        return load_internal_text(spec["internal_sources"], cache_dir)

    # ---- Lead: intake -----------------------------------------------------
    def lead_intake(ctx: Context, node_input):
        req = TaskRequest.model_validate(ctx.state["request"])
        memory = load_memory(paths.memory)  # Lead reads memory before every run
        run_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        questions = list(req.questions) or [
            f"What do the official sources at {u} say that is relevant to: {req.request}?"
            for u in req.urls
        ]
        spec = TaskSpec(
            run_id=run_id, goal=req.request, audience=req.audience, deadline=req.deadline,
            voice_rules=memory, internal_sources=req.notes, external_questions=questions,
            urls=req.urls, delivery_target=req.delivery, evidence_files=req.evidence_files,
        )
        ctx.state["spec"] = spec.model_dump()
        ctx.state["round"] = 0
        ctx.state["total_rounds"] = 0
        ctx.state["user_revisions"] = 0
        ctx.state["failed_agents"] = []
        ctx.state["scores"] = []
        ctx.state["pending_fixes"] = {}
        ctx.state["revising"] = None
        ctx.state["fetched"] = []
        return spec.model_dump()

    # ---- Parallel branch A: Harvester (internal) ----------------------------
    def harvester_gate(ctx: Context, node_input):
        has_work = bool(ctx.state["spec"]["internal_sources"])
        ctx.route = "run" if has_work else "skip"
        return {"skipped": not has_work}

    def harvester_prep(ctx: Context, node_input):
        spec = ctx.state["spec"]
        text = f"TASK SPEC:\n{_j(spec)}\n\nINTERNAL SOURCES (line-numbered):\n{internal_text(spec)}"
        fixes = _take_fixes(ctx, "harvester")
        if fixes:
            text += f"\n\nCHECKER FIXES TO APPLY:\n{_j(fixes)}\n\nPREVIOUS PACK:\n{_j(ctx.state.get('internal_pack'))}"
        return text

    def harvester_done(ctx: Context, node_input):
        if isinstance(node_input, dict) and node_input.get("skipped"):
            pack = InternalContextPack().model_dump()
        else:
            pack = InternalContextPack.model_validate(_dump(node_input)).model_dump()
        ctx.state["internal_pack"] = pack
        ctx.route = "revise" if ctx.state.get("revising") == "harvester" else "initial"
        return pack

    # ---- Parallel branch B: Researcher (external) ---------------------------
    def researcher_gate(ctx: Context, node_input):
        has_work = bool(ctx.state["spec"]["external_questions"] or ctx.state["spec"]["evidence_files"])
        ctx.route = "run" if has_work else "skip"
        return {"skipped": not has_work}

    def researcher_prep(ctx: Context, node_input):
        spec = ctx.state["spec"]
        text = (f"TASK SPEC:\n{_j(spec)}\n\nEXTERNAL QUESTIONS:\n{_j(spec['external_questions'])}\n\n"
                f"URLS:\n{_j(spec['urls'])}")
        if fetch_live_urls and spec["urls"]:
            if not ctx.state.get("fetched"):
                ctx.state["fetched"] = fetch_urls_batch(spec["urls"])  # real, read-only
            lines = []
            for f in ctx.state["fetched"]:
                query = spec["goal"] + " " + " ".join(spec["external_questions"])
                body = best_excerpt(f["text"], query, 6000) if f["status"] == "ok" else f"[FETCH FAILED: {f['error']}]"
                lines.append(f"URL: {f['url']}\nstatus: {f['status']}  fetched_at: {f['fetched_at']}\n{body}")
            text += "\n\nLIVE FETCHED URL EXCERPTS:\n" + "\n\n".join(lines)
        if spec["evidence_files"]:
            text += "\n\nCAPTURED EVIDENCE FILES (saved from docs tools or the browser):\n" + read_local_sources(spec["evidence_files"])
        fixes = _take_fixes(ctx, "researcher")
        if fixes:
            text += f"\n\nCHECKER FIXES TO APPLY:\n{_j(fixes)}\n\nPREVIOUS PACK:\n{_j(ctx.state.get('external_pack'))}"
        return text

    def researcher_done(ctx: Context, node_input):
        if isinstance(node_input, dict) and node_input.get("skipped"):
            pack = ExternalEvidencePack().model_dump()
        else:
            pack = ExternalEvidencePack.model_validate(_dump(node_input)).model_dump()
        ctx.state["external_pack"] = pack
        ctx.route = "revise" if ctx.state.get("revising") == "researcher" else "initial"
        return pack

    join_context = JoinNode(name="join_context")

    # ---- Writer ---------------------------------------------------------------
    def writer_prep(ctx: Context, node_input):
        ctx.state["revising"] = None
        spec = ctx.state["spec"]
        text = (f"TASK SPEC:\n{_j(spec)}\n\nMEMORY / VOICE RULES:\n{spec['voice_rules']}\n\n"
                f"INTERNAL CONTEXT PACK:\n{_j(ctx.state.get('internal_pack'))}\n\n"
                f"EXTERNAL EVIDENCE PACK:\n{_j(ctx.state.get('external_pack'))}")
        fixes = _take_fixes(ctx, "writer")
        feedback = ctx.state.get("user_feedback")
        if feedback:
            fixes = fixes + [f"USER FEEDBACK: {feedback}"]
            ctx.state["user_feedback"] = ""
        if fixes:
            prev = dict(ctx.state.get("draft") or {})
            if prev:
                prev["brief_markdown"] = strip_scorecard(prev.get("brief_markdown", ""))
            text += f"\n\nPREVIOUS DRAFT:\n{_j(prev)}\n\nFIXES TO APPLY (change only these):\n{_j(fixes)}"
        return text

    # ---- Checker + deterministic quality router -----------------------------
    def checker_prep(ctx: Context, node_input):
        draft = BriefDraft.model_validate(_dump(node_input)).model_dump()
        draft["brief_markdown"] = strip_scorecard(draft["brief_markdown"])
        ctx.state["draft"] = draft
        pre = deterministic_pre_check(draft["brief_markdown"], ctx.state.get("internal_pack") or {},
                                      ctx.state.get("external_pack") or {})
        ctx.state["pre_check"] = pre
        return (f"ROUND: {ctx.state['round']}\n\nTASK SPEC:\n{_j(ctx.state['spec'])}\n\n"
                f"INTERNAL CONTEXT PACK:\n{_j(ctx.state.get('internal_pack'))}\n\n"
                f"EXTERNAL EVIDENCE PACK:\n{_j(ctx.state.get('external_pack'))}\n\n"
                f"DETERMINISTIC PRE-CHECK (already computed by code, do not redo):\n{_j(pre)}\n\n"
                f"BRIEF DRAFT:\n{_j(draft)}")

    def quality_router(ctx: Context, node_input):
        report = CheckReport.model_validate(_dump(node_input))
        scores = list(ctx.state.get("scores", [])) + [report.score]
        ctx.state["scores"] = scores

        corpus = build_corpus(internal_text(ctx.state["spec"]), ctx.state.get("internal_pack") or {},
                              ctx.state.get("external_pack") or {}, ctx.state.get("fetched") or [],
                              read_local_sources(ctx.state["spec"]["evidence_files"])
                              if ctx.state["spec"]["evidence_files"] else "")
        audit = verify_claim_audit(report.claim_audit, corpus)  # a fake quote cannot support a claim
        ctx.state["claim_audit"] = audit
        bad = [a for a in audit if a["status"] != "SUPPORTED"]
        pre = ctx.state.get("pre_check") or {}
        fixes = list(report.fixes)
        fixes += [f"Claim not supported by its source ({a['status']}): {a['claim']}" for a in bad]
        fixes += [i for i in pre.get("critical_issues", []) if i not in fixes]
        report = report.model_copy(update={"fixes": fixes})
        ctx.state["last_report"] = report.model_dump()

        critical = (any(c.name == "source_grounding" and not c.passed for c in report.checks)
                    or bool(bad) or bool(pre.get("critical_issues")))
        if report.score >= PASS_SCORE_THRESHOLD and not critical:
            ctx.state["escalated"] = False
            ctx.route = "pass"
            return report.model_dump()
        target = report.target_agent if report.target_agent in ("harvester", "researcher", "writer") else "writer"
        failed = list(ctx.state.get("failed_agents", [])) + [target]
        ctx.state["failed_agents"] = failed
        r = ctx.state["round"]
        if r < MAX_QUALITY_ROUNDS:
            ctx.state["round"] = r + 1
            ctx.state["total_rounds"] = ctx.state.get("total_rounds", 0) + 1
            pending = dict(ctx.state.get("pending_fixes") or {})
            pending[target] = fixes
            ctx.state["pending_fixes"] = pending
            ctx.state["revising"] = None if target == "writer" else target
            ctx.route = f"revise_{target}"
        else:
            ctx.state["escalated"] = True
            ctx.route = "escalate"
        return report.model_dump()

    # ---- Human approval gate -------------------------------------------------
    def approval_packet(ctx: Context, node_input):
        report = ctx.state["last_report"]
        escalated = bool(ctx.state.get("escalated"))
        draft = dict(ctx.state["draft"])
        ipack, epack = ctx.state.get("internal_pack") or {}, ctx.state.get("external_pack") or {}
        base = strip_scorecard(draft["brief_markdown"])
        check = deterministic_pre_check(base, ipack, epack)
        card = render_scorecard(base, check, escalated=escalated, score=report["score"],
                                claim_audit=ctx.state.get("claim_audit") or [],
                                recommended_call=draft.get("recommended_call", ""))
        final = insert_scorecard(base, card) if SCORECARD_ENABLED else base
        draft["brief_markdown"] = final
        ctx.state["draft"] = draft
        ctx.state["final_check"] = deterministic_pre_check(final, ipack, epack, require_scorecard=SCORECARD_ENABLED)
        header = "ESCALATED: quality cap reached, defects remain" if escalated else "PASSED quality check"
        lines = [f"[{header}] score={report['score']} rounds_used={ctx.state['total_rounds']}"]
        if escalated:
            lines.append("REMAINING DEFECTS:\n" + "\n".join(f"- {f}" for f in report["fixes"]))
        lines.append("\n" + final)
        lines.append("\nCOVER NOTE:\n" + draft["cover_note"])
        ctx.state["approval_requested_at"] = now()
        return {"escalated": escalated, "score": report["score"], "message": "\n".join(lines)}

    @node(rerun_on_resume=True)
    async def user_approval(ctx: Context, node_input):
        interrupt_id = f"approval-{ctx.state.get('user_revisions', 0)}"
        raw = ctx.resume_inputs.get(interrupt_id)
        if raw is None:
            yield RequestInput(
                interrupt_id=interrupt_id,
                message=node_input["message"] + "\n\nReply: approve | reject | revise: <feedback>",
                payload={"score": node_input["score"], "escalated": node_input["escalated"]},
            )
            return
        decision, feedback = _parse_decision(raw)
        delta: dict[str, Any] = {}
        if decision == "revise":
            delta = {"user_revisions": ctx.state.get("user_revisions", 0) + 1, "round": 0,
                     "user_feedback": feedback or "(no detail given)", "revising": None}
        yield Event(output={"decision": decision, "feedback": feedback},
                    actions=EventActions(route=decision, state_delta=delta))

    # ---- Delivery + logging (only reachable after the human decision) -------
    def deliver_and_log(ctx: Context, node_input):
        decision = node_input["decision"]
        spec = ctx.state["spec"]
        draft = ctx.state["draft"]
        final_check = ctx.state.get("final_check") or {}
        failed = list(ctx.state.get("failed_agents", []))
        minutes = round(max(0.0, now() - ctx.state.get("approval_requested_at", now())) / 60, 2)
        brief_path = payload_path = None
        if decision == "approve":
            body = draft["brief_markdown"] + "\n\n---\nCover note:\n" + draft["cover_note"] + "\n"
            brief_path = save_brief_markdown(spec["run_id"], body, paths.briefs_dir)
            payload_path = prepare_workspace_payload(
                spec["run_id"], draft["brief_markdown"], draft["cover_note"],
                spec["delivery_target"], paths.briefs_dir)
        scores = ctx.state.get("scores", [])
        entry = RunLogEntry(
            run_id=spec["run_id"], timestamp=datetime.now(timezone.utc).isoformat(),
            version=TEAM_VERSION, score=scores[-1] if scores else None,
            rounds=ctx.state.get("total_rounds", 0), user_revisions=ctx.state.get("user_revisions", 0),
            failed_agent=failed[0] if failed else None, failed_agents=failed,
            first_pass_approved=(decision == "approve" and not failed
                                 and ctx.state.get("user_revisions", 0) == 0),
            review_minutes=minutes, execution_mode="adk_python",
            status="approved" if decision == "approve" else "rejected", decision=decision,
            delivery=spec["delivery_target"], model=model,
            brief_path=str(brief_path) if brief_path else None,
            unresolved_items=final_check.get("unresolved_items", []),
            proposed_dates=final_check.get("proposed_dates", []),
            reading_minutes=final_check.get("reading_minutes"))
        append_run_log(entry, paths.runs_log)
        return {"status": entry.status, "brief_path": entry.brief_path,
                "workspace_payload": str(payload_path) if payload_path else None,
                "logged_to": str(paths.runs_log)}

    N = lambda fn: node(fn, name=fn.__name__)  # noqa: E731
    lead_n, hg, hp, hd = N(lead_intake), N(harvester_gate), N(harvester_prep), N(harvester_done)
    rg, rp, rd = N(researcher_gate), N(researcher_prep), N(researcher_done)
    wp, cp, qr = N(writer_prep), N(checker_prep), N(quality_router)
    ap, dl = N(approval_packet), N(deliver_and_log)

    return Workflow(
        name="brief_team",
        edges=[
            (START, lead_n),
            (lead_n, (hg, rg)),  # parallel fan-out
            (hg, {"run": hp, "skip": hd}),
            (rg, {"run": rp, "skip": rd}),
            (hp, harvester, hd),
            (rp, researcher, rd),
            (hd, {"initial": join_context, "revise": wp}),
            (rd, {"initial": join_context, "revise": wp}),
            (join_context, wp),
            (wp, writer, cp, checker, qr),
            (qr, {"pass": ap, "escalate": ap, "revise_writer": wp,
                  "revise_harvester": hp, "revise_researcher": rp}),
            (ap, user_approval),
            (user_approval, {"approve": dl, "reject": dl, "revise": wp}),
        ],
    )
