"""Custom ticket views and saved filters.

A custom view is a named, per-agent queue definition: filters (status
view, department, channel, tag, due band), a sort, a work mode and a
layout. A saved filter is the same filter set without the display
choices — the quick "My saved filters" list. Both are bridge records;
they never change native data.

How a view is applied: the workspace maps the stored filters onto the
existing list parameters (``view``, ``source``, ``group_id``, ``tag``)
and applies the due band page-locally, labelled "filtered on this
page". Server-side due filtering does not exist because due dates live
in the bridge overlay, not in native search. Sort ``updated`` /
``created`` is server-side (native ``sort_by``); sort ``due_date`` is
page-local for the same reason.
"""
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, model_validator
from sqlalchemy import select

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, mutation
from .ticket_fields import CHANNELS, normalize_tags
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk')

VIEWS = ('open', 'pending', 'mine', 'unassigned', 'high_priority', 'closed', 'all')
SORTS = ('updated', 'created', 'due_date')
DUE_BANDS = ('overdue', 'due_today', 'due_this_week', 'due_this_month', 'due_in_2_days')
WORK_MODES = ('status', 'handshake', 'countdown', 'priority')
LAYOUTS = ('classic', 'compact', 'table')


class ViewFilters(StrictModel):
    view: str = Field(default='open', pattern='^(open|pending|mine|unassigned|high_priority|closed|all)$')
    group_id: int | None = Field(default=None, gt=0, strict=True)
    source: str | None = Field(default=None, max_length=40)
    tag: str | None = Field(default=None, max_length=40)
    due: str | None = Field(default=None, max_length=20)

    @model_validator(mode='after')
    def _check(self):
        if self.source is not None and self.source not in CHANNELS:
            raise ValueError('Source is not a known ticket source.')
        if self.due is not None and self.due not in DUE_BANDS:
            raise ValueError('Due band is not recognised.')
        return self


class ViewPayload(StrictModel):
    name: str = Field(min_length=1, max_length=80)
    filters: ViewFilters = Field(default_factory=ViewFilters)
    sort: str = Field(default='updated', pattern='^(updated|created|due_date)$')
    sort_dir: str = Field(default='desc', pattern='^(asc|desc)$')
    work_mode: str = Field(default='status', pattern='^(status|handshake|countdown|priority)$')
    layout: str = Field(default='classic', pattern='^(classic|compact|table)$')


class FilterPayload(StrictModel):
    name: str = Field(min_length=1, max_length=80)
    filters: ViewFilters = Field(default_factory=ViewFilters)


def _view_view(row: WorkspaceRecord) -> dict:
    data = row.data or {}
    return {'id': row.id, 'name': data.get('name', ''), 'owner_id': row.author_id,
            'filters': data.get('filters', {}), 'sort': data.get('sort', 'updated'),
            'sort_dir': data.get('sort_dir', 'desc'),
            'work_mode': data.get('work_mode', 'status'),
            'layout': data.get('layout', 'classic'),
            'created_at': timestamp(row.created_at)}


def _filter_view(row: WorkspaceRecord) -> dict:
    data = row.data or {}
    return {'id': row.id, 'name': data.get('name', ''), 'owner_id': row.author_id,
            'filters': data.get('filters', {}), 'created_at': timestamp(row.created_at)}


@router.get('/views')
def list_views(request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'ticket_views')
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    items = [_view_view(r) for r in rows if r.author_id == user.id]
    return {'items': items}


@router.post('/views', status_code=201, dependencies=[Depends(mutation)])
def create_view(payload: ViewPayload, request: Request, user=Depends(identity)):
    if payload.filters.group_id:
        user.group(payload.filters.group_id)
    if payload.filters.tag:
        normalize_tags([payload.filters.tag])
    row = WorkspaceRecord(
        id=secrets.token_hex(16), kind='ticket_views', group_id=payload.filters.group_id or 0,
        ticket_id=None, author_id=user.id,
        data={'name': payload.name.strip(), 'filters': payload.filters.model_dump(),
              'sort': payload.sort, 'sort_dir': payload.sort_dir,
              'work_mode': payload.work_mode, 'layout': payload.layout},
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return _view_view(row)


@router.post('/views/{view_id}/delete', dependencies=[Depends(mutation)])
def delete_view(view_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, view_id)
        if row is None or row.kind != 'ticket_views':
            raise HTTPException(404, 'View not found.')
        if row.author_id != user.id and not user.manager:
            raise HTTPException(403, 'Only the view owner or a supervisor can delete it.')
        db.delete(row)
    return {'status': 'deleted'}


@router.get('/saved-filters')
def list_saved_filters(request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'ticket_filters')
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    return {'items': [_filter_view(r) for r in rows if r.author_id == user.id]}


@router.post('/saved-filters', status_code=201, dependencies=[Depends(mutation)])
def create_saved_filter(payload: FilterPayload, request: Request, user=Depends(identity)):
    if payload.filters.group_id:
        user.group(payload.filters.group_id)
    if payload.filters.tag:
        normalize_tags([payload.filters.tag])
    row = WorkspaceRecord(
        id=secrets.token_hex(16), kind='ticket_filters', group_id=payload.filters.group_id or 0,
        ticket_id=None, author_id=user.id,
        data={'name': payload.name.strip(), 'filters': payload.filters.model_dump()},
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return _filter_view(row)


@router.post('/saved-filters/{filter_id}/delete', dependencies=[Depends(mutation)])
def delete_saved_filter(filter_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, filter_id)
        if row is None or row.kind != 'ticket_filters':
            raise HTTPException(404, 'Saved filter not found.')
        if row.author_id != user.id and not user.manager:
            raise HTTPException(403, 'Only the filter owner or a supervisor can delete it.')
        db.delete(row)
    return {'status': 'deleted'}
