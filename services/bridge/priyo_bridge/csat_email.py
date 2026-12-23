"""Satisfaction rating by email when a ticket is resolved (round 2.5, local core).

Setup › Channels › Advanced › Satisfaction switches it on (off by default). The background tick follows the core's
ticket history from its own position (starting at "now" the first time, so tickets resolved before it was switched
on get nothing). For each ticket that became closed it queues one email, at most once per ticket ever, when:

* the customer has an email address and is not on the survey suppression list (email or all channels);
* the customer did not close the ticket themselves, and the ticket has no rating yet;
* the department has a live sending mailbox.

The email is a system message on the ticket (so agents see it was queued), sent by the outbox: queued is not
delivered. It carries a private link (``/priyo/cx/csat/<token>``, valid for the configured days) to a small page
where the customer picks 1-5 and may add a comment. Opening the link records nothing (mail scanners open links);
only pressing a rating does. Ratings land in the same table as portal ratings, so the reports count them.
"""
import hashlib
import html
import logging
import secrets
from datetime import timedelta
from email.utils import formataddr

from urllib.parse import parse_qs

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from .db import CustomerSatisfaction, WorkspaceRecord, utcnow

log = logging.getLogger(__name__)
router = APIRouter(prefix='/cx/csat')
CURSOR_ID = 'csat-email-cursor'
LABELS = {1: 'Very poor', 2: 'Poor', 3: 'Okay', 4: 'Good', 5: 'Very good'}


def _sent_id(ticket_id):
    return hashlib.sha256(f'csat-email:{ticket_id}'.encode()).hexdigest()[:32]


def _link_id(token):
    return hashlib.sha256(f'csat-link:{token}'.encode()).hexdigest()[:32]


def _cursor(db):
    from .core.models import CoreTicketEvent
    row = db.get(WorkspaceRecord, CURSOR_ID)
    if row is None:
        start = db.scalar(select(func.max(CoreTicketEvent.id))) or 0
        row = WorkspaceRecord(id=CURSOR_ID, kind='csat_email_cursor', group_id=0, ticket_id=None, author_id=0,
                              data={'last_id': start})
        db.add(row)
        db.flush()
    return row


def queue_for(db, ticket, actor_id, public_origin):
    """Queue the rating email for one resolved ticket. Returns 'queued' or the reason it was not."""
    from .core import config
    from .core.inboxes import render_values
    from .core.mail import new_message_id, sender_account
    from .core.models import CoreMessage, CoreOutbox, CoreUser
    from .surveys import is_suppressed
    if ticket.state != 'closed':
        return 'not_closed'
    customer = db.get(CoreUser, ticket.customer_id)
    if customer is None or not customer.email:
        return 'no_email'
    if actor_id is not None and actor_id == ticket.customer_id:
        return 'closed_by_customer'
    if db.get(WorkspaceRecord, _sent_id(ticket.id)) is not None:
        return 'already_sent'
    if db.get(CustomerSatisfaction, ticket.id) is not None:
        return 'already_rated'
    if is_suppressed(db, customer.id, 'email'):
        return 'suppressed'
    account = sender_account(db, ticket.group_id)
    if account is None or account.mode != 'live':
        return 'no_mailbox'
    token = secrets.token_urlsafe(24)
    days = config.get(db, 'csat_link_days')
    link = f"{public_origin.rstrip('/')}/priyo/cx/csat/{token}"
    values = {**render_values(db, ticket, customer), 'rating_link': link}
    subject = config.render(config.get(db, 'csat_email_subject'), **values)[:250]
    body = config.render(config.get(db, 'csat_email_body'), **values)
    message = CoreMessage(ticket_id=ticket.id, kind='system', channel='email', author_id=None, subject=subject, body=body,
                          content_type='text/plain', body_text=body, sender=formataddr((account.display_name or '', account.email)),
                          to=customer.email, cc='', bcc='', delivery='queued', mail_message_id=new_message_id(account.email),
                          in_reply_to='', preferences={'automatic': 'csat'})
    db.add(message)
    db.flush()
    db.add(CoreOutbox(request_id=f'message:{message.id}', message_id=message.id, purpose='csat', recipient=customer.email,
                      payload={'ticket_id': ticket.id}, state='queued'))
    expires = (utcnow() + timedelta(days=days)).isoformat()
    db.add(WorkspaceRecord(id=_sent_id(ticket.id), kind='csat_email_sent', group_id=ticket.group_id, ticket_id=ticket.id,
                           author_id=0, data={'message_id': message.id, 'link_id': _link_id(token), 'expires_at': expires}))
    db.add(WorkspaceRecord(id=_link_id(token), kind='csat_email_links', group_id=ticket.group_id, ticket_id=ticket.id,
                           author_id=0, data={'ticket_id': ticket.id, 'customer_id': customer.id, 'group_id': ticket.group_id,
                                              'expires_at': expires}))
    return 'queued'


def send_due(sessions, *_args, public_origin='', limit=200):
    """Background phase: rating emails for tickets resolved since the last tick. Returns counts."""
    from .core import config
    from .core.models import CoreTicket, CoreTicketEvent
    with sessions() as db:
        cursor = _cursor(db)
        last = (cursor.data or {}).get('last_id', 0)
        enabled = config.get(db, 'csat_email_enabled')
        events = list(db.scalars(select(CoreTicketEvent).where(CoreTicketEvent.id > last).order_by(CoreTicketEvent.id).limit(limit)))
        if not enabled or not public_origin:
            # Switched off: move past these events so switching on later does not email old resolutions.
            if events:
                cursor.data = {'last_id': events[-1].id}
                cursor.updated_at = utcnow()
            db.commit()
            return {'queued': 0, 'skipped': len(events), 'off': True}
        db.commit()
    counts = {'queued': 0, 'skipped': 0}
    for event in events:
        if event.field == 'state' and event.new_value == 'closed':
            with sessions() as db:
                ticket = db.get(CoreTicket, event.ticket_id)
                outcome = queue_for(db, ticket, event.actor_id, public_origin) if ticket is not None else 'missing'
                db.commit()
            counts['queued' if outcome == 'queued' else 'skipped'] += 1
            if outcome != 'queued':
                log.info('csat_email_skipped ticket=%s reason=%s', event.ticket_id, outcome)
        last = event.id
    with sessions() as db:
        cursor = _cursor(db)
        cursor.data = {'last_id': last}
        cursor.updated_at = utcnow()
        db.commit()
    return counts


# ------------------------------------------------------------------ the customer's page

def _page(title, inner, status=200):
    body = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>{html.escape(title)}</title><style>
body{{font:16px/1.5 system-ui,sans-serif;background:#f5f7f4;color:#263d2d;margin:0;display:grid;place-items:center;min-height:100vh}}
main{{background:#fff;border:1px solid #dfe6df;border-radius:14px;padding:28px;max-width:460px;width:calc(100% - 32px)}}
h1{{font-size:20px;margin:0 0 6px}}p{{margin:6px 0 16px;color:#4b5f50}}
.r{{display:flex;flex-wrap:wrap;gap:8px}}button{{font:inherit;border:1px solid #b9c8bc;background:#fff;color:#263d2d;border-radius:10px;padding:10px 12px;cursor:pointer;min-width:72px}}
button:hover,button:focus-visible{{border-color:#196e4b;outline:2px solid #196e4b33}}textarea{{width:100%;box-sizing:border-box;font:inherit;border:1px solid #b9c8bc;border-radius:10px;padding:8px;margin:4px 0 12px}}
label{{font-size:14px;color:#4b5f50}}</style></head><body><main>{inner}</main></body></html>"""
    return HTMLResponse(body, status_code=status, headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer',
                                                          'X-Frame-Options': 'DENY',
                                                          'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'"})


def _link(db, token):
    from datetime import datetime
    if not isinstance(token, str) or not 16 <= len(token) <= 64:
        return None, 'This rating link is not valid.'
    row = db.get(WorkspaceRecord, _link_id(token))
    if row is None or row.kind != 'csat_email_links':
        return None, 'This rating link is not valid.'
    data = row.data or {}
    try:
        expired = datetime.fromisoformat(data.get('expires_at')) < utcnow()
    except (TypeError, ValueError):
        expired = True
    if expired:
        return None, 'This rating link has expired. Thank you anyway.'
    return data, None


@router.get('/{token}')
def rating_page(token: str, request: Request):
    from .core.models import CoreTicket
    with request.app.state.sessions() as db:
        data, problem = _link(db, token)
        if problem:
            return _page('Rating', f'<h1>Rating</h1><p>{html.escape(problem)}</p>', 404)
        done = db.get(CustomerSatisfaction, data['ticket_id'])
        ticket = db.get(CoreTicket, data['ticket_id'])
    if done is not None:
        return _page('Thank you', '<h1>Thank you</h1><p>Your rating for this request is already saved.</p>')
    title = html.escape(f'#{ticket.number} {ticket.title}' if ticket is not None else 'your request')
    buttons = ''.join(f'<button name="rating" value="{n}" type="submit">{n} · {LABELS[n]}</button>' for n in range(5, 0, -1))
    return _page('How did we do?', f'<h1>How did we do?</h1><p>Your request {title} was resolved.</p>'
                                    f'<form method="post"><label for="c">Anything to add? (optional)</label>'
                                    f'<textarea id="c" name="comment" rows="3" maxlength="1000"></textarea>'
                                    f'<div class="r">{buttons}</div></form>')


@router.post('/{token}')
async def rate(token: str, request: Request):
    config = request.app.state.config
    origin = request.headers.get('origin')
    if origin is not None and origin not in (config.public_origin, 'null') and not config.preview:
        raise HTTPException(403, 'Open the rating link from the email and try again.')
    raw = await request.body()
    if len(raw) > 8000:
        raise HTTPException(413, 'Too much text.')
    try:
        form = parse_qs(raw.decode('utf-8', 'replace'), max_num_fields=5)
    except ValueError:  # more fields than a rating form has
        return _page('Rating', '<h1>Rating</h1><p>Choose a rating from 1 to 5.</p>', 422)
    try:
        rating = int((form.get('rating') or [''])[0])
    except ValueError:
        rating = 0
    if not 1 <= rating <= 5:
        return _page('Rating', '<h1>Rating</h1><p>Choose a rating from 1 to 5.</p>', 422)
    comment = (form.get('comment') or [''])[0].strip()[:1000]
    return await run_in_threadpool(_save, request, token, rating, comment)


def _save(request, token, rating, comment):
    with request.app.state.sessions() as db:
        data, problem = _link(db, token)
        if problem:
            return _page('Rating', f'<h1>Rating</h1><p>{html.escape(problem)}</p>', 404)
        try:
            db.add(CustomerSatisfaction(ticket_id=data['ticket_id'], customer_id=data['customer_id'], group_id=data['group_id'],
                                        rating=rating, comment=comment, created_at=utcnow()))
            db.commit()
        except IntegrityError:
            db.rollback()
            return _page('Thank you', '<h1>Thank you</h1><p>Your rating for this request is already saved.</p>')
    log.info('csat_email_rated ticket=%s rating=%s', data['ticket_id'], rating)
    return _page('Thank you', f'<h1>Thank you</h1><p>You rated us {rating} · {html.escape(LABELS[rating])}.</p>')
