"""Customer-scoped in-portal case notifications and alert preferences.

Notifications derive strictly from the customer's own native tickets and
public state/reply timestamps. Private notes and staff metadata are excluded.
"""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from .db import CustomerNotificationPref, CustomerTicketRead, utcnow
from .domain import StrictModel
from .inbox import result
from .native import customer_identity, mutation
from .portal import own_ticket

router = APIRouter(prefix='/cx/portal')


def _parse_utc(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        stamp = datetime.fromisoformat(value.strip().replace('Z', '+00:00'))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        return None
    return stamp.astimezone(timezone.utc)


def _normalize_stamp(value):
    parsed = _parse_utc(value)
    if parsed is None:
        raise HTTPException(422, 'Timestamp must be a timezone-aware ISO-8601 value.')
    return parsed.isoformat(timespec='microseconds')


def _pref_dict(pref):
    return {
        'notify_on_reply': True if pref is None else bool(pref.notify_on_reply),
        'notify_on_status': True if pref is None else bool(pref.notify_on_status),
        'digest_mode': 'immediate' if pref is None else pref.digest_mode,
    }


def _classify(row):
    state = row.get('state') if isinstance(row.get('state'), str) else None
    updated_dt = _parse_utc(row.get('updated_at'))
    created_dt = _parse_utc(row.get('created_at'))
    agent_dt = _parse_utc(row.get('last_contact_agent_at'))
    customer_dt = _parse_utc(row.get('last_contact_customer_at'))
    if state == 'closed':
        # Real Zammad 7.3.0 stamps last_close_at on every close and close_at
        # on the first (Ticket::SetsCloseTime); neither moves when an article
        # is added, while last_contact_agent_at does. An agent reply after
        # the latest close is the newest event, so it notifies as a reply,
        # not as the earlier resolution. Without close timestamps the old
        # behaviour stands (a close with no recorded time is the resolution).
        close_dt = _parse_utc(row.get('last_close_at')) or _parse_utc(row.get('close_at'))
        if (agent_dt is not None and close_dt is not None and agent_dt > close_dt
                and (customer_dt is None or agent_dt >= customer_dt)):
            return 'reply', 'reply'
        return 'resolved', 'status'
    if state and state.startswith('pending'):
        return 'pending', 'status'
    if agent_dt and (customer_dt is None or agent_dt >= customer_dt):
        return 'reply', 'reply'
    if updated_dt and created_dt and updated_dt > created_dt:
        return 'updated', 'status'
    return None, None


class ReadPayload(StrictModel):
    ticket_id: int | None = Field(default=None, gt=0)
    seen_updated_at: str | None = Field(default=None, max_length=40)
    mark_all: bool = False


class PreferencePayload(StrictModel):
    notify_on_reply: bool
    notify_on_status: bool
    digest_mode: Literal['immediate', 'daily_summary', 'portal_only']


@router.get('/notifications')
def list_notifications(request: Request, user=Depends(customer_identity)):
    params = {
        'query': '*',
        'page': 1,
        'per_page': 20,
        'expand': 'true',
        'sort_by': 'updated_at',
        'order_by': 'desc',
        'condition[ticket.customer_id][operator]': 'is',
        'condition[ticket.customer_id][value][]': [str(user.id)],
    }
    rows = result(user.client.get('/api/v1/tickets/search', params=params))
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise HTTPException(503, 'Could not read your case notifications.')
    own = [row for row in rows if type(row.get('customer_id')) is int and row['customer_id'] == user.id]
    ticket_ids = [row['id'] for row in own if type(row.get('id')) is int and row['id'] > 0]

    with request.app.state.sessions() as db:
        pref = db.get(CustomerNotificationPref, user.id)
        reads = {}
        if ticket_ids:
            read_rows = db.scalars(
                select(CustomerTicketRead).where(
                    CustomerTicketRead.customer_id == user.id,
                    CustomerTicketRead.ticket_id.in_(ticket_ids),
                )
            )
            reads = {row.ticket_id: row.seen_updated_at for row in read_rows}

    prefs = _pref_dict(pref)
    all_read_dt = _parse_utc(pref.all_read_before) if pref and pref.all_read_before else None

    items = []
    unread_count = 0
    for row in own:
        ticket_id = row.get('id')
        if type(ticket_id) is not int or ticket_id <= 0:
            continue
        kind, event_type = _classify(row)
        if kind is None:
            continue
        if event_type == 'reply' and not prefs['notify_on_reply']:
            continue
        if event_type == 'status' and not prefs['notify_on_status']:
            continue
        updated_at = row.get('updated_at')
        updated_dt = _parse_utc(updated_at)
        ticket_seen_dt = _parse_utc(reads.get(ticket_id))
        seen_dt = max(filter(None, [all_read_dt, ticket_seen_dt]), default=None)
        unread = updated_dt is not None and (seen_dt is None or updated_dt > seen_dt)
        if unread:
            unread_count += 1
        items.append({
            'ticket_id': ticket_id,
            'number': row.get('number'),
            'title': row.get('title'),
            'state': row.get('state'),
            'kind': kind,
            'updated_at': updated_at,
            'unread': unread,
        })

    return {'items': items, 'unread_count': unread_count, 'preferences': prefs}


@router.post('/notifications/read', dependencies=[Depends(mutation)])
def mark_read(payload: ReadPayload, request: Request, user=Depends(customer_identity)):
    if payload.ticket_id is not None:
        ticket = own_ticket(user, payload.ticket_id)
        if payload.seen_updated_at is not None:
            target_stamp = _normalize_stamp(payload.seen_updated_at)
        elif _parse_utc(ticket.get('updated_at')) is not None:
            target_stamp = _normalize_stamp(ticket.get('updated_at'))
        else:
            target_stamp = utcnow().isoformat(timespec='microseconds')
        target_dt = _parse_utc(target_stamp)
        now = utcnow()
        with request.app.state.sessions.begin() as db:
            existing = db.get(CustomerTicketRead, (user.id, payload.ticket_id))
            existing_dt = _parse_utc(existing.seen_updated_at) if existing else None
            if existing is None or existing_dt is None or (target_dt is not None and target_dt > existing_dt):
                insert = postgres_insert if db.bind.dialect.name == 'postgresql' else sqlite_insert
                stmt = insert(CustomerTicketRead).values(
                    customer_id=user.id,
                    ticket_id=payload.ticket_id,
                    seen_updated_at=target_stamp,
                    seen_at=now,
                ).on_conflict_do_update(
                    index_elements=['customer_id', 'ticket_id'],
                    set_={'seen_updated_at': target_stamp, 'seen_at': now},
                )
                db.execute(stmt)
        return {'status': 'ok'}

    if payload.mark_all:
        target_stamp = (
            _normalize_stamp(payload.seen_updated_at)
            if payload.seen_updated_at is not None
            else utcnow().isoformat(timespec='microseconds')
        )
        target_dt = _parse_utc(target_stamp)
        now = utcnow()
        with request.app.state.sessions.begin() as db:
            existing = db.get(CustomerNotificationPref, user.id)
            existing_dt = _parse_utc(existing.all_read_before) if existing and existing.all_read_before else None
            if existing is None or existing_dt is None or (target_dt is not None and target_dt > existing_dt):
                insert = postgres_insert if db.bind.dialect.name == 'postgresql' else sqlite_insert
                stmt = insert(CustomerNotificationPref).values(
                    customer_id=user.id,
                    notify_on_reply=True,
                    notify_on_status=True,
                    digest_mode='immediate',
                    all_read_before=target_stamp,
                    updated_at=now,
                ).on_conflict_do_update(
                    index_elements=['customer_id'],
                    set_={'all_read_before': target_stamp, 'updated_at': now},
                )
                db.execute(stmt)
        return {'status': 'ok'}

    raise HTTPException(422, 'Specify a ticket_id or mark_all=true.')


@router.get('/notifications/preferences')
def get_preferences(request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions() as db:
        return _pref_dict(db.get(CustomerNotificationPref, user.id))


@router.put('/notifications/preferences', dependencies=[Depends(mutation)])
def update_preferences(payload: PreferencePayload, request: Request, user=Depends(customer_identity)):
    now = utcnow()
    with request.app.state.sessions.begin() as db:
        insert = postgres_insert if db.bind.dialect.name == 'postgresql' else sqlite_insert
        stmt = insert(CustomerNotificationPref).values(
            customer_id=user.id,
            notify_on_reply=payload.notify_on_reply,
            notify_on_status=payload.notify_on_status,
            digest_mode=payload.digest_mode,
            all_read_before=None,
            updated_at=now,
        ).on_conflict_do_update(
            index_elements=['customer_id'],
            set_={
                'notify_on_reply': payload.notify_on_reply,
                'notify_on_status': payload.notify_on_status,
                'digest_mode': payload.digest_mode,
                'updated_at': now,
            },
        )
        db.execute(stmt)
    return {
        'notify_on_reply': payload.notify_on_reply,
        'notify_on_status': payload.notify_on_status,
        'digest_mode': payload.digest_mode,
    }
