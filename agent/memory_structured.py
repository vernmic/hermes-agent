"""Bounded structured recall with an explicit legacy-provider fallback.

A provider declares the structured surface with structured_recall_api_version
= 1. Bounded execution reuses the memory manager's existing prefetch gate (one
in-flight worker per provider, stuck providers skip later turns). Providers
without the declaration keep the legacy text path unchanged.
"""
import time


def _validate_structured(value):
    """Shape-check a structured response; returns (candidates, error)."""
    if not isinstance(value, dict) or not isinstance(value.get("candidates"), list):
        return [], "invalid_structured_response"
    for row in value["candidates"]:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("id"), str)
            or not isinstance(row.get("text"), str)
        ):
            return [], "invalid_candidate"
    return value["candidates"], None


def prefetch_batch(manager, provider, feed, session_id, *, deadline=None, timeout=None):
    """One provider's bounded structured (or legacy) prefetch for a turn feed.

    Returns provider, candidates or legacy_text, feed and error. Every failure
    mode is a value, never an exception: the turn always continues.
    """
    from agent.memory_provider import spawn_context_thread

    result = {
        "provider": provider.name,
        "candidates": [],
        "legacy_text": "",
        "feed": feed,
        "error": None,
    }
    # Leaf backstop for the turn scope MemoryManager.prefetch_structured enforces
    # at dispatch: a direct caller must not reach a provider on a fork or from a
    # profile the manager was not initialized for.
    allowed = getattr(manager, "turn_recall_allowed", None)
    if callable(allowed) and not allowed():
        result["error"] = "recall_suppressed"
        return result
    timeout = manager._external_prefetch_timeout if timeout is None else timeout
    if deadline is not None:
        timeout = min(timeout, max(0.0, deadline - time.monotonic()))
    if timeout <= 0:
        result["error"] = "recall_deadline_exhausted"
        return result
    structured = getattr(provider, "structured_recall_api_version", 0) == 1
    box = {}

    def run():
        try:
            if structured:
                box["value"] = provider.prefetch_candidates(
                    dict(feed), session_id=session_id,
                )
            else:
                box["value"] = provider.prefetch(
                    feed.get("query", ""), session_id=session_id,
                )
        except Exception as exc:  # health: allow BLE001 -- contained: outcomes below are values
            box["error"] = type(exc).__name__
        finally:
            # The gate re-arms when the worker ends, including after this turn
            # already timed out and moved on.
            manager._PREFETCH_GATE.leave(key, thread, ok="error" not in box)

    thread = spawn_context_thread(run, name=f"{provider.name}-structured-recall")
    key = manager._registry_key(provider)
    skipped = manager._PREFETCH_GATE.enter(key, thread, timeout)
    if skipped:
        result["error"] = "previous_recall_still_running"
        return result
    try:
        thread.start()
    except RuntimeError:
        manager._PREFETCH_GATE.leave(key, thread, ok=False)
        result["error"] = "previous_recall_still_running"
        return result
    thread.join(timeout)
    if thread.is_alive():
        result["error"] = "recall_timeout"
        return result
    value = box.get("value")
    if not structured:
        return _legacy_batch(manager, provider, result, value, box, session_id)
    candidates, shape_error = _validate_structured(value)
    if shape_error or not isinstance(value, dict):
        result["error"] = box.get("error") or shape_error or "invalid_structured_response"
        return result
    result.update(
        candidates=candidates,
        error=value.get("error"),
        feed_hash=value.get("feed_hash"),
        query_provenance=value.get("query_provenance"),
        query_errors=value.get("query_errors", []),
    )
    return result


def _legacy_batch(manager, provider, result, value, box, session_id):
    """String prefetch from a provider that did not declare structured recall."""
    from agent.hook_output_spill import spill_if_oversized

    if isinstance(value, str):
        result["legacy_text"] = (
            spill_if_oversized(
                value,
                session_id=session_id,
                source=f"{provider.name} memory prefetch",
                config=getattr(manager, "_external_prefetch_spill_config", None),
            )
            if value
            else ""
        )
    else:
        result["error"] = box.get("error") or "invalid_legacy_response"
    return result
