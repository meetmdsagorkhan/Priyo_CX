"""Round 2.8: each agent chooses which ticket notifications reach the bell, email and the browser."""
import uuid

from sqlalchemy import select

from priyo_bridge.core.models import CoreOutbox

from test_core_accounts import WRITE, core  # noqa: F401  (fixture)
from test_core_events import _agent, _bell, _put, _tick
from test_core_mail import MAILBOX
from test_core_tickets import _fresh_rate_limit, _new_ticket, desk  # noqa: F401  (fixtures)


def _rid():
    return str(uuid.uuid4())


def _prefs(client):
    answer = client.get('/cx/desk/me/notification-preferences')
    assert answer.status_code == 200, answer.text
    return {k['key']: k for k in answer.json()['kinds']}


def _choose(client, **kinds):
    answer = client.put('/cx/desk/me/notification-preferences', json={'preferences': kinds}, headers=WRITE)
    assert answer.status_code == 200, answer.text
    return {k['key']: k for k in answer.json()['kinds']}


def _mails(sessions, recipient):
    with sessions() as db:
        return [(r.request_id, r.payload) for r in db.scalars(select(CoreOutbox).where(
            CoreOutbox.purpose == 'notification', CoreOutbox.recipient == recipient).order_by(CoreOutbox.id))]


def _mailbox(client):
    created = client.post('/cx/core/mail/accounts', json=MAILBOX, headers=WRITE)
    assert created.status_code == 200, created.text


def _switch(client, key, value):
    saved = client.put(f'/cx/core/config/{key}', json={'value': value}, headers=WRITE)
    assert saved.status_code == 200, saved.text


def test_defaults_choices_and_refusals(desk):
    client, portal, sessions, customer_id = desk
    prefs = _prefs(client)
    # Wave 3 G1 added the sla_warning/sla_breach kinds (with defaults).
    assert list(prefs) == ['assigned', 'mention', 'customer_reply', 'snooze_ended', 'new_ticket', 'status_changed', 'email_failed', 'sla_warning', 'sla_breach']
    assert prefs['mention']['bell'] and prefs['mention']['email'] and prefs['mention']['browser']
    assert prefs['new_ticket']['bell']  # D41: fresh workspace is not silent
    assert prefs['mention']['email_available'] is False and 'switched off' in prefs['mention']['email_why_not']
    assert prefs['assigned']['email_available'] is True  # the existing assignment-email switch is on by default
    # browser needs the bell
    changed = _choose(client, customer_reply={'bell': False, 'email': False, 'browser': True})
    assert changed['customer_reply']['browser'] is False and changed['mention']['bell'] is True
    assert client.put('/cx/desk/me/notification-preferences', json={'preferences': {'lunch': {}}}, headers=WRITE).status_code == 422
    assert client.put('/cx/desk/me/notification-preferences', json={'preferences': {'mention': {'bell': True, 'sms': True}}},
                      headers=WRITE).status_code == 422
    # choices are per agent
    _, rafi = _agent(client, sessions)
    assert _prefs(rafi)['customer_reply']['bell'] is True


def test_bell_off_hides_the_notice_and_email_follows_the_switches(desk):
    client, portal, sessions, customer_id = desk
    rafi_id, rafi = _agent(client, sessions)
    _tick(client)
    ticket = _new_ticket(client, customer_id)
    note = client.post(f"/cx/desk/tickets/{ticket['id']}/messages",
                       json={'request_id': _rid(), 'mode': 'note', 'body': '@Rafi please look', 'mentions': [rafi_id]}, headers=WRITE)
    assert note.status_code == 200 and note.json()['mentioned'] == [rafi_id]
    assert [i['kind'] for i in _bell(rafi)] == ['mention']
    assert _mails(sessions, 'rafi@priyo.example') == []  # helpdesk switch off: no email
    # switch on, but no sending mailbox yet: still nothing
    _switch(client, 'notify_email', True)
    client.post(f"/cx/desk/tickets/{ticket['id']}/messages",
                json={'request_id': _rid(), 'mode': 'note', 'body': '@Rafi again', 'mentions': [rafi_id]}, headers=WRITE)
    assert _mails(sessions, 'rafi@priyo.example') == []
    _mailbox(client)
    _switch(client, 'notify_link_base', 'https://cx.example.com/')
    third = client.post(f"/cx/desk/tickets/{ticket['id']}/messages",
                        json={'request_id': _rid(), 'mode': 'note', 'body': 'Secret customer detail @Rafi', 'mentions': [rafi_id]},
                        headers=WRITE)
    assert third.status_code == 200
    [(request_id, payload)] = _mails(sessions, 'rafi@priyo.example')
    assert request_id.startswith('notify:n') and 'mentioned you' in payload['subject']
    assert f"https://cx.example.com/priyo/workspace/#tickets?ticket={ticket['id']}" in payload['body']
    assert 'Secret customer detail' not in payload['body']
    # Rafi turns the bell off for mentions but keeps email: no bell item, still an email, once.
    _choose(rafi, mention={'bell': False, 'email': True, 'browser': True})
    before = len(_bell(rafi))
    client.post(f"/cx/desk/tickets/{ticket['id']}/messages",
                json={'request_id': _rid(), 'mode': 'note', 'body': '@Rafi fourth', 'mentions': [rafi_id]}, headers=WRITE)
    assert len(_bell(rafi)) == before and len(_mails(sessions, 'rafi@priyo.example')) == 2
    # both off: nothing at all
    _choose(rafi, mention={'bell': False, 'email': False, 'browser': False})
    client.post(f"/cx/desk/tickets/{ticket['id']}/messages",
                json={'request_id': _rid(), 'mode': 'note', 'body': '@Rafi fifth', 'mentions': [rafi_id]}, headers=WRITE)
    assert len(_bell(rafi)) == before and len(_mails(sessions, 'rafi@priyo.example')) == 2


def test_assignment_email_respects_the_agents_choice(desk):
    client, portal, sessions, customer_id = desk
    _mailbox(client)
    rafi_id, rafi = _agent(client, sessions)
    first = _new_ticket(client, customer_id)
    assert _put(client, first['id'], owner_id=rafi_id).status_code == 200
    assert len(_mails(sessions, 'rafi@priyo.example')) == 1  # existing switch on, Rafi's default on
    _choose(rafi, assigned={'bell': True, 'email': False, 'browser': True})
    second = _new_ticket(client, customer_id, title='Second')
    assert _put(client, second['id'], owner_id=rafi_id).status_code == 200
    assert len(_mails(sessions, 'rafi@priyo.example')) == 1
    _tick(client)
    # D41 (wave1 gap-fix): the first tick processes the recent backlog, so
    # both pre-tick assignments reach the bell (email choice still honoured).
    assert sorted(i['kind'] for i in _bell(rafi)) == ['assigned', 'assigned']
    third = _new_ticket(client, customer_id, title='Third')
    assert _put(client, third['id'], owner_id=rafi_id).status_code == 200
    _tick(client)
    assert sorted(i['kind'] for i in _bell(rafi)) == ['assigned', 'assigned', 'assigned']
    assert len(_mails(sessions, 'rafi@priyo.example')) == 1  # the background never emails assignments


def test_new_unowned_ticket_tells_agents_who_asked(desk):
    client, portal, sessions, customer_id = desk
    rafi_id, rafi = _agent(client, sessions)
    _choose(rafi, new_ticket={'bell': True, 'email': False, 'browser': True})
    _tick(client)
    created = portal.post('/cx/portal/tickets', json={'request_id': _rid(), 'title': 'Card blocked', 'body': 'Help', 'group_id': 1},
                          headers=WRITE)
    assert created.status_code in (200, 201), created.text
    _tick(client)
    _tick(client)
    notes = [i for i in _bell(rafi) if i['kind'] == 'new_ticket']
    assert len(notes) == 1 and 'Card blocked' in notes[0]['title']
    assert [i for i in _bell(client) if i['kind'] == 'new_ticket']  # D41: default bell on for everyone
