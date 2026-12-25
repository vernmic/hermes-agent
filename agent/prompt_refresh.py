"""Adopt an operator's prompt refresh request on a continuing session's next turn.

A continuing session replays its stored system prompt verbatim so the provider prefix cache stays
warm, which also means SOUL.md, skills and project-context edits never reach it before ``/new``.
``hermes sessions refresh-prompts`` records a refresh epoch in the profile's state.db. At the start
of the session's next turn this module compares that epoch with the one stamped when the session's
prompt was built (``model_config``) and, when the prompt is older, rebuilds it once through the
normal builder: history, session id and the tools[] pin are kept, ``on_session_start`` does not
fire, and the new bytes plus the epoch are persisted so every later turn restores them verbatim.
One prefix-cache break per request.

``agent.identity_prompt_refresh`` (default off) adds one predicate to that same rebuild:
SOUL.md, memories/MEMORY.md and memories/USER.md. A change, or a stored prompt with no recorded
digest, rebuilds once and stores the digest next to the epoch. With the setting off, no request
recorded means the stored prompt is reused exactly as before: the only extra work is one
``state_meta`` point read. Nothing changes mid-turn.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

# model_config key: the refresh epoch the session's stored prompt already satisfies.
SESSION_EPOCH_KEY = "prompt_refresh_epoch"
# model_config key: latest digest observed on disk at persist time.
IDENTITY_DIGEST_KEY = "identity_files_digest"
# model_config key: digest of the identity bytes the stored prompt actually adopted.
IDENTITY_ADOPTED_KEY = "identity_prompt_digest"
_IDENTITY_FILES = ("SOUL.md", "memories/MEMORY.md", "memories/USER.md")


def requested_epoch(agent: Any) -> int:
    """Newest refresh epoch recorded for the agent's session; 0 without a request (or a store that
    keeps none, such as a managed worker's facade)."""
    from agent.agent_init_session import agent_interface

    store = agent_interface(agent)
    reader = (store.sessions.prompt_refresh_epoch if store is not None
              else getattr(getattr(agent, "_session_db", None), "prompt_refresh_epoch", None))
    session_id = getattr(agent, "session_id", None)
    if reader is None or not session_id:
        return 0
    try:
        epoch = reader(session_id)
    except Exception:
        logger.warning("Prompt refresh epoch read failed (session=%s); reusing the stored prompt.",
                       session_id, exc_info=True)
        return 0
    return epoch if isinstance(epoch, int) else 0


def _applied_epoch(session_row: Any) -> int:
    from persistence.conversation.sessions import parse_model_config

    value = parse_model_config((session_row or {}).get("model_config")).get(SESSION_EPOCH_KEY)
    return value if isinstance(value, int) else 0


def stored_prompt_refresh_epoch(agent: Any, session_row: Any) -> int:
    """The epoch to rebuild the stored prompt at, or 0 when the stored prompt is current."""
    epoch = requested_epoch(agent)
    if epoch and _applied_epoch(session_row) < epoch:
        return epoch
    agent._prompt_refresh_epoch = epoch
    return 0


def identity_prompt_refresh_enabled() -> bool:
    """``agent.identity_prompt_refresh`` in config.yaml. On in this fork; a read failure counts as off."""
    try:
        from hermes_cli.config import load_config_readonly
        from utils.env import is_truthy_value

        agent_cfg = load_config_readonly().get("agent") or {}
        return is_truthy_value(agent_cfg.get("identity_prompt_refresh"), default=True)
    except Exception:
        logger.debug("identity prompt refresh config read failed", exc_info=True)
        return False


def identity_files_digest(home: Any) -> str | None:
    """Short hash of the profile identity files: "" when none exists, None when one cannot be read."""
    import hashlib
    from pathlib import Path

    home = Path(home)
    digest = hashlib.sha256()
    found = False
    for rel in _IDENTITY_FILES:
        digest.update(rel.encode())
        digest.update(b"\0")
        try:
            digest.update((home / rel).read_bytes())
            found = True
        except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
            pass
        except OSError:
            logger.debug("identity file %s cannot be read", rel, exc_info=True)
            return None
        digest.update(b"\0")
    return digest.hexdigest()[:16] if found else ""


def _identity_home(agent: Any):
    """Real profile home, or None when it cannot be resolved (fail closed: keep the cache)."""
    from pathlib import Path

    from agent.system_prompt import _agent_home

    home = _agent_home(agent)
    if home is None:
        return None
    try:
        home = Path(home)
        if not home.is_dir():
            return None
    except (OSError, TypeError):
        return None
    return home


def _current_identity_digest(agent: Any) -> str | None:
    """None when the home or a file cannot be read right now, which is not the same as having no files."""
    home = _identity_home(agent)
    if home is None:
        return None
    return identity_files_digest(home)


def capture_identity_digest(agent: Any) -> str | None:
    """Digest of the identity bytes the next build will read (pre-build snapshot); None when unknown."""
    try:
        return _current_identity_digest(agent)
    except Exception:
        logger.debug("identity-file capture failed", exc_info=True)
        return None


def _recorded_identity_digest(session_row: Any) -> str | None:
    """The digest this session's prompt adopted; "" means it was built without identity files."""
    from persistence.conversation.sessions import parse_model_config

    raw = parse_model_config((session_row or {}).get("model_config"))
    value = raw.get(IDENTITY_ADOPTED_KEY, raw.get(IDENTITY_DIGEST_KEY))
    return value if isinstance(value, str) else None


def _identity_stale(agent: Any, recorded: Any) -> bool:
    """True when the files on disk are not the ones the prompt adopted.

    Unknown bytes on disk keep the prompt. Nothing on disk and nothing recorded is current."""
    digest = _current_identity_digest(agent)
    return digest is not None and digest != (recorded or "")


def identity_files_prompt_stale(agent: Any, session_row: Any) -> bool:
    """True when identity refresh is on and the recorded digest does not match disk.

    Fail closed (reuse the cached prompt) when the setting is off, the home or a file cannot be
    read, or the check itself fails. A home with files and no recorded digest is stale:
    one rebuild adopts the digest.
    """
    if not identity_prompt_refresh_enabled():
        return False
    try:
        return _identity_stale(agent, _recorded_identity_digest(session_row))
    except Exception:
        logger.debug("identity-file stamp check failed", exc_info=True)
        return False


def note_identity_digest(agent: Any, session_row: Any) -> None:
    """Remember the digest a reused prompt already satisfies, for the warm-agent path."""
    if not identity_prompt_refresh_enabled():
        return
    recorded = _recorded_identity_digest(session_row)
    if recorded is not None:
        agent._identity_files_digest = recorded


def stamp_prompt_epoch(agent: Any, epoch: int) -> None:
    """Record that the agent's freshly built prompt satisfies ``epoch`` (read BEFORE the build, so a
    request that lands mid-build still fires on the next turn)."""
    agent._prompt_refresh_epoch = epoch
    if epoch:
        _persist_epoch(agent, epoch)


def refresh_if_seeded(agent: Any) -> None:
    """Only detached agents kept the old prompt instead of rebuilding it at commit."""
    if getattr(agent, "_retain_seeded_system_prompt", False) is True:
        from agent.agent_init_session import agent_interface
        if (store := agent_interface(agent)) is not None:
            request_refresh_after_compaction(store, agent.session_id)


def request_refresh_after_compaction(persistence: Any, session_id: str) -> None:
    """A compaction that could not rebuild the prompt itself (gateway hygiene, a gateway ``/compress``) kept the
    stored one: have the session's next turn rebuild it, as a live agent's own compaction does. Otherwise a memory
    entry the user replaced or removed is restored as current after the turns that changed it are summarized."""
    try:
        persistence.sessions.request_prompt_refresh(session_id)
    except Exception:
        logger.warning("Could not request a prompt refresh after compaction (session=%s); the next turn reuses "
                       "the stored prompt.", session_id, exc_info=True)


def _patch_model_config(agent: Any, patch: dict) -> bool:
    from agent.agent_init_session import agent_interface

    db = getattr(agent, "_session_db", None)
    if not db:
        return True
    store = agent_interface(agent)
    try:
        (store.sessions.patch_model_config if store is not None
         else db.patch_session_model_config)(agent.session_id, patch)
    except Exception:
        logger.warning(
            "Could not record prompt refresh state (session=%s); the refresh re-fires next turn.",
            agent.session_id, exc_info=True)
        return False
    return True


def persist_identity_digest(agent: Any) -> None:
    """Record the digest the prompt adopted, plus the latest digest on disk.

    The adopted value is captured by the builder BEFORE it reads the identity
    files, and it is kept as captured, also when it says "no files". A concurrent
    edit, removal or creation after that read is therefore visible as a pending
    change on the next turn instead of being stamped as already adopted.
    When the captured bytes are unknown nothing is stamped. Failures re-fire next turn.
    """
    if not identity_prompt_refresh_enabled():
        return
    adopted = getattr(agent, "_identity_adopted_digest", None)
    if not isinstance(adopted, str):
        return
    try:
        latest = _current_identity_digest(agent)
    except Exception:
        logger.debug("identity-file digest failed", exc_info=True)
        latest = None
    patch = {IDENTITY_ADOPTED_KEY: adopted, IDENTITY_DIGEST_KEY: adopted if latest is None else latest}
    if _patch_model_config(agent, patch):
        agent._identity_files_digest = adopted


def pending_prompt_rebuild(agent: Any, session_row: Any) -> tuple[int, str] | None:
    """``(epoch, reason)`` when the stored prompt should rebuild, else None.

    ``reason`` is ``operator`` (``hermes sessions refresh-prompts``) or ``identity``.
    An operator request wins when both apply; one rebuild satisfies both.
    """
    epoch = stored_prompt_refresh_epoch(agent, session_row)
    if epoch:
        return epoch, "operator"
    if identity_files_prompt_stale(agent, session_row):
        return requested_epoch(agent), "identity"
    return None


def _identity_warm_stale(agent: Any) -> bool:
    if not identity_prompt_refresh_enabled():
        return False
    try:
        return _identity_stale(agent, getattr(agent, "_identity_files_digest", None))
    except Exception:
        logger.debug("identity-file stamp check failed", exc_info=True)
        return False


def _persist_epoch(agent: Any, epoch: int) -> bool:
    return _patch_model_config(agent, {SESSION_EPOCH_KEY: epoch})


def rebuild_for_refresh(agent: Any, system_message: Any, conversation_history: Any, epoch: int,
                        *, reason: str = "operator") -> None:
    """Rebuild the session's prompt from current sources and persist it with ``epoch``."""
    from agent.agent_init_session import agent_interface
    from agent.prompt_builder import clear_skills_system_prompt_cache
    from agent.surface_switch import stage_surface_switch_note
    from hermes_cli.observability.shared_metrics_efficiency import record_cache_break

    if reason == "identity":
        logger.info("Identity files changed for session %s; rebuilding system prompt "
                    "(one-time prefix-cache break).", agent.session_id)
    else:
        logger.info("Operator requested a system prompt refresh (epoch %d) for session %s; rebuilding it "
                    "from current SOUL.md, skills and context files (one-time prefix-cache break).",
                    epoch, agent.session_id)
    # Capture the identity bytes BEFORE the builder reads them; a concurrent edit
    # after this point must stay pending, never be stamped as adopted.
    agent._identity_adopted_digest = capture_identity_digest(agent)
    # Same boundary compaction uses: memory reloads from disk, plugin sections re-render.
    agent._invalidate_system_prompt()
    agent._auto_load_skills_resolved = False  # pinned skills (skills.auto_load) re-read too
    # As in the Bot Chat capability refresh: build the index from disk, not a cached render.
    clear_skills_system_prompt_cache(clear_snapshot=True)
    agent._cached_system_prompt = agent._build_system_prompt(system_message)
    record_cache_break(agent, "system_prompt_rebuild")
    stage_surface_switch_note(agent, agent._cached_system_prompt, conversation_history)
    db = getattr(agent, "_session_db", None)
    if db:
        store = agent_interface(agent)
        try:
            (store.sessions if store is not None else db).update_system_prompt(agent.session_id,
                                                                               agent._cached_system_prompt)
        except Exception:
            logger.warning("Could not persist the refreshed system prompt (session=%s); the refresh "
                           "re-fires next turn.", agent.session_id, exc_info=True)
            return
    # Epoch 0 is "no operator request". Writing it would touch model_config on an
    # identity-only rebuild. The restore path already recorded the seen epoch.
    if epoch and _persist_epoch(agent, epoch):
        agent._prompt_refresh_epoch = epoch
    persist_identity_digest(agent)


def refresh_warm_prompt(agent: Any, system_message: Any, conversation_history: Any) -> None:
    """An agent kept warm across turns (gateway agent cache, TUI/Desktop) adopts a refresh request
    recorded after its prompt was set. Agents whose prompt did not come from the restore/build path
    (seeded maintenance agents, forks) carry no epoch and are left alone."""
    seen = getattr(agent, "_prompt_refresh_epoch", None)
    if agent._cached_system_prompt is None or not isinstance(seen, int) or not conversation_history:
        return
    from bots.roster_probe import BOT_CHAT_TITLE, has_bot_chat_epoch

    if (has_bot_chat_epoch(agent._cached_system_prompt)
            or getattr(agent, "_bot_chat_prompt_owner", False) is True
            or getattr(agent, "_session_title_hint", None) == BOT_CHAT_TITLE):
        from agent.conversation_loop import _bot_chat_prompt_stale, _bot_prompt_belongs_here

        if (not _bot_prompt_belongs_here(agent, agent._cached_system_prompt)
                or _bot_chat_prompt_stale(agent, agent._cached_system_prompt)):
            # Re-enter the normal restore path, including membership validation and tool re-pinning.
            agent._cached_system_prompt = agent._cached_system_prompt_static = None
            return
    epoch = requested_epoch(agent)
    if epoch > seen:
        rebuild_for_refresh(agent, system_message, conversation_history, epoch)
        return
    if _identity_warm_stale(agent):
        rebuild_for_refresh(agent, system_message, conversation_history, seen, reason="identity")
