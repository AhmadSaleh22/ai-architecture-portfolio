# 0005. The application agent waits for Round 2

Status: accepted
Date: 2026-12-12

## Context

The first scope (README) had an agent that checks eligibility, prepares a service application and sends it on after the employee confirms. Hesal already handles applications without AI: the employee fills a request, the company approves, and the Hesal team submits it to the partner.

v1 already carries Hesal's biggest AI risks: Arabic documents, statements and private numbers. An agent adds tools that change data, a new path for prompt injection (statement text reaching a tool call), and an approval flow to test. The course covers agents in Round 2.

## Options

| | A. Agent in v1 | B. Read-only assistant in v1, agent in Round 2 |
|---|---|---|
| Value | Faster applications | Employees understand the terms and their own numbers; applying stays the existing form |
| New risk | Tools that change data; injection leading to an action | Read-only tools only |
| Work before launch | Eligibility tools, drafts, confirmation, approval states, more evals | Search, statement reader, read-only lookups |
| Effect on goals | G4 depends on employees having savings and knowing about qard hasan, not on who fills the form | Same |

Evidence: how often employees go on to apply after an answer is not measured; v1 logs it.

## Decision

B. We will ship a read-only assistant in v1 and build the agent in Round 2, because v1's job is correct answers about the terms and the employee's own numbers, and filling a form faster doesn't move G1–G4.

v1 still builds what the agent will need (Section E): read-only tool contracts with access rules, the LLM gateway interface, and the approval states.

## Consequences

- Less to build and test before launch, and no AI path can change data in v1.
- Employees apply through the existing form; the assistant links to it.
- The README's agent rules (no withdraw tool, the employee confirms, the company approves) become Round 2 requirements.

## Revisit if

- v1 passes its release gates for two months in production, and
- at least 1 in 5 assistant sessions that mention a service end with the employee opening the application form.
