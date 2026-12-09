"""Department-scoped ticket macros (one-click status/priority + internal note)."""
import secrets
import hashlib
import json
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .db import NativeAction, WorkspaceRecord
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


class ApplyMacro(StrictModel):
    request_id: UUID


@router.post('/tickets/{id}/macros/{macro_id}', dependencies=[Depends(mutation)])
def apply_macro(id: int, macro_id: str, payload: ApplyMacro, request: Request, user=Depends(identity)):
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
    # Phase 5: a macro that moves a ticket to an approval-gated state
    # is refused server-side, like any other transition. The refusal
    # is recorded by approval_gates; no native write happens.
    approved_gate = None
    if macro.data.get('state_id') is not None:
        from .approval_gates import enforce_transition
        with request.app.state.sessions() as gate_db:
            approved_gate = enforce_transition(
                gate_db, ticket_id=id,
                state_id=macro.data['state_id'], actor_id=user.id)
    note_body = (macro.data.get('note_body') or '').strip()
    if note_body:
        # Zammad supports article creation inside the ticket update: one native
        # write for both metadata and the private note.
        updates['article'] = {
            'body': note_body, 'content_type': 'text/plain',
            'type': 'note', 'sender': 'Agent', 'internal': True,
        }
    fingerprint = hashlib.sha256(json.dumps({
        'operation': 'apply_macro', 'macro_id': macro_id,
        'ticket_id': id, 'updates': updates,
    }, sort_keys=True).encode()).hexdigest()
    key = str(payload.request_id)
    with request.app.state.sessions() as db:
        action = db.get(NativeAction, key)
        if action is None:
            action = NativeAction(id=key, actor_id=user.id, ticket_id=id, fingerprint=fingerprint, status='pending')
            try:
                db.add(action)
                db.commit()
            except IntegrityError:
                db.rollback()
                action = db.get(NativeAction, key)
        if action.actor_id != user.id or action.ticket_id != id or action.fingerprint != fingerprint:
            raise HTTPException(409, 'This request identifier was already used for another action.')
        duplicate = action.status == 'posted'
        if not duplicate:
            claim = db.execute(update(NativeAction).where(
                NativeAction.id == key, NativeAction.status == 'pending',
            ).values(status='sending'))
            db.commit()
            if claim.rowcount != 1:
                raise HTTPException(409, 'Macro result is uncertain or already submitted. Check its saved result; it will not be replayed.')
            try:
                response = user.client.put(f'/api/v1/tickets/{id}', params={'expand': 'true'}, json=updates)
                if response.status_code != 200:
                    action.status = 'rejected' if response.status_code in (401, 403, 422) else 'unknown'
                    db.commit()
                    raise HTTPException(409, 'Macro application was not confirmed. Check the saved result before another action.')
                native = response.json()
                if not isinstance(native, dict) or type(native.get('id')) is not int or native['id'] != id:
                    raise ValueError('Invalid native confirmation')
            except (httpx.HTTPError, ValueError, TypeError):
                action.status = 'unknown'
                db.commit()
                raise HTTPException(409, 'Macro application was not confirmed. Check its saved result; it will not be replayed.') from None
            action.status = 'posted'
            db.commit()
            if approved_gate is not None:
                # One approval authorises exactly one transition.
                from .approval_gates import consume_approval
                with request.app.state.sessions.begin() as gate_db:
                    gate_row = gate_db.get(WorkspaceRecord, approved_gate.id)
                    if gate_row is not None:
                        consume_approval(gate_db, gate_row, user)
    return {
        'ticket_id': id, 'applied': macro.data.get('title', ''),
        'updated_ticket': any(k != 'article' for k in updates),
        'added_note': bool(note_body), 'duplicate': duplicate,
    }
