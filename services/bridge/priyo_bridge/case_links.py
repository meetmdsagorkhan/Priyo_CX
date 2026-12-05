"""Typed ticket links and parent-child case dependencies over native tickets."""
import hashlib
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .db import WorkspaceRecord
from .domain import StrictModel
from .native import identity, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk')


class CreateCaseLink(StrictModel):
    target_ticket_id: int = Field(gt=0)
    relation: Literal['parent', 'child', 'related', 'duplicate']


def _canonical(ticket_id: int, target_id: int, relation: str):
    if relation == 'child':
        return target_id, ticket_id, 'parent'
    if relation in ('related', 'duplicate') and target_id < ticket_id:
        return target_id, ticket_id, relation
    return ticket_id, target_id, relation


def create_case_link_record(db, *, ticket_id: int, target_ticket_id: int,
                            relation: str, author_id: int, group_id: int) -> str:
    """Insert one link row, or return the existing id when the same
    link already exists. Shared by the link endpoint and by merge,
    split and clone, so all four write exactly one link shape.
    ``db`` must be an open session the caller commits."""
    parent_id, child_id, rel = _canonical(ticket_id, target_ticket_id, relation)
    link_id = hashlib.sha256(f'case_link:{parent_id}:{child_id}:{rel}'.encode()).hexdigest()[:32]
    if rel == 'parent' and _has_ancestor_path(db, parent_id, child_id):
        raise HTTPException(422, 'Parent-child links cannot form a cycle.')
    existing = db.get(WorkspaceRecord, link_id)
    if existing is not None:
        return existing.id
    row = WorkspaceRecord(
        id=link_id,
        kind='case_links',
        group_id=group_id,
        ticket_id=parent_id,
        author_id=author_id,
        data={'target_ticket_id': child_id, 'relation': rel},
    )
    try:
        db.add(row)
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = db.get(WorkspaceRecord, link_id)
        if existing is None:
            raise
        return existing.id
    return link_id


def _effective_relation(row: WorkspaceRecord, viewer_ticket_id: int) -> tuple[int, str]:
    rel = row.data.get('relation', 'related')
    target_id = row.data.get('target_ticket_id')
    if row.ticket_id == viewer_ticket_id:
        if rel == 'parent':
            return target_id, 'child'
        if rel == 'child':
            return target_id, 'parent'
        return target_id, rel
    return row.ticket_id, rel


def _has_ancestor_path(db, start_id: int, search_id: int) -> bool:
    """Return True if start_id already has search_id as an ancestor via parent links."""
    rows = list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'case_links')))
    parents_of: dict[int, list[int]] = {}
    for row in rows:
        if row.data.get('relation') == 'parent' and isinstance(row.ticket_id, int) and isinstance(row.data.get('target_ticket_id'), int):
            # ticket_id is parent of target_ticket_id
            parents_of.setdefault(row.data['target_ticket_id'], []).append(row.ticket_id)
    seen = set()
    stack = [start_id]
    while stack:
        cur = stack.pop()
        if cur == search_id:
            return True
        if cur in seen:
            continue
        seen.add(cur)
        stack.extend(parents_of.get(cur, []))
    return False


@router.get('/tickets/{id}/links')
def list_links(id: int, request: Request, user=Depends(identity)):
    user.ticket(id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'case_links')
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    items = []
    has_open_children = False
    for row in rows:
        if row.ticket_id != id and row.data.get('target_ticket_id') != id:
            continue
        other_id, rel = _effective_relation(row, id)
        if not isinstance(other_id, int) or other_id <= 0:
            continue
        try:
            other = user.ticket(other_id, expand=True)
        except HTTPException:
            continue
        state = other.get('state') if isinstance(other.get('state'), str) else None
        if rel == 'child' and state != 'closed':
            has_open_children = True
        items.append({
            'id': row.id,
            'ticket_id': other_id,
            'number': other.get('number'),
            'title': other.get('title'),
            'state': state,
            'relation': rel,
            'created_at': timestamp(row.created_at),
        })
    return {'items': items, 'has_open_children': has_open_children}


@router.post('/tickets/{id}/links', status_code=201, dependencies=[Depends(mutation)])
def create_link(id: int, payload: CreateCaseLink, request: Request, user=Depends(identity)):
    if id == payload.target_ticket_id:
        raise HTTPException(422, 'A ticket cannot be linked to itself.')
    src = user.ticket(id)
    user.group(src.get('group_id'), write=True)
    user.ticket(payload.target_ticket_id)

    with request.app.state.sessions() as db:
        link_id = create_case_link_record(
            db, ticket_id=id, target_ticket_id=payload.target_ticket_id,
            relation=payload.relation, author_id=user.id,
            group_id=src.get('group_id') or 1)
        db.commit()
    return {'id': link_id, 'ticket_id': payload.target_ticket_id, 'relation': payload.relation}


@router.post('/tickets/{id}/links/{link_id}/delete', dependencies=[Depends(mutation)])
def delete_link(id: int, link_id: str, request: Request, user=Depends(identity)):
    src = user.ticket(id)
    user.group(src.get('group_id'), write=True)
    with request.app.state.sessions() as db:
        row = db.get(WorkspaceRecord, link_id)
        if row is None or row.kind != 'case_links' or (row.ticket_id != id and row.data.get('target_ticket_id') != id):
            raise HTTPException(404, 'Case link not found.')
        db.delete(row)
        db.commit()
    return {'status': 'deleted'}
