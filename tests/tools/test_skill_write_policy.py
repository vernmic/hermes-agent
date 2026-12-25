"""Policy failure cannot authorize a mutation; scope evidence survives refusals."""
import pytest
from tools import skill_write_policy as policy


@pytest.mark.parametrize('result', [None, {}, {'action': 'block', 'message': 'refused'},
                                   {'action': 'allow'}])
def test_policy_contract_fails_closed_and_preserves_payload(monkeypatch, result):
    from hermes_cli import plugins
    monkeypatch.setattr(plugins, 'has_hook', lambda name: True)
    monkeypatch.setattr(plugins, 'invoke_hook', lambda *args, **kwargs: [result])
    proposed = {'action': 'batch', 'operations': [{'action': 'patch', 'name': 'skill',
                  'old_string': 'old', 'new_string': 'new'}]}
    assert policy.evaluate(proposed, session_id='s')['allowed'] is (result == {'action': 'allow'})
    assert proposed['operations'][0]['old_string'] == 'old'


def test_policy_scope_context_restores_after_write(monkeypatch):
    from tools.skill_review_trigger import current_gate_context
    from hermes_cli import plugins
    monkeypatch.setattr(plugins, 'has_hook', lambda name: True)
    monkeypatch.setattr(plugins, 'invoke_hook', lambda *args, **kwargs: [
        {'action': 'allow', 'gate': {'disposition': 'gate_pass', 'turn_ref': 's:t'}}])
    with policy.write_scope({'action': 'patch', 'name': 'skill'}, session_id='s') as decision:
        assert decision['allowed']
        assert current_gate_context()['disposition'] == 'gate_pass'
    assert current_gate_context() is None


def test_required_policy_missing_or_loader_failure_never_allows_unattended_write(monkeypatch):
    from hermes_cli import plugins
    monkeypatch.setattr(policy, 'required', lambda: True)
    monkeypatch.setattr(plugins, 'has_hook', lambda name: False)
    assert policy.evaluate({'action': 'patch', 'name': 'skill'})['allowed'] is False
    def unavailable(name):
        raise RuntimeError('plugin loader unavailable')
    monkeypatch.setattr(plugins, 'has_hook', unavailable)
    assert policy.evaluate({'action': 'patch', 'name': 'skill'})['allowed'] is False

def test_malformed_gate_metadata_blocks_a_plain_allow(monkeypatch):
    from hermes_cli import plugins
    monkeypatch.setattr(plugins, 'has_hook', lambda name: True)
    monkeypatch.setattr(plugins, 'invoke_hook', lambda *a, **k: [
        {'action': 'allow', 'gate': {'disposition': '   '}}])
    assert policy.evaluate({'action': 'patch', 'name': 'skill'})['allowed'] is False


def test_stub_consumer_contract_judge_write_shape(monkeypatch):
    """A consumer shaped like jev_gate's judge_write(proposal, session_id=None, **kwargs)
    receives the exact payload (operations[] or a flat op, plus evidence) and its block
    decision is honored verbatim."""
    from hermes_cli import plugins
    seen = {}

    def judge_write(*, proposal, session_id=None, **kwargs):
        seen['proposal'] = proposal
        seen['session_id'] = session_id
        ops = proposal.get('operations') or [proposal]
        if any('danger' in (op.get('content') or '') for op in ops):
            return {'action': 'block', 'message': 'jevs gate: order needs evidence',
                    'gate': {'disposition': 'gate_refuse'}}
        return {'action': 'allow', 'gate': {'disposition': 'gate_pass'}}

    monkeypatch.setattr(plugins, 'has_hook', lambda name: name == 'pre_skill_write')
    monkeypatch.setattr(plugins, 'invoke_hook', lambda name, **kw: [judge_write(**kw)])
    ok = policy.evaluate({'action': 'patch', 'name': 'alpha', 'new_string': 'safe',
                          'evidence': {'lesson': 'x'}}, session_id='sess-1')
    assert ok['allowed'] is True and seen['session_id'] == 'sess-1'
    assert seen['proposal']['evidence'] == {'lesson': 'x'}
    refused = policy.evaluate({'operations': [{'action': 'create', 'name': 'beta',
                             'content': 'danger here'}]}, session_id='sess-2')
    assert refused['allowed'] is False
    assert 'jevs gate' in refused['reason']


def test_default_config_keeps_the_policy_and_fallback_review_off():
    from hermes_cli.config_defaults import DEFAULT_CONFIG
    assert DEFAULT_CONFIG['skills']['unattended_write_policy_required'] is False
    assert DEFAULT_CONFIG['fallback_review'] == {'enabled': False, 'dry_run': True}


@pytest.mark.parametrize('is_required', [False, True])
def test_unreadable_origin_counts_as_unattended_instead_of_crashing(monkeypatch, is_required):
    from hermes_cli import plugins

    def boom():
        raise RuntimeError('provenance unavailable')
    monkeypatch.setattr('tools.skill_provenance.is_background_review', boom)
    monkeypatch.setattr(plugins, 'has_hook', lambda name: False)
    monkeypatch.setattr(policy.hermes_config, 'load_config',
                        lambda: {'skills': {'unattended_write_policy_required': is_required}})
    decision = policy.evaluate({'action': 'patch', 'name': 'skill'})
    assert decision['allowed'] is not is_required
    if is_required:
        assert decision['gate'] == {'disposition': 'gate_error', 'actor_unattended': True}
