"""Plugin policy decisions bound to the complete pre-mutation operation payload."""
from contextlib import contextmanager
from contextvars import ContextVar

_checked = ContextVar('skill_policy_checked', default=False)


def unattended():
    from tools.skill_provenance import is_unattended_review
    from tools.skill_ledger import derive_actor
    return is_unattended_review() or derive_actor() == 'curator'


def required():
    if not unattended():
        return False
    from hermes_cli.config import load_config
    return bool((load_config().get('skills') or {}).get('unattended_write_policy_required', False))


def evaluate(payload, *, session_id=None):
    if _checked.get():
        return {'allowed': True, 'gate': None}
    from hermes_cli.plugins import has_hook, invoke_hook
    try:
        if not has_hook('pre_skill_write'):
            if not required():
                return {'allowed': True, 'gate': None}
            return {'allowed': False, 'reason': 'Required unattended skill policy is unavailable',
                    'gate': {'disposition': 'gate_error', 'actor_unattended': unattended()}, 'capture_required': True}
        results = invoke_hook('pre_skill_write', proposal=payload, session_id=session_id)
    except Exception:  # health: allow BLE001 -- fail-closed: any policy-engine error refuses the write
        return {'allowed': False, 'reason': 'Skill policy could not be evaluated',
                'gate': {'disposition': 'gate_error', 'actor_unattended': unattended()}, 'capture_required': True}
    if not results:
        return {'allowed': False, 'reason': 'Skill policy returned no decision',
                'gate': {'disposition': 'gate_error', 'actor_unattended': unattended()}, 'capture_required': True}
    gate = None
    for decision in results:
        if not isinstance(decision, dict) or decision.get('action') != 'allow':
            return {'allowed': False, 'reason': decision.get('message', 'Skill policy refused')
                    if isinstance(decision, dict) else 'Invalid skill policy decision',
                    'gate': decision.get('gate', {'disposition': 'gate_error', 'actor_unattended': unattended()})
                    if isinstance(decision, dict) else {'disposition': 'gate_error', 'actor_unattended': unattended()},
                    'capture_required': not isinstance(decision, dict) or not decision.get('gate')}
        gate_meta = decision.get('gate')
        if gate_meta is None:
            # A bare generic-hook allow is VALID: synthesize canonical gate
            # evidence with the ACTUAL actor origin (no invented judge fields).
            gate = {'disposition': 'gate_pass',
                    'actor_unattended': unattended()}
        elif isinstance(gate_meta, dict) and \
                isinstance(gate_meta.get('disposition'), str) and \
                gate_meta['disposition'].strip():
            gate = gate_meta
        else:
            # EXPLICIT malformed metadata blocks: a present-but-wrong-shape
            # gate is not evidence of a valid decision.
            return {'allowed': False,
                    'reason': 'Skill policy allow decision has malformed gate metadata',
                    'gate': {'disposition': 'gate_error', 'actor_unattended': unattended()},
                    'capture_required': True}
    return {'allowed': True, 'gate': gate}


def governed():
    """True when a pre_skill_write policy must be consulted (hook registered
    OR required for unattended/curator actors). A hook-registry error counts
    as governed -- governance unavailable is fail-closed, never a stock pass."""
    from hermes_cli.plugins import has_hook
    try:
        return bool(has_hook('pre_skill_write')) or required()
    except Exception:  # health: allow BLE001 -- fail-closed: assume governance when the check itself fails
        return True


@contextmanager
def write_scope(payload, *, session_id=None, previews=None):
    from tools.skill_review_trigger import reset_gate_context, set_gate_context
    decision = evaluate(payload, session_id=session_id)
    if decision.get('capture_required'):
        try:
            from tools.skill_review_events import preserve_proposal
            preserve_proposal(payload, session_id=session_id,
                              gate={**decision['gate'], 'reason': decision['reason']},
                              previews=previews)
        except Exception:  # health: allow BLE001 -- capture is best-effort; a blocked mutation stays blocked
            # Review capture cannot authorize a blocked mutation.
            import logging
            logging.getLogger(__name__).warning(
                "skill_write_policy: refused-write review capture failed", exc_info=True)
    token = set_gate_context(decision['gate']) if decision.get('gate') else None
    checked = _checked.set(True) if decision['allowed'] else None
    try:
        yield decision
    finally:
        if checked is not None:
            _checked.reset(checked)
        if token is not None:
            reset_gate_context(token)


@contextmanager
def governed_scope(payload, *, session_id=None, previews=None):
    """One policy decision around a mutation.

    Stock writes (no ``pre_skill_write`` callback and the config key off) pass
    through without calling the hook. A decision already made in this scope
    (``_checked``) is not made again, so a batch's per-op replay is not a
    second judgment.
    """
    if _checked.get() or not governed():
        yield {'allowed': True, 'gate': None}
        return
    with write_scope(payload, session_id=session_id, previews=previews) as decision:
        yield decision
