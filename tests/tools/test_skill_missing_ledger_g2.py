"""G2: the deployed missing-ledger fallback preserves unattended recommendations
in the TEMP outbox when the ledger is unavailable; inert with the trigger off;
landed writes unaffected. No kanban/model calls (everything monkeypatched)."""

import json
from contextlib import contextmanager
from unittest.mock import patch

import pytest

from tools import skill_manager_tool as smt
from tools.skill_manager_tool import skill_manage

VALID = "---\nname: %s\ndescription: t\n---\n\n# T\nbody\n"


@contextmanager
def _skill_dir(tmp_path):
    # The resolver reads _skills_dir() (skills-dir resolver); patch both the tool's
    # imported name and the source function so every path used by a mutation lands here.
    with patch("tools.skill_manager_tool._skills_dir", return_value=tmp_path), \
         patch("tools.skills_tool._skills_dir", return_value=tmp_path), \
         patch("agent.skill_utils.get_all_skills_dirs", return_value=[tmp_path]):
        yield


@pytest.fixture
def armed(tmp_path, monkeypatch):
    """Trigger armed + unattended actor + no registered policy hook."""
    import tools.skill_review_trigger as trig
    import tools.skill_review_events as ev
    outbox = []
    monkeypatch.setattr("tools.skill_write_policy.required", lambda: False)
    monkeypatch.setattr("hermes_cli.plugins.has_hook", lambda h: h != "pre_skill_write")
    monkeypatch.setattr(trig, "trigger_enabled", lambda cfg: True)
    monkeypatch.setattr("tools.skill_provenance.is_unattended_review", lambda: True)
    monkeypatch.setattr("tools.skill_ledger.derive_actor", lambda: "curator")
    monkeypatch.setattr(trig, "on_landed_mutation",
                        lambda entry, cfg=None: outbox.append(entry) or "ok")
    with _skill_dir(tmp_path):
        yield tmp_path, outbox


def test_missing_ledger_preserves_recommendation_in_outbox(armed, monkeypatch):
    """record_mutation returns None -> on_missing_ledger routes the entry to the
    TEMP outbox (ledger_unavailable disposition), trigger armed."""
    from tools import skill_ledger
    monkeypatch.setattr(skill_ledger, "record_mutation", lambda *a, **k: None)
    (tmp_path, outbox) = armed
    res = json.loads(skill_manage(action="create", name="m1",
                                  content=VALID % "m1", category="test"))
    assert res.get("success") or "m1" in str(res)
    assert (tmp_path / "test" / "m1").exists() or res.get("success")
    assert outbox, "missing-ledger recommendation was dropped"
    entry = outbox[-1]
    assert entry["skill"] == "m1"
    assert entry["evidence"]["gate"]["disposition"] == "ledger_unavailable"


def test_missing_ledger_inert_when_trigger_disabled(armed, monkeypatch):
    from tools import skill_ledger
    import tools.skill_review_trigger as trig
    monkeypatch.setattr(trig, "trigger_enabled", lambda cfg: False)
    monkeypatch.setattr(skill_ledger, "record_mutation", lambda *a, **k: None)
    (_, outbox) = armed
    res = json.loads(skill_manage(action="create", name="m2",
                                  content=VALID % "m2", category="test"))
    assert res.get("success") or "m2" in str(res)
    assert not outbox, "disabled trigger must not capture"


def test_landed_write_uses_landed_path_not_missing(armed, monkeypatch):
    from tools import skill_ledger
    import tools.skill_review_trigger as trig
    landed = []
    monkeypatch.setattr(skill_ledger, "record_mutation",
                        lambda *a, **k: "entry-1")
    monkeypatch.setattr(trig, "on_landed_mutation_by_id",
                        lambda entry_id, cfg=None: landed.append(entry_id) or "ok")
    (_, outbox) = armed
    res = json.loads(skill_manage(action="create", name="m3",
                                  content=VALID % "m3", category="test"))
    assert res.get("success") or "m3" in str(res)
    assert landed == ["entry-1"]
    assert not outbox, "landed write must not take the missing-ledger path"
