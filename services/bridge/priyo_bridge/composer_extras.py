"""Composer extras (round 2.4): each agent's own signature, and quoting the customer's last message.

* ``GET|PUT /cx/desk/me/signature`` ``{"text": "...", "default_on": true}`` — the signed-in agent's own
  signature (at most 1,000 characters; placeholder ``{agent_name}``), one bridge record per agent.
* A reply (``POST /cx/desk/tickets/{id}/messages``) may ask for ``signature: true`` (email, web and
  messenger replies) and ``quote: true`` (email replies). The server adds them to the body before the
  outbound safety check, so the check, the stored message and the request fingerprint all see exactly
  what is sent. Private notes never get either.
"""
import hashlib
import html
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, mutation

router = APIRouter(prefix='/cx/desk')

MAX_SIGNATURE = 1000
MAX_QUOTE = 4000
MAX_BODY = 40000
SIGNATURE_MODES = ('email', 'web', 'channel')


def _row_id(user_id):
    return hashlib.sha256(f'agent-signature:{user_id}'.encode()).hexdigest()[:32]


def signature_of(db, user_id):
    row = db.get(WorkspaceRecord, _row_id(user_id))
    data = (row.data or {}) if row is not None and row.kind == 'agent_signatures' else {}
    return {'text': str(data.get('text') or ''), 'default_on': bool(data.get('default_on', True))}


class SignatureIn(StrictModel):
    text: str = Field(max_length=MAX_SIGNATURE)
    default_on: bool = True


@router.get('/me/signature')
def read_signature(request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        return signature_of(db, user.id)


@router.put('/me/signature', dependencies=[Depends(mutation)])
def write_signature(body: SignatureIn, request: Request, user=Depends(identity)):
    text = body.text.replace('\r\n', '\n').strip()
    if any(ord(c) < 32 and c not in '\n\t' for c in text):
        raise HTTPException(422, 'The signature contains characters that cannot be sent.')
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, _row_id(user.id))
        data = {'text': text, 'default_on': body.default_on}
        if row is None:
            db.add(WorkspaceRecord(id=_row_id(user.id), kind='agent_signatures', group_id=1, ticket_id=None,
                                   author_id=user.id, data=data))
        else:
            row.data, row.updated_at = data, utcnow()
            row.version += 1
    return data


def _agent_name(user):
    for attr in ('name', 'display_name'):
        value = getattr(user, attr, None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ''


def render_signature(text, user):
    return text.replace('{agent_name}', _agent_name(user))


def _when(value):
    try:
        moment = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return ''
    return moment.strftime('%d %b %Y, %H:%M UTC') if moment.tzinfo else moment.strftime('%d %b %Y, %H:%M')


def last_customer_message(user, ticket_id):
    """(sender, when, plain text) of the newest public customer message, or None."""
    from .inbox import body_text, result
    articles = result(user.client.get(f'/api/v1/ticket_articles/by_ticket/{ticket_id}'))
    if not isinstance(articles, list):
        raise HTTPException(503, 'Could not read the conversation to quote it.')
    for article in reversed(articles):
        if isinstance(article, dict) and article.get('sender') == 'Customer' and not article.get('internal'):
            text = body_text(article).strip()
            if text:
                return (article.get('from') or 'The customer', _when(article.get('created_at')), text)
    return None


def quote_block(found, content_type):
    sender, when, text = found
    if len(text) > MAX_QUOTE:
        text = text[:MAX_QUOTE].rstrip() + ' …'
    intro = f'On {when}, {sender} wrote:' if when else f'{sender} wrote:'
    if content_type == 'text/html':
        lines = '<br>'.join(html.escape(line) for line in text.splitlines())
        return f'<p>{html.escape(intro)}</p><blockquote>{lines}</blockquote>'
    return intro + '\n' + '\n'.join('> ' + line if line else '>' for line in text.splitlines())


def signature_block(text, content_type):
    if content_type == 'text/html':
        return '<p>-- <br>' + '<br>'.join(html.escape(line) for line in text.splitlines()) + '</p>'
    return '-- \n' + text


def add_extras(request, user, ticket_id, *, mode, body, content_type, signature, quote):
    """The reply body with the agent's signature and/or the quoted customer message added."""
    if mode == 'note' or not (signature or quote):
        return body
    if signature and mode not in SIGNATURE_MODES:
        raise HTTPException(422, 'A signature is added to email, web and messenger replies only.')
    if quote and mode != 'email':
        raise HTTPException(422, 'Quoting the customer\'s message is for email replies.')
    parts = [body]
    if signature:
        with request.app.state.sessions() as db:
            text = render_signature(signature_of(db, user.id)['text'], user).strip()
        if not text:
            raise HTTPException(422, 'You have no signature yet. Add one in Setup › Personal, or send without it.')
        parts.append(signature_block(text, content_type))
    if quote:
        found = last_customer_message(user, ticket_id)
        if found is None:
            raise HTTPException(422, 'There is no customer message to quote.')
        parts.append(quote_block(found, content_type))
    joined = ''.join(parts) if content_type == 'text/html' else '\n\n'.join(p.rstrip() for p in parts)
    if len(joined) > MAX_BODY:
        raise HTTPException(422, 'With the signature and quote the reply is longer than 40,000 characters. Shorten it first.')
    return joined
