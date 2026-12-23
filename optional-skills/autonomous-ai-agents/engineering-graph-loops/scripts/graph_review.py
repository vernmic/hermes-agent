#!/usr/bin/env python3
"""Read-only dependency/evidence graph review for engineering planning.

Usage:
  python3 graph_review.py validate GRAPH.json [--format json|mermaid]
  python3 graph_review.py analyze GRAPH.json [--focus NODE] [--depth 1]
      [--max-nodes 100] [--format json|mermaid]

JSON contract (schema_version 1; all top-level fields required):
{
  "schema_version": 1,
  "candidate": "cand-id",
  "nodes": [
    {"id": "req-1", "type": "requirement", "label": "optional text",
     "covered": false}
  ],
  "edges": [
    {"id": "e1", "type": "depends_on", "from": "task-b", "to": "task-a"}
  ],
  "evaluations": [
    {"id": "ev1", "requirement": "req-1", "candidate": "cand-id",
     "verdict": "accepted|rejected|pending", "evidence": ["command output"]}
  ]
}

Node types: requirement, task, decision, deliverable.
Edge types: depends_on (ordinary scheduling dependency, directed dependent ->
prerequisite); satisfies (task or deliverable -> requirement, planned work only);
feedback (typed feedback, may cycle); safety, review,
authorization, evaluation (protected, never proposed for removal).
`covered` is optional on requirements only; true is rejected as false coverage
unless an evidenced acceptance exists and the candidate has no rejection
for that requirement. Unassigned requirements are always graph-wide.
Focus follows depends_on and satisfies in both directions up to `depth`,
bounded by `max_nodes`; output states scope/limits and any truncation. One JSON
file in, stdout only: no writes, model, network, subprocess or bank calls.
Suggestions never mutate the graph and never assert shortest path is best.
"""

from __future__ import annotations

import argparse
import json
from collections import deque
from pathlib import Path
from typing import TypeGuard

SCHEMA_VERSION = 1
NODE_TYPES = frozenset({"requirement", "task", "decision", "deliverable"})
DEPENDENCY = "depends_on"
FEEDBACK = "feedback"
SATISFIES = "satisfies"
PROTECTED_EDGE_TYPES = frozenset({"safety", "review", "authorization", "evaluation"})
EDGE_TYPES = frozenset({DEPENDENCY, SATISFIES, FEEDBACK, *PROTECTED_EDGE_TYPES})
VERDICTS = frozenset({"accepted", "rejected", "pending"})
MAX_GRAPH_NODES = 500
MAX_GRAPH_EDGES = 2000
MAX_EVALUATIONS = 1000
MAX_DEPTH = 8
DEFAULT_MAX_NODES = 100


def _is_text(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and bool(value.strip())


def _validate_nodes(data: dict, errors: list[str]) -> dict[str, dict]:
    nodes = data.get("nodes")
    if not isinstance(nodes, list):
        errors.append("nodes must be a list")
        return {}
    if len(nodes) > MAX_GRAPH_NODES:
        errors.append(f"graph has {len(nodes)} nodes; limit is {MAX_GRAPH_NODES}")
    by_id: dict[str, dict] = {}
    for index, node in enumerate(nodes):
        if not isinstance(node, dict):
            errors.append(f"node[{index}] must be an object")
            continue
        node_id = node.get("id")
        if not _is_text(node_id):
            errors.append(f"node[{index}] needs a non-empty id")
            continue
        if node_id in by_id:
            errors.append(f"duplicate node id: {node_id}")
            continue
        node_type = node.get("type")
        if not _is_text(node_type) or node_type not in NODE_TYPES:
            errors.append(f"node {node_id}: unsupported type {node_type!r}")
        if "label" in node and not isinstance(node["label"], str):
            errors.append(f"node {node_id}: label must be a string")
        if "covered" in node:
            if node_type != "requirement":
                errors.append(f"node {node_id}: covered is only valid on requirements")
            elif not isinstance(node["covered"], bool):
                errors.append(f"node {node_id}: covered must be a boolean")
        by_id[node_id] = node
    return by_id


def _validate_edges(data: dict, nodes: dict[str, dict], errors: list[str]) -> None:
    edges = data.get("edges")
    if not isinstance(edges, list):
        errors.append("edges must be a list")
        return
    if len(edges) > MAX_GRAPH_EDGES:
        errors.append(f"graph has {len(edges)} edges; limit is {MAX_GRAPH_EDGES}")
    seen_ids: set[str] = set()
    seen_shapes: set[tuple[str, str, str]] = set()
    for index, edge in enumerate(edges):
        if not isinstance(edge, dict):
            errors.append(f"edge[{index}] must be an object")
            continue
        edge_id = edge.get("id")
        if not _is_text(edge_id):
            errors.append(f"edge[{index}] needs a non-empty id")
            continue
        if edge_id in seen_ids:
            errors.append(f"duplicate edge id: {edge_id}")
            continue
        seen_ids.add(edge_id)
        edge_type = edge.get("type")
        if not _is_text(edge_type) or edge_type not in EDGE_TYPES:
            errors.append(f"edge {edge_id}: unsupported type {edge_type!r}")
        source, target = edge.get("from"), edge.get("to")
        for label, endpoint in (("from", source), ("to", target)):
            if not _is_text(endpoint):
                errors.append(f"edge {edge_id}: {label} must be a non-empty node id")
            elif endpoint not in nodes:
                errors.append(f"edge {edge_id}: unknown endpoint {endpoint!r}")
        if _is_text(edge_type) and edge_type in EDGE_TYPES and _is_text(source) and _is_text(target):
            if edge_type == SATISFIES and (
                nodes.get(source, {}).get("type") not in ("task", "deliverable")
                or nodes.get(target, {}).get("type") != "requirement"
            ):
                errors.append(f"edge {edge_id}: satisfies must link task or deliverable to requirement")
            shape = (edge_type, source, target)
            if shape in seen_shapes:
                errors.append(f"duplicate edge: {source} -[{edge_type}]-> {target}")
            seen_shapes.add(shape)


def _validate_evaluations(data: dict, nodes: dict[str, dict], errors: list[str]) -> None:
    evaluations = data.get("evaluations")
    if not isinstance(evaluations, list):
        errors.append("evaluations must be a list")
        return
    if len(evaluations) > MAX_EVALUATIONS:
        errors.append(f"graph has {len(evaluations)} evaluations; limit is {MAX_EVALUATIONS}")
    seen_ids: set[str] = set()
    for index, evaluation in enumerate(evaluations):
        if not isinstance(evaluation, dict):
            errors.append(f"evaluation[{index}] must be an object")
            continue
        evaluation_id = evaluation.get("id")
        if not _is_text(evaluation_id):
            errors.append(f"evaluation[{index}] needs a non-empty id")
            continue
        if evaluation_id in seen_ids:
            errors.append(f"duplicate evaluation id: {evaluation_id}")
            continue
        seen_ids.add(evaluation_id)
        requirement = evaluation.get("requirement")
        if not _is_text(requirement):
            errors.append(f"evaluation {evaluation_id}: requirement must be a node id")
        elif requirement not in nodes:
            errors.append(f"evaluation {evaluation_id}: unknown requirement {requirement!r}")
        elif nodes[requirement].get("type") != "requirement":
            errors.append(f"evaluation {evaluation_id}: target {requirement!r} is not a requirement")
        if not _is_text(evaluation.get("candidate")):
            errors.append(f"evaluation {evaluation_id}: candidate must be a non-empty string")
        if not _is_text(evaluation.get("verdict")) or evaluation["verdict"] not in VERDICTS:
            errors.append(
                f"evaluation {evaluation_id}: unsupported verdict {evaluation.get('verdict')!r}"
            )
        evidence = evaluation.get("evidence")
        if not isinstance(evidence, list):
            errors.append(f"evaluation {evaluation_id}: evidence must be a list")
        else:
            for item_index, item in enumerate(evidence):
                if not _is_text(item):
                    errors.append(
                        f"evaluation {evaluation_id}: evidence[{item_index}] must be non-empty text"
                    )


def _evaluation_reasons(evaluation: dict, candidate: str) -> list[str]:
    reasons: list[str] = []
    if evaluation["candidate"] != candidate:
        reasons.append("candidate_mismatch")
    if not evaluation["evidence"]:
        reasons.append("no_evidence")
    if evaluation["verdict"] != "accepted":
        reasons.append(f"verdict={evaluation['verdict']}")
    return reasons


def _coverage(nodes: list[dict], evaluations: list[dict], candidate: str) -> dict[str, list]:
    requirement_ids = [node["id"] for node in nodes if node["type"] == "requirement"]
    valid: dict[str, list[str]] = {node_id: [] for node_id in requirement_ids}
    rejected = {
        row["requirement"] for row in evaluations
        if row["candidate"] == candidate and row["verdict"] == "rejected"
    }
    evaluation_gaps: list[dict] = []
    for evaluation in evaluations:
        reasons = _evaluation_reasons(evaluation, candidate)
        if reasons:
            evaluation_gaps.append(
                {
                    "evaluation": evaluation["id"],
                    "requirement": evaluation["requirement"],
                    "reasons": reasons,
                }
            )
        elif evaluation["requirement"] in valid:
            valid[evaluation["requirement"]].append(evaluation["id"])
    covered = [
        {"requirement": node_id, "evaluations": valid[node_id]}
        for node_id in requirement_ids
        if valid[node_id] and node_id not in rejected
    ]
    gaps = [
        {
            "requirement": node_id,
            "reason": (
                f"rejected for candidate {candidate!r}" if node_id in rejected
                else f"no accepted, evidenced evaluation for candidate {candidate!r}"
            ),
            "conflicting_acceptances": valid[node_id],
            "evaluations": [gap for gap in evaluation_gaps if gap["requirement"] == node_id],
        }
        for node_id in requirement_ids
        if not valid[node_id] or node_id in rejected
    ]
    return {"covered": covered, "gaps": gaps, "evaluation_gaps": evaluation_gaps}


def validate_graph(data: object) -> list[str]:
    if not isinstance(data, dict):
        return ["graph must be a JSON object"]
    errors: list[str] = []
    version = data.get("schema_version")
    if type(version) is not int or version != SCHEMA_VERSION:
        errors.append(f"unsupported schema_version: {data.get('schema_version')!r}")
    candidate = data.get("candidate")
    if not _is_text(candidate):
        errors.append("candidate must be a non-empty string")
    nodes = _validate_nodes(data, errors)
    _validate_edges(data, nodes, errors)
    _validate_evaluations(data, nodes, errors)
    if not errors and _is_text(candidate):
        coverage = _coverage(data["nodes"], data["evaluations"], candidate)
        covered_ids = {entry["requirement"] for entry in coverage["covered"]}
        for node_id, node in nodes.items():
            if node.get("covered") is True and node_id not in covered_ids:
                errors.append(
                    f"requirement {node_id}: false coverage claim "
                    f"(missing evidenced acceptance or outstanding rejection for {candidate!r})"
                )
    return errors


def _dependency_cycles(nodes: list[dict], edges: list[dict]) -> list[list[str]]:
    node_ids = [node["id"] for node in nodes]
    adjacency: dict[str, list[str]] = {node_id: [] for node_id in node_ids}
    for edge in edges:
        if edge["type"] == DEPENDENCY and edge["from"] in adjacency and edge["to"] in adjacency:
            adjacency[edge["from"]].append(edge["to"])
    for node_id, neighbors in adjacency.items():
        adjacency[node_id] = sorted(set(neighbors))
    color = {node_id: 0 for node_id in node_ids}
    stack: list[str] = []
    cycles: set[tuple[str, ...]] = set()

    def visit(node_id: str) -> None:
        color[node_id] = 1
        stack.append(node_id)
        for neighbor in adjacency[node_id]:
            if color[neighbor] == 0:
                visit(neighbor)
            elif color[neighbor] == 1:
                cycle = stack[stack.index(neighbor):]
                start = min(range(len(cycle)), key=lambda index: cycle[index])
                cycles.add(tuple(cycle[start:] + cycle[:start]))
        stack.pop()
        color[node_id] = 2

    for node_id in sorted(node_ids):
        if color[node_id] == 0:
            visit(node_id)
    return [list(cycle) for cycle in sorted(cycles)]


def _alternative_path(
    source: str,
    target: str,
    dependency_edges: list[dict],
    skip_edge_id: str,
    allowed_node_ids: set[str],
) -> list[str] | None:
    if source == target:
        return None
    adjacency: dict[str, list[str]] = {}
    for edge in dependency_edges:
        if edge["id"] == skip_edge_id:
            continue
        if edge["from"] in allowed_node_ids and edge["to"] in allowed_node_ids:
            adjacency.setdefault(edge["from"], []).append(edge["to"])
    for node_id, neighbors in adjacency.items():
        adjacency[node_id] = sorted(set(neighbors))
    physical_parent: dict[str, str | None] = {source: None}
    queue: deque[str] = deque([source])
    while queue:
        current = queue.popleft()
        for neighbor in adjacency.get(current, []):
            if neighbor in physical_parent:
                continue
            physical_parent[neighbor] = current
            if neighbor == target:
                path = [target]
                cursor: str | None = current
                while cursor is not None:
                    path.append(cursor)
                    cursor = physical_parent[cursor]
                return list(reversed(path))
            queue.append(neighbor)
    return None


def _redundant_dependencies(nodes: list[dict], edges: list[dict]) -> list[dict]:
    allowed = {node["id"] for node in nodes}
    dependency_edges = [
        edge
        for edge in edges
        if edge["type"] == DEPENDENCY
        and edge["from"] in allowed
        and edge["to"] in allowed
    ]
    suggestions: list[dict] = []
    for edge in dependency_edges:
        path = _alternative_path(edge["from"], edge["to"], dependency_edges, edge["id"], allowed)
        if path:
            suggestions.append(
                {
                    "edge": edge["id"],
                    "type": DEPENDENCY,
                    "from": edge["from"],
                    "to": edge["to"],
                    "alternative_path": path,
                }
            )
    return suggestions


def _mermaid_text(text: str) -> str:
    return " ".join(str(text).replace('"', "'").split())


def to_mermaid(nodes: list[dict], edges: list[dict]) -> str:
    lines = ["flowchart LR"]
    aliases = {node["id"]: f"n{index}" for index, node in enumerate(nodes)}
    for node in nodes:
        label = f"{node['id']} ({node['type']})"
        if node.get("label"):
            label += f": {node['label']}"
        lines.append(f'  {aliases[node["id"]]}["{_mermaid_text(label)}"]')
    for edge in edges:
        source = aliases.get(edge["from"])
        target = aliases.get(edge["to"])
        if source is None or target is None:
            continue
        if edge["type"] == DEPENDENCY:
            arrow = "-->"
        elif edge["type"] == FEEDBACK:
            arrow = "-.->"
        else:
            arrow = "==>"
        lines.append(f"  {source} {arrow}|{edge['type']}| {target}")
    return "\n".join(lines)


def focused_neighborhood(
    nodes: list[dict], edges: list[dict], focus: str, depth: int, max_nodes: int
) -> dict:
    node_ids = [node["id"] for node in nodes]
    dependencies: dict[str, set[str]] = {node_id: set() for node_id in node_ids}
    consumers: dict[str, set[str]] = {node_id: set() for node_id in node_ids}
    links: dict[str, set[str]] = {node_id: set() for node_id in node_ids}
    for edge in edges:
        if edge["type"] == DEPENDENCY and edge["from"] in dependencies and edge["to"] in consumers:
            dependencies[edge["from"]].add(edge["to"])
            consumers[edge["to"]].add(edge["from"])
        elif edge["type"] == SATISFIES:
            links[edge["from"]].add(edge["to"])
            links[edge["to"]].add(edge["from"])
    selected = [focus]
    seen = {focus}
    queue: deque[tuple[str, int]] = deque([(focus, 0)])
    truncated = False
    while queue:
        current, distance = queue.popleft()
        if distance >= depth:
            continue
        for neighbor in sorted(dependencies[current] | consumers[current] | links[current]):
            if neighbor in seen:
                continue
            if len(seen) >= max_nodes:
                truncated = True
                continue
            seen.add(neighbor)
            selected.append(neighbor)
            queue.append((neighbor, distance + 1))
    scoped_edges = [edge for edge in edges if edge["from"] in seen and edge["to"] in seen]
    return {
        "focus": focus,
        "depth": depth,
        "max_nodes": max_nodes,
        "truncated": truncated,
        "dependencies": sorted(dependencies[focus]),
        "consumers": sorted(consumers[focus]),
        "nodes": selected,
        "edges": scoped_edges,
    }


def analyze_graph(
    data: dict, *, focus: str | None = None, depth: int = 1, max_nodes: int = DEFAULT_MAX_NODES
) -> dict:
    errors = validate_graph(data)
    if errors:
        raise ValueError("; ".join(errors))
    if depth < 0 or depth > MAX_DEPTH:
        raise ValueError(f"depth must be between 0 and {MAX_DEPTH}")
    if max_nodes < 1 or max_nodes > MAX_GRAPH_NODES:
        raise ValueError(f"max_nodes must be between 1 and {MAX_GRAPH_NODES}")
    nodes = data["nodes"]
    edges = data["edges"]
    evaluations = data["evaluations"]
    neighborhood = None
    if focus is not None:
        if focus not in {node["id"] for node in nodes}:
            raise ValueError(f"unknown focus node: {focus}")
        neighborhood = focused_neighborhood(nodes, edges, focus, depth, max_nodes)
        scoped_ids = set(neighborhood["nodes"])
        scoped_nodes = [node for node in nodes if node["id"] in scoped_ids]
        scoped_edges = neighborhood["edges"]
        scoped_evaluations = [
            evaluation for evaluation in evaluations if evaluation["requirement"] in scoped_ids
        ]
        scope = {
            "mode": "neighborhood",
            "focus": focus,
            "limits": {"depth": depth, "max_nodes": max_nodes},
            "truncated": neighborhood["truncated"],
        }
    else:
        scoped_nodes, scoped_edges, scoped_evaluations = nodes, edges, evaluations
        scope = {
            "mode": "full",
            "limits": {
                "max_depth": MAX_DEPTH,
                "max_nodes": MAX_GRAPH_NODES,
                "max_edges": MAX_GRAPH_EDGES,
                "max_evaluations": MAX_EVALUATIONS,
            },
            "truncated": False,
        }
    requirements = {node["id"] for node in nodes if node["type"] == "requirement"}
    assigned = {edge["to"] for edge in edges if edge["type"] == SATISFIES}
    in_scope = sum(node["type"] == "requirement" for node in scoped_nodes)
    scope["requirements_outside"] = len(requirements) - in_scope
    coverage = _coverage(scoped_nodes, scoped_evaluations, data["candidate"])
    report = {
        "ok": True,
        "candidate": data["candidate"],
        "scope": scope,
        "counts": {
            "nodes": len(scoped_nodes),
            "requirements": in_scope,
            "edges": len(scoped_edges),
            "evaluations": len(scoped_evaluations),
        },
        "dependency_cycles": _dependency_cycles(scoped_nodes, scoped_edges),
        "unassigned_requirements": sorted(requirements - assigned),
        "covered_requirements": coverage["covered"],
        "requirement_gaps": coverage["gaps"],
        "evaluation_gaps": coverage["evaluation_gaps"],
        "redundant_dependencies": _redundant_dependencies(scoped_nodes, scoped_edges),
        "mermaid": to_mermaid(scoped_nodes, scoped_edges),
        "boundaries": {
            "declared_data_only": True,
            "scope": "Unassigned requirements span the input graph. Coverage and evaluation gaps use only in-scope requirements.",
            "note": "Evaluations and edges are caller-declared data, not proof of semantic correctness or truthful evidence.",
            "removal_policy": "Only ordinary depends_on edges with an alternative depends_on path are suggested; never drop review, safety, authorization or evaluation edges; preserve required behavior, candidate bindings and observable contracts; lower edge count alone is not success.",
            "mutation": "none: read-only input and stdout only",
        },
    }
    if neighborhood is not None:
        report["neighborhood"] = {
            "focus": neighborhood["focus"],
            "depth": neighborhood["depth"],
            "max_nodes": neighborhood["max_nodes"],
            "truncated": neighborhood["truncated"],
            "dependencies": neighborhood["dependencies"],
            "consumers": neighborhood["consumers"],
            "nodes": neighborhood["nodes"],
        }
    return report


def _emit(payload: dict) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("validate", "analyze"))
    parser.add_argument("graph")
    parser.add_argument("--focus")
    parser.add_argument("--depth", type=int, default=1)
    parser.add_argument("--max-nodes", type=int, default=DEFAULT_MAX_NODES)
    parser.add_argument("--format", choices=("json", "mermaid"), default="json")
    args = parser.parse_args(argv)
    try:
        data = json.loads(Path(args.graph).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        _emit({"ok": False, "errors": [f"cannot read graph: {exc}"]})
        return 2
    errors = validate_graph(data)
    if errors:
        _emit({"ok": False, "errors": errors})
        return 2
    if args.command == "validate":
        if args.format == "mermaid":
            print(to_mermaid(data["nodes"], data["edges"]))
        else:
            _emit(
                {
                    "ok": True,
                    "candidate": data["candidate"],
                    "counts": {
                        "nodes": len(data["nodes"]),
                        "edges": len(data["edges"]),
                        "evaluations": len(data["evaluations"]),
                    },
                }
            )
        return 0
    try:
        report = analyze_graph(data, focus=args.focus, depth=args.depth, max_nodes=args.max_nodes)
    except ValueError as exc:
        _emit({"ok": False, "errors": [str(exc)]})
        return 2
    if args.format == "mermaid":
        print(report["mermaid"])
    else:
        _emit(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
