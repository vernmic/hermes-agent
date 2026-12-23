# Patterns and sources

Short map from consulted sources to this skill's lens. Links are public;
private deployment details stay in workspace receipts, not in this skill.

| Topic | Source | What it grounds here | Limit |
|---|---|---|---|
| Engineering roles and routing | [mattpocock/skills](https://github.com/mattpocock/skills), consulted at commit `49dd158d1076134a641b33efb035946536778336`; `skills/engineering/ask-matt/SKILL.md` and the local engineering-team plan (workspace receipt) | Idea-to-ship routing (`grill-with-docs`, `to-spec`, `to-tickets`, `implement`, `implement-spec`, `tdd`, `code-review`, `retro`) and six local role templates: Director, Architect, Researcher, Engineer, Reviewer, Integrator | Composable advisory workflows, not runtime proof; some upstream entrypoints are user-invoked (`disable-model-invocation: true`) and are not reauthorized by this skill |
| Routing and planning | [Agentic Design Patterns](https://github.com/Mathews-Tom/Agentic-Design-Patterns) public markdown mirror (Antonio Gulli, Springer 2025), chapters 2 and 6 | Route the smallest suitable path; plan before fan-out; ask big-picture questions before building, on scope change, and when a loop stalls | Book examples are teaching material; adapt concepts, do not treat them as an installed component |
| Multi-agent collaboration | Same mirror, chapter 7; local engineering-team plan | Role questions, same-candidate review, serialized integration, existing board/spec authority | Does not justify extra orchestration; `dynamic-workflow` owns fan-out and no shadow tracker is created |
| Memory management | Same mirror, chapter 8 | Record accepted evidence, decisions, candidate identity, and open criteria in project artifacts and existing memory | A memory record or declared graph edge is not proof of truth or enforcement |
| Exception handling and recovery | Same mirror, chapter 12 | Bounded rework, stop after repeated material finding without new evidence, return a specific blocker, keep recovery path | Retries are bounded by the existing assignment, not a new scheduler |
| Reflection | Same mirror, chapter 4; `retro` route in `mattpocock/skills` | Turn accepted evidence or retro findings into a separate improvement candidate | No live self-rewriting; shared changes go through existing skill-write/GEPA governance |
| Evaluation and monitoring | Same mirror, chapter 19 | Separate mechanical checks from semantic judgments; record positive evidence and unmet criteria; require accepted verdict + evidence + candidate match for coverage | A reported success is not measured; a scalar score is not requirement coverage |
| Resource-aware optimization | Same mirror, chapter 16 | Smallest sufficient plan, bounded neighborhoods and traversal limits, short checks for small reversible work, no extra model calls for deterministic decisions | Lower edge count alone is not success; preserve behavior, bindings, and observable contracts |

## Where feedback changes the next action

Three adaptations from the same book can be applied independently.

- **Learning and adaptation (chapter 9, SICA).** Keep the failed example,
  previous candidate and result. Change one cause. Replay that case and a
  neighboring success. Keep the baseline if the benefit disappears or breaks
  the neighbor. Test generalization on an independent case before promoting
  a lesson. Preserve the losing result so a later agent can avoid repeating it.
- **Goal monitoring (chapter 11, caveats).** Before implementation, name the
  observable outcome and a counterexample the test must catch. At review,
  compare the same candidate with that outcome at the consumer boundary.
  The author can fix a failure. A separate reviewer judges disputed evidence.
  Reopen the plan when passing component tests still miss the end goal.
- **Human oversight (chapter 13).** Resolve reversible implementation choices
  within scope. When authority, intent or an irreversible effect is unclear,
  freeze that branch. Send the decision owner the choices, evidence, preferred
  option and cost of waiting. Continue independent work. Resume only the
  authorized branch after checking the answer still fits the current revision.

## Atlas teaching code

The inspected "Hands-On AI Agents: 2026 Guide" companion at pinned commit
`2b2199859a506715c9999545becf95b4a0fbfb81` is teaching code with recorded
defects, not an adopted production component. At that pin the README claims 12
skills while 13 `SKILL.md` directories exist, it points to an
`online/skill_loader.py` path that is absent, and no repository-level license
file exists (individual MIT frontmatter is not a repository grant). No Atlas
code is vendored here; the workflow, evaluation, and graph-check rules stand
independently.

## Cautions

- **Configured is not enforced.** Role settings, declared graph edge types,
  permissions, or governance configuration do not prove that a runtime or tool
  actually enforces them; verify the real tool, check, or execution seam.
- **Reported success is not measured.** A task completion, handoff status, or
  model summary is not independent evidence; inspect actual command output,
  candidate identity, and requirement coverage.
- **Scalar score is not requirement coverage.** A weighted score, count, or
  node/edge reduction cannot establish that each requirement has an accepted,
  evidenced evaluation for the frozen candidate.
