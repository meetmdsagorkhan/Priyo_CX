"""Wave 1 gap-fix: one-form creation (P0-4/D35), notification watermark
(D41), HQ pending count and widget desk source.

Tester repros (audit-fix/evidence/wave1-tester.md items 2, 8, 9, 15):
create with state_id/owner_id was 422; an assignment before the first
background tick never notified; HQ counts carried pending:null; widget
tickets showed no widget source in the desk.
"""
import uuid
from datetime import timedelta

from sqlalchemy import select

from priyo_bridge.core.models import CoreTicketEvent
from priyo_bridge.db import WorkspaceRecord, utcnow
from test_core_accounts import WRITE, core  # noqa: F401  (fixture)
from test_core_events import _agent, _bell, _put, _tick
from test_core_tickets import _fresh_rate_limit, _new_ticket, desk  # noqa: F401


def _rid():
    return str(uuid.uuid4())


def _create(client, customer_id, **overrides):
    payload = {'request_id': _rid(), 'title': 'Urgent payment stuck',
               'body': 'Customer is waiting on the refund.', 'group_id': 1,
               'customer_id': customer_id, 'kind': 'note'} | overrides
    return client.post('/cx/desk/tickets', json=payload, headers=WRITE), payload


def _field(response):
    detail = response.json()['detail']
    assert isinstance(detail, list) and detail, response.text
    return detail[0]['loc'][-1]


# ---------------------------------------------------------- P0-4 one form
def test_create_urgent_pending_assignee_in_one_form(desk):
    client, _, sessions, customer_id = desk
    rafi_id, rafi = _agent(client, sessions)
    options = client.get('/cx/desk/options').json()
    pending_id = next(s['id'] for s in options['states'] if s['name'] == 'pending')
    urgent_id = next(p['id'] for p in options['priorities'] if p['name'] == '4 urgent')
    response, _ = _create(client, customer_id, priority_id=urgent_id,
                          state_id=pending_id, owner_id=rafi_id,
                          classification='problem')
    assert response.status_code == 200, response.text
    ticket = response.json()['ticket']
    assert ticket['state'] == 'pending' and ticket['pending_time'] is None
    assert ticket['priority'] == '4 urgent' and ticket['owner_id'] == rafi_id
    # Views, counts and badges reflect it immediately.
    counts = client.get('/cx/desk/tickets/counts').json()['counts']
    assert counts['pending'] == 1 and counts['all'] == 1
    assert counts['unassigned'] == 0 and counts['open'] == 0
    pending = client.get('/cx/desk/tickets', params={'view': 'pending'}).json()['items']
    assert [row['id'] for row in pending] == [ticket['id']]
    assert pending[0]['owner_id'] == rafi_id and pending[0]['priority_id'] == urgent_id
    mine = rafi.get('/cx/desk/tickets/counts').json()['counts']
    assert mine['mine'] == 1
    # Audit history records creation, assignment and status.
    with sessions() as db:
        events = [(e.action, e.field, e.new_value) for e in db.scalars(
            select(CoreTicketEvent).where(CoreTicketEvent.ticket_id == ticket['id'])
            .order_by(CoreTicketEvent.id))]
    assert ('created', '', '') in events
    assert ('update', 'owner_id', str(rafi_id)) in events
    assert ('state', 'state', 'pending') in events
    # The owner chosen at creation is notified exactly once.
    _tick(client)
    bell = _bell(rafi)
    assert [i['kind'] for i in bell] == ['assigned'], bell
    assert ticket['number'] in bell[0]['title']
    _tick(client)
    assert [i['kind'] for i in _bell(rafi)] == ['assigned']


def test_create_defaults_still_new_unassigned_normal(desk):
    client, _, _, customer_id = desk
    response, _ = _create(client, customer_id)
    assert response.status_code == 200, response.text
    ticket = response.json()['ticket']
    assert ticket['state'] == 'new' and ticket['priority'] == '2 normal'
    assert ticket['owner_id'] == 1


def test_create_invalid_state_owner_priority_are_field_errors(desk):
    client, _, sessions, customer_id = desk
    rafi_id, _ = _agent(client, sessions)
    before = client.get('/cx/desk/tickets/counts').json()['counts']['all']
    # Snooze state and unknown state are not selectable at creation.
    for state_id in (3, 7, 999):
        response, _ = _create(client, customer_id, state_id=state_id)
        assert response.status_code == 422, response.text
        assert _field(response) == 'state_id'
    # Unknown owner, and a customer as owner, are rejected at the field.
    for owner_id in (99999, customer_id):
        response, _ = _create(client, customer_id, owner_id=owner_id)
        assert response.status_code == 422, response.text
        assert _field(response) == 'owner_id'
    response, _ = _create(client, customer_id, priority_id=99)
    assert response.status_code == 422 and _field(response) == 'priority_id'
    assert client.get('/cx/desk/tickets/counts').json()['counts']['all'] == before
    # Nothing was claimed: the same request_id can be corrected and resent.
    bad, payload = _create(client, customer_id, state_id=999)
    assert bad.status_code == 422
    fixed = client.post('/cx/desk/tickets', headers=WRITE,
                        json=payload | {'state_id': 8, 'owner_id': rafi_id,
                                        'priority_id': 4})
    assert fixed.status_code == 200, fixed.text
    assert fixed.json()['ticket']['state'] == 'pending'


# ------------------------------------------------------------- D41 watermark
def test_assignment_before_first_tick_still_notifies_once(desk):
    client, _, sessions, customer_id = desk
    rafi_id, rafi = _agent(client, sessions)
    ticket = _new_ticket(client, customer_id)
    assert _put(client, ticket['id'], owner_id=rafi_id).status_code == 200
    outcome = _tick(client)  # first tick ever: backlog must not be skipped
    assert outcome['events']['handled'] >= 1, outcome
    assert [i['kind'] for i in _bell(rafi)] == ['assigned']
    _tick(client)  # re-tick: no duplicate
    assert [i['kind'] for i in _bell(rafi)] == ['assigned']


def test_downtime_backlog_after_cursor_loss_notifies_once(desk):
    client, _, sessions, customer_id = desk
    rafi_id, rafi = _agent(client, sessions)
    _tick(client)
    ticket = _new_ticket(client, customer_id)
    assert _put(client, ticket['id'], owner_id=rafi_id).status_code == 200
    with sessions() as db:  # saved position lost while the bridge was down
        cursor = db.get(WorkspaceRecord, 'core-event-cursor')
        assert cursor is not None
        db.delete(cursor)
        db.commit()
    _tick(client)
    assert [i['kind'] for i in _bell(rafi)] == ['assigned']
    _tick(client)
    assert [i['kind'] for i in _bell(rafi)] == ['assigned']


def test_ancient_history_before_first_tick_is_not_replayed(desk):
    client, _, sessions, customer_id = desk
    rafi_id, rafi = _agent(client, sessions)
    ticket = _new_ticket(client, customer_id)
    assert _put(client, ticket['id'], owner_id=rafi_id).status_code == 200
    with sessions() as db:  # the whole history is a month old
        for event in db.scalars(select(CoreTicketEvent)):
            event.created_at = utcnow() - timedelta(days=30)
        db.commit()
    _tick(client)
    assert _bell(rafi) == []


# ------------------------------------------------------------------- minors
def test_hq_workspace_counts_carry_real_pending(desk):
    client, _, sessions, customer_id = desk
    rafi_id, _ = _agent(client, sessions)
    response, _ = _create(client, customer_id, priority_id=4, state_id=8,
                          owner_id=rafi_id)
    assert response.status_code == 200, response.text
    data = client.get('/cx/hq/dashboards/prebuilt:overview/data?scope=workspace').json()
    assert data['counts']['pending'] == 1, data['counts']
    assert data['counts']['total'] == 1 and data['counts']['open'] == 0


def test_widget_ticket_desk_source_is_widget_and_filterable(desk):
    from test_widget_guest import SHOP, guest_payload, publish
    client, _, sessions, _ = desk
    publish(client)
    created = client.post('/cx/widget/guest/tickets',
                          headers={'X-Priyo-Request': '1'}, json=guest_payload())
    assert created.status_code == 200, created.text
    ticket_id = created.json()['ticket']['id']
    # Desk detail fields and list row carry the widget source...
    detail = client.get(f'/cx/desk/tickets/{ticket_id}').json()
    assert detail['fields']['channel'] == 'widget', detail['fields']
    assert 'widget' in detail['fields']['tags']
    # ...while reply semantics are unchanged (web reply still available).
    assert detail['channel'] == 'web' and detail['can_reply_web'] is True
    rows = client.get('/cx/desk/tickets',
                      params={'view': 'all', 'source': 'widget'}).json()['items']
    assert [row['id'] for row in rows] == [ticket_id]
    assert rows[0]['fields']['channel'] == 'widget'
    counts = client.get('/cx/desk/tickets/counts',
                        params={'source': 'widget'}).json()['counts']
    assert counts['all'] == 1 and counts['open'] == 1, counts
    # A plain web/note ticket is not swept into the widget filter.
    _new_ticket(client, detail['customer']['id'], title='Agent note ticket')
    rows = client.get('/cx/desk/tickets',
                      params={'view': 'all', 'source': 'widget'}).json()['items']
    assert [row['id'] for row in rows] == [ticket_id]
    assert SHOP  # origin used by guest_payload


def test_community_moderation_and_recycle_carry_human_names(desk):
    """D22 remainder: queue/bin payloads resolve names/titles for the UI."""
    client, _, sessions, customer_id = desk
    me = client.get('/cx/desk/me')
    admin_id = me.json()['id'] if me.status_code == 200 else 2
    with sessions() as db:
        db.add(WorkspaceRecord(
            id='a' * 32, kind='community_topics', group_id=1, ticket_id=None,
            author_id=customer_id,
            data={'title': 'Refund is late', 'author_name': 'Amina Begum',
                  'deleted_at': utcnow().isoformat(), 'deleted_by': admin_id}))
        db.add(WorkspaceRecord(
            id='b' * 32, kind='community_reports', group_id=1, ticket_id=None,
            author_id=admin_id,
            data={'target': 'topic', 'target_id': 'a' * 32,
                  'target_author_id': customer_id, 'reason': 'Spam links',
                  'reporter_staff': True, 'reporter_id': admin_id,
                  'status': 'open', 'decision': None, 'resolved_by': None}))
        db.add(WorkspaceRecord(
            id='c' * 32, kind='community_blocks', group_id=1, ticket_id=None,
            author_id=admin_id,
            data={'user_id': customer_id, 'reason': 'Repeated spam',
                  'status': 'active'}))
        db.commit()
    queue = client.get('/cx/desk/community/moderation')
    assert queue.status_code == 200, queue.text
    report = queue.json()['open_reports'][0]
    assert report['target_title'] == 'Refund is late'
    assert report['target_author_name'] == 'Amina Begum'
    assert report['reporter_name']  # a name, not the raw id
    block = queue.json()['active_blocks'][0]
    assert block['user_name'] == 'Amina Begum'
    bin_rows = client.get('/cx/desk/community/recycle-bin')
    assert bin_rows.status_code == 200, bin_rows.text
    topic = bin_rows.json()['topics'][0]
    assert topic['title'] == 'Refund is late'
    assert topic['deleted_by_name']  # named, and UI formats deleted_at
