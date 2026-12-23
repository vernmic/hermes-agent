---
name: jev-context-preparation
description: Prepare minimal, replayable evidence for one decision.
version: 1.1.0
author: Vern (vernmic) + Hermes Agent
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    category: autonomous-ai-agents
    tags: [automation, jev, engineering, pillar-05]
---

# Jev Context Preparation Skill

Select what the decision maker could actually know at the relevant time. Keep counterevidence in view.

## When to Use

Excess history, conflicting sources or stale retrieval could change a decision. Use extraction to identify missing source spans.

## Prerequisites

Read the P05 working rules in `references/contract.md`. For a disputed detail, select the relevant heading in the attached `references/source-index.json` and use `read_file` on that range of `references/pillar-source.md`. If unavailable, mark that source gap.

## How to Run

Work offline with the current assignment and a versioned example. Use `terminal` for exact checks. A live action needs a verified capability and existing authority.

## Quick Reference

When replaying a patch review, include the failing check and its baseline. Omit the later merge verdict to prevent answer leakage.

## Procedure

1. Name the judgment, time boundary and candidate revision. List only fields needed by the consumer.
2. Compute exact values in code. Include necessary history, exceptions and contrary evidence. Remove future labels and duplicates.
3. Bind the prepared view to its source locators. Mark truncation and send missing facts to the evidence owner.

## Pitfalls

Keep unverified research assumptions out of runtime decisions. A missing capability leaves a proposal for the owner. Never substitute an invented result or bypass a gate.

## Verification

Another reviewer can reconstruct the same view and identify missing inputs before the decision is consumed.
