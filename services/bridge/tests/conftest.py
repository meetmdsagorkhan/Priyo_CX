import os
import secrets
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from fastapi.testclient import TestClient
from priyo_bridge.api import create_app
from priyo_bridge.db import connect
from priyo_bridge.migrate import migrate
from priyo_bridge.settings import Settings


@pytest.fixture
def system(tmp_path):
    url = os.environ.get('PRIYO_TEST_DATABASE_URL', f'sqlite:///{tmp_path}/bridge.db')
    admin_engine, schema = None, None
    if url.startswith('postgresql'):
        schema = 'priyo_test_' + secrets.token_hex(10)
        admin_engine = create_engine(url)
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
