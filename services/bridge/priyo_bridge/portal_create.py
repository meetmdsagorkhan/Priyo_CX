"""Customer request creation over the native customer account."""
import hashlib
import json
from uuid import UUID, NAMESPACE_URL, uuid5

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .attachments import MAX_FILES, Upload, prepare_uploads, scan, scanner_configured
from .db import NativeAction, WorkspaceRecord
from .domain import StrictModel, validate_submission
from .inbox import result
from .native import customer_identity, mutation
from .portal import own_ticket, summary

router = APIRouter(prefix='/cx/portal')


class RequestForm(StrictModel):
    id: str = Field(pattern=r'^[a-f0-9]{32}$')
    version: int = Field(gt=0, strict=True)
    values: dict[str, str | int | float | bool | None] = Field(max_length=40)


class NewRequest(StrictModel):
    request_id: UUID
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=40000)
    group_id: int = Field(gt=0, strict=True)
    form: RequestForm | None = None
    attachments: list[Upload] = Field(default_factory=list, max_length=MAX_FILES)


def request_groups(user):
    session = result(user.client.get('/api/v1/signshow'))
    account = session.get('session') if isinstance(session, dict) else None
    config = session.get('config') if isinstance(session, dict) else None
    unavailable = 'Could not verify the support request options.'
    if not isinstance(account, dict) or type(account.get('id')) is not int or account['id'] != user.id or not isinstance(config, dict):
        raise HTTPException(503, unavailable)
    enabled = config.get('customer_ticket_create')
    if type(enabled) is not bool:
        raise HTTPException(503, unavailable)
    if not enabled:
        return []
    allowed = config.get('customer_ticket_create_group_ids')
    if allowed is not None and (not isinstance(allowed, list) or any(type(id) is not int or id <= 0 for id in allowed)):
        raise HTTPException(503, unavailable)

    groups = []
    for page in range(1, 101):
        rows = result(user.client.get('/api/v1/groups', params={'page': page, 'per_page': 100}))
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise HTTPException(503, unavailable)
        groups.extend(
            {'id': row['id'], 'name': row['name']}
            for row in rows
            if row.get('active') is True and type(row.get('id')) is int and row['id'] > 0
            and isinstance(row.get('name'), str) and row['name'].strip()
            and (not allowed or row['id'] in allowed)
        )
        if len(rows) < 100:
            return groups
    raise HTTPException(503, unavailable)


def portal_forms(db, group_ids):
    return select(WorkspaceRecord).where(
        WorkspaceRecord.kind == 'forms',
        WorkspaceRecord.ticket_id.is_(None),
        WorkspaceRecord.group_id.in_(group_ids),
        WorkspaceRecord.data['status'].as_string() == 'published',
        WorkspaceRecord.data['audience'].as_string() == 'customer',
    )


@router.get('/request-options')
def options(request: Request, user=Depends(customer_identity)):
    groups = request_groups(user)
    with request.app.state.sessions() as db:
        forms = [
            {'id': row.id, 'version': row.version, 'group_id': row.group_id,
             'title': row.data['title'], 'description': row.data['description'], 'fields': row.data['fields']}
            for row in db.scalars(portal_forms(db, [group['id'] for group in groups]).order_by(WorkspaceRecord.id))
        ]
    return {'groups': groups, 'attachment_uploads': scanner_configured(request), 'forms': forms}


def request_body(db, payload, body):
    form = payload.form
    if form is None:
        return body
    record = db.scalar(portal_forms(db, [payload.group_id]).where(WorkspaceRecord.id == form.id))
    if record is None or record.version != form.version:
        raise HTTPException(422, 'This request form has changed or is no longer available. Refresh the form and review your answers.')
    answers = validate_submission(record.data, form.values)
    lines = [body, '', record.data['title']]
    for field in record.data['fields']:
        key = field['key']
        if key in answers:
            value = answers[key]
            if isinstance(value, bool):
                value = 'Yes' if value else 'No'
            lines.append(f"{field['label']}: {value}")
    article_body = '\n'.join(lines)
    if len(article_body) > 40000:
        raise HTTPException(422, 'Shorten the request and form answers to fit within 40,000 characters.')
    return article_body


def receipt_key(request_id):
    return str(uuid5(NAMESPACE_URL, 'priyo-cx:customer-create:' + str(request_id)))


@router.post('/tickets', dependencies=[Depends(mutation)])
def create(payload: NewRequest, request: Request, user=Depends(customer_identity)):
    title, body = payload.title.strip(), payload.body.strip()
    if not title or not body:
        raise HTTPException(422, 'Enter a subject and describe what you need help with.')
    files = prepare_uploads(payload.attachments)
    article = {'subject': title, 'body': body, 'content_type': 'text/plain',
               'type': 'web', 'sender': 'Customer', 'internal': False}
    if files:
        article['attachments'] = [file for file, _ in files]
    data = {'title': title, 'group_id': payload.group_id, 'customer_id': user.id, 'article': article}
    submission = {'ticket': data, 'form': payload.form.model_dump()} if payload.form else data
    fingerprint = hashlib.sha256(json.dumps(submission, sort_keys=True).encode()).hexdigest()
    key = receipt_key(payload.request_id)

    with request.app.state.sessions() as db:
        action = db.get(NativeAction, key)
        own_pending = action is not None and action.status == 'pending' and action.actor_id == user.id and action.fingerprint == fingerprint
        if action is None or own_pending:
            if action is None:
                for _, content in files:
                    scan(request, content)
            if not any(group['id'] == payload.group_id for group in request_groups(user)):
                raise HTTPException(422, 'Choose a support department currently accepting requests.')
            article['body'] = request_body(db, payload, body)
            if action is None:
                action = NativeAction(id=key, actor_id=user.id, ticket_id=0, fingerprint=fingerprint, status='pending')
                try:
                    db.add(action)
                    db.commit()
                except IntegrityError:
                    db.rollback()
                    action = db.get(NativeAction, key)

        if action.actor_id != user.id or action.fingerprint != fingerprint:
            raise HTTPException(409, 'This request identifier was already used for another action.')
        if action.status == 'posted':
            return {'status': 'posted', 'ticket': summary(own_ticket(user, action.ticket_id)), 'duplicate': True}
        uncertain = 'This request was submitted or its result is uncertain. Check its saved result.'
        if action.status != 'pending':
            raise HTTPException(409, uncertain)
        claim = db.execute(update(NativeAction).where(NativeAction.id == key, NativeAction.status == 'pending').values(status='sending'))
        db.commit()
        if claim.rowcount != 1:
            raise HTTPException(409, uncertain)

        try:
            response = user.client.post('/api/v1/tickets', params={'expand': 'true'}, json=data)
            if response.status_code not in (200, 201):
                action.status = 'rejected' if response.status_code in (401, 403, 422) else 'unknown'
                db.commit()
                raise HTTPException(409, 'The support service did not confirm your request. Check its saved result.')
            ticket = response.json()
            if (not isinstance(ticket, dict) or type(ticket.get('id')) is not int or ticket['id'] <= 0
                    or type(ticket.get('customer_id')) is not int or ticket['customer_id'] != user.id):
                raise ValueError('Invalid ticket confirmation')
        except (httpx.HTTPError, ValueError, TypeError):
            action.status = 'unknown'
            db.commit()
            raise HTTPException(409, 'Saving was not confirmed. Check the saved result and your request list before trying again.') from None

        action.status = 'posted'
        action.ticket_id = ticket['id']
        db.commit()
        return {'status': 'posted', 'ticket': summary(ticket), 'duplicate': False}


@router.get('/ticket-requests/{request_id}')
def receipt(request_id: UUID, request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions() as db:
        action = db.get(NativeAction, receipt_key(request_id))
        if action is None or action.actor_id != user.id:
            raise HTTPException(404, 'No saved result is available for this submission.')
        ticket = own_ticket(user, action.ticket_id) if action.status == 'posted' else None
        return {'status': action.status, 'ticket': summary(ticket) if ticket else None}
