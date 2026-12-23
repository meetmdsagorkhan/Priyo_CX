"""Round 2.9 — outgoing webhooks, sent for real from the job table (``core_jobs``) by the worker.

* Subscriptions are the Setup › Developer space records (``setup_webhook_subscriptions``, per department).
* ``enqueue_for_event`` turns a ticket history event (``core_ticket_events``) into one delivery per matching,
  active subscription of the ticket's department. The delivery record (``webhook_delivery``) is written first
  with a fixed id, so a repeated event never queues twice; it holds the exact body and is the delivery log.
* ``send_due`` (worker) posts each due delivery, signed with the subscription's own secret:
  ``X-Priyo-Signature: sha256=HMAC(secret, "<X-Priyo-Timestamp>.<body>")``. Receivers deduplicate on
  ``X-Priyo-Delivery``.
* Retries: only when nothing reached the receiver (could not connect) or the receiver answered 429/5xx.
  A request whose answer never came is marked **uncertain** and never retried automatically; an
  administrator can send it again. Other answers fail at once. Redirects are not followed.
* Addresses must be https and must not resolve to private, loopback or link-local addresses.
* Nothing is sent or queued unless Setup › Channels › Advanced › Webhooks is switched on (off by default).
"""
import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import secrets
import socket
import time
from datetime import timedelta
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select, update

from .db import WorkspaceRecord, utcnow

log = logging.getLogger('priyo.webhooks')

KIND = 'setup_webhook_subscriptions'
DELIVERY = 'webhook_delivery'
SECRET_PURPOSE = 'webhook.signing_secret'
SENT_EVENTS = ('ticket.created', 'ticket.updated', 'ticket.resolved', 'ticket.closed', 'customer.created', 'comment.added',
               'sla.breached', 'article.published')
CUSTOMER_CURSOR = 'webhook-customer-cursor'
KEEP_DAYS = 14
LOCK = timedelta(minutes=2)

# Tests replace these: an httpx transport (None = the network) and the address lookup.
http_transport = None
resolve = socket.getaddrinfo


# ------------------------------------------------------------------ secrets

def new_secret(master_key):
    """(plain secret shown once, stored ciphertext as text) — or (None, None) without a core secret key."""
    from .core.security import encrypt
    if not master_key:
        return None, None
    plain = 'whsec_' + secrets.token_urlsafe(32)
    return plain, base64.b64encode(encrypt(master_key, plain, SECRET_PURPOSE)).decode()


def _secret(master_key, data):
    from .core.security import decrypt
    stored = data.get('signing_secret_enc')
    if not stored or not master_key:
        return None
    try:
        return decrypt(master_key, base64.b64decode(stored), SECRET_PURPOSE)
    except Exception:  # noqa: BLE001 - a changed key: the subscription needs a new secret
        return None


def sign(secret, stamp, body):
    return 'sha256=' + hmac.new(secret.encode(), f'{stamp}.'.encode() + body, hashlib.sha256).hexdigest()


def public_view(item):
    """A subscription as the screens see it: never the secret itself."""
    data = dict(item.get('data') or {})
    data['has_secret'] = bool(data.pop('signing_secret_enc', None))
    return {**item, 'data': data}


# ------------------------------------------------------------------ queueing

def enabled(db):
    from .core import config
    return bool(config.get(db, 'webhooks_enabled'))


def event_names(event, ticket=None):
    """Webhook events for one ticket history event. "Resolved" is a close by anyone but the ticket's customer."""
    if event.action == 'created':
        return ['ticket.created']
    if event.action == 'message' and event.new_value in ('customer', 'reply'):
        return ['comment.added']  # public messages only; private notes are never sent
    if event.action == 'state':
        if event.new_value != 'closed':
            return ['ticket.updated']
        by_customer = ticket is not None and event.actor_id is not None and event.actor_id == ticket.customer_id
        return ['ticket.closed', 'ticket.updated'] if by_customer else ['ticket.resolved', 'ticket.closed', 'ticket.updated']
    if event.action == 'update':
        return ['ticket.updated']
    return []


def _ticket_json(ticket):
    def iso(v):
        return v.isoformat() if v else None
    return {'id': ticket.id, 'number': ticket.number, 'title': ticket.title, 'state': ticket.state, 'priority': ticket.priority,
            'group_id': ticket.group_id, 'owner_id': ticket.owner_id if ticket.owner_id and ticket.owner_id > 1 else None,
            'customer_id': ticket.customer_id, 'created_at': iso(ticket.created_at), 'updated_at': iso(ticket.updated_at)}


def _delivery_id(sub_id, key):
    return 'wh' + hashlib.sha256(f'{sub_id}:{key}'.encode()).hexdigest()[:30]


def _queue(db, sub, name, key, body):
    rid = _delivery_id(sub.id, key)
    if db.get(WorkspaceRecord, rid) is not None:
        return None
    from .core.models import CoreJob
    db.add(WorkspaceRecord(id=rid, kind=DELIVERY, group_id=sub.group_id, ticket_id=(body.get('ticket') or {}).get('id'),
                           author_id=1, data={'subscription_id': sub.id, 'event': name, 'status': 'queued', 'attempts': 0,
                                              'http_status': None, 'error': '', 'body': json.dumps(body, separators=(',', ':'))}))
    db.add(CoreJob(kind='webhook', payload={'delivery': rid}, run_at=utcnow()))
    return rid


def _subscriptions(db, group_id=None):
    """Active subscriptions of one department (None: of every department)."""
    query = select(WorkspaceRecord).where(WorkspaceRecord.kind == KIND)
    if group_id is not None:
        query = query.where(WorkspaceRecord.group_id == group_id)
    return [r for r in db.scalars(query) if not (r.data or {}).get('_deleted') and (r.data or {}).get('active')]


def _queue_named(db, subs, name, key, make_body):
    """One delivery per subscription that asked for this event. make_body(sub) gives the body without its id."""
    queued = 0
    for sub in subs:
        if name not in set((sub.data or {}).get('events') or []):
            continue
        body = {'id': _delivery_id(sub.id, key), 'event': name, **make_body(sub)}
        if _queue(db, sub, name, key, body):
            queued += 1
    return queued


def enqueue_for_event(db, event, ticket):
    """Queue deliveries for one history event. Returns how many were queued."""
    names = event_names(event, ticket)
    if not names or not enabled(db):
        return 0
    subs = _subscriptions(db, ticket.group_id)
    if not subs:
        return 0
    message = None
    if 'comment.added' in names:
        from .core.models import CoreMessage
        message = db.scalars(select(CoreMessage).where(CoreMessage.ticket_id == ticket.id, CoreMessage.kind.in_(('customer', 'reply')))
                             .order_by(CoreMessage.id.desc())).first()
    queued = 0
    for sub in subs:
        wanted = set((sub.data or {}).get('events') or [])
        for name in names:
            if name not in wanted:
                continue
            body = {'id': None, 'event': name, 'occurred_at': event.created_at.isoformat() if event.created_at else None,
                    'ticket': _ticket_json(ticket)}
            if event.action in ('update', 'state'):
                body['change'] = {'field': event.field, 'old': event.old_value, 'new': event.new_value}
            if name == 'comment.added' and message is not None:
                body['message'] = {'id': message.id, 'from': 'customer' if message.kind == 'customer' else 'agent',
                                   'channel': message.channel}
                if (sub.data or {}).get('include_text'):
                    body['message']['text'] = (message.body_text or '')[:20000]
            body['id'] = _delivery_id(sub.id, f'{event.id}:{name}')
            if _queue(db, sub, name, f'{event.id}:{name}', body):
                queued += 1
    return queued


def enqueue_sla_breach(db, escalation_id, action, occurred_at):
    """A service level was breached (one delivery per escalation record: never twice)."""
    if not enabled(db):
        return 0
    group_id = action.get('group_id')
    subs = _subscriptions(db, group_id) if group_id is not None else []
    if not subs:
        return 0
    from .core.models import CoreTicket
    ticket = db.get(CoreTicket, action['ticket_id'])
    ticket_json = _ticket_json(ticket) if ticket is not None else {'id': action['ticket_id'], 'group_id': group_id}
    sla = {k: action.get(k) for k in ('clock', 'deadline', 'target_minutes', 'elapsed_minutes', 'policy_id', 'policy_name')}
    return _queue_named(db, subs, 'sla.breached', f'sla:{escalation_id}',
                        lambda sub: {'occurred_at': occurred_at, 'ticket': ticket_json, 'sla': sla})


def enqueue_article_published(db, draft_row, answer_id):
    """A knowledge article was published (key: draft + publication time, so a re-publish is a new delivery)."""
    if not enabled(db):
        return 0
    subs = _subscriptions(db, draft_row.group_id)
    if not subs:
        return 0
    data = draft_row.data or {}
    translations = data.get('translations') or []
    titles = {t.get('locale'): t.get('title') for t in translations if isinstance(t, dict) and t.get('locale')}
    article = {'id': answer_id, 'draft_id': draft_row.id, 'audience': data.get('audience'), 'titles': titles,
               'group_id': draft_row.group_id, 'published_at': data.get('published_at')}
    return _queue_named(db, subs, 'article.published', f'article:{draft_row.id}:{data.get("published_at")}',
                        lambda sub: {'occurred_at': data.get('published_at'), 'article': article})


def _customer_json(user, detailed):
    out = {'id': user.id, 'organization_id': user.organization_id, 'created_at': user.created_at.isoformat() if user.created_at else None}
    if detailed:  # personal details only for subscriptions that asked for content
        out.update(name=f'{user.firstname} {user.lastname}'.strip(), email=user.email, phone=user.phone or user.mobile)
    return out


def enqueue_new_customers(sessions, limit=200):
    """customer.created for customers added since the last look (not imported ones, not staff). Every department's
    subscriptions may ask for it, since a customer belongs to no department; name, email and phone only go to
    subscriptions that include content. Starts from "now" the first time and moves on while switched off."""
    from .core.models import CoreImportLink, CoreUser, CoreUserRole
    from .core.reference import ROLE_CUSTOMER
    with sessions() as db:
        cursor = db.get(WorkspaceRecord, CUSTOMER_CURSOR)
        newest = db.scalar(select(CoreUser.id).order_by(CoreUser.id.desc()).limit(1)) or 0
        if cursor is None or not enabled(db):
            if cursor is None:
                db.add(WorkspaceRecord(id=CUSTOMER_CURSOR, kind='webhook_cursor', group_id=1, ticket_id=None, author_id=1,
                                       data={'last_id': newest}))
            else:
                cursor.data, cursor.updated_at = {'last_id': newest}, utcnow()
            db.commit()
            return 0
        last = (cursor.data or {}).get('last_id', 0)
        users = list(db.scalars(select(CoreUser).where(CoreUser.id > last).order_by(CoreUser.id).limit(limit)))
        if not users:
            return 0
        ids = [u.id for u in users]
        customers = set(db.scalars(select(CoreUserRole.user_id).where(CoreUserRole.user_id.in_(ids), CoreUserRole.role_id == ROLE_CUSTOMER)))
        imported = set(db.scalars(select(CoreImportLink.local_id).where(CoreImportLink.kind == 'user', CoreImportLink.local_id.in_(ids))))
        subs = _subscriptions(db)
        queued = 0
        for user in users:
            if user.id in customers and user.id not in imported:
                queued += _queue_named(db, subs, 'customer.created', f'customer:{user.id}', lambda sub, u=user: {
                    'occurred_at': u.created_at.isoformat() if u.created_at else None,
                    'customer': _customer_json(u, bool((sub.data or {}).get('include_text')))})
        cursor.data, cursor.updated_at = {'last_id': users[-1].id}, utcnow()
        db.commit()
        return queued


def queue_ping(db, sub):
    key = f'ping:{secrets.token_hex(8)}'
    body = {'id': _delivery_id(sub.id, key), 'event': 'ping', 'occurred_at': utcnow().isoformat(),
            'subscription': {'id': sub.id, 'name': (sub.data or {}).get('name') or ''}}
    return _queue(db, sub, 'ping', key, body)


def resend(db, delivery):
    """Queue a failed or uncertain delivery again, same id and body (receivers deduplicate)."""
    from .core.models import CoreJob
    data = dict(delivery.data or {})
    data.update(status='queued', error='', resent=int(data.get('resent') or 0) + 1)
    delivery.data, delivery.updated_at = data, utcnow()
    db.add(CoreJob(kind='webhook', payload={'delivery': delivery.id}, run_at=utcnow()))


# ------------------------------------------------------------------ sending

SENT, RETRY, FAILED, UNCERTAIN = 'sent', 'retry', 'failed', 'uncertain'


def address_problem(url):
    """Why this URL must not be called, or ''."""
    parts = urlsplit(url)
    if parts.scheme != 'https' or not parts.hostname:
        return 'not_https'
    try:
        infos = resolve(parts.hostname, parts.port or 443, proto=socket.IPPROTO_TCP)
    except OSError:
        return 'dns_failed'
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if (address.is_private or address.is_loopback or address.is_link_local or address.is_multicast
                or address.is_reserved or address.is_unspecified):
            return 'private_address'
    return ''


def post(url, secret, delivery_id, event, body, timeout):
    """One POST. Returns (outcome, http_status, error)."""
    problem = address_problem(url)
    if problem == 'dns_failed':
        return RETRY, None, problem
    if problem:
        return FAILED, None, problem
    stamp = str(int(time.time()))
    headers = {'Content-Type': 'application/json', 'User-Agent': 'Priyo-Helpdesk-Webhook/1',
               'X-Priyo-Event': event, 'X-Priyo-Delivery': delivery_id, 'X-Priyo-Timestamp': stamp,
               'X-Priyo-Signature': sign(secret, stamp, body)}
    try:
        with httpx.Client(transport=http_transport, timeout=timeout, follow_redirects=False) as client:
            response = client.post(url, content=body, headers=headers)
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
        return RETRY, None, 'connect_failed'
    except httpx.HTTPError:
        return UNCERTAIN, None, 'no_answer_after_sending'
    status = response.status_code
    if 200 <= status < 300:
        return SENT, status, ''
    if status == 429 or status >= 500:
        return RETRY, status, f'http_{status}'
    if 300 <= status < 400:
        return FAILED, status, 'redirect_not_followed'
    return FAILED, status, f'http_{status}'


def _claim(sessions, now, limit):
    from .core.models import CoreJob
    claimed = []
    owner = secrets.token_hex(8)
    with sessions() as db:
        due = (CoreJob.kind == 'webhook') & (CoreJob.run_at <= now) & ((CoreJob.locked_until.is_(None)) | (CoreJob.locked_until <= now))
        statement = select(CoreJob.id).where(due).order_by(CoreJob.run_at).limit(limit)
        if db.bind.dialect.name == 'postgresql':
            statement = statement.with_for_update(skip_locked=True)
        for job_id in list(db.scalars(statement)):
            done = db.execute(update(CoreJob).where(CoreJob.id == job_id, due)
                              .values(locked_by=owner, locked_until=now + LOCK, attempts=CoreJob.attempts + 1))
            if done.rowcount == 1:
                claimed.append(job_id)
        db.commit()
    return claimed


def send_due(sessions, master_key, now=None, limit=20):
    """Send due deliveries. Returns counts by outcome."""
    from .core import config
    from .core.models import CoreJob
    now = now or utcnow()
    counts = {SENT: 0, RETRY: 0, FAILED: 0, UNCERTAIN: 0}
    with sessions() as db:
        if not enabled(db):
            return counts
        timeout = config.get(db, 'delivery_timeout_seconds')
        max_attempts = config.get(db, 'delivery_max_attempts')
    for job_id in _claim(sessions, now, limit):
        with sessions() as db:
            job = db.get(CoreJob, job_id)
            delivery = db.get(WorkspaceRecord, (job.payload or {}).get('delivery', '')) if job else None
            sub = db.get(WorkspaceRecord, (delivery.data or {}).get('subscription_id', '')) if delivery else None
            if delivery is None or sub is None or (sub.data or {}).get('_deleted') or not (sub.data or {}).get('active'):
                if delivery is not None:
                    delivery.data = {**delivery.data, 'status': FAILED, 'error': 'subscription_removed_or_off'}
                db.delete(job)
                db.commit()
                counts[FAILED] += 1
                continue
            secret = _secret(master_key, sub.data or {})
            url, data = (sub.data or {}).get('url', ''), dict(delivery.data or {})
        if not secret:
            outcome, status, error = FAILED, None, 'no_signing_secret'
        else:
            outcome, status, error = post(url, secret, delivery.id, data.get('event', ''), data.get('body', '').encode(), timeout)
        with sessions() as db:
            job = db.get(CoreJob, job_id)
            delivery = db.get(WorkspaceRecord, delivery.id)
            attempts = int((delivery.data or {}).get('attempts') or 0) + 1
            if outcome == RETRY and attempts >= max_attempts:
                outcome, error = FAILED, f'{error}; gave up after {attempts} tries'
            delivery.data = {**delivery.data, 'status': 'queued' if outcome == RETRY else outcome, 'attempts': attempts,
                             'http_status': status, 'error': error[:200], 'last_try_at': utcnow().isoformat()}
            delivery.updated_at = utcnow()
            if outcome == RETRY:
                job.run_at, job.locked_by, job.locked_until, job.last_error = utcnow() + config.backoff(db, attempts), '', None, error[:500]
            else:
                db.delete(job)
            db.commit()
        counts[outcome] += 1
    prune(sessions, now)
    return counts


def prune(sessions, now=None):
    now = now or utcnow()
    with sessions() as db:
        old = list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == DELIVERY,
                                                            WorkspaceRecord.updated_at < now - timedelta(days=KEEP_DAYS)).limit(500)))
        for row in old:
            if (row.data or {}).get('status') != 'queued':
                db.delete(row)
        db.commit()


def deliveries(db, sub_id, limit=50):
    rows = db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == DELIVERY)
                      .order_by(WorkspaceRecord.created_at.desc()).limit(2000))
    out = []
    for row in rows:
        data = row.data or {}
        if data.get('subscription_id') != sub_id:
            continue
        out.append({'id': row.id, 'event': data.get('event'), 'status': data.get('status'), 'attempts': data.get('attempts', 0),
                    'http_status': data.get('http_status'), 'error': data.get('error', ''), 'ticket_id': row.ticket_id,
                    'created_at': row.created_at.isoformat() if row.created_at else None, 'last_try_at': data.get('last_try_at')})
        if len(out) >= limit:
            break
    return out
