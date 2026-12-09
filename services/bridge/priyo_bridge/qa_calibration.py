"""QA calibration, sampling, disputes/recalibration and trends (module 14).

Phase 6 completes the human QA side of module 14. Scoring here is
HUMAN-ONLY: AI-assisted scoring (CX-14-004) and comparing human
vs AI-assisted assessments (CX-14-011) stay OUT until an evaluation
programme exists — the evaluation programme built in Phase 6
(module 29, ``ai_eval_programme``) evaluates copilot suggestions,
not ticket QA scores, so it does not qualify AI scoring of agents.
Any payload that carries an ``ai_score`` is refused with 422.

Records (all ``workspace_records`` kinds, audited via
``workspace_audit``):
* ``qa_sampling_policies`` — random / risk-based / targeted sampling.
* ``qa_reviews`` — a human reviewer's rubric scores for one ticket.
* ``qa_calibration_sessions`` — reviewers scoring the same tickets,
  then agreeing recalibrated scores.
* ``qa_disputes`` — an agent's dispute of a review, resolved by a
  manager as upheld or corrected.
"""
import secrets
from collections import defaultdict
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select

from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, manager, mutation
from .workspace import audit, timestamp

router = APIRouter(prefix='/cx/desk/qa')

CRITERIA = ('accuracy', 'empathy', 'communication', 'process', 'compliance', 'resolution')
SAMPLING_STRATEGIES = ('random', 'risk_based', 'targeted')


class SamplingPolicyPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=3, max_length=120)
    strategy: str = Field(pattern='^(random|risk_based|targeted)$')
    sample_percent: float = Field(default=10.0, ge=0, le=100)
    sample_count: int | None = Field(default=None, ge=1, le=1000)
    criteria: str | None = Field(default=None, max_length=1000)


class ReviewPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    ticket_id: int = Field(gt=0, strict=True)
    agent_id: int = Field(gt=0, strict=True)
    scores: dict[str, int]
    sampled_via: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=4000)
    ai_score: dict | None = Field(default=None)

    def check_scores(self):
        if self.ai_score is not None:
            raise HTTPException(
                422,
                'AI-assisted scoring is out of scope until an evaluation '
                'programme exists for QA scores. Score this review manually.',
            )
        unknown = sorted(set(self.scores) - set(CRITERIA))
        if unknown:
            raise HTTPException(422, f'Unknown rubric criteria: {", ".join(unknown)}')
        missing = sorted(set(CRITERIA) - set(self.scores))
        if missing:
            raise HTTPException(422, f'Missing rubric criteria: {", ".join(missing)}')
        bad = sorted(k for k, v in self.scores.items() if not isinstance(v, int) or not 1 <= v <= 5)
        if bad:
            raise HTTPException(422, f'Rubric scores must be integers 1-5: {", ".join(bad)}')


class DisputePayload(StrictModel):
    reason: str = Field(min_length=5, max_length=4000)


class DisputeResolution(StrictModel):
    decision: str = Field(pattern='^(upheld|corrected)$')
    corrected_scores: dict[str, int] | None = Field(default=None)
    notes: str | None = Field(default=None, max_length=4000)


class CalibrationPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    ticket_ids: list[int] = Field(min_length=1, max_length=50)
    notes: str | None = Field(default=None, max_length=4000)


class CalibrationComplete(StrictModel):
    agreed_scores: dict[str, dict[str, int]]  # ticket_id (str) -> criteria -> score
    notes: str | None = Field(default=None, max_length=4000)


def _view(row: WorkspaceRecord) -> dict:
    return {'id': row.id, 'group_id': row.group_id, 'ticket_id': row.ticket_id,
            'author_id': row.author_id, **(row.data or {}), 'created_at': timestamp(row.created_at)}


def _get(db, row_id: str, kind: str) -> WorkspaceRecord:
    row = db.get(WorkspaceRecord, row_id)
    if row is None or row.kind != kind:
        raise HTTPException(404, 'Record not found.')
    return row


@router.post('/sampling-policies', status_code=201, dependencies=[Depends(mutation)])
def create_policy(payload: SamplingPolicyPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    row = WorkspaceRecord(
        id=secrets.token_hex(16), kind='qa_sampling_policies', group_id=payload.group_id,
        ticket_id=None, author_id=user.id,
        data={'name': payload.name, 'strategy': payload.strategy,
              'sample_percent': payload.sample_percent, 'sample_count': payload.sample_count,
              'criteria': payload.criteria, 'active': True},
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
        db.flush()
        audit(db, row, user, 'qa.sampling_policy_created', {'strategy': payload.strategy})
    return _view(row)


@router.get('/sampling-policies')
def list_policies(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'qa_sampling_policies', WorkspaceRecord.group_id == group_id)
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    return {'items': [_view(r) for r in rows]}


@router.post('/reviews', status_code=201, dependencies=[Depends(mutation)])
def create_review(payload: ReviewPayload, request: Request, user=Depends(manager)):
    payload.check_scores()
    user.group(payload.group_id, write=True)
    if user.ticket(payload.ticket_id).get('group_id') != payload.group_id:
        raise HTTPException(422, 'The reviewed ticket belongs to a different support group.')
    overall = round(sum(payload.scores.values()) / len(payload.scores), 2)
    row = WorkspaceRecord(
        id=secrets.token_hex(16), kind='qa_reviews', group_id=payload.group_id,
        ticket_id=payload.ticket_id, author_id=user.id,
        data={'agent_id': payload.agent_id, 'scores': dict(payload.scores),
              'overall': overall, 'sampled_via': payload.sampled_via,
              'notes': payload.notes, 'status': 'final', 'ai_score': None},
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
        db.flush()
        audit(db, row, user, 'qa.review_created', {'overall': overall})
    return _view(row)


@router.get('/reviews')
def list_reviews(request: Request, group_id: int = Query(gt=0),
                 agent_id: int | None = Query(default=None, gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'qa_reviews', WorkspaceRecord.group_id == group_id)
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    items = [_view(r) for r in rows]
    if agent_id is not None:
        items = [i for i in items if i.get('agent_id') == agent_id]
    if not user.manager:
        items = [i for i in items if i.get('agent_id') == user.id]
    return {'items': items}


@router.post('/reviews/{review_id}/dispute', status_code=201, dependencies=[Depends(mutation)])
def dispute_review(review_id: str, payload: DisputePayload, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        review = _get(db, review_id, 'qa_reviews')
        user.group(review.group_id)
        if not user.manager and (review.data or {}).get('agent_id') != user.id:
            raise HTTPException(403, 'Only the reviewed agent or a supervisor can dispute this review.')
        if (review.data or {}).get('status') == 'disputed':
            raise HTTPException(409, 'This review is already disputed.')
        dispute = WorkspaceRecord(
            id=secrets.token_hex(16), kind='qa_disputes', group_id=review.group_id,
            ticket_id=review.ticket_id, author_id=user.id,
            data={'review_id': review.id, 'reason': payload.reason, 'status': 'open'},
        )
        db.add(dispute)
        db.flush()
        data = dict(review.data or {})
        data['status'] = 'disputed'
        review.data = data
        review.updated_at = utcnow()
        review.version += 1
        audit(db, dispute, user, 'qa.dispute_opened', {'review_id': review.id})
    return _view(dispute)


@router.post('/disputes/{dispute_id}/resolve', dependencies=[Depends(mutation)])
def resolve_dispute(dispute_id: str, payload: DisputeResolution, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        dispute = _get(db, dispute_id, 'qa_disputes')
        user.group(dispute.group_id, write=True)
        if (dispute.data or {}).get('status') != 'open':
            raise HTTPException(409, 'This dispute is already resolved.')
        review = _get(db, (dispute.data or {})['review_id'], 'qa_reviews')
        data = dict(review.data or {})
        if payload.decision == 'corrected':
            if not payload.corrected_scores:
                raise HTTPException(422, 'A corrected decision must include corrected scores.')
            unknown = sorted(set(payload.corrected_scores) - set(CRITERIA))
            if unknown:
                raise HTTPException(422, f'Unknown rubric criteria: {", ".join(unknown)}')
            bad = sorted(k for k, v in payload.corrected_scores.items()
                         if not isinstance(v, int) or not 1 <= v <= 5)
            if bad:
                raise HTTPException(422, f'Rubric scores must be integers 1-5: {", ".join(bad)}')
            scores = {**data['scores'], **payload.corrected_scores}
            data['scores'] = scores
            data['overall'] = round(sum(scores.values()) / len(scores), 2)
        data['status'] = 'final'
        review.data = data
        review.updated_at = utcnow()
        review.version += 1
        ddata = dict(dispute.data or {})
        ddata['status'] = 'resolved'
        ddata['decision'] = payload.decision
        ddata['notes'] = payload.notes
        ddata['resolved_by_id'] = user.id
        dispute.data = ddata
        dispute.updated_at = utcnow()
        dispute.version += 1
        audit(db, dispute, user, 'qa.dispute_resolved', {'decision': payload.decision})
    return {'dispute': _view(dispute), 'review': _view(review)}


@router.post('/calibration-sessions', status_code=201, dependencies=[Depends(mutation)])
def create_calibration(payload: CalibrationPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    for ticket_id in payload.ticket_ids:
        if user.ticket(ticket_id).get('group_id') != payload.group_id:
            raise HTTPException(422, f'Ticket {ticket_id} belongs to a different support group.')
    row = WorkspaceRecord(
        id=secrets.token_hex(16), kind='qa_calibration_sessions', group_id=payload.group_id,
        ticket_id=None, author_id=user.id,
        data={'ticket_ids': payload.ticket_ids, 'notes': payload.notes,
              'status': 'open', 'agreed_scores': None, 'reviewer_ids': [user.id]},
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
        db.flush()
        audit(db, row, user, 'qa.calibration_started', {'tickets': len(payload.ticket_ids)})
    return _view(row)


@router.post('/calibration-sessions/{session_id}/complete', dependencies=[Depends(mutation)])
def complete_calibration(session_id: str, payload: CalibrationComplete, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = _get(db, session_id, 'qa_calibration_sessions')
        user.group(row.group_id, write=True)
        data = dict(row.data or {})
        if data.get('status') != 'open':
            raise HTTPException(409, 'This calibration session is already complete.')
        ticket_ids = {str(t) for t in data.get('ticket_ids', [])}
        if set(payload.agreed_scores) != ticket_ids:
            raise HTTPException(422, 'Agreed scores must cover exactly the session tickets.')
        for scores in payload.agreed_scores.values():
            if set(scores) != set(CRITERIA) or any(not isinstance(v, int) or not 1 <= v <= 5 for v in scores.values()):
                raise HTTPException(422, 'Agreed scores must cover every rubric criterion with integers 1-5.')
        data['status'] = 'complete'
        data['agreed_scores'] = payload.agreed_scores
        data['notes'] = payload.notes or data.get('notes')
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        audit(db, row, user, 'qa.calibration_completed', {'tickets': len(ticket_ids)})
    return _view(row)


@router.get('/trends')
def trends(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    """QA trends by agent and criterion. Human scores only; no AI scoring exists."""
    user.group(group_id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'qa_reviews', WorkspaceRecord.group_id == group_id)
        ))
    final = [r for r in rows if (r.data or {}).get('status') == 'final']
    disputed = [r for r in rows if (r.data or {}).get('status') == 'disputed']
    by_agent: dict[int, list[float]] = defaultdict(list)
    by_criterion: dict[str, list[int]] = defaultdict(list)
    for row in final:
        data = row.data or {}
        by_agent[data.get('agent_id')].append(data.get('overall', 0))
        for criterion, value in (data.get('scores') or {}).items():
            by_criterion[criterion].append(value)
    agents = [
        {'agent_id': agent_id, 'reviews': len(scores),
         'average_overall': round(sum(scores) / len(scores), 2)}
        for agent_id, scores in sorted(by_agent.items())
    ]
    criteria = [
        {'criterion': criterion, 'reviews': len(values),
         'average': round(sum(values) / len(values), 2)}
        for criterion, values in sorted(by_criterion.items())
    ]
    # Recurring gaps: criteria averaging below 3, and the strongest agents.
    gaps = [c for c in criteria if c['average'] < 3]
    strongest = sorted(agents, key=lambda a: -a['average_overall'])[:3]
    return {
        'group_id': group_id,
        'reviews': len(final),
        'disputed_open': len(disputed),
        'agents': agents,
        'criteria': criteria,
        'recurring_gaps': gaps,
        'strongest_agents': strongest,
        'ai_scoring': 'not_enabled',
    }
