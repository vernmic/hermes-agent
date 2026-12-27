"""pre_memory_recall turn selection: zero hooks = stock recall; a plan feeds
structured prefetch; selector failure fails closed (CORE-CONTRACT draft-1)."""

from unittest.mock import MagicMock

from agent import turn_selection


def _agent():
    agent = MagicMock()
    agent._persist_disabled = False
    agent.session_id = "s1"
    agent._memory_manager = None
    agent._current_turn_id = "t1"
    agent.platform = "cli"
    agent._parent_session_id = ""
    agent._user_turn_count = 1
    return agent


def test_no_hooks_returns_legacy_recall(monkeypatch):
    monkeypatch.setattr(turn_selection, "_plans", lambda **kw: [])
    agent = _agent()
    calls = []
    text, ephemeral = turn_selection.select_turn_context(
        agent, [], "hello", lambda: (calls.append(1), "LEGACY")[1])
    assert text == "LEGACY" and ephemeral == "" and calls == [1]


def test_plan_feed_replaces_legacy_with_selection(monkeypatch):
    plan = {"feed": {"query": "q"}, "apply": True,
            "select_results": lambda batches: "SELECTED"}
    monkeypatch.setattr(turn_selection, "_plans", lambda **kw: [plan])
    agent = _agent()
    manager = MagicMock()
    manager.prefetch_structured.return_value = [
        {"provider": "p", "candidates": [{"id": "a", "text": "A"}], "legacy_text": "",
         "feed": {}, "error": None}]
    agent._memory_manager = manager
    legacy_calls = []
    text, _ = turn_selection.select_turn_context(
        agent, [], "hello", lambda: (legacy_calls.append(1), "LEGACY")[1])
    assert text == "SELECTED" and legacy_calls == []
    feed = manager.prefetch_structured.call_args[0][0]
    assert feed == {"query": "q"}


def test_selector_failure_withholds_candidates_not_legacy(monkeypatch):
    def boom(batches):
        raise RuntimeError("bad selector")
    plan = {"feed": {"query": "q"}, "select_results": boom}
    monkeypatch.setattr(turn_selection, "_plans", lambda **kw: [plan])
    agent = _agent()
    manager = MagicMock()
    manager.prefetch_structured.return_value = [
        {"provider": "p", "candidates": [{"id": "a", "text": "A"}], "legacy_text": "",
         "feed": {}, "error": None}]
    agent._memory_manager = manager
    text, _ = turn_selection.select_turn_context(
        agent, [], "hello", lambda: "LEGACY")
    # additive mode (no apply): candidates withheld, legacy preserved
    assert "LEGACY" in text and "SELECTED" not in text


def test_invalid_plan_results_are_ignored(monkeypatch):
    monkeypatch.setattr(turn_selection, "_plans",
                        lambda **kw: ["not-a-dict", None, {"no-feed": 1}])
    agent = _agent()
    text, _ = turn_selection.select_turn_context(
        agent, [], "hello", lambda: "LEGACY")
    assert text == "LEGACY"
