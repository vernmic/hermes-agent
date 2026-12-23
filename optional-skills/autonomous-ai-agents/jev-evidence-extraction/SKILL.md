---
name: jev-evidence-extraction
description: Locate exact claim spans and their qualifying text.
version: 1.1.0
author: Vern (vernmic) + Hermes Agent
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    category: autonomous-ai-agents
    tags: [automation, jev, engineering, pillar-04]
---

# Jev Evidence Extraction Skill

Prepare bounded evidence choices for a disputed claim. Keep the original text and its location together.

## When to Use

A review requires exact spans from a release note, specification or table. Use context preparation when spans are already known.

## Prerequisites

Read the P04 working rules in `references/contract.md`. For a disputed detail, select the relevant heading in the attached `references/source-index.json` and use `read_file` on that range of `references/pillar-source.md`. If unavailable, mark that source gap.

## How to Run

Work offline with the current assignment and a versioned example. Use `terminal` for exact checks. A live action needs a verified capability and existing authority.

## Quick Reference

A release note says a feature works only on fresh installs. Selecting the feature sentence alone would lose the upgrade exception.

## Procedure

1. Anchor the revision. Split the source into addressable fragments with stable offsets and retain neighboring conditions.
2. Build a candidate list with an unresolved exit. Let a bounded choice select identifiers only. Copy source bytes in code.
3. Return each quotation with locator, qualifying spans, omissions and the question it can settle.

## Pitfalls

Keep unverified research assumptions out of runtime decisions. A missing capability leaves a proposal for the owner. Never substitute an invented result or bypass a gate.

## Verification

Every span reconstructs from the frozen source. Ambiguous boundaries or missing qualifiers keep the claim open.
