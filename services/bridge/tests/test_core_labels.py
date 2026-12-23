"""Round 2.3: labels everywhere — core tags in the desk, labels on customers, the label report."""
from sqlalchemy import select

from priyo_bridge.core.models import CoreTag, CoreTicketTag
from priyo_bridge.db import WorkspaceRecord
from priyo_bridge.labels import core_tags, set_core_tags

from test_core_accounts import WRITE, _fresh_rate_limit, core  # noqa: F401  (fixtures)
from test_core_channels import desk  # noqa: F401  (fixture)
from test_core_contacts import _customer, _merge


def _ticket(native, title='Refund', email='farhan@example.invalid'):
    customer = native.post('/api/v1/users', json={'firstname': 'Farhan', 'email': email}).json()
    return native.post('/api/v1/tickets', json={'title': title, 'group_id': 1, 'customer_id': customer['id'],
                                                 'article': {'type': 'note', 'internal': True, 'body': 'Opened'}}).json()


def _imported(sessions, ticket_id, *tags):
    with sessions() as db:  # what the Zendesk import does: tags straight into the core tables
        set_core_tags(db, ticket_id, list(tags))
        db.commit()


def _tags(client, ticket_id):
    response = client.get(f'/cx/desk/tickets/{ticket_id}/fields')
    assert response.status_code == 200, response.text
    return response.json()['fields']['tags']


def _save_tags(client, native, ticket_id, tags):
    updated_at = native.get(f'/api/v1/tickets/{ticket_id}').json()['updated_at']
    return client.put(f'/cx/desk/tickets/{ticket_id}/fields', json={'updated_at': updated_at, 'tags': tags}, headers=WRITE)


def test_core_tags_show_in_the_desk_and_one_list_is_saved_to_both_stores(desk):
    client, sessions, native, _ = desk
    ticket = _ticket(native)
    other = _ticket(native, 'Other', 'nadia@example.invalid')
    _imported(sessions, ticket['id'], 'zendesk', 'refund')
    assert _tags(client, ticket['id']) == ['refund', 'zendesk']
    listed = {t['id']: t for t in client.get('/cx/desk/tickets?view=all').json()['items']}
    assert listed[ticket['id']]['fields']['tags'] == ['refund', 'zendesk'] and listed[other['id']]['fields']['tags'] == []
    assert [t['id'] for t in client.get('/cx/desk/tickets?view=all&tag=refund').json()['items']] == [ticket['id']]
    assert {i['tag']: i['count'] for i in client.get('/cx/desk/tags').json()['items']} == {'refund': 1, 'zendesk': 1}
    # the agent removes the imported "zendesk" tag and adds "vip": both stores agree afterwards
    saved = _save_tags(client, native, ticket['id'], ['refund', 'vip'])
    assert saved.status_code == 200, saved.text
    assert _tags(client, ticket['id']) == ['refund', 'vip']
    with sessions() as db:
        assert core_tags(db, [ticket['id']])[ticket['id']] == ['refund', 'vip']
    # the core's own search understands tag:
    found = native.get('/api/v1/tickets/search', params={'query': 'tag:vip'}).json()
    assert [t['id'] for t in found] == [ticket['id']]
    assert native.get('/api/v1/tickets/search', params={'query': 'tag:zendesk'}).json() == []


def test_rename_and_delete_change_tickets_in_both_stores_and_customers(desk):
    client, sessions, native, _ = desk
    first = _ticket(native)
    second = _ticket(native, 'Second', 'nadia@example.invalid')
    _imported(sessions, first['id'], 'card')
    assert _save_tags(client, native, second['id'], ['card', 'urgent']).status_code == 200
    person = _customer(client, 'Amina', 'amina@example.invalid')
    assert client.put(f'/cx/desk/customers/{person}/labels', json={'labels': ['card']}, headers=WRITE).status_code == 200
    renamed = client.post('/cx/desk/tags/card/rename', json={'new_tag': 'cards'}, headers=WRITE)
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()['renamed_in'] == 2 and renamed.json()['customers'] == 1
    assert _tags(client, first['id']) == ['cards'] and _tags(client, second['id']) == ['cards', 'urgent']
    assert client.get(f'/cx/desk/customers/{person}/labels').json()['labels'] == ['cards']
    # renaming onto an existing label merges
    assert client.post('/cx/desk/tags/urgent/rename', json={'new_tag': 'cards'}, headers=WRITE).status_code == 200
    assert _tags(client, second['id']) == ['cards']
    deleted = client.post('/cx/desk/tags/cards/delete', json={}, headers=WRITE).json()
    assert deleted['removed_from'] == 2 and deleted['customers'] == 1
    assert _tags(client, first['id']) == [] and _tags(client, second['id']) == []
    with sessions() as db:
        assert 'cards' not in {t.name for t in db.scalars(select(CoreTag))}
        assert db.scalars(select(CoreTicketTag)).all() == []


def test_customer_labels_filter_the_directory_and_survive_a_merge(desk):
    client, _, _, _ = desk
    kept = _customer(client, 'Amina', 'amina@example.invalid')
    duplicate = _customer(client, 'Amina', 'amina.old@example.invalid')
    other = _customer(client, 'Karim', 'karim@example.invalid')
    assert client.get(f'/cx/desk/customers/{kept}/labels').json()['labels'] == []
    assert client.put(f'/cx/desk/customers/{kept}/labels', json={'labels': ['VIP ', 'vip', 'Dhaka']}, headers=WRITE).json()['labels'] == ['vip', 'dhaka']
    assert client.put(f'/cx/desk/customers/{kept}/labels', json={'labels': ['a,b']}, headers=WRITE).status_code == 422
    assert client.put(f'/cx/desk/customers/{kept}/labels', json={'labels': [f'l{n}' for n in range(21)]}, headers=WRITE).status_code == 422
    assert client.put('/cx/desk/customers/987654/labels', json={'labels': ['x']}, headers=WRITE).status_code == 404
    assert client.put(f'/cx/desk/customers/{duplicate}/labels', json={'labels': ['late payer']}, headers=WRITE).status_code == 200
    rows = client.get('/cx/desk/customer-directory?label=vip').json()['items']
    assert [r['id'] for r in rows] == [kept] and rows[0]['labels'] == ['vip', 'dhaka']
    assert other not in [r['id'] for r in client.get('/cx/desk/customer-directory?label=late%20payer').json()['items']]
    assert {i['tag']: i['customers'] for i in client.get('/cx/desk/tags').json()['items']} == {'vip': 1, 'dhaka': 1, 'late payer': 1}
    merged = _merge(client, duplicate, kept)
    assert merged.status_code == 200, merged.text
    assert client.get(f'/cx/desk/customers/{kept}/labels').json()['labels'] == ['vip', 'dhaka', 'late payer']


def test_label_report_counts_tickets_and_customers(desk):
    client, sessions, native, _ = desk
    a = _ticket(native)
    b = _ticket(native, 'Second', 'nadia@example.invalid')
    _ticket(native, 'Third', 'rahim@example.invalid')
    _imported(sessions, a['id'], 'refund')
    assert _save_tags(client, native, b['id'], ['refund', 'card']).status_code == 200
    assert native.put(f'/api/v1/tickets/{b["id"]}', json={'state': 'closed'}).status_code == 200
    person = _customer(client, 'Amina', 'amina@example.invalid')
    client.put(f'/cx/desk/customers/{person}/labels', json={'labels': ['refund', 'vip']}, headers=WRITE)
    report = client.get('/cx/desk/reports/labels?days=7')
    assert report.status_code == 200, report.text
    body = report.json()
    by = {i['label']: i for i in body['items']}
    assert body['tickets_in_window'] == 3 and body['unlabelled_tickets'] == 1
    assert (by['refund']['tickets'], by['refund']['open'], by['refund']['closed'], by['refund']['customers']) == (2, 1, 1, 1)
    assert by['refund']['avg_resolution_hours'] is not None and by['card']['closed'] == 1
    assert (by['vip']['tickets'], by['vip']['customers']) == (0, 1)
    assert [i['label'] for i in body['items']][:1] == ['refund']
    assert client.get('/cx/desk/reports/labels?days=0').status_code == 422


def test_label_colour_and_description_follow_rename_and_go_with_delete(desk):
    client, sessions, native, _ = desk
    ticket = _ticket(native)
    assert _save_tags(client, native, ticket['id'], ['card', 'vip']).status_code == 200
    style = lambda tag: next(t for t in client.get('/cx/desk/tags').json()['items'] if t['tag'] == tag)
    saved = client.put('/cx/desk/tags/Card/style', json={'color': 'red', 'description': '  Card   disputes '}, headers=WRITE)
    assert saved.status_code == 200 and saved.json() == {'tag': 'card', 'color': 'red', 'description': 'Card disputes'}
    assert (style('card')['color'], style('card')['description']) == ('red', 'Card disputes')
    assert style('vip')['color'] is None
    assert client.put('/cx/desk/tags/card/style', json={'color': 'pink'}, headers=WRITE).status_code == 422
    assert client.post('/cx/desk/tags/card/rename', json={'new_tag': 'cards'}, headers=WRITE).status_code == 200
    assert style('cards')['color'] == 'red'
    client.put('/cx/desk/tags/vip/style', json={'color': 'green', 'description': ''}, headers=WRITE)
    assert client.post('/cx/desk/tags/vip/rename', json={'new_tag': 'cards'}, headers=WRITE).status_code == 200
    assert style('cards')['color'] == 'red'  # merging onto a styled label keeps that label's style
    assert client.put('/cx/desk/tags/cards/style', json={'color': None, 'description': ''}, headers=WRITE).json()['color'] is None
    client.put('/cx/desk/tags/cards/style', json={'color': 'blue'}, headers=WRITE)
    assert client.post('/cx/desk/tags/cards/delete', json={}, headers=WRITE).status_code == 200
    assert client.put('/cx/desk/tags/cards/style', json={}, headers=WRITE).status_code == 200  # clearing again is fine
    with sessions() as db:
        rows = db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'label_styles')).all()
        assert rows and all(not r.data.get('color') and not r.data.get('description') for r in rows)
