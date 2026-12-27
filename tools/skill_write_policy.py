"""Plugin policy decisions bound to the complete pre-mutation operation payload."""
from contextlib import contextmanager
from contextvars import ContextVar
import logging
from hermes_cli import config as hermes_config
from hermes_cli import plugins as hermes_plugins
from tools import skill_ledger as ledger
from tools import skill_provenance as provenance
from tools import skill_review_events as events
from tools import skill_review_trigger as trigger

_checked = ContextVar('skill_policy_checked', default=False)


def unattended():
    """An origin that cannot be read counts as unattended, as the background security scan treats it."""
    try:
        return provenance.is_unattended_review() or ledger.derive_actor() == 'curator'
    except Exception:  # health: allow BLE001 -- fail-safe: the stricter answer when the lookup fails
        return True


def required():
    if not unattended():
        return False
    return bool((hermes_config.load_config().get('skills') or {}).get('unattended_write_policy_required', False))


def evaluate(payload, *, session_id=None):
    if _checked.get():
        return {'allowed': True, 'gate': None}
    try:
        if not hermes_plugins.has_hook('pre_skill_write'):
            if not required():
                return {'allowed': True, 'gate': None}
            return {'allowed': False, 'reason': 'Required unattended skill policy is unavailable',
                    'gate': {'disposition': 'gate_error', 'actor_unattended': unattended()}, 'capture_required': True}
        results = hermes_plugins.invoke_hook('pre_skill_write', proposal=payload, session_id=session_id)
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
    try:
        return bool(hermes_plugins.has_hook('pre_skill_write')) or required()
    except Exception:  # health: allow BLE001 -- fail-closed: assume governance when the check itself fails
        return True


@contextmanager
def write_scope(payload, *, session_id=None, previews=None):
    decision = evaluate(payload, session_id=session_id)
    if decision.get('capture_required'):
        try:
            events.preserve_proposal(payload, session_id=session_id,
                              gate={**decision['gate'], 'reason': decision['reason']},
                              previews=previews)
        except Exception:  # health: allow BLE001 -- capture is best-effort; a blocked mutation stays blocked
            # Review capture cannot authorize a blocked mutation.
            logging.getLogger(__name__).warning(
                "skill_write_policy: refused-write review capture failed", exc_info=True)
    token = trigger.set_gate_context(decision['gate']) if decision.get('gate') else None
    checked = _checked.set(True) if decision['allowed'] else None
    try:
        yield decision
    finally:
        if checked is not None:
            _checked.reset(checked)
        if token is not None:
            trigger.reset_gate_context(token)
