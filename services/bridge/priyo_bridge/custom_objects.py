"""Supervisor-defined custom object schemas and linked customer/ticket records."""
import secrets
from typing import Any, Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, manager, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk')


class ObjectField(StrictModel):
    key: str = Field(pattern=r'^[a-z][a-z0-9_]{0,39}$')
    label: str = Field(min_length=1, max_length=80)
    type: Literal['text', 'number', 'date', 'boolean'] = 'text'
    required: bool = False


class CustomObjectSchema(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=80)
    fields: list[ObjectField] = Field(min_length=1, max_length=20)


class CustomObjectEntry(StrictModel):
    schema_id: str = Field(min_length=8, max_length=64)
    customer_id: int | None = Field(default=None, gt=0, strict=True)
    ticket_id: int | None = Field(default=None, gt=0, strict=True)
    values: dict[str, Any]


@router.get('/custom-objects/schemas')
def list_schemas(request: Request, user=Depends(identity)):
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    if not readable:
        return {'items': []}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'custom_object_schemas', WorkspaceRecord.group_id.in_(readable))
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    return {'items': [{'id': r.id, 'group_id': r.group_id, **r.data, 'created_at': timestamp(r.created_at)} for r in rows]}


@router.post('/custom-objects/schemas', status_code=201, dependencies=[Depends(mutation)])
def create_schema(payload: CustomObjectSchema, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    keys = [f.key for f in payload.fields]
    if len(keys) != len(set(keys)):
        raise HTTPException(422, 'Custom object field keys must be unique.')
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='custom_object_schemas',
        group_id=payload.group_id,
        ticket_id=None,
        author_id=user.id,
        data=payload.model_dump(exclude={'group_id'}),
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return {'id': row.id, 'group_id': row.group_id, **row.data, 'created_at': timestamp(row.created_at)}


@router.get('/custom-objects/records')
def list_records(request: Request, schema_id: str | None = Query(default=None), ticket_id: int | None = Query(default=None, gt=0), user=Depends(identity)):
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    if not readable:
        return {'items': []}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'custom_object_records', WorkspaceRecord.group_id.in_(readable))
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    items = []
    for row in rows:
        data = row.data or {}
        if schema_id and data.get('schema_id') != schema_id:
            continue
        if ticket_id and row.ticket_id != ticket_id:
            continue
        items.append({'id': row.id, 'group_id': row.group_id, 'ticket_id': row.ticket_id, **data, 'created_at': timestamp(row.created_at)})
    return {'items': items}


@router.post('/custom-objects/records', status_code=201, dependencies=[Depends(mutation)])
def create_record(payload: CustomObjectEntry, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        schema = db.get(WorkspaceRecord, payload.schema_id)
        if schema is None or schema.kind != 'custom_object_schemas':
            raise HTTPException(404, 'Custom object schema not found.')
        user.group(schema.group_id, write=True)
        fields = schema.data.get('fields', [])
        allowed_keys = {f['key'] for f in fields}
        if set(payload.values) - allowed_keys:
            raise HTTPException(422, 'Unknown custom object field.')
        for f in fields:
            val = payload.values.get(f['key'])
            if f.get('required') and (val is None or val == ''):
                raise HTTPException(422, f"{f['label']} is required.")
        if payload.ticket_id:
            if user.ticket(payload.ticket_id).get('group_id') != schema.group_id:
                raise HTTPException(422, 'Ticket belongs to a different support group.')
        row = WorkspaceRecord(
            id=secrets.token_hex(16),
            kind='custom_object_records',
            group_id=schema.group_id,
            ticket_id=payload.ticket_id,
            author_id=user.id,
            data={'schema_id': payload.schema_id, 'schema_name': schema.data.get('name'), 'customer_id': payload.customer_id, 'values': payload.values},
        )
        db.add(row)
        db.commit()
    return {'id': row.id, 'group_id': row.group_id, 'ticket_id': row.ticket_id, **row.data, 'created_at': timestamp(row.created_at)}
