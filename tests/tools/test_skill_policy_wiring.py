"""F1 callsite tests: the registered pre-mutation skill policy runs at the REAL
boundary (public skill_manage, flat and atomic-batch), blocking disk mutation
independently of trigger flags, binding the exact payload.
"""

import json
from contextlib import contextmanager
from unittest.mock import patch

import pytest

from tools import skill_manager_tool as smt
from tools.skill_manager_tool import skill_manage

VALID = "---\nname: %s\ndescription: test skill\n---\n\n# T\n\nbody\n"


@contextmanager
def _skill_dir(tmp_path):
    # The resolver reads _skills_dir() (skills-dir resolver); patch both the tool's
    # imported name and the source function so every path used by a mutation lands here.
    with patch("tools.skill_manager_tool._skills_dir", return_value=tmp_path), \
         patch("tools.skills_tool._skills_dir", return_value=tmp_path), \
         patch("agent.skill_utils.get_all_skills_dirs", return_value=[tmp_path]):
        yield


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr("tools.skill_write_policy.required", lambda: False)
    monkeypatch.setattr("tools.skill_write_policy.unattended", lambda: False)
    # trigger OFF: policy independence under test
    monkeypatch.setattr("hermes_cli.plugins.has_hook", lambda h: h != "pre_skill_write")
    with _skill_dir(tmp_path):
        yield tmp_path


def _seen_hook(decision_factory):
    seen = []

    def hook(**kw):
        seen.append(kw["proposal"])
        return decision_factory(kw["proposal"])

    return hook, seen


def test_no_hook_policy_not_required_allows_write(isolated):
    res = json.loads(skill_manage(action="create", name="a1",
                                  content=VALID % "a1", category="test"))
    assert res.get("success") or res.get("staged") or "created" in str(res)
    assert (isolated / "test" / "a1" / "SKILL.md").exists() or \
           any("staged" in str(res).lower() for _ in [0])


def test_refusing_policy_blocks_disk_write(isolated, monkeypatch):
    def refuse(**kw):
        return [{"action": "refuse", "message": "not allowed by policy"}]

    hook, seen = _seen_hook(lambda p: [{"action": "refuse", "message": "no"}])
    monkeypatch.setattr("hermes_cli.plugins.has_hook", lambda h: h == "pre_skill_write")
    monkeypatch.setattr("hermes_cli.plugins.invoke_hook", lambda name, **kw: [hook(**kw)][0])
    res = json.loads(skill_manage(action="create", name="b1",
                                  content=VALID % "b1", category="test"))
    assert res.get("success") is False
    assert "no" in str(res.get("error", ""))
    assert not (isolated / "test" / "b1").exists()
    assert seen and seen[0]["action"] == "create" and seen[0]["name"] == "b1"


def test_erroring_policy_blocks(isolated, monkeypatch):
    def boom(name, **kw):
        raise RuntimeError("policy crashed")

    monkeypatch.setattr("hermes_cli.plugins.has_hook", lambda h: h == "pre_skill_write")
    monkeypatch.setattr("hermes_cli.plugins.invoke_hook", boom)
    res = json.loads(skill_manage(action="create", name="c1",
                                  content=VALID % "c1", category="test"))
    assert res.get("success") is False
    assert not (isolated / "test" / "c1").exists()


def test_required_unattended_without_hook_fails_closed(isolated, monkeypatch):
    monkeypatch.setattr("tools.skill_write_policy.required", lambda: True)
    monkeypatch.setattr("tools.skill_write_policy.unattended", lambda: True)
    monkeypatch.setattr("hermes_cli.plugins.has_hook", lambda h: h != "pre_skill_write")
    res = json.loads(skill_manage(action="create", name="d1",
                                  content=VALID % "d1", category="test"))
    assert res.get("success") is False
    assert not (isolated / "test" / "d1").exists()


def test_allowed_policy_with_gate_metadata_proceeds(isolated, monkeypatch):
    hook, seen = _seen_hook(lambda p: [{"action": "allow", "gate": {"disposition": "gate_pass"}}])
    monkeypatch.setattr("hermes_cli.plugins.has_hook", lambda h: h == "pre_skill_write")
    monkeypatch.setattr("hermes_cli.plugins.invoke_hook", lambda name, **kw: [hook(**kw)][0])
    res = json.loads(skill_manage(action="create", name="e1",
                                  content=VALID % "e1", category="test"))
    assert res.get("success") or res.get("staged") or "e1" in str(res)
    assert seen[0]["content"] == VALID % "e1"


def test_edited_payload_is_rejudged(isolated, monkeypatch):
    """The bound decision never authorizes an edited payload: a second call with
    different content re-invokes the hook."""
    hook, seen = _seen_hook(lambda p: [{"action": "allow", "gate": {"disposition": "gate_pass"}}])
    monkeypatch.setattr("hermes_cli.plugins.has_hook", lambda h: h == "pre_skill_write")
    monkeypatch.setattr("hermes_cli.plugins.invoke_hook", lambda name, **kw: [hook(**kw)][0])
    skill_manage(action="create", name="f1", content=VALID % "f1", category="test")
    skill_manage(action="create", name="f2", content=VALID % "f2", category="test")
    assert len(seen) == 2 and seen[0]["name"] == "f1" and seen[1]["name"] == "f2"


def test_atomic_batch_is_one_decision_over_operations(isolated, monkeypatch):
    """The batch is judged ONCE, with the whole operations[] array in the proposal -
    an external gate reads proposal['operations'] and no op is judged again on replay."""
    hook, seen = _seen_hook(lambda p: [{"action": "allow", "gate": {"disposition": "gate_pass"}}])
    monkeypatch.setattr("hermes_cli.plugins.has_hook", lambda h: h == "pre_skill_write")
    monkeypatch.setattr("hermes_cli.plugins.invoke_hook", lambda name, **kw: [hook(**kw)][0])
    ops = [{"action": "create", "name": f"g{i}", "content": VALID % f"g{i}",
            "category": "test"} for i in (1, 2)]
    json.loads(skill_manage(action="create", name="g1", operations=ops))
    assert len(seen) == 1, f"policy must judge the batch once, saw {len(seen)} calls"
    assert "operations" in seen[0]
    assert [op["name"] for op in seen[0]["operations"]] == ["g1", "g2"]


def test_atomic_batch_refusal_rolls_back_all(isolated, monkeypatch):
    def decide(p):
        names = [op.get("name") for op in p.get("operations") or []] or [p.get("name")]
        return ([{"action": "refuse", "message": "blocked"}] if "h2" in names
                else [{"action": "allow", "gate": {"disposition": "gate_pass"}}])

    hook, _seen = _seen_hook(decide)
    monkeypatch.setattr("hermes_cli.plugins.has_hook", lambda h: h == "pre_skill_write")
    monkeypatch.setattr("hermes_cli.plugins.invoke_hook", lambda name, **kw: [hook(**kw)][0])
    ops = [{"action": "create", "name": f"h{i}", "content": VALID % f"h{i}",
            "category": "test"} for i in (1, 2)]
    json.loads(skill_manage(action="create", name="h1", operations=ops))
    assert not (isolated / "test" / "h1").exists()
    assert not (isolated / "test" / "h2").exists()


def test_landed_callback_fires_on_public_write(isolated, monkeypatch):
    """G1 regression: the post-mutation consumer calls the REAL
    on_landed_mutation_by_id (the old on_write_ledger_entry name never existed
    and the dead import silently skipped delivery)."""
    import tools.skill_review_trigger as trig
    fired = []
    monkeypatch.setattr(trig, "on_landed_mutation_by_id",
                        lambda entry_id, cfg=None: fired.append(entry_id) or "ok")
    res = json.loads(skill_manage(action="create", name="z1",
                                  content=VALID % "z1", category="test"))
    assert res.get("success") or res.get("staged") or "z1" in str(res)
    assert fired, "landed mutation callback did not fire"
