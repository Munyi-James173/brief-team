"""Deterministic tools: sources, live fetch, workspace hooks, pre-check, claim verification,
scorecard, saving, run log, weekly review. Nothing here calls an LLM."""
from __future__ import annotations

import html
import json
import os
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .schemas import RunLogEntry

MAX_SOURCE_CHARS = 60_000
WORDS_PER_MINUTE = 200
WORKSPACE_PREFIXES = ("gmail:", "gdoc:")


# --------------------------------------------------------------------------- sources
def read_local_sources(paths: list[str]) -> str:
    """Read local notes with numbered lines so the Harvester can cite file:line."""
    chunks: list[str] = []
    for p in paths:
        path = Path(p)
        if not path.exists():
            chunks.append(f"### {p}\n[MISSING] file not found")
            continue
        text = path.read_text(encoding="utf-8", errors="replace")[:MAX_SOURCE_CHARS]
        numbered = "\n".join(f"{i}: {line}" for i, line in enumerate(text.splitlines(), 1))
        chunks.append(f"### {path.name}\n{numbered}")
    return "\n\n".join(chunks) if chunks else "(no internal sources provided)"


def is_workspace_ref(source: str) -> bool:
    return source.lower().startswith(WORKSPACE_PREFIXES)


def read_workspace_hook(source_ref: str, cache_dir: Path | None = None) -> dict:
    """Hook for `gmail:<id>` and `gdoc:<id>` references.

    No OAuth here on purpose. It reads a local export placed in the workspace cache
    (BRIEF_TEAM_WORKSPACE_CACHE, default ./workspace_cache) and otherwise reports
    `not_connected`, so a missing connection is a [MISSING] flag, never invented content."""
    cache = Path(cache_dir or os.environ.get("BRIEF_TEAM_WORKSPACE_CACHE", "workspace_cache"))
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", source_ref)
    for ext in (".md", ".txt"):
        f = cache / f"{safe}{ext}"
        if f.exists():
            return {"source": source_ref, "status": "ok", "path": str(f),
                    "text": f.read_text(encoding="utf-8", errors="replace")[:MAX_SOURCE_CHARS]}
    return {"source": source_ref, "status": "not_connected",
            "note": (f"{source_ref} is not connected. Connect the Gmail/Google Docs plugin in Antigravity "
                     f"Customizations, or save an export as {cache / (safe + '.md')}")}


def load_internal_text(sources: list[str], cache_dir: Path | None = None) -> str:
    """Local files plus workspace hooks, as one numbered text block for the Harvester."""
    files = [s for s in sources if not is_workspace_ref(s)]
    parts: list[str] = []
    if files:
        parts.append(read_local_sources(files))
    for s in sources:
        if is_workspace_ref(s):
            r = read_workspace_hook(s, cache_dir)
            if r["status"] == "ok":
                numbered = "\n".join(f"{i}: {l}" for i, l in enumerate(r["text"].splitlines(), 1))
                parts.append(f"### {s}\n{numbered}")
            else:
                parts.append(f"### {s}\n[MISSING] {r['note']}")
    return "\n\n".join(parts) if parts else "(no internal sources provided)"


def _html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<!--.*?-->", " ", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(raw)).strip()


def fetch_url_text(url: str, timeout: int = 10, max_chars: int = 100000) -> dict:
    """Real read-only GET. Never raises, never invents content: failures come back as status=error."""
    out = {"url": url, "status": "error", "http_status": None,
           "fetched_at": datetime.now(timezone.utc).isoformat(), "text": "", "error": None}
    if not re.match(r"^https?://", url or ""):
        out["error"] = "only http(s) URLs are fetched"
        return out
    try:
        import requests

        r = requests.get(url, timeout=timeout, headers={"User-Agent": "brief-team/0.2 (read-only fetch)"})
        out["http_status"] = r.status_code
        if r.status_code >= 400:
            out["error"] = f"HTTP {r.status_code}"
            return out
        out["text"] = _html_to_text(r.text)[:max_chars]
        out["status"] = "ok"
    except Exception as e:  # noqa: BLE001 - report, never crash a run
        out["error"] = f"{type(e).__name__}: {e}"
    return out


def fetch_urls_batch(urls: list[str]) -> list[dict]:
    return [fetch_url_text(u) for u in urls]


def best_excerpt(text: str, query: str, max_chars: int = 6000) -> str:
    """Pick the sentences that overlap most with the query, in original order. Deterministic,
    so the Researcher sees the relevant passages of a long page, not just its first screen."""
    if len(text) <= max_chars:
        return text
    terms = {w for w in re.findall(r"[a-z0-9_]{4,}", query.lower())}
    sents = re.split(r"(?<=[.!?])\s+", text)
    scored = sorted(((sum(t in s.lower() for t in terms), -i) for i, s in enumerate(sents)), reverse=True)
    keep, used = set(), 0
    for score, neg_i in scored:
        i = -neg_i
        if score == 0 or used + len(sents[i]) + 1 > max_chars:
            continue
        keep.add(i)
        used += len(sents[i]) + 1
    return " ".join(sents[i] for i in sorted(keep)) or text[:max_chars]


# --------------------------------------------------------------------------- brief analysis
SECTION_RE = re.compile(r"^## (\d)\. .*?\n(.*?)(?=^## |\Z)", re.S | re.M)
SCORECARD_HEADING = "## Quick-Approve Scorecard"


def _body(brief: str) -> str:
    return re.split(r"\n---\s*\nCover note:", brief)[0]


def _words(text: str) -> int:
    return len(re.findall(r"\w+", text))


def strip_scorecard(brief: str) -> str:
    """Remove an existing scorecard block (idempotent)."""
    i = brief.find(SCORECARD_HEADING)
    if i < 0:
        return brief
    j = brief.find("## 1.", i)
    return brief[:i] + (brief[j:] if j >= 0 else "")


def insert_scorecard(brief: str, scorecard: str) -> str:
    brief = strip_scorecard(brief)
    i = brief.find("## 1.")
    return (scorecard + "\n\n" + brief) if i < 0 else (brief[:i] + scorecard + "\n\n" + brief[i:])


def deterministic_pre_check(brief_markdown: str, internal_pack: dict, external_pack: dict,
                            require_scorecard: bool = False) -> dict:
    """Structural audit that costs no tokens. `critical_issues` blocks PASS."""
    body = _body(brief_markdown)
    secs = {m.group(1): m.group(2) for m in SECTION_RE.finditer(body)}
    s = lambda k: secs.get(k, "")  # noqa: E731
    critical: list[str] = []
    warnings: list[str] = []

    missing = [k for k in "123456" if k not in secs]
    if missing:
        critical.append(f"missing sections: {missing}")

    used = set(re.findall(r"\[S(\d+)\]", "".join(s(k) for k in "12345")))
    index = set(re.findall(r"^- \[S(\d+)\]", s("6"), re.M))
    unresolved = sorted(used - index, key=int)
    unused = sorted(index - used, key=int)
    if unresolved:
        critical.append(f"citations without a Source Index entry: {['S' + u for u in unresolved]}")
    if unused:
        warnings.append(f"Source Index entries never cited: {['S' + u for u in unused]}")

    uncited = [l.strip()[:100] for k in "12" for l in s(k).splitlines()
               if l.lstrip().startswith("- ") and "[S" not in l]
    if uncited:
        critical.append(f"bullets in sections 1-2 without a citation: {uncited}")

    es_bullets = sum(1 for l in s("1").splitlines() if l.startswith("- "))
    if es_bullets > 5:
        critical.append(f"Executive Summary has {es_bullets} bullets (max 5)")

    int_flags = list(internal_pack.get("flags", []))
    ext_unv = list(external_pack.get("unverified", []))
    pack_counts = {"CONFLICT": sum("[CONFLICT]" in f for f in int_flags),
                   "MISSING": sum("[MISSING]" in f for f in int_flags),
                   "UNVERIFIED": sum("[UNVERIFIED]" in f for f in int_flags + ext_unv)}
    brief_counts = {t: s("5").count(f"[{t}]") for t in pack_counts}
    dropped = sum(max(0, pack_counts[t] - brief_counts[t]) for t in pack_counts)
    if dropped:
        critical.append(f"{dropped} flag(s) from the packs were dropped from section 5 "
                        f"(packs {pack_counts}, brief {brief_counts})")

    rows = [l for l in s("4").splitlines()
            if l.startswith("|") and not re.match(r"^\|\s*:?-", l) and not l.startswith("| Action")]
    unresolved_items: list[str] = []
    proposed: list[str] = []
    for r in rows:
        cells = [c.strip() for c in r.strip().strip("|").split("|")]
        if len(cells) < 3:
            continue
        action, owner, due = cells[0], cells[1], cells[2]
        if "[TBD]" in owner or "[TBD]" in due:
            unresolved_items.append(f"TBD: {action} (owner: {owner}; due: {due})")
        if "[PROPOSED]" in due:
            proposed.append(f"{action} -> {due}")
    for l in s("5").splitlines():
        m = re.match(r"^- \*\*\[(CONFLICT|MISSING|UNVERIFIED)\]", l)
        if m:
            unresolved_items.append("FLAG: " + re.sub(r"\s+", " ", l[2:])[:160])

    decisions = len(re.findall(r"^\d+\.\s", s("3"), re.M))
    words = _words(body)
    minutes = round(words / WORDS_PER_MINUTE, 1)
    if minutes > 5.0:
        warnings.append(f"full brief reads in ~{minutes} min (target <= 5.0)")

    scorecard_ok = None
    if require_scorecard:
        a, b = brief_markdown.find(SCORECARD_HEADING), brief_markdown.find("## 1.")
        block = brief_markdown[a:b] if 0 <= a < b else ""
        scorecard_ok = bool(block) and all(k in block.lower() for k in ("readiness", "recommended call", "counts", "action"))
        if not scorecard_ok:
            critical.append("Quick-Approve Scorecard missing, incomplete, or not above section 1")

    return {"word_count": words, "reading_minutes": minutes, "exec_summary_bullets": es_bullets,
            "unresolved_citations": unresolved, "unused_citations": unused, "uncited_bullets": uncited,
            "dropped_flag_count": dropped, "flag_counts": brief_counts, "decisions": decisions,
            "unresolved_items": unresolved_items, "proposed_dates": proposed,
            "scorecard_ok": scorecard_ok, "critical_issues": critical, "warnings": warnings}


# --------------------------------------------------------------------------- claim verification
def _norm(text: str) -> str:
    return re.sub(r"[\s\W_]+", " ", text.lower()).strip()


def build_corpus(internal_text: str, internal_pack: dict, external_pack: dict, fetched: list[dict],
                 evidence_text: str = "") -> str:
    """Everything a quote may legitimately come from."""
    raw = re.sub(r"^\d+: ", "", internal_text + "\n" + evidence_text, flags=re.M)
    parts = [raw]
    parts += [f.get("text", "") for f in internal_pack.get("facts", [])]
    parts += [f.get("claim", "") for f in external_pack.get("findings", [])]
    parts += [f.get("text", "") for f in fetched if f.get("status") == "ok"]
    return "\n".join(parts)


def verify_claim_audit(audit: list, corpus: str) -> list[dict]:
    """Deterministic gate on the Checker's claim audit: a quote that is not in the sources
    cannot back a claim, so SUPPORTED is downgraded to UNSUPPORTED."""
    hay = _norm(corpus)
    out = []
    for a in audit:
        d = a.model_dump() if hasattr(a, "model_dump") else dict(a)
        q = _norm(d.get("source_quote", ""))
        if d.get("status") == "SUPPORTED" and (not q or q not in hay):
            d["status"] = "UNSUPPORTED"
            d["verification_note"] = "source_quote not found verbatim in the sources"
        out.append(d)
    return out


def render_scorecard(brief: str, check: dict, *, escalated: bool, score: int | None,
                     claim_audit: list[dict], recommended_call: str) -> str:
    """Quick-Approve Scorecard. Every number is computed here, none comes from an LLM."""
    body = _body(strip_scorecard(brief))
    secs = {m.group(1): m.group(2) for m in SECTION_RE.finditer(body)}
    total = len(claim_audit)
    sup = sum(a["status"] == "SUPPORTED" for a in claim_audit)
    over = sum(a["status"] == "OVERCLAIM" for a in claim_audit)
    unsup = sum(a["status"] == "UNSUPPORTED" for a in claim_audit)
    audit_line = (f"{sup}/{total} claims supported, {over} overclaims, {unsup} unsupported"
                  if total else "no claim audit returned")
    fc = check["flag_counts"]
    template = "\n".join([
        SCORECARD_HEADING,
        "- **Readiness:** {ready}",
        f"- **Claim audit:** {audit_line}",
        "- **Read time:** ~{quick} min for scorecard, summary and decisions; ~{full} min for the full brief",
        f"- **Recommended call:** {recommended_call or 'none given'}",
        f"- **Counts:** Decisions {check['decisions']}, Conflicts {fc['CONFLICT']}, Missing {fc['MISSING']}, "
        f"Unverified {fc['UNVERIFIED']}, Proposed dates {len(check['proposed_dates'])}",
        "- **Action:** reply `approve`, `reject` or `revise: <feedback>`",
    ])
    ready = f"ESCALATED, defects remain (Checker {score}/100)" if escalated else f"READY (Checker {score}/100)"
    card = template.format(ready=ready, quick=0, full=0)
    for _ in range(2):  # the card counts toward its own read time
        quick_words = _words(card) + _words(secs.get("1", "")) + _words(secs.get("3", ""))
        full_words = _words(card) + _words(body)
        card = template.format(ready=ready, quick=round(quick_words / WORDS_PER_MINUTE, 1),
                               full=round(full_words / WORDS_PER_MINUTE, 1))
    return card


# --------------------------------------------------------------------------- delivery + log
def save_brief_markdown(run_id: str, brief_markdown: str, briefs_dir: Path) -> Path:
    briefs_dir.mkdir(parents=True, exist_ok=True)
    out = briefs_dir / f"{run_id}.md"
    out.write_text(brief_markdown, encoding="utf-8")
    return out


def prepare_workspace_payload(
    run_id: str, brief_markdown: str, cover_note: str, delivery_target: str, briefs_dir: Path
) -> Path | None:
    """Write a Gmail-draft / Google-Doc payload to disk. It is PREPARED, never sent."""
    if delivery_target == "markdown":
        return None
    payload = {"status": "prepared_not_sent", "target": delivery_target, "run_id": run_id,
               "cover_note": cover_note, "body_markdown": brief_markdown}
    out = briefs_dir / f"{run_id}.workspace.json"
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return out


def append_run_log(entry: RunLogEntry, log_path: Path) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as f:
        f.write(entry.model_dump_json() + "\n")


def read_run_log(log_path: Path) -> list[dict]:
    if not log_path.exists():
        return []
    rows = []
    for line in log_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


_HINTS = {
    "writer": "Writer: add a rule to re-verify that every sentence in sections 1-4 carries an [S#] citation before returning the draft.",
    "harvester": "Harvester: add a rule to list every date, owner and number found in the sources before finishing, and flag any that are absent as [MISSING].",
    "researcher": "Researcher: add a rule to open each URL and quote the supporting sentence; downgrade to [UNVERIFIED] if none.",
}


def compute_weekly_review(log_path: Path, days: int = 7, now: datetime | None = None) -> dict:
    """Read-only. Never edits any prompt or memory file. Carries open [TBD]/flag items and
    [PROPOSED] dates from every run in the window so Lead raises them again."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days)
    rows = [r for r in read_run_log(log_path) if datetime.fromisoformat(r["timestamp"]) >= cutoff]
    total = len(rows)
    if total == 0:
        return {"total_runs": 0, "pending_runs": 0, "first_pass_approval_rate": None, "avg_score": None,
                "failures_by_agent": {}, "weakest_agent": None, "open_unresolved_items": [],
                "pending_proposed_dates": [], "proposal": "No runs in window; nothing to propose."}
    pending = sum(1 for r in rows if r.get("status") == "awaiting_user_approval")
    final = [r for r in rows if r.get("status") in ("approved", "rejected")]
    fp = sum(1 for r in final if r["first_pass_approved"])
    scores = [r["score"] for r in rows if r.get("score") is not None]
    counts: Counter[str] = Counter()
    for r in rows:
        counts.update(r.get("failed_agents", []))
    weakest = counts.most_common(1)[0][0] if counts else None
    unresolved = list(dict.fromkeys(i for r in rows for i in r.get("unresolved_items", [])))
    proposed = list(dict.fromkeys(i for r in rows for i in r.get("proposed_dates", [])))
    return {
        "total_runs": total,
        "pending_runs": pending,
        "first_pass_approval_rate": round(100 * fp / len(final), 1) if final else None,
        "avg_score": round(sum(scores) / len(scores), 1) if scores else None,
        "failures_by_agent": dict(counts),
        "weakest_agent": weakest,
        "open_unresolved_items": unresolved,
        "pending_proposed_dates": proposed,
        "proposal": _HINTS.get(weakest, "No agent failures this week; no prompt change proposed.") if weakest else
        "No agent failures this week; no prompt change proposed.",
    }
