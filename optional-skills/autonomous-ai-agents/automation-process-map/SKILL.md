---
name: automation-process-map
description: Trace a workflow before automating or changing it.
version: 1.1.0
author: Vern (vernmic) + Hermes Agent
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    category: autonomous-ai-agents
    tags: [automation, jev, engineering, pillar-00]
---

# Automation Process Map Skill

Recover what happens today, including waits, failure paths and who may act. Use this even for automation with no Jev component.

## When to Use

A behavior change spans transitions, an undocumented handoff or a retry. For one obvious reversible edit, a short trace suffices.

## Prerequisites

Read the P00 working rules in `references/contract.md`. For a disputed detail, select the relevant heading in the attached `references/source-index.json` and use `read_file` on that range of `references/pillar-source.md`. If unavailable, mark that source gap.

## How to Run

Work offline with the current assignment and a versioned example. Use `terminal` for exact checks. A live action needs a verified capability and existing authority.

## Quick Reference

A refused write can still request review. Trace refusal and capture as separate effects. A missing receipt leaves capture unknown.

## Procedure

1. Trace one real input from trigger to consumer. Mark each step stated, inferred with reason, or unknown.
2. Walk failure, cancellation and resume paths. Identify which owner can change state and which conditions remain open.
3. Separate the proposed map. Return the first unsafe assumption and the smallest safe next action.

## Pitfalls

Keep unverified research assumptions out of runtime decisions. A missing capability leaves a proposal for the owner. Never substitute an invented result or bypass a gate.

## Verification

An independent reader can trace each guard to evidence and distinguish safe-to-start from safe-to-finish.
