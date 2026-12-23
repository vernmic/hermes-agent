# Role evaluations

Questions are asked at the role's own moment and recorded with evidence; they
do not create new authority or extra model calls.

| Role | Moment | Questions | Record |
|---|---|---|---|
| Director | Intake, scope change, closeout | Are we solving the requested outcome? Do non-goals and scope still match? Is a big-picture question or blocker needed? | Outcome evidence, unmet criteria, scope decision |
| Architect | Planning and design revision | Is there a simpler whole path? Can an existing component be reused? Is this node or edge truly necessary? What happens to upstream and downstream contracts? | Chosen path, alternatives considered, contract effects, evaluation coverage |
| Researcher | Before and during design | What disconfirming evidence exists? What are the source limits and uncertainty? | Primary-source citations, limits, uncertainty |
| Engineer | Implementation and each revision | What is the smallest behavior change? Which contracts changed? Was the actual seam exercised rather than a proxy? | Focused checks, self-review, candidate identity, known risks |
| Reviewer | Independent review of the frozen candidate | Is every requirement covered? Is the evidence independent? Is regression risk acceptable? Is there unnecessary complexity? | Findings, positive evidence, unmet criteria, verdict |
| Integrator | Readiness and serialized integration | Is the candidate consistent? What global interactions appear? Is recovery or rollback possible? Does the whole outcome hold? | Aggregate checks, integration result, fallback/recovery note |

## Mechanical checks and semantic judgments

| Kind | Examples | Handling |
|---|---|---|
| Mechanical | Schema and graph validation, duplicate/unknown references, dependency cycles, requirement/evaluation gaps, existing tests and linters, candidate binding, link checks | Run the deterministic check or tool; record command, output, candidate and pass/fail. Do not spend a model call on a deterministic decision. |
| Semantic | Whether the outcome is right, the path is simplest sufficient, evidence is adequate, contract effects are safe, complexity is justified | Owner or independent reviewer judges and records rationale. A scalar score or declaration does not replace requirement coverage. |

`scripts/graph_review.py` is a mechanical aid. Its edges, evaluations and
verdicts are caller-declared data, not proof of semantic correctness or that
the evidence is true. Use it to expose gaps and candidates, never to certify a
verdict by itself.

## Proportionality

- Small, reversible work with a clear rollback and no contract boundary uses a
  short check: one outcome/non-goal line, one focused check at the real seam,
  builder self-review, and the review the assignment requires. Do not run the
  full ritual.
- Cross-contract, hard-to-reverse, or ambiguous work uses the role questions
  above, explicit alternatives, independent evidence on the same frozen
  candidate, and the rework stop rule.
- Size by risk, reversibility, and contract effect, not by line count or a
  scalar score.

## Rework and stop rule

- Default: two rework passes. The actual limit is recorded in the existing
  assignment and is configurable there; no new setting is introduced.
- Stop after the same material finding twice without new evidence and return a
  specific blocker to the assignment owner or Director: unmet requirement,
  missing evidence, decision needed, and current candidate identity.
- A material candidate change invalidates affected evidence; preserve valid
  unaffected findings and re-evaluate only affected requirements.
- Record both positive evidence and unmet criteria. Do not loop silently, waive
  a requirement, or replace coverage with a scalar score.

## First project and subsequent comparisons

Use the existing handoff. At intake, record the outcome, a disconfirming
example, proposed handoffs and where the owner expects to intervene.
At integration, record one line per requirement with assigned work,
candidate, evidence, unresolved rejection and the independent verdict.
Note any avoided work and the contract that still holds, corrections per
finding, and which human decisions were required versus preventable.
Close with one change to test next time, its owner and a regression to watch.
The first observation establishes a baseline. Claim fewer interventions only
when a comparable project supplies a comparison. Keep internal activity
counts in the project record, outside long-term decision memory.

## Improvement promotion

Improvements to shared skills, tools, or checks require a separate evaluated
candidate, not live self-rewriting. Reuse existing skill-write/GEPA governance
and candidate binding; do not add a learner or scheduler. Record positive
evidence and unmet criteria for the improvement candidate before promotion.
