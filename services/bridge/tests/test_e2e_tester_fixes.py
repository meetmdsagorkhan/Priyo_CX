"""Fixes from the tester's end-to-end run (22 Dec 2026), on the local core."""
import uuid

from priyo_bridge.core.models import CoreTicket
from test_core_accounts import WRITE, _fresh_rate_limit, core  # noqa: F401  (fixtures)
from test_core_tickets import _new_ticket, desk  # noqa: F401  (fixture)


def _rid():
    return str(uuid.uuid4())


def test_customer_reply_in_the_portal_reopens_a_closed_ticket(desk):
    client, portal, sessions, customer_id = desk
    ticket = _new_ticket(client, customer_id)
    with sessions() as db:
        db.get(CoreTicket, ticket['id']).state = 'closed'
        db.commit()
    reply = portal.post(f"/cx/portal/tickets/{ticket['id']}/messages", json={'request_id': _rid(), 'body': 'Still charged.'}, headers=WRITE)
    assert reply.status_code in (200, 201), reply.text
    with sessions() as db:
        assert db.get(CoreTicket, ticket['id']).state == 'open'
    texts = [e['text'] for e in client.get(f"/cx/desk/tickets/{ticket['id']}/history").json()['entries']]
    assert 'Status changed from Closed to Open' in texts


def test_ticket_without_a_customer_message_shows_its_creation_channel(desk):
    client, _, _, customer_id = desk
    created = client.post('/cx/desk/tickets', json={'request_id': _rid(), 'title': 'Asked by email', 'body': 'Logged by staff.',
                                                    'group_id': 1, 'customer_id': customer_id, 'kind': 'note', 'attachments': [],
                                                    'channel': 'email'}, headers=WRITE)
    assert created.status_code == 200, created.text
    detail = client.get(f"/cx/desk/tickets/{created.json()['ticket']['id']}").json()
    assert detail['channel'] == 'email'


def test_admin_makes_a_portal_link_for_a_customer_but_not_for_staff(desk):
    client, _, _, customer_id = desk
    made = client.post(f'/cx/core/customers/{customer_id}/portal-link', json={}, headers=WRITE)
    assert made.status_code == 200, made.text
    assert '#reset=' in made.json()['link']
    me = client.get('/cx/me').json()
    assert client.post(f"/cx/core/customers/{me['id']}/portal-link", json={}, headers=WRITE).status_code == 409
    assert client.post('/cx/core/customers/999999/portal-link', json={}, headers=WRITE).status_code == 404


def test_workflow_rule_raises_priority_of_a_matching_new_ticket(desk):
    import asyncio
    from priyo_bridge.sla_scheduler import run_scheduled_tick
    client, _, sessions, customer_id = desk
    asyncio.run(run_scheduled_tick(client.app))  # starting position
    rule = client.post('/cx/desk/workflow-rules', headers=WRITE, json={
        'group_id': 1, 'name': 'Blocked is urgent', 'trigger': 'ticket_created', 'active': True,
        'conditions': [{'field': 'subject_contains', 'operator': 'contains', 'value': 'blocked'}],
        'actions': [{'kind': 'set_field', 'field': 'priority_id', 'value': '3'}]})
    assert rule.status_code == 201, rule.text
    hit = _new_ticket(client, customer_id, title='Account blocked after login attempts')
    miss = _new_ticket(client, customer_id, title='Address change')
    outcome = asyncio.run(run_scheduled_tick(client.app))
    assert outcome['events']['failed'] == 0, outcome
    with sessions() as db:
        assert db.get(CoreTicket, hit['id']).priority == 3
        assert db.get(CoreTicket, miss['id']).priority == 2


def test_sla_breach_rule_runs_once_when_a_ticket_breaches(desk, monkeypatch):
    import asyncio
    from datetime import timedelta
    from priyo_bridge import sla_enforcement
    from priyo_bridge.db import WorkspaceRecord, utcnow
    from priyo_bridge.sla_scheduler import run_scheduled_tick
    from sqlalchemy import select
    client, _, sessions, customer_id = desk
    asyncio.run(run_scheduled_tick(client.app))
    policy = client.post('/cx/desk/sla-policies', headers=WRITE, json={
        'group_id': 1, 'name': 'Standard', 'first_response_minutes': 60, 'resolution_minutes': 240,
        'business_days': [0, 1, 2, 3, 4, 5, 6]})
    assert policy.status_code == 201, policy.text
    rule = client.post('/cx/desk/workflow-rules', headers=WRITE, json={
        'group_id': 1, 'name': 'Breach is urgent', 'trigger': 'sla_breach', 'active': True,
        'actions': [{'kind': 'set_field', 'field': 'priority_id', 'value': '3'}]})
    assert rule.status_code == 201, rule.text
    ticket = _new_ticket(client, customer_id, title='Waiting too long')
    later = utcnow() + timedelta(days=30)
    monkeypatch.setattr(sla_enforcement, 'utcnow', lambda: later)
    asyncio.run(run_scheduled_tick(client.app))
    asyncio.run(run_scheduled_tick(client.app))  # a second sweep does not run the rule again
    with sessions() as db:
        assert db.get(CoreTicket, ticket['id']).priority == 3
        runs = [r for r in db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'automation_runs'))
                if (r.data or {}).get('rule_name') == 'Breach is urgent']
        assert len(runs) == 1 and runs[0].data['outcome'] == 'completed', [r.data for r in runs]


def test_field_change_rule_runs_for_staff_changes_and_never_loops(desk):
    import asyncio
    from priyo_bridge.db import WorkspaceRecord
    from priyo_bridge.sla_scheduler import run_scheduled_tick
    from sqlalchemy import select
    client, _, sessions, customer_id = desk
    asyncio.run(run_scheduled_tick(client.app))
    rule = client.post('/cx/desk/workflow-rules', headers=WRITE, json={
        'group_id': 1, 'name': 'High needs a callback', 'trigger': 'ticket_field_changed', 'active': True,
        'conditions': [{'field': 'priority_id', 'operator': 'equals', 'value': '3'}],
        # Ticket change first: the test database (SQLite) locks while the task row is being written.
        'actions': [{'kind': 'set_field', 'field': 'state_id', 'value': '2'},
                    {'kind': 'create_task', 'title': 'Call the customer back', 'due_minutes': 30}]})
    assert rule.status_code == 201, rule.text
    ticket = _new_ticket(client, customer_id, title='Card swallowed')
    asyncio.run(run_scheduled_tick(client.app))
    current = client.get(f'/cx/desk/tickets/{ticket["id"]}').json()['ticket']
    changed = client.put(f'/cx/desk/tickets/{ticket["id"]}', headers=WRITE, json={'priority_id': 3, 'updated_at': current['updated_at']})
    assert changed.status_code == 200, changed.text
    for _ in range(3):
        outcome = asyncio.run(run_scheduled_tick(client.app))
        assert outcome['events']['failed'] == 0, outcome
    with sessions() as db:
        tasks = list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'automation_tasks')))
        assert [t.data['title'] for t in tasks] == ['Call the customer back']
        assert db.get(CoreTicket, ticket['id']).state == 'open'


def test_field_change_rule_runs_once_per_save_and_again_on_a_later_change(desk):
    import asyncio
    from priyo_bridge.db import WorkspaceRecord
    from priyo_bridge.sla_scheduler import run_scheduled_tick
    from sqlalchemy import select
    client, _, sessions, customer_id = desk
    asyncio.run(run_scheduled_tick(client.app))
    rule = client.post('/cx/desk/workflow-rules', headers=WRITE, json={
        'group_id': 1, 'name': 'Note every change', 'trigger': 'ticket_field_changed', 'active': True,
        'actions': [{'kind': 'create_task', 'title': 'Check the change', 'due_minutes': 30}]})
    assert rule.status_code == 201, rule.text
    ticket = _new_ticket(client, customer_id, title='Two changes')
    asyncio.run(run_scheduled_tick(client.app))

    def save(**fields):
        current = client.get(f'/cx/desk/tickets/{ticket["id"]}').json()['ticket']
        assert client.put(f'/cx/desk/tickets/{ticket["id"]}', headers=WRITE, json={**fields, 'updated_at': current['updated_at']}).status_code == 200
        asyncio.run(run_scheduled_tick(client.app))
        asyncio.run(run_scheduled_tick(client.app))  # replaying changes nothing

    def tasks():
        with sessions() as db:
            return len(list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'automation_tasks'))))
    save(title='Two changes, renamed', priority_id=3)  # one save, two fields: one run
    assert tasks() == 1
    save(priority_id=1)  # a later change runs it again
    assert tasks() == 2


def test_moving_a_ticket_away_from_its_owner_records_the_unassignment(desk):
    from priyo_bridge.core.models import CoreGroup, CoreGroupMember, CoreTicketEvent, CoreUser
    from sqlalchemy import select
    from test_core_events import _agent
    client, _, sessions, customer_id = desk
    rafi_id, _ = _agent(client, sessions)
    with sessions() as db:
        board = CoreGroup(name='Board', active=True, email_address='')
        db.add(board)
        db.flush()
        for member in db.scalars(select(CoreGroupMember).where(CoreGroupMember.group_id == 1, CoreGroupMember.user_id != rafi_id)).all():
            db.add(CoreGroupMember(group_id=board.id, user_id=member.user_id, access='full'))
        db.commit()
        board_id = board.id
    ticket = _new_ticket(client, customer_id, title='Moves to the board')
    current = client.get(f'/cx/desk/tickets/{ticket["id"]}').json()['ticket']
    assert client.put(f'/cx/desk/tickets/{ticket["id"]}', headers=WRITE, json={'owner_id': rafi_id, 'updated_at': current['updated_at']}).status_code == 200
    current = client.get(f'/cx/desk/tickets/{ticket["id"]}').json()['ticket']
    moved = client.put(f'/cx/desk/tickets/{ticket["id"]}', headers=WRITE, json={'group_id': board_id, 'updated_at': current['updated_at']})
    assert moved.status_code == 200, moved.text
    with sessions() as db:
        assert db.get(CoreTicket, ticket['id']).owner_id == 1
        owner_events = [(e.old_value, e.new_value) for e in db.scalars(select(CoreTicketEvent).where(
            CoreTicketEvent.ticket_id == ticket['id'], CoreTicketEvent.field == 'owner_id'))]
        assert owner_events[-1] == (str(rafi_id), '1')


def test_quiet_sla_runs_are_not_audited_and_old_quiet_runs_are_cleared(desk):
    import asyncio
    from datetime import timedelta
    from priyo_bridge.db import WorkspaceAudit, WorkspaceRecord, utcnow
    from priyo_bridge.sla_scheduler import run_scheduled_tick
    from sqlalchemy import select
    client, _, sessions, _ = desk
    with sessions.begin() as db:
        old = utcnow() - timedelta(days=8)
        db.add(WorkspaceRecord(id='old-quiet', kind='sla_sweep_runs', group_id=0, ticket_id=None, author_id=1, data={},
                               created_at=old, updated_at=old))
        db.add(WorkspaceRecord(id='old-audited', kind='sla_sweep_runs', group_id=0, ticket_id=None, author_id=1, data={},
                               created_at=old, updated_at=old))
        db.flush()
        from priyo_bridge.workspace import audit
        from types import SimpleNamespace
        audit(db, db.get(WorkspaceRecord, 'old-audited'), SimpleNamespace(id=1, name='t', email='t@example.invalid'),
              'sla.sweep_completed', {'escalated': 1})
    before = None
    with sessions() as db:
        before = len(list(db.scalars(select(WorkspaceAudit).where(WorkspaceAudit.action == 'sla.sweep_completed'))))
    asyncio.run(run_scheduled_tick(client.app))  # no policies, nothing to do: a quiet run
    with sessions() as db:
        ids = set(db.scalars(select(WorkspaceRecord.id).where(WorkspaceRecord.kind == 'sla_sweep_runs')))
        assert 'old-quiet' not in ids and 'old-audited' in ids and len(ids) == 2  # the new quiet run is listed
        after = len(list(db.scalars(select(WorkspaceAudit).where(WorkspaceAudit.action == 'sla.sweep_completed'))))
        assert after == before
