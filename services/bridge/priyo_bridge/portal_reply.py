"""Public customer follow-ups; native records remain authoritative."""
import hashlib
import json
from uuid import UUID, NAMESPACE_URL, uuid5

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from .attachments import MAX_FILES, Upload, prepare_uploads, scan
from .db import NativeAction
from .domain import StrictModel
from .native import customer_identity, mutation
from .portal import own_ticket, public_articles

router = APIRouter(prefix='/cx/portal')


class Reply(StrictModel):
    request_id: UUID
    body: str = Field(min_length=1, max_length=40000)
    attachments: list[Upload] = Field(default_factory=list, max_length=MAX_FILES)


def receipt_key(request_id):
    # Separate the customer operation from staff writes using the same client
    # UUID. NativeAction's existing 36-character primary key stays unchanged.
    return str(uuid5(NAMESPACE_URL, 'priyo-cx:customer-reply:' + str(request_id)))


def public_result(user, ticket_id, article_id):
    article = next((row for row in public_articles(user, ticket_id) if row.get('id') == article_id), None)
    if article is None or article.get('sender') != 'Customer' or article.get('created_by_id') != user.id:
        raise HTTPException(404, 'The public reply is unavailable. Refresh your request history.')
    return {'status': 'posted', 'article_id': article_id, 'delivery': 'recorded'}


@router.post('/tickets/{id}/messages', dependencies=[Depends(mutation)])
def reply(id: int, payload: Reply, request: Request, user=Depends(customer_identity)):
    own_ticket(user, id)
    if not payload.body.strip():
        raise HTTPException(422, 'Write a reply before submitting.')
    data = {'ticket_id': id, 'body': payload.body, 'content_type': 'text/plain', 'type': 'web', 'sender': 'Customer', 'internal': False}
    files = prepare_uploads(payload.attachments)
    if files:
        data['attachments'] = [file for file, _ in files]
    fingerprint = hashlib.sha256(json.dumps({'operation': 'customer-reply', 'article': data}, sort_keys=True).encode()).hexdigest()
    key = receipt_key(payload.request_id)
    with request.app.state.sessions() as db:
        action = db.get(NativeAction, key)
        if action is None:
            for _, content in files:
                scan(request, content)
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
            return public_result(user, id, action.article_id) | {'duplicate': True}
        claim = db.execute(update(NativeAction).where(NativeAction.id == key, NativeAction.status == 'pending').values(status='sending'))
        db.commit()
        if claim.rowcount != 1:
            raise HTTPException(409, 'This reply was submitted or its result is uncertain. Check its saved result; it will not be resent automatically.')
        try:
            response = user.client.post('/api/v1/ticket_articles', params={'expand': 'true'}, json=data)
        except httpx.HTTPError:
            action.status = 'unknown'
            db.commit()
            raise HTTPException(409, 'The connection ended before saving was confirmed. Check the saved result and request history; do not resend.') from None
        if response.status_code not in (200, 201):
            action.status = 'unknown' if response.status_code >= 500 else 'rejected'
            db.commit()
            raise HTTPException(409, 'The support service did not confirm this reply. Check your request history before another submission.')
        try:
            article = response.json()
            if not isinstance(article, dict) or type(article.get('id')) is not int or article['id'] <= 0 or article.get('ticket_id') != id or article.get('internal') is not False or article.get('sender') != 'Customer':
                raise ValueError('Invalid public reply confirmation')
        except (ValueError, TypeError):
            action.status = 'unknown'
            db.commit()
            raise HTTPException(409, 'The service returned an unconfirmed reply result. Check your request history; this request will not be resent automatically.') from None
        action.status = 'posted'
        action.article_id = article['id']
        db.commit()
        return {'status': 'posted', 'article_id': article['id'], 'duplicate': False, 'delivery': 'recorded'}


@router.get('/tickets/{id}/messages/{request_id}')
def receipt(id: int, request_id: UUID, request: Request, user=Depends(customer_identity)):
    own_ticket(user, id)
    with request.app.state.sessions() as db:
        action = db.get(NativeAction, receipt_key(request_id))
        if action is None or action.actor_id != user.id or action.ticket_id != id:
            raise HTTPException(404, 'No reply receipt is available for this request.')
        if action.status == 'posted':
            return public_result(user, id, action.article_id)
        return {'status': action.status, 'article_id': None, 'delivery': 'not_confirmed'}
