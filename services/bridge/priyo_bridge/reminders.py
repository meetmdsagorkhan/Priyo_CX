"""Scheduled ticket follow-up reminders."""
import secrets
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, field_validator
from sqlalchemy import select

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .inbox import checked
from .native import identity, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk')


class ReminderPayload(StrictModel):
    remind_at: datetime
    note: str = Field(min_length=2, max_length=500)

    @field_validator('remind_at')
    @classmethod
    def tz_aware(cls, value):
        if value.tzinfo is None:
            raise ValueError('Reminder time must include a timezone.')
        return value.astimezone(timezone.utc)


@router.get('/tickets/{id}/reminders')
def list_reminders(id: int, request: Request, user=Depends(identity)):
    checked(user, id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'ticket_reminders', WorkspaceRecord.ticket_id == id)
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    return {'items': [{'id': r.id, 'agent_id': r.author_id, **r.data, 'created_at': timestamp(r.created_at)} for r in rows]}


@router.post('/tickets/{id}/reminders', status_code=201, dependencies=[Depends(mutation)])
def create_reminder(id: int, payload: ReminderPayload, request: Request, user=Depends(identity)):
    ticket = checked(user, id, True)
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='ticket_reminders',
        group_id=ticket.get('group_id') or 1,
        ticket_id=id,
        author_id=user.id,
        data={'remind_at': payload.remind_at.isoformat(), 'note': payload.note, 'completed_at': None},
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return {'id': row.id, 'agent_id': user.id, **row.data}


@router.post('/tickets/{id}/reminders/{reminder_id}/complete', dependencies=[Depends(mutation)])
def complete_reminder(id: int, reminder_id: str, request: Request, user=Depends(identity)):
    checked(user, id, True)
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, reminder_id)
        if row is None or row.kind != 'ticket_reminders' or row.ticket_id != id:
            raise HTTPException(404, 'Reminder not found.')
        data = dict(row.data)
        if not data.get('completed_at'):
            now = utcnow()
            data['completed_at'] = timestamp(now).isoformat()
            row.data = data
            row.updated_at = now
            row.version += 1
    return {'id': row.id, 'completed_at': data['completed_at']}
