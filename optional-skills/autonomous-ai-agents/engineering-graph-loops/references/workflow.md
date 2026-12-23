# Workflow lens

Advisory only. The existing task board and specs stay authoritative; no shadow
tracker, no dispatch authorization, and existing role contracts and user-only
entrypoints are unchanged.

## Planning (before ticket fan-out)

Owner: Architect; Director confirms outcome/non-goals; Researcher supplies
named evidence; unresolved product choices return to the decision owner.
Entry: authorized intake or a scope change that needs a new plan.
Exit: accepted smallest sufficient plan with explicit requirement/evaluation
coverage on the existing board/spec, or a specific question/blocker/no-change
return.

~~~mermaid
stateDiagram-v2
  state "Outcome and non-goals" as Outcome
  state "Current end-to-end path" as Path
  state "Neighborhood and impact" as Impact
  state "Reuse / delete / merge / simplify / no-change" as Alternatives
  state "Smallest sufficient plan" as Plan
  state "Ticket fan-out (existing board/spec)" as FanOut
  state "Implement, evaluate, revise" as Loop
  state "Specific question or blocker" as Question
  [*] --> Outcome
  Outcome --> Path
  Path --> Impact
  Impact --> Alternatives
  Alternatives --> Plan
  Alternatives --> Question: no-change or simpler whole path changes scope
  Plan --> FanOut: accepted plan + evaluation coverage
  Plan --> Question: big-picture question or scope change
  Question --> Outcome: answer changes scope
  FanOut --> Loop
  Loop --> [*]: accepted evaluation
  Loop --> Question: scope change or stall
~~~

- Planning precedes ticket fan-out.
- Alternatives include reuse, delete, merge, simplify, and no-change before
  adding a node, handoff, or edge.
- Ask big-picture questions before building, on scope change, and when a loop
  stalls.

## Deliverable revision

Owner: Engineer revises the frozen candidate; Reviewer judges the same
candidate; Integrator serializes accepted integration; Director handles
scope/outcome changes.
Entry: frozen candidate plus actionable finding or unmet evaluation.
Exit: accepted candidate with recorded coverage, or a specific blocker after
the rework limit.

~~~mermaid
stateDiagram-v2
  state "Frozen candidate + findings" as Findings
  state "Smallest behavior revision" as Revise
  state "Mechanical checks" as Mechanical
  state "Independent semantic evaluation" as Semantic
  state "Accepted candidate" as Accepted
  state "Serialized integration" as Integrate
  state "Specific blocker to Director" as Blocker
  [*] --> Findings
  Findings --> Revise: finding or unmet criterion
  Revise --> Mechanical
  Mechanical --> Revise: deterministic failure
  Mechanical --> Semantic: checks pass
  Semantic --> Accepted: accepted + evidence + candidate match
  Semantic --> Revise: unmet criterion or new evidence
  Semantic --> Blocker: same material finding twice without new evidence or rework limit reached
  Accepted --> Integrate
  Integrate --> [*]: aggregate checks pass and whole outcome holds
  Integrate --> Findings: integration finding on new candidate
  Blocker --> [*]
~~~

- Preserve candidate identity; material changes invalidate affected evidence
  while valid unaffected findings remain.
- Default two rework passes; stop after the same material finding twice without
  new evidence and return a specific blocker. Limits live in the existing
  assignment and are configurable there.
- Protected review/safety/authorization/evaluation edges stay intact; small
  reversible work uses the short check in `references/evaluations.md`.

## Improvement promotion

Owner: existing skill-write/GEPA governance route for shared skills, tools, or
checks.
Entry: accepted evidence, retrospective finding, or proposed shared change.
Exit: separate evaluated candidate promoted through existing governance, or
recorded rejection/no-change.

~~~mermaid
stateDiagram-v2
  state "Accepted evidence or retro finding" as Evidence
  state "Separate improvement candidate" as Candidate
  state "Evaluate candidate on requirements" as Eval
  state "Existing skill-write / GEPA governance" as Governance
  state "Promoted shared change" as Promoted
  state "Rejected or no-change" as Rejected
  [*] --> Evidence
  Evidence --> Candidate: separate candidate + owner + scope
  Evidence --> Rejected: no concrete evidence
  Candidate --> Eval
  Eval --> Governance: accepted verdict + evidence + candidate match
  Eval --> Rejected: unmet criterion, regression, or score-only claim
  Governance --> Promoted: existing governance accepts
  Governance --> Rejected: governance rejects
  Promoted --> [*]
  Rejected --> [*]
~~~

- No live self-rewriting of shared skills and no new learner or scheduler.
- Reuse existing skill-write/GEPA governance; a scalar score is not requirement
  coverage, and reported success is not measured evidence.

## Simpler path for `templates/example.json`

The before graph has an avoidable manual handoff plus a transitive dependency,
while both requirement evaluations fail coverage rules.

~~~mermaid
flowchart LR
  spec["task-spec"] --> build["task-build"] --> handoff["task-handoff"] --> review["task-review"] --> deliver["task-deliver"]
  handoff -->|"depends_on (redundant)"| spec
  review ==>|"review (protected)"| build
~~~

Proposed simpler path, after the owner verifies required behavior, source and
candidate bindings, and observable contracts:

~~~mermaid
flowchart LR
  spec["task-spec"] --> build["task-build"] --> review["task-review"] --> deliver["task-deliver"]
  review ==>|"review (protected, unchanged)"| build
~~~

The handoff node and ordinary dependency are candidates for removal only
because an alternative dependency path connects the remaining steps; the
protected review edge stays intact. Both requirements still need an accepted,
evidenced evaluation for the current candidate. Lower edge count alone is not
success.
