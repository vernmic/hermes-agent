---
name: jev-evaluation-policy
description: Test Jev acceptance rules on held-out decisions.
version: 1.1.0
author: Vern (vernmic) + Hermes Agent
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    category: autonomous-ai-agents
    tags: [automation, jev, engineering, pillar-06]
---

# Jev Evaluation Policy Skill

Judge whether a bounded decision is reliable enough for its proposed use. Keep consequential errors visible alongside coverage.

## When to Use

A question, model, route or proposed threshold changes. Ordinary unit-test pass counts do not calibrate a decision policy.

## Prerequisites

Read the P06 working rules in `references/contract.md`. For a disputed detail, select the relevant heading in the attached `references/source-index.json` and use `read_file` on that range of `references/pillar-source.md`. If unavailable, mark that source gap.

## How to Run

Work offline with the current assignment and a versioned example. Use `terminal` for exact checks. A live action needs a verified capability and existing authority.

## Quick Reference

A rule accepts one easy case and abstains on nine. Show one of ten covered and nine needing another path even if the accepted answer is correct.

## Procedure

1. Define the costliest wrong acceptance and the fallback for abstention. Freeze labels before examining the candidate.
2. Separate tuning cases from independent cases by origin. Test ties, malformed answers, missing evidence and unsupported inputs.
3. Report counts of correct and incorrect acceptances, refusals and abstentions by case type with denominators. Preserve hard vetoes.

## Pitfalls

Keep unverified research assumptions out of runtime decisions. A missing capability leaves a proposal for the owner. Never substitute an invented result or bypass a gate.

## Verification

The owner can inspect each false acceptance and the unserved cases. With no independent sample, report the evidence gap.
