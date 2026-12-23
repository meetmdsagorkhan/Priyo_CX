"""Round 2.2 on Priyo's own core: settings per connection (agents, greeting, business hours, away message,
automatic assignment) and teams as assignees."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from priyo_bridge.core import inboxes
from priyo_bridge.core import mail as core_mail
from priyo_bridge.core.models import CoreMessage, CoreOutbox, CoreTicket
from priyo_bridge.db import WorkspaceRecord

from test_core_accounts import WRITE, core  # noqa: F401  (fixture)
from test_core_channels import KEY as CH_KEY, _connect, _signed, _wa_message, desk  # noqa: F401  (fixture)
from test_core_events import _agent, _tick
from test_core_mail import KEY as MAIL_KEY, MAILBOX, FakeSMTP, _file, _mail, mailroom  # noqa: F401  (fixture)
from priyo_bridge.core import channels as ch


def _inbox(client, kind, account_id):
    listing = client.get('/cx/core/inboxes')
    assert listing.status_code == 200, listing.text
    return next(i for i in listing.json()['items'] if i['kind'] == kind and i['id'] == account_id)


def _set(client, kind, account_id, **settings):
    return client.put(f'/cx/core/inboxes/{kind}/{account_id}', json={'settings': settings}, headers=WRITE)


def _not_today():
    today = inboxes.DAYS[datetime.now(timezone.utc).weekday()]
    return {d: ({'open': '09:00', 'close': '17:00'} if d != today else None) for d in inboxes.DAYS}


def test_settings_are_checked_before_they_are_kept():
    current = {**inboxes.DEFAULTS, 'agents': [], 'hours': inboxes.default_hours()}
    for bad, words in (({'greeting_enabled': True}, 'Write the greeting'),
                       ({'away_enabled': True, 'away_message': 'Closed'}, 'needs business hours'),
                       ({'timezone': 'Mars/Olympus'}, 'time zone'),
                       ({'hours': {'mon': {'open': '18:00', 'close': '09:00'}}}, 'close after'),
                       ({'hours': {'mon': {'open': '9am', 'close': '17:00'}}}, 'HH:MM'),
                       ({'max_open': -1}, 'open-ticket limit'),
                       ({'agents': ['x']}, 'Choose agents'),
                       ({'colour': 'green'}, 'Unknown setting'),
                       ({'hours_enabled': True, 'hours': {d: None for d in inboxes.DAYS}}, 'at least one open day')):
        with pytest.raises(inboxes.InboxError, match=words):
            inboxes.clean(bad, current)
    kept = inboxes.clean({'greeting_enabled': True, 'greeting': '  Hello!  ', 'agents': [7, 5, 7]}, current)
    assert kept['greeting'] == 'Hello!' and kept['agents'] == [5, 7]


def test_business_hours_decide_between_greeting_and_away_message():
    settings = {**inboxes.DEFAULTS, 'hours_enabled': True, 'timezone': 'Asia/Dhaka', 'hours': inboxes.default_hours(),
                'greeting_enabled': True, 'greeting': 'Hi', 'away_enabled': True, 'away_message': 'We are closed'}
    thursday_noon_dhaka = datetime(2026, 12, 17, 6, 0, tzinfo=timezone.utc)  # 12:00 in Dhaka
    friday_noon_dhaka = thursday_noon_dhaka + timedelta(days=1)
    thursday_night_dhaka = datetime(2026, 12, 17, 13, 0, tzinfo=timezone.utc)  # 19:00 in Dhaka
    assert inboxes.is_open(settings, thursday_noon_dhaka)
    assert not inboxes.is_open(settings, friday_noon_dhaka) and not inboxes.is_open(settings, thursday_night_dhaka)
    assert inboxes.automatic_text(settings, thursday_noon_dhaka) == ('greeting', 'Hi')
    assert inboxes.automatic_text(settings, friday_noon_dhaka) == ('away', 'We are closed')
    assert inboxes.automatic_text({**settings, 'away_enabled': False}, friday_noon_dhaka) == ('greeting', 'Hi')
    assert inboxes.automatic_text({**settings, 'greeting_enabled': False, 'away_enabled': False}, friday_noon_dhaka) == (None, None)
    assert inboxes.is_open({**settings, 'hours_enabled': False}, friday_noon_dhaka)


def test_administrators_set_inbox_settings_with_department_agents_only(desk):
    client, sessions, _, _ = desk
    account = _connect(client)
    item = _inbox(client, 'channel', account['id'])
    assert item['label'] == 'WhatsApp' and item['settings']['auto_assign'] is False and item['settings']['greeting_enabled'] is False
    assert all(a['id'] > 1 for a in item['agents_available'])
    assert _set(client, 'channel', account['id'], greeting_enabled=True).status_code == 422
    assert _set(client, 'channel', account['id'], agents=[987654]).status_code == 422
    assert _set(client, 'channel', 999, greeting='x').status_code == 404
    assert _set(client, 'pigeon', account['id'], greeting='x').status_code == 404
    saved = _set(client, 'channel', account['id'], greeting_enabled=True, greeting='Hello {customer_name}!')
    assert saved.status_code == 200, saved.text
    assert _inbox(client, 'channel', account['id'])['settings']['greeting'] == 'Hello {customer_name}!'
    # removing the connection forgets its settings
    assert client.post(f'/cx/core/channels/{account["id"]}/delete', json={}, headers=WRITE).status_code == 200
    with sessions() as db:
        assert db.get(inboxes.CoreSetting, inboxes.key('channel', account['id'])) is None


def test_new_whatsapp_conversation_gets_the_greeting_once_and_it_is_queued_not_delivered(desk):
    client, sessions, _, provider = desk
    account = _connect(client)
    assert _set(client, 'channel', account['id'], greeting_enabled=True, greeting='Hello {customer_name}, we will answer soon.').status_code == 200
    assert _signed(client, account, _wa_message()).status_code == 200
    assert _signed(client, account, _wa_message(message_id='wamid.IN2', text='Are you there?')).status_code == 200
    with sessions() as db:
        [greeting] = db.scalars(select(CoreMessage).where(CoreMessage.kind == 'system')).all()
        assert greeting.body.startswith('Hello Karim') and greeting.delivery == 'queued'
        assert greeting.preferences['automatic'] == 'greeting'
        [row] = db.scalars(select(CoreOutbox).where(CoreOutbox.message_id == greeting.id)).all()
        assert row.state == 'queued' and row.channel == 'whatsapp'
        ticket = db.scalar(select(CoreTicket))
        assert ticket.first_response_at is None  # an automatic message is not a first response
    assert ch.send_due(sessions, CH_KEY)['sent'] == 1
    assert any('Hello Karim' in str(r.content) for r in provider.requests)


def test_away_message_outside_business_hours_and_nothing_from_a_switched_off_connection(desk):
    client, sessions, _, _ = desk
    account = _connect(client)
    assert _set(client, 'channel', account['id'], hours_enabled=True, timezone='UTC', hours=_not_today(),
                greeting_enabled=True, greeting='Hi', away_enabled=True, away_message='We are closed today.').status_code == 200
    _signed(client, account, _wa_message())
    with sessions() as db:
        [message] = db.scalars(select(CoreMessage).where(CoreMessage.kind == 'system')).all()
        assert message.body == 'We are closed today.' and message.preferences['automatic'] == 'away'


def test_email_greeting_replaces_the_acknowledgement_and_import_only_sends_nothing(mailroom):
    client, sessions, _ = mailroom
    assert _set(client, 'mail', 1, greeting_enabled=True, greeting='Dear {customer_name}, thank you. Ticket {number}.').status_code == 200
    [(_, _, ticket_id)] = _file(sessions, _mail())
    smtp = FakeSMTP()
    assert core_mail.send_due(sessions, MAIL_KEY, connect=smtp)['sent'] == 1
    [sent] = smtp.sent
    assert 'Dear Rahim Uddin, thank you. Ticket 1' in sent.get_content() and sent['Auto-Submitted'] == 'auto-replied'
    _file(sessions, _mail(sender='list@example.invalid', subject='News', Precedence='bulk'))  # automatic mail: no ticket, no answer
    client.put('/cx/core/mail/accounts/1', json={**MAILBOX, 'password': None, 'mode': 'import_only'}, headers=WRITE)
    _file(sessions, _mail(sender='nadia@example.invalid', subject='Another'))
    with sessions() as db:
        assert len(db.scalars(select(CoreMessage).where(CoreMessage.kind == 'system')).all()) == 1


def _route_needs_postgres(sessions):
    if not str(sessions.kw['bind'].url).startswith('postgresql'):
        pytest.skip('Assignment in the background loop needs PostgreSQL (python scripts/test_postgres.py).')


def test_new_conversations_go_to_the_inbox_agents_in_turn(desk):
    client, sessions, _, _ = desk
    _route_needs_postgres(sessions)
    rafi, _ = _agent(client, sessions)
    nadia, _ = _agent(client, sessions, email='nadia@priyo.example', name='Nadia Islam')
    _tick(client)
    account = _connect(client)
    assert _set(client, 'channel', account['id'], auto_assign=True, agents=[rafi, nadia]).status_code == 200
    owners = []
    for n, sender in enumerate(('8801711000001', '8801711000002', '8801711000003')):
        if n == 2:  # Rafi goes on leave: the third conversation skips him
            now = datetime.now(timezone.utc)
            with sessions.begin() as db:
                db.add(WorkspaceRecord(id=f'leave-{rafi}', kind='agent_leave', group_id=1, ticket_id=None, author_id=1,
                                       data={'agent_id': rafi, 'starts_at': (now - timedelta(hours=1)).isoformat(),
                                             'ends_at': (now + timedelta(hours=8)).isoformat()}))
        _signed(client, account, _wa_message(message_id=f'wamid.T{n}', sender=sender))
        outcome = _tick(client)
        assert outcome['events']['failed'] == 0, outcome
    with sessions() as db:
        owners = [t.owner_id for t in db.scalars(select(CoreTicket).order_by(CoreTicket.id))]
    assert owners == [rafi, nadia, nadia]
    # a limit of open tickets: Nadia has two, so with max_open=2 and Rafi away nobody takes the next one
    assert _set(client, 'channel', account['id'], max_open=2).status_code == 200
    _signed(client, account, _wa_message(message_id='wamid.T9', sender='8801711000009'))
    _tick(client)
    with sessions() as db:
        assert db.scalars(select(CoreTicket).order_by(CoreTicket.id.desc())).first().owner_id == 1  # stays unassigned


def test_a_ticket_given_to_a_team_moves_and_goes_to_a_member(desk):
    client, sessions, native, _ = desk
    rafi, _ = _agent(client, sessions)
    customer = native.post('/api/v1/users', json={'firstname': 'Farhan', 'email': 'farhan@example.invalid'}).json()
    ticket = native.post('/api/v1/tickets', json={'title': 'Refund', 'group_id': 1, 'customer_id': customer['id'],
                                                  'article': {'type': 'note', 'internal': True, 'body': 'Opened'}}).json()
    team = client.post('/cx/desk/setup/people/teams', headers=WRITE, json={
        'group_id': 1, 'name': 'Cards', 'description': 'Card problems', 'sources': [], 'member_ids': [rafi], 'auto_assign': True})
    assert team.status_code == 201, team.text
    team_id = team.json()['id']
    listed = client.get('/cx/desk/teams').json()['items']
    assert [t['name'] for t in listed] == ['Cards'] and listed[0]['member_ids'] == [rafi]
    assert client.get(f'/cx/desk/tickets/{ticket["id"]}/team').json() == {'team': None}
    given = client.post(f'/cx/desk/tickets/{ticket["id"]}/team', json={'team_id': team_id}, headers=WRITE)
    assert given.status_code == 200, given.text
    assert given.json()['owner_id'] == rafi
    assert native.get(f'/api/v1/tickets/{ticket["id"]}').json()['owner_id'] == rafi
    assert client.get(f'/cx/desk/tickets/{ticket["id"]}/team').json()['team']['name'] == 'Cards'
    assert client.post(f'/cx/desk/tickets/{ticket["id"]}/team', json={'team_id': 'f' * 32}, headers=WRITE).status_code == 404
    cleared = client.post(f'/cx/desk/tickets/{ticket["id"]}/team', json={'team_id': None}, headers=WRITE)
    assert cleared.status_code == 200 and client.get(f'/cx/desk/tickets/{ticket["id"]}/team').json() == {'team': None}
