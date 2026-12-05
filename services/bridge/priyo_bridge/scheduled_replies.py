"""Scheduled replies: write a reply now, send it later.

Sending is OFF by default, exactly as Zoho Desk ships it: a manager
must enable scheduled sending first (``PUT /desk/scheduled-replies/
settings``), and every scheduled reply can be enabled or disabled
individually. A disabled reply never sends.

What is NOT here yet: no scheduler or worker sends a scheduled reply.
A reply whose time arrives stays ``scheduled`` until a dispatch
mechanism exists; the list and the queue view say so. Do not tell a
customer — or an agent — that a scheduled reply was sent. The
``dispatch`` field on every response is ``not_implemented`` until a
sender exists.
"""
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, field_validator
from sqlalchemy import select

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, manager, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk')

SETTINGS_ID = 'scheduled-replies-global'
DISPATCH = 'not_implemented'


def _checked(user, ticket_id: int, write: bool = False):
    ticket = user.ticket(ticket_id)
    user.group(ticket.get('group_id'), write)
    return ticket


def _settings(db) -> dict:
    row = db.get(WorkspaceRecord, SETTINGS_ID)
    if row is None or row.kind != 'scheduled_reply_settings':
        return {'enabled': False}
    return {'enabled': bool((row.data or {}).get('enabled'))}


@router.get('/scheduled-replies/settings')
def get_settings(request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        return {**_settings(db), 'dispatch': DISPATCH}


class SettingsPayload(StrictModel):
    enabled: bool


@router.put('/scheduled-replies/settings', dependencies=[Depends(mutation)])
def set_settings(payload: SettingsPayload, request: Request, user=Depends(manager)):
    now = utcnow()
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, SETTINGS_ID)
        if row is None:
            row = WorkspaceRecord(
                id=SETTINGS_ID, kind='scheduled_reply_settings', group_id=0,
                ticket_id=None, author_id=user.id,
                data={'enabled': payload.enabled}, created_at=now, updated_at=now)
            db.add(row)
        else:
            row.data = {'enabled': payload.enabled}
            row.updated_at = now
            row.version += 1
    return {'enabled': payload.enabled, 'dispatch': DISPATCH}


def _view(row: WorkspaceRecord) -> dict:
    data = row.data or {}
    return {
        'id': row.id, 'ticket_id': row.ticket_id,
        'body': data.get('body', ''), 'mode': data.get('mode', 'email'),
        'send_at': data.get('send_at'), 'enabled': bool(data.get('enabled')),
        'status': data.get('status', 'scheduled'), 'created_by': row.author_id,
        'created_at': timestamp(row.created_at), 'dispatch': DISPATCH,
    }


class ScheduledReplyPayload(StrictModel):
    send_at: datetime
    body: str = Field(min_length=1, max_length=40000)
    mode: str = Field(default='email', pattern='^(email|web)$')
    enabled: bool = True

    @field_validator('send_at')
    @classmethod
    def future_tz_aware(cls, value):
        if value.tzinfo is None:
            raise ValueError('Send time must include a timezone.')
        value = value.astimezone(timezone.utc)
        if value <= utcnow():
            raise ValueError('Send time must be in the future.')
        return value


@router.get('/tickets/{id}/scheduled-replies')
def list_ticket_replies(id: int, request: Request, user=Depends(identity)):
    _checked(user, id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'scheduled_replies', WorkspaceRecord.ticket_id == id)
            .order_by(WorkspaceRecord.created_at.desc())
        ))
        settings = _settings(db)
    return {'items': [_view(r) for r in rows], 'sending_enabled': settings['enabled'],
            'dispatch': DISPATCH}


@router.post('/tickets/{id}/scheduled-replies', status_code=201, dependencies=[Depends(mutation)])
def create_reply(id: int, payload: ScheduledReplyPayload, request: Request, user=Depends(identity)):
    ticket = _checked(user, id, True)
    with request.app.state.sessions() as db:
        if not _settings(db)['enabled']:
            raise HTTPException(422, 'Scheduled sending is off. A supervisor must enable it before replies can be scheduled.')
    row = WorkspaceRecord(
        id=secrets.token_hex(16), kind='scheduled_replies',
        group_id=ticket.get('group_id') or 1, ticket_id=id, author_id=user.id,
        data={'body': payload.body.strip(), 'mode': payload.mode,
              'send_at': payload.send_at.isoformat().replace('+00:00', 'Z'),
              'enabled': payload.enabled, 'status': 'scheduled'},
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return _view(row)


def _get_reply(db, ticket_id: int, reply_id: str) -> WorkspaceRecord:
    row = db.get(WorkspaceRecord, reply_id)
    if row is None or row.kind != 'scheduled_replies' or row.ticket_id != ticket_id:
        raise HTTPException(404, 'Scheduled reply not found.')
    return row


@router.post('/tickets/{id}/scheduled-replies/{reply_id}/cancel', dependencies=[Depends(mutation)])
def cancel_reply(id: int, reply_id: str, request: Request, user=Depends(identity)):
    _checked(user, id, True)
    with request.app.state.sessions.begin() as db:
        row = _get_reply(db, id, reply_id)
        if (row.data or {}).get('status') != 'scheduled':
            raise HTTPException(409, 'Only a scheduled reply can be cancelled.')
        data = dict(row.data or {})
        data['status'] = 'cancelled'
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
    return _view(row)


@router.post('/tickets/{id}/scheduled-replies/{reply_id}/enable', dependencies=[Depends(mutation)])
def enable_reply(id: int, reply_id: str, request: Request, user=Depends(identity)):
    _checked(user, id, True)
    with request.app.state.sessions.begin() as db:
        row = _get_reply(db, id, reply_id)
        if (row.data or {}).get('status') != 'scheduled':
            raise HTTPException(409, 'Only a scheduled reply can be enabled.')
        data = dict(row.data or {})
        data['enabled'] = True
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
    return _view(row)


@router.post('/tickets/{id}/scheduled-replies/{reply_id}/disable', dependencies=[Depends(mutation)])
def disable_reply(id: int, reply_id: str, request: Request, user=Depends(identity)):
    _checked(user, id, True)
    with request.app.state.sessions.begin() as db:
        row = _get_reply(db, id, reply_id)
        if (row.data or {}).get('status') != 'scheduled':
            raise HTTPException(409, 'Only a scheduled reply can be disabled.')
        data = dict(row.data or {})
        data['enabled'] = False
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
    return _view(row)


@router.get('/scheduled-replies')
def list_all_replies(request: Request, status: str = Query(default='scheduled'),
                     user=Depends(identity)):
    if status not in ('scheduled', 'cancelled', 'sent', 'all'):
        raise HTTPException(422, 'Status must be scheduled, cancelled, sent or all.')
    readable = {gid for gid, rights in user.groups.items()
                if {'full', 'change', 'read'}.intersection(rights)}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'scheduled_replies',
                   WorkspaceRecord.group_id.in_(readable) if readable else False)
            .order_by(WorkspaceRecord.created_at.desc())
        ))
        settings = _settings(db)
    items = [_view(r) for r in rows]
    if status != 'all':
        items = [i for i in items if i['status'] == status]
    return {'items': items, 'sending_enabled': settings['enabled'], 'dispatch': DISPATCH}
