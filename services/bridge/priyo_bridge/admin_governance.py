"""Department feature flags and read-only administrative audit log."""
import hashlib
import secrets
from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field
from sqlalchemy import select

from .db import Operation, WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, manager, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk/admin')


class FeatureFlagsPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    ai_copilot: bool = True
    community_forum: bool = True
    csat_surveys: bool = True
    time_tracking: bool = True
    proactive_campaigns: bool = False


def _default_flags():
    return {
        'ai_copilot': True,
        'community_forum': True,
        'csat_surveys': True,
        'time_tracking': True,
        'proactive_campaigns': False,
    }


@router.get('/feature-flags')
def get_feature_flags(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    fid = hashlib.sha256(f'flags:{group_id}'.encode()).hexdigest()[:32]
    with request.app.state.sessions() as db:
        row = db.get(WorkspaceRecord, fid)
    return {'group_id': group_id, **(_default_flags() if row is None else {**_default_flags(), **(row.data or {})})}


@router.put('/feature-flags', dependencies=[Depends(mutation)])
def put_feature_flags(payload: FeatureFlagsPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    fid = hashlib.sha256(f'flags:{payload.group_id}'.encode()).hexdigest()[:32]
    data = payload.model_dump(exclude={'group_id'})
    now = utcnow()
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, fid)
        if row is None:
            row = WorkspaceRecord(id=fid, kind='feature_flags', group_id=payload.group_id, ticket_id=None, author_id=user.id, data=data, created_at=now, updated_at=now)
            db.add(row)
            db.flush()
        else:
            row.data = data
            row.updated_at = now
            row.version += 1
        db.add(WorkspaceAudit(id=secrets.token_hex(16), record_id=fid, actor_id=user.id, action='admin.feature_flags_updated', detail=data))
    return {'group_id': payload.group_id, **data}


@router.get('/audit-log')
def audit_log(request: Request, limit: int = Query(default=30, ge=1, le=100), user=Depends(manager)):
    with request.app.state.sessions() as db:
        audits = list(db.scalars(select(WorkspaceAudit).order_by(WorkspaceAudit.created_at.desc()).limit(limit)))
        ops = list(db.scalars(select(Operation).order_by(Operation.created_at.desc()).limit(limit)))
    entries = [
        {'id': a.id, 'source': 'workspace', 'action': a.action, 'actor_id': a.actor_id, 'record_id': a.record_id, 'created_at': timestamp(a.created_at)}
        for a in audits
    ] + [
        {'id': o.id, 'source': 'operation', 'action': o.action, 'actor_id': None, 'record_id': o.event_id, 'created_at': timestamp(o.created_at)}
        for o in ops
    ]
    entries.sort(key=lambda e: e['created_at'], reverse=True)
    return {'items': entries[:limit]}
