"""Behavior tests for the optional engineering-graph-loops skill's CLI helper."""

import importlib.util
import json
from itertools import pairwise
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SKILL_DIR = REPO / "optional-skills/autonomous-ai-agents/engineering-graph-loops"
SCRIPT = SKILL_DIR / "scripts/graph_review.py"
EXAMPLE = SKILL_DIR / "templates/example.json"

_spec = importlib.util.spec_from_file_location("engineering_graph_review", SCRIPT)
graph_review = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(graph_review)


def node(node_id, node_type="task", **extra):
    return {"id": node_id, "type": node_type, **extra}


def edge(edge_id, edge_type, source, target):
    return {"id": edge_id, "type": edge_type, "from": source, "to": target}


def evaluation(eval_id, requirement, *, candidate="cand-1", verdict="accepted", evidence=None):
    return {
        "id": eval_id,
        "requirement": requirement,
        "candidate": candidate,
        "verdict": verdict,
        "evidence": ["focused check output"] if evidence is None else evidence,
    }


def make_graph(nodes, edges=None, evaluations=None, candidate="cand-1"):
    return {
        "schema_version": 1,
        "candidate": candidate,
        "nodes": nodes,
        "edges": edges or [],
        "evaluations": evaluations or [],
    }


def run_cli(capsys, *argv):
    rc = graph_review.main(list(argv))
    return rc, capsys.readouterr().out


def test_focused_neighborhood_reports_direct_dependencies_and_consumers():
    graph = make_graph(
        [node("task-a"), node("task-b"), node("task-c"), node("task-outer")],
        [
            edge("e-ab", "depends_on", "task-a", "task-b"),
            edge("e-bc", "depends_on", "task-b", "task-c"),
            edge("e-oa", "depends_on", "task-outer", "task-a"),
        ],
    )
    report = graph_review.analyze_graph(graph, focus="task-b", depth=1)
    assert report["neighborhood"]["dependencies"] == ["task-c"]
    assert report["neighborhood"]["consumers"] == ["task-a"]
    assert set(report["neighborhood"]["nodes"]) == {"task-a", "task-b", "task-c"}
    assert report["scope"]["mode"] == "neighborhood"
    assert report["scope"]["limits"] == {"depth": 1, "max_nodes": 100}
    assert report["scope"]["truncated"] is False
    assert "task-outer" not in report["mermaid"]


def test_bounded_neighborhood_reports_truncation_instead_of_silent_cut():
    nodes = [node("hub")] + [node(f"leaf-{index}") for index in range(6)]
    edges = [edge(f"e-{index}", "depends_on", f"leaf-{index}", "hub") for index in range(6)]
    report = graph_review.analyze_graph(
        make_graph(nodes, edges), focus="hub", depth=1, max_nodes=3
    )
    assert report["scope"]["truncated"] is True
    assert report["neighborhood"]["truncated"] is True
    assert report["scope"]["limits"]["max_nodes"] == 3
    assert len(report["neighborhood"]["nodes"]) == 3
    assert report["counts"]["nodes"] == 3


def test_scheduling_dependency_cycle_is_found_but_feedback_cycle_is_allowed():
    dependency_graph = make_graph(
        [node("task-a"), node("task-b")],
        [
            edge("e-ab", "depends_on", "task-a", "task-b"),
            edge("e-ba", "depends_on", "task-b", "task-a"),
        ],
    )
    assert graph_review.validate_graph(dependency_graph) == []
    cycles = graph_review.analyze_graph(dependency_graph)["dependency_cycles"]
    assert any(set(cycle) == {"task-a", "task-b"} for cycle in cycles)

    feedback_graph = make_graph(
        [node("task-a"), node("task-b")],
        [
            edge("f-ab", "feedback", "task-a", "task-b"),
            edge("f-ba", "feedback", "task-b", "task-a"),
        ],
    )
    assert graph_review.validate_graph(feedback_graph) == []
    assert graph_review.analyze_graph(feedback_graph)["dependency_cycles"] == []


def test_duplicate_and_unknown_identities_are_rejected():
    duplicate_node = make_graph([node("task-a"), node("task-a")])
    assert any("duplicate node id" in error for error in graph_review.validate_graph(duplicate_node))

    duplicate_edge = make_graph(
        [node("task-a"), node("task-b")],
        [
            edge("e1", "depends_on", "task-a", "task-b"),
            edge("e1", "depends_on", "task-b", "task-a"),
        ],
    )
    assert any("duplicate edge id" in error for error in graph_review.validate_graph(duplicate_edge))

    unknown_edge = make_graph([node("task-a")], [edge("e1", "depends_on", "task-a", "missing")])
    assert any("unknown endpoint" in error for error in graph_review.validate_graph(unknown_edge))

    unknown_requirement = make_graph([node("task-a")], [], [evaluation("ev1", "missing-req")])
    assert any(
        "unknown requirement" in error
        for error in graph_review.validate_graph(unknown_requirement)
    )


def test_requirement_without_accepted_evidenced_evaluation_is_a_gap():
    graph = make_graph(
        [node("req-covered", "requirement"), node("req-gap", "requirement")],
        [],
        [evaluation("ev-covered", "req-covered")],
    )
    assert graph_review.validate_graph(graph) == []
    report = graph_review.analyze_graph(graph)
    assert report["covered_requirements"] == [
        {"requirement": "req-covered", "evaluations": ["ev-covered"]}
    ]
    assert [gap["requirement"] for gap in report["requirement_gaps"]] == ["req-gap"]


def test_candidate_mismatch_empty_evidence_and_rejected_verdict_do_not_cover():
    graph = make_graph(
        [node("req-1", "requirement")],
        [],
        [
            evaluation("ev-mismatch", "req-1", candidate="cand-other"),
            evaluation("ev-empty", "req-1", evidence=[]),
            evaluation("ev-rejected", "req-1", verdict="rejected"),
            evaluation("ev-pending", "req-1", verdict="pending"),
        ],
    )
    assert graph_review.validate_graph(graph) == []
    report = graph_review.analyze_graph(graph)
    assert report["covered_requirements"] == []
    assert [gap["requirement"] for gap in report["requirement_gaps"]] == ["req-1"]
    reasons = {gap["evaluation"]: set(gap["reasons"]) for gap in report["evaluation_gaps"]}
    assert reasons["ev-mismatch"] == {"candidate_mismatch"}
    assert reasons["ev-empty"] == {"no_evidence"}
    assert reasons["ev-rejected"] == {"verdict=rejected"}
    assert reasons["ev-pending"] == {"verdict=pending"}


def test_false_coverage_declaration_is_rejected():
    false_claim = make_graph([node("req-1", "requirement", covered=True)])
    errors = graph_review.validate_graph(false_claim)
    assert any("false coverage" in error for error in errors)
    with pytest.raises(ValueError):
        graph_review.analyze_graph(false_claim)

    supported_claim = make_graph(
        [node("req-1", "requirement", covered=True)],
        [],
        [evaluation("ev-1", "req-1")],
    )
    assert graph_review.validate_graph(supported_claim) == []


def test_unsupported_kinds_and_malformed_shapes_are_rejected():
    bad_node = make_graph([node("widget-1", "widget")])
    assert any("unsupported type" in error for error in graph_review.validate_graph(bad_node))

    bad_edge = make_graph([node("a"), node("b")], [edge("e1", "blocks", "a", "b")])
    assert any("unsupported type" in error for error in graph_review.validate_graph(bad_edge))

    bad_version = make_graph([node("a")])
    bad_version["schema_version"] = 2
    assert any("schema_version" in error for error in graph_review.validate_graph(bad_version))

    bad_shape = {
        "schema_version": 1,
        "candidate": "cand-1",
        "nodes": {},
        "edges": [],
        "evaluations": [],
    }
    assert any("nodes must be a list" in error for error in graph_review.validate_graph(bad_shape))

    bad_verdict = make_graph(
        [node("req-1", "requirement")],
        [],
        [
            {
                "id": "ev-1",
                "requirement": "req-1",
                "candidate": "cand-1",
                "verdict": "maybe",
                "evidence": ["output"],
            }
        ],
    )
    assert any("unsupported verdict" in error for error in graph_review.validate_graph(bad_verdict))


def test_protected_edges_are_never_proposed_for_removal():
    for edge_type in sorted(graph_review.PROTECTED_EDGE_TYPES):
        graph = make_graph(
            [node("task-a"), node("task-b"), node("task-c")],
            [
                edge("e-ab", "depends_on", "task-a", "task-b"),
                edge("e-bc", "depends_on", "task-b", "task-c"),
                edge("protected", edge_type, "task-a", "task-c"),
            ],
        )
        report = graph_review.analyze_graph(graph)
        assert report["redundant_dependencies"] == []


def test_transitive_dependency_suggestion_reports_real_alternate_path():
    graph = make_graph(
        [node("task-a"), node("task-b"), node("task-c"), node("task-d")],
        [
            edge("e-ab", "depends_on", "task-a", "task-b"),
            edge("e-bc", "depends_on", "task-b", "task-c"),
            edge("e-ac", "depends_on", "task-a", "task-c"),
            edge("e-dc", "depends_on", "task-d", "task-c"),
        ],
    )
    suggestions = graph_review.analyze_graph(graph)["redundant_dependencies"]
    assert suggestions == [
        {
            "edge": "e-ac",
            "type": "depends_on",
            "from": "task-a",
            "to": "task-c",
            "alternative_path": ["task-a", "task-b", "task-c"],
        }
    ]
    dependency_pairs = {
        (item["from"], item["to"])
        for item in graph["edges"]
        if item["type"] == "depends_on" and item["id"] != "e-ac"
    }
    path = suggestions[0]["alternative_path"]
    assert all(
        (source, target) in dependency_pairs
        for source, target in pairwise(path)
    )


def test_cli_example_emits_gaps_suggestion_and_mermaid(capsys):
    rc, output = run_cli(capsys, "analyze", str(EXAMPLE))
    assert rc == 0
    report = json.loads(output)
    assert report["ok"] is True
    assert report["candidate"] == "cand-example-1"
    assert report["mermaid"].startswith("flowchart LR")
    assert "review" in report["mermaid"]
    assert {gap["requirement"] for gap in report["requirement_gaps"]} == {
        "req-outcome",
        "req-review",
    }
    assert report["redundant_dependencies"][0]["edge"] == "dep-handoff-spec"
    assert report["redundant_dependencies"][0]["alternative_path"] == [
        "task-handoff",
        "task-build",
        "task-spec",
    ]
    assert {gap["evaluation"] for gap in report["evaluation_gaps"]} == {
        "eval-outcome-mismatch",
        "eval-review-no-evidence",
        "eval-outcome-rejected",
    }

    rc_mermaid, mermaid = run_cli(capsys, "analyze", str(EXAMPLE), "--format", "mermaid")
    assert rc_mermaid == 0
    assert mermaid.strip().startswith("flowchart LR")


def test_cli_invalid_input_returns_nonzero(tmp_path, capsys):
    malformed = tmp_path / "malformed.json"
    malformed.write_text("{not json", encoding="utf-8")
    rc, output = run_cli(capsys, "validate", str(malformed))
    assert rc == 2
    assert json.loads(output)["ok"] is False

    invalid_graph = tmp_path / "invalid.json"
    invalid_graph.write_text(
        json.dumps(make_graph([node("a")], [edge("e1", "blocks", "a", "a")])),
        encoding="utf-8",
    )
    rc, output = run_cli(capsys, "analyze", str(invalid_graph))
    assert rc == 2
    payload = json.loads(output)
    assert payload["ok"] is False
    assert payload["errors"]


def test_cli_validate_example_and_focus_error(capsys):
    rc, output = run_cli(capsys, "validate", str(EXAMPLE))
    assert rc == 0
    payload = json.loads(output)
    assert payload["ok"] is True
    assert payload["candidate"] == "cand-example-1"

    rc_focus, focus_output = run_cli(
        capsys, "analyze", str(EXAMPLE), "--focus", "missing-node"
    )
    assert rc_focus == 2
    assert "unknown focus node" in json.loads(focus_output)["errors"][0]


@pytest.mark.parametrize("field", ["node", "edge", "verdict"])
def test_non_string_enum_values_return_validation_errors(field):
    graph = make_graph([node("req", "requirement"), node("task")],
                       [edge("dep", "depends_on", "task", "req")],
                       [evaluation("ev", "req")])
    if field == "node":
        graph["nodes"][0]["type"] = []
    elif field == "edge":
        graph["edges"][0]["type"] = {}
    else:
        graph["evaluations"][0]["verdict"] = []
    assert graph_review.validate_graph(graph)


def test_focus_traces_work_to_requirements_without_creating_schedule_edges():
    graph = make_graph(
        [node("build"), node("ship", "deliverable"), node("r", "requirement"),
         node("orphan", "requirement")],
        [edge("work", "satisfies", "build", "r"), edge("result", "satisfies", "ship", "r")],
    )
    report = graph_review.analyze_graph(graph, focus="build")
    assert [gap["requirement"] for gap in report["requirement_gaps"]] == ["r"]
    assert report["scope"]["requirements_outside"] == 1
    assert report["unassigned_requirements"] == ["orphan"]
    assert report["neighborhood"]["dependencies"] == []
    assert report["redundant_dependencies"] == []
    reverse = graph_review.analyze_graph(graph, focus="r")
    assert set(reverse["neighborhood"]["nodes"]) == {"build", "ship", "r"}
    bounded = graph_review.analyze_graph(graph, focus="build", max_nodes=1)
    assert bounded["scope"]["truncated"]
    assert bounded["scope"]["requirements_outside"] == 2
    assert bounded["counts"]["requirements"] == 0
    graph["edges"][0].update({"from": "r", "to": "build"})
    assert graph_review.validate_graph(graph)


def test_current_rejection_blocks_coverage_in_either_order_but_old_one_does_not():
    reject = evaluation("fail", "r", verdict="rejected")
    graph = make_graph([node("r", "requirement")], [],
                       [evaluation("pass", "r"), reject])
    for _ in range(2):
        report = graph_review.analyze_graph(graph)
        assert not report["covered_requirements"]
        assert report["requirement_gaps"][0]["conflicting_acceptances"] == ["pass"]
        graph["evaluations"].reverse()
    graph["nodes"][0]["covered"] = True
    assert any("false coverage" in e for e in graph_review.validate_graph(graph))
    reject["candidate"] = "older"
    assert graph_review.validate_graph(graph) == []


def test_schema_version_must_be_explicit_integer_one():
    graph = make_graph([node("a")])
    del graph["schema_version"]
    assert graph_review.validate_graph(graph)
    for version in (True, 1.0):
        graph["schema_version"] = version
        assert graph_review.validate_graph(graph)


def test_example_focus_does_not_hide_missing_evidence():
    report = graph_review.analyze_graph(json.loads(EXAMPLE.read_text(encoding="utf-8")),
                                        focus="task-build")
    assert {gap["requirement"] for gap in report["requirement_gaps"]} == {"req-outcome"}
    assert report["scope"]["requirements_outside"] == 1
    assert report["unassigned_requirements"] == []
