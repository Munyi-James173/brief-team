# Acme Ops: ADK 2.x Pilot Brief and Action Plan

## 1. Executive Summary
- Move the support-escalation pipeline (about 300 tickets a week, Dana's unchecked estimate) from its fixed 4-agent chain to an ADK 2.x graph workflow. Billing stays out of scope [S1][S2].
- ADK 2.x natively provides three of the fixes Acme needs: capped loops, per-node retries and a human-approval pause before any reply leaves. Whether it shows why a run failed is not yet checked [S9][S10].
- **Conflict on timing:** Dana's roadmap says a 4-week pilot; Marcus proposes 6 weeks from 30 Nov, which lands on 11 Jan by our arithmetic, one day before the 12 Jan freeze [S5][S6][S7].
- **Conflict on model:** Dana wants Gemini 4 Neon evaluated; Marcus wants to keep the current model until legal clears sending ticket text to a new provider [S6][S7][S12].
- **Blockers before kickoff:** the $40k budget is not approved, and no one owns the security review [S7].

## 2. Context & Verified Findings
- **Today:** four agents run in a fixed chain (intake, triage, draft, QA), owned day to day by Marcus. Manual retries, opaque failures and endless QA loops are the pain [S1][S2].
- **Constraints:** escalations only; hard freeze on 12 Jan or the work slips to April; a human must approve every customer-facing reply [S2][S4][S5].
- **ADK 2.x fit (verified 26 Nov):** graph workflows replace the old Sequential, Parallel and Loop agents [S13]. Loops are conditional back-edges, and an all-unconditional cycle is rejected at build time, so the QA step cannot spin forever once capped [S9]. `RetryConfig` bounds retries [S9]. `RequestInput` pauses the run until a human answers [S10].
- **We tested it:** on google-adk 2.15.1 a local prototype ran fan-out and join, routing, a 2-round capped loop and an approval pause, with 14 passing tests [S15].
- **Gemini 4 Neon (verified 26 Nov):** ID `gemini-4-neon`, generally available since 18 Nov 2026, paid tier at $3.00 per 1M input and $15.00 per 1M output tokens, 1M-token context [S11][S12].
- **Rule we follow:** no dates are promised for legal or security [S14].

## 3. Decisions Needed
1. **Pilot length [CONFLICT]**
   - A: 4 weeks, 30 Nov to 28 Dec, go/no-go before the freeze [S5][S7].
   - B: 6 weeks, 30 Nov to 11 Jan, no buffer before 12 Jan [S5][S6].
   - **Recommend A.** It leaves two weeks of slack [S5][S7].
2. **Model [CONFLICT]**
   - A: swap orchestration first on the existing model; test `gemini-4-neon` after legal clears [S6][S12].
   - B: test `gemini-4-neon` from day one; needs legal sign-off before kickoff [S6][S7].
   - **Recommend A.** It keeps the freeze date independent of legal timing [S5][S6][S14].
3. **Budget and security owner [MISSING]:** finance must approve the $40k and someone must own the security review [S7].

## 4. Action Plan

| Action | Owner | Due | Dependencies |
| :--- | :--- | :--- | :--- |
| Pick pilot length (recommend 4 weeks, orchestration first) | Dana Patel and Marcus Chen | Mon 30 Nov [TBD] | This brief [S6][S7] |
| Get finance approval for the $40k pilot budget | Dana Patel | [TBD] | Finance [S7] |
| Name a security review owner; ask legal about ticket text going to a new model provider | Dana Patel | [TBD] | Legal and security availability [S6][S7][S14] |
| Pull real weekly escalation volume and the manual-retry baseline | Marcus Chen | [TBD] | Pipeline logs [S2][S7] |
| Name the existing model and confirm it runs in ADK 2.x without an adapter | Marcus Chen | [TBD] | Decision 2 [S6] |
| Build the graph prototype: capped QA loop, human-approval gate, and a check that tracing shows why a run failed | Consultant and Marcus Chen | Weeks 1 to 2 of pilot [TBD] | Decisions 1 and 2, budget [S2][S4][S9][S10] |

## 5. Risks, Gaps & Open Questions
- **[CONFLICT] Timeline:** 4 weeks (roadmap) vs 6 weeks from 30 Nov (Marcus) [S6][S7].
- **[CONFLICT] Model:** evaluate Gemini 4 Neon (Dana) vs keep the current model (Marcus) [S6][S7].
- **[MISSING] Budget approval:** finance note says "not approved yet" [S7].
- **[MISSING] Security review owner:** marked "???" [S7].
- **[MISSING] Baselines:** manual-retry count is TBD; the 300 a week is an unchecked estimate [S2][S7].
- **[MISSING] Legal sign-off:** unknown for sending ticket text to a new provider [S6].
- **[MISSING] Existing model:** the notes never name it [S6].
- **[UNVERIFIED] Adapter effort:** whether the current model vendor works in ADK 2.x without an adapter [S6].
- **[UNVERIFIED] Failure visibility:** whether ADK tracing shows Acme why a run failed; not checked yet [S1].
- **Source gap:** the model ID rests on the Gemini API docs; the models web page was not independently host-verified [S11][S12].

## 6. Source Index
- [S1] acme_adk_migration_notes.md:4-5 (call notes 16 Nov: legacy chain and pain points)
- [S2] acme_adk_migration_notes.md:6,9-10 (escalations only, ~300 a week estimate, Marcus owns pipeline)
- [S3] acme_adk_migration_notes.md:28 (deliverable due Fri 27 Nov, 5-minute read)
- [S4] acme_adk_migration_notes.md:8 (human approval before any customer reply)
- [S5] acme_adk_migration_notes.md:7 (hard Q1 freeze 12 Jan)
- [S6] acme_adk_migration_notes.md:12-16 (Marcus's email 19 Nov: 6 weeks, keep model, legal unsure)
- [S7] acme_adk_migration_notes.md:18-23 (roadmap doc: 4 weeks, $40k unapproved, baseline TBD, security owner ???, evaluate Gemini 4 Neon)
- [S8] https://adk.dev/graphs/routes/ (Workflow, edges, JoinNode, Event(route=...); browser-verified 26 Nov)
- [S9] https://adk.dev/graphs/routes/ and https://adk.dev/graphs/retry/ (conditional back-edge loops, cycle validation, RetryConfig; browser-verified 26 Nov)
- [S10] https://adk.dev/graphs/human-input/ (RequestInput pause; browser-verified 26 Nov)
- [S11] Gemini API docs MCP: gemini-api-guides/models/gemini-4-neon.md (model ID `gemini-4-neon`)
- [S12] Gemini API docs MCP: gemini-api-guides/changelog.md, 18 Nov 2026 (GA, pricing, 1M context)
- [S13] https://adk.dev/agents/workflow-agents/ (template workflows superseded; browser-verified 26 Nov)
- [S14] acme_adk_migration_notes.md:29 (do not promise dates for security or legal)
- [S15] local: tests/test_graph.py on google-adk 2.15.1 (14 passed, 26 Nov)

---
Cover note:
Dana, Marcus: here is the 5-minute pilot brief and action plan for moving support escalations onto ADK 2.x before the 12 Jan freeze.
I recommend a 4-week, orchestration-only pilot on your current model while legal and security clear Gemini 4 Neon.
Please confirm the three decisions in Section 3 (timeline, model, budget and security owner) so we can kick off cleanly.
