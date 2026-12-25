"""Cross-process outbox transactions, grouped cards and bounded background delivery."""
import hashlib
import json
import logging
import threading
import time
from pathlib import Path
from datetime import UTC, datetime
from agent.memory_provider import spawn_context_thread
from hermes_constants import hermes_home_key
from tools import skill_review_trigger as trigger
from tools.skill_usage import skill_file_lock
from utils import atomic_write_bytes

logger = logging.getLogger(__name__)
_workers = {}
_workers_lock = threading.Lock()


def transaction(cfg):
    return skill_file_lock(Path(str(trigger.outbox_path(cfg)) + '.lock'))


def parse_outbox(raw):
    """``(rows, damaged line count)`` for the bytes of an outbox. A usable row is an object with a
    dedup_key and a status; anything else is damage (a torn copy, another file's bytes)."""
    rows, damaged = [], 0
    for line in raw.removeprefix(b'\xef\xbb\xbf').split(b'\n'):
        if not line.strip():
            continue
        try:
            row = json.loads(line.decode('utf-8'))
        except ValueError:
            row = None
        if isinstance(row, dict) and row.get('dedup_key') and row.get('status'):
            rows.append(row)
        else:
            damaged += 1
    return rows, damaged


def read_checked(cfg):
    """Rows of the outbox; the caller holds the transaction. A damaged file is kept whole beside the
    outbox before the usable rows replace it, so one bad line cannot stop every later review."""
    path = trigger.outbox_path(cfg)
    if not path.exists():
        return []
    raw = path.read_bytes()
    rows, damaged = parse_outbox(raw)
    if damaged:
        kept = path.with_name(f'{path.name}.damaged-{hashlib.sha256(raw).hexdigest()[:12]}')
        atomic_write_bytes(kept, raw)
        if not trigger._write_outbox(rows, cfg):
            raise OSError(f'outbox {path} is damaged and could not be rewritten')
        logger.warning('Skill review outbox had %d damaged line(s); kept the file as %s and went on with %d row(s)',
                       damaged, kept, len(rows))
    return rows


def _board_task(conn, task_id):
    row = conn.execute('SELECT id,status,completed_at FROM tasks WHERE id=?', (task_id,)).fetchone()
    return {'id': row['id'], 'status': row['status'], 'completed_at': row['completed_at']} if row else None


def _recurrence_epoch(record, prior, cfg):
    """Spec 5.4 at the outbox layer. A done row's key may re-fire as a NEW
    (epoch-salted) record only when the reviewing card is terminal AND this
    capture postdates the card's completed_at. Anything else is a retry.
    Returns the epoch salt for a genuine recurrence, else None. Board trouble
    resolves to None (merge as retry): a duplicate key is never appended on
    the basis of an unreadable board."""
    conn = None
    try:
        conn = trigger._kanban_conn(cfg.get('board'))
        tasks = []
        if prior.get('task_id'):
            row = _board_task(conn, prior['task_id'])
            if row:
                tasks = [row]
        if not tasks:  # no resolvable card link: fall back to the idempotency scan
            tasks = trigger._tasks_for_base(conn, record['dedup_key'])
        if not tasks:
            return None
        if any(t['status'] not in ('done', 'archived') for t in tasks):
            return None  # card still open: dedupe onto it
        terminal = sorted((t for t in tasks if t.get('completed_at') is not None),
                          key=lambda t: t['completed_at'])
        if not terminal:
            return None
        newest = terminal[-1]
        try:
            if trigger._iso_to_epoch(record.get('ts') or '') <= int(newest['completed_at']):
                return None  # capture predates the close: still a retry
        except (ValueError, TypeError):  # unparseable ts: treat as a retry rather than duplicating
            return None
        return str(newest['id'])
    except Exception:
        logger.warning('skill_review_delivery: epoch resolution unavailable; merging as retry', exc_info=True)
        return None
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:  # health: allow BLE001, S110 -- close() in a finally; a close failure must not mask the result
                pass


def _merge_record(record, rows, cfg):
    """Exactly one outbox row per dedup_key (spec 5.2/5.4). A matching row is
    updated in place -- retries land in its attempts list -- and only a genuine
    recurrence appends, under an epoch-salted key, so no dedup_key ever appears
    twice unsalted."""
    key = record['dedup_key']
    for index, prior in enumerate(rows):
        if prior.get('dedup_key') != key:
            continue
        if prior.get('status') == 'failed':
            # A failed row keeps its evidence and re-pends so drain retries it;
            # appending a duplicate key here would strand both rows.
            prior.setdefault('attempts', []).append(
                {k: v for k, v in record.items() if k != 'attempts'})
            if record.get('status') == 'pending':
                prior['status'] = 'pending'
            rows[index] = prior
            return
        if prior.get('status') not in ('pending', 'dry-run'):
            epoch = _recurrence_epoch(record, prior, cfg)
            if epoch is None:
                # Retry of a carded change: merge the evidence here, then
                # re-pend so drain's dedupe path annotates the existing card
                # (spec 5.3 match branch) instead of us appending a duplicate.
                prior.setdefault('attempts', []).append(
                    {k: v for k, v in record.items() if k != 'attempts'})
                if record.get('status') == 'pending':
                    prior['status'] = 'pending'
                rows[index] = prior
                return
            # Genuine recurrence: re-fire under the epoch salt and rescan the
            # whole file, since the salted row may sit anywhere in it.
            record = {**record, 'dedup_key': f"{key}:{epoch}"}
            return _merge_record(record, rows, cfg)
        # Keep the originating session and full first event stable. Retries
        # are additional evidence, including retries from worker sessions.
        prior.setdefault('attempts', []).append({k: v for k, v in record.items() if k != 'attempts'})
        if prior['status'] == 'dry-run' and record['status'] == 'pending':
            # A fresh capture after arming promotes this logical change.
            # Existing shadow records are never bulk-promoted on activation.
            prior['status'] = 'pending'
        rows[index] = prior
        return
    rows.append(record)


def upsert(record, cfg):
    with transaction(cfg):
        rows = read_checked(cfg)
        _merge_record(record, rows, cfg)
        okay = trigger._write_outbox(rows, cfg)
    if okay and cfg.get('automatic_delivery') and trigger.trigger_armed(cfg):
        schedule(cfg)
    return okay


def change_key(payload):
    return hashlib.sha256('\n'.join(str(payload.get(key, '')) for key in ('skill_id', 'before_digest', 'after_digest')).encode()).hexdigest()


def create_grouped(record, cfg):
    payload = record['payload']
    if cfg.get('dry_run'):
        return None, True
    conn = trigger._kanban_conn(cfg.get('board'))
    try:
        conn.execute('CREATE TABLE IF NOT EXISTS fallback_review_links (change_key TEXT PRIMARY KEY, task_id TEXT NOT NULL)')
        conn.commit()
        logical = change_key(payload)
        previous = conn.execute('SELECT t.id,t.status,t.completed_at FROM fallback_review_links l JOIN tasks t ON t.id=l.task_id WHERE l.change_key=?', (logical,)).fetchone()
        if previous and (previous['status'] not in ('done', 'archived') or
            (previous['completed_at'] is not None and trigger._iso_to_epoch(record['ts']) <= previous['completed_at'])):
            # A merged row's occurrences are commented by drain's attempt loop;
            # only an attempt-less record needs its comment here.
            if not record.get('attempts'):
                trigger._append_redundant_comment(conn, previous['id'], record)
            conn.commit()
            return previous['id'], False
        session_id = payload.get('session_id')
        grouped = dict(record)
        if session_id:
            grouped['card_key'] = 'fallback-skill-review:session:v1:' + hashlib.sha256(
                (payload['skill_id'] + '\n' + session_id).encode()).hexdigest()[:32]
        task_id, created = trigger._create_ungrouped_card(grouped, cfg)
        if task_id:
            conn.execute('INSERT INTO fallback_review_links VALUES(?,?) ON CONFLICT(change_key) DO UPDATE SET task_id=excluded.task_id', (logical, task_id))
            conn.commit()
        return task_id, created
    finally:
        conn.close()


def correlate_landed(record, cfg):
    """An approved landing annotates an existing review; it never creates one."""
    conn = trigger._kanban_conn(cfg.get('board'))
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fallback_review_links'").fetchone():
            return None
        row = conn.execute('SELECT task_id FROM fallback_review_links WHERE change_key=?',
                           (change_key(record['payload']),)).fetchone()
        if row:
            trigger._append_redundant_comment(conn, row['task_id'], record)
            conn.commit()
            return row['task_id']
        return None
    finally:
        conn.close()


def drain(cfg, limit=None):
    stats = {'created': 0, 'deduped': 0, 'failed': 0}
    if not trigger.trigger_armed(cfg):
        return stats
    # Hold the same cross-process lock as capture across read/update/replace. A new
    # proposal cannot be overwritten by the consumer's older snapshot.
    with transaction(cfg):
        rows = read_checked(cfg)
        processed = 0
        for row in rows:
            if row['status'] != 'pending' or (limit is not None and processed >= limit):
                continue
            processed += 1
            if row.get('source') == 'landed_correlation':
                try:
                    row.update(status='done', task_id=correlate_landed(row, cfg))
                    stats['deduped'] += bool(row['task_id'])
                except Exception:  # health: allow BLE001 -- per-row best-effort drain; the failure is counted, not raised
                    stats['failed'] += 1
                continue
            task_id, created = trigger.create_card(row, cfg)
            if task_id:
                for attempt in row.get('attempts', []):
                    conn = trigger._kanban_conn(cfg.get('board'))
                    try:
                        trigger._append_redundant_comment(conn, task_id, attempt)
                        conn.commit()
                    finally:
                        conn.close()
                row.update(status='done', task_id=task_id)
                stats['created' if created else 'deduped'] += 1
            else:
                stats['failed'] += 1
        if not trigger._write_outbox(rows, cfg):
            stats['failed'] += 1
    return stats


def backfill_resolutions(cfg):
    """Automatic resolution write-back (t_36e0cb4c, spec 5.3 companion).

    A done row whose reviewing card reached a terminal state gets a resolution
    marker naming that card, so 'done' has one meaning instead of two. A
    closing card may still write a richer voluntary resolution (outcome
    APPLIED/DECLINED, ledger_entry_id list); backfill never overwrites an
    existing resolution object. Best-effort: board or outbox trouble logs and
    returns what was filled so far."""

    filled = 0
    with transaction(cfg):
        rows = read_checked(cfg)
        conn = None
        try:
            for row in rows:
                if row.get('status') != 'done' or row.get('resolution') or not row.get('task_id'):
                    continue
                if conn is None:
                    conn = trigger._kanban_conn(cfg.get('board'))
                task = _board_task(conn, row['task_id'])
                if not task or task['status'] not in ('done', 'archived') or task['completed_at'] is None:
                    continue
                row['resolution'] = {
                    'outcome': 'card_done',
                    'resolved_by_task': task['id'],
                    'resolved_ts': datetime.fromtimestamp(int(task['completed_at']), tz=UTC).isoformat(),
                    'automatic': True,
                }
                filled += 1
            if filled:
                trigger._write_outbox(rows, cfg)
        except Exception:
            logger.warning('skill_review_delivery: resolution backfill failed', exc_info=True)
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:  # health: allow BLE001, S110 -- close() in a finally; a close failure must not mask the result
                    pass
    return filled


def service(cfg=None):
    cfg = cfg or trigger.load_trigger_config()
    if not trigger.trigger_enabled(cfg):
        return {'disarmed': True}
    replay = trigger.reconcile(cfg)
    delivery = drain(cfg, limit=10)
    return {'reconcile': replay, 'delivery': delivery,
            'resolutions_backfilled': backfill_resolutions(cfg),
            'outbox': trigger.outbox_status(cfg)}


def schedule(cfg):
    home = hermes_home_key()
    with _workers_lock:
        if home in _workers and _workers[home].is_alive():
            return
        def run():
            try:
                for delay in (0, 1, 2, 4, 8, 16):
                    if delay:
                        time.sleep(delay)
                    status = service(cfg)
                    if not status.get('outbox', {}).get('pending', 0):
                        return
            except Exception:
                logger.warning('Skill review delivery failed; durable events await next service pass', exc_info=True)
        worker = spawn_context_thread(run, name='skill-review-delivery')
        _workers[home] = worker
        worker.start()
