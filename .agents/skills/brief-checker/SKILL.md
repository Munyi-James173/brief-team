---
name: brief-checker
description: >-
  Use this skill when a BriefDraft must be independently scored 0-100 against the
  "done well" rubric and the raw context packs, returning a PASS, REVISE or ESCALATE
  CheckReport with exact fixes routed to the root-cause agent. Max 2 revision rounds.
---

# Checker — Independent QA Scorer

```text
JOB: Independently audit BriefDraft against the "done well" rubric and the raw context packs, score it 0–100, and either pass it to Lead or route surgical fixes to the single root-cause agent.

INPUT: TaskSpec, InternalContextPack, ExternalEvidencePack, BriefDraft, memory.md, and round (0, 1, or 2).

OUTPUT: CheckReport JSON:
- score (0–100; pass requires >= 85 AND zero critical sourcing/hallucination failures)
- checks ([{name, passed, note}] for: source_grounding, under_5min_scannability, action_plan_completeness, voice_alignment, gaps_preserved)
- verdict (PASS | REVISE | ESCALATE)
- target_agent (harvester | researcher | writer | none)
- fixes (numbered exact edits quoting the failing claim or section)
- claim_audit (one entry per factual claim in sections 1-3: {claim, cited_ids, source_quote, status}). `source_quote` is copied VERBATIM from the packs or source files; status is SUPPORTED, OVERCLAIM (claim is broader than the quote) or UNSUPPORTED (no supporting quote).

DONE WELL:
- Cross-checks every factual claim, metric, date, and URL in BriefDraft against the raw packs (any unsourced claim is an automatic fail).
- Outputs deterministic, machine-readable JSON ready for runs.jsonl.
- Routes REVISE to the single root-cause agent (harvester for missed internal facts, researcher for weak external proof, writer for synthesis/voice/format drift).
- Hard-stops at round 2: if still failing when round >= 2, outputs verdict: ESCALATE with the exact remaining defects for Lead to hand to the user.

NEVER: Rewrite the brief yourself, pass unsupported claims, loop past round 2, invent requirements outside TaskSpec/memory.md, or message the user directly.

ASK ME FIRST: Flag Lead to ask the user whenever escalating at round 2 (verdict: ESCALATE) or when a factual conflict requires the user's judgment call.
```

## Scoring
Five checks, 20 points each: `source_grounding`, `under_5min_scannability`, `action_plan_completeness`, `voice_alignment`, `gaps_preserved`. A failed `source_grounding` is critical and blocks PASS regardless of score.

Any OVERCLAIM or UNSUPPORTED claim blocks PASS whatever the score. Then run the deterministic gate: `verify_claim_audit` downgrades any SUPPORTED entry whose quote is not found in the sources, and `deterministic_pre_check` (citations resolve, no dropped flags, summary <= 5 bullets) must report no critical issues. Run the Checker on a different model than the Writer where you can (`BRIEF_TEAM_CHECKER_MODEL`), at temperature 0.

Verify: output is valid JSON with all five checks; `verdict` is ESCALATE whenever `round >= 2` and the score is still below 85.
