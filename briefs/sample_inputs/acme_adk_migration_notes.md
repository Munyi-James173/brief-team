# Acme Ops - raw notes (Nov 2026)

## Call notes - kickoff call, Mon 16 Nov (me + Dana Patel, VP Eng)
- Acme runs a legacy multi-agent pipeline: 4 agents chained one after another in a fixed sequence (intake -> triage -> draft -> QA). About 2 years old.
- Pain: retries are manual, nobody can see why a run failed, the QA step sometimes loops forever when a draft keeps failing.
- Dana wants a pilot on the support-escalation workflow only. Not the billing one.
- Dana: "we have a hard Q1 freeze starting 12 Jan, anything not live by then waits until April".
- Wants a human approval step before any customer-facing reply goes out.
- Volume: roughly 300 escalations a week (Dana's estimate, not checked).
- Marcus Chen owns the current pipeline day to day.

## Email - Marcus Chen (Ops Lead) to me, Thu 19 Nov, subject: "Re: ADK pilot scope"
> Hi - I talked to the team. We think a 6-week pilot is realistic, starting the week of 30 Nov.
> We'd like to keep the existing model for now and only swap the orchestration.
> Not sure legal has signed off on sending ticket text to a new model provider.
> Can you tell us what a migration actually involves and what could go wrong?

## Drive doc excerpt - "Acme AI Roadmap Q4-Q1" (Dana's doc), section "Pilot"
- Target: pilot complete in 4 weeks, go/no-go before the Q1 freeze.
- Budget: $40k for the pilot incl. our fees. (finance comment: "not approved yet")
- Success measure: cut manual retries by half. Baseline number TBD.
- Security review owner: ???
- Model: Dana asked us to evaluate Gemini 4 Neon.

## My own scratch notes
- Need to confirm: does ADK 2.x support loops with a cap so the QA step can't spin forever? (https://adk.dev)
- Need to confirm the Gemini 4 Neon model ID and status (https://ai.google.dev/gemini-api/docs/models)
- Deliverable: a client brief + action plan for Dana and Marcus by Fri 27 Nov, reviewable in 5 minutes.
- Don't promise dates for security or legal.
