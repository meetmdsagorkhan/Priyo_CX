"""Customer request creation over the native customer account."""
import hashlib
import json
from uuid import UUID, NAMESPACE_URL, uuid5

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .attachments import MAX_FILES, Upload, prepare_uploads, scan, scanner_configured, scanner_status
from .db import NativeAction, WorkspaceRecord
from .domain import StrictModel, validate_submission
from .inbox import result
from .native import customer_identity, mutation
from .portal import own_ticket, summary

router = APIRouter(prefix='/cx/portal')


class RequestForm(StrictModel):
    id: str = Field(pattern=r'^[a-f0-9]{32}$')
    version: int = Field(gt=0, strict=True)
    values: dict[str, str | int | float | bool | None] = Field(max_length=40)


class NewRequest(StrictModel):
    request_id: UUID
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=40000)
    group_id: int = Field(gt=0, strict=True)
    form: RequestForm | None = None
    attachments: list[Upload] = Field(default_factory=list, max_length=MAX_FILES)


def request_groups(user):
    session = result(user.client.get('/api/v1/signshow'))
    account = session.get('session') if isinstance(session, dict) else None
    config = session.get('config') if isinstance(session, dict) else None
    unavailable = 'Could not verify the support request options.'
    if not isinstance(account, dict) or type(account.get('id')) is not int or account['id'] != user.id or not isinstance(config, dict):
        raise HTTPException(503, unavailable)
    enabled = config.get('customer_ticket_create')
    if type(enabled) is not bool:
        raise HTTPException(503, unavailable)
    if not enabled:
        return []
    allowed = config.get('customer_ticket_create_group_ids')
    if allowed is not None and (not isinstance(allowed, list) or any(type(id) is not int or id <= 0 for id in allowed)):
        raise HTTPException(503, unavailable)

    groups = []
    for page in range(1, 101):
        rows = result(user.client.get('/api/v1/groups', params={'page': page, 'per_page': 100}))
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise HTTPException(503, unavailable)
        groups.extend(
            {'id': row['id'], 'name': row['name']}
            for row in rows
            if row.get('active') is True and type(row.get('id')) is int and row['id'] > 0
            and isinstance(row.get('name'), str) and row['name'].strip()
            and (not allowed or row['id'] in allowed)
        )
        if len(rows) < 100:
            return groups
    raise HTTPException(503, unavailable)


def portal_forms(db, group_ids):
    return select(WorkspaceRecord).where(
        WorkspaceRecord.kind == 'forms',
        WorkspaceRecord.ticket_id.is_(None),
        WorkspaceRecord.group_id.in_(group_ids),
        WorkspaceRecord.data['status'].as_string() == 'published',
        WorkspaceRecord.data['audience'].as_string() == 'customer',
    )


@router.get('/request-options')
def options(request: Request, user=Depends(customer_identity)):
    groups = request_groups(user)
    with request.app.state.sessions() as db:
        forms = [
            {'id': row.id, 'version': row.version, 'group_id': row.group_id,
             'title': row.data['title'], 'description': row.data['description'], 'fields': row.data['fields']}
            for row in db.scalars(portal_forms(db, [group['id'] for group in groups]).order_by(WorkspaceRecord.id))
        ]
    return {'groups': groups, 'attachment_uploads': scanner_configured(request), 'attachment_scanner': scanner_status(request), 'forms': forms}


def request_body(db, payload, body):
    form = payload.form
    if form is None:
        return body
    record = db.scalar(portal_forms(db, [payload.group_id]).where(WorkspaceRecord.id == form.id))
    if record is None or record.version != form.version:
        raise HTTPException(422, 'This request form has changed or is no longer available. Refresh the form and review your answers.')
    answers = validate_submission(record.data, form.values)
    lines = [body, '', record.data['title']]
    for field in record.data['fields']:
        key = field['key']
        if key in answers:
            value = answers[key]
            if isinstance(value, bool):
                value = 'Yes' if value else 'No'
            lines.append(f"{field['label']}: {value}")
    article_body = '\n'.join(lines)
    if len(article_body) > 40000:
        raise HTTPException(422, 'Shorten the request and form answers to fit within 40,000 characters.')
    return article_body


def receipt_key(request_id):
    return str(uuid5(NAMESPACE_URL, 'priyo-cx:customer-create:' + str(request_id)))


@router.post('/tickets', dependencies=[Depends(mutation)])
def create(payload: NewRequest, request: Request, user=Depends(customer_identity)):
    title, body = payload.title.strip(), payload.body.strip()
    if not title or not body:
        raise HTTPException(422, 'Enter a subject and describe what you need help with.')
    files = prepare_uploads(payload.attachments)
    article = {'subject': title, 'body': body, 'content_type': 'text/plain',
               'type': 'web', 'sender': 'Customer', 'internal': False}
    if files:
        article['attachments'] = [file for file, _ in files]
    data = {'title': title, 'group_id': payload.group_id, 'customer_id': user.id, 'article': article}
    submission = {'ticket': data, 'form': payload.form.model_dump()} if payload.form else data
    fingerprint = hashlib.sha256(json.dumps(submission, sort_keys=True).encode()).hexdigest()
    key = receipt_key(payload.request_id)

    with request.app.state.sessions() as db:
        action = db.get(NativeAction, key)
        own_pending = action is not None and action.status == 'pending' and action.actor_id == user.id and action.fingerprint == fingerprint
        if action is None or own_pending:
            if action is None:
                for _, content in files:
                    scan(request, content)
            if not any(group['id'] == payload.group_id for group in request_groups(user)):
                raise HTTPException(422, 'Choose a support department currently accepting requests.')
            article['body'] = request_body(db, payload, body)
            if action is None:
                action = NativeAction(id=key, actor_id=user.id, ticket_id=0, fingerprint=fingerprint, status='pending')
                try:
                    db.add(action)
                    db.commit()
                except IntegrityError:
                    db.rollback()
                    action = db.get(NativeAction, key)

        if action.actor_id != user.id or action.fingerprint != fingerprint:
            raise HTTPException(409, 'This request identifier was already used for another action.')
        if action.status == 'posted':
            return {'status': 'posted', 'ticket': summary(own_ticket(user, action.ticket_id)), 'duplicate': True}
        uncertain = 'This request was submitted or its result is uncertain. Check its saved result.'
        if action.status != 'pending':
            raise HTTPException(409, uncertain)
        claim = db.execute(update(NativeAction).where(NativeAction.id == key, NativeAction.status == 'pending').values(status='sending'))
        db.commit()
        if claim.rowcount != 1:
            raise HTTPException(409, uncertain)

        try:
            response = user.client.post('/api/v1/tickets', params={'expand': 'true'}, json=data)
            if response.status_code not in (200, 201):
                action.status = 'rejected' if response.status_code in (401, 403, 422) else 'unknown'
                db.commit()
                raise HTTPException(409, 'The support service did not confirm your request. Check its saved result.')
            ticket = response.json()
            if (not isinstance(ticket, dict) or type(ticket.get('id')) is not int or ticket['id'] <= 0
                    or type(ticket.get('customer_id')) is not int or ticket['customer_id'] != user.id):
                raise ValueError('Invalid ticket confirmation')
        except (httpx.HTTPError, ValueError, TypeError):
            action.status = 'unknown'
            db.commit()
            raise HTTPException(409, 'Saving was not confirmed. Check the saved result and your request list before trying again.') from None

        action.status = 'posted'
        action.ticket_id = ticket['id']
        db.commit()
        return {'status': 'posted', 'ticket': summary(ticket), 'duplicate': False}


@router.get('/ticket-requests/{request_id}')
def receipt(request_id: UUID, request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions() as db:
        action = db.get(NativeAction, receipt_key(request_id))
        if action is None or action.actor_id != user.id:
            raise HTTPException(404, 'No saved result is available for this submission.')
        ticket = own_ticket(user, action.ticket_id) if action.status == 'posted' else None
        return {'status': action.status, 'ticket': summary(ticket) if ticket else None}


# ---------------------------------------------------------------------------
# Guest widget tickets (audit D55/D61).
#
# The signed-in portal route above cannot serve a visitor on another
# website: the session cookie is SameSite=Lax (core/auth.py), so a
# cross-site iframe never presents it. The guest route below is therefore
# the widget's primary submission path. It is origin-checked against the
# widget's allowed origins by the caller in widget.py, rate-limited and
# honeypot-guarded there, and creates the ticket directly in the local
# core tagged fields.source='widget' (plus a 'widget' tag) so workspace
# views can tell it apart from a portal ticket. The channel stays 'web'
# on purpose: the desk's public-reply path (can_reply_web) keys off it,
# so an agent's public reply works exactly as for a portal ticket.
#
# Thread access uses a per-ticket HMAC token (same construction family as
# the signed-visitor identity HMAC in core/website_chat.py): the token is
# returned once at creation, the widget keeps it in its own origin's
# storage, and only public messages (customer/reply/system — never
# private notes) are ever returned for it.
import hashlib as _hashlib
import hmac as _hmac
import re as _re
import secrets as _secrets
import time as _time

GUEST_TOKEN_DAYS = 90
_EMAIL = _re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _guest_key(request):
    config = request.app.state.config
    key = config.core_secret_key.get_secret_value() if getattr(config, 'core_secret_key', None) else ''
    return (key or config.webhook_secret.get_secret_value()).encode()


def guest_token(request, ticket_id, email, expires=None):
    expires = int(expires if expires is not None else _time.time() + GUEST_TOKEN_DAYS * 86400)
    message = f'widget-guest-v1:{ticket_id}:{email.strip().lower()}:{expires}'.encode()
    signature = _hmac.new(_guest_key(request), message, _hashlib.sha256).hexdigest()
    return f'v1.{expires}.{signature}'


def guest_token_ok(request, ticket_id, email, token):
    if not isinstance(token, str):
        return False
    parts = token.split('.')
    if len(parts) != 3 or parts[0] != 'v1' or not parts[1].isdigit():
        return False
    if int(parts[1]) < _time.time():
        return False
    return _hmac.compare_digest(guest_token(request, ticket_id, email, int(parts[1])), token)


def create_guest_ticket(request, *, name, email, subject, message, origin, request_id, files=(), source='widget'):
    """Create (or return the duplicate of) a guest widget ticket in the local core."""
    if request.app.state.config.core_backend != 'local' and not request.app.state.config.preview:
        raise HTTPException(503, 'Guest tickets need the local core. Sign in to create a ticket instead.')
    from sqlalchemy import select as _select

    from .core.models import (CoreGroup, CoreMessage, CoreTag, CoreTicket,
                              CoreTicketEvent, CoreTicketTag, CoreUser, CoreUserRole)
    from .db import utcnow as _utcnow

    email = email.strip().lower()
    with request.app.state.sessions() as db:
        # Idempotent retry: the same request id from the same email is the same ticket.
        existing = db.scalar(_select(CoreTicket).where(
            CoreTicket.fields['guest_request_id'].as_string() == str(request_id)))
        if existing is not None and (existing.fields or {}).get('guest_email') == email:
            return existing.id, existing.number, True
        group = db.scalar(_select(CoreGroup).where(CoreGroup.active.is_(True)).order_by(CoreGroup.id))
        if group is None:
            raise HTTPException(503, 'No support department is accepting requests right now.')
        customer = db.scalar(_select(CoreUser).where(CoreUser.email == email))
        if customer is None:
            first, _, last = name.strip().partition(' ')
            customer = CoreUser(email=email, firstname=first[:100], lastname=last[:100],
                                extra={'source': source + '_guest'})
            db.add(customer)
            db.flush()
            if db.get(CoreUserRole, (customer.id, 3)) is None:
                from .core.models import CoreRole
                if db.get(CoreRole, 3) is not None:
                    db.add(CoreUserRole(user_id=customer.id, role_id=3))
        now = _utcnow()
        ticket = CoreTicket(
            number='pending-' + _secrets.token_hex(10), title=subject.strip()[:250],
            group_id=group.id, owner_id=1, customer_id=customer.id,
            organization_id=customer.organization_id, state='new', priority=2, channel='web',
            fields={'source': source, 'guest_name': name.strip(), 'guest_email': email,
                    'origin': origin, 'guest_request_id': str(request_id)},
            search_text=(subject.strip() + '\n' + message.strip())[-200_000:],
            last_contact_customer_at=now)
        db.add(ticket)
        db.flush()
        ticket.number = str(10000 + ticket.id)
        db.add(CoreTicketEvent(ticket_id=ticket.id, actor_id=customer.id, action='created',
                               field='source', new_value=source))
        first = CoreMessage(ticket_id=ticket.id, kind='customer', channel='web', author_id=customer.id,
                            subject=subject.strip()[:250], body=message.strip(), content_type='text/plain',
                            body_text=message.strip(), sender=f'{name.strip()} <{email}>')
        db.add(first)
        db.flush()
        if files:
            from .core.models import CoreAttachment, CoreFile
            for file, content in files:
                digest = _hashlib.sha256(content).hexdigest()
                if db.get(CoreFile, digest) is None:
                    db.add(CoreFile(sha256=digest, content=content, size=len(content)))
                    db.flush()
                db.add(CoreAttachment(message_id=first.id, sha256=digest, filename=file['filename'],
                                      content_type=file.get('mime-type') or 'application/octet-stream',
                                      size=len(content), scan_state='clean'))
        tag = db.scalar(_select(CoreTag).where(CoreTag.name == source))
        if tag is None:
            tag = CoreTag(name=source)
            db.add(tag)
            db.flush()
        db.add(CoreTicketTag(ticket_id=ticket.id, tag_id=tag.id))
        # Desk source column/fields show 'widget' (overlay creation channel);
        # the core channel above stays 'web' for the public-reply path.
        from .ticket_fields import upsert_ticket_fields
        upsert_ticket_fields(db, ticket_id=ticket.id, group_id=group.id,
                             author_id=customer.id, fields={'channel': source})
        db.commit()
        return ticket.id, ticket.number, False


def guest_ticket_thread(request, ticket_id, token):
    """Public thread for a guest token; private notes are never included."""
    from sqlalchemy import select as _select

    from .core.models import CoreMessage, CoreTicket

    with request.app.state.sessions() as db:
        ticket = db.get(CoreTicket, ticket_id)
        fields = (ticket.fields or {}) if ticket is not None else {}
        if ticket is None or fields.get('source') not in ('widget', 'portal') or not guest_token_ok(
                request, ticket_id, fields.get('guest_email', ''), token):
            raise HTTPException(404, 'This ticket link is not valid. Create a new ticket if you still need help.')
        from .core.models import CoreAttachment
        rows = db.scalars(_select(CoreMessage).where(
            CoreMessage.ticket_id == ticket_id,
            CoreMessage.kind.in_(('customer', 'reply', 'system'))).order_by(CoreMessage.id)).all()
        return {
            'ticket': {'id': ticket.id, 'number': ticket.number, 'subject': ticket.title,
                       'state': ticket.state, 'source': fields.get('source'),
                       'created_at': ticket.created_at.isoformat() if ticket.created_at else None,
                       'updated_at': ticket.updated_at.isoformat() if ticket.updated_at else None},
            'messages': [{'id': row.id, 'from': 'support' if row.kind == 'reply' else 'you',
                          'body': row.body_text or row.body,
                          'created_at': row.created_at.isoformat() if row.created_at else None,
                          'attachments': [{'id': a.id, 'filename': a.filename, 'size': a.size}
                                          for a in db.scalars(_select(CoreAttachment).where(
                                              CoreAttachment.message_id == row.id)).all()]}
                         for row in rows],
        }


def add_guest_message(request, ticket_id, token, message):
    from .core.models import CoreMessage, CoreTicket, CoreTicketEvent
    from .db import utcnow as _utcnow

    with request.app.state.sessions() as db:
        ticket = db.get(CoreTicket, ticket_id)
        fields = (ticket.fields or {}) if ticket is not None else {}
        if ticket is None or fields.get('source') not in ('widget', 'portal') or not guest_token_ok(
                request, ticket_id, fields.get('guest_email', ''), token):
            raise HTTPException(404, 'This ticket link is not valid. Create a new ticket if you still need help.')
        now = _utcnow()
        db.add(CoreMessage(ticket_id=ticket.id, kind='customer', channel='web',
                           author_id=ticket.customer_id, body=message.strip(),
                           content_type='text/plain', body_text=message.strip(),
                           sender=f"{fields.get('guest_name', 'Guest')} <{fields.get('guest_email', '')}>"))
        if ticket.state in ('closed', 'pending close', 'pending reminder'):
            db.add(CoreTicketEvent(ticket_id=ticket.id, actor_id=ticket.customer_id, action='state',
                                   field='state', old_value=ticket.state, new_value='open'))
            ticket.state, ticket.pending_until = 'open', None
        ticket.updated_at = now
        ticket.last_contact_customer_at = now
        ticket.search_text = (ticket.search_text + '\n' + message.strip())[-200_000:]
        db.commit()
    return guest_ticket_thread(request, ticket_id, token)


def _guest_ticket_row(request, db, ticket_id, token):
    from .core.models import CoreTicket
    ticket = db.get(CoreTicket, ticket_id)
    fields = (ticket.fields or {}) if ticket is not None else {}
    if ticket is None or fields.get('source') not in ('widget', 'portal') or not guest_token_ok(
            request, ticket_id, fields.get('guest_email', ''), token):
        raise HTTPException(404, 'This ticket link is not valid. Create a new ticket if you still need help.')
    return ticket


def guest_attachment_download(request, ticket_id, attachment_id, token):
    """A guest's own ticket file, scan-gated before release. Only files
    on public messages of that guest ticket are reachable."""
    from fastapi.responses import Response
    from .attachments import download_headers
    from .core.models import CoreAttachment, CoreFile, CoreMessage
    with request.app.state.sessions() as db:
        _guest_ticket_row(request, db, ticket_id, token)
        attachment = db.get(CoreAttachment, attachment_id)
        message = db.get(CoreMessage, attachment.message_id) if attachment else None
        if (attachment is None or message is None or message.ticket_id != ticket_id
                or message.kind not in ('customer', 'reply', 'system')):
            raise HTTPException(404, 'The attachment is unavailable.')
        stored = db.get(CoreFile, attachment.sha256)
        if stored is None:
            raise HTTPException(404, 'The attachment is unavailable.')
        content, filename = stored.content, attachment.filename
    scan(request, content)
    return Response(content=content, media_type='application/octet-stream',
                    headers=download_headers(filename))


def guest_attachment_remove(request, ticket_id, attachment_id, token):
    """A guest removes a file from their own ticket (public messages
    only; removal releases no bytes, so no scan is needed)."""
    from sqlalchemy import func as _func
    from .core.models import CoreAttachment, CoreFile, CoreMessage, CoreTicketEvent
    from .db import utcnow as _utcnow
    with request.app.state.sessions() as db:
        ticket = _guest_ticket_row(request, db, ticket_id, token)
        attachment = db.get(CoreAttachment, attachment_id)
        message = db.get(CoreMessage, attachment.message_id) if attachment else None
        if (attachment is None or message is None or message.ticket_id != ticket_id
                or message.kind not in ('customer', 'reply', 'system')):
            raise HTTPException(404, 'The attachment is unavailable.')
        filename, sha256 = attachment.filename, attachment.sha256
        db.delete(attachment)
        db.flush()
        if not (db.scalar(select(_func.count(CoreAttachment.id)).where(
                CoreAttachment.sha256 == sha256)) or 0):
            stored = db.get(CoreFile, sha256)
            if stored is not None:
                db.delete(stored)
        db.add(CoreTicketEvent(ticket_id=ticket_id, actor_id=ticket.customer_id,
                               action='attachment_removed', field='attachment',
                               old_value=filename, new_value='guest'))
        db.commit()
    return {'removed': filename, 'ticket_id': ticket_id}


# ---------------------------------------------------------------------------
# Portal guest requests (A2-D-10): the help centre's "New support
# request" must not be a sign-in wall. Same guest flow as the widget
# (name + email, per-ticket token, public thread only), reached
# same-origin from the portal instead of an allowed widget origin.

import re as _re2
import time as _time2
from collections import defaultdict as _defaultdict, deque as _deque

_portal_guest_hits = _defaultdict(_deque)


def _portal_guest_rate_check(request, email):
    now = _time2.time()
    for key, limit in (('ip:' + (request.client.host if request.client else ''), 10),
                       ('email:' + email.strip().lower(), 5)):
        hits = _portal_guest_hits[key]
        while hits and hits[0] < now - 3600:
            hits.popleft()
        if len(hits) >= limit:
            raise HTTPException(429, 'Too many requests from here. Wait a while and try again.')
    for key in ('ip:' + (request.client.host if request.client else ''),
                'email:' + email.strip().lower()):
        _portal_guest_hits[key].append(now)


def portal_guest_available(request):
    """Guest requests need the local core and customer ticket creation on."""
    if request.app.state.config.core_backend != 'local':
        return False
    from .core.reference import setting
    with request.app.state.sessions() as db:
        return setting(db, 'customer_ticket_create') is not False


def _portal_guest_gate(request, write=True):
    if write and request.headers.get('x-priyo-request') != '1':
        raise HTTPException(403, 'Refresh the page and try again.')
    origin = request.headers.get('origin')
    if origin:
        from urllib.parse import urlsplit
        if urlsplit(origin).netloc != request.headers.get('host', ''):
            raise HTTPException(403, 'Guest requests must be sent from the support portal.')
    if not portal_guest_available(request):
        raise HTTPException(503, 'Guest requests are not available right now. Sign in, or contact Priyo Support.')


class PortalGuestTicket(StrictModel):
    request_id: UUID
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    subject: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1, max_length=20000)
    website: str = Field(default='', max_length=200)  # honeypot
    attachments: list[Upload] = Field(default_factory=list, max_length=MAX_FILES)


@router.post('/guest/tickets')
def portal_guest_create(payload: PortalGuestTicket, request: Request):
    _portal_guest_gate(request)
    if payload.website.strip():
        raise HTTPException(422, 'Your request could not be accepted.')
    email = payload.email.strip().lower()
    if not _EMAIL.fullmatch(email):
        raise HTTPException(422, 'Enter a valid email address so we can reply to you.')
    if len(_re2.findall(r'https?://', payload.message)) > 5:
        raise HTTPException(422, 'Your message has too many links. Remove some and try again.')
    _portal_guest_rate_check(request, email)
    files = prepare_uploads(payload.attachments)
    for _, content in files:
        scan(request, content)
    ticket_id, number, duplicate = create_guest_ticket(
        request, name=payload.name, email=email, subject=payload.subject,
        message=payload.message, origin='portal', request_id=payload.request_id,
        files=files, source='portal')
    return {'ticket': {'id': ticket_id, 'number': number,
                       'subject': payload.subject.strip(), 'state': 'new', 'source': 'portal'},
            'token': guest_token(request, ticket_id, email), 'duplicate': duplicate}


@router.get('/guest/tickets/{ticket_id}')
def portal_guest_thread(ticket_id: int, request: Request):
    _portal_guest_gate(request, write=False)
    return guest_ticket_thread(request, ticket_id, request.headers.get('x-priyo-guest-token', ''))


class PortalGuestMessage(StrictModel):
    message: str = Field(min_length=1, max_length=20000)
    website: str = Field(default='', max_length=200)


@router.post('/guest/tickets/{ticket_id}/messages')
def portal_guest_reply(ticket_id: int, payload: PortalGuestMessage, request: Request):
    _portal_guest_gate(request)
    if payload.website.strip():
        raise HTTPException(422, 'Your message could not be accepted.')
    _portal_guest_rate_check(request, f'ticket:{ticket_id}')
    return add_guest_message(request, ticket_id,
                             request.headers.get('x-priyo-guest-token', ''), payload.message)


@router.get('/guest/tickets/{ticket_id}/attachments/{attachment_id}')
def portal_guest_attachment(ticket_id: int, attachment_id: int, request: Request):
    _portal_guest_gate(request, write=False)
    return guest_attachment_download(request, ticket_id, attachment_id,
                                     request.headers.get('x-priyo-guest-token', ''))


@router.post('/guest/tickets/{ticket_id}/attachments/{attachment_id}/delete')
def portal_guest_attachment_delete(ticket_id: int, attachment_id: int, request: Request):
    _portal_guest_gate(request)
    return guest_attachment_remove(request, ticket_id, attachment_id,
                                   request.headers.get('x-priyo-guest-token', ''))
