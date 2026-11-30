"""Bounded bulk ticket updates with per-ticket native authorization."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, field_validator

from .domain import StrictModel
from .inbox import checked, result
from .native import identity, mutation
from .workspace import person

router = APIRouter(prefix='/cx/desk')


class BulkUpdate(StrictModel):
    ticket_ids: list[int] = Field(min_length=1, max_length=25)
    owner_id: int | None = Field(default=None, gt=0, strict=True)
    group_id: int | None = Field(default=None, gt=0, strict=True)
    state_id: int | None = Field(default=None, gt=0, strict=True)
    priority_id: int | None = Field(default=None, gt=0, strict=True)

    @field_validator('ticket_ids')
    @classmethod
    def distinct_positive(cls, value):
        if any(type(item) is not int or item <= 0 for item in value) or len(value) != len(set(value)):
            raise ValueError('Choose distinct positive ticket IDs.')
        return value


@router.post('/tickets/bulk', dependencies=[Depends(mutation)])
def bulk_update(payload: BulkUpdate, user=Depends(identity)):
    data = payload.model_dump(exclude_none=True)
    ticket_ids = data.pop('ticket_ids')
    if not data:
        raise HTTPException(422, 'Choose at least one field to update.')
    if payload.group_id:
        user.group(payload.group_id, True)

    deps = None
    if payload.owner_id and payload.owner_id != 1:
        person(user, payload.owner_id)
        meta = result(user.client.get('/api/v1/ticket_overview'))
        try:
            deps = meta['form_meta']['dependencies']['group_id']
            if not isinstance(deps, dict):
                raise ValueError('Invalid dependencies')
        except (KeyError, TypeError, ValueError):
            raise HTTPException(503, 'Could not verify department assignees. Refresh before assigning.') from None

    updated = []
    failed = []
    for ticket_id in ticket_ids:
        try:
            ticket = checked(user, ticket_id, True)
            if deps is not None:
                target_group = str(payload.group_id or ticket.get('group_id'))
                eligible = (deps.get(target_group) or {}).get('owner_id')
                if not isinstance(eligible, list) or payload.owner_id not in eligible:
                    raise HTTPException(422, 'Choose an active agent with full access to the ticket department.')
            result(user.client.put(f'/api/v1/tickets/{ticket_id}', params={'expand': 'true'}, json=data))
            updated.append(ticket_id)
        except HTTPException as error:
            failed.append({'ticket_id': ticket_id, 'detail': error.detail})
    return {'updated': updated, 'failed': failed}
