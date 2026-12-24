"""Phase 0 of the lightweight core (docs/LIGHTWEIGHT_CORE_PLAN.md).

* Every Zammad call in the bridge source is in the core.calls catalogue,
  so no new Zammad dependency slips in unnoticed.
* BRIDGE_CORE_BACKEND=local answers Zammad calls in-process: listed but
  unbuilt calls are 501, unknown calls 404, and nothing reaches the network.
* BRIDGE_FROZEN_MODULES switches modules off without touching their code.
* Revision 7 creates the core tables and upgrades a revision-6 database.
"""
import re
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import inspect, text

from priyo_bridge.api import create_app
from priyo_bridge.core.calls import CALLS
from priyo_bridge.core.transport import coverage, local_transport, resolve
from priyo_bridge.db import connect
from priyo_bridge.migrate import REVISION, migrate

from test_core_accounts import core  # noqa: F401  (fixture)
from priyo_bridge.settings import Settings

PACKAGE = Path(__file__).resolve().parent.parent / 'priyo_bridge'
CALL = re.compile(r"client\.(get|post|put|patch|delete)\(\s*f?(['\"])(/[^'\"]*)\2")
STREAM = re.compile(r"client\.stream\(\s*'(GET|POST)',\s*f?(['\"])(/[^'\"]*)\2")


def _source_calls():
    found = set()
    for path in PACKAGE.rglob('*.py'):
        if 'core' in path.relative_to(PACKAGE).parts or path.name == 'preview.py':
            continue
        source = path.read_text(encoding='utf-8')
        for method, _, url in CALL.findall(source) + STREAM.findall(source):
            # f-string placeholders stand for ids; give them a sample value.
            url = re.sub(r'\{[^}]*\}', '1', url)
            if url == '/api/v1/':
                continue  # '/api/v1/' + a name built at run time: listed in test_dynamic_calls_are_catalogued
            if url.endswith('/') and url.startswith('/api/v1/') and url != '/api/v1/':  # '/api/v1/' + name: dynamic test
                url += '1'  # '/api/v1/groups/' + str(id): the literal is a prefix for an id
            found.add((method.upper(), url, path.name))
    return found


def test_every_zammad_call_in_the_bridge_is_catalogued():
    calls = _source_calls()
    assert len(calls) > 30  # the scan really sees the bridge
    missing = sorted(f'{method} {url} ({name})' for method, url, name in calls if resolve(method, url) is None)
    assert not missing, 'Add these to priyo_bridge/core/calls.py: ' + ', '.join(missing)


def test_catalogue_has_no_duplicates_and_valid_phases():
    keys = [(method, pattern) for method, pattern, _ in CALLS]
    assert len(keys) == len(set(keys))
    assert {phase for _, _, phase in CALLS} <= {1, 2, 3, 4}


def test_dynamic_calls_are_catalogued():
    # Calls whose path is built at run time, which the source scan cannot see.
    for method, url in [('GET', '/api/v1/ticket_priorities'), ('GET', '/api/v1/tickets'), ('GET', '/help/en-us/1/2')]:
        assert resolve(method, url) is not None, url


def test_local_transport_answers_in_process():
    with httpx.Client(base_url='http://core.invalid', transport=local_transport(app=None)) as client:
        assert client.get('/api/v1/not_a_zammad_call').status_code == 404
    # Every Zammad call the bridge makes is answered by the local core (Phase 4).
    assert coverage() == {'built': len(CALLS), 'total': len(CALLS)}


@pytest.fixture
def local_system(tmp_path):
    config = Settings(database_url=f'sqlite:///{tmp_path}/core.db', webhook_secret='w' * 48, operator_token='o' * 48,
                      core_backend='local', frozen_modules=['gamification'])
    engine, sessions = connect(config.database_url.get_secret_value())
    migrate(engine)
    with TestClient(create_app(config, engine, sessions)) as client:
        yield client, engine
    engine.dispose()


def test_local_backend_never_reaches_zammad(local_system):
    client, _ = local_system
    ready = client.get('/health/ready').json()
    assert ready['core_backend'] == 'local' and ready['schema_revision'] == REVISION
    # Sign-in is not built yet (phase 1): the desk refuses cleanly instead of calling Zammad.
    response = client.get('/cx/workspace', headers={'cookie': 'session=x'})
    assert response.status_code in (401, 403, 404, 503)


def test_frozen_module_routes_are_gone(local_system, system):
    frozen, _ = local_system
    assert frozen.get('/cx/desk/gamification/leaderboard').status_code == 404
    normal = system[0]
    assert normal.get('/cx/desk/gamification/leaderboard').status_code != 404


@pytest.mark.parametrize('names', [['no_such_module'], ['workspace'], ['../api']])
def test_freeze_rejects_unknown_and_core_modules(names):
    with pytest.raises(ValidationError):
        Settings(database_url='sqlite://', webhook_secret='w' * 48, operator_token='o' * 48, frozen_modules=names)


def test_revision_7_creates_core_tables_and_upgrades_revision_6(tmp_path):
    engine, _ = connect(f'sqlite:///{tmp_path}/up.db')
    migrate(engine)
    with engine.begin() as db:
        db.execute(text('UPDATE schema_revision SET version = 6'))
        db.execute(text('DROP TABLE core_jobs'))
    migrate(engine)
    tables = set(inspect(engine).get_table_names())
    assert {'core_users', 'core_tickets', 'core_messages', 'core_outbox', 'core_jobs', 'core_sessions'} <= tables
    with engine.connect() as db:
        assert list(db.execute(text('SELECT version FROM schema_revision')).scalars()) == [REVISION]
    engine.dispose()


def test_revision_8_adds_channel_tables_and_columns_to_a_revision_7_database(tmp_path):
    engine, _ = connect(f'sqlite:///{tmp_path}/up7.db')
    migrate(engine)
    with engine.begin() as db:  # make it look like the revision-7 database in production
        db.execute(text('UPDATE schema_revision SET version = 7'))
        db.execute(text("INSERT INTO core_outbox (request_id, purpose, recipient, payload, state, attempts, next_attempt_at, last_error, created_at) "
                        "VALUES ('old', 'notification', 'a@example.invalid', '{}', 'sent', 1, '2026-12-15', '', '2026-12-15')"))
        for table, column in (('core_outbox', 'channel'), ('core_mail_accounts', 'smtp_username'), ('core_mail_accounts', 'smtp_secret')):
            db.execute(text(f'ALTER TABLE {table} DROP COLUMN {column}'))
        for table in ('core_channel_events', 'core_channel_contacts', 'core_channel_accounts'):
            db.execute(text(f'DROP TABLE {table}'))
    migrate(engine)
    migrate(engine)  # running it again changes nothing
    assert {'core_channel_accounts', 'core_channel_contacts', 'core_channel_events'} <= set(inspect(engine).get_table_names())
    assert {'smtp_username', 'smtp_secret'} <= {c['name'] for c in inspect(engine).get_columns('core_mail_accounts')}
    with engine.connect() as db:
        assert list(db.execute(text("SELECT channel FROM core_outbox WHERE request_id = 'old'")).scalars()) == ['email']
        assert list(db.execute(text('SELECT version FROM schema_revision')).scalars()) == [REVISION]
    engine.dispose()


def test_revision_9_adds_the_import_tables_to_a_revision_8_database(tmp_path):
    engine, _ = connect(f'sqlite:///{tmp_path}/up8.db')
    migrate(engine)
    with engine.begin() as db:  # the revision-8 database in production
        db.execute(text('UPDATE schema_revision SET version = 8'))
        for table in ('core_import_links', 'core_import_sources'):
            db.execute(text(f'DROP TABLE {table}'))
    migrate(engine)
    migrate(engine)
    assert {'core_import_sources', 'core_import_links'} <= set(inspect(engine).get_table_names())
    with engine.connect() as db:
        assert list(db.execute(text('SELECT version FROM schema_revision')).scalars()) == [REVISION]
    engine.dispose()


def test_revision_10_lets_a_revision_9_database_hold_api_channels(core):
    """A revision-9 database upgrades through 10 (API channels) to the
    current revision 11 (token scopes/expiry, recycle bin, Pending/Urgent).
    On PostgreSQL the old checks are replaced; on SQLite only the revision
    and added columns move (preview data)."""
    from priyo_bridge.migrate import widen_channel_kinds
    client, sessions = core
    engine = sessions.kw['bind']
    with engine.begin() as db:  # the revision-9 database in production
        db.execute(text('UPDATE schema_revision SET version = 9'))
        # Revision-11 columns did not exist yet (deleted_by_id is an FK
        # column SQLite cannot drop; it is asserted present after upgrade).
        for table, column in (('core_api_tokens', 'scopes'), ('core_api_tokens', 'expires_at'),
                              ('core_tickets', 'deleted_at')):
            db.execute(text(f'ALTER TABLE {table} DROP COLUMN {column}'))
        if engine.dialect.name == 'postgresql':
            db.execute(text('ALTER TABLE core_channel_accounts DROP CONSTRAINT ck_core_channel_kind'))
            db.execute(text("ALTER TABLE core_channel_accounts ADD CONSTRAINT ck_core_channel_kind "
                            "CHECK (channel IN ('whatsapp', 'messenger', 'instagram', 'telegram'))"))
    migrate(engine)
    migrate(engine)  # idempotent: a second run changes nothing
    assert {'scopes', 'expires_at'} <= {c['name'] for c in inspect(engine).get_columns('core_api_tokens')}
    assert {'deleted_at', 'deleted_by_id'} <= {c['name'] for c in inspect(engine).get_columns('core_tickets')}
    with engine.begin() as db:
        assert list(db.execute(text('SELECT version FROM schema_revision')).scalars()) == [REVISION] == [11]
        assert widen_channel_kinds(db, engine.dialect.name) is False  # already wide: nothing to do
        db.execute(text("INSERT INTO core_channel_accounts (channel, name, group_id, settings, webhook_key, active, last_error, last_check, "
                        "created_at, updated_at) VALUES ('api', 'Shop app', 1, '{}', 'k-api-test', false, '', '{}', '2026-12-20', '2026-12-20')"))
