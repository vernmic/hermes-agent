---
name: engineering-graph-loops
description: Plan and check engineering task graphs and feedback loops.
version: 1.1.0
author: Vern (vernmic) + Hermes Agent
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [engineering, planning, feedback-loops, task-graph, evaluation, review]
    category: autonomous-ai-agents
    related_skills: [dynamic-workflow, simplify-code]
---

# Engineering Graph Loops Skill

Supplies a planning and revision lens plus a read-only graph check for
engineering work. It complements Pocock-style workflows without invoking them,
dispatching work, creating tickets, or promoting instructions by being loaded.
The existing task board, project specs, and role authority remain unchanged.

## When to Use

- Planning a multi-ticket change before ticket fan-out: outcome, current path,
  neighborhood, alternatives, smallest sufficient plan, evaluation coverage.
- Reviewing a compact task/architecture graph for dependency cycles, missing
  requirement/evaluation coverage, or ordinary dependencies with an alternate
  dependency path.
- Deciding whether to revise, stop with a specific blocker, or promote an
  improvement to a shared skill.
- Not for dispatching work, replacing the board/spec tracker, ingesting a full
  knowledge corpus, or automatically rewriting shared instructions.

## Prerequisites

- Python 3.11+ for `scripts/graph_review.py` (standard library only; no
  network, model, subprocess, or memory-bank calls). The JSON contract is
  documented once in the script docstring and shown in `templates/example.json`.
- Existing task board, specs, assignments, and role limits are authoritative.
  Rework limits live in the existing assignment; this skill adds no config key.
- Use `terminal` to run the CLI, and `read_file` or `skill_view` to load the
  reference files on demand. Upstream user-invoked entrypoints stay user-only.

## How to Run

From this skill's directory, with the available Python 3.11+ command (`python3`
or `python`):

~~~bash
python3 scripts/graph_review.py validate templates/example.json
python3 scripts/graph_review.py analyze templates/example.json --focus task-handoff --depth 1
python3 scripts/graph_review.py analyze templates/example.json --format mermaid
~~~

The CLI reads one JSON file and prints JSON or Mermaid to stdout. It never
writes the input or mutates the graph. Invalid input returns a nonzero code with
structured errors on stdout.

## Quick Reference

| File | Purpose |
|---|---|
| `references/workflow.md` | Mermaid state diagrams and owner/entry/exit rules for planning, deliverable revision, improvement promotion, plus the example's simpler path |
| `references/evaluations.md` | Role-specific questions at the right moments, mechanical vs semantic checks, proportionality, rework/stop rules |
| `references/patterns.md` | Source map for roles, routing, planning, collaboration, memory, recovery, reflection, evaluation, resource optimization, and cautions |
| `scripts/graph_review.py` | Read-only CLI: validate, bounded neighborhood, dependency cycles, requirement/evaluation gaps, redundant ordinary dependency candidates, Mermaid output |
| `templates/example.json` | Generic before graph with one redundant dependency and incomplete requirement evidence |

## Procedure

Select one active branch first using `references/loading.md`. Do not preload all
workflow references, pillar contracts or source documents. Small changes can use
a short outcome/check record without constructing a graph.

1. **Frame before fan-out.** Follow the planning diagram in
   `references/workflow.md`: outcome and non-goals, current end-to-end path,
   neighborhood/impact, reuse/delete/merge/simplify/no-change alternatives,
   smallest sufficient plan, then implement/evaluate/revise. Ask big-picture
   questions before building, when scope changes, and when a loop stalls. Keep
   the existing board/spec as authority and create no shadow tracker. Done when
   the smallest plan names its requirement/evaluation coverage and non-goals.
2. **Check the declared graph mechanically.** Run `validate` first, then
   `analyze` (optionally with `--focus` and bounded `--depth`/`--max-nodes`).
   A focused slice cannot establish whole-project coverage; inspect the full
   relevant graph before claiming overall requirement completeness.
   Link a task or deliverable to its requirement with `satisfies`. Check
   `unassigned_requirements` across the entire input, then compare
   `counts.requirements` with `scope.requirements_outside`. Zero inspected means
   no coverage assessment. Follow `satisfies` in either direction within the
   walk limits. Only `depends_on` controls scheduling.
   Inspect dependency cycles (scheduling only), requirement/evaluation gaps,
   and redundant ordinary dependency candidates. Read the reported scope,
   limits, and truncation flag rather than assuming full coverage. Done when
   validation passes and the graph check's limits and findings are recorded.
3. **Evaluate and revise at the owner's moment.** Use the role questions in
   `references/evaluations.md`; keep mechanical checks separate from semantic
   judgments; use a short check for small reversible work. Default to two
   rework passes; after the same material finding twice without new evidence,
   stop and return a specific blocker. Record both positive evidence and unmet
   criteria, bind evidence to the candidate, and spend no extra model call on a
   deterministic decision. A current rejection blocks coverage even alongside
   an evidenced acceptance. Inspect `conflicting_acceptances` and the rejection,
   resolve the disagreement on a frozen candidate or return a specific blocker.
4. **Promote improvements separately.** For any shared-skill creation or
   revision, first read `references/skill-governance.md`. Reuse the existing
   promotion process. Keep accepted, rejected and blocked proposals distinct.

## Pitfalls

- Loading this skill is advisory: it does not authorize dispatch, ticket or
  board writes, model runs, or edits to shared skills and live configuration.
- Do not recreate a tracker; the existing board and specs stay authoritative.
- Do not feed the script a knowledge corpus or invent edges for it; it analyses
  only the caller-supplied compact graph.
- Typed `feedback` edges may cycle; scheduling `depends_on` edges must not.
- Redundant suggestions cover ordinary `depends_on` edges with a proven
  alternative `depends_on` path only. Never propose dropping `safety`, `review`,
  `authorization`, or `evaluation` edges; preserve required behavior,
  source/candidate bindings, and observable contracts. A lower edge count alone
  is not success.
- Graph data and verdicts are declarations, not proof of semantic correctness
  or truthful evidence. `covered: true` without an accepted, evidenced
  evaluation for the current candidate is rejected as false coverage.
- Traversal is bounded; read the scope, limits, and truncation fields instead
  of assuming a silent full walk.
- Configured is not enforced; reported success is not measured; a scalar score
  is not requirement coverage.

## Verification

- `python3 scripts/graph_review.py validate templates/example.json` exits 0;
  malformed, duplicate, unknown-endpoint, unsupported-kind, and false-coverage
  inputs exit nonzero with structured errors.
- `analyze` returns JSON containing a Mermaid graph, explicit scope/limits,
  dependency-cycle results, requirement/evaluation gaps, and redundancy
  suggestions whose alternative paths really exist in the declared graph.
- A role record shows positive evidence and unmet criteria, candidate identity,
  rework count within the existing assignment limit, and any blocker returned.
- Small reversible work uses the short check in `references/evaluations.md`,
  while protected review edges stay intact through any revision.
- Exit zero and `ok: true` mean valid input/analysis, not accepted work; inspect
  the reported gaps and obtain the actual role verdict.
