"""Identity-file refresh: a SOUL.md / MEMORY.md / USER.md edit rebuilds once.

The check is a predicate on the existing prompt-refresh chain; on in this fork,
``agent.identity_prompt_refresh: false`` turns it off. The digest lives in
``model_config``, not in the prompt bytes.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from agent.conversation_loop import _restore_or_build_system_prompt
from agent.prompt_refresh import (
    identity_files_digest,
    identity_files_prompt_stale,
    pending_prompt_rebuild,
    persist_identity_digest,
    refresh_warm_prompt,
)


def test_identity_prompt_refresh_defaults_on():
    from hermes_cli.config_defaults import DEFAULT_CONFIG

    assert DEFAULT_CONFIG["agent"]["identity_prompt_refresh"] is True


def test_digest_changes_when_memory_changes(tmp_path):
    (tmp_path / "memories").mkdir()
    (tmp_path / "memories" / "MEMORY.md").write_text("old\n", encoding="utf-8")
    before = identity_files_digest(tmp_path)
    (tmp_path / "memories" / "MEMORY.md").write_text("new\n", encoding="utf-8")
    assert identity_files_digest(tmp_path) != before


def test_off_or_unresolved_home_is_not_stale(tmp_path, monkeypatch):
    monkeypatch.setattr("agent.prompt_refresh.identity_prompt_refresh_enabled", lambda: False)
    monkeypatch.setattr("agent.system_prompt._agent_home", lambda agent: tmp_path)
    agent = SimpleNamespace()
    assert identity_files_prompt_stale(agent, {}) is False

    monkeypatch.setattr("agent.prompt_refresh.identity_prompt_refresh_enabled", lambda: True)
    monkeypatch.setattr("agent.system_prompt._agent_home", lambda agent: None)
    assert identity_files_prompt_stale(agent, {}) is False


def test_unstamped_prompt_for_a_real_home_is_stale(tmp_path, monkeypatch):
    (tmp_path / "SOUL.md").write_text("identity\n", encoding="utf-8")
    monkeypatch.setattr("agent.prompt_refresh.identity_prompt_refresh_enabled", lambda: True)
    monkeypatch.setattr("agent.system_prompt._agent_home", lambda agent: tmp_path)
    agent = SimpleNamespace()
    assert identity_files_prompt_stale(agent, {"model_config": None}) is True


def test_real_home_without_identity_files_is_not_stale(tmp_path, monkeypatch):
    monkeypatch.setattr("agent.prompt_refresh.identity_prompt_refresh_enabled", lambda: True)
    monkeypatch.setattr("agent.system_prompt._agent_home", lambda agent: tmp_path)
    agent = SimpleNamespace()
    assert identity_files_prompt_stale(agent, {"model_config": None}) is False


def test_matching_digest_is_not_stale(tmp_path, monkeypatch):
    monkeypatch.setattr("agent.prompt_refresh.identity_prompt_refresh_enabled", lambda: True)
    monkeypatch.setattr("agent.system_prompt._agent_home", lambda agent: tmp_path)
    recorded = json.dumps({"identity_files_digest": identity_files_digest(tmp_path)})
    agent = SimpleNamespace()
    assert identity_files_prompt_stale(agent, {"model_config": recorded}) is False


def test_operator_request_wins_when_identity_is_also_stale(monkeypatch):
    from agent import prompt_refresh as pr

    monkeypatch.setattr(pr, "stored_prompt_refresh_epoch", lambda agent, row: 7)
    monkeypatch.setattr(pr, "identity_files_prompt_stale", lambda agent, row: True)
    monkeypatch.setattr(pr, "requested_epoch", lambda agent: 9)
    assert pending_prompt_rebuild(SimpleNamespace(), {}) == (7, "operator")


def test_persist_failure_leaves_the_prompt_stale(tmp_path, monkeypatch):
    from agent import prompt_refresh as pr

    (tmp_path / "SOUL.md").write_text("identity\n", encoding="utf-8")
    monkeypatch.setattr(pr, "identity_prompt_refresh_enabled", lambda: True)
    monkeypatch.setattr("agent.system_prompt._agent_home", lambda agent: tmp_path)
    monkeypatch.setattr(pr, "_patch_model_config", lambda agent, patch: False)
    agent = SimpleNamespace()
    persist_identity_digest(agent)
    assert getattr(agent, "_identity_files_digest", None) is None
    assert pr.identity_files_prompt_stale(agent, {"model_config": None}) is True


def _quiet_restore(monkeypatch):
    monkeypatch.setattr("agent.agent_init_session.agent_interface", lambda agent: None)
    monkeypatch.setattr("agent.conversation_loop._stored_prompt_matches_runtime", lambda *a, **k: True)
    monkeypatch.setattr("agent.conversation_loop._bot_chat_prompt_stale", lambda *a, **k: False)
    monkeypatch.setattr("agent.conversation_loop._restore_pinned_tools", lambda *a, **k: [])
    monkeypatch.setattr("agent.conversation_loop.stage_surface_switch_note", lambda *a, **k: None)
    monkeypatch.setattr("agent.prompt_builder.clear_skills_system_prompt_cache", lambda *a, **k: None)
    monkeypatch.setattr("agent.surface_switch.stage_surface_switch_note", lambda *a, **k: None)
    monkeypatch.setattr(
        "hermes_cli.observability.shared_metrics_efficiency.record_cache_break", lambda *a, **k: None)
    monkeypatch.setattr("agent.system_prompt.restore_plugin_prompt_sections", lambda *a, **k: None)
    monkeypatch.setattr("agent.system_prompt.reconstruct_static_prefix", lambda *a, **k: None)


def _restore_agent(tmp_path):
    state = {"system_prompt": "OLD PROMPT", "model_config": None, "tool_names": None}

    def get_session(_sid):
        return dict(state)

    def update_system_prompt(_sid, prompt):
        state["system_prompt"] = prompt

    def patch_session_model_config(_sid, patch):
        cfg = json.loads(state["model_config"]) if state["model_config"] else {}
        cfg.update(patch)
        state["model_config"] = json.dumps(cfg)

    db = MagicMock()
    db.get_session.side_effect = get_session
    db.update_system_prompt.side_effect = update_system_prompt
    db.patch_session_model_config.side_effect = patch_session_model_config
    db.prompt_refresh_epoch.return_value = 0

    agent = MagicMock()
    agent._cached_system_prompt = None
    agent.session_id = "s1"
    agent.model = "m"
    agent.provider = "p"
    agent.platform = "cli"
    agent._session_db = db
    agent._use_prompt_caching = False
    agent._memory_store = MagicMock()
    agent._build_system_prompt = MagicMock(return_value="REBUILT")
    agent.enabled_toolsets = agent.disabled_toolsets = None

    def invalidate():
        agent._memory_store.load_from_disk()
        agent._cached_system_prompt = None

    agent._invalidate_system_prompt = invalidate
    return agent


def test_restore_keeps_the_stored_prompt_when_identity_refresh_is_off(tmp_path, monkeypatch):
    monkeypatch.setattr("agent.prompt_refresh.identity_prompt_refresh_enabled", lambda: False)
    monkeypatch.setattr("agent.system_prompt._agent_home", lambda agent: tmp_path)
    _quiet_restore(monkeypatch)
    agent = _restore_agent(tmp_path)

    _restore_or_build_system_prompt(agent, None, [{"role": "user", "content": "hi"}])

    assert agent._cached_system_prompt == "OLD PROMPT"
    agent._build_system_prompt.assert_not_called()
    agent._memory_store.load_from_disk.assert_not_called()


def test_restore_rebuilds_once_when_memory_changes(tmp_path, monkeypatch):
    memories = tmp_path / "memories"
    memories.mkdir()
    (memories / "MEMORY.md").write_text("version-one\n", encoding="utf-8")
    monkeypatch.setattr("agent.prompt_refresh.identity_prompt_refresh_enabled", lambda: True)
    monkeypatch.setattr("agent.system_prompt._agent_home", lambda agent: tmp_path)
    _quiet_restore(monkeypatch)
    agent = _restore_agent(tmp_path)
    history = [{"role": "user", "content": "hi"}]

    _restore_or_build_system_prompt(agent, None, history)

    agent._memory_store.load_from_disk.assert_called_once()
    agent._build_system_prompt.assert_called_once()
    assert agent._cached_system_prompt == "REBUILT"
    persisted = json.loads(agent._session_db.get_session("s1")["model_config"])
    assert persisted["identity_files_digest"]
    # The next turn restores the rebuilt bytes: one memory write, one rebuild.
    _restore_or_build_system_prompt(agent, None, history)
    agent._build_system_prompt.assert_called_once()

    _restore_or_build_system_prompt(agent, None, history)
    agent._build_system_prompt.assert_called_once()

    (memories / "MEMORY.md").write_text("version-two\n", encoding="utf-8")
    _restore_or_build_system_prompt(agent, None, history)
    assert agent._build_system_prompt.call_count == 2
    assert agent._memory_store.load_from_disk.call_count == 2


def test_warm_agent_rebuilds_once_when_identity_file_changes(tmp_path, monkeypatch):
    (tmp_path / "memories").mkdir()
    memory = tmp_path / "memories" / "MEMORY.md"
    memory.write_text("v1\n", encoding="utf-8")
    monkeypatch.setattr("agent.prompt_refresh.identity_prompt_refresh_enabled", lambda: True)
    monkeypatch.setattr("agent.system_prompt._agent_home", lambda agent: tmp_path)
    monkeypatch.setattr("agent.prompt_refresh.requested_epoch", lambda agent: 0)
    reasons = []

    def rebuild(agent, system_message, conversation_history, epoch, *, reason="operator"):
        reasons.append(reason)
        agent._cached_system_prompt = "NEW"
        agent._identity_files_digest = identity_files_digest(tmp_path)

    monkeypatch.setattr("agent.prompt_refresh.rebuild_for_refresh", rebuild)
    agent = SimpleNamespace(
        _cached_system_prompt="STORED",
        _prompt_refresh_epoch=0,
        _identity_files_digest=identity_files_digest(tmp_path),
        session_id="s1",
    )
    history = [{"role": "user", "content": "hi"}]
    memory.write_text("v2\n", encoding="utf-8")

    refresh_warm_prompt(agent, None, history)
    refresh_warm_prompt(agent, None, history)

    assert reasons == ["identity"]


def test_restore_rebuilds_once_when_all_identity_files_are_deleted(tmp_path, monkeypatch):
    soul = tmp_path / "SOUL.md"
    soul.write_text("identity v1\n", encoding="utf-8")
    monkeypatch.setattr("agent.prompt_refresh.identity_prompt_refresh_enabled", lambda: True)
    monkeypatch.setattr("agent.system_prompt._agent_home", lambda agent: tmp_path)
    _quiet_restore(monkeypatch)
    agent = _restore_agent(tmp_path)
    history = [{"role": "user", "content": "hi"}]

    _restore_or_build_system_prompt(agent, None, history)
    assert agent._build_system_prompt.call_count == 1
    _restore_or_build_system_prompt(agent, None, history)
    assert agent._build_system_prompt.call_count == 1

    soul.unlink()
    _restore_or_build_system_prompt(agent, None, history)
    assert agent._build_system_prompt.call_count == 2
    persisted = json.loads(agent._session_db.get_session("s1")["model_config"])
    assert persisted["identity_prompt_digest"] == ""
    assert persisted["identity_files_digest"] == ""
    _restore_or_build_system_prompt(agent, None, history)
    assert agent._build_system_prompt.call_count == 2


def test_warm_agent_rebuilds_once_when_identity_files_are_deleted(tmp_path, monkeypatch):
    soul = tmp_path / "SOUL.md"
    soul.write_text("identity v1\n", encoding="utf-8")
    monkeypatch.setattr("agent.prompt_refresh.identity_prompt_refresh_enabled", lambda: True)
    monkeypatch.setattr("agent.system_prompt._agent_home", lambda agent: tmp_path)
    monkeypatch.setattr("agent.prompt_refresh.requested_epoch", lambda agent: 0)
    reasons = []

    def rebuild(agent, system_message, conversation_history, epoch, *, reason="operator"):
        reasons.append(reason)
        agent._cached_system_prompt = "NEW"
        agent._identity_files_digest = identity_files_digest(tmp_path)

    monkeypatch.setattr("agent.prompt_refresh.rebuild_for_refresh", rebuild)
    agent = SimpleNamespace(
        _cached_system_prompt="STORED",
        _prompt_refresh_epoch=0,
        _identity_files_digest=identity_files_digest(tmp_path),
        session_id="s1",
    )
    history = [{"role": "user", "content": "hi"}]
    soul.unlink()

    refresh_warm_prompt(agent, None, history)
    refresh_warm_prompt(agent, None, history)

    assert reasons == ["identity"]


def test_unreadable_home_is_not_taken_for_deleted_files(tmp_path, monkeypatch):
    (tmp_path / "SOUL.md").write_text("identity v1\n", encoding="utf-8")
    monkeypatch.setattr("agent.prompt_refresh.identity_prompt_refresh_enabled", lambda: True)
    home = [tmp_path]
    monkeypatch.setattr("agent.system_prompt._agent_home", lambda agent: home[0])
    _quiet_restore(monkeypatch)
    agent = _restore_agent(tmp_path)
    history = [{"role": "user", "content": "hi"}]
    _restore_or_build_system_prompt(agent, None, history)
    recorded = json.loads(agent._session_db.get_session("s1")["model_config"])["identity_files_digest"]
    assert recorded

    home[0] = tmp_path / "gone"
    _restore_or_build_system_prompt(agent, None, history)
    assert agent._build_system_prompt.call_count == 1
    monkeypatch.setattr("agent.prompt_refresh.requested_epoch", lambda agent: 0)
    monkeypatch.setattr("agent.prompt_refresh.rebuild_for_refresh",
                        lambda *a, **k: pytest.fail("rebuilt without a readable home"))
    refresh_warm_prompt(agent, None, history)
    persisted = json.loads(agent._session_db.get_session("s1")["model_config"])
    assert persisted["identity_files_digest"] == recorded


@pytest.mark.parametrize("at_capture, at_build", [("v1", None), (None, "v1"), ("v1", "v2")])
def test_a_change_during_the_build_stays_pending(tmp_path, monkeypatch, at_capture, at_build):
    soul = tmp_path / "SOUL.md"

    def put(text):
        soul.unlink(missing_ok=True) if text is None else soul.write_text(text, encoding="utf-8")

    monkeypatch.setattr("agent.prompt_refresh.identity_prompt_refresh_enabled", lambda: True)
    monkeypatch.setattr("agent.prompt_refresh.requested_epoch", lambda agent: 0)
    monkeypatch.setattr("agent.system_prompt._agent_home", lambda agent: tmp_path)
    _quiet_restore(monkeypatch)
    agent = _restore_agent(tmp_path)
    history = [{"role": "user", "content": "hi"}]
    put(at_capture)
    agent._session_db.patch_session_model_config("s1", {"identity_files_digest": "an earlier state"})
    build = agent._build_system_prompt
    build.side_effect = lambda *a, **k: (put(at_build), "PROMPT")[1]

    _restore_or_build_system_prompt(agent, None, history)
    assert build.call_count == 1
    warm = []
    with monkeypatch.context() as m:
        m.setattr("agent.prompt_refresh.rebuild_for_refresh", lambda *a, **k: warm.append(k["reason"]))
        refresh_warm_prompt(agent, None, history)
    assert warm == ["identity"]
    _restore_or_build_system_prompt(agent, None, history)
    assert build.call_count == 2, "the restored session adopts the later state once"
    _restore_or_build_system_prompt(agent, None, history)
    assert build.call_count == 2


def test_a_file_that_cannot_be_read_keeps_the_prompt(tmp_path, monkeypatch):
    from pathlib import Path

    soul = tmp_path / "SOUL.md"
    soul.write_text("identity v1\n", encoding="utf-8")
    monkeypatch.setattr("agent.prompt_refresh.identity_prompt_refresh_enabled", lambda: True)
    monkeypatch.setattr("agent.prompt_refresh.requested_epoch", lambda agent: 0)
    monkeypatch.setattr("agent.system_prompt._agent_home", lambda agent: tmp_path)
    _quiet_restore(monkeypatch)
    agent = _restore_agent(tmp_path)
    history = [{"role": "user", "content": "hi"}]
    _restore_or_build_system_prompt(agent, None, history)
    stamped = agent._session_db.get_session("s1")["model_config"]

    real = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes",
                        lambda self: (_ for _ in ()).throw(PermissionError(13, "denied")) if self == soul else real(self))
    assert identity_files_digest(tmp_path) is None
    monkeypatch.setattr("agent.prompt_refresh.rebuild_for_refresh", lambda *a, **k: pytest.fail("rebuilt from unreadable files"))
    refresh_warm_prompt(agent, None, history)
    _restore_or_build_system_prompt(agent, None, history)
    assert agent._build_system_prompt.call_count == 1
    assert agent._session_db.get_session("s1")["model_config"] == stamped
