---
name: jev-decision-composition
description: Split automation across code, Jev and human judgment.
version: 1.1.0
author: Vern (vernmic) + Hermes Agent
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    category: autonomous-ai-agents
    tags: [automation, jev, engineering, pillar-08]
---

# Jev Decision Composition Skill

Choose where one recurring workflow decision belongs. Preserve existing authority and keep side effects in ordinary code.

## When to Use

A plan mixes deterministic tests, classification and open-ended revision. Start from the actual process trace.

## Prerequisites

Read the P08 working rules in `references/contract.md`. For a disputed detail, select the relevant heading in the attached `references/source-index.json` and use `read_file` on that range of `references/pillar-source.md`. If unavailable, mark that source gap.

## How to Run

Work offline with the current assignment and a versioned example. Use `terminal` for exact checks. A live action needs a verified capability and existing authority.

## Quick Reference

Code detects a missing test run. A bounded judgment can route a documented review finding. The Engineer drafts a repair. Neither decision grants deployment.

## Procedure

1. List the inputs and possible effects of one fork. Keep exact predicates, joins, vetoes and retries in code.
2. Consider Jev for bounded judgments with supplied options. Keep synthesis with the author and decisions about scope with the owner.
3. Sketch a shadow comparison with the current route. Specify the fallback and which evidence would justify changing it.

## Pitfalls

Keep unverified research assumptions out of runtime decisions. A missing capability leaves a proposal for the owner. Never substitute an invented result or bypass a gate.

## Verification

Trace success, abstention and a stale reply. The proposed route cannot override a failed mandatory check or act on a superseded revision.
