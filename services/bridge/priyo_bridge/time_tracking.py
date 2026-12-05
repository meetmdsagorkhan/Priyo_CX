"""Ticket time-tracking entries and effort analysis.

Zoho's Time Entry tab adds what the first version did not model:
a cost per hour (BDT), a charge type, an entry mode and an entry date,
plus Billable / Non-Billable views and totals for time and cost.
Cost is computed per entry — hourly charges at minutes/60 x rate,
a fixed charge counts its rate once, "none" costs nothing — and the
list response carries both totals so the UI never invents them.
"""
import re
import secrets
from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field
from sqlalchemy import select

from .db import WorkspaceRecord
from .domain import StrictModel
from .inbox import checked
from .native import identity, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk')

CURRENCY = 'BDT'
CHARGE_TYPES = ('none', 'hourly', 'fixed')
MODES = ('manual', 'automatic')


def entry_cost(entry: dict) -> float:
    """Cost of one stored entry in BDT. Unknown shapes cost nothing
    rather than failing the whole list."""
    try:
        minutes = float(entry.get('minutes') or 0)
        rate = float(entry.get('cost_per_hour') or 0)
    except (TypeError, ValueError):
        return 0.0
    charge = entry.get('charge_type') or 'none'
    if charge == 'hourly':
        return round(minutes / 60 * rate, 2)
    if charge == 'fixed':
        return round(rate, 2)
    return 0.0


def _entry_view(row: WorkspaceRecord) -> dict:
    data = dict(row.data or {})
    return {'id': row.id, 'agent_id': row.author_id, **data,
            'cost': entry_cost(data), 'created_at': timestamp(row.created_at)}


class TimeEntryPayload(StrictModel):
    minutes: int = Field(ge=1, le=1440, strict=True)
    category: Literal['investigation', 'customer_call', 'escalation', 'resolution'] = 'investigation'
    billable: bool = False
    note: str = Field(default='', max_length=500)
    entry_date: str = Field(default='', max_length=10)
    cost_per_hour: float = Field(default=0, ge=0, le=100000)
    charge_type: Literal['none', 'hourly', 'fixed'] = 'none'
    mode: Literal['manual', 'automatic'] = 'manual'


@router.get('/tickets/{id}/time-entries')
def list_time_entries(id: int, request: Request,
                      billable: bool | None = Query(default=None),
                      sort: str = Query(default='newest'),
                      user=Depends(identity)):
    if sort not in ('newest', 'total_time'):
        from fastapi import HTTPException
        raise HTTPException(422, 'Sort must be newest or total_time.')
    checked(user, id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'time_entries', WorkspaceRecord.ticket_id == id)
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    items = [_entry_view(r) for r in rows]
    if billable is not None:
        items = [i for i in items if bool(i.get('billable')) is billable]
    if sort == 'total_time':
        items.sort(key=lambda i: i.get('minutes', 0), reverse=True)
    total_minutes = sum(item.get('minutes', 0) for item in items)
    total_cost = round(sum(item.get('cost', 0) for item in items), 2)
    billable_minutes = sum(item.get('minutes', 0) for item in items if item.get('billable'))
    billable_cost = round(sum(item.get('cost', 0) for item in items if item.get('billable')), 2)
    return {'items': items, 'total_minutes': total_minutes, 'total_cost': total_cost,
            'billable_minutes': billable_minutes, 'billable_cost': billable_cost,
            'currency': CURRENCY}


@router.post('/tickets/{id}/time-entries', status_code=201, dependencies=[Depends(mutation)])
def add_time_entry(id: int, payload: TimeEntryPayload, request: Request, user=Depends(identity)):
    from fastapi import HTTPException
    ticket = checked(user, id, True)
    entry_date = payload.entry_date.strip()
    if entry_date:
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', entry_date):
            raise HTTPException(422, 'Entry date must be YYYY-MM-DD.')
        try:
            date.fromisoformat(entry_date)
        except ValueError:
            raise HTTPException(422, 'Entry date must be a real calendar date.') from None
    else:
        entry_date = date.today().isoformat()
    if payload.charge_type == 'none' and payload.cost_per_hour:
        raise HTTPException(422, 'Set a charge type (hourly or fixed) to record a cost per hour.')
    data = payload.model_dump()
    data['entry_date'] = entry_date
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='time_entries',
        group_id=ticket.get('group_id') or 1,
        ticket_id=id,
        author_id=user.id,
        data=data,
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return _entry_view(row)


@router.get('/reports/time')
def time_report(request: Request, user=Depends(identity)):
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    if not readable:
        return {'total_minutes': 0, 'billable_minutes': 0, 'by_category': {},
                'total_cost': 0, 'billable_cost': 0, 'currency': CURRENCY}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord).where(WorkspaceRecord.kind == 'time_entries', WorkspaceRecord.group_id.in_(readable))
        ))
    total = 0
    billable = 0
    total_cost = 0.0
    billable_cost = 0.0
    by_category: dict[str, int] = {}
    for row in rows:
        data = row.data or {}
        mins = data.get('minutes', 0)
        cat = data.get('category', 'investigation')
        total += mins
        cost = entry_cost(data)
        total_cost += cost
        if data.get('billable'):
            billable += mins
            billable_cost += cost
        by_category[cat] = by_category.get(cat, 0) + mins
    return {'total_minutes': total, 'billable_minutes': billable, 'by_category': by_category,
            'total_cost': round(total_cost, 2), 'billable_cost': round(billable_cost, 2),
            'currency': CURRENCY}
