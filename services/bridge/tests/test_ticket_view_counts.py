"""Ticket counts beside the standard views (22 Dec 2026), on the local core."""
from test_core_accounts import WRITE, _fresh_rate_limit, core  # noqa: F401  (fixtures)
from test_core_channels import desk  # noqa: F401  (fixture)
from test_core_labels import _ticket


def test_counts_match_each_view_list(desk):
    client, _, native, _ = desk
    me = native.get('/api/v1/users/me').json()['id']
    plain = _ticket(native, 'Card blocked', 'a@example.invalid')
    urgent = _ticket(native, 'Fraud alert', 'b@example.invalid')
    mine = _ticket(native, 'Address change', 'c@example.invalid')
    done = _ticket(native, 'Old question', 'd@example.invalid')
    assert native.put(f'/api/v1/tickets/{urgent["id"]}', json={'priority_id': 3}).status_code == 200
    assert native.put(f'/api/v1/tickets/{mine["id"]}', json={'owner_id': me, 'state': 'open'}).status_code == 200
    assert native.put(f'/api/v1/tickets/{done["id"]}', json={'state': 'closed'}).status_code == 200

    response = client.get('/cx/desk/tickets/counts')
    assert response.status_code == 200, response.text
    counts = response.json()['counts']
    for view, count in counts.items():
        listed = client.get(f'/cx/desk/tickets?view={view}').json()['items']
        assert count == len(listed), (view, count, len(listed))
    assert counts['open'] == 3 and counts['closed'] == 1 and counts['all'] == 4
    assert counts['high_priority'] == 1 and counts['mine'] == 1 and counts['unassigned'] == 2
    assert plain['id']


def test_counts_by_channel_and_signed_out(desk):
    client, _, native, _ = desk
    _ticket(native)
    counts = client.get('/cx/desk/tickets/counts?source=whatsapp').json()['counts']
    assert counts['all'] == 0
    client.cookies.clear()
    assert client.get('/cx/desk/tickets/counts').status_code == 401
