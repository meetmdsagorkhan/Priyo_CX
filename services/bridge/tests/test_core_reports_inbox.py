"""Round 2.10: inbox, team and satisfaction reports on the local core."""
from priyo_bridge.db import CustomerSatisfaction

from test_core_accounts import WRITE, _fresh_rate_limit, core  # noqa: F401  (fixtures)
from test_core_channels import _connect, _signed, _wa_message, desk  # noqa: F401  (fixture)
from test_core_events import _agent


def _note_ticket(native, customer_id, title='Refund'):
    return native.post('/api/v1/tickets', json={'title': title, 'group_id': 1, 'customer_id': customer_id,
                                                'article': {'type': 'note', 'internal': True, 'body': 'Opened'}}).json()


def _rate(sessions, ticket_id, customer_id, rating, comment=''):
    with sessions() as db:
        db.add(CustomerSatisfaction(ticket_id=ticket_id, customer_id=customer_id, group_id=1, rating=rating, comment=comment))
        db.commit()


def test_inbox_report_counts_tickets_per_connection_and_channel(desk):
    client, sessions, native, _ = desk
    account = _connect(client)
    _signed(client, account, _wa_message())
    customer = native.post('/api/v1/users', json={'firstname': 'Farhan', 'email': 'farhan@example.invalid'}).json()
    _note_ticket(native, customer['id'])
    wa_ticket = client.get('/cx/desk/tickets?view=all&source=whatsapp').json()['items'][0]
    _rate(sessions, wa_ticket['id'], customer['id'], 5)
    report = client.get('/cx/desk/reports/inboxes?days=7').json()
    assert report['tickets_in_window'] == 2 and report['capped'] is False
    by_key = {i['key']: i for i in report['items']}
    whatsapp = by_key[f"channel:{account['id']}"]
    assert (whatsapp['tickets'], whatsapp['open'], whatsapp['channel'], whatsapp['csat_responses'], whatsapp['csat_average']) == \
        (1, 1, 'WhatsApp', 1, 5.0)
    assert by_key['other:note']['name'] == 'Created by an agent' and by_key['other:note']['tickets'] == 1
    assert client.get('/cx/desk/reports/inboxes?days=0').status_code == 422


def test_team_report_counts_tickets_given_to_each_team(desk):
    client, sessions, native, _ = desk
    rafi, _ = _agent(client, sessions)
    customer = native.post('/api/v1/users', json={'firstname': 'Farhan', 'email': 'farhan@example.invalid'}).json()
    given, other = _note_ticket(native, customer['id']), _note_ticket(native, customer['id'], 'Other')
    team = client.post('/cx/desk/setup/people/teams', headers=WRITE, json={
        'group_id': 1, 'name': 'Cards', 'description': '', 'sources': [], 'member_ids': [rafi], 'auto_assign': False}).json()
    assert client.post(f"/cx/desk/tickets/{given['id']}/team", json={'team_id': team['id']}, headers=WRITE).status_code == 200
    items = client.get('/cx/desk/reports/teams?days=7').json()['items']
    assert [(i['name'], i['tickets'], i['members']) for i in items] == [('Cards', 1, 1), ('No team', 1, None)]
    assert other['id'] != given['id']


def test_satisfaction_report_by_department_agent_and_channel(desk):
    client, sessions, native, _ = desk
    rafi, _ = _agent(client, sessions, name='Rafi Ahmed')
    customer = native.post('/api/v1/users', json={'firstname': 'Farhan', 'email': 'farhan@example.invalid'}).json()
    first, second, third = (_note_ticket(native, customer['id'], t) for t in ('A', 'B', 'C'))
    native.put(f"/api/v1/tickets/{first['id']}", json={'owner_id': rafi})
    _rate(sessions, first['id'], customer['id'], 5, 'Quick and kind')
    _rate(sessions, second['id'], customer['id'], 2, 'Too slow')
    _rate(sessions, third['id'], customer['id'], 4)
    answer = client.get('/cx/desk/reports/satisfaction?days=30')
    assert answer.status_code == 200, answer.text
    report = answer.json()
    assert (report['responses'], report['average'], report['satisfied_percent']) == (3, 3.67, 66.7)
    assert report['distribution'] == {'1': 0, '2': 1, '3': 0, '4': 1, '5': 1}
    assert [(d['key'], d['responses']) for d in report['by_department']] == [(1, 3)]
    agents = {a['name']: a for a in report['by_agent']}
    assert agents['Rafi Ahmed']['average'] == 5.0 and agents['Nobody']['responses'] == 2
    assert [c['comment'] for c in report['comments']] and {c['comment'] for c in report['comments']} == {'Quick and kind', 'Too slow'}
    assert report['by_channel'][0]['name'] == 'Created by an agent'


def test_my_teams_tickets_filter(desk):
    client, sessions, native, _ = desk
    me = client.get('/cx/me').json()['id']
    rafi, _ = _agent(client, sessions)
    customer = native.post('/api/v1/users', json={'firstname': 'Farhan', 'email': 'farhan@example.invalid'}).json()
    mine, theirs, none = (_note_ticket(native, customer['id'], t) for t in ('Mine', 'Theirs', 'None'))
    def team(name, members):
        return client.post('/cx/desk/setup/people/teams', headers=WRITE, json={
            'group_id': 1, 'name': name, 'description': '', 'sources': [], 'member_ids': members, 'auto_assign': False}).json()
    cards, loans = team('Cards', [me, rafi]), team('Loans', [rafi])
    for ticket, t in ((mine, cards), (theirs, loans)):
        assert client.post(f"/cx/desk/tickets/{ticket['id']}/team", json={'team_id': t['id']}, headers=WRITE).status_code == 200
    ids = lambda q: [i['id'] for i in client.get('/cx/desk/tickets?view=all&' + q).json()['items']]
    assert ids('team=mine') == [mine['id']]
    assert ids(f"team={loans['id']}") == [theirs['id']]
    assert ids(f"team=mine&q=id:{theirs['id']}") == []
    assert none['id'] in ids('view=all')
    assert client.get('/cx/desk/tickets?team=bad').status_code == 422


def test_ticket_panel_shows_the_customers_rating_and_comment(desk):
    client, sessions, native, _ = desk
    customer = native.post('/api/v1/users', json={'firstname': 'Farhan', 'email': 'farhan@example.invalid'}).json()
    ticket = _note_ticket(native, customer['id'])
    assert client.get(f"/cx/desk/tickets/{ticket['id']}/satisfaction").json() == {'rating': None, 'comment': '', 'created_at': None}
    _rate(sessions, ticket['id'], customer['id'], 2, 'Took three days.')
    got = client.get(f"/cx/desk/tickets/{ticket['id']}/satisfaction").json()
    assert (got['rating'], got['comment']) == (2, 'Took three days.') and got['created_at']
    assert client.get('/cx/desk/tickets/999999/satisfaction').status_code in (403, 404)
