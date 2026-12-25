"""Grouped intake preserves distinct evidence and concurrent capture survives draining."""
import json
import threading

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
        return {'dedup_key': key, 'ts': '2026-10-07T00:00:00+00:00', 'status': 'pending', 'payload': {}}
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
    return {'dedup_key': key, 'ts': '2026-10-07T00:00:00+00:00', 'status': status, 'payload': {}, **extra}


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
    assert trigger.outbox_status(cfg)['pending'] == 2
    assert path.read_bytes() == raw, 'a status read changes nothing'

    assert trigger.drain_outbox(cfg) == {'created': 2, 'deduped': 0, 'failed': 0}

    rows = [json.loads(line) for line in path.read_text(encoding='utf-8-sig').split('\n') if line]
    assert [(r['dedup_key'], r['status']) for r in rows] == [('first', 'done'), ('second', 'done')]
    kept, = tmp_path.glob('outbox.jsonl.damaged-*')
    assert kept.read_bytes() == raw and kept.name in caplog.text
    assert trigger._outbox_upsert(_row('third'), {**cfg, 'automatic_delivery': False})
    assert len(list(tmp_path.glob('outbox.jsonl.damaged-*'))) == 1


def test_damaged_outbox_stays_untouched_when_it_cannot_be_kept(tmp_path, monkeypatch):
    from tools import skill_review_delivery as delivery
    path = tmp_path / 'outbox.jsonl'
    raw = _torn_outbox(path)

    def full(*args, **kwargs):
        raise OSError('disk full')
    monkeypatch.setattr(delivery, 'atomic_write_bytes', full)
    with pytest.raises(OSError, match='disk full'):
        delivery.drain({'enabled': True, 'dry_run': False, 'outbox_path': str(path)})
    assert path.read_bytes() == raw
