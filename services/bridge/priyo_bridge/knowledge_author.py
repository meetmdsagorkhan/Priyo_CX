"""In-app knowledge base authoring drafts with review and publication workflow."""
import secrets
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select

from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, manager, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk/knowledge')


class KnowledgeDraftPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    title: str = Field(min_length=3, max_length=240)
    body: str = Field(min_length=10, max_length=20000)
    audience: Literal['public', 'internal'] = 'internal'
    locale: str = Field(default='en-us', min_length=2, max_length=12)


@router.get('/drafts')
def list_drafts(request: Request, user=Depends(identity)):
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    if not readable:
        return {'items': []}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'knowledge_drafts', WorkspaceRecord.group_id.in_(readable))
            .order_by(WorkspaceRecord.updated_at.desc())
        ))
    return {'items': [{'id': r.id, 'group_id': r.group_id, 'author_id': r.author_id, **r.data, 'updated_at': timestamp(r.updated_at)} for r in rows]}


@router.post('/drafts', status_code=201, dependencies=[Depends(mutation)])
def create_draft(payload: KnowledgeDraftPayload, request: Request, user=Depends(identity)):
    user.group(payload.group_id, write=True)
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='knowledge_drafts',
        group_id=payload.group_id,
        ticket_id=None,
        author_id=user.id,
        data={**payload.model_dump(exclude={'group_id'}), 'status': 'draft', 'approved_by': None},
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return {'id': row.id, 'group_id': row.group_id, **row.data, 'updated_at': timestamp(row.updated_at)}


@router.post('/drafts/{draft_id}/approve', dependencies=[Depends(mutation)])
def approve_draft(draft_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, draft_id)
        if row is None or row.kind != 'knowledge_drafts':
            raise HTTPException(404, 'Knowledge draft not found.')
        user.group(row.group_id, write=True)
        data = dict(row.data)
        data['status'] = 'approved'
        data['approved_by'] = user.id
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        db.add(WorkspaceAudit(id=secrets.token_hex(16), record_id=row.id, actor_id=user.id, action='knowledge.approved', detail={'audience': data['audience']}))
    return {'id': row.id, 'status': 'approved', 'approved_by': user.id}


@router.post('/drafts/{draft_id}/publish', dependencies=[Depends(mutation)])
def publish_draft(draft_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions() as db:
        row = db.get(WorkspaceRecord, draft_id)
        if row is None or row.kind != 'knowledge_drafts':
            raise HTTPException(404, 'Knowledge draft not found.')
        user.group(row.group_id, write=True)
    raise HTTPException(501, 'Native knowledge publication is not implemented. This draft was not published to the help center. You can approve it for review.')
