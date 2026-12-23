"""Round 2.6: custom attribute values on tickets, and macros that assign, label, reply and set attributes."""
import uuid

from sqlalchemy import select

from priyo_bridge.core.models import CoreMessage, CoreOutbox, CoreTicket

from test_core_accounts import WRITE, core  # noqa: F401  (fixture)
from test_core_mail import _file, _fresh_rate_limit, _mail, mailroom  # noqa: F401  (fixtures)

FIELDS = '/cx/desk/setup/custom/fields'


def _field(client, label, field_type, **extra):
    made = client.post(FIELDS, headers=WRITE, json={'group_id': 1, 'module': 'ticket', 'name': label.lower().replace(' ', '_'),
                                                    'label': label, 'field_type': field_type, **extra})
    assert made.status_code == 201, made.text
    return made.json()['id']


def _apply(client, ticket_id, macro_id, request_id=None):
    return client.post(f'/cx/desk/tickets/{ticket_id}/macros/{macro_id}', headers=WRITE,
                       json={'request_id': request_id or str(uuid.uuid4())})


def _admin_id(sessions):
    from priyo_bridge.core.models import CoreUser
    with sessions() as db:
        return db.scalars(select(CoreUser.id).where(CoreUser.email == 'admin@priyo.example')).one()


def _macro(client, **body):
    return client.post('/cx/desk/macros', headers=WRITE, json={'group_id': 1, 'title': 'Test macro', **body})


def test_attribute_values_are_checked_stored_and_permissioned(mailroom):
    client, sessions, _ = mailroom
    [(_, _, ticket_id)] = _file(sessions, _mail())
    order = _field(client, 'Order number', 'text', required=True)
    amount = _field(client, 'Refund amount', 'currency')
    kind = _field(client, 'Card type', 'dropdown', options=['Visa', 'Mastercard'])
    tags = _field(client, 'Affected apps', 'multiselect', options=['Pay', 'Shop', 'Ride'])
    urgent = _field(client, 'VIP', 'checkbox')
    lookup = _field(client, 'Linked account', 'lookup')
    path = f'/cx/desk/tickets/{ticket_id}/attributes'
    read = client.get(path).json()
    assert [i['label'] for i in read['items']] == ['Order number', 'Refund amount', 'Card type', 'Affected apps', 'VIP', 'Linked account']
    assert read['missing_required'] == ['Order number']
    assert next(i for i in read['items'] if i['id'] == lookup)['editable'] is False
    # bad values are refused with the reason, nothing stored
    for values, reason in [({kind: 'Amex'}, 'options'), ({amount: 'ten'}, 'number'), ({urgent: 'yes'}, 'yes/no'),
                           ({lookup: 'x'}, 'Links to another record'), ({'nope': 1}, 'does not exist')]:
        refused = client.put(path, headers=WRITE, json={'values': values})
        assert refused.status_code == 422 and reason in refused.json()['detail'], refused.text
    assert client.get(path).json()['missing_required'] == ['Order number']
    saved = client.put(path, headers=WRITE, json={'values': {order: ' A-1001 ', amount: '12.5', kind: 'Visa',
                                                             tags: ['Ride', 'Pay'], urgent: True}})
    assert saved.status_code == 200, saved.text
    values = {i['id']: i['value'] for i in saved.json()['items']}
    assert values[order] == 'A-1001' and values[amount] == '12.50' and values[tags] == ['Pay', 'Ride'] and values[urgent] is True
    assert saved.json()['missing_required'] == []
    # clearing a value
    cleared = client.put(path, headers=WRITE, json={'values': {kind: None}}).json()
    assert {i['id']: i['value'] for i in cleared['items']}[kind] is None
    # Read Only for this profile: shown, not changeable; Don't show: not listed
    client.put('/cx/desk/setup/custom/field-permissions', headers=WRITE, json={'group_id': 1, 'permissions': {
        amount: {'Support Administrator': 'read_only'}, urgent: {'Support Administrator': 'hidden'}}})
    items = {i['id']: i for i in client.get(path).json()['items']}
    assert items[amount]['editable'] is False and urgent not in items
    assert client.put(path, headers=WRITE, json={'values': {amount: '1'}}).status_code == 403


def test_macro_definitions_are_checked(mailroom):
    client, _, _ = mailroom
    kind = _field(client, 'Card type', 'dropdown', options=['Visa', 'Mastercard'])
    assert _macro(client).status_code == 422  # does nothing
    assert _macro(client, state_id=3).status_code == 422  # snooze without hours
    assert _macro(client, owner='agent').status_code == 422
    assert _macro(client, owner='me', team_id='x' * 32).status_code == 422
    assert _macro(client, add_labels=['refund'], remove_labels=['refund']).status_code == 422
    assert _macro(client, attributes={kind: 'Amex'}).status_code == 422
    made = _macro(client, title='Refund done', add_labels=['Refund'], attributes={kind: 'Visa'}, owner='me')
    assert made.status_code == 201, made.text
    body = made.json()
    assert body['add_labels'] == ['refund'] and body['attributes'] == {kind: 'Visa'}
    edited = client.put(f"/cx/desk/macros/{body['id']}", headers=WRITE,
                        json={'group_id': 1, 'title': 'Refund done', 'priority_id': 3})
    assert edited.status_code == 200 and edited.json()['version'] == 2 and edited.json()['add_labels'] == []


def test_macro_replies_assigns_labels_and_sets_attributes_once(mailroom):
    client, sessions, _ = mailroom
    admin_id = _admin_id(sessions)
    [(_, _, ticket_id)] = _file(sessions, _mail(body='My refund has not arrived.'))
    kind = _field(client, 'Card type', 'dropdown', options=['Visa', 'Mastercard'])
    client.put(f'/cx/desk/tickets/{ticket_id}/fields', headers=WRITE,
               json={'tags': ['waiting', 'billing'], 'updated_at': client.get(f'/cx/desk/tickets/{ticket_id}').json()['ticket']['updated_at']})
    macro = _macro(client, title='Refund sent', state_id=3, snooze_hours=48, priority_id=3, note_body='Refund checked.',
                   owner='me', add_labels=['refund'], remove_labels=['waiting'], attributes={kind: 'Visa'},
                   reply_body='Hello {customer_name}, your refund for #{number} is on its way. {unknown} stays.').json()
    request_id = str(uuid.uuid4())
    applied = _apply(client, ticket_id, macro['id'], request_id)
    assert applied.status_code == 200, applied.text
    out = applied.json()
    assert out['replied']['mode'] == 'email' and out['replied']['delivery'] == 'queued'
    assert out['labels'] == ['billing', 'refund'] and out['attributes'] == 1 and out['added_note'] is True
    with sessions() as db:
        ticket = db.get(CoreTicket, ticket_id)
        assert ticket.state == 'pending reminder' and ticket.priority == 3 and ticket.owner_id == admin_id and ticket.pending_until
        reply = db.scalars(select(CoreMessage).where(CoreMessage.ticket_id == ticket_id, CoreMessage.kind == 'reply')).one()
        assert 'your refund for #' in reply.body and '{customer_name}' not in reply.body and '{unknown} stays.' in reply.body
        assert db.scalars(select(CoreMessage).where(CoreMessage.ticket_id == ticket_id, CoreMessage.kind == 'note')).one().body == 'Refund checked.'
        assert db.scalars(select(CoreOutbox).where(CoreOutbox.message_id == reply.id)).one()
    values = {i['id']: i['value'] for i in client.get(f'/cx/desk/tickets/{ticket_id}/attributes').json()['items']}
    assert values[kind] == 'Visa'
    # the same request again: nothing sent twice
    again = _apply(client, ticket_id, macro['id'], request_id)
    assert again.status_code == 200 and again.json()['duplicate'] is True
    with sessions() as db:
        assert len(db.scalars(select(CoreMessage).where(CoreMessage.ticket_id == ticket_id, CoreMessage.kind == 'reply')).all()) == 1


def test_macro_with_a_reply_changes_nothing_when_there_is_no_channel(mailroom):
    client, sessions, _ = mailroom
    [(_, _, ticket_id)] = _file(sessions, _mail())
    with sessions.begin() as db:  # no email address: no channel to answer on
        from priyo_bridge.core.models import CoreUser
        db.get(CoreUser, db.get(CoreTicket, ticket_id).customer_id).email = None
    macro = _macro(client, title='Answer and close', state_id=4, reply_body='Done.').json()
    refused = _apply(client, ticket_id, macro['id'])
    assert refused.status_code == 422 and 'no email address' in refused.json()['detail'], refused.text
    with sessions() as db:
        assert db.get(CoreTicket, ticket_id).state != 'closed'
        assert not db.scalars(select(CoreMessage).where(CoreMessage.ticket_id == ticket_id, CoreMessage.kind == 'reply')).all()


def test_macro_gives_to_a_team_and_refuses_an_agent_who_cannot_own(mailroom):
    client, sessions, _ = mailroom
    admin_id = _admin_id(sessions)
    [(_, _, ticket_id)] = _file(sessions, _mail())
    team = client.post('/cx/desk/setup/people/teams', headers=WRITE,
                       json={'group_id': 1, 'name': 'Refunds', 'member_ids': [admin_id], 'auto_assign': True})
    assert team.status_code == 201, team.text
    macro = _macro(client, title='To refunds', team_id=team.json()['id']).json()
    applied = _apply(client, ticket_id, macro['id'])
    assert applied.status_code == 200, applied.text
    assert applied.json()['team'] == 'Refunds'
    with sessions() as db:
        assert db.get(CoreTicket, ticket_id).owner_id == admin_id
    stranger = _macro(client, title='To nobody known', owner='agent', owner_id=99999).json()
    refused = _apply(client, ticket_id, stranger['id'])
    assert refused.status_code in (404, 422), refused.text
    with sessions() as db:
        assert db.get(CoreTicket, ticket_id).owner_id == admin_id  # unchanged
