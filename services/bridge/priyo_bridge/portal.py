"""Personal customer support reads over the customer's native cookie session.

Organization sharing and staff case access do not broaden this own-request API.
No customer credentials, privileged tokens or separate case records are stored.
"""
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from .db import WorkspaceRecord
from .native import customer_identity
from .attachments import scanner_configured, scanner_status
from .inbox import article_attachments, body_text, native_attachment_download, result, ticket_articles
from .workspace import timestamp

router = APIRouter(prefix='/cx/portal')


def summary(ticket):
    return {key: ticket.get(key) for key in ('id', 'number', 'title', 'state', 'state_type', 'created_at', 'updated_at')}


def own_ticket(user, ticket_id):
    try:
        ticket = user.ticket(ticket_id, expand=True)
    except HTTPException as error:
        if error.status_code in (403,404):
            raise HTTPException(404, 'This support request is unavailable.') from None
        raise
    if not isinstance(ticket, dict) or type(ticket.get('customer_id')) is not int or ticket['customer_id'] != user.id:
        raise HTTPException(404, 'This support request is unavailable.')
    return ticket


def public_articles(user, ticket_id):
    return [row for row in ticket_articles(user, ticket_id) if type(row.get('ticket_id')) is int and row['ticket_id'] == ticket_id and row.get('internal') is False]


def files(article):
    return [{'id': row['id'], 'filename': row.get('filename', 'Attachment'), 'size': row.get('size')}
            for row in article_attachments(article) if type(row.get('id')) is int and row['id'] > 0]


@router.get('/help')
def help_center(request: Request):
    # Check the visitor route without forwarding account cookies or preview tokens.
    config = request.app.state.config
    try:
        with httpx.Client(base_url=config.zammad_url, timeout=5, trust_env=False,
                          transport=getattr(request.app.state, 'native_transport', None)) as client:
            with client.stream('GET', '/help', headers={'Accept': 'text/html'}) as response:
                if response.status_code == 200:
                    return {'available': response.headers.get('content-type', '').startswith('text/html')}
                return {'available': response.has_redirect_location}
    except httpx.HTTPError:
        return {'available': False}


@router.get('/account-options')
def account_options(request: Request):
    """Customer entry options, told truthfully (A2-D-10/11): whether
    guest requests work, whether email can actually be sent (and so
    whether registration confirmation is required), and whether
    attachments can be scanned. The UI must never promise an email
    this deployment cannot send."""
    config = request.app.state.config
    from .portal_account import mail_configured
    from .portal_create import portal_guest_available
    email = mail_configured(request)
    extra = {'guest_requests': portal_guest_available(request),
             'email_configured': email, 'confirmation_required': email,
             'attachment_uploads': scanner_configured(request),
             'attachment_scanner': scanner_status(request)}
    disabled = {'registration': False, 'password_reset': False} | extra
    if config.preview:
        return disabled
    try:
        with httpx.Client(base_url=config.zammad_url, timeout=5, trust_env=False,
                          transport=getattr(request.app.state, 'native_transport', None)) as client:
            response = client.get('/api/v1/signshow')
            metadata = response.json() if response.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return disabled
    options = metadata.get('config') if isinstance(metadata, dict) else None
    if not isinstance(options, dict) or options.get('user_show_password_login') is False:
        return disabled
    return {
        'registration': options.get('user_create_account') is True,
        'password_reset': options.get('user_lost_password') is True,
    } | extra


@router.get('/me')
def me(user=Depends(customer_identity)):
    return {'id': user.id, 'name': user.name, 'timezone': user.timezone, 'scope': 'Your own support requests'}


@router.get('/tickets')
def tickets(q: str = Query(default='', max_length=200), page: int = Query(default=1, ge=1, le=10000), user=Depends(customer_identity)):
    params = {'query': q or '*', 'page': page, 'per_page': 20, 'expand': 'true', 'sort_by': 'updated_at', 'order_by': 'desc',
              'condition[ticket.customer_id][operator]': 'is', 'condition[ticket.customer_id][value][]': [str(user.id)]}
    rows = result(user.client.get('/api/v1/tickets/search', params=params))
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise HTTPException(503, 'Could not read your support requests.')
    own = [row for row in rows if type(row.get('customer_id')) is int and row['customer_id'] == user.id]
    return {'items': [summary(row) for row in own], 'next_page': page + 1 if len(own) == 20 else None}


def build_milestones(ticket, messages):
    state = ticket.get('state') if isinstance(ticket.get('state'), str) else ''
    created_at = ticket.get('created_at')
    updated_at = ticket.get('updated_at')
    agent_reply = next((m for m in messages if m.get('sender') != 'Customer'), None)
    is_closed = state == 'closed'
    is_pending = state.startswith('pending')
    is_in_progress = not is_closed and not is_pending and (state != 'new' or agent_reply is not None)

    stages = [
        {'key': 'received', 'label': 'Received', 'status': 'completed', 'timestamp': created_at},
        {
            'key': 'under_review',
            'label': 'Under Review',
            'status': 'completed' if (is_closed or is_pending or is_in_progress) else 'current',
            'timestamp': agent_reply.get('created_at') if agent_reply else None,
        },
        {
            'key': 'awaiting_info',
            'label': 'Awaiting Information',
            'status': 'current' if is_pending else ('completed' if is_closed else 'upcoming'),
            'timestamp': updated_at if is_pending else None,
        },
        {
            'key': 'in_progress',
            'label': 'In Progress',
            'status': 'completed' if is_closed else ('current' if is_in_progress else 'upcoming'),
            'timestamp': updated_at if is_in_progress else None,
        },
        {
            'key': 'resolved',
            'label': 'Resolved',
            'status': 'completed' if is_closed else 'upcoming',
            'timestamp': updated_at if is_closed else None,
        },
    ]
    current = next((s['label'] for s in reversed(stages) if s['status'] in ('current', 'completed')), 'Received')
    return {'current': current, 'stages': stages}


@router.get('/incidents')
def public_incidents(request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'incidents')
            .order_by(WorkspaceRecord.updated_at.desc())
            .limit(20)
        ))
    items = []
    for row in rows:
        data = row.data or {}
        if data.get('customer_visible') is True and isinstance(data.get('public_note'), str) and data['public_note'].strip():
            items.append({
                'id': row.id,
                'title': data.get('title', 'Service advisory'),
                'severity': data.get('severity', 'major'),
                'status': data.get('status', 'investigating'),
                'public_note': data['public_note'].strip(),
                'updated_at': timestamp(row.updated_at),
            })
    return {'items': items}


@router.get('/tickets/{id}')
def detail(id: int, request: Request, user=Depends(customer_identity)):
    ticket = own_ticket(user, id)
    messages = [{key: row.get(key) for key in ('id', 'created_at', 'from', 'type', 'sender')} |
                {'body': body_text(row), 'attachments': files(row)} for row in public_articles(user, id)]
    return {
        'ticket': summary(ticket),
        'messages': messages,
        'attachment_uploads': scanner_configured(request),
        'attachment_scanner': scanner_status(request),
        'milestones': build_milestones(ticket, messages),
    }


@router.get('/tickets/{id}/articles/{article_id}/attachments/{attachment_id}')
def attachment(id: int, article_id: int, attachment_id: int, request: Request, user=Depends(customer_identity)):
    own_ticket(user, id)
    article = next((row for row in public_articles(user, id) if row.get('id') == article_id), None)
    file = next((row for row in files(article) if row['id'] == attachment_id), None) if article else None
    if file is None:
        raise HTTPException(404, 'The attachment is unavailable.')
    return native_attachment_download(user, id, article_id, attachment_id, file, request)


@router.post('/tickets/{id}/articles/{article_id}/attachments/{attachment_id}/delete')
def attachment_delete(id: int, article_id: int, attachment_id: int, request: Request,
                      user=Depends(customer_identity)):
    """A customer removes a file from their own message. Local core
    only; removal releases no bytes, so no scan is needed."""
    if request.headers.get('x-priyo-request') != '1':
        raise HTTPException(403, 'Refresh the page and try again.')
    own_ticket(user, id)
    article = next((row for row in public_articles(user, id) if row.get('id') == article_id), None)
    file = next((row for row in files(article) if row['id'] == attachment_id), None) if article else None
    if file is None or article.get('sender') != 'Customer':
        raise HTTPException(404, 'The attachment is unavailable.')
    if request.app.state.config.core_backend != 'local':
        raise HTTPException(503, 'Attachments cannot be removed here yet. Ask Priyo Support to remove it.')
    from sqlalchemy import func
    from .core.models import CoreAttachment, CoreFile, CoreMessage, CoreTicketEvent
    with request.app.state.sessions() as db:
        attachment = db.get(CoreAttachment, attachment_id)
        message = db.get(CoreMessage, article_id)
        if attachment is None or message is None or attachment.message_id != article_id or message.ticket_id != id:
            raise HTTPException(404, 'The attachment is unavailable.')
        filename, sha256 = attachment.filename, attachment.sha256
        db.delete(attachment)
        db.flush()
        if not (db.scalar(select(func.count(CoreAttachment.id)).where(
                CoreAttachment.sha256 == sha256)) or 0):
            stored = db.get(CoreFile, sha256)
            if stored is not None:
                db.delete(stored)
        db.add(CoreTicketEvent(ticket_id=id, actor_id=user.id,
                               action='attachment_removed', field='attachment',
                               old_value=filename, new_value='customer'))
        db.commit()
    return {'removed': filename, 'ticket_id': id}
