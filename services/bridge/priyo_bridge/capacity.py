"""Workforce capacity limits, agent leave windows, and live workload checks."""
import hashlib
import secrets
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, model_validator
from sqlalchemy import select

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .inbox import queue_parameters, result
from .native import identity, manager, mutation
from .workspace import person, timestamp

router = APIRouter(prefix='/cx/desk/workforce')


class CapacityProfile(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    agent_id: int = Field(gt=0, strict=True)
    max_open_tickets: int = Field(ge=1, le=200, strict=True)
    skills: list[str] = Field(default_factory=list, max_length=20)
    available_for_routing: bool = True


class LeaveWindow(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    agent_id: int = Field(gt=0, strict=True)
    starts_at: datetime
    ends_at: datetime
    reason: str = Field(default='', max_length=300)

    @model_validator(mode='after')
    def valid_dates(self):
        if self.starts_at.tzinfo is None or self.ends_at.tzinfo is None:
            raise ValueError('Leave dates must include a timezone.')
        if self.ends_at <= self.starts_at:
            raise ValueError('Leave end time must be after start time.')
        self.starts_at = self.starts_at.astimezone(timezone.utc)
        self.ends_at = self.ends_at.astimezone(timezone.utc)
        return self


@router.put('/capacity', dependencies=[Depends(mutation)])
def set_capacity(payload: CapacityProfile, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    person(user, payload.agent_id)
    cid = hashlib.sha256(f'capacity:{payload.group_id}:{payload.agent_id}'.encode()).hexdigest()[:32]
    data = payload.model_dump(exclude={'group_id'})
    now = utcnow()
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, cid)
        if row is None:
            row = WorkspaceRecord(id=cid, kind='agent_capacity', group_id=payload.group_id, ticket_id=None, author_id=user.id, data=data, created_at=now, updated_at=now)
            db.add(row)
        else:
            row.data = data
            row.updated_at = now
            row.version += 1
    return {'id': cid, 'group_id': payload.group_id, **data}


@router.get('/capacity')
def list_capacity(request: Request, group_id: int | None = Query(default=None, gt=0), user=Depends(identity)):
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    allowed = {group_id} if group_id is not None and (user.group(group_id) or True) else readable
    if not allowed:
        return {'items': []}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'agent_capacity', WorkspaceRecord.group_id.in_(allowed))))
    return {'items': [{'id': r.id, 'group_id': r.group_id, **r.data, 'updated_at': timestamp(r.updated_at)} for r in rows]}


@router.post('/leave', status_code=201, dependencies=[Depends(mutation)])
def create_leave(payload: LeaveWindow, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    person(user, payload.agent_id)
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='agent_leave',
        group_id=payload.group_id,
        ticket_id=None,
        author_id=user.id,
        data=payload.model_dump(mode='json', exclude={'group_id'}),
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return {'id': row.id, 'group_id': row.group_id, **row.data}


@router.get('/workload')
def workload(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    now = utcnow()
    with request.app.state.sessions() as db:
        capacities = list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'agent_capacity', WorkspaceRecord.group_id == group_id)))
        leaves = list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'agent_leave', WorkspaceRecord.group_id == group_id)))

    on_leave_ids = set()
    for leave in leaves:
        start = datetime.fromisoformat(leave.data['starts_at'])
        end = datetime.fromisoformat(leave.data['ends_at'])
        if start <= now <= end:
            on_leave_ids.add(leave.data['agent_id'])

    params = queue_parameters(user, view='open', group_id=group_id) or {}
    params['per_page'] = 100
    open_tickets = result(user.client.get('/api/v1/tickets/search', params=params))
    counts: dict[int, int] = {}
    if isinstance(open_tickets, list):
        for t in open_tickets:
            oid = t.get('owner_id')
            if isinstance(oid, int) and oid > 1:
                counts[oid] = counts.get(oid, 0) + 1

    items = []
    for cap in capacities:
        aid = cap.data['agent_id']
        max_open = cap.data['max_open_tickets']
        current_open = counts.get(aid, 0)
        items.append({
            'agent_id': aid,
            'open_tickets': current_open,
            'max_open_tickets': max_open,
            'overloaded': current_open >= max_open,
            'on_leave': aid in on_leave_ids,
            'available_for_routing': bool(cap.data.get('available_for_routing', True)) and aid not in on_leave_ids and current_open < max_open,
        })
    return {'group_id': group_id, 'agents': items}
