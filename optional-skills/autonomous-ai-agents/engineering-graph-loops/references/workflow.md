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

Engineer creates a new revision from the frozen base. Reviewer judges the new
frozen revision. Integrator serializes accepted work. Director handles changes
to the outcome or scope.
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
  Mechanical --> Revise: failure with budget and a new repair
  Mechanical --> Blocker: stalled or budget spent
  Mechanical --> Semantic: checks pass
  Semantic --> Accepted: accepted + evidence + candidate match
  Semantic --> Revise: unmet criterion or new evidence
  Semantic --> Blocker: same material finding twice without new evidence or rework limit reached
  Accepted --> Integrate
  Integrate --> [*]: aggregate checks pass and whole outcome holds
  Integrate --> Findings: new finding within the same budget
  Integrate --> Blocker: stalled or budget spent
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
  Governance --> Held: gate unavailable or capture uncertain
  Held --> [*]: proposal returned to owner
  Promoted --> [*]
  Rejected --> [*]
~~~

- No live self-rewriting of shared skills and no new learner or scheduler.
- Reuse existing skill-write/GEPA governance; a scalar score is not requirement
  coverage, and reported success is not measured evidence.

## One edge to inspect in `templates/example.json`

Scheduling arrows point from dependent to prerequisite. The protected review
link identifies what gets reviewed. Thin dotted links assign intended work.

~~~mermaid
flowchart LR
  D[task-deliver] --> R[task-review] --> H[task-handoff] --> B[task-build] --> S[task-spec]
  H -->|dep-handoff-spec| S
  R ==>|review| B
  B -.->|satisfies| O[req-outcome]
  R -.->|satisfies| V[req-review]
~~~

The only shortcut suggested is removing `dep-handoff-spec`. First confirm that
the direct dependency carries no unique condition. The handoff still depends
on the spec via the build. The resulting schedule keeps every node.

~~~mermaid
flowchart LR
  D[task-deliver] --> R[task-review] --> H[task-handoff] --> B[task-build] --> S[task-spec]
  R ==>|review| B
  B -.->|satisfies| O[req-outcome]
  R -.->|satisfies| V[req-review]
~~~

Removing the handoff itself would break ordering. A separate redesign would
need a replacement scheduling edge and evidence that the reviewer receives
the same frozen artifact, permissions and trace. The helper proves none of
those conditions. Keep both requirements open until their evidence clears.

At depth one, focusing on `task-build` shows the rejected outcome. One
requirement lies outside the walk. Focusing on `req-review` instead exposes
its assigned reviewer and missing evidence. Run full analysis before closing.
A `satisfies` link assigns work and never certifies delivery.
