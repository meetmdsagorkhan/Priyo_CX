"""Vercel preview mode: the real bridge serves the sample workspace
in-process, with no Zammad and no managed database.

Covers the fix for the Vercel dev deployment failing to start
(Settings validation: database_url / webhook_secret / operator_token
missing) and the sign-in gate never opening (no /cx/preview/session
route and no Zammad reachable from Vercel)."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from priyo_bridge.api import create_app
from priyo_bridge.db import WorkspaceRecord, connect
from priyo_bridge.migrate import migrate
from priyo_bridge.preview import reset_preview_state
from priyo_bridge.settings import Settings

SECRET = 'x' * 48
MUTATION = {'Origin': 'http://testserver', 'X-Priyo-Request': '1'}


@pytest.fixture(autouse=True)
def _reset_preview():
    reset_preview_state()
    yield
    reset_preview_state()


def build_client(tmp_path, preview=True):
    config = Settings(
        database_url='sqlite:///' + str(tmp_path / 'preview.db'),
        webhook_secret=SECRET,
        operator_token=SECRET,
        public_origin='http://testserver',
        preview=preview,
    )
    engine, sessions = connect(config.database_url.get_secret_value())
    migrate(engine)
    return TestClient(create_app(config, engine, sessions)), sessions


def test_status_reports_preview_true(tmp_path):
    client, _ = build_client(tmp_path)
    with client:
        response = client.get('/priyo/cx/status')
    assert response.status_code == 200
    body = response.json()
    assert body['preview'] is True


def test_preview_session_signs_in_sample_agent(tmp_path):
    client, _ = build_client(tmp_path)
    with client:
        session = client.post('/cx/preview/session', headers=MUTATION, json={})
        assert session.status_code == 200
        assert 'priyo_preview=sample-supervisor' in session.headers.get('set-cookie', '')
        me = client.get('/cx/me')
        assert me.status_code == 200
        assert me.json()['id'] == 3
        assert me.json()['name'] == 'Nadia Rahman'
        assert me.json()['manager'] is True
        groups = client.get('/cx/groups')
        assert groups.status_code == 200
        assert len(groups.json()) == 2
        tickets = client.get('/cx/desk/tickets', params={'view': 'all'})
        assert tickets.status_code == 200
        ids = {item['id'] for item in tickets.json()['items']}
        assert ids == {101, 102, 103, 104, 105, 106}
        notifications = client.get('/cx/desk/notifications')
        assert notifications.status_code == 200


def test_preview_session_404_when_preview_off(tmp_path):
    client, _ = build_client(tmp_path, preview=False)
    with client:
        response = client.post('/cx/preview/session', headers=MUTATION, json={})
    assert response.status_code == 404


def test_preview_session_rejects_cross_origin(tmp_path):
    client, _ = build_client(tmp_path)
    with client:
        response = client.post(
            '/cx/preview/session',
            headers={'Origin': 'https://evil.example', 'X-Priyo-Request': '1'},
            json={},
        )
    assert response.status_code == 403


def test_preview_session_requires_origin(tmp_path):
    client, _ = build_client(tmp_path)
    with client:
        response = client.post('/cx/preview/session', headers={'X-Priyo-Request': '1'}, json={})
    assert response.status_code == 403


def test_preview_customer_session(tmp_path):
    client, _ = build_client(tmp_path)
    with client:
        session = client.post('/cx/preview/customer-session', headers=MUTATION, json={})
        assert session.status_code == 200
        assert 'priyo_preview=sample-customer' in session.headers.get('set-cookie', '')
        me = client.get('/cx/portal/me')
        assert me.status_code == 200
        assert me.json()['id'] == 33
        assert me.json()['name'] == 'Nusrat Jahan'
        tickets = client.get('/cx/portal/tickets')
        assert tickets.status_code == 200
        assert {item['id'] for item in tickets.json()['items']} == {104}


def test_seed_is_idempotent(tmp_path):
    client, sessions = build_client(tmp_path)
    with client:
        with sessions() as db:
            first = db.scalar(select(func.count()).select_from(WorkspaceRecord))
    with client:
        with sessions() as db:
            second = db.scalar(select(func.count()).select_from(WorkspaceRecord))
    assert first > 0
    assert second == first


def test_seeded_workspace_records_visible(tmp_path):
    client, _ = build_client(tmp_path)
    with client:
        client.post('/cx/preview/session', headers=MUTATION, json={})
        incidents = client.get('/cx/records/incidents')
        assert incidents.status_code == 200
        assert len(incidents.json()['items']) == 5
        guides = client.get('/cx/records/guides')
        assert guides.status_code == 200
        assert len(guides.json()['items']) == 1
