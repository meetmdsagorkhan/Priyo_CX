"""Round 2.4: the agent's own signature and the quoted customer message, added by the server to replies."""
import uuid

from sqlalchemy import select

from priyo_bridge.core.models import CoreMessage

from test_core_accounts import WRITE, core  # noqa: F401  (fixture)
from test_core_mail import _file, _mail, mailroom  # noqa: F401  (fixture)


def _send(client, ticket_id, **body):
    return client.post(f'/cx/desk/tickets/{ticket_id}/messages', headers=WRITE,
                       json={'request_id': str(uuid.uuid4()), 'mode': 'email', 'body': 'We have unblocked your card.', **body})


def _last_reply(sessions, ticket_id):
    with sessions() as db:
        return db.scalars(select(CoreMessage).where(CoreMessage.ticket_id == ticket_id, CoreMessage.kind == 'reply')
                          .order_by(CoreMessage.id.desc())).first()


def test_signature_is_each_agents_own_and_checked(mailroom):
    client, _, _ = mailroom
    assert client.get('/cx/desk/me/signature').json() == {'text': '', 'default_on': True}
    saved = client.put('/cx/desk/me/signature', json={'text': '  Regards,\r\n{agent_name}\nPriyo Support  ', 'default_on': False}, headers=WRITE)
    assert saved.status_code == 200, saved.text
    assert client.get('/cx/desk/me/signature').json() == {'text': 'Regards,\n{agent_name}\nPriyo Support', 'default_on': False}
    assert client.put('/cx/desk/me/signature', json={'text': 'x' * 1001}, headers=WRITE).status_code == 422
    assert client.put('/cx/desk/me/signature', json={'text': 'bad\x07bell'}, headers=WRITE).status_code == 422


def test_email_reply_with_signature_and_quote(mailroom):
    client, sessions, _ = mailroom
    [(_, _, ticket_id)] = _file(sessions, _mail(body='My card is declined.\nPlease help.'))
    # no signature yet: refused with the reason, nothing stored
    refused = _send(client, ticket_id, signature=True)
    assert refused.status_code == 422 and 'Setup › Personal' in refused.json()['detail']
    assert _last_reply(sessions, ticket_id) is None
    client.put('/cx/desk/me/signature', json={'text': 'Regards,\n{agent_name}'}, headers=WRITE)
    sent = _send(client, ticket_id, signature=True, quote=True)
    assert sent.status_code == 200, sent.text
    body = _last_reply(sessions, ticket_id).body
    assert body.startswith('We have unblocked your card.\n\n-- \nRegards,\n')
    assert '{agent_name}' not in body
    assert 'wrote:\n> My card is declined.\n> Please help.' in body
    # rich text: html blocks, escaped
    sent = _send(client, ticket_id, body='<p>Done.</p>', content_type='text/html', quote=True)
    assert sent.status_code == 200, sent.text
    body = _last_reply(sessions, ticket_id).body
    assert '<blockquote>My card is declined.<br>Please help.</blockquote>' in body


def test_notes_never_get_extras_and_quote_is_email_only(mailroom):
    client, sessions, _ = mailroom
    [(_, _, ticket_id)] = _file(sessions, _mail())
    client.put('/cx/desk/me/signature', json={'text': 'Regards'}, headers=WRITE)
    note = client.post(f'/cx/desk/tickets/{ticket_id}/messages', headers=WRITE,
                       json={'request_id': str(uuid.uuid4()), 'mode': 'note', 'body': 'Checked the card.', 'signature': True, 'quote': True})
    assert note.status_code == 200, note.text
    with sessions() as db:
        assert db.scalars(select(CoreMessage).where(CoreMessage.kind == 'note')).first().body == 'Checked the card.'
    assert _send(client, ticket_id, mode='web', quote=True).status_code in (409, 422)
