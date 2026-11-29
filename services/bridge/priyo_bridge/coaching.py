"""Agent coaching and QA calibration sessions."""
import secrets
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select

from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, manager, mutation
from .workspace import person, timestamp

router = APIRouter(prefix='/cx/desk/coaching')


class CoachingPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    agent_id: int = Field(gt=0, strict=True)
    ticket_id: int | None = Field(default=None, gt=0, strict=True)
    focus_area: str = Field(min_length=3, max_length=160)
    action_plan: str = Field(min_length=5, max_length=4000)


@router.get('/sessions')
def list_sessions(request: Request, user=Depends(identity)):
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    if not readable:
        return {'items': []}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'coaching_sessions', WorkspaceRecord.group_id.in_(readable))
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    items = []
    for row in rows:
        data = row.data or {}
        if not user.manager and data.get('agent_id') != user.id:
            continue
        items.append({'id': row.id, 'group_id': row.group_id, 'ticket_id': row.ticket_id, 'coach_id': row.author_id, **data, 'created_at': timestamp(row.created_at)})
    return {'items': items}


@router.post('/sessions', status_code=201, dependencies=[Depends(mutation)])
def create_session(payload: CoachingPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    person(user, payload.agent_id)
    if payload.ticket_id and user.ticket(payload.ticket_id).get('group_id') != payload.group_id:
        raise HTTPException(422, 'Linked ticket belongs to a different support group.')
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='coaching_sessions',
        group_id=payload.group_id,
        ticket_id=payload.ticket_id,
        author_id=user.id,
        data={'agent_id': payload.agent_id, 'focus_area': payload.focus_area, 'action_plan': payload.action_plan, 'acknowledged_at': None},
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return {'id': row.id, 'group_id': row.group_id, 'ticket_id': row.ticket_id, 'coach_id': user.id, **row.data}


@router.post('/sessions/{session_id}/acknowledge', dependencies=[Depends(mutation)])
def acknowledge_session(session_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, session_id)
        if row is None or row.kind != 'coaching_sessions':
            raise HTTPException(404, 'Coaching session not found.')
        user.group(row.group_id)
        if row.data.get('agent_id') != user.id:
            raise HTTPException(403, 'Only the coached agent can acknowledge this session.')
        data = dict(row.data)
        if data.get('acknowledged_at'):
            return {'id': row.id, 'acknowledged_at': data['acknowledged_at']}
        now = utcnow()
        data['acknowledged_at'] = timestamp(now).isoformat()
        row.data = data
        row.updated_at = now
        row.version += 1
        db.add(WorkspaceAudit(id=secrets.token_hex(16), record_id=row.id, actor_id=user.id, action='coaching.acknowledged', detail={}))
    return {'id': row.id, 'acknowledged_at': data['acknowledged_at']}
