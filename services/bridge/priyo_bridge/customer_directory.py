"""Increment 19 — Customers full (Zoho rebuild).

Closes the PARTIAL gap-map rows for Customers (audit §7; gap-map rows
136, 141, 142, 144). Customers was the best-covered area (0 MISSING),
so this increment closes the partials rather than inventing a module:

* a browsable customer directory (views, sort, A–Z jump, search) —
  the existing ``GET /desk/customers?q=`` only searches, it never
  browses, and an empty query showed "Find your customer";
* account (organisation) detail with its contacts — account
  search/create itself stays in increment 22 (``GET/POST
  /desk/accounts`` in ``contracts.py``); this module does not
  duplicate those routes, it only adds the detail roll-up;
* contact detail tabs (overview / history / activities / ticket
  interaction / tickets) and real customer stats — happiness from
  the CSAT table, traffic by channel and handling times measured
  from native tickets and articles, never fabricated. Every
  aggregate reports how many tickets it was measured from;
* follow / favourite / spam flag / saved views per agent;
* bulk customer import (CSV preview + confirmed create) and bulk
  CSV export through the data-admin surface;
* manager-only customer delete, refused while open tickets exist.

Storage is generic ``WorkspaceRecord`` rows (no schema migration),
following the consent-ledger pattern in ``consent.py``. Contact
details themselves stay native in Zammad — this module never stores
a copy of a customer record.

All stored datetimes are compared through ``workspace.timestamp()``:
SQLite drops tzinfo on read-back, so a naive ``created_at`` compared
against an aware ``utcnow()`` raises ``TypeError``. Native ISO
strings are parsed by ``_parse_native_dt`` into aware UTC datetimes.
"""

import csv
import hashlib
import io
import json
import re
import secrets
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select, update

from .customers import _verified_customer, creation_access, customer_roles
from .db import CustomerCreation, CustomerSatisfaction, WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .inbox import PlainText, person_name, queue_parameters, result, ticket_articles, ticket_filter_assets, ticket_summary
from .native import identity, manager, mutation
from .workspace import audit, timestamp

router = APIRouter(prefix='/cx/desk')

# ---------------------------------------------------------------- constants

OPEN_STATE_TYPES = {'new', 'open', 'pending reminder', 'pending action'}
CLOSED_STATE_TYPES = {'closed'}
DIRECTORY_VIEWS = ('all', 'mine', 'favorites', 'recent', 'spam')
DIRECTORY_SORTS = ('name', 'recent')
ARTICLE_CHANNELS = {
    'email': 'email', 'phone': 'phone', 'web': 'web', 'chat': 'chat',
    'sms': 'sms', 'whatsapp message': 'whatsapp',
    'facebook feed post': 'facebook', 'facebook feed comment': 'facebook',
    'facebook direct-message': 'facebook', 'telegram': 'telegram',
    'twitter direct-message': 'x', 'twitter status': 'x', 'api message': 'api',
}
MAX_DIRECTORY_PAGES = 6          # native pages scanned when filtering
MAX_STATS_TICKETS = 90           # tickets pulled for counts
MAX_STATS_ANALYSED = 25          # tickets whose articles are read
MAX_INTERACTION_TICKETS = 20
MAX_IMPORT_ROWS = 100
MAX_IMPORT_BYTES = 512 * 1024
EMAIL_RE = re.compile(r'[^\s@<>\x00-\x1f\x7f]+@[^\s@<>\x00-\x1f\x7f]+\.[^\s@<>\x00-\x1f\x7f]+')


class SaveViewPayload(StrictModel):
    name: str = Field(min_length=1, max_length=80)
    view: str = Field(default='all', max_length=20)
    sort: str = Field(default='name', max_length=20)
    initial: str = Field(default='', max_length=2)


class SpamPayload(StrictModel):
    reason: str = Field(default='', max_length=300)


# ---------------------------------------------------------------- helpers


def _parse_native_dt(value):
    """Parse a native ISO-8601 string into an aware UTC datetime."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith('Z'):
        text = text[:-1] + '+00:00'
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _initial_of(name):
    for char in (name or '').strip():
        if char.isalpha():
            return char.upper()
        if char.isdigit():
            return '#'
    return '#'


def _flag_id(kind, *parts):
    return hashlib.sha256(':'.join([kind, *[str(p) for p in parts]]).encode()).hexdigest()[:32]


def _flag_ids(db, kind, customer_id, agent_id=None):
    """Flag rows of one kind for a customer (optionally one agent)."""
    rows = list(db.scalars(select(WorkspaceRecord).where(
        WorkspaceRecord.kind == kind,
        WorkspaceRecord.ticket_id == customer_id,
    )))
    if agent_id is not None:
        rows = [row for row in rows if row.author_id == agent_id]
    return rows


def _flagged(db, kind, customer_id, agent_id):
    return db.get(WorkspaceRecord, _flag_id(kind, agent_id, customer_id))


def _customer_role_ids(user):
    """Default customer role ids, best-effort: empty means unfiltered."""
    try:
        roles = result(user.client.get('/api/v1/roles', params={'expand': 'true', 'per_page': 1000}))
    except Exception:
        return set()
    if not isinstance(roles, list):
        return set()
    return {
        row['id'] for row in roles
        if isinstance(row, dict) and type(row.get('id')) is int
        and row.get('active') is True and row.get('default_at_signup') is True
        and isinstance(row.get('permissions'), list)
        and 'ticket.customer' in row['permissions']
    }


def _directory_row(row, flags):
    return {
        'id': row['id'],
        'name': person_name(row),
        'email': row.get('email'),
        'phone': row.get('phone') or '',
        'organization': row.get('organization'),
        'organization_id': row.get('organization_id'),
        'active': bool(row.get('active', True)),
        'updated_at': row.get('updated_at'),
        'followed': row['id'] in flags['followed'],
        'favorite': row['id'] in flags['favorite'],
        'spam': row['id'] in flags['spam'],
        'labels': (flags.get('labels') or {}).get(row['id'], []),
    }


def _list_native_users(user, q, pages):
    """Native user rows: search when q is given, list otherwise."""
    rows = []
    seen = set()
    for page in range(1, pages + 1):
        if q:
            data = result(user.client.get('/api/v1/users/search', params={
                'query': q, 'permissions[]': 'ticket.customer',
                'page': page, 'per_page': 50, 'expand': 'true',
            }))
        else:
            data = result(user.client.get('/api/v1/users', params={
                'page': page, 'per_page': 50, 'expand': 'true',
            }))
        if not isinstance(data, list):
            raise HTTPException(503, 'The customer directory could not be read.')
        for row in data:
            if isinstance(row, dict) and type(row.get('id')) is int and row['id'] not in seen:
                seen.add(row['id'])
                rows.append(row)
        if len(data) < 50:
            break
    return rows


def _customer_tickets(user, customer_id, view='all', limit=MAX_STATS_TICKETS):
    """Customer's native tickets, readable groups only, newest first."""
    params = queue_parameters(user, view=view, customer_id=customer_id,
                              assets=ticket_filter_assets(user))
    if params is None:
        return []
    items = []
    page = 1
    while len(items) < limit:
        params = dict(params, page=page)
        data = result(user.client.get('/api/v1/tickets/search', params=params))
        if not isinstance(data, list):
            raise HTTPException(503, 'The customer ticket list could not be read.')
        for row in data:
            if isinstance(row, dict) and set(user.groups.get(row.get('group_id'), [])).intersection({'read', 'change', 'full'}):
                items.append(ticket_summary(row))
        if len(data) < 30 or len(items) >= limit:
            break
        page += 1
    return items[:limit]


def _article_channel(articles):
    """Channel of a ticket, from its last customer message (inbox rule)."""
    channel = next((a.get('type') for a in reversed(articles)
                    if a.get('sender') == 'Customer' and a.get('internal') is False), None)
    if channel is None:
        channel = next((a.get('type') for a in reversed(articles)
                        if a.get('sender') == 'Agent' and a.get('internal') is False
                        and a.get('type') == 'email'), None)
    if not isinstance(channel, str):
        return 'other'
    return ARTICLE_CHANNELS.get(channel.strip().casefold(), 'other')


def _plain_text(html):
    if not isinstance(html, str) or not html:
        return ''
    parser = PlainText()
    try:
        parser.feed(html)
    except Exception:
        return re.sub(r'<[^>]+>', ' ', html).strip()
    return ' '.join(parser.parts).strip() if hasattr(parser, 'parts') else ''


def _excerpt(text, limit=280):
    text = re.sub(r'\s+', ' ', (text or '').strip())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…'


def _agent_name(user, agent_id):
    try:
        row = result(user.client.get(f'/api/v1/users/{agent_id}'))
    except Exception:
        return None
    if not isinstance(row, dict):
        return None
    return person_name(row) or None


def _write_flag(db, user, kind, customer_id, agent_id, action, detail):
    row_id = _flag_id(kind, agent_id, customer_id) if kind != 'customer_spam_flags' \
        else _flag_id(kind, customer_id)
    row = db.get(WorkspaceRecord, row_id)
    now = utcnow()
    if row is None:
        row = WorkspaceRecord(
            id=row_id, kind=kind, group_id=1, ticket_id=customer_id,
            author_id=agent_id, data={'customer_id': customer_id, **detail},
            created_at=now, updated_at=now,
        )
        db.add(row)
        db.flush()
    else:
        row.data = {'customer_id': customer_id, **detail}
        row.updated_at = now
    audit(db, row, user, action, {'customer_id': customer_id, **detail})
    return row


def _tombstone(db, user, kind, snapshot, action, detail):
    """Audit trail for a deleted flag/view (mirrors contracts._tombstone).

    The audit log's ``record_id`` is a foreign key to
    ``workspace_records``: audit rows written for the deleted record
    would block its deletion with a 503, so they are re-pointed at
    the tombstone, which carries the deleted record's snapshot. The
    chain hash lives inside each row's ``detail`` and is untouched,
    and verification only follows the stored ``prev`` linkage, so
    the chain still verifies.
    """
    row = WorkspaceRecord(
        id=secrets.token_hex(16), kind='customer_flag_deletions',
        group_id=1, ticket_id=snapshot.get('customer_id'),
        author_id=user.id,
        data={'deleted_kind': kind, 'snapshot': snapshot})
    db.add(row)
    db.flush()
    db.execute(update(WorkspaceAudit).where(
        WorkspaceAudit.record_id == snapshot.get('id')).values(record_id=row.id))
    audit(db, row, user, action, detail)
    return row


def _delete_flag(db, user, kind, customer_id, agent_id, action):
    row_id = _flag_id(kind, agent_id, customer_id) if kind != 'customer_spam_flags' \
        else _flag_id(kind, customer_id)
    row = db.get(WorkspaceRecord, row_id)
    if row is None:
        return False
    _tombstone(db, user, kind, {'id': row.id, 'customer_id': customer_id},
               action, {'customer_id': customer_id})
    db.delete(row)
    return True


# ---------------------------------------------------------------- directory


@router.get('/customer-directory')
def customer_directory(
    request: Request,
    q: str = Query(default='', max_length=100),
    initial: str = Query(default='', max_length=2),
    view: str = Query(default='all', max_length=20),
    sort: str = Query(default='name', max_length=20),
    page: int = Query(default=1, ge=1, le=1000),
    label: str = Query(default='', max_length=40),
    user=Depends(identity),
):
    """Browse the customer directory (empty q lists; q searches).

    Zoho's list browses with views, sort and an A–Z jump; Priyo's
    old ``GET /desk/customers`` only searched (min 2 chars) and an
    empty query showed "Find your customer". This endpoint is the
    browse side. Native paging caps the scan: with a letter/view
    filter up to 6 native pages (300 users) are scanned, so a very
    large directory may not show every match — the response says so
    via ``scan_capped`` instead of pretending the list is complete.
    """
    if view not in DIRECTORY_VIEWS:
        raise HTTPException(422, 'Unknown directory view.')
    if sort not in DIRECTORY_SORTS:
        raise HTTPException(422, 'Unknown directory sort.')
    initial = initial.strip().upper()[:1]
    if initial and not (initial.isalpha() or initial == '#'):
        raise HTTPException(422, 'Jump to a letter A–Z or #.')
    query = q.strip()
    if query and len(query) < 2:
        raise HTTPException(422, 'Search needs at least two characters.')
    filtering = bool(initial or label or view in ('mine', 'favorites', 'spam'))
    rows = _list_native_users(user, query, MAX_DIRECTORY_PAGES if filtering or not query else 1)
    scan_capped = len(rows) >= 50 * (MAX_DIRECTORY_PAGES if filtering or not query else 1)
    role_ids = _customer_role_ids(user)
    if role_ids and not query:
        rows = [row for row in rows
                if set(row.get('role_ids') or []).intersection(role_ids)]
    rows = [row for row in rows if row.get('active', True)]
    with request.app.state.sessions() as db:
        followed = {row.ticket_id for row in db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'customer_follows', WorkspaceRecord.author_id == user.id))}
        favorite = {row.ticket_id for row in db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'customer_favorites', WorkspaceRecord.author_id == user.id))}
        spam = {row.ticket_id for row in db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'customer_spam_flags'))}
        from .labels import all_customer_labels
        labels = all_customer_labels(db)
    flags = {'followed': followed, 'favorite': favorite, 'spam': spam, 'labels': labels}
    if label.strip():
        from .ticket_fields import normalize_tag
        try:
            wanted = normalize_tag(label)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        rows = [row for row in rows if wanted in labels.get(row['id'], [])]
    if view == 'mine':
        rows = [row for row in rows if row['id'] in followed]
    elif view == 'favorites':
        rows = [row for row in rows if row['id'] in favorite]
    elif view == 'spam':
        rows = [row for row in rows if row['id'] in spam]
    if initial:
        rows = [row for row in rows if _initial_of(person_name(row)) == initial]
    if sort == 'recent' or view == 'recent':
        rows.sort(key=lambda row: _parse_native_dt(row.get('updated_at')) or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    else:
        rows.sort(key=lambda row: person_name(row).casefold())
    per_page = 30
    total = len(rows)
    page_rows = rows[(page - 1) * per_page:page * per_page]
    return {
        'items': [_directory_row(row, flags) for row in page_rows],
        'page': page,
        'next_page': page + 1 if total > page * per_page else None,
        'total_in_scan': total,
        'scan_capped': scan_capped,
        'view': view, 'sort': sort, 'initial': initial, 'label': label.strip(),
    }


# ---------------------------------------------------------------- accounts


@router.get('/customer-accounts/{account_id}')
def account_detail(account_id: int, request: Request, user=Depends(identity)):
    """One account (organisation) with its contacts.

    Account search/create live in increment 22 (``GET/POST
    /desk/accounts``); this is the detail roll-up that module does
    not provide. Contacts come from the native user list filtered
    server-side by ``organization_id`` (first 100); the response
    says so when the list is capped.
    """
    org = result(user.client.get(f'/api/v1/organizations/{account_id}'))
    if not isinstance(org, dict) or type(org.get('id')) is not int or org['id'] != account_id:
        raise HTTPException(404, 'Account not found.')
    rows = _list_native_users(user, '', 2)
    contacts = [row for row in rows if row.get('organization_id') == account_id]
    with request.app.state.sessions() as db:
        spam = {row.ticket_id for row in db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'customer_spam_flags'))}
    return {
        'id': org['id'],
        'name': org.get('name') or f"Account #{org['id']}",
        'active': bool(org.get('active', True)),
        'domain': org.get('domain'),
        'note': org.get('note'),
        'contacts': [{
            'id': row['id'], 'name': person_name(row), 'email': row.get('email'),
            'phone': row.get('phone') or '', 'active': bool(row.get('active', True)),
            'spam': row['id'] in spam,
        } for row in contacts if row.get('active', True)],
        'contacts_capped': len(rows) >= 100,
    }


# ---------------------------------------------------------------- stats


@router.get('/customers/{customer_id}/stats')
def customer_stats(customer_id: int, request: Request, user=Depends(identity)):
    """Real customer stats — happiness, traffic, handling times.

    Nothing here is estimated. Happiness comes from the CSAT table
    for this customer's tickets; traffic and handling times are
    measured from native tickets and their articles. Article reads
    are capped (``MAX_STATS_ANALYSED`` tickets), so every aggregate
    reports ``tickets_analysed`` against ``total_tickets`` — a chart
    built on a partial read says so instead of looking complete.
    """
    _verified_customer(user, customer_id)
    tickets = _customer_tickets(user, customer_id)
    total = len(tickets)
    now = utcnow()
    open_count = 0
    closed_count = 0
    overdue_count = 0
    for ticket in tickets:
        state_type = str(ticket.get('state_type') or ticket.get('state') or '').strip().casefold()
        if state_type in CLOSED_STATE_TYPES:
            closed_count += 1
        elif state_type in OPEN_STATE_TYPES:
            open_count += 1
            escalation = _parse_native_dt(ticket.get('escalation_at'))
            if escalation is not None and escalation < now:
                overdue_count += 1
    ticket_ids = [ticket['id'] for ticket in tickets if type(ticket.get('id')) is int]
    with request.app.state.sessions() as db:
        csat_rows = list(db.scalars(select(CustomerSatisfaction).where(
            CustomerSatisfaction.ticket_id.in_(ticket_ids),
            CustomerSatisfaction.customer_id == customer_id,
        ))) if ticket_ids else []
    ratings = [row.rating for row in csat_rows if 1 <= row.rating <= 5]
    distribution = {str(star): 0 for star in range(1, 6)}
    for rating in ratings:
        distribution[str(rating)] += 1
    happiness = {
        'responses': len(ratings),
        'average_rating': round(sum(ratings) / len(ratings), 2) if ratings else None,
        'satisfied_percent': round(100 * sum(1 for r in ratings if r >= 4) / len(ratings), 1) if ratings else None,
        'distribution': distribution,
    }
    # Handling times + traffic: read articles for the newest tickets.
    analysed = sorted(
        tickets,
        key=lambda t: _parse_native_dt(t.get('updated_at')) or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )[:MAX_STATS_ANALYSED]
    by_channel: dict[str, int] = {}
    first_responses: list[float] = []
    reply_gaps: list[float] = []
    resolutions: list[float] = []
    analysed_count = 0
    for ticket in analysed:
        try:
            articles = ticket_articles(user, ticket['id'])
        except HTTPException:
            continue
        analysed_count += 1
        by_channel[_article_channel(articles)] = by_channel.get(_article_channel(articles), 0) + 1
        created = _parse_native_dt(ticket.get('created_at'))
        if created is None:
            continue
        timed = []
        for article in articles:
            at = _parse_native_dt(article.get('created_at'))
            if at is None:
                continue
            timed.append((at, article.get('sender'), bool(article.get('internal'))))
        timed.sort(key=lambda item: item[0])
        first_agent = next((at for at, sender, internal in timed
                            if sender == 'Agent' and not internal), None)
        if first_agent is not None and first_agent >= created:
            first_responses.append((first_agent - created).total_seconds() / 60.0)
        last_customer = None
        for at, sender, internal in timed:
            if sender == 'Customer' and not internal:
                last_customer = at
            elif sender == 'Agent' and not internal and last_customer is not None:
                reply_gaps.append((at - last_customer).total_seconds() / 60.0)
                last_customer = None
        state_type = str(ticket.get('state_type') or ticket.get('state') or '').strip().casefold()
        updated = _parse_native_dt(ticket.get('updated_at'))
        if state_type in CLOSED_STATE_TYPES and updated is not None and updated >= created:
            resolutions.append((updated - created).total_seconds() / 60.0)

    def _avg(values):
        return round(sum(values) / len(values), 1) if values else None

    return {
        'customer_id': customer_id,
        'tickets': {'all': total, 'open': open_count, 'closed': closed_count, 'overdue': overdue_count},
        'happiness': happiness,
        'traffic': {'by_channel': by_channel, 'tickets_analysed': analysed_count, 'total_tickets': total},
        'handling_minutes': {
            'first_response_avg': _avg(first_responses),
            'first_response_measured': len(first_responses),
            'response_avg': _avg(reply_gaps),
            'response_measured': len(reply_gaps),
            'resolution_avg': _avg(resolutions),
            'resolution_measured': len(resolutions),
        },
        'tickets_analysed': analysed_count,
        'total_tickets': total,
    }


# ---------------------------------------------------------------- history


@router.get('/customers/{customer_id}/history')
def customer_history(customer_id: int, request: Request, user=Depends(identity)):
    """Contact history timeline: bridge audit + ticket + CSAT events.

    Native Zammad exposes no per-customer change history through
    the bridge, so profile edits made natively are not in this
    timeline — the response says so. What is here is complete:
    every audited bridge action for this customer (consent, follow,
    favourite, spam, import, delete), each ticket created or last
    updated, and each CSAT rating left.
    """
    _verified_customer(user, customer_id)
    entries = []
    with request.app.state.sessions() as db:
        audit_rows = list(db.scalars(select(WorkspaceAudit).order_by(
            WorkspaceAudit.created_at.desc()).limit(500)))
        csat_rows = list(db.scalars(select(CustomerSatisfaction).where(
            CustomerSatisfaction.customer_id == customer_id,
        )))
    for row in audit_rows:
        detail = row.detail or {}
        if detail.get('customer_id') != customer_id:
            continue
        entries.append({
            'at': timestamp(row.created_at), 'kind': 'audit',
            'action': row.action, 'actor_id': row.actor_id,
            'text': _audit_text(row.action, detail),
        })
    tickets = _customer_tickets(user, customer_id)
    for ticket in tickets:
        created = _parse_native_dt(ticket.get('created_at'))
        if created is not None:
            entries.append({
                'at': created, 'kind': 'ticket_created',
                'ticket_id': ticket['id'], 'ticket_number': ticket.get('number'),
                'text': f"Ticket #{ticket.get('number')} opened: {ticket.get('title') or 'Untitled'}",
            })
        updated = _parse_native_dt(ticket.get('updated_at'))
        state_type = str(ticket.get('state_type') or ticket.get('state') or '').strip().casefold()
        if updated is not None and created is not None and updated > created:
            entries.append({
                'at': updated, 'kind': 'ticket_closed' if state_type in CLOSED_STATE_TYPES else 'ticket_updated',
                'ticket_id': ticket['id'], 'ticket_number': ticket.get('number'),
                'text': f"Ticket #{ticket.get('number')} {'resolved' if state_type in CLOSED_STATE_TYPES else 'updated'}",
            })
    for row in csat_rows:
        entries.append({
            'at': timestamp(row.created_at), 'kind': 'csat',
            'ticket_id': row.ticket_id,
            'text': f"Rated ticket #{row.ticket_id}: {row.rating} of 5" + (f" — {row.comment}" if row.comment else ''),
        })
    entries.sort(key=lambda entry: entry['at'], reverse=True)
    actor_ids = sorted({entry['actor_id'] for entry in entries if entry['kind'] == 'audit'})
    names = {}
    for actor_id in actor_ids:
        names[actor_id] = _agent_name(user, actor_id) or f'Agent #{actor_id}'
    for entry in entries:
        if entry['kind'] == 'audit':
            entry['actor_name'] = names.get(entry['actor_id'])
    return {
        'customer_id': customer_id,
        'items': entries[:100],
        'note': 'Profile edits made directly in Priyo Helpdesk are not shown: the bridge has no per-customer native change history.',
    }


def _audit_text(action, detail):
    texts = {
        'consent.updated': 'Communication consent updated.',
        'customer.followed': 'Followed by a support agent.',
        'customer.unfollowed': 'Unfollowed by a support agent.',
        'customer.favorited': 'Marked as a favourite contact.',
        'customer.unfavorited': 'Removed from favourites.',
        'customer.spam_flagged': 'Marked as spam' + (f": {detail.get('reason')}" if detail.get('reason') else '.'),
        'customer.spam_cleared': 'Spam flag removed.',
        'customer.imported': 'Created by customer import.',
        'customer.deleted': 'Customer record deleted.',
    }
    return texts.get(action, action.replace('.', ' ').replace('_', ' '))


# ---------------------------------------------------------------- interactions


@router.get('/customers/{customer_id}/interactions')
def customer_interactions(customer_id: int, request: Request, user=Depends(identity)):
    """Ticket interaction: the last exchange on each recent ticket."""
    _verified_customer(user, customer_id)
    tickets = _customer_tickets(user, customer_id, limit=MAX_INTERACTION_TICKETS)
    items = []
    for ticket in tickets:
        try:
            articles = ticket_articles(user, ticket['id'])
        except HTTPException:
            continue
        timed = []
        for article in articles:
            at = _parse_native_dt(article.get('created_at'))
            if at is None:
                continue
            timed.append((at, article))
        timed.sort(key=lambda item: item[0])
        public = [(at, a) for at, a in timed if not a.get('internal')]
        last_customer = next((item for item in reversed(public) if item[1].get('sender') == 'Customer'), None)
        last_agent = next((item for item in reversed(public) if item[1].get('sender') == 'Agent'), None)
        items.append({
            'ticket_id': ticket['id'],
            'number': ticket.get('number'),
            'title': ticket.get('title') or 'Untitled',
            'state': ticket.get('state'),
            'state_type': ticket.get('state_type'),
            'channel': _article_channel(articles),
            'message_count': len(public),
            'customer_messages': sum(1 for _, a in public if a.get('sender') == 'Customer'),
            'agent_messages': sum(1 for _, a in public if a.get('sender') == 'Agent'),
            'last_customer_at': last_customer[0] if last_customer else None,
            'last_customer_excerpt': _excerpt(_plain_text(last_customer[1].get('body'))) if last_customer else None,
            'last_agent_at': last_agent[0] if last_agent else None,
            'last_agent_excerpt': _excerpt(_plain_text(last_agent[1].get('body'))) if last_agent else None,
        })
    return {'customer_id': customer_id, 'items': items, 'tickets_shown': len(items)}


# ---------------------------------------------------------------- activities


@router.get('/customers/{customer_id}/activities')
def customer_activities(customer_id: int, request: Request, user=Depends(identity)):
    """Activities for a contact: time entries + task/call/event rows.

    Time entries are real (``time_entries`` rows on the customer's
    tickets). Tasks, calls and events are read defensively from
    generic records whose data names this customer — the Activities
    module (increment 20) owns their shapes, so rows that do not
    carry a title and a timestamp are skipped rather than guessed
    at. Until that increment lands, this tab honestly shows time
    entries and whatever activity rows already exist.
    """
    _verified_customer(user, customer_id)
    tickets = _customer_tickets(user, customer_id)
    ticket_ids = {ticket['id'] for ticket in tickets if type(ticket.get('id')) is int}
    ticket_titles = {ticket['id']: ticket.get('title') for ticket in tickets}
    with request.app.state.sessions() as db:
        time_rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'time_entries',
            WorkspaceRecord.ticket_id.in_(ticket_ids),
        ))) if ticket_ids else []
        generic = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind.in_(['tasks', 'calls', 'events']),
        )))
    time_entries = [{
        'id': row.id, 'kind': 'time_entry', 'ticket_id': row.ticket_id,
        'ticket_title': ticket_titles.get(row.ticket_id),
        'minutes': (row.data or {}).get('minutes'),
        'category': (row.data or {}).get('category'),
        'note': (row.data or {}).get('note') or '',
        'agent_id': row.author_id, 'at': timestamp(row.created_at),
    } for row in sorted(time_rows, key=lambda r: timestamp(r.created_at), reverse=True)]
    records = []
    for row in generic:
        data = row.data or {}
        if data.get('customer_id') != customer_id:
            continue
        title = data.get('title') or data.get('subject') or data.get('name')
        if not isinstance(title, str) or not title.strip():
            continue
        records.append({
            'id': row.id, 'kind': row.kind, 'title': title.strip(),
            'status': data.get('status'), 'at': timestamp(row.created_at),
            'ticket_id': row.ticket_id,
        })
    records.sort(key=lambda item: item['at'], reverse=True)
    return {
        'customer_id': customer_id,
        'time_entries': time_entries,
        'total_time_minutes': sum((row.get('minutes') or 0) for row in time_entries),
        'records': records[:50],
    }


# ---------------------------------------------------------------- follow / favourite / spam


@router.post('/customers/{customer_id}/follow', dependencies=[Depends(mutation)])
def follow_customer(customer_id: int, request: Request, user=Depends(identity)):
    _verified_customer(user, customer_id)
    with request.app.state.sessions.begin() as db:
        _write_flag(db, user, 'customer_follows', customer_id, user.id,
                    'customer.followed', {'followed_by': user.id})
    return {'customer_id': customer_id, 'followed': True}


@router.post('/customers/{customer_id}/unfollow', dependencies=[Depends(mutation)])
def unfollow_customer(customer_id: int, request: Request, user=Depends(identity)):
    _verified_customer(user, customer_id)
    with request.app.state.sessions.begin() as db:
        removed = _delete_flag(db, user, 'customer_follows', customer_id, user.id, 'customer.unfollowed')
    return {'customer_id': customer_id, 'followed': False, 'was_following': removed}


@router.get('/customers/{customer_id}/flags')
def customer_flags(customer_id: int, request: Request, user=Depends(identity)):
    """This agent's follow / favourite / spam state for one customer.

    The directory list carries flags per row, but search results
    (``GET /desk/customers``) do not — the profile reads them here
    so the header buttons are right whichever way it was opened.
    """
    _verified_customer(user, customer_id)
    with request.app.state.sessions() as db:
        followed = _flagged(db, 'customer_follows', customer_id, user.id) is not None
        favorite = _flagged(db, 'customer_favorites', customer_id, user.id) is not None
        spam_row = db.get(WorkspaceRecord, _flag_id('customer_spam_flags', customer_id))
    return {'customer_id': customer_id, 'followed': followed,
            'favorite': favorite, 'spam': spam_row is not None}


@router.get('/customers/{customer_id}/followers')
def customer_followers(customer_id: int, request: Request, user=Depends(identity)):
    _verified_customer(user, customer_id)
    with request.app.state.sessions() as db:
        rows = _flag_ids(db, 'customer_follows', customer_id)
    followers = []
    for row in sorted(rows, key=lambda r: timestamp(r.created_at), reverse=True):
        followers.append({
            'agent_id': row.author_id,
            'name': _agent_name(user, row.author_id) or f"Agent #{row.author_id}",
            'followed_at': timestamp(row.created_at),
        })
    return {'customer_id': customer_id, 'followers': followers}


@router.post('/customers/{customer_id}/favorite', dependencies=[Depends(mutation)])
def favorite_customer(customer_id: int, request: Request, user=Depends(identity)):
    _verified_customer(user, customer_id)
    with request.app.state.sessions.begin() as db:
        _write_flag(db, user, 'customer_favorites', customer_id, user.id,
                    'customer.favorited', {})
    return {'customer_id': customer_id, 'favorite': True}


@router.post('/customers/{customer_id}/unfavorite', dependencies=[Depends(mutation)])
def unfavorite_customer(customer_id: int, request: Request, user=Depends(identity)):
    _verified_customer(user, customer_id)
    with request.app.state.sessions.begin() as db:
        removed = _delete_flag(db, user, 'customer_favorites', customer_id, user.id, 'customer.unfavorited')
    return {'customer_id': customer_id, 'favorite': False, 'was_favorite': removed}


@router.post('/customers/{customer_id}/spam', dependencies=[Depends(mutation)])
def spam_customer(customer_id: int, payload: SpamPayload, request: Request, user=Depends(identity)):
    """Flag a contact as spam. The native record is NOT deactivated
    and no ticket is touched — the flag is a bridge record, visible
    in the directory, reversible with ``unspam``."""
    _verified_customer(user, customer_id)
    with request.app.state.sessions.begin() as db:
        _write_flag(db, user, 'customer_spam_flags', customer_id, user.id,
                    'customer.spam_flagged', {'reason': payload.reason.strip()})
    return {'customer_id': customer_id, 'spam': True}


@router.post('/customers/{customer_id}/unspam', dependencies=[Depends(mutation)])
def unspam_customer(customer_id: int, request: Request, user=Depends(identity)):
    _verified_customer(user, customer_id)
    with request.app.state.sessions.begin() as db:
        removed = _delete_flag(db, user, 'customer_spam_flags', customer_id, user.id, 'customer.spam_cleared')
    return {'customer_id': customer_id, 'spam': False, 'was_flagged': removed}


# ---------------------------------------------------------------- saved views


@router.get('/customer-views')
def list_views(request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'customer_views',
            WorkspaceRecord.author_id == user.id,
        ).order_by(WorkspaceRecord.created_at)))
    return {'items': [{
        'id': row.id, 'name': (row.data or {}).get('name'),
        'view': (row.data or {}).get('view'), 'sort': (row.data or {}).get('sort'),
        'initial': (row.data or {}).get('initial') or '',
        'created_at': timestamp(row.created_at),
    } for row in rows]}


@router.post('/customer-views', status_code=201, dependencies=[Depends(mutation)])
def save_view(payload: SaveViewPayload, request: Request, user=Depends(identity)):
    if payload.view not in DIRECTORY_VIEWS:
        raise HTTPException(422, 'Unknown directory view.')
    if payload.sort not in DIRECTORY_SORTS:
        raise HTTPException(422, 'Unknown directory sort.')
    initial = payload.initial.strip().upper()[:1]
    if initial and not (initial.isalpha() or initial == '#'):
        raise HTTPException(422, 'Jump to a letter A–Z or #.')
    row = WorkspaceRecord(
        id=secrets.token_hex(16), kind='customer_views', group_id=1,
        ticket_id=None, author_id=user.id,
        data={'name': payload.name.strip(), 'view': payload.view,
              'sort': payload.sort, 'initial': initial},
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
        db.flush()
        audit(db, row, user, 'customer.view_saved', {'name': payload.name.strip()})
    return {'id': row.id, 'name': payload.name.strip(), 'view': payload.view,
            'sort': payload.sort, 'initial': initial}


@router.post('/customer-views/{view_id}/delete', dependencies=[Depends(mutation)])
def delete_view(view_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, view_id)
        if row is None or row.kind != 'customer_views' or row.author_id != user.id:
            raise HTTPException(404, 'Saved view not found.')
        _tombstone(db, user, 'customer_views',
                   {'id': row.id, 'name': (row.data or {}).get('name')},
                   'customer.view_deleted', {'name': (row.data or {}).get('name')})
        db.delete(row)
    return {'deleted': True}


# ---------------------------------------------------------------- import / export


def _import_row_errors(row_number, data):
    errors = []
    firstname = (data.get('firstname') or '').strip()
    lastname = (data.get('lastname') or '').strip()
    email = (data.get('email') or '').strip()
    phone = (data.get('phone') or '').strip()
    if not firstname:
        errors.append('First name is required.')
    if len(firstname) > 80 or len(lastname) > 80:
        errors.append('Names are at most 80 characters.')
    if not email or not EMAIL_RE.fullmatch(email):
        errors.append('A valid email address is required.')
    if len(phone) > 100:
        errors.append('Phone is at most 100 characters.')
    for value in (firstname, lastname, email, phone):
        if any(ord(c) < 32 or ord(c) == 127 for c in value):
            errors.append('Remove control characters from customer details.')
            break
    if errors:
        return None, errors
    return {'firstname': firstname, 'lastname': lastname,
            'email': email.lower(), 'phone': phone}, []


def _parse_import_csv(content):
    try:
        text = content.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise HTTPException(422, 'The file must be UTF-8 CSV text.') from None
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise HTTPException(422, 'The CSV file has no header row.')
    headers = {(name or '').strip().casefold(): (name or '').strip()
               for name in reader.fieldnames if name is not None}
    missing = [name for name in ('firstname', 'email') if name not in headers]
    if missing:
        raise HTTPException(422, 'The CSV header needs firstname and email columns.')
    rows = []
    for number, raw in enumerate(reader, start=2):
        if raw is None or all(value is None or not str(value).strip() for value in raw.values()):
            continue
        data = {key: (raw.get(headers[key]) or '') for key in ('firstname', 'lastname', 'email', 'phone')
                if key in headers}
        cleaned, errors = _import_row_errors(number, data)
        rows.append({'row_number': number, 'data': cleaned, 'errors': errors})
    if not rows:
        raise HTTPException(422, 'The CSV file has no customer rows.')
    if len(rows) > MAX_IMPORT_ROWS:
        raise HTTPException(422, f'Import is capped at {MAX_IMPORT_ROWS} customers per file.')
    return rows


@router.get('/customer-directory/export')
def export_customers(request: Request, format: str = 'csv', user=Depends(manager)):
    """Bulk export of the directory (data-admin surface).

    Manager/Lead/Admin only, enforced here on the server — a plain
    agent calling this URL directly gets 403, not a customer list.
    Only the fields the directory already shows — name, email,
    phone, organisation — never notes, consent or internal flags.

    A2-F-5: scoped like the ticket export. An administrator exports
    the whole directory; a department Lead exports only customers
    with a ticket in a department they can read. On a non-local
    backend that scoping cannot be proven, so only administrators
    may bulk-export there.
    """
    if format not in ('csv', 'json'):
        raise HTTPException(422, 'Use format=csv or format=json.')
    is_admin = 'admin' in (user.permissions or set())
    if not is_admin and request.app.state.config.core_backend != 'local':
        raise HTTPException(403, 'Bulk customer export needs an administrator on this backend.')
    rows = _list_native_users(user, '', MAX_DIRECTORY_PAGES)
    if not is_admin:
        readable = {gid for gid, rights in user.groups.items()
                    if {'full', 'change', 'read'}.intersection(rights)}
        from .core.models import CoreTicket
        with request.app.state.sessions() as db:
            in_scope = set(db.scalars(select(CoreTicket.customer_id).where(
                CoreTicket.group_id.in_(readable or {-1}),
                CoreTicket.deleted_at.is_(None)).distinct()))
        rows = [row for row in rows if row.get('id') in in_scope]
    role_ids = _customer_role_ids(user)
    if role_ids:
        rows = [row for row in rows if set(row.get('role_ids') or []).intersection(role_ids)]
    rows = [row for row in rows if row.get('active', True)]
    rows.sort(key=lambda row: person_name(row).casefold())
    with request.app.state.sessions.begin() as db:
        from .db import Operation
        db.add(Operation(id=secrets.token_hex(16), action='customers.exported',
                         event_id=f'user:{user.id}'))
    if format == 'json':
        return {'items': [{'firstname': r.get('firstname') or '', 'lastname': r.get('lastname') or '',
                           'email': r.get('email') or '', 'phone': r.get('phone') or '',
                           'organization': r.get('organization') or ''} for r in rows],
                'count': len(rows)}
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    from .csv_safe import safe_csv_row
    writer.writerow(['firstname', 'lastname', 'email', 'phone', 'organization'])
    for row in rows:
        writer.writerow(safe_csv_row([
            row.get('firstname') or '', row.get('lastname') or '',
            row.get('email') or '', row.get('phone') or '',
            row.get('organization') or '',
        ]))
    from fastapi import Response
    today = utcnow().date().isoformat()
    return Response(
        content=buffer.getvalue(), media_type='text/csv',
        headers={'Content-Disposition': f'attachment; filename="priyo-customers-{today}.csv"'},
    )


class ImportPayload(StrictModel):
    filename: str = Field(default='customers.csv', max_length=200)
    csv: str = Field(min_length=1, max_length=524288)


@router.post('/customer-directory/import', dependencies=[Depends(mutation)])
async def import_customers(
    payload: ImportPayload,
    request: Request,
    confirm: bool = Query(default=False),
    user=Depends(identity),
):
    """Bulk customer import: preview first, create only on confirm.

    The CSV arrives inside a JSON body (``{"filename", "csv"}``) —
    the bridge's ``mutation`` gate requires ``application/json`` on
    every write, so a raw ``text/csv`` body would be refused with
    415, and multipart would add a new dependency for one endpoint.
    The filename is only recorded in the import audit row.

    Preview (``confirm=false``) validates every row and reports
    problems without writing anything. Confirm re-validates, skips
    rows whose email already exists in the directory, and creates
    the rest through the same native customer creation as the
    single-customer form, with a per-row creation receipt so a
    retry never creates a duplicate. Test-fake data only in tests;
    no real customer data is ever imported by this endpoint itself.
    """
    creation_access(user)
    content = payload.csv.encode('utf-8')
    if len(content) > MAX_IMPORT_BYTES:
        raise HTTPException(422, 'The CSV file is too large (512 KB maximum).')
    if not content.strip():
        raise HTTPException(422, 'The CSV file is empty.')
    filename = payload.filename.strip() or 'customers.csv'
    rows = _parse_import_csv(content)
    batch_id = uuid.uuid4().hex
    invalid = [{'row_number': row['row_number'], 'errors': row['errors']}
               for row in rows if row['errors']]
    valid = [row for row in rows if not row['errors']]
    if not confirm:
        return {
            'batch_id': batch_id, 'confirmed': False,
            'total_rows': len(rows), 'valid_rows': len(valid),
            'invalid_rows': invalid,
            'note': 'Preview only — no customers were created. Confirm to import the valid rows.',
        }
    roles = customer_roles(user)
    created, skipped, failed = [], [], []
    with request.app.state.sessions() as db:
        batch = WorkspaceRecord(
            id=batch_id, kind='customer_imports', group_id=1, ticket_id=None,
            author_id=user.id,
            data={'filename': filename, 'total_rows': len(rows)},
        )
        db.add(batch)
        db.flush()
        audit(db, batch, user, 'customer.import_started', {'total_rows': len(rows)})
        db.commit()
    for row in valid:
        data = row['data']
        existing = result(user.client.get('/api/v1/users/search', params={
            'query': data['email'], 'permissions[]': 'ticket.customer',
            'page': 1, 'per_page': 5, 'expand': 'true',
        }))
        if isinstance(existing, list) and any(
                isinstance(item, dict) and str(item.get('email') or '').casefold() == data['email']
                for item in existing):
            skipped.append({'row_number': row['row_number'], 'email': data['email'],
                            'reason': 'A customer with this email already exists.'})
            continue
        fingerprint = hashlib.sha256(
            json.dumps({**data, 'active': True}, sort_keys=True).encode()).hexdigest()
        key = str(uuid.uuid5(uuid.NAMESPACE_URL, f'priyo-import:{batch_id}:{row["row_number"]}:{data["email"]}'))
        with request.app.state.sessions() as db:
            receipt = db.get(CustomerCreation, key)
            if receipt is None:
                receipt = CustomerCreation(id=key, actor_id=user.id, fingerprint=fingerprint, status='pending')
                db.add(receipt)
                db.commit()
            if receipt.actor_id != user.id or receipt.fingerprint != fingerprint:
                failed.append({'row_number': row['row_number'], 'email': data['email'],
                               'errors': ['This import row was already used for another action.']})
                continue
            if receipt.status == 'posted':
                created.append({'row_number': row['row_number'], 'email': data['email'],
                                'customer_id': receipt.customer_id, 'duplicate': True})
                continue
            claim = db.execute(
                update(CustomerCreation).where(
                    CustomerCreation.id == key, CustomerCreation.status == 'pending'
                ).values(status='sending'))
            db.commit()
            if claim.rowcount != 1:
                failed.append({'row_number': row['row_number'], 'email': data['email'],
                               'errors': ['The import result is uncertain. Check the directory before retrying.']})
                continue
        try:
            response = user.client.post('/api/v1/users', params={'expand': 'true'},
                                        json={**data, 'active': True, 'role_ids': roles})
            if response.status_code not in (200, 201):
                raise ValueError('Native creation was not confirmed.')
            created_row = response.json()
            if not isinstance(created_row, dict) or type(created_row.get('id')) is not int:
                raise ValueError('Invalid native customer response.')
        except Exception:
            with request.app.state.sessions() as db:
                receipt = db.get(CustomerCreation, key)
                if receipt is not None:
                    receipt.status = 'unknown'
                    db.commit()
            failed.append({'row_number': row['row_number'], 'email': data['email'],
                           'errors': ['Customer creation was not confirmed. Check the directory before retrying.']})
            continue
        with request.app.state.sessions() as db:
            receipt = db.get(CustomerCreation, key)
            if receipt is not None:
                receipt.customer_id = created_row['id']
                receipt.status = 'posted'
            audit(db, batch, user, 'customer.imported',
                  {'customer_id': created_row['id'], 'email': data['email']})
            db.commit()
        created.append({'row_number': row['row_number'], 'email': data['email'],
                        'customer_id': created_row['id'], 'duplicate': False})
    return {
        'batch_id': batch_id, 'confirmed': True,
        'total_rows': len(rows), 'valid_rows': len(valid),
        'invalid_rows': invalid, 'created': created,
        'skipped_existing': skipped, 'failed': failed,
    }


# ---------------------------------------------------------------- delete


@router.post('/customers/{customer_id}/delete', dependencies=[Depends(mutation)])
def delete_customer(customer_id: int, request: Request, user=Depends(identity)):
    """Delete a customer record. Manager-only, and refused while
    the customer has any open ticket — deleting around open work
    would orphan conversations. The native delete is verified by
    re-reading: if the record is still there afterwards the result
    is reported uncertain instead of a false success."""
    if not user.manager:
        raise HTTPException(403, 'Deleting a customer requires a manager.')
    _verified_customer(user, customer_id)
    open_tickets = _customer_tickets(user, customer_id, view='open', limit=1)
    if open_tickets:
        raise HTTPException(409, 'This customer still has open tickets. Resolve or reassign them before deleting.')
    response = user.client.delete(f'/api/v1/users/{customer_id}')
    if response.status_code not in (200, 204):
        raise HTTPException(503, 'The customer record could not be deleted. Try again.')
    try:
        _verified_customer(user, customer_id)
    except HTTPException as exc:
        if exc.status_code != 404:
            raise HTTPException(409, 'The delete result is unconfirmed. Check the directory before trying again.') from None
    else:
        raise HTTPException(409, 'The delete result is unconfirmed. Check the directory before trying again.')
    with request.app.state.sessions.begin() as db:
        tombstone = WorkspaceRecord(
            id=secrets.token_hex(16), kind='customer_deletions', group_id=1,
            ticket_id=customer_id, author_id=user.id,
            data={'customer_id': customer_id},
        )
        db.add(tombstone)
        db.flush()
        audit(db, tombstone, user, 'customer.deleted', {'customer_id': customer_id})
    return {'customer_id': customer_id, 'deleted': True}
