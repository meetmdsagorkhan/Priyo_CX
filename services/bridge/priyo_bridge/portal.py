"""Personal customer support reads over the customer's native cookie session.

Organization sharing and staff case access do not broaden this own-request API.
No customer credentials, privileged tokens or separate case records are stored.
"""
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from .native import customer_identity
from .attachments import scanner_configured
from .inbox import article_attachments, body_text, native_attachment_download, result, ticket_articles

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
    """Expose only the two native options relevant to the customer entry page."""
    config = request.app.state.config
    disabled = {'registration': False, 'password_reset': False}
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
    }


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


@router.get('/tickets/{id}')
def detail(id: int, request: Request, user=Depends(customer_identity)):
    ticket = own_ticket(user, id)
    messages = [{key: row.get(key) for key in ('id', 'created_at', 'from', 'type', 'sender')} |
                {'body': body_text(row), 'attachments': files(row)} for row in public_articles(user, id)]
    return {'ticket': summary(ticket), 'messages': messages, 'attachment_uploads': scanner_configured(request)}


@router.get('/tickets/{id}/articles/{article_id}/attachments/{attachment_id}')
def attachment(id: int, article_id: int, attachment_id: int, request: Request, user=Depends(customer_identity)):
    own_ticket(user, id)
    article = next((row for row in public_articles(user, id) if row.get('id') == article_id), None)
    file = next((row for row in files(article) if row['id'] == attachment_id), None) if article else None
    if file is None:
        raise HTTPException(404, 'The attachment is unavailable.')
    return native_attachment_download(user, id, article_id, attachment_id, file, request)
