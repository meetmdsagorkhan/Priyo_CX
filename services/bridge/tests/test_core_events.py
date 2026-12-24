"""Background work on the local core: the automation account, events, notifications, @mentions and snooze."""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from priyo_bridge import core_events
from priyo_bridge.core.admin import create_admin
from priyo_bridge.core.models import CoreApiToken, CoreTicket, CoreTicketEvent, CoreUser
from priyo_bridge.core.service_account import SERVICE_EMAIL, ensure_account
from priyo_bridge.db import WorkspaceRecord
from priyo_bridge.sla_scheduler import run_scheduled_tick

from test_core_accounts import ORIGIN, PASSWORD, WRITE, _activate, _admin, _login, core  # noqa: F401  (fixture)
from test_core_tickets import _fresh_rate_limit, _new_ticket, desk  # noqa: F401  (fixtures)


def _rid():
    return str(uuid.uuid4())


def _tick(client):
    return asyncio.run(run_scheduled_tick(client.app))


def _agent(client, sessions, email='rafi@priyo.example', name='Rafi Ahmed'):
    with sessions() as db:
        user, token = create_admin(db, email, name, agent=True, public_origin=ORIGIN)
        db.commit()
        user_id = user.id
    other = TestClient(client.app, base_url=ORIGIN)
    assert _activate(other, token).status_code == 200
    assert _login(other, email).status_code == 200
    return user_id, other


def _bell(client):
    response = client.get('/cx/desk/notifications')
    assert response.status_code == 200, response.text
    return response.json()['items']


def _put(client, ticket_id, **change):
    current = client.get(f'/cx/desk/tickets/{ticket_id}').json()['ticket']
    return client.put(f'/cx/desk/tickets/{ticket_id}', json={'updated_at': current['updated_at'], **change}, headers=WRITE)


def test_the_automation_account_is_hidden_and_cannot_sign_in(desk):
    client, portal, sessions, customer_id = desk
    first = _tick(client)
    assert first['ran'] is True and 'events' in first and 'snooze' in first
    with sessions() as db:
        account = db.scalars(select(CoreUser).where(CoreUser.email == SERVICE_EMAIL)).one()
        from priyo_bridge.core.models import CoreCredential
        credential = db.get(CoreCredential, account.id)
        assert credential is None or credential.password_hash is None
        tokens = db.scalars(select(CoreApiToken).where(CoreApiToken.user_id == account.id)).all()
        assert [t.name for t in tokens] == ['in-process:bridge']
    _tick(client)
    with sessions() as db:  # replaced, not added to
        assert len(db.scalars(select(CoreApiToken).where(CoreApiToken.user_id == account.id)).all()) == 1
    staff = client.get('/cx/core/staff').json()['items']
    assert SERVICE_EMAIL not in [s['email'] for s in staff]
    assert client.put(f'/cx/core/staff/{account.id}', json={'firstname': 'X'}, headers=WRITE).status_code == 404
    assert _login(TestClient(client.app, base_url=ORIGIN), SERVICE_EMAIL).status_code in (401, 403, 422)
    forgot = client.post('/cx/auth/password/forgot', json={'email': SERVICE_EMAIL}, headers=WRITE)
    unknown = client.post('/cx/auth/password/forgot', json={'email': 'nobody@priyo.example'}, headers=WRITE)
    assert (forgot.status_code, forgot.json()) == (unknown.status_code, unknown.json())  # same answer as any unknown address


def test_assignment_and_customer_reply_reach_the_owner(desk):
    client, portal, sessions, customer_id = desk
    rafi_id, rafi = _agent(client, sessions)
    _tick(client)  # sets the starting position: nothing that happened before is acted on
    ticket = _new_ticket(client, customer_id)
    assert _put(client, ticket['id'], owner_id=rafi_id).status_code == 200, 'assign'
    _tick(client)
    bell = _bell(rafi)
    assert [i['kind'] for i in bell] == ['assigned'] and ticket['number'] in bell[0]['title']
    assert bell[0]['href'] == f"#tickets?ticket={ticket['id']}"
    # The customer answers in the portal: the owner is told; ticks again change nothing.
    reply = portal.post(f"/cx/portal/tickets/{ticket['id']}/messages", json={'request_id': _rid(), 'body': 'Any news?'}, headers=WRITE)
    assert reply.status_code in (200, 201), reply.text
    _tick(client)
    _tick(client)
    kinds = sorted(i['kind'] for i in _bell(rafi))
    assert kinds == ['assigned', 'customer_reply']
    assert _bell(client) == [] or all(i['kind'] not in ('assigned', 'customer_reply') for i in _bell(client))
    # Taking a ticket yourself makes no notice.
    mine = _new_ticket(client, customer_id, title='Second')
    assert _put(rafi, mine['id'], owner_id=rafi_id).status_code in (200, 403, 422)
    _tick(client)
    assert sorted(i['kind'] for i in _bell(rafi)) == ['assigned', 'customer_reply']


def test_recent_history_before_the_first_run_notifies_and_imports_are_not_replayed(desk):
    # D41 (wave1 gap-fix): the first run processes a bounded recent backlog
    # instead of jumping past it, so this assignment still notifies.
    client, portal, sessions, customer_id = desk
    rafi_id, rafi = _agent(client, sessions)
    ticket = _new_ticket(client, customer_id)
    assert _put(client, ticket['id'], owner_id=rafi_id).status_code == 200
    _tick(client)
    assert [i['kind'] for i in _bell(rafi)] == ['assigned']
    _tick(client)  # no duplicate on re-tick
    assert [i['kind'] for i in _bell(rafi)] == ['assigned']
    with sessions() as db:
        db.add(CoreTicketEvent(ticket_id=ticket['id'], actor_id=None, action='imported', field='zendesk', new_value='Zendesk #1'))
        db.commit()
    outcome = _tick(client)
    assert outcome['events']['handled'] == 0
    assert [i['kind'] for i in _bell(rafi)] == ['assigned']


def test_mentions_in_a_note_tell_colleagues_who_can_read_the_ticket(desk):
    client, portal, sessions, customer_id = desk
    rafi_id, rafi = _agent(client, sessions)
    ticket = _new_ticket(client, customer_id)
    note = client.post(f"/cx/desk/tickets/{ticket['id']}/messages",
                       json={'request_id': _rid(), 'mode': 'note', 'body': '@Rafi can you check the bank file?', 'mentions': [rafi_id, 99999]},
                       headers=WRITE)
    assert note.status_code == 200, note.text
    assert note.json()['mentioned'] == [rafi_id]
    bell = _bell(rafi)
    assert [i['kind'] for i in bell] == ['mention'] and 'Nadia Rahman mentioned you' in bell[0]['title']
    refused = client.post(f"/cx/desk/tickets/{ticket['id']}/messages",
                          json={'request_id': _rid(), 'mode': 'web', 'body': 'Hello', 'mentions': [rafi_id]}, headers=WRITE)
    assert refused.status_code == 422


def test_snooze_wakes_the_ticket_and_tells_the_owner(desk):
    client, portal, sessions, customer_id = desk
    rafi_id, rafi = _agent(client, sessions)
    ticket = _new_ticket(client, customer_id)
    assert _put(client, ticket['id'], owner_id=rafi_id).status_code == 200
    assert _put(client, ticket['id'], state_id=3).status_code == 422  # a snooze needs a time
    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    assert _put(client, ticket['id'], state_id=3, pending_time=past).status_code == 422
    soon = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    snoozed = _put(client, ticket['id'], state_id=3, pending_time=soon)
    assert snoozed.status_code == 200, snoozed.text
    assert snoozed.json()['pending_time']
    _tick(client)
    with sessions() as db:
        assert db.get(CoreTicket, ticket['id']).state == 'pending reminder'
        db.get(CoreTicket, ticket['id']).pending_until = datetime.now(timezone.utc) - timedelta(seconds=5)
        db.commit()
    outcome = _tick(client)
    assert outcome['snooze'] == {'woke': 1, 'closed': 0, 'failed': 0}
    with sessions() as db:
        assert db.get(CoreTicket, ticket['id']).state == 'open'
    assert 'snooze_ended' in [i['kind'] for i in _bell(rafi)]
    # Pending close closes instead.
    other = _new_ticket(client, customer_id, title='Close me')
    assert _put(client, other['id'], state_id=7, pending_time=soon).status_code == 200
    with sessions() as db:
        db.get(CoreTicket, other['id']).pending_until = datetime.now(timezone.utc) - timedelta(seconds=5)
        db.commit()
    assert _tick(client)['snooze']['closed'] == 1


def test_notifications_are_never_made_twice_and_old_ones_are_pruned(core):
    client, sessions = core
    with sessions() as db:
        assert core_events.notify(db, recipient_id=5, ticket_id=None, group_id=1, kind='mention', title='x', key=1) is not None
        db.commit()
        assert core_events.notify(db, recipient_id=5, ticket_id=None, group_id=1, kind='mention', title='x', key=1) is None
        assert core_events.notify(db, recipient_id=1, ticket_id=None, group_id=1, kind='mention', title='x', key=2) is None
        row = db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'agent_notifications')).one()
        row.created_at = datetime.now(timezone.utc) - timedelta(days=31)
        db.commit()
    assert core_events.prune_notifications(sessions) == 1


def test_account_keeps_full_access_to_new_departments(core):
    client, sessions = core
    with sessions() as db:
        from priyo_bridge.core.models import CoreGroup, CoreGroupMember
        db.add(CoreGroup(name='Cards', active=True, email_address=''))
        db.flush()
        user = ensure_account(db)
        access = {m.group_id: m.access for m in db.scalars(select(CoreGroupMember).where(CoreGroupMember.user_id == user.id))}
        assert set(access.values()) == {'full'} and len(access) == 2


def test_a_ticket_from_outside_is_routed_and_its_rules_run(desk):
    client, portal, sessions, customer_id = desk
    if not str(sessions.kw['bind'].url).startswith('postgresql'):
        # Routing keeps its transaction open across the ticket write; SQLite allows one writer at a time.
        pytest.skip('Routing on the local core needs PostgreSQL (python scripts/test_postgres.py).')
    rafi_id, rafi = _agent(client, sessions)
    _tick(client)
    rule = client.post('/cx/desk/routing-rules', headers=WRITE, json={
        'group_id': 1, 'name': 'Everyone in turn', 'keyword': '', 'priority_id': None, 'target_owner_id': None,
        'set_priority_id': None, 'active': True, 'mode': 'round_robin', 'required_skills': [], 'fallback_owner_id': None})
    assert rule.status_code == 201, rule.text
    with sessions.begin() as db:
        db.add(WorkspaceRecord(id=f'cap-{rafi_id}', kind='agent_capacity', group_id=1, ticket_id=None, author_id=1,
                               data={'agent_id': rafi_id, 'skills': [], 'max_open_tickets': 5, 'available_for_routing': True}))
    watch = client.post('/cx/desk/workflow-rules', headers=WRITE, json={
        'group_id': 1, 'name': 'New request watch', 'trigger': 'ticket_created',
        'actions': [{'kind': 'alert_agent', 'agent_id': rafi_id, 'message': 'A customer opened a request.'}]})
    assert watch.status_code == 201, watch.text
    created = portal.post('/cx/portal/tickets', headers=WRITE, json={
        'request_id': _rid(), 'title': 'Card not working', 'body': 'My card is declined.', 'group_id': 1})
    assert created.status_code in (200, 201), created.text
    outcome = _tick(client)
    assert outcome['events']['failed'] == 0, outcome
    with sessions() as db:
        ticket = db.scalars(select(CoreTicket).where(CoreTicket.title == 'Card not working')).one()
        assert ticket.owner_id == rafi_id  # routed by the automation account
        alerts = db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'automation_alerts')).all()
        assert len(alerts) == 1
    kinds = sorted(i['kind'] for i in _bell(rafi))
    assert 'automation_alert' in kinds
    _tick(client)  # assignment by the automation account tells Rafi once
    assert sorted(i['kind'] for i in _bell(rafi)).count('assigned') == 1


def _stream_ids(client):
    import json
    with client.stream('GET', '/cx/desk/stream') as response:
        assert response.status_code == 200 and response.headers['content-type'].startswith('text/event-stream')
        assert response.headers.get('x-accel-buffering') == 'no'
        body = ''.join(response.iter_text())
    ids = set()
    for block in body.split('\n\n'):
        # Ticket frames carry an `id:` line first (Last-Event-ID resume).
        if 'event: ticket' in block.splitlines():
            ids |= set(json.loads(block.split('data: ', 1)[1])['ids'])
    return ids, 'event: notification' in body


def test_the_desk_stream_hints_at_changed_tickets_the_agent_may_read(desk, monkeypatch):
    from datetime import datetime as real_datetime
    from priyo_bridge import desk_stream
    from priyo_bridge.core.models import CoreGroup, CoreGroupMember
    client, portal, sessions, customer_id = desk
    rafi_id, rafi = _agent(client, sessions)
    ticket = _new_ticket(client, customer_id)
    with sessions() as db:
        board = CoreGroup(name='Board', active=True, email_address='')
        db.add(board)
        db.flush()
        hidden = CoreTicket(number='h-1', title='Board only', group_id=board.id, owner_id=1, customer_id=customer_id,
                            state='open', priority=2, channel='note', fields={}, search_text='')
        db.add(hidden)
        db.flush()
        hidden.number = str(10000 + hidden.id)
        db.add(CoreTicketEvent(ticket_id=hidden.id, actor_id=None, action='created'))
        db.add(CoreGroupMember(group_id=board.id, user_id=rafi_id, access='full'))
        core_events.notify(db, recipient_id=rafi_id, ticket_id=ticket['id'], group_id=1, kind='mention', title='x', key='s')
        db.commit()
        hidden_id, board_id = hidden.id, board.id
    monkeypatch.setattr(desk_stream, 'POLL_SECONDS', 0.05)
    monkeypatch.setattr(desk_stream, 'LIFETIME_SECONDS', 0.3)
    monkeypatch.setattr(desk_stream, '_start', lambda sessions: 0)  # replay everything for the test
    monkeypatch.setattr(desk_stream, 'utcnow', lambda: real_datetime(2000, 1, 1, tzinfo=timezone.utc))
    ids, notified = _stream_ids(rafi)
    assert ids == {ticket['id'], hidden_id} and notified
    with sessions() as db:  # without the Board department, its ticket is never hinted
        db.query(CoreGroupMember).filter(CoreGroupMember.user_id == rafi_id, CoreGroupMember.group_id == board_id).delete()
        db.commit()
    ids, _ = _stream_ids(rafi)
    assert ids == {ticket['id']}
