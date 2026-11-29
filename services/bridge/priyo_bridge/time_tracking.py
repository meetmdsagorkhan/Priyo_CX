"""Ticket time-tracking entries and effort analysis."""
import secrets
from typing import Literal
from fastapi import APIRouter, Depends, Request
from pydantic import Field
from sqlalchemy import select

from .db import WorkspaceRecord
from .domain import StrictModel
from .inbox import checked
from .native import identity, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk')


class TimeEntryPayload(StrictModel):
    minutes: int = Field(ge=1, le=1440, strict=True)
    category: Literal['investigation', 'customer_call', 'escalation', 'resolution'] = 'investigation'
    billable: bool = False
    note: str = Field(default='', max_length=500)


@router.get('/tickets/{id}/time-entries')
def list_time_entries(id: int, request: Request, user=Depends(identity)):
    checked(user, id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'time_entries', WorkspaceRecord.ticket_id == id)
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    items = [{'id': r.id, 'agent_id': r.author_id, **r.data, 'created_at': timestamp(r.created_at)} for r in rows]
    total_minutes = sum(item.get('minutes', 0) for item in items)
    return {'items': items, 'total_minutes': total_minutes}


@router.post('/tickets/{id}/time-entries', status_code=201, dependencies=[Depends(mutation)])
def add_time_entry(id: int, payload: TimeEntryPayload, request: Request, user=Depends(identity)):
    ticket = checked(user, id, True)
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='time_entries',
        group_id=ticket.get('group_id') or 1,
        ticket_id=id,
        author_id=user.id,
        data=payload.model_dump(),
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return {'id': row.id, 'agent_id': user.id, **row.data, 'created_at': timestamp(row.created_at)}


@router.get('/reports/time')
def time_report(request: Request, user=Depends(identity)):
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    if not readable:
        return {'total_minutes': 0, 'billable_minutes': 0, 'by_category': {}}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord).where(WorkspaceRecord.kind == 'time_entries', WorkspaceRecord.group_id.in_(readable))
        ))
    total = 0
    billable = 0
    by_category: dict[str, int] = {}
    for row in rows:
        mins = (row.data or {}).get('minutes', 0)
        cat = (row.data or {}).get('category', 'investigation')
        total += mins
        if (row.data or {}).get('billable'):
            billable += mins
        by_category[cat] = by_category.get(cat, 0) + mins
    return {'total_minutes': total, 'billable_minutes': billable, 'by_category': by_category}
