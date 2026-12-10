# Acme Ops: ADK 2.x Pilot Brief and Action Plan

## Quick-Approve Scorecard
- **Readiness:** READY (Checker 100/100)
- **Claim audit:** 26/26 claims supported, 0 overclaims, 0 unsupported
- **Read time:** ~1.7 min for scorecard, summary and decisions; ~4.8 min for the full brief
- **Recommended call:** Take the 4-week, orchestration-only pilot on the current model, and clear legal and security before testing Gemini 4 Neon.
- **Counts:** Decisions 3, Conflicts 2, Missing 5, Unverified 2, Proposed dates 5
- **Action:** reply `approve`, `reject` or `revise: <feedback>`

## 1. Executive Summary
- Move Acme's support-escalation pipeline (about 300 tickets a week, Dana's unchecked estimate) from a fixed 4-agent chain to an ADK 2.x graph workflow. Billing stays out of scope [S1][S2].
- ADK 2.x natively provides loops with a conditional exit, per-node retries and a human-approval pause before any reply leaves. Whether it shows why a run failed is not yet checked [S8][S9][S10].
- **Conflict on timing:** Dana's roadmap says 4 weeks; Marcus proposes 6 weeks from 30 Nov, which ends 11 Jan by our arithmetic, one day before the 12 Jan freeze [S4][S5][S6].
- **Conflict on model:** Dana wants Gemini 4 Neon evaluated; Marcus wants the current model until legal clears sending ticket text to a new provider [S5][S6][S12].
- **Blockers before kickoff:** the $40k budget is not approved and nobody owns the security review [S6].

## 2. Context & Verified Findings
- **Today:** four agents run in a fixed chain (intake, triage, draft, QA), owned by Marcus. Pain: manual retries, opaque failures, endless QA loops [S1][S2].
- **Constraints:** escalations only; hard freeze on 12 Jan or the work slips to April; a human approves every customer-facing reply [S2][S3][S4].
- **ADK 2.x fit:** graph workflows supersede the Sequential, Parallel and Loop template agents [S11]. Every loop needs a conditional exit edge, and an all-unconditional cycle is rejected at build time [S8]. A JoinNode joins parallel branches [S8]. A node can carry a retry policy and a timeout [S9]. `RequestInput` pauses the run for a human [S10].
- **We tested it:** our local suite on google-adk 2.15.1 covers the parallel join, the 2-round loop cap and the approval pause (29 passed) [S13].
- **Gemini 4 Neon:** ID `gemini-4-neon`, generally available since 18 Nov 2026, paid tier at $3.00 per 1M input and $15.00 per 1M output tokens, 1M-token context [S12].

## 3. Decisions Needed
1. **Pilot length [CONFLICT]**
   - A: 4 weeks, 30 Nov to 28 Dec, go/no-go before the freeze [S4][S6].
   - B: 6 weeks, 30 Nov to 11 Jan, no buffer before 12 Jan [S4][S5].
   - **Recommend A.** It leaves two weeks of slack [S4][S6].
2. **Model [CONFLICT]**
   - A: swap orchestration first on the existing model; test `gemini-4-neon` after legal clears [S5][S12].
   - B: test `gemini-4-neon` from day one; needs legal sign-off before kickoff [S5][S6].
   - **Recommend A.** It keeps the freeze date independent of legal timing [S4][S5][S7].
3. **Budget and security owner [MISSING]:** finance must approve the $40k and someone must own the security review [S6].

## 4. Action Plan

| Action | Owner | Due | Dependencies |
| :--- | :--- | :--- | :--- |
| Pick pilot length (recommend 4 weeks, orchestration first) | Dana Patel and Marcus Chen | Mon 30 Nov [PROPOSED] | This brief [S5][S6] |
| Get finance approval for the $40k pilot budget | Dana Patel | Wed 2 Dec [PROPOSED] | Finance [S6] |
| Name a security review owner; ask legal about ticket text going to a new model provider | Dana Patel | [TBD] | Legal and security availability; no dates promised [S5][S6][S7] |
| Pull real weekly escalation volume and the manual-retry baseline | Marcus Chen | Fri 4 Dec [PROPOSED] | Pipeline logs [S2][S6] |
| Name the existing model; confirm it runs in ADK 2.x without an adapter | Marcus Chen | Wed 2 Dec [PROPOSED] | Decision 2 [S5] |
| Build the graph prototype: QA loop with an exit route, human-approval gate, and a check that tracing shows why a run failed | Consultant and Marcus Chen | Fri 11 Dec [PROPOSED] | Decisions 1 and 2, budget [S2][S3][S8][S10] |

Dates marked [PROPOSED] are our suggestions, not Acme's commitments.

## 5. Risks, Gaps & Open Questions
- **[CONFLICT] Timeline:** 4 weeks (roadmap) vs 6 weeks from 30 Nov (Marcus) [S5][S6].
- **[CONFLICT] Model:** evaluate Gemini 4 Neon (Dana) vs keep the current model (Marcus) [S5][S6].
- **[MISSING] Budget approval:** finance note says "not approved yet" [S6].
- **[MISSING] Security review owner:** marked "???" [S6].
- **[MISSING] Baselines:** manual-retry count is TBD; the 300 a week is an unchecked estimate [S2][S6].
- **[MISSING] Legal sign-off:** unknown for sending ticket text to a new provider [S5].
- **[MISSING] Existing model:** the notes never name it [S5].
- **[UNVERIFIED] Adapter effort:** whether the current model vendor works in ADK 2.x without an adapter [S5].
- **[UNVERIFIED] Failure visibility:** whether ADK tracing shows Acme why a run failed; not checked yet [S1].
- **Source gap:** the Gemini models web page is JavaScript-rendered; our fetch returned only its title, so the model ID rests on the release notes [S12].

## 6. Source Index
- [S1] acme_adk_migration_notes.md:4-5
- [S2] acme_adk_migration_notes.md:6,9-10
- [S3] acme_adk_migration_notes.md:8
- [S4] acme_adk_migration_notes.md:7
- [S5] acme_adk_migration_notes.md:12-16 (Marcus's email, 19 Nov)
- [S6] acme_adk_migration_notes.md:18-23 (roadmap doc)
- [S7] acme_adk_migration_notes.md:29
- [S8] https://adk.dev/graphs/routes/ (fetched live 10 Dec 2026)
- [S9] https://adk.dev/graphs/retry/ (fetched live 10 Dec 2026)
- [S10] https://adk.dev/graphs/human-input/ (fetched live 10 Dec 2026)
- [S11] https://adk.dev/agents/workflow-agents/ (fetched live 10 Dec 2026)
- [S12] Gemini API release notes, 18 Nov 2026 (evidence/gemini_api_release_notes_2026-11-18.md)
- [S13] local test run, 10 Dec 2026 (evidence/local_pytest.txt)


---
Cover note:
Dana, Marcus: here is the 5-minute pilot brief and action plan for moving support escalations onto ADK 2.x before the 12 Jan freeze.
I recommend a 4-week, orchestration-only pilot on your current model while legal and security clear Gemini 4 Neon.
Please confirm the three decisions in Section 3 (timeline, model, budget and security owner). Dates marked [PROPOSED] are suggestions.
