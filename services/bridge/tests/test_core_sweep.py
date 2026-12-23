"""Phase 4 sweep: every bridge module's read routes work on the local core (no Zammad, no server errors).

Required query parameters are filled from the OpenAPI schema (group 1, a
one-letter search, today's date), so the routes run their real code.
"""
import datetime

import pytest

from priyo_bridge.core import auth as core_auth

from test_core_accounts import _activate, _admin, _login, core  # noqa: F401  (fixture)


@pytest.fixture(autouse=True)
def _fresh_rate_limit():
    core_auth._attempts.clear()
    yield
    core_auth._attempts.clear()


def _value(name, schema):
    schema = schema or {}
    if 'enum' in schema:
        return schema['enum'][0]
    for option in schema.get('anyOf', []):
        if option.get('type') != 'null':
            return _value(name, option)
    kind = schema.get('type')
    if kind == 'integer':
        return max(1, schema.get('minimum', 1))
    if kind == 'boolean':
        return 'false'
    if 'date' in name or schema.get('format') == 'date':
        return datetime.date.today().isoformat()
    if name in ('path',):
        return '/help/en-us/1/1'
    return 'a' * max(1, schema.get('minLength', 1))


def test_every_read_route_answers_without_a_server_error(core):
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    assert _login(client).status_code == 200
    schema = client.app.openapi()['paths']
    routes = sorted((p, ops['get']) for p, ops in schema.items() if 'get' in ops and '{' not in p and p.startswith('/cx/'))
    assert len(routes) > 200
    failures, statuses = [], {}
    for path, op in routes:
        params = {p['name']: _value(p['name'], p.get('schema')) for p in op.get('parameters', [])
                  if p.get('in') == 'query' and p.get('required')}
        response = client.get(path, params=params, follow_redirects=False)
        statuses.setdefault(response.status_code, []).append(path)
        if response.status_code >= 500:
            failures.append(f'{response.status_code} {path}: {response.text[:160]}')
    for path in ('/help', '/help/en-us'):
        assert client.get(path, follow_redirects=False).status_code in (200, 302)
    print('SWEEP', len(routes), {k: len(v) for k, v in statuses.items()}, {k: v for k, v in statuses.items() if k not in (200,)})
    assert not failures, '\n'.join(failures)


def test_portal_routes_work_for_a_customer(core):
    import uuid
    from priyo_bridge.core.models import CoreUser
    from test_core_accounts import ORIGIN, WRITE
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    _login(client)
    created = client.post('/cx/desk/customers', json={'request_id': str(uuid.uuid4()), 'firstname': 'Mitu', 'email': 'mitu@example.invalid',
                                                      'phone': ''}, headers=WRITE).json()
    with sessions() as db:
        link = core_auth.issue_reset(db, db.get(CoreUser, created['customer']['id']), ORIGIN, purpose='invite')
        db.commit()
    client.post('/cx/auth/logout', headers=WRITE)
    _activate(client, link, 'sunny harbour 3141')
    assert _login(client, 'mitu@example.invalid', 'sunny harbour 3141').status_code == 200
    schema = client.app.openapi()['paths']
    failures, ok = [], 0
    for path, ops in sorted(schema.items()):
        if 'get' not in ops or '{' in path or not path.startswith('/cx/portal/') or path == '/cx/portal/test-mail':  # staff-only
            continue
        params = {p['name']: _value(p['name'], p.get('schema')) for p in ops['get'].get('parameters', [])
                  if p.get('in') == 'query' and p.get('required')}
        response = client.get(path, params=params)
        ok += response.status_code == 200
        if response.status_code >= 500 or response.status_code == 403:
            failures.append(f'{response.status_code} {path}: {response.text[:160]}')
    assert ok >= 8 and not failures, '\n'.join(failures)
