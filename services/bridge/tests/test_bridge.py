import hashlib
import hmac
import json
import os
import secrets
import time
from datetime import timedelta
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError
from priyo_bridge.db import InboxEvent, Operation, TicketProjection, utcnow
from priyo_bridge.events import normalize
from priyo_bridge.worker import claim, fail, project, run_once
from priyo_bridge.migrate import migrate


def payload(stamp='2026-11-25T12:00:00Z', state=2):
    return {'ticket': {'id': 42, 'updated_at': stamp, 'state_id': state, 'group_id': 1, 'owner_id': 3, 'title': 'Sensitive customer subject'}, 'article': {'body': 'A private bank account number', 'internal': True}, 'user': {'email': 'private@example.com'}}


def send(client, config, data=None, raw=None):
    raw = raw if raw is not None else json.dumps(data or payload()).encode()
    signature = 'sha256=' + hmac.new(config.webhook_secret.get_secret_value().encode(), raw, hashlib.sha256).hexdigest()
    return client.post('/webhooks/zammad', content=raw, headers={'X-Hub-Signature-256': signature, 'Content-Type': 'application/json'})


def ops(config):
    return {'Authorization': 'Bearer ' + config.operator_token.get_secret_value()}


def test_health_and_explicit_migration(system):
    client, _, engine, _ = system
    assert client.get('/health/live').status_code == 200
    # Revision 11 (Wave 1): token scopes/expiry, ticket recycle bin,
    # plain Pending and Urgent priority.
    assert client.get('/health/ready').json()['schema_revision'] == 11
    migrate(engine)  # Repeating migration preserves the existing data.
    ready = client.get('/health/ready')
    assert ready.status_code == 200 and ready.json()['schema_revision'] == 11


def test_signature_required_and_tampering_rejected(system):
    client, config, _, sessions = system
    assert client.post('/webhooks/zammad', json=payload()).status_code == 401
    raw = json.dumps(payload()).encode()
    signature = 'sha256=' + hmac.new(config.webhook_secret.get_secret_value().encode(), raw, hashlib.sha256).hexdigest()
    assert client.post('/webhooks/zammad', content=raw + b' ', headers={'X-Hub-Signature-256': signature}).status_code == 401
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(InboxEvent)) == 0


def test_sha1_alone_rejected(system):
    client, config, *_ = system
    raw = json.dumps(payload()).encode()
    sha1 = 'sha1=' + hmac.new(config.webhook_secret.get_secret_value().encode(), raw, hashlib.sha1).hexdigest()
    assert client.post('/webhooks/zammad', content=raw, headers={'X-Hub-Signature': sha1}).status_code == 401


def test_ingress_is_durable_deduplicated_and_minimizes_private_data(system):
    client, config, _, sessions = system
    first = send(client, config)
    second = send(client, config)
    assert first.status_code == second.status_code == 202
    assert first.json()['duplicate'] is False
    assert second.json()['duplicate'] is True
    assert first.json()['event_id'] == second.json()['event_id']
    with sessions() as db:
        rows = list(db.scalars(select(InboxEvent)))
        assert len(rows) == 1
        assert rows[0].metadata_json == {'id': 42, 'updated_at': '2026-11-25T12:00:00.000000+00:00', 'state_id': 2, 'group_id': 1, 'owner_id': 3}
        assert 'private' not in json.dumps(rows[0].metadata_json)


def test_same_event_different_json_order_or_timezone_is_deduplicated(system):
    client, config, *_ = system
    first = send(client, config)
    data = payload('2026-11-25T18:00:00+06:00')
    data['user']['email'] = 'changed@example.com'
    second = send(client, config, raw=json.dumps(data, sort_keys=True, indent=2).encode())
    assert second.json()['event_id'] == first.json()['event_id']
    assert second.json()['duplicate'] is True


@pytest.mark.parametrize('data', [{}, [], {'ticket': {'id': -1, 'updated_at': 'invalid'}}, {'ticket': {'id': 42, 'updated_at': '2026-11-25T12:00:00'}}, {'ticket': {'id': '42', 'updated_at': '2026-11-25T12:00:00Z'}}])
def test_invalid_payloads_do_not_enter_queue(system, data):
    client, config, *_ = system
    assert send(client, config, raw=json.dumps(data).encode()).status_code == 422


def test_invalid_json_and_oversize_body(system):
    client, config, *_ = system
    assert send(client, config, raw=b'{').status_code == 422
    assert client.post('/webhooks/zammad', content=b'x' * (config.max_body_bytes + 1)).status_code == 413


def test_worker_processes_transactionally_and_does_not_reprocess(system):
    client, config, _, sessions = system
    response = send(client, config)
    assert run_once(sessions, config)
    assert not run_once(sessions, config)
    with sessions() as db:
        assert db.get(TicketProjection, 42).state_id == 2
        assert db.get(InboxEvent, response.json()['event_id']).status == 'processed'


def test_out_of_order_events_cannot_regress_projection(system):
    client, config, _, sessions = system
    send(client, config, payload('2026-11-25T14:00:00Z', 4))
    send(client, config, payload('2026-11-25T12:00:00Z', 2))
    assert run_once(sessions, config) and run_once(sessions, config)
    with sessions() as db:
        assert db.get(TicketProjection, 42).state_id == 4


def test_expired_claim_recovered_and_stale_owner_cannot_commit(system):
    client, config, _, sessions = system
    send(client, config)
    event_id, old_owner = claim(sessions, config)
    assert claim(sessions, config) is None
    with sessions.begin() as db:
        db.get(InboxEvent, event_id).lease_until = utcnow() - timedelta(seconds=1)
    recovered_id, new_owner = claim(sessions, config)
    assert recovered_id == event_id and new_owner != old_owner
    assert not project(sessions, event_id, old_owner)
    assert project(sessions, event_id, new_owner)


def test_exhausted_crashed_job_becomes_dead(system):
    client, config, _, sessions = system
    result = send(client, config)
    with sessions.begin() as db:
        event = db.get(InboxEvent, result.json()['event_id'])
        event.status, event.attempts, event.lease_until = 'processing', config.max_attempts, utcnow() - timedelta(seconds=1)
    assert claim(sessions, config) is None
    with sessions() as db:
        assert db.get(InboxEvent, result.json()['event_id']).status == 'dead'


def test_failed_job_backoff_and_terminal_attempt(system):
    client, config, _, sessions = system
    send(client, config)
    event_id, owner = claim(sessions, config)
    fail(sessions, config, event_id, owner)
    assert claim(sessions, config) is None
    with sessions.begin() as db:
        event = db.get(InboxEvent, event_id)
        assert event.error_code == 'projection_failed'
        event.attempts = config.max_attempts - 1
        event.available_at = utcnow() - timedelta(seconds=1)
    event_id, owner = claim(sessions, config)
    fail(sessions, config, event_id, owner)
    with sessions() as db:
        assert db.get(InboxEvent, event_id).status == 'dead'


def test_ops_require_authentication_and_replay_is_audited(system):
    client, config, _, sessions = system
    event_id = send(client, config).json()['event_id']
    for route in ('/ops/queue', '/ops/events'):
        assert client.get(route).status_code == 401
        assert client.get(route, headers={'Authorization': 'Bearer wrong'}).status_code == 401
    assert client.post(f'/ops/events/{event_id}/replay').status_code == 401
    assert client.post(f'/ops/events/{event_id}/replay', headers=ops(config)).status_code == 409
    run_once(sessions, config)
    assert client.post(f'/ops/events/{event_id}/replay', headers=ops(config)).status_code == 200
    assert run_once(sessions, config)
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(Operation)) == 1
        assert db.scalar(select(func.count()).select_from(TicketProjection)) == 1
    assert client.get('/ops/queue', headers=ops(config)).json()['counts'] == {'processed': 1}
    assert client.get('/ops/events?limit=100000', headers=ops(config)).status_code == 422


def test_no_cache_on_private_endpoints(system):
    client, config, *_ = system
    assert client.get('/ops/queue', headers=ops(config)).headers['cache-control'] == 'no-store'
    assert client.get('/openapi.json').json()['info']['title'] == 'Priyo CX Bridge'


def test_connect_merges_url_options_instead_of_replacing_them():
    """connect() must keep libpq options already on the URL (the test
    fixture's -csearch_path=<per-test schema>) and add its lock/statement
    timeouts alongside them. A bare replacement silently dropped the
    search_path, so every Postgres test shared one public schema and saw
    other tests' rows (increment 14 regression; CI child pytest failed
    100/708 while SQLite passed)."""
    from unittest import mock
    import psycopg
    from priyo_bridge.db import connect
    with mock.patch.object(psycopg, 'connect') as mocked:
        mocked.return_value = mock.MagicMock()
        engine, _ = connect('postgresql+psycopg://u:p@127.0.0.1/db?options=-csearch_path%3Dpriyo_test_abc')
        try:
            engine.connect()
        except Exception:
            pass  # The mocked connection is not usable; only the call args matter.
        options = mocked.call_args.kwargs['options']
        assert '-csearch_path=priyo_test_abc' in options
        assert '-c lock_timeout=30s' in options
        assert '-c statement_timeout=120s' in options
        engine.dispose()
    with mock.patch.object(psycopg, 'connect') as mocked:
        mocked.return_value = mock.MagicMock()
        engine, _ = connect('postgresql+psycopg://u:p@127.0.0.1/db')
        try:
            engine.connect()
        except Exception:
            pass
        assert mocked.call_args.kwargs['options'] == '-c lock_timeout=30s -c statement_timeout=120s'
        engine.dispose()


def test_postgres_admin_drop_schema_fails_fast_on_leaked_transaction():
    """A leaked open transaction must fail teardown fast, never hang CI.

    Regression for CI run 3 (PR #6): the teardown DROP SCHEMA CASCADE
    waited forever on a leaked AccessShareLock because the admin
    engine had no lock_timeout — the run stalled 8+ min at 83% in the
    teardown of test_ingress_media_blocked_is_quarantined_and_never_
    delivered. This proves the admin-engine helper bounds the drop:
    with a leaked transaction holding a lock on a table in the
    schema, the drop raises within seconds instead of blocking.
    """
    url = os.environ.get('PRIYO_TEST_DATABASE_URL', '')
    if not url.startswith('postgresql'):
        pytest.skip('Postgres-only regression test')
    from conftest import _postgres_admin_engine
    schema = 'priyo_test_leak_' + secrets.token_hex(6)
    admin = _postgres_admin_engine(url, lock_timeout_seconds=2)
    blocker = _postgres_admin_engine(url, lock_timeout_seconds=0)
    try:
        with admin.begin() as db:
            db.execute(text(f'CREATE SCHEMA {schema}'))
            db.execute(text(f'CREATE TABLE {schema}.t (id integer)'))
        conn = blocker.connect()
        txn = conn.begin()
        conn.execute(text(f'SELECT * FROM {schema}.t'))  # AccessShareLock, txn open
        try:
            start = time.monotonic()
            with pytest.raises(OperationalError):
                with admin.begin() as db:
                    db.execute(text(f'DROP SCHEMA {schema} CASCADE'))
            assert time.monotonic() - start < 10
        finally:
            txn.rollback()
            conn.close()
            with admin.begin() as db:
                db.execute(text(f'DROP SCHEMA IF EXISTS {schema} CASCADE'))
    finally:
        admin.dispose()
        blocker.dispose()
