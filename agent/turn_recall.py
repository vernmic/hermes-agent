"""Turn-scoped structured recall dispatch helpers.

Split out of agent.turn_context to keep that module under its line cap.
"""
from contextlib import suppress
from typing import Any, Optional


def notify_memory_turn_start(
    agent: Any,
    original_user_message: Any,
    turn_author: Optional[dict[str, Any]] = None,
    previous_message: str = "",
) -> None:
    """Notify memory providers once before structured recall."""
    from agent.turn_context import _memory_query_text

    if not agent._memory_manager:
        return
    _query = _memory_query_text(original_user_message)
    _author = turn_author if isinstance(turn_author, dict) else {}
    with suppress(Exception):
        agent._memory_manager.on_turn_start(
            agent._user_turn_count,
            _query,
            model=getattr(agent, "model", "") or "",
            author_id=_author.get("id") or None,
            author_name=_author.get("name") or None,
            author_is_bot=bool(_author.get("is_bot")),
            previous_message=previous_message or "",
        )


def structured_recall_and_context(
    agent, messages, original_user_message, turn_author, previous_user_message, turn_id,
):
    """Run ``pre_memory_recall`` and return ``(prefetch text, ephemeral context)``."""
    from agent.turn_context import _memory_query_text, _memory_turn_start_and_prefetch
    from agent.turn_selection import select_turn_context

    typed = _memory_query_text(original_user_message)
    return select_turn_context(
        agent,
        messages,
        typed,
        lambda: _memory_turn_start_and_prefetch(
            agent, original_user_message, turn_author, previous_user_message,
        ),
        notify_turn=lambda: notify_memory_turn_start(
            agent, original_user_message, turn_author, previous_message=previous_user_message,
        ),
        turn_id=turn_id,
    )


def recall_for_turn(
    agent,
    messages,
    original_user_message,
    turn_author,
    previous_user_message,
    plugin_block_message: str,
    plugin_user_context: str,
    turn_id: str,
) -> tuple[str, str]:
    """Legacy prefetch unless ``memory.structured_recall`` is on."""
    from agent.turn_context import _memory_turn_start_and_prefetch, _structured_recall_enabled

    if plugin_block_message or not _structured_recall_enabled():
        cache = (
            ""
            if plugin_block_message
            else _memory_turn_start_and_prefetch(
                agent, original_user_message, turn_author, previous_user_message,
            )
        )
        return cache, plugin_user_context
    cache, selection_context = structured_recall_and_context(
        agent, messages, original_user_message, turn_author, previous_user_message, turn_id,
    )
    if selection_context:
        plugin_user_context = "\n\n".join(
            part for part in (plugin_user_context, selection_context) if part
        )
    return cache, plugin_user_context
