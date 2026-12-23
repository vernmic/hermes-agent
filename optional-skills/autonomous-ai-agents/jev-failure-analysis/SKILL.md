---
name: jev-failure-analysis
description: Isolate why a bounded Jev decision went wrong.
version: 1.1.0
author: Vern (vernmic) + Hermes Agent
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    category: autonomous-ai-agents
    tags: [automation, jev, engineering, pillar-03]
---

# Jev Failure Analysis Skill

Explain a wrong or unstable judgment by changing one input at a time. Keep a correct neighbor as a regression witness.

## When to Use

A decision disagrees with a labeled case. Resolve parsing or transport failures at the client first.

## Prerequisites

Read the P03 working rules in `references/contract.md`. For a disputed detail, select the relevant heading in the attached `references/source-index.json` and use `read_file` on that range of `references/pillar-source.md`. If unavailable, mark that source gap.

## How to Run

Work offline with the current assignment and a versioned example. Use `terminal` for exact checks. A live action needs a verified capability and existing authority.

## Quick Reference

A valid refusal is routed as success. First compare literal policy terms against a negated question, then test whether option order changes the outcome.

## Procedure

1. Freeze the failing question, engine identity, options and exact input. Identify what evidence was available at decision time.
2. Vary one suspected factor such as polarity, irrelevant history or option order. Hold other factors fixed.
3. Give the owner a minimal pair and the next discriminating test. Mark unrun comparisons as hypotheses.

## Pitfalls

Keep unverified research assumptions out of runtime decisions. A missing capability leaves a proposal for the owner. Never substitute an invented result or bypass a gate.

## Verification

The report distinguishes an input defect, a question defect and a client bug, or explicitly states what still separates them.
