import os
import secrets
import pytest

# Background ticks run explicitly in the tests that check them, never on a timer.
os.environ.setdefault('BRIDGE_BACKGROUND_WORK', 'false')
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from fastapi.testclient import TestClient
from priyo_bridge.api import create_app
from priyo_bridge.db import connect
from priyo_bridge.migrate import migrate
from priyo_bridge.settings import Settings
from priyo_bridge import native as native_module


@pytest.fixture(autouse=True)
def _no_session_cache(monkeypatch):
    # Tests change an account's roles between requests under one cookie; the verified-session cache would hide that.
    # test_session_cache.py switches it back on.
    monkeypatch.setattr(native_module, 'SESSION_CACHE_SECONDS', 0)
    native_module.forget_sessions()
    yield
    native_module.forget_sessions()


def _postgres_admin_engine(url, lock_timeout_seconds=30):
    """Engine for per-test schema management (CREATE/DROP SCHEMA).

    The teardown DROP SCHEMA CASCADE must never wait forever: a test
    that leaks an open transaction (e.g. a session read after its
    ``with`` block closed) holds an AccessShareLock on a table in the
    schema, and without lock_timeout the drop blocks indefinitely and
    the whole CI step hangs until the outer timeout kills it — that is
    what killed CI run 3 on PR #6 (stuck 8+ min at 83% in the teardown
    of test_ingress_media_blocked_is_quarantined_and_never_delivered).
    With lock_timeout the teardown fails fast with a clear error
    instead of hanging the run.
    """
    return create_engine(
        url, connect_args={'options': f'-c lock_timeout={lock_timeout_seconds}s'})


@pytest.fixture
def system(tmp_path):
    url = os.environ.get('PRIYO_TEST_DATABASE_URL', f'sqlite:///{tmp_path}/bridge.db')
    admin_engine, schema = None, None
    if url.startswith('postgresql'):
        schema = 'priyo_test_' + secrets.token_hex(10)
        admin_engine = _postgres_admin_engine(url)
        with admin_engine.begin() as db:
            db.execute(text(f'CREATE SCHEMA {schema}'))
        url = make_url(url).update_query_dict({'options': f'-csearch_path={schema}'}).render_as_string(hide_password=False)
    config = Settings(database_url=url, webhook_secret='w' * 48, operator_token='o' * 48)
    engine, sessions = connect(config.database_url.get_secret_value())
    migrate(engine)
    with TestClient(create_app(config, engine, sessions)) as client:
        yield client, config, engine, sessions
    engine.dispose()
    if admin_engine:
        with admin_engine.begin() as db:
            db.execute(text(f'DROP SCHEMA {schema} CASCADE'))
        admin_engine.dispose()
