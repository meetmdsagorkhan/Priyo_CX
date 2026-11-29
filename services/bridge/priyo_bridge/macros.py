"""Department-scoped ticket macros (one-click status/priority + internal note)."""
import secrets
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select

from .db import WorkspaceRecord
from .domain import StrictModel
from .inbox import checked, result
from .native import identity, manager, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk')


class MacroPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    title: str = Field(min_length=2, max_length=120)
    state_id: int | None = Field(default=None, gt=0, strict=True)
    priority_id: int | None = Field(default=None, gt=0, strict=True)
    note_body: str = Field(default='', max_length=4000)


def _dump_macro(row: WorkspaceRecord):
    return {
        'id': row.id,
        'group_id': row.group_id,
        'title': row.data.get('title', ''),
        'state_id': row.data.get('state_id'),
        'priority_id': row.data.get('priority_id'),
        'note_body': row.data.get('note_body', ''),
        'created_at': timestamp(row.created_at),
    }


@router.get('/macros')
def list_macros(request: Request, group_id: int | None = Query(default=None, gt=0), user=Depends(identity)):
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    if group_id is not None:
        user.group(group_id)
        allowed = {group_id}
    else:
        allowed = readable
    if not allowed:
        return {'items': []}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'macros', WorkspaceRecord.group_id.in_(allowed))
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    return {'items': [_dump_macro(row) for row in rows]}


@router.post('/macros', status_code=201, dependencies=[Depends(mutation)])
def create_macro(payload: MacroPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    if payload.state_id is None and payload.priority_id is None and not payload.note_body.strip():
        raise HTTPException(422, 'Configure at least one ticket change or private note for the macro.')
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='macros',
        group_id=payload.group_id,
        ticket_id=None,
        author_id=user.id,
        data={
            'title': payload.title,
            'state_id': payload.state_id,
            'priority_id': payload.priority_id,
            'note_body': payload.note_body.strip(),
        },
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return _dump_macro(row)


@router.post('/macros/{macro_id}/delete', dependencies=[Depends(mutation)])
def delete_macro(macro_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, macro_id)
        if row is None or row.kind != 'macros':
            raise HTTPException(404, 'Macro not found.')
        user.group(row.group_id, write=True)
        db.delete(row)
    return {'status': 'deleted'}


@router.post('/tickets/{id}/macros/{macro_id}', dependencies=[Depends(mutation)])
def apply_macro(id: int, macro_id: str, request: Request, user=Depends(identity)):
    ticket = checked(user, id, True)
    with request.app.state.sessions() as db:
        macro = db.get(WorkspaceRecord, macro_id)
        if macro is None or macro.kind != 'macros':
            raise HTTPException(404, 'Macro not found.')
        user.group(macro.group_id)
        if macro.group_id != ticket.get('group_id'):
            raise HTTPException(422, 'This macro belongs to a different support department.')

    updates = {}
    if macro.data.get('state_id') is not None:
        updates['state_id'] = macro.data['state_id']
    if macro.data.get('priority_id') is not None:
        updates['priority_id'] = macro.data['priority_id']
    if updates:
        result(user.client.put(f'/api/v1/tickets/{id}', params={'expand': 'true'}, json=updates))

    note_body = (macro.data.get('note_body') or '').strip()
    if note_body:
        result(user.client.post('/api/v1/ticket_articles', json={
            'ticket_id': id,
            'body': note_body,
            'content_type': 'text/plain',
            'type': 'note',
            'sender': 'Agent',
            'internal': True,
        }), expected=(200, 201))

    return {
        'ticket_id': id,
        'applied': macro.data.get('title', ''),
        'updated_ticket': bool(updates),
        'added_note': bool(note_body),
    }
