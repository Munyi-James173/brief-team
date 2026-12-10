"""Typed handoffs between agents (Pydantic v2)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class TaskRequest(BaseModel):
    request: str
    notes: list[str] = Field(default_factory=list)  # local files (internal sources)
    urls: list[str] = Field(default_factory=list)  # external references
    questions: list[str] = Field(default_factory=list)  # explicit external questions
    evidence_files: list[str] = Field(default_factory=list)  # evidence captured from docs tools/browser
    audience: str = "client"
    deadline: str = "[TBD]"
    delivery: Literal["markdown", "gmail_draft", "gdoc"] = "markdown"


class TaskSpec(BaseModel):
    run_id: str
    goal: str
    audience: str
    deadline: str
    voice_rules: str
    internal_sources: list[str]
    external_questions: list[str]
    urls: list[str]
    delivery_target: str
    evidence_files: list[str] = Field(default_factory=list)


class Fact(BaseModel):
    id: str
    text: str
    source: str  # exact pointer: file:line, email subject+date, Doc title+section


class InternalContextPack(BaseModel):
    facts: list[Fact] = Field(default_factory=list)
    stakeholders: list[str] = Field(default_factory=list)
    commitments: list[str] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)  # [MISSING] / [CONFLICT]


class Finding(BaseModel):
    id: str
    claim: str
    url: str
    source_name: str = ""
    date: str = ""
    confidence: Literal["high", "medium", "low"] = "medium"


class ExternalEvidencePack(BaseModel):
    findings: list[Finding] = Field(default_factory=list)
    unverified: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)


class BriefDraft(BaseModel):
    brief_markdown: str
    cover_note: str = ""
    recommended_call: str = ""  # one sentence; the code builds the scorecard around it


class CheckItem(BaseModel):
    name: str
    passed: bool
    note: str = ""


class ClaimAudit(BaseModel):
    claim: str
    cited_ids: list[str] = Field(default_factory=list)
    source_quote: str = ""  # must appear verbatim in the sources; verified by code
    status: Literal["SUPPORTED", "OVERCLAIM", "UNSUPPORTED"]
    verification_note: str = ""


class CheckReport(BaseModel):
    score: int
    checks: list[CheckItem] = Field(default_factory=list)
    claim_audit: list[ClaimAudit] = Field(default_factory=list)
    verdict: Literal["PASS", "REVISE", "ESCALATE"]
    target_agent: Literal["harvester", "researcher", "writer", "none"] = "none"
    fixes: list[str] = Field(default_factory=list)


class RunLogEntry(BaseModel):
    run_id: str
    timestamp: str
    version: str
    score: int | None
    rounds: int
    user_revisions: int
    failed_agent: str | None
    failed_agents: list[str]
    first_pass_approved: bool
    review_minutes: float
    execution_mode: str
    status: Literal["approved", "rejected", "awaiting_user_approval"]
    decision: str
    delivery: str
    model: str
    brief_path: str | None = None
    unresolved_items: list[str] = Field(default_factory=list)  # [TBD] rows + open flags, carried to the weekly review
    proposed_dates: list[str] = Field(default_factory=list)  # [PROPOSED] due dates awaiting client confirmation
    reading_minutes: float | None = None
