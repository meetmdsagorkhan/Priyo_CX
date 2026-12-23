"""Setup for the local core in the browser: staff, departments, saved replies and switches (administrators only)."""
import pytest

from priyo_bridge.core import auth as core_auth

from test_core_accounts import WRITE, _activate, _admin, _login, core  # noqa: F401  (fixture)


@pytest.fixture(autouse=True)
def _fresh_rate_limit():
    core_auth._attempts.clear()
    yield
    core_auth._attempts.clear()


@pytest.fixture
def admin(core):
    client, sessions = core
    _, token = _admin(sessions)
    _activate(client, token)
    assert _login(client).status_code == 200
    return client


def test_invite_an_agent_who_then_signs_in_and_sees_only_their_department(admin):
    client = admin
    dept = client.post('/cx/core/departments', json={'name': 'Cards'}, headers=WRITE)
    assert dept.status_code == 201, dept.text
    invited = client.post('/cx/core/staff', json={'email': 'Tania@Priyo.example', 'firstname': 'Tania', 'departments': {str(dept.json()['id']): 'full'}},
                          headers=WRITE)
    assert invited.status_code == 201, invited.text
    staff, link = invited.json()['staff'], invited.json()['link']
    assert staff['email'] == 'tania@priyo.example' and staff['password_set'] is False and '#reset=' in link
    assert client.post('/cx/core/staff', json={'email': 'tania@priyo.example', 'firstname': 'T'}, headers=WRITE).status_code == 409
    client.post('/cx/auth/logout', headers=WRITE)
    assert _activate(client, link.split('#reset=')[1], 'blue kettle 7781').status_code == 200
    assert _login(client, 'tania@priyo.example', 'blue kettle 7781').status_code == 200
    assert [g['name'] for g in client.get('/cx/groups').json()] == ['Cards']
    assert client.get('/cx/core/staff').status_code == 403  # agents do not manage staff


def test_deactivating_signs_out_and_last_admin_is_kept(admin):
    client = admin
    me = next(s for s in client.get('/cx/core/staff').json()['items'] if s['admin'])
    assert client.put(f'/cx/core/staff/{me["id"]}', json={'admin': False}, headers=WRITE).status_code == 409
    invited = client.post('/cx/core/staff', json={'email': 'rafi@priyo.example', 'firstname': 'Rafi', 'departments': {'1': 'change'}}, headers=WRITE).json()
    off = client.put(f'/cx/core/staff/{invited["staff"]["id"]}', json={'active': False}, headers=WRITE)
    assert off.status_code == 200 and off.json()['active'] is False
    again = client.post(f'/cx/core/staff/{invited["staff"]["id"]}/invite', json={}, headers=WRITE)
    assert again.status_code == 404  # no links for a deactivated person


def test_saved_replies_reach_the_desk(admin):
    import uuid
    client = admin
    made = client.post('/cx/core/replies', json={'name': 'Refund timeline', 'keywords': 'refund', 'content': 'Refunds take 3-5 working days.'},
                       headers=WRITE)
    assert made.status_code == 201, made.text
    customer = client.post('/cx/desk/customers', json={'request_id': str(uuid.uuid4()), 'firstname': 'Lima', 'email': 'lima@example.invalid', 'phone': ''},
                           headers=WRITE).json()['customer']
    ticket = client.post('/cx/desk/tickets', json={'request_id': str(uuid.uuid4()), 'title': 'Refund', 'body': 'Asked about refund', 'group_id': 1,
                                                  'customer_id': customer['id'], 'kind': 'note'}, headers=WRITE).json()['ticket']
    listing = client.get(f'/cx/desk/tickets/{ticket["id"]}/saved-replies')
    assert listing.status_code == 200, listing.text
    assert [r['name'] for r in listing.json()['items']] == ['Refund timeline']
    assert client.post(f'/cx/core/replies/{made.json()["id"]}/delete', json={}, headers=WRITE).json() == {'deleted': True}



def test_saved_reply_fills_the_simple_placeholders(admin):
    import uuid
    client = admin
    made = client.post('/cx/core/replies', json={'name': 'Greeting', 'keywords': 'hello',
                                                 'content': 'Hello {customer_first_name} ({customer_name}), ticket #{number}: {title}. {unknown} stays.'},
                       headers=WRITE)
    assert made.status_code == 201, made.text
    customer = client.post('/cx/desk/customers', json={'request_id': str(uuid.uuid4()), 'firstname': 'Lima', 'lastname': 'Akter',
                                                       'email': 'lima2@example.invalid', 'phone': ''}, headers=WRITE).json()['customer']
    ticket = client.post('/cx/desk/tickets', json={'request_id': str(uuid.uuid4()), 'title': 'Card', 'body': 'Asked', 'group_id': 1,
                                                  'customer_id': customer['id'], 'kind': 'note'}, headers=WRITE).json()['ticket']
    reply = client.get(f'/cx/desk/tickets/{ticket["id"]}/saved-replies/{made.json()["id"]}').json()
    assert reply['body'] == f'Hello Lima (Lima Akter), ticket #{ticket["number"]}: Card. {{unknown}} stays.'
    assert reply['insertable'] is True

def test_switches(admin):
    client = admin
    items = {i['key']: i['value'] for i in client.get('/cx/core/settings').json()['items']}
    assert items['email_ack_new_ticket'] is True and items['user_create_account'] is False
    assert client.put('/cx/core/settings/user_create_account', json={'value': True}, headers=WRITE).json()['value'] is True
    assert client.get('/api/v1/signshow').status_code == 404  # not a bridge route; the setting is read by the core
    assert client.put('/cx/core/settings/product_name', json={'value': True}, headers=WRITE).status_code == 404


def test_saved_reply_text_from_the_ticket_is_never_read_as_a_placeholder(admin):
    import uuid
    client = admin
    made = client.post('/cx/core/replies', json={'name': 'About', 'keywords': 'about', 'content': 'About “{title}” for #{ticket.customer.firstname}.'},
                       headers=WRITE).json()
    customer = client.post('/cx/desk/customers', json={'request_id': str(uuid.uuid4()), 'firstname': 'Nila', 'email': 'nila@example.invalid', 'phone': ''},
                           headers=WRITE).json()['customer']
    ticket = client.post('/cx/desk/tickets', json={'request_id': str(uuid.uuid4()), 'title': 'Help #{ticket.customer.email} {agent_name}', 'body': 'x',
                                                  'group_id': 1, 'customer_id': customer['id'], 'kind': 'note'}, headers=WRITE).json()['ticket']
    reply = client.get(f'/cx/desk/tickets/{ticket["id"]}/saved-replies/{made["id"]}').json()
    assert reply['body'] == 'About “Help #{ticket.customer.email} {agent_name}” for Nila.'
    assert reply['insertable'] is True
