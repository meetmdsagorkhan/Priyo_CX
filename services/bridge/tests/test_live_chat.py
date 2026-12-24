"""Live-chat session lookup by ticket (UI fix, D2) and the 'waiting'
queue sort (UI fix, D8).

The ticket composer answers a live-chat customer from the ticket, so
it needs the session linked to that ticket — directly by ``link-ticket``
or by a one-click conversion. The 'waiting' sort puts the longest
waiting ticket first, which is what the queue-health strip already
reports ("Oldest waiting …") but the queue could not sort by.
"""
from priyo_bridge.chat_ops import _conversion_id
from priyo_bridge.db import WorkspaceRecord
from priyo_bridge.inbox import queue_parameters, sort_queue_page
from test_inbox import desk  # noqa: F401


def _agent(c, h, state, as_user):
    state['chat_permission'] = True
    as_user(3)


def _session(c, h, state, as_user, visitor='visitor-1'):
    _agent(c, h, state, as_user)
    created = c.post('/cx/chat/sessions', json={'visitor_id': visitor}).json()
    return created['id']


def _link(c, h, session_id, ticket_id):
    response = c.post(f'/cx/chat/sessions/{session_id}/link-ticket',
                      headers=h, json={'ticket_id': ticket_id})
    assert response.status_code == 200, response.text


# --------------------------------------------------------------------------
# GET /cx/chat/tickets/{ticket_id}/session
# --------------------------------------------------------------------------

def test_session_for_ticket_found_by_direct_link(desk):
    c, h, state, as_user, *_ = desk
    session_id = _session(c, h, state, as_user)
    _link(c, h, session_id, 101)
    assert c.post(f'/cx/chat/sessions/{session_id}/accept', headers=h, json={}).status_code == 200
    found = c.get('/cx/chat/tickets/101/session', headers=h)
    assert found.status_code == 200, found.text
    assert found.json()['id'] == session_id
    assert found.json()['state'] == 'active'


def test_session_for_ticket_404_when_nothing_linked(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    response = c.get('/cx/chat/tickets/101/session', headers=h)
    assert response.status_code == 404
    assert 'No live chat session' in response.json()['detail']


def test_session_for_ticket_found_by_conversion_row(desk):
    c, h, state, as_user, sessions, *_ = desk
    session_id = _session(c, h, state, as_user)
    # A conversion records the link without touching the session row:
    # the lookup must still find the session through it.
    with sessions() as db:
        db.add(WorkspaceRecord(id=_conversion_id(session_id), kind='chat_conversions',
                               group_id=0, ticket_id=101, author_id=3,
                               data={'session_id': session_id, 'ticket_id': 101,
                                     'ticket_number': '100101'}))
        db.commit()
    found = c.get('/cx/chat/tickets/101/session', headers=h)
    assert found.status_code == 200, found.text
    assert found.json()['id'] == session_id


def test_session_for_ticket_prefers_open_session_over_closed(desk):
    c, h, state, as_user, *_ = desk
    old_id = _session(c, h, state, as_user, visitor='visitor-old')
    _link(c, h, old_id, 101)
    assert c.post(f'/cx/chat/sessions/{old_id}/accept', headers=h, json={}).status_code == 200
    assert c.post(f'/cx/chat/sessions/{old_id}/close', headers=h, json={}).status_code == 200
    new_id = _session(c, h, state, as_user, visitor='visitor-new')
    _link(c, h, new_id, 101)
    found = c.get('/cx/chat/tickets/101/session', headers=h)
    assert found.status_code == 200, found.text
    assert found.json()['id'] == new_id
    assert found.json()['state'] == 'waiting'


def test_session_for_ticket_needs_access_to_the_ticket(desk):
    """The transcript belongs to the ticket: an agent who may not read the ticket must not read it either."""
    c, h, state, as_user, *_ = desk
    session_id = _session(c, h, state, as_user)
    _link(c, h, session_id, 101)
    state['deny'] = True
    assert c.get('/cx/chat/tickets/101/session', headers=h).status_code == 403
    response = c.post(f'/cx/chat/sessions/{session_id}/link-ticket', headers=h, json={'ticket_id': 101})
    assert response.status_code == 403


# --------------------------------------------------------------------------
# 'waiting' queue sort
# --------------------------------------------------------------------------

def _rows():
    return [
        {'id': 1, 'created_at': '2026-12-05T10:00:00Z', 'state_type': 'open'},
        {'id': 2, 'created_at': '2026-12-05T08:00:00Z', 'state_type': 'open'},
        {'id': 3, 'created_at': '2026-12-05T07:00:00Z', 'state_type': 'closed'},
        {'id': 4, 'created_at': '2026-12-05T09:00:00Z', 'state_type': 'new'},
    ]


def test_waiting_sort_oldest_waiting_first_closed_last():
    rows = _rows()
    sort_queue_page(rows, 'waiting', 'asc')
    assert [r['id'] for r in rows] == [2, 4, 1, 3]


def test_waiting_sort_desc_newest_waiting_first_closed_still_last():
    rows = _rows()
    sort_queue_page(rows, 'waiting', 'desc')
    assert [r['id'] for r in rows] == [1, 4, 2, 3]


def test_waiting_sort_base_order_is_created():
    # 'all' now excludes merged tickets (D50), so it needs the real state
    # metadata every production caller supplies (signshow assets); empty
    # assets are unavailable metadata, not a valid queue. Native
    # 'pending action' tickets must stay in All; merged (5) must not.
    names = [(1, 'new'), (2, 'open'), (3, 'pending reminder'), (4, 'closed'),
             (5, 'merged'), (6, 'pending action'), (7, 'pending close'), (8, 'pending')]
    assets = {'TicketStateType': {str(i): {'id': i, 'name': name} for i, name in names},
              'TicketState': {str(i): {'id': i, 'state_type_id': i} for i, _ in names}}
    params = queue_parameters(type('User', (), {'id': 3, 'groups': {1: ['full']}})(),
                               sort='waiting', sort_dir='asc', assets=assets)
    assert params['sort_by'] == 'created_at'
    assert params['order_by'] == 'asc'
    assert sorted(map(int, params['condition[ticket.state_id][value][]'])) == [1, 2, 3, 4, 6, 7, 8]
