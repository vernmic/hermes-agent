"""Host turn scope for structured recall (CORE-CONTRACT draft-1).

``prefetch_all`` has always refused a fork's recall and a caller that is not the
profile its providers were initialized for. The structured path (and the
``pre_memory_recall`` selector that dispatches it) must honour the same contract
BEFORE any provider or selector activity, and its feed is provider egress, so it
is scrubbed exactly as the legacy query is.

Real ``MemoryManager``, real ``memory_caller_scope``, real ``turn_selection`` and
real ``build_turn_context`` against a synthetic provider: no guard mocks, no
model, bank or service call.
"""

import importlib.util as _ilu
import json
from pathlib import Path

import pytest

from agent.memory_manager import MemoryManager
from agent.memory_provider import MemoryProvider
from agent.redact import clear_vault_redaction_values, register_vault_redaction_value
from hermes_constants import reset_hermes_home_override, set_hermes_home_override

SECRET = "synthetic-vault-passphrase-9c1f"
MARKER = "redacted-vault-secret"


class _Scope:
    """Run under one profile home, the way a turn of that profile does."""

    def __init__(self, home):
        self.home = home

    def __enter__(self):
        self.token = set_hermes_home_override(str(self.home))

    def __exit__(self, *exc):
        reset_hermes_home_override(self.token)


class _Recording(MemoryProvider):
    """Synthetic structured provider; records every call and every feed it is handed."""

    _provider_name = "recall-guard-synthetic"
    structured_recall_api_version = 1

    @property
    def name(self):
        return self._provider_name

    def __init__(self):
        self.calls = []
        self.feeds = []
        self.session_ids = []

    def is_available(self):
        return True

    def initialize(self, session_id, **kwargs):
        return None

    def get_tool_schemas(self):
        return []

    def prefetch(self, query, *, session_id=""):
        self.calls.append("legacy")
        self.feeds.append({"query": query})
        return "synthetic legacy recall"

    def prefetch_candidates(self, feed, *, session_id=""):
        self.calls.append("structured")
        self.feeds.append(dict(feed))
        self.session_ids.append(session_id)
        return {
            "candidates": [{
                "id": "synthetic",
                "text": "synthetic recall",
                "tags": ["task"],
                "date": "2026-11-29",
            }],
            "feed_hash": feed.get("feed_hash"),
            "query_provenance": [{"query": feed.get("query")}],
            "query_errors": [],
            "error": None,
        }


class _LegacyOnly(_Recording):
    """No structured declaration: the bounded path falls back to ``prefetch``."""

    structured_recall_api_version = 0


@pytest.fixture
def homes(tmp_path):
    alpha, beta = tmp_path / "profiles" / "alpha", tmp_path / "profiles" / "beta"
    for home in (alpha, beta):
        home.mkdir(parents=True)
    return alpha, beta


def _manager(home, provider, *, agent_context="primary"):
    manager = MemoryManager(external_prefetch_timeout=2)
    with _Scope(home):
        manager.add_provider(provider)
        manager.initialize_all(session_id="synthetic-session", hermes_home=str(home),
                               agent_context=agent_context)
    return manager


# -- Direct structured dispatch -------------------------------------------------------


def test_structured_recall_refuses_a_caller_from_another_profile(homes):
    alpha_home, beta_home = homes
    provider = _Recording()
    manager = _manager(alpha_home, provider)
    with _Scope(beta_home):  # a beta turn reaching alpha's manager
        assert manager.prefetch_all("synthetic query") == ""  # the legacy guard, as before
        assert manager.prefetch_structured({"query": "synthetic query"}, session_id="s") == []
    assert provider.calls == []


def test_structured_recall_refuses_a_suppressed_fork(homes):
    alpha_home, _ = homes
    provider = _Recording()
    manager = _manager(alpha_home, provider, agent_context="subagent")
    with _Scope(alpha_home):  # same profile, but a fork must not recall
        assert manager.prefetch_all("synthetic query") == ""
        assert manager.prefetch_structured({"query": "synthetic query"}, session_id="s") == []
    assert provider.calls == []


def test_structured_recall_serves_the_owning_profile(homes):
    """The control: unchanged normal same-home primary recall still works."""
    alpha_home, _ = homes
    provider = _Recording()
    manager = _manager(alpha_home, provider)
    with _Scope(alpha_home):
        batches = manager.prefetch_structured({"query": "synthetic query", "feed_hash": "h-1"},
                                             session_id="s")
    assert [b["candidates"][0]["id"] for b in batches] == ["synthetic"]
    assert batches[0]["feed_hash"] == "h-1" and batches[0]["error"] is None
    assert provider.calls == ["structured"]


def test_legacy_fallback_batch_refuses_another_profile(homes):
    alpha_home, beta_home = homes
    provider = _LegacyOnly()
    manager = _manager(alpha_home, provider)
    with _Scope(beta_home):
        assert manager.prefetch_structured({"query": "synthetic query"}, session_id="s") == []
    assert provider.calls == []


def test_prefetch_batch_leaf_refuses_a_suppressed_turn(homes):
    """A direct caller of the leaf must not reach a provider either."""
    from agent.memory_structured import prefetch_batch
    alpha_home, _ = homes
    provider = _Recording()
    manager = _manager(alpha_home, provider, agent_context="subagent")
    batch = prefetch_batch(manager, provider, {"query": "synthetic query"}, "s")
    assert batch["error"] == "recall_suppressed" and batch["candidates"] == []
    assert provider.calls == []


# -- Provider egress redaction --------------------------------------------------------


def test_structured_feed_scrubs_a_registered_secret(homes):
    alpha_home, _ = homes
    provider = _Recording()
    manager = _manager(alpha_home, provider)
    with _Scope(alpha_home):
        register_vault_redaction_value(SECRET)
        try:
            feed = {"query": f"what did we decide about {SECRET}", "feed_hash": "h-secret",
                    "recent_turns": [{"role": "user", "content": f"the value {SECRET}"}]}
            batches = manager.prefetch_structured(feed, session_id="s")
        finally:
            clear_vault_redaction_values()
    assert provider.calls == ["structured"]
    handed = json.dumps(provider.feeds[0])
    assert SECRET not in handed and MARKER in handed, handed
    assert provider.feeds[0]["feed_hash"] == "h-secret"  # shape/provenance preserved
    assert batches[0]["feed_hash"] == "h-secret"


def test_legacy_fallback_query_scrubs_a_registered_secret(homes):
    alpha_home, _ = homes
    provider = _LegacyOnly()
    manager = _manager(alpha_home, provider)
    with _Scope(alpha_home):
        register_vault_redaction_value(SECRET)
        try:
            manager.prefetch_structured({"query": f"what did we decide about {SECRET}"}, session_id="s")
        finally:
            clear_vault_redaction_values()
    assert provider.calls == ["legacy"]
    query = provider.feeds[0]["query"]
    assert SECRET not in query and MARKER in query, query


# -- Real turn-selection entry --------------------------------------------------------


def _plan(select, apply=True):
    return {"feed": {"query": "synthetic query"}, "apply": apply,
            "select_results": select, "context": "SYNTHETIC-CONTEXT"}


def _agent(manager):
    from types import SimpleNamespace
    return SimpleNamespace(session_id="synthetic-session", _memory_manager=manager,
                           _current_turn_id="t-1", platform="cli", _parent_session_id="",
                           _user_turn_count=1, _persist_disabled=False, model="synthetic/model")


def _drive_selection(manager, monkeypatch, selector):
    from agent import turn_selection
    monkeypatch.setattr(turn_selection, "_plans", lambda **kw: [_plan(selector)])
    return turn_selection.select_turn_context(
        _agent(manager), [{"role": "user", "content": "earlier ask"}], "synthetic query",
        lambda: "SYNTHETIC-LEGACY")


def test_turn_selection_skips_selector_and_provider_for_a_fork(homes, monkeypatch):
    alpha_home, _ = homes
    provider = _Recording()
    manager = _manager(alpha_home, provider, agent_context="subagent")
    selected = []
    with _Scope(alpha_home):
        text, context = _drive_selection(manager, monkeypatch, lambda batches: selected.append(batches) or "SELECTED")
    assert selected == [] and provider.calls == []
    # The baseline path is taken instead; its own prefetch_all guard refuses it for real.
    assert text == "SYNTHETIC-LEGACY" and context == ""


def test_turn_selection_skips_selector_and_provider_for_another_profile(homes, monkeypatch):
    alpha_home, beta_home = homes
    provider = _Recording()
    manager = _manager(alpha_home, provider)
    selected = []
    with _Scope(beta_home):
        text, context = _drive_selection(manager, monkeypatch, lambda batches: selected.append(batches) or "SELECTED")
    assert selected == [] and provider.calls == []
    assert text == "SYNTHETIC-LEGACY" and context == ""


def test_turn_selection_serves_the_owning_profile(homes, monkeypatch):
    """The control: the selector and structured recall still run for an owning turn."""
    alpha_home, _ = homes
    provider = _Recording()
    manager = _manager(alpha_home, provider)
    seen = []
    with _Scope(alpha_home):
        text, context = _drive_selection(
            manager, monkeypatch, lambda batches: seen.append(batches) or "SELECTED")
    assert text == "SELECTED" and context == "SYNTHETIC-CONTEXT"
    assert [b["candidates"][0]["id"] for b in seen[0]] == ["synthetic"]
    assert provider.calls == ["structured"]


def _build_seam():
    spec = _ilu.spec_from_file_location(
        "_sidecar_seam_c1", Path(__file__).resolve().parent / "test_api_content_sidecar.py")
    module = _ilu.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module._FakeAgent, module._build


def test_build_turn_context_injects_selection_for_the_owning_profile(homes, monkeypatch):
    from unittest.mock import patch
    monkeypatch.setattr("agent.turn_context._structured_recall_enabled", lambda: True)
    alpha_home, _ = homes
    provider = _Recording()
    manager = _manager(alpha_home, provider)
    fake_agent, build = _build_seam()
    agent = fake_agent()
    agent._user_turn_count = 1
    agent._memory_manager = manager
    plan = _plan(lambda batches: "SELECTED-RECALL")
    with _Scope(alpha_home), patch("hermes_cli.plugins.invoke_hook",
                                   side_effect=lambda hook, **kw: [plan] if hook == "pre_memory_recall" else []):
        ctx = build(agent, user_message="synthetic ask")
    body = str(ctx.messages[ctx.current_turn_user_idx].get("api_content") or "")
    assert "SELECTED-RECALL" in body
    assert "structured" in provider.calls


def test_build_turn_context_injects_nothing_for_a_fork(homes, monkeypatch):
    from unittest.mock import patch
    monkeypatch.setattr("agent.turn_context._structured_recall_enabled", lambda: True)
    alpha_home, _ = homes
    provider = _Recording()
    manager = _manager(alpha_home, provider, agent_context="subagent")
    fake_agent, build = _build_seam()
    agent = fake_agent()
    agent._user_turn_count = 1
    agent._memory_manager = manager
    plan = _plan(lambda batches: "SELECTED-RECALL")
    with _Scope(alpha_home), patch("hermes_cli.plugins.invoke_hook",
                                   side_effect=lambda hook, **kw: [plan] if hook == "pre_memory_recall" else []):
        ctx = build(agent, user_message="synthetic ask")
    body = str(ctx.messages[ctx.current_turn_user_idx].get("api_content") or "")
    assert "SELECTED-RECALL" not in body
    assert provider.calls == []


def test_default_config_does_not_call_pre_memory_recall(homes):
    """memory.structured_recall defaults false: the hook is not fired."""
    from unittest.mock import patch

    from hermes_cli.config_defaults import DEFAULT_CONFIG

    alpha_home, _ = homes
    provider = _Recording()
    manager = _manager(alpha_home, provider)
    fake_agent, build = _build_seam()
    agent = fake_agent()
    agent._user_turn_count = 1
    agent._memory_manager = manager
    seen = []

    def invoke(hook, **kwargs):
        seen.append(hook)
        if hook != "pre_memory_recall":
            return []
        return [{"feed": {"query": "synthetic ask"}, "apply": True,
                 "select_results": lambda batches: "SHOULD-NOT-RUN",
                 "context": "SHOULD-NOT-RUN"}]

    assert DEFAULT_CONFIG["memory"]["structured_recall"] is False
    with _Scope(alpha_home), patch("hermes_cli.plugins.invoke_hook", side_effect=invoke):
        ctx = build(agent, user_message="synthetic ask")
    assert "pre_memory_recall" not in seen
    body = str(ctx.messages[ctx.current_turn_user_idx].get("api_content") or "")
    assert "SHOULD-NOT-RUN" not in body
    assert provider.calls == ["legacy"]


_SKILL_TURN = (
    '[IMPORTANT: The user has invoked the "skill-creator" skill, indicating they want '
    "you to follow its instructions. The full skill content is loaded below.]\n\n"
    "# Skill Creator\n\n"
    "Large skill body that must not be searched or embedded.\n\n"
    "The user has provided the following instruction alongside the skill invocation: "
    "make a skill for release triage"
)


def test_structured_feed_strips_skill_scaffolding_before_the_provider(homes):
    alpha_home, _ = homes
    provider = _Recording()
    manager = _manager(alpha_home, provider)
    with _Scope(alpha_home):
        manager.prefetch_structured({"query": _SKILL_TURN, "feed_hash": "h-skill"}, session_id="s")
    assert provider.calls == ["structured"]
    handed = provider.feeds[0]["query"]
    assert handed == "make a skill for release triage"
    assert "Large skill body" not in handed


def test_host_pre_memory_recall_matches_prepare_contract(homes, monkeypatch):
    """Stub stands in for jev_gate.prepare. The host calls pre_memory_recall with
    that signature and reads apply, feed, select_results, context, the deadlines,
    and prefetch_candidates batches. apply false keeps the legacy prefetch.
    pre_skill_write / judge_write is a separate commit and is not fired here.
    """
    import time
    from unittest.mock import patch

    monkeypatch.setattr("agent.turn_context._structured_recall_enabled", lambda: True)
    alpha_home, _ = homes
    provider = _Recording()
    manager = _manager(alpha_home, provider)
    fake_agent, build = _build_seam()
    seen = {}

    def prepare(*, session_id, conversation_history, user_message, turn_id="",
                platform="", parent_session_id="", turn_number=0, **kwargs):
        seen["kwargs"] = {
            "session_id": session_id,
            "conversation_history": conversation_history,
            "user_message": user_message,
            "turn_id": turn_id,
            "platform": platform,
            "parent_session_id": parent_session_id,
            "turn_number": turn_number,
        }

        def select_results(batches):
            seen["batches"] = batches
            return "STUB-SELECTED"

        return {
            "apply": True,
            "feed": {
                "version": "struct_feed_v1",
                "query": user_message,
                "feed_hash": "feed-1",
            },
            "context": "STUB-CONTEXT",
            "recall_timeout_seconds": 2,
            "recall_deadline": time.monotonic() + 30,
            "select_results": select_results,
        }

    def invoke(hook, **kwargs):
        if hook != "pre_memory_recall":
            return []
        plan = prepare(**kwargs)
        return [plan] if isinstance(plan, dict) else []

    agent = fake_agent()
    agent._user_turn_count = 3
    agent._current_turn_id = "turn-9"
    agent._parent_session_id = ""
    agent._memory_manager = manager
    with _Scope(alpha_home), patch("hermes_cli.plugins.invoke_hook", side_effect=invoke):
        ctx = build(agent, user_message="synthetic ask")
    body = str(ctx.messages[ctx.current_turn_user_idx].get("api_content") or "")
    assert seen["kwargs"]["session_id"] == agent.session_id
    assert seen["kwargs"]["user_message"] == "synthetic ask"
    assert seen["kwargs"]["turn_id"] == ctx.turn_id and ctx.turn_id
    assert seen["kwargs"]["platform"] == "cli"
    assert seen["kwargs"]["parent_session_id"] == ""
    assert seen["kwargs"]["turn_number"] == agent._user_turn_count == 4
    assert isinstance(seen["kwargs"]["conversation_history"], list)
    batch = seen["batches"][0]
    for key in ("provider", "error", "feed_hash", "query_provenance", "query_errors", "candidates"):
        assert key in batch
    row = batch["candidates"][0]
    assert row["id"] == "synthetic" and row["text"] == "synthetic recall"
    assert row["tags"] == ["task"] and row["date"] == "2026-11-29"
    assert batch["query_errors"] == []
    assert batch["query_provenance"][0]["query"]
    assert "STUB-SELECTED" in body and "STUB-CONTEXT" in body
    assert provider.calls == ["structured"]
    assert provider.session_ids == [agent.session_id]
    assert provider.feeds[0]["feed_hash"] == "feed-1"

    # apply false: the selector runs, the legacy prefetch is what gets injected.
    provider.calls.clear()
    provider.feeds.clear()

    def prepare_off(**kwargs):
        def select_results(batches):
            return "SHOULD-NOT-INJECT"
        return {
            "apply": False,
            "feed": {"query": "synthetic ask", "feed_hash": "feed-off"},
            "context": "SHOULD-NOT-INJECT",
            "recall_timeout_seconds": 2,
            "recall_deadline": time.monotonic() + 30,
            "select_results": select_results,
        }

    def invoke_off(hook, **kwargs):
        if hook != "pre_memory_recall":
            return []
        return [prepare_off(**kwargs)]

    agent2 = fake_agent()
    agent2._user_turn_count = 1
    agent2._memory_manager = manager
    with _Scope(alpha_home), patch("hermes_cli.plugins.invoke_hook", side_effect=invoke_off):
        ctx = build(agent2, user_message="synthetic ask")
    body = str(ctx.messages[ctx.current_turn_user_idx].get("api_content") or "")
    assert "synthetic legacy recall" in body
    assert "SHOULD-NOT-INJECT" not in body

    # Version other than 1 is the string prefetch, not prefetch_candidates.
    legacy = _LegacyOnly()
    legacy_manager = _manager(alpha_home, legacy)
    with _Scope(alpha_home):
        legacy_manager.prefetch_structured({"query": "synthetic ask"}, session_id="s")
    assert legacy.calls == ["legacy"]

def test_stub_plugin_register_and_prepare_satisfy_the_consumer_contract(homes, monkeypatch):
    """jev_gate shape: register() binds pre_memory_recall -> prepare and the real
    dispatch invokes it with the contract payload. The direct test above patches
    the hook table; this one goes through PluginContext.register_hook."""
    from hermes_cli import plugins as plugins_mod
    from hermes_cli.plugins import PluginContext, PluginManager, PluginManifest
    from agent import turn_selection

    mgr = PluginManager()
    mgr._discovered = True  # no discovery from the test process
    monkeypatch.setattr(plugins_mod, "_plugin_manager", mgr)
    monkeypatch.setattr(plugins_mod, "_plugin_managers_by_home", {})
    ctx = PluginContext(PluginManifest(name="jev-gate-stub", source="user"), mgr)
    seen = {}

    class StubJevGate:
        def register(self, plugin_ctx):
            plugin_ctx.register_hook("pre_memory_recall", self.prepare)

        def prepare(self, *, session_id, conversation_history, user_message,
                    turn_id="", platform="", parent_session_id="", turn_number=0, **kwargs):
            seen["call"] = {
                "session_id": session_id, "user_message": user_message,
                "turn_id": turn_id, "platform": platform,
                "parent_session_id": parent_session_id, "turn_number": turn_number,
                "history": list(conversation_history), "extra": kwargs,
            }

            def select_results(batches):
                seen["batches"] = batches
                return "REGISTERED-SELECTED"

            return {
                "apply": True,
                "feed": {"version": "struct_feed_v1", "query": user_message,
                         "feed_hash": "feed-reg"},
                "context": "REGISTERED-CONTEXT",
                "select_results": select_results,
            }

    StubJevGate().register(ctx)
    alpha_home, _ = homes
    provider = _Recording()
    manager = _manager(alpha_home, provider)
    with _Scope(alpha_home):
        text, context = turn_selection.select_turn_context(
            _agent(manager), [{"role": "user", "content": "earlier ask"}], "synthetic query",
            lambda: "LEGACY",
        )
    assert text == "REGISTERED-SELECTED" and context == "REGISTERED-CONTEXT"
    assert provider.calls == ["structured"]
    assert seen["call"]["session_id"] == "synthetic-session"
    assert seen["call"]["user_message"] == "synthetic query"
    assert seen["call"]["turn_number"] == 1
    assert seen["call"]["history"] == [{"role": "user", "content": "earlier ask"}]
    assert set(seen["call"]["extra"]) <= {"telemetry_schema_version"}
    assert seen["batches"][0]["candidates"][0]["id"] == "synthetic"
    assert seen["batches"][0]["query_provenance"][0]["query"]
