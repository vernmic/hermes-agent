"""Grouped intake preserves distinct evidence and concurrent capture survives draining."""
import json
import threading
from pathlib import Path

import pytest


def test_grouped_cards_keep_events_and_deduplicate_across_sessions(tmp_path, monkeypatch):
    from hermes_cli import kanban_db, kanban_db_connect
    from tools import skill_review_trigger as trigger
    kanban_db.init_db(tmp_path / 'kanban.db')
    conn = kanban_db_connect.connect(tmp_path / 'kanban.db')
    monkeypatch.setattr(trigger, '_kanban_conn', lambda *args: kanban_db_connect.connect(tmp_path / 'kanban.db'))
    cfg = {'enabled': True, 'dry_run': False, 'grouping': 'skill_session',
           'outbox_path': str(tmp_path / 'outbox.jsonl'), 'automatic_delivery': False}
    def entry(identity, after, session='s'):
        return {'id': identity, 'ts': '2026-10-07T00:00:00+00:00', 'actor': 'curator',
                'skill': 'skill', 'action': 'patch', 'before': [{'path': 'skill/SKILL.md', 'sha256': 'a'}],
                'after': [{'path': 'skill/SKILL.md', 'sha256': after}], 'evidence': {'session_id': session}}
    for row in (entry('one', 'b'), entry('two', 'c'), entry('retry', 'b', 'worker-session')):
        assert trigger.on_landed_mutation(row, cfg) == 'enqueued'
    assert trigger.drain_outbox(cfg)['created'] == 1
    # create_grouped uses a connection context owned by its caller; test's shared connection stays open.
    assert conn.execute('SELECT count(*) FROM tasks').fetchone()[0] == 1
    assert conn.execute('SELECT count(*) FROM task_comments').fetchone()[0] == 2


def test_capture_during_drain_survives(tmp_path, monkeypatch):
    from tools import skill_review_trigger as trigger
    cfg = {'enabled': True, 'dry_run': False, 'outbox_path': str(tmp_path / 'outbox.jsonl')}
    def record(key):
        return _row(key)
    assert trigger._outbox_upsert(record('first'), cfg)
    entered, release = threading.Event(), threading.Event()
    def create(row, cfg):
        entered.set()
        assert release.wait(10)
        return 'task', True
    monkeypatch.setattr(trigger, 'create_card', create)
    drain = threading.Thread(target=trigger.drain_outbox, args=(cfg,))
    drain.start()
    assert entered.wait(10)
    capture = threading.Thread(target=trigger._outbox_upsert, args=(record('second'), cfg))
    capture.start()
    release.set()
    drain.join(10)
    capture.join(10)
    assert not drain.is_alive() and not capture.is_alive()
    rows = trigger._read_outbox(cfg)
    assert {row['dedup_key'] for row in rows} == {'first', 'second'}
    assert next(row for row in rows if row['dedup_key'] == 'second')['status'] == 'pending'


def test_approved_landing_annotates_refused_proposal_without_new_card(tmp_path, monkeypatch):
    from hermes_cli import kanban_db, kanban_db_connect
    from tools import skill_review_trigger as trigger
    kanban_db.init_db(tmp_path / 'kanban.db')
    monkeypatch.setattr(trigger, '_kanban_conn', lambda *args: kanban_db_connect.connect(tmp_path / 'kanban.db'))
    cfg = {'enabled': True, 'dry_run': False, 'grouping': 'skill_session', 'automatic_delivery': False,
           'outbox_path': str(tmp_path / 'outbox.jsonl')}
    entry = {'id': 'landed', 'actor': 'curator', 'action': 'patch', 'skill': 'skill',
             'before': [{'path': 'skill/SKILL.md', 'sha256': 'a'}],
             'after': [{'path': 'skill/SKILL.md', 'sha256': 'b'}],
             'evidence': {'session_id': 'origin', 'gate': {'disposition': 'gate_refuse_evidence'}}}
    proposal = trigger.landed_record_from_entry(entry, cfg)
    proposal['source'] = 'proposal'
    trigger._outbox_upsert(proposal, cfg)
    assert trigger.drain_outbox(cfg)['created'] == 1
    entry['evidence'] = {'session_id': 'worker', 'gate': {'disposition': 'gate_pass'}}
    assert trigger.on_landed_mutation(entry, cfg) == 'correlation-enqueued'
    assert trigger.drain_outbox(cfg)['deduped'] == 1
    conn = kanban_db_connect.connect(tmp_path / 'kanban.db')
    try:
        assert conn.execute('SELECT count(*) FROM tasks').fetchone()[0] == 1
        note = conn.execute('SELECT body FROM task_comments').fetchone()[0]
        assert 'gate_pass' in note and 'landed' in note
    finally:
        conn.close()


def _armed_cfg(tmp_path):
    return {'enabled': True, 'dry_run': False, 'grouping': 'skill_session',
            'outbox_path': str(tmp_path / 'outbox.jsonl'), 'automatic_delivery': False}


def _patch_entry(identity, session, sha='b'):
    return {'id': identity, 'ts': '2026-10-07T00:00:00+00:00', 'actor': 'curator',
            'skill': 'skill', 'action': 'patch', 'before': [{'path': 'skill/SKILL.md', 'sha256': 'a'}],
            'after': [{'path': 'skill/SKILL.md', 'sha256': sha}], 'evidence': {'session_id': session}}


def test_retry_after_done_updates_existing_row(tmp_path, monkeypatch):
    """t_36e0cb4c acceptance: a second trigger for the same proposal after the
    row is done must update that row, never append a duplicate dedup_key."""
    from hermes_cli import kanban_db, kanban_db_connect
    from tools import skill_review_trigger as trigger
    kanban_db.init_db(tmp_path / 'kanban.db')
    monkeypatch.setattr(trigger, '_kanban_conn', lambda *args: kanban_db_connect.connect(tmp_path / 'kanban.db'))
    cfg = _armed_cfg(tmp_path)
    assert trigger.on_landed_mutation(_patch_entry('one', 's1'), cfg) == 'enqueued'
    assert trigger.drain_outbox(cfg)['created'] == 1  # row done, card still open
    assert trigger.on_landed_mutation(_patch_entry('two', 's2'), cfg) == 'enqueued'
    rows = trigger._read_outbox(cfg)
    keys = [row['dedup_key'] for row in rows]
    assert len(rows) == 1 and keys.count(keys[0]) == 1  # updated, not appended
    assert len(rows[0].get('attempts', [])) == 1 and rows[0]['status'] == 'pending'
    stats = trigger.drain_outbox(cfg)  # retry dedupes onto the open card
    assert stats['created'] == 0 and stats['deduped'] == 1
    rows = trigger._read_outbox(cfg)
    assert len(rows) == 1 and rows[0]['status'] == 'done'
    conn = kanban_db_connect.connect(tmp_path / 'kanban.db')
    try:
        assert conn.execute('SELECT count(*) FROM tasks').fetchone()[0] == 1
        assert conn.execute('SELECT count(*) FROM task_comments').fetchone()[0] == 1
    finally:
        conn.close()


def test_recurrence_after_terminal_card_appends_epoch_keyed_row(tmp_path, monkeypatch):
    """Spec 5.4: a genuine recurrence (card terminal, capture postdates its
    completion) re-fires under an epoch-salted dedup_key -- a distinct key, so
    the outbox still holds exactly one row per key."""
    from hermes_cli import kanban_db, kanban_db_connect
    from tools import skill_review_trigger as trigger
    kanban_db.init_db(tmp_path / 'kanban.db')
    monkeypatch.setattr(trigger, '_kanban_conn', lambda *args: kanban_db_connect.connect(tmp_path / 'kanban.db'))
    cfg = _armed_cfg(tmp_path)
    assert trigger.on_landed_mutation(_patch_entry('one', 's1'), cfg) == 'enqueued'
    assert trigger.drain_outbox(cfg)['created'] == 1
    conn = kanban_db_connect.connect(tmp_path / 'kanban.db')
    try:
        conn.execute("UPDATE tasks SET status='done', completed_at=1760000000")  # 2025-10: predates capture
        conn.commit()
    finally:
        conn.close()
    assert trigger.on_landed_mutation(_patch_entry('two', 's2'), cfg) == 'enqueued'
    rows = trigger._read_outbox(cfg)
    assert len(rows) == 2
    base = rows[0]['dedup_key']
    assert rows[1]['dedup_key'].startswith(base + ':') and rows[1]['status'] == 'pending'
    assert trigger.drain_outbox(cfg)['created'] == 1  # recurrence earns a fresh card
    conn = kanban_db_connect.connect(tmp_path / 'kanban.db')
    try:
        assert conn.execute('SELECT count(*) FROM tasks').fetchone()[0] == 2
    finally:
        conn.close()


def test_resolution_backfill_marks_terminal_cards(tmp_path, monkeypatch):
    """t_36e0cb4c item 2: done rows whose card is terminal get an automatic
    resolution; a voluntary richer resolution is never overwritten."""
    from hermes_cli import kanban_db, kanban_db_connect
    from tools import skill_review_delivery as delivery
    from tools import skill_review_trigger as trigger
    kanban_db.init_db(tmp_path / 'kanban.db')
    monkeypatch.setattr(trigger, '_kanban_conn', lambda *args: kanban_db_connect.connect(tmp_path / 'kanban.db'))
    cfg = _armed_cfg(tmp_path)
    trigger.on_landed_mutation(_patch_entry('one', 's1'), cfg)
    trigger.drain_outbox(cfg)
    conn = kanban_db_connect.connect(tmp_path / 'kanban.db')
    try:
        conn.execute("UPDATE tasks SET status='done', completed_at=1760000000")
        conn.commit()
    finally:
        conn.close()
    assert delivery.backfill_resolutions(cfg) == 1
    row = trigger._read_outbox(cfg)[0]
    assert row['resolution']['outcome'] == 'card_done'
    assert row['resolution']['resolved_by_task'] == row['task_id']
    assert row['resolution']['automatic'] is True
    row['resolution'] = {'outcome': 'DECLINED', 'resolved_by_task': 't_worker'}
    trigger._write_outbox([row], cfg)
    assert delivery.backfill_resolutions(cfg) == 0  # voluntary resolution kept
    assert trigger._read_outbox(cfg)[0]['resolution']['outcome'] == 'DECLINED'


def _row(key, status='pending', **extra):
    payload = {'skill_id': 'cat/' + key, 'action': 'patch', 'before_digest': 'a', 'after_digest': key, 'session_id': 's'}
    return {'dedup_key': key, 'ts': '2026-10-07T00:00:00+00:00', 'status': status, 'payload': payload, **extra}


def _torn_outbox(path):
    """What a copy with lost bytes left behind: good rows, a row that ends in another file's bytes, tar leftovers."""
    good = [json.dumps(_row('first')).encode(), json.dumps(_row('second', note='a\u2028b'), ensure_ascii=False).encode()]
    raw = b'\n'.join([good[0], json.dumps(_row('torn')).encode()[:40] + b'\0' * 30 + b'vers:', b'  github:', b'"text"',
                      b'ustar  \0vern\xff\xfe', good[1]])
    path.write_bytes(raw)
    return raw


def test_damaged_outbox_is_kept_aside_and_delivery_goes_on(tmp_path, monkeypatch, caplog):
    from tools import skill_review_trigger as trigger
    path = tmp_path / 'outbox.jsonl'
    raw = _torn_outbox(path)
    cfg = {'enabled': True, 'dry_run': False, 'outbox_path': str(path)}
    monkeypatch.setattr(trigger, 'create_card', lambda row, cfg: ('card-' + row['dedup_key'], True))
    assert trigger.outbox_status(cfg) == {'pending': 2, 'done': 0, 'failed': 0, 'damaged': 4}
    assert path.read_bytes() == raw, 'a status read changes nothing'

    assert trigger.drain_outbox(cfg) == {'created': 2, 'deduped': 0, 'failed': 0}

    rows = [json.loads(line) for line in path.read_text(encoding='utf-8-sig').split('\n') if line]
    assert [(r['dedup_key'], r['status']) for r in rows] == [('first', 'done'), ('second', 'done')]
    kept, = tmp_path.glob('outbox.jsonl.damaged-*')
    assert kept.read_bytes() == raw and kept.name in caplog.text
    assert trigger._outbox_upsert(_row('third'), {**cfg, 'automatic_delivery': False})
    assert len(list(tmp_path.glob('outbox.jsonl.damaged-*'))) == 1
    assert trigger.outbox_status(cfg) == {'pending': 1, 'done': 2, 'failed': 0, 'set_aside': 1}


MISSHAPEN = {
    'attempts null': {'attempts': None},
    'attempt not an object': {'attempts': [7]},
    'attempt payload text': {'attempts': [{'payload': 'x'}]},
    'status list': {'status': ['pending']},
    'blank key': {'dedup_key': ' '},
    'key number': {'dedup_key': 7},
    'payload text': {'payload': 'x'},
    'payload empty': {'payload': {}},
    'session object': {'payload': {**_row('x')['payload'], 'session_id': {'id': 1}}},
    'ts unreadable': {'ts': 'soon'},
    'task_id list': {'status': 'done', 'task_id': ['t']},
    'lone surrogate': {'note': '\ud800'},
}


@pytest.mark.parametrize('grouping', ['skill_session', 'none'])
def test_misshapen_rows_do_not_hold_up_a_good_one(tmp_path, monkeypatch, grouping):
    """Valid JSON that no consumer can handle: it neither stops the pass nor uses up its limit."""
    from hermes_cli import kanban_db, kanban_db_connect
    from tools import skill_review_delivery as delivery
    from tools import skill_review_trigger as trigger
    kanban_db.init_db(tmp_path / 'kanban.db')
    monkeypatch.setattr(trigger, '_kanban_conn', lambda *args: kanban_db_connect.connect(tmp_path / 'kanban.db'))
    path = tmp_path / 'outbox.jsonl'
    raw = '\n'.join(json.dumps(row) for row in [{**_row(name), **bad} for name, bad in MISSHAPEN.items()] + [_row('good')])
    path.write_bytes(raw.encode())
    cfg = {'enabled': True, 'dry_run': False, 'grouping': grouping, 'outbox_path': str(path), 'automatic_delivery': False}
    assert trigger.outbox_status(cfg) == {'pending': 1, 'done': 0, 'failed': 0, 'damaged': len(MISSHAPEN)}
    assert not trigger._record_already_enqueued({'ledger_entry_id': 'e1'}, cfg)
    assert path.read_bytes() == raw.encode()

    assert delivery.drain(cfg, limit=1) == {'created': 1, 'deduped': 0, 'failed': 0}
    assert delivery.drain(cfg, limit=1) == {'created': 0, 'deduped': 0, 'failed': 0}

    kept, = tmp_path.glob('outbox.jsonl.damaged-*')
    assert kept.read_bytes() == raw.encode()
    row, = trigger._read_outbox(cfg)
    assert (row['dedup_key'], row['status']) == ('good', 'done')
    assert delivery.backfill_resolutions(cfg) == 0
    assert trigger._outbox_upsert(_row('later'), cfg)
    assert [r['dedup_key'] for r in trigger._read_outbox(cfg)] == ['good', 'later']


@pytest.mark.parametrize('grouping', ['skill_session', 'none'])
def test_a_stored_card_key_is_not_used(tmp_path, monkeypatch, grouping):
    """The key is worked out at delivery. A stray one in the file cannot fail a row on every pass and starve the rest."""
    from hermes_cli import kanban_db, kanban_db_connect
    from tools import skill_review_delivery as delivery
    from tools import skill_review_trigger as trigger
    kanban_db.init_db(tmp_path / 'kanban.db')
    monkeypatch.setattr(trigger, '_kanban_conn', lambda *args: kanban_db_connect.connect(tmp_path / 'kanban.db'))
    path = tmp_path / 'outbox.jsonl'
    rows = [_row('stray', card_key=['bad']), _row('good')]
    for row in rows:
        row['payload']['session_id'] = None  # with a session, grouping would replace the stray key
    path.write_text('\n'.join(json.dumps(row) for row in rows), encoding='utf-8')
    cfg = {'enabled': True, 'dry_run': False, 'grouping': grouping, 'outbox_path': str(path)}
    assert [delivery.drain(cfg, limit=1)['created'] for _ in range(3)] == [1, 1, 0]
    assert [row['status'] for row in trigger._read_outbox(cfg)] == ['done', 'done']


def test_reviewer_written_rows_are_kept_and_can_fire_again(tmp_path, monkeypatch):
    """Reviewers add decision rows with their own status and without a payload; those are no damage."""
    from tools import skill_review_delivery as delivery
    from tools import skill_review_trigger as trigger
    path = tmp_path / 'outbox.jsonl'
    decision = {'dedup_key': 'decided', 'ts': '2026-10-07T00:00:00+00:00', 'status': 'recorded', 'decision': 'declined'}
    path.write_text(json.dumps(decision) + '\n', encoding='utf-8')
    cfg = {'enabled': True, 'dry_run': False, 'outbox_path': str(path), 'automatic_delivery': False}
    monkeypatch.setattr(delivery, '_recurrence_epoch', lambda *args: None)
    assert trigger._outbox_upsert(_row('decided'), cfg)
    row, = delivery.read_checked(cfg)
    assert row['status'] == 'pending' and row['decision'] == 'declined' and row['payload'] == _row('decided')['payload']
    assert not list(tmp_path.glob('*.damaged-*'))


@pytest.mark.parametrize('fails', ['archive', 'rewrite'])
def test_damaged_outbox_stays_untouched_when_healing_fails(tmp_path, monkeypatch, fails):
    from tools import skill_review_delivery as delivery
    from tools import skill_review_trigger as trigger
    path = tmp_path / 'outbox.jsonl'
    raw = _torn_outbox(path)
    cfg = {'enabled': True, 'dry_run': False, 'outbox_path': str(path)}
    carded = []
    monkeypatch.setattr(trigger, 'create_card', lambda row, cfg: (carded.append(row), ('card', True))[1])

    replace = trigger.os.replace

    def full(src, dst, **kwargs):
        if (Path(dst) == path) == (fails == 'rewrite'):
            raise OSError('disk full')
        return replace(src, dst, **kwargs)
    with monkeypatch.context() as broken:
        broken.setattr(trigger.os, 'replace', full)
        with pytest.raises(OSError):
            delivery.drain(cfg)
    assert path.read_bytes() == raw and not carded
    assert [kept.read_bytes() for kept in tmp_path.glob('outbox.jsonl.damaged-*')] == ([raw] if fails == 'rewrite' else [])

    assert delivery.drain(cfg)['created'] == 2
    kept, = tmp_path.glob('outbox.jsonl.damaged-*')
    assert kept.read_bytes() == raw
