"""Bounded bulk ticket updates with per-ticket native authorization."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, field_validator

from .domain import StrictModel
from .inbox import checked, result
from .native import identity, mutation
from .workspace import person
from .ticket_conflicts import (
    post_write_mismatches, record_conflict,
    same_instant, ticket_write_lock,
)

router = APIRouter(prefix='/cx/desk')


class BulkUpdate(StrictModel):
    ticket_ids: list[int] = Field(min_length=1, max_length=25)
    owner_id: int | None = Field(default=None, gt=0, strict=True)
    group_id: int | None = Field(default=None, gt=0, strict=True)
    state_id: int | None = Field(default=None, gt=0, strict=True)
    priority_id: int | None = Field(default=None, gt=0, strict=True)
    # Increment 1, optional: expected native updated_at per ticket,
    # keyed by ticket id as a JSON string. A ticket whose current
    # value differs is reported as a conflict and is not written.
    # Tickets without an entry keep the previous behaviour (no
    # precheck) and are still post-write verified below.
    expected_updated_at: dict[str, str] | None = Field(default=None)
    # Zoho rebuild, tickets core: tag add/remove works on the bridge
    # field overlay (no native write), and spam flags the ticket and
    # closes it through the same gate as the single-ticket action.
    tags_add: list[str] | None = Field(default=None, max_length=20)
    tags_remove: list[str] | None = Field(default=None, max_length=20)
    spam: bool = False

    @field_validator('ticket_ids')
    @classmethod
    def distinct_positive(cls, value):
        if any(type(item) is not int or item <= 0 for item in value) or len(value) != len(set(value)):
            raise ValueError('Choose distinct positive ticket IDs.')
        return value


@router.post('/tickets/bulk', dependencies=[Depends(mutation)])
def bulk_update(payload: BulkUpdate, request: Request, user=Depends(identity)):
    from .ticket_fields import get_ticket_fields, normalize_tags, upsert_ticket_fields
    data = payload.model_dump(exclude_none=True)
    ticket_ids = data.pop('ticket_ids')
    # Increment 1: the expected timestamps are a bridge precheck only;
    # they must never be sent to Zammad as ticket fields.
    data.pop('expected_updated_at', None)
    tags_add = data.pop('tags_add', None)
    tags_remove = data.pop('tags_remove', None)
    spam = data.pop('spam', False)
    if tags_add is not None:
        try:
            tags_add = normalize_tags(tags_add)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
    if tags_remove is not None:
        try:
            tags_remove = normalize_tags(tags_remove)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
    if not data and not tags_add and not tags_remove and not spam:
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
            with ticket_write_lock(ticket_id):
                ticket = checked(user, ticket_id, True)
                # Fresh re-read: the cached read cannot see a change
                # that landed after the queue was loaded.
                fresh = user.fresh_ticket(ticket_id)
                user.group(fresh['group_id'], True)
                # Phase 5: approval-gated transitions are refused
                # server-side per ticket; a refused ticket is reported
                # in `failed`, never written.
                approved_gate = None
                if payload.state_id is not None:
                    from .approval_gates import consume_approval, enforce_transition
                    with request.app.state.sessions() as gate_db:
                        approved_gate = enforce_transition(
                            gate_db, ticket_id=ticket_id,
                            state_id=payload.state_id, actor_id=user.id)
                expected = (payload.expected_updated_at or {}).get(str(ticket_id))
                if expected is not None and not same_instant(expected, fresh.get('updated_at')):
                    record_conflict(
                        request.app.state.sessions,
                        ticket_id=ticket_id, actor_id=user.id,
                        expected_updated_at=expected, current=fresh,
                        attempted=data, outcome='precheck_conflict')
                    failed.append({
                        'ticket_id': ticket_id,
                        'code': 'ticket_conflict',
                        'detail': 'This ticket changed while you were working. Refresh before saving your changes.',
                        'current': {k: fresh.get(k) for k in ('id', 'number', 'title', 'group_id', 'owner_id', 'state_id', 'priority_id', 'updated_at')},
                    })
                    continue
                if deps is not None:
                    target_group = str(payload.group_id or fresh.get('group_id'))
                    eligible = (deps.get(target_group) or {}).get('owner_id')
                    if not isinstance(eligible, list) or payload.owner_id not in eligible:
                        raise HTTPException(422, 'Choose an active agent with full access to the ticket department.')
                if data:
                    result(user.client.put(f'/api/v1/tickets/{ticket_id}', params={'expand': 'true'}, json=data))
                    after = user.fresh_ticket(ticket_id)
                    mismatched = post_write_mismatches(data, after)
                    if mismatched:
                        record_conflict(
                            request.app.state.sessions,
                            ticket_id=ticket_id, actor_id=user.id,
                            expected_updated_at=(payload.expected_updated_at or {}).get(str(ticket_id), ''),
                            current=after, attempted=data,
                            outcome='post_write_mismatch')
                        failed.append({
                            'ticket_id': ticket_id,
                            'code': 'ticket_conflict',
                            'detail': 'The ticket changed while your update was being saved. Check the current values before trying again.',
                            'current': {k: after.get(k) for k in ('id', 'number', 'title', 'group_id', 'owner_id', 'state_id', 'priority_id', 'updated_at')},
                        })
                        continue
                if tags_add is not None or tags_remove is not None:
                    with request.app.state.sessions.begin() as db:
                        fields = get_ticket_fields(db, ticket_id)
                        tags = list(fields.get('tags') or [])
                        for tag in tags_add or []:
                            if tag not in tags:
                                tags.append(tag)
                        for tag in tags_remove or []:
                            if tag in tags:
                                tags.remove(tag)
                        upsert_ticket_fields(
                            db, ticket_id=ticket_id,
                            group_id=fresh.get('group_id') or 1,
                            author_id=user.id, fields={'tags': tags})
                if approved_gate is not None:
                    from .approval_gates import consume_approval
                    from .db import WorkspaceRecord
                    with request.app.state.sessions.begin() as gate_db:
                        gate_row = gate_db.get(WorkspaceRecord, approved_gate.id)
                        if gate_row is not None:
                            consume_approval(gate_db, gate_row, user)
            # Spam flags + closes through mark_ticket_spam, which takes
            # the per-ticket write lock itself: it must run after this
            # block releases the lock, or the same thread deadlocks on
            # the non-reentrant lock. A spam refusal is reported per
            # ticket by the shared except below.
            if spam:
                from .ticket_actions import mark_ticket_spam
                mark_ticket_spam(user, ticket_id, user.id, request.app.state.sessions)
            updated.append(ticket_id)
        except HTTPException as error:
            detail = error.detail
            if isinstance(detail, dict) and detail.get('code') == 'ticket_conflict':
                failed.append({'ticket_id': ticket_id, 'code': 'ticket_conflict', 'detail': detail.get('message', 'Ticket conflict.'), 'current': detail.get('current', {})})
            elif isinstance(detail, dict) and detail.get('code') == 'approval_required':
                failed.append({'ticket_id': ticket_id, 'code': 'approval_required', 'detail': detail.get('message', 'This transition requires an approved approval.'), 'approval_id': detail.get('approval_id')})
            elif isinstance(detail, str):
                failed.append({'ticket_id': ticket_id, 'detail': detail})
            else:
                failed.append({'ticket_id': ticket_id, 'detail': 'The ticket could not be updated.'})
    return {'updated': updated, 'failed': failed}
