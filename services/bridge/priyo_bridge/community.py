"""Authenticated Customer & Staff Q&A Community Forum."""
import hashlib
import json
import secrets
from uuid import NAMESPACE_URL, UUID, uuid5

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .db import NativeAction, WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .inbox import checked
from .native import customer_identity, identity, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx')


class TopicPayload(StrictModel):
    title: str = Field(min_length=4, max_length=200)
    body: str = Field(min_length=10, max_length=8000)
    category: str = Field(default='General', min_length=2, max_length=60)


class ReplyPayload(StrictModel):
    body: str = Field(min_length=2, max_length=8000)


def _list_topics(db, q: str, *, include_escalation: bool = False):
    topics = list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'community_topics')
        .order_by(WorkspaceRecord.created_at.desc())
        .limit(50)
    ))
    replies = list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'community_replies')
        .order_by(WorkspaceRecord.created_at.asc())
    ))
    by_topic: dict[str, list] = {}
    for reply in replies:
        tid = (reply.data or {}).get('topic_id')
        if isinstance(tid, str):
            by_topic.setdefault(tid, []).append({
                'id': reply.id,
                'body': reply.data.get('body', ''),
                'author_name': reply.data.get('author_name', 'Member'),
                'staff': bool(reply.data.get('staff')),
                'created_at': timestamp(reply.created_at),
            })
    needle = q.strip().casefold()
    items = []
    for topic in topics:
        data = topic.data or {}
        if needle and needle not in (data.get('title', '') + ' ' + data.get('body', '')).casefold():
            continue
        topic_replies = by_topic.get(topic.id, [])
        item = {
            'id': topic.id,
            'title': data.get('title', ''),
            'body': data.get('body', ''),
            'category': data.get('category', 'General'),
            'author_id': topic.author_id,
            'author_name': data.get('author_name', 'Customer'),
            'votes': len(data.get('voter_ids', [])),
            'accepted_reply_id': data.get('accepted_reply_id'),
            'replies': topic_replies,
            'created_at': timestamp(topic.created_at),
        }
        if include_escalation:
            item['escalated_ticket_id'] = data.get('escalated_ticket_id')
        items.append(item)
    return {'items': items}


@router.get('/portal/community')
def portal_topics(request: Request, q: str = Query(default='', max_length=120), user=Depends(customer_identity)):
    with request.app.state.sessions() as db:
        return _list_topics(db, q)


@router.get('/desk/community')
def desk_topics(request: Request, q: str = Query(default='', max_length=120), user=Depends(identity)):
    with request.app.state.sessions() as db:
        return _list_topics(db, q, include_escalation=True)


@router.post('/portal/community', status_code=201, dependencies=[Depends(mutation)])
def create_portal_topic(payload: TopicPayload, request: Request, user=Depends(customer_identity)):
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='community_topics',
        group_id=1,
        ticket_id=None,
        author_id=user.id,
        data={
            'title': payload.title,
            'body': payload.body,
            'category': payload.category,
            'author_name': user.name,
            'voter_ids': [],
            'accepted_reply_id': None,
        },
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return {'id': row.id, 'title': payload.title, 'category': payload.category, 'created_at': timestamp(row.created_at)}


def _add_reply(db, topic_id: str, actor_id: int, actor_name: str, staff: bool, body: str):
    topic = db.get(WorkspaceRecord, topic_id)
    if topic is None or topic.kind != 'community_topics':
        raise HTTPException(404, 'Community topic not found.')
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='community_replies',
        group_id=1,
        ticket_id=None,
        author_id=actor_id,
        data={'topic_id': topic_id, 'body': body, 'author_name': actor_name, 'staff': staff},
    )
    db.add(row)
    return {'id': row.id, 'body': body, 'author_name': actor_name, 'staff': staff, 'created_at': timestamp(utcnow())}


@router.post('/portal/community/{topic_id}/replies', status_code=201, dependencies=[Depends(mutation)])
def portal_reply(topic_id: str, payload: ReplyPayload, request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions.begin() as db:
        return _add_reply(db, topic_id, user.id, user.name, False, payload.body)


@router.post('/desk/community/{topic_id}/replies', status_code=201, dependencies=[Depends(mutation)])
def desk_reply(topic_id: str, payload: ReplyPayload, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        return _add_reply(db, topic_id, user.id, user.name, True, payload.body)


@router.post('/portal/community/{topic_id}/vote', dependencies=[Depends(mutation)])
def vote_topic(topic_id: str, request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions.begin() as db:
        topic = db.get(WorkspaceRecord, topic_id)
        if topic is None or topic.kind != 'community_topics':
            raise HTTPException(404, 'Community topic not found.')
        data = dict(topic.data or {})
        voters = list(data.get('voter_ids', []))
        if user.id in voters:
            voters.remove(user.id)
        else:
            voters.append(user.id)
        data['voter_ids'] = voters
        topic.data = data
        topic.updated_at = utcnow()
    return {'votes': len(voters), 'voted': user.id in voters}


@router.post('/portal/community/{topic_id}/accept/{reply_id}', dependencies=[Depends(mutation)])
def portal_accept(topic_id: str, reply_id: str, request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions.begin() as db:
        topic = db.get(WorkspaceRecord, topic_id)
        if topic is None or topic.kind != 'community_topics':
            raise HTTPException(404, 'Community topic not found.')
        if topic.author_id != user.id:
            raise HTTPException(403, 'Only the topic author can accept a solution.')
        reply = db.get(WorkspaceRecord, reply_id)
        if reply is None or reply.kind != 'community_replies' or (reply.data or {}).get('topic_id') != topic_id:
            raise HTTPException(404, 'Reply not found for this topic.')
        data = dict(topic.data or {})
        data['accepted_reply_id'] = reply_id
        topic.data = data
        topic.updated_at = utcnow()
    return {'accepted_reply_id': reply_id}


class EscalateTopicPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    request_id: UUID | None = None


def _escalation_receipt_key(topic_id: str) -> str:
    return str(uuid5(NAMESPACE_URL, f'priyo-cx:community-escalate:{topic_id}'))


def _escalation_marker(topic_id: str) -> str:
    return f'[priyo-community-topic:{topic_id}]'


def _persist_escalation_in_tx(db, topic: WorkspaceRecord, ticket_id: int, actor_id: int, *, recovered: bool = False):
    data = dict(topic.data or {})
    if data.get('escalated_ticket_id') == ticket_id:
        return
    data['escalated_ticket_id'] = ticket_id
    topic.data = data
    topic.version = (topic.version or 1) + 1
    topic.updated_at = utcnow()
    detail = {'ticket_id': ticket_id}
    if recovered:
        detail['recovered'] = True
    db.add(WorkspaceAudit(
        id=secrets.token_hex(16),
        record_id=topic.id,
        actor_id=actor_id,
        action='community.escalated',
        detail=detail,
    ))


def _mark_action_status(sessions, key: str, status: str):
    try:
        with sessions.begin() as db:
            db.execute(
                update(NativeAction)
                .where(NativeAction.id == key, NativeAction.status == 'sending')
                .values(status=status)
            )
    except Exception:
        pass


def _recover_escalated_ticket(user, topic_id: str, expected_title: str, customer_id: int, marker: str) -> int | None:
    try:
        res = user.client.get(
            '/api/v1/tickets/search',
            params={
                'query': topic_id,
                'condition[ticket.customer_id][operator]': 'is',
                'condition[ticket.customer_id][value][]': str(customer_id),
                'expand': 'true',
                'per_page': 20,
                'page': 1,
            },
        )
    except httpx.HTTPError:
        return None
    if res.status_code in (401, 403):
        raise HTTPException(res.status_code, 'The support record is unavailable or your access has changed.')
    if res.status_code != 200:
        return None
    try:
        rows = res.json()
    except (ValueError, TypeError):
        return None
    if not isinstance(rows, list):
        return None
    for row in rows:
        if not isinstance(row, dict):
            continue
        tid = row.get('id')
        if type(tid) is not int or tid <= 0:
            continue
        if row.get('customer_id') != customer_id or row.get('title') != expected_title:
            continue
        if not set(user.groups.get(row.get('group_id'), [])).intersection({'read', 'change', 'full'}):
            continue
        try:
            art_res = user.client.get(f'/api/v1/ticket_articles/by_ticket/{tid}', params={'expand': 'true'})
            if art_res.status_code != 200:
                continue
            articles = art_res.json()
        except (httpx.HTTPError, ValueError, TypeError):
            continue
        if isinstance(articles, list) and any(
            isinstance(a, dict) and marker in (a.get('body') or '')
            for a in articles
        ):
            return tid
    return None


@router.post('/desk/community/{topic_id}/escalate', status_code=201, dependencies=[Depends(mutation)])
def escalate_to_ticket(topic_id: str, payload: EscalateTopicPayload, request: Request, user=Depends(identity)):
    if len(topic_id) > 32:
        raise HTTPException(404, 'Community topic not found.')
    user.group(payload.group_id, write=True)

    key = _escalation_receipt_key(topic_id)
    marker = _escalation_marker(topic_id)
    fingerprint = hashlib.sha256(
        json.dumps({'operation': 'community_escalate', 'topic_id': topic_id}, sort_keys=True).encode()
    ).hexdigest()

    existing_ticket_id: int | None = None
    needs_recovery = False
    ticket_title = ''
    customer_id = 0
    ticket_payload: dict | None = None

    with request.app.state.sessions() as db:
        topic = db.scalar(
            select(WorkspaceRecord).where(WorkspaceRecord.id == topic_id).with_for_update()
        )
        if topic is None or topic.kind != 'community_topics':
            raise HTTPException(404, 'Community topic not found.')
        data = dict(topic.data or {})
        if data.get('escalated_ticket_id'):
            existing_ticket_id = int(data['escalated_ticket_id'])
        else:
            if type(topic.author_id) is not int or topic.author_id <= 0:
                raise HTTPException(422, 'Topic author must be a valid customer account.')
            customer_id = topic.author_id
            title = data.get('title') or 'Community question'
            body = data.get('body') or ''
            ticket_title = f'[Community] {title}'[:200]
            ticket_payload = {
                'title': ticket_title,
                'group_id': payload.group_id,
                'customer_id': customer_id,
                'priority_id': 2,
                'state': 'new',
                'article': {
                    'subject': ticket_title,
                    'body': f'Escalated from community topic {topic_id}.\n{marker}\n\n{body}',
                    'content_type': 'text/plain',
                    'type': 'note',
                    'sender': 'Agent',
                    'internal': True,
                },
            }

            action = db.get(NativeAction, key)
            if action is None:
                action = NativeAction(
                    id=key,
                    actor_id=user.id,
                    ticket_id=0,
                    fingerprint=fingerprint,
                    status='pending',
                )
                try:
                    db.add(action)
                    db.commit()
                except IntegrityError:
                    db.rollback()
                    db.expire_all()
                    topic = db.scalar(
                        select(WorkspaceRecord).where(WorkspaceRecord.id == topic_id).with_for_update()
                    )
                    if topic is None or topic.kind != 'community_topics':
                        raise HTTPException(404, 'Community topic not found.')
                    if (topic.data or {}).get('escalated_ticket_id'):
                        existing_ticket_id = int(topic.data['escalated_ticket_id'])
                    action = db.get(NativeAction, key)

            if existing_ticket_id is None:
                if action is not None and action.status == 'posted' and action.ticket_id > 0:
                    _persist_escalation_in_tx(db, topic, action.ticket_id, user.id, recovered=True)
                    db.commit()
                    existing_ticket_id = action.ticket_id
                elif action is not None and action.status in ('sending', 'unknown'):
                    db.rollback()
                    needs_recovery = True
                else:
                    claim = db.execute(
                        update(NativeAction)
                        .where(NativeAction.id == key, NativeAction.status.in_(('pending', 'rejected')))
                        .values(status='sending', actor_id=user.id, fingerprint=fingerprint)
                    )
                    db.commit()
                    if claim.rowcount != 1:
                        db.expire_all()
                        topic = db.get(WorkspaceRecord, topic_id)
                        action = db.get(NativeAction, key)
                        if topic and (topic.data or {}).get('escalated_ticket_id'):
                            existing_ticket_id = int(topic.data['escalated_ticket_id'])
                        elif action and action.status == 'posted' and action.ticket_id > 0:
                            if topic:
                                _persist_escalation_in_tx(db, topic, action.ticket_id, user.id, recovered=True)
                                db.commit()
                            existing_ticket_id = action.ticket_id
                        elif action and action.status in ('sending', 'unknown'):
                            db.rollback()
                            needs_recovery = True
                        else:
                            raise HTTPException(409, 'Ticket escalation is already in progress or uncertain. Check the ticket queue before trying again.')

    if existing_ticket_id is not None:
        checked(user, existing_ticket_id)
        return {'ticket_id': existing_ticket_id, 'duplicate': True}

    if needs_recovery:
        found_tid = _recover_escalated_ticket(user, topic_id, ticket_title, customer_id, marker)
        if found_tid is not None:
            with request.app.state.sessions.begin() as db:
                topic = db.scalar(
                    select(WorkspaceRecord).where(WorkspaceRecord.id == topic_id).with_for_update()
                )
                action = db.get(NativeAction, key)
                final_tid = found_tid
                if topic and (topic.data or {}).get('escalated_ticket_id'):
                    final_tid = int(topic.data['escalated_ticket_id'])
                if action is not None:
                    action.status = 'posted'
                    action.ticket_id = final_tid
                if topic is not None and topic.kind == 'community_topics':
                    _persist_escalation_in_tx(db, topic, final_tid, user.id, recovered=True)
            checked(user, final_tid)
            return {'ticket_id': final_tid, 'duplicate': True}
        raise HTTPException(409, 'Ticket escalation is in progress or uncertain. Check the ticket queue before trying again.')

    try:
        response = user.client.post('/api/v1/tickets', params={'expand': 'true'}, json=ticket_payload)
    except httpx.HTTPError:
        _mark_action_status(request.app.state.sessions, key, 'unknown')
        raise HTTPException(409, 'The connection ended before ticket escalation was confirmed. Check the ticket queue; this request will not be resent automatically.') from None

    if response.status_code not in (200, 201):
        if response.status_code >= 500:
            _mark_action_status(request.app.state.sessions, key, 'unknown')
            raise HTTPException(409, 'Ticket escalation was not confirmed. Check the ticket queue before trying again.')
        _mark_action_status(request.app.state.sessions, key, 'rejected')
        if response.status_code in (401, 403, 404):
            raise HTTPException(response.status_code, 'The support record is unavailable or your access has changed.')
        if response.status_code == 422:
            raise HTTPException(422, 'The support service could not create a ticket for this topic.')
        raise HTTPException(409, 'Ticket escalation was rejected by the support service.')

    try:
        native = response.json()
        ticket_id = native.get('id') if isinstance(native, dict) else None
        if type(ticket_id) is not int or ticket_id <= 0:
            raise ValueError('Invalid ticket response')
    except (ValueError, TypeError):
        _mark_action_status(request.app.state.sessions, key, 'unknown')
        raise HTTPException(409, 'Ticket escalation returned an unreadable response. Check the ticket queue before trying again.') from None

    with request.app.state.sessions.begin() as db:
        topic = db.scalar(
            select(WorkspaceRecord).where(WorkspaceRecord.id == topic_id).with_for_update()
        )
        action = db.get(NativeAction, key)
        if action is not None:
            action.status = 'posted'
            action.ticket_id = ticket_id
        if topic is not None and topic.kind == 'community_topics':
            _persist_escalation_in_tx(db, topic, ticket_id, user.id, recovered=False)
    return {'ticket_id': ticket_id, 'duplicate': False}
