"""Ticket history tab (22 Dec 2026): who changed what on a ticket, on the local core."""
import uuid

from priyo_bridge.core.models import CoreGroup, CoreTicket
from test_core_accounts import WRITE, _fresh_rate_limit, core  # noqa: F401  (fixtures)
from test_core_channels import desk  # noqa: F401  (fixture)
from test_core_labels import _ticket


def test_history_lists_changes_newest_first_in_plain_words(desk):
    client, _, native, _ = desk
    me = native.get('/api/v1/users/me').json()
    ticket = _ticket(native, 'Card blocked', 'a@example.invalid')
    assert native.put(f'/api/v1/tickets/{ticket["id"]}', json={'priority_id': 3, 'owner_id': me['id'], 'state': 'open'}).status_code == 200
    assert native.post('/api/v1/ticket_articles', json={'ticket_id': ticket['id'], 'type': 'note', 'internal': True,
                                                       'body': 'Secret detail 4242'}).status_code in (200, 201)

    response = client.get(f'/cx/desk/tickets/{ticket["id"]}/history')
    assert response.status_code == 200, response.text
    entries = response.json()['entries']
    texts = [e['text'] for e in entries]
    assert texts[0] == 'Private note added'
    assert texts[-1].startswith('Ticket created')
    assert 'Priority changed from Normal to High' in texts
    assert 'Status changed from New to Open' in texts
    assert 'Owner changed from Unassigned to ' + me['firstname'] + (' ' + me['lastname'] if me.get('lastname') else '') in texts
    assert all(e['actor'] for e in entries) and all(e['at'] for e in entries)
    assert 'Secret detail' not in response.text  # history says what kind of message, never its text


def test_history_needs_read_access_to_the_department(desk):
    client, sessions, native, _ = desk
    ticket = _ticket(native, 'Elsewhere', 'b@example.invalid')
    with sessions() as db:  # move it to a department this agent is not a member of
        other = CoreGroup(name='Collections', active=True)
        db.add(other)
        db.flush()
        db.get(CoreTicket, ticket['id']).group_id = other.id
        db.commit()
    assert client.get(f'/cx/desk/tickets/{ticket["id"]}/history').status_code == 403
    assert native.get(f'/api/v1/ticket_history/{ticket["id"]}').status_code == 403
    assert client.get('/cx/desk/tickets/999999/history').status_code in (403, 404)  # never says whether it exists
    client.cookies.clear()
    assert client.get(f'/cx/desk/tickets/{ticket["id"]}/history').status_code == 401


def test_history_shows_the_merge_with_the_actor(desk):
    client, _, native, _ = desk
    me = native.get('/api/v1/users/me').json()
    keep = _ticket(native, 'Refund one', 'c@example.invalid')
    duplicate = _ticket(native, 'Refund two', 'c2@example.invalid')
    merged = client.post(f'/cx/desk/tickets/{keep["id"]}/merge',
                         json={'request_id': str(uuid.uuid4()), 'target_ticket_id': duplicate['id']}, headers=WRITE)
    assert merged.status_code == 200, merged.text
    entries = client.get(f'/cx/desk/tickets/{duplicate["id"]}/history').json()['entries']
    assert entries[0]['text'] == f'Merged into ticket #{keep["number"]}'
    assert entries[0]['actor'].startswith(me['firstname'])
    assert entries[1]['text'].startswith('Status changed from New to Merged')
