"""Agent coaching and QA calibration sessions.

Phase 7 extends the Phase 6 QA record instead of duplicating it:
coaching sessions link to a calibrated QA review (``review_id``), the
session detail surfaces the linked review and any open/resolved
dispute on it, and trends reuse the QA review averages per coached
agent. Coaching never scores: AI-assisted scoring stays refused in
``qa_calibration`` (CX-14-004).
"""
import secrets
from collections import Counter, defaultdict
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select

from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, manager, mutation
from .workspace import person, timestamp

router = APIRouter(prefix='/cx/desk/coaching')


class CoachingPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    agent_id: int = Field(gt=0, strict=True)
    ticket_id: int | None = Field(default=None, gt=0, strict=True)
    focus_area: str = Field(min_length=3, max_length=160)
    action_plan: str = Field(min_length=5, max_length=4000)
    # Phase 7: link the session to the calibrated QA review it follows
    # up on. The review must belong to the same group and the same
    # agent; coaching reuses the Phase 6 QA record, it does not
    # re-score anything.
    review_id: str | None = Field(default=None, min_length=8, max_length=64)


@router.get('/sessions')
def list_sessions(request: Request, user=Depends(identity)):
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    if not readable:
        return {'items': []}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'coaching_sessions', WorkspaceRecord.group_id.in_(readable))
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    items = []
    for row in rows:
        data = row.data or {}
        if not user.manager and data.get('agent_id') != user.id:
            continue
        items.append({'id': row.id, 'group_id': row.group_id, 'ticket_id': row.ticket_id, 'coach_id': row.author_id, **data, 'created_at': timestamp(row.created_at)})
    return {'items': items}


@router.post('/sessions', status_code=201, dependencies=[Depends(mutation)])
def create_session(payload: CoachingPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    person(user, payload.agent_id)
    if payload.ticket_id and user.ticket(payload.ticket_id).get('group_id') != payload.group_id:
        raise HTTPException(422, 'Linked ticket belongs to a different support group.')
    review = None
    if payload.review_id:
        with request.app.state.sessions() as db:
            review = db.get(WorkspaceRecord, payload.review_id)
        if review is None or review.kind != 'qa_reviews':
            raise HTTPException(404, 'Linked QA review not found.')
        if review.group_id != payload.group_id:
            raise HTTPException(422, 'Linked QA review belongs to a different support group.')
        if (review.data or {}).get('agent_id') != payload.agent_id:
            raise HTTPException(422, 'Linked QA review is for a different agent.')
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='coaching_sessions',
        group_id=payload.group_id,
        ticket_id=payload.ticket_id,
        author_id=user.id,
        data={'agent_id': payload.agent_id, 'focus_area': payload.focus_area, 'action_plan': payload.action_plan, 'acknowledged_at': None, 'review_id': payload.review_id},
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return {'id': row.id, 'group_id': row.group_id, 'ticket_id': row.ticket_id, 'coach_id': user.id, **row.data}


@router.post('/sessions/{session_id}/acknowledge', dependencies=[Depends(mutation)])
def acknowledge_session(session_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, session_id)
        if row is None or row.kind != 'coaching_sessions':
            raise HTTPException(404, 'Coaching session not found.')
        user.group(row.group_id)
        if row.data.get('agent_id') != user.id:
            raise HTTPException(403, 'Only the coached agent can acknowledge this session.')
        data = dict(row.data)
        if data.get('acknowledged_at'):
            return {'id': row.id, 'acknowledged_at': data['acknowledged_at']}
        now = utcnow()
        data['acknowledged_at'] = timestamp(now).isoformat()
        row.data = data
        row.updated_at = now
        row.version += 1
        db.add(WorkspaceAudit(id=secrets.token_hex(16), record_id=row.id, actor_id=user.id, action='coaching.acknowledged', detail={}))
    return {'id': row.id, 'acknowledged_at': data['acknowledged_at']}


def _session_view(row: WorkspaceRecord) -> dict:
    return {'id': row.id, 'group_id': row.group_id, 'ticket_id': row.ticket_id,
            'coach_id': row.author_id, **(row.data or {}),
            'created_at': timestamp(row.created_at)}


@router.get('/sessions/{session_id}')
def get_session(session_id: str, request: Request, user=Depends(identity)):
    """Session detail with the linked QA review and its dispute state."""
    with request.app.state.sessions() as db:
        row = db.get(WorkspaceRecord, session_id)
        if row is None or row.kind != 'coaching_sessions':
            raise HTTPException(404, 'Coaching session not found.')
        user.group(row.group_id)
        if not user.manager and (row.data or {}).get('agent_id') != user.id:
            raise HTTPException(403, 'This coaching session is private to its agent and supervisors.')
        result = _session_view(row)
        review_id = (row.data or {}).get('review_id')
        result['review'] = None
        result['dispute'] = None
        if review_id:
            review = db.get(WorkspaceRecord, review_id)
            if review is not None and review.kind == 'qa_reviews':
                result['review'] = _session_view(review)
                disputes = list(db.scalars(
                    select(WorkspaceRecord)
                    .where(WorkspaceRecord.kind == 'qa_disputes')))
                for dispute in disputes:
                    if (dispute.data or {}).get('review_id') == review_id:
                        result['dispute'] = _session_view(dispute)
    return result


@router.get('/trends')
def coaching_trends(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    """Coaching trends, reusing Phase 6 QA review averages.

    Per coached agent: session count, acknowledgement rate, and the
    agent's current QA average overall (final human reviews only).
    Focus areas are counted across sessions. This is a coaching-activity
    summary, not a causal effectiveness measurement: CX-14-016 notes
    effectiveness measurement is not evidenced, and this endpoint does
    not claim otherwise.
    """
    user.group(group_id)
    with request.app.state.sessions() as db:
        sessions = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'coaching_sessions',
                   WorkspaceRecord.group_id == group_id)))
        reviews = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'qa_reviews',
                   WorkspaceRecord.group_id == group_id)))
    qa_by_agent: dict[int, list[float]] = defaultdict(list)
    for review in reviews:
        data = review.data or {}
        if data.get('status') == 'final' and isinstance(data.get('overall'), (int, float)):
            qa_by_agent[data.get('agent_id')].append(float(data['overall']))
    by_agent: dict[int, dict] = {}
    focus_areas: Counter = Counter()
    for session in sessions:
        data = session.data or {}
        agent_id = data.get('agent_id')
        focus_areas[data.get('focus_area', '')] += 1
        entry = by_agent.setdefault(agent_id, {'agent_id': agent_id, 'sessions': 0,
                                               'acknowledged': 0, 'linked_reviews': 0})
        entry['sessions'] += 1
        if data.get('acknowledged_at'):
            entry['acknowledged'] += 1
        if data.get('review_id'):
            entry['linked_reviews'] += 1
    agents = []
    for agent_id, entry in sorted(by_agent.items()):
        qa_scores = qa_by_agent.get(agent_id, [])
        agents.append({
            **entry,
            'acknowledgement_rate': round(100 * entry['acknowledged'] / entry['sessions'], 1) if entry['sessions'] else None,
            'qa_average_overall': round(sum(qa_scores) / len(qa_scores), 2) if qa_scores else None,
            'qa_reviews': len(qa_scores),
        })
    return {
        'group_id': group_id,
        'sessions': len(sessions),
        'agents': agents,
        'focus_areas': [{'focus_area': area, 'sessions': count}
                        for area, count in focus_areas.most_common()],
        'effectiveness': 'not_measured',
        'effectiveness_note': 'Trends summarise coaching activity and current QA averages; they do not measure whether coaching caused a score change.',
    }
