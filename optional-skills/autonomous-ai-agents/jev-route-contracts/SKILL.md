---
name: jev-route-contracts
description: Check Jev request limits, identity and failure handling.
version: 1.1.0
author: Vern (vernmic) + Hermes Agent
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    category: autonomous-ai-agents
    tags: [automation, jev, engineering, pillar-01]
---

# Jev Route Contracts Skill

Bind an integration to the actual decision endpoint and response shape. Design the check from recorded fixtures before any live use.

## When to Use

A client, route, alias or envelope changes. Use question design for a labeling issue with an unchanged envelope.

## Prerequisites

Read the P01 working rules in `references/contract.md`. For a disputed detail, select the relevant heading in the attached `references/source-index.json` and use `read_file` on that range of `references/pillar-source.md`. If unavailable, mark that source gap.

## How to Run

Work offline with the current assignment and a versioned example. Use `terminal` for exact checks. A live action needs a verified capability and existing authority.

## Quick Reference

An adapter returns HTTP 200 but omits one decision. Hold the dependent action and retain the missing key. Do not retry ambiguous work blindly.

## Procedure

1. Compare a sanitized known request and reply with the proposed serializer. Record route and resolved engine version.
2. Measure the serialized payload and check response keys, primitive types and limits. Separate permanent rejection from an unknown outcome.
3. Give the Integrator a compatibility table and the first unsupported operation.

## Pitfalls

Keep unverified research assumptions out of runtime decisions. A missing capability leaves a proposal for the owner. Never substitute an invented result or bypass a gate.

## Verification

The fixture accepts a complete envelope and blocks a missing decision or unexpected version before any effect.
