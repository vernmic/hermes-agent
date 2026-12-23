---
name: jev-graph-evolution
description: Reconcile versioned claims and conflicting evidence.
version: 1.1.0
author: Vern (vernmic) + Hermes Agent
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    category: autonomous-ai-agents
    tags: [automation, jev, engineering, pillar-07]
---

# Jev Graph Evolution Skill

Compare claims and trace evidence lineage. Use engineering-graph-loops for task ordering and redundant scheduling edges.

## When to Use

Two sources appear to conflict, duplicate one another or describe different revisions of the same fact.

## Prerequisites

Read the P07 working rules in `references/contract.md`. For a disputed detail, select the relevant heading in the attached `references/source-index.json` and use `read_file` on that range of `references/pillar-source.md`. If unavailable, mark that source gap.

## How to Run

Work offline with the current assignment and a versioned example. Use `terminal` for exact checks. A live action needs a verified capability and existing authority.

## Quick Reference

Two reports disagree on a default. Check whether one describes a new install and the other an upgraded profile before marking either obsolete.

## Procedure

1. Bind each assertion to its original source, revision, applicable interval and conditions. Group copies by shared origin.
2. Check comparability before labeling the directed relation. Keep variants or missing context explicit.
3. Propose the smallest evidence change, affected consumers and a settling test. Stop propagation at already-checked versions.

## Pitfalls

Keep unverified research assumptions out of runtime decisions. A missing capability leaves a proposal for the owner. Never substitute an invented result or bypass a gate.

## Verification

An independent reader can distinguish correction from version drift. No stored claim is retired by this analysis.
