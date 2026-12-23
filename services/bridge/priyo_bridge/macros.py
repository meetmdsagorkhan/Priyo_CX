"""Department-scoped ticket macros: one click for a set of ticket changes.

A macro can (round 2.6 added the last five):
- set the status (with a snooze time for the two pending states) and the priority,
- add a private note,
- assign the ticket (to whoever applies it, to a named agent, or to nobody) or give it to a team,
- add and remove labels,
- send the customer a reply over the ticket's own channel (email, web, messenger),
- set custom attributes.

Order when applied: the reply first, through the normal guarded send path, so a reply that is refused
(no channel, safety check) leaves the ticket untouched. Then one native write for status, priority, owner
and the note together; then the team, labels and attributes. The whole macro is one reservation: a request
id is applied once, and a result that is uncertain is never replayed. When a later step fails after the
reply went out, the answer says so plainly.
"""
import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID, uuid5

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .db import NativeAction, WorkspaceRecord, utcnow
from .domain import StrictModel
from .inbox import checked, result
from .native import identity, manager, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk')

PENDING_STATES = (3, 7)
REPLY_PLACEHOLDERS = ('customer_name', 'agent_name', 'number', 'title')


class MacroPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    title: str = Field(min_length=2, max_length=120)
    state_id: int | None = Field(default=None, gt=0, strict=True)
    snooze_hours: int | None = Field(default=None, ge=1, le=720, strict=True)
    priority_id: int | None = Field(default=None, gt=0, strict=True)
    note_body: str = Field(default='', max_length=4000)
    owner: Literal['keep', 'me', 'agent', 'unassign'] = 'keep'
    owner_id: int | None = Field(default=None, gt=1, strict=True)
    team_id: str | None = Field(default=None, min_length=1, max_length=32)
    add_labels: list[str] = Field(default_factory=list, max_length=10)
    remove_labels: list[str] = Field(default_factory=list, max_length=10)
    reply_body: str = Field(default='', max_length=10000)
    attributes: dict = Field(default_factory=dict, max_length=30)


def _dump_macro(row: WorkspaceRecord):
    d = row.data or {}
    return {
        'id': row.id, 'group_id': row.group_id, 'title': d.get('title', ''),
        'state_id': d.get('state_id'), 'snooze_hours': d.get('snooze_hours'), 'priority_id': d.get('priority_id'),
        'note_body': d.get('note_body', ''), 'owner': d.get('owner', 'keep'), 'owner_id': d.get('owner_id'),
        'team_id': d.get('team_id'), 'add_labels': d.get('add_labels', []), 'remove_labels': d.get('remove_labels', []),
        'reply_body': d.get('reply_body', ''), 'attributes': d.get('attributes', {}),
        'version': row.version, 'created_at': timestamp(row.created_at),
    }


def _clean(payload: MacroPayload, request: Request, user) -> dict:
    """The stored form of a macro, or 422 with the reason."""
    from .ticket_fields import normalize_tags
    data = {'title': payload.title.strip(), 'state_id': payload.state_id, 'priority_id': payload.priority_id,
            'note_body': payload.note_body.strip(), 'owner': payload.owner, 'reply_body': payload.reply_body.strip()}
    if payload.state_id in PENDING_STATES:
        if payload.snooze_hours is None:
            raise HTTPException(422, 'A snoozing status needs the number of hours until the ticket comes back.')
        data['snooze_hours'] = payload.snooze_hours
    elif payload.snooze_hours is not None:
        raise HTTPException(422, 'Snooze hours only go with a snoozing status.')
    if payload.owner == 'agent':
        if payload.owner_id is None:
            raise HTTPException(422, 'Choose the agent the macro assigns to.')
        data['owner_id'] = payload.owner_id
    elif payload.owner_id is not None:
        raise HTTPException(422, 'An agent is only chosen when the macro assigns to a named agent.')
    if payload.team_id:
        if payload.owner != 'keep':
            raise HTTPException(422, 'A macro either assigns an agent or gives the ticket to a team, not both.')
        from .inbox_assignment import _live_team
        with request.app.state.sessions() as db:
            team = _live_team(db, payload.team_id)
        if team is None or team.group_id != payload.group_id:
            raise HTTPException(422, 'Choose a team of this department.')
        data['team_id'] = payload.team_id
    try:
        data['add_labels'] = normalize_tags(payload.add_labels)
        data['remove_labels'] = normalize_tags(payload.remove_labels)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    if set(data['add_labels']) & set(data['remove_labels']):
        raise HTTPException(422, 'A label cannot be both added and removed.')
    if payload.attributes:
        from .ticket_attributes import clean_value, definitions
        with request.app.state.sessions() as db:
            by_id = {d['id']: d for d in definitions(db, payload.group_id)}
        cleaned = {}
        for field_id, value in payload.attributes.items():
            if field_id not in by_id:
                raise HTTPException(422, 'One of the attributes does not exist in this department.')
            try:
                cleaned[field_id] = clean_value(by_id[field_id], value)
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
        data['attributes'] = cleaned
    if not any([data['state_id'], data['priority_id'], data['note_body'], data['owner'] != 'keep', data.get('team_id'),
                data['add_labels'], data['remove_labels'], data['reply_body'], data.get('attributes')]):
        raise HTTPException(422, 'Configure at least one ticket change, note or reply for the macro.')
    return data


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
    return {'items': [_dump_macro(row) for row in rows], 'placeholders': list(REPLY_PLACEHOLDERS)}


@router.post('/macros', status_code=201, dependencies=[Depends(mutation)])
def create_macro(payload: MacroPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    data = _clean(payload, request, user)
    row = WorkspaceRecord(id=secrets.token_hex(16), kind='macros', group_id=payload.group_id, ticket_id=None,
                          author_id=user.id, data=data)
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return _dump_macro(row)


@router.put('/macros/{macro_id}', dependencies=[Depends(mutation)])
def update_macro(macro_id: str, payload: MacroPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    data = _clean(payload, request, user)
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, macro_id)
        if row is None or row.kind != 'macros':
            raise HTTPException(404, 'Macro not found.')
        user.group(row.group_id, write=True)
        if row.group_id != payload.group_id:
            raise HTTPException(422, 'A macro stays in its department.')
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        db.flush()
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


def render_reply(text: str, values: dict) -> str:
    """Fill {customer_name} {agent_name} {number} {title}; other braces are left as typed."""
    for key in REPLY_PLACEHOLDERS:
        text = text.replace('{' + key + '}', str(values.get(key) or ''))
    return text


def _reply_mode(context: dict) -> str:
    if context.get('can_reply_channel'):
        return 'channel'
    if context.get('can_reply_email'):
        return 'email'
    if context.get('can_reply_web'):
        return 'web'
    channel = context.get('channel')
    if channel == 'email' and not context.get('email_from'):
        why = "the department has no sending mailbox for email replies"
    elif channel == 'email':
        why = 'the customer has no email address'
    elif (context.get('channel_reply') or {}).get('problem'):
        why = context['channel_reply']['problem'].rstrip('.')
    else:
        why = 'this conversation has no channel to reply on (email, web or a connected messenger)'
    raise HTTPException(422, f'Macro not applied: {why}. Nothing was changed.')


def _check_owner(user, owner_id: int, group_id: int):
    from .workspace import person
    person(user, owner_id)
    meta = result(user.client.get('/api/v1/ticket_overview'))
    try:
        eligible = meta['form_meta']['dependencies']['group_id'][str(group_id)]['owner_id']
        if not isinstance(eligible, list):
            raise ValueError('owner metadata')
    except (KeyError, TypeError, ValueError):
        raise HTTPException(503, 'Macro not applied: could not verify who can be assigned. Nothing was changed.') from None
    if owner_id not in eligible:
        raise HTTPException(422, 'Macro not applied: its agent cannot own tickets in this department any more. Nothing was changed.')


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
        data = dict(macro.data or {})
        version = macro.version

    updates = {}
    if data.get('state_id') is not None:
        updates['state_id'] = data['state_id']
    if data.get('priority_id') is not None:
        updates['priority_id'] = data['priority_id']
    owner = data.get('owner', 'keep')
    if owner == 'me':
        updates['owner_id'] = user.id
    elif owner == 'agent' and data.get('owner_id'):
        updates['owner_id'] = data['owner_id']
    elif owner == 'unassign':
        updates['owner_id'] = 1
    note_body = (data.get('note_body') or '').strip()
    if note_body:
        # Article creation inside the ticket update: one native write for the changes and the private note.
        updates['article'] = {'body': note_body, 'content_type': 'text/plain', 'type': 'note', 'sender': 'Agent', 'internal': True}
    reply_body = (data.get('reply_body') or '').strip()
    fingerprint = hashlib.sha256(json.dumps({
        'operation': 'apply_macro', 'macro_id': macro_id, 'ticket_id': id, 'updates': updates,
        'macro': data, 'version': version,
    }, sort_keys=True, default=str).encode()).hexdigest()

    # Checks that need no write come first, so a macro that cannot run changes nothing.
    approved_gate = None
    if data.get('state_id') is not None:
        from .approval_gates import enforce_transition
        with request.app.state.sessions() as gate_db:
            approved_gate = enforce_transition(gate_db, ticket_id=id, state_id=data['state_id'], actor_id=user.id)
    if updates.get('owner_id', 1) > 1:
        _check_owner(user, updates['owner_id'], ticket.get('group_id'))
    if data.get('state_id') in PENDING_STATES:
        when = datetime.now(timezone.utc) + timedelta(hours=int(data.get('snooze_hours') or 24))
        updates['pending_time'] = when.replace(microsecond=0).isoformat().replace('+00:00', 'Z')
    context = None
    if reply_body:
        from .inbox import detail
        context = detail(id, request, user)
        mode = _reply_mode(context)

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
        if action.status == 'posted':
            return {'ticket_id': id, 'applied': data.get('title', ''), 'duplicate': True}
        claim = db.execute(update(NativeAction).where(NativeAction.id == key, NativeAction.status == 'pending').values(status='sending'))
        db.commit()
        if claim.rowcount != 1:
            raise HTTPException(409, 'Macro result is uncertain or already submitted. Check its saved result; it will not be replayed.')

        def stop(status: str, message: str):
            # 'rejected': certainly not done, may be tried again (422); 'unknown': never replayed (409).
            action.status = status
            db.commit()
            raise HTTPException(422 if status == 'rejected' else 409, message)

        outcome = {'ticket_id': id, 'applied': data.get('title', ''), 'updated_ticket': any(k not in ('article', 'pending_time') for k in updates),
                   'added_note': bool(note_body), 'duplicate': False}
        # 1. The reply, through the normal guarded send (its own reservation, derived from this request id).
        if reply_body:
            from .inbox import Message, message
            values = {'customer_name': (context.get('customer') or {}).get('name'), 'agent_name': user.name,
                      'number': ticket.get('number'), 'title': ticket.get('title')}
            reply_key = uuid5(payload.request_id, 'macro-reply')
            try:
                sent = message(id, Message(request_id=reply_key, mode=mode, body=render_reply(reply_body, values)), request, user)
            except HTTPException as error:
                with request.app.state.sessions() as rdb:
                    reserved = rdb.get(NativeAction, str(reply_key))
                    dispatched = reserved is not None and reserved.status not in ('pending', 'rejected')
                if dispatched:
                    stop('unknown', f'Macro stopped: the reply was not confirmed ({error.detail}). Check the conversation; '
                                    'nothing else was changed and nothing will be resent automatically.')
                stop('rejected', f'Macro not applied: {error.detail} Nothing was changed.')
            outcome['replied'] = {'mode': mode, 'delivery': sent.get('delivery')}
        done = 'The reply was sent. ' if reply_body else ''
        # 2. Status, priority, owner and note: one native write.
        if updates:
            try:
                response = user.client.put(f'/api/v1/tickets/{id}', params={'expand': 'true'}, json=updates)
                if response.status_code != 200:
                    stop('rejected' if response.status_code in (401, 403, 422) and not reply_body else 'unknown',
                         done + 'Macro application was not confirmed. Check the saved result before another action.')
                native = response.json()
                if not isinstance(native, dict) or type(native.get('id')) is not int or native['id'] != id:
                    raise ValueError('Invalid native confirmation')
            except (httpx.HTTPError, ValueError, TypeError):
                stop('unknown', done + 'Macro application was not confirmed. Check its saved result; it will not be replayed.')
        if approved_gate is not None:
            from .approval_gates import consume_approval
            with request.app.state.sessions.begin() as gate_db:
                gate_row = gate_db.get(WorkspaceRecord, approved_gate.id)
                if gate_row is not None:
                    consume_approval(gate_db, gate_row, user)
        # 3. Team, labels and attributes (stored by Priyo itself).
        try:
            if data.get('team_id'):
                from .inbox_assignment import TicketTeamIn, give_to_team
                given = give_to_team(id, TicketTeamIn(team_id=data['team_id']), request, user)
                outcome['team'] = (given.get('team') or {}).get('name')
            if data.get('add_labels') or data.get('remove_labels'):
                from .ticket_fields import get_ticket_fields, upsert_ticket_fields
                with request.app.state.sessions.begin() as ldb:
                    current = get_ticket_fields(ldb, id).get('tags') or []
                    tags = [t for t in current if t not in data.get('remove_labels', [])]
                    tags += [t for t in data.get('add_labels', []) if t not in tags]
                    if tags != current:
                        upsert_ticket_fields(ldb, ticket_id=id, group_id=ticket.get('group_id') or 1, author_id=user.id, fields={'tags': tags[:20]})
                    outcome['labels'] = tags[:20]
            if data.get('attributes'):
                from .ticket_attributes import set_values
                with request.app.state.sessions.begin() as adb:
                    changed = set_values(adb, id, ticket.get('group_id'), user, data['attributes'], check_permission=False)
                outcome['attributes'] = len(changed)
        except HTTPException as error:
            stop('unknown', done + ('The ticket changes were saved. ' if updates else '') +
                 f'The macro stopped before finishing: {error.detail} Check the ticket; nothing will be replayed.')
        action.status = 'posted'
        db.commit()
    return outcome
