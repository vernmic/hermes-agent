"""Optional plugin selection at the current-turn recall/assembly boundary."""
import logging

logger = logging.getLogger(__name__)


def _plans(**kwargs):
    from hermes_cli.lifecycle import invoke_hook

    return invoke_hook("pre_memory_recall", **kwargs)


def _valid_candidates(raw):
    """Dicts with a nonempty unique id and nonempty text. Invalid entries drop."""
    out, seen = [], set()
    if not isinstance(raw, list):
        return out
    for candidate in raw:
        if not isinstance(candidate, dict):
            continue
        cid, text = candidate.get("id"), candidate.get("text")
        if (
            isinstance(cid, str)
            and cid
            and cid not in seen
            and isinstance(text, str)
            and text.strip()
        ):
            seen.add(cid)
            out.append(candidate)
    return out


def _recall_allowed(manager):
    """The host's fork/owner scope. A manager without the method stays allowed.

    ``MemoryManager.turn_recall_allowed`` is that scope. A duck-typed double
    that lacks it keeps its own guards, so this only ever adds a refusal.
    """
    allowed = getattr(manager, "turn_recall_allowed", None)
    return allowed() if callable(allowed) else True


def _feed_plan(plans):
    """First returned dict that contains ``feed``. Later plans are ignored."""
    return next(
        (plan for plan in plans if isinstance(plan, dict) and "feed" in plan),
        None,
    )


def _recall_kwargs(agent, messages, user_message, turn_id=None):
    return {
        "session_id": agent.session_id,
        "conversation_history": list(messages),
        "user_message": user_message,
        "turn_id": turn_id if turn_id is not None else getattr(agent, "_current_turn_id", ""),
        "platform": getattr(agent, "platform", ""),
        "parent_session_id": getattr(agent, "_parent_session_id", ""),
        "turn_number": getattr(agent, "_user_turn_count", 0),
    }


def _selected_text(plan, batches):
    """Selector output, withheld when it is not a string or no candidate is valid."""
    valid_batches = [
        {**batch, "candidates": _valid_candidates(batch.get("candidates"))}
        for batch in batches
        if isinstance(batch, dict)
    ]
    try:
        selected = plan["select_results"](valid_batches)
        if not isinstance(selected, str):
            selected = ""
        if not any(batch["candidates"] for batch in valid_batches):
            selected = ""
    except Exception:  # health: allow BLE001 -- a bad selector withholds candidates
        logger.warning(
            "Turn recall selector failed; structured candidates withheld",
            exc_info=True,
        )
        selected = ""
    return selected


def _apply_plan(manager, plan, legacy_recall, notify_turn, session_id):
    """Shadow plans keep the legacy text. An apply plan injects the selection."""
    baseline = "" if plan.get("apply") else legacy_recall()
    if plan.get("apply") and notify_turn:
        notify_turn()
    feed = plan.get("feed")
    if manager and feed:
        batches = manager.prefetch_structured(
            feed,
            session_id=session_id,
            deadline=plan.get("recall_deadline"),
            timeout=plan.get("recall_timeout_seconds"),
        )
    else:
        batches = []
    legacy = "\n\n".join(
        batch.get("legacy_text", "") for batch in batches if batch.get("legacy_text")
    )
    selected = _selected_text(plan, batches)
    if not plan.get("apply"):
        return baseline, ""
    text = "\n\n".join(part for part in (legacy, selected) if part)
    return text, str(plan.get("context") or "")


def select_turn_context(agent, messages, user_message, legacy_recall, notify_turn=None, *, turn_id=None):
    """Selectors return a feed, a result callback and ephemeral context.

    No prompt edits. No plan, or a plan with no ``feed`` key, returns the legacy
    prefetch. A fork or a foreign caller skips the hook and every provider; the
    legacy lambda still runs (its own guard returns "").
    """
    if getattr(agent, "_persist_disabled", False):
        return legacy_recall(), ""
    manager = getattr(agent, "_memory_manager", None)
    if manager is not None and not _recall_allowed(manager):
        return legacy_recall(), ""
    try:
        plan = _feed_plan(_plans(**_recall_kwargs(agent, messages, user_message, turn_id)))
        if plan is None:
            return legacy_recall(), ""
        return _apply_plan(
            manager, plan, legacy_recall, notify_turn, agent.session_id,
        )
    except Exception:  # health: allow BLE001 -- selector failure keeps baseline recall
        logger.warning(
            "Turn selector unavailable; retaining baseline recall", exc_info=True,
        )
        return legacy_recall(), ""
