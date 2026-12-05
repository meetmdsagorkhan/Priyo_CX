"""Consent-gated surveys: NPS / CES invitations, suppression lists and
frequency caps (modules 10-11, CX-10-014, CX-11-002/006/009/010/011/014).

The rule this module exists to enforce: **a survey must never be sent
to a suppressed user.** Every invitation passes four gates, in order,
and a failure at any gate is a 409 with a named reason — no invitation
record is created, so there is nothing downstream that could deliver:

1. ``suppressed`` — the customer is on the suppression list for the
   channel (or for all channels).
2. ``unsubscribed`` — the consent ledger does not opt the customer in
   to the channel (email/WhatsApp) for this kind of message. Portal
   invitations need no channel opt-in: the customer reads them in the
   portal, they are not pushed.
3. ``frequency_cap`` — the customer already received the configured
   maximum number of surveys inside the window (default: 1 per 30
   days when no policy is configured for the group).
4. ``trigger`` — a ``ticket_closed`` survey requires a closed ticket
   that belongs to the group.

Delivery itself is NOT built here: an invitation is a queued,
auditable record (``status: invited``), never a claim of delivery.
"No delivered without a provider receipt" (Phase 2) applies — a
delivery provider for surveys has not been chosen, so nothing in this
module sends an email, WhatsApp message or SMS. The invitation is the
send decision + the record a future delivery step would consume.

Responses: NPS 0-10, CES 1-7, one response per invitation (409 on a
duplicate). A detractor (NPS 0-6) or high-effort (CES 1-2) response
opens a follow-up record (CX-11-009/010) for a supervisor to act on.

Records (all ``workspace_records`` kinds, audited via
``workspace_audit``):
* ``survey_suppressions`` — customer + channel + reason, active until
  removed (removal keeps the record with ``status: removed``).
* ``survey_frequency_policies`` — one per group (hash id).
* ``survey_definitions`` — name, kind (nps|ces), trigger, channel.
* ``survey_invitations`` — one per send decision that passed the gates.
* ``survey_responses`` — one per invitation.
* ``survey_followups`` — opened automatically for negative responses.
"""
import hashlib
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select

from .consent import _read_consent
from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import customer_identity, identity, manager, mutation
from .portal import own_ticket
from .workspace import audit, timestamp

router = APIRouter(prefix='/cx')

CHANNELS = ('email', 'whatsapp', 'sms', 'portal')
SUPPRESSION_CHANNELS = ('all', 'email', 'whatsapp', 'sms', 'portal')
# Default cap when a group has no policy: at most 1 survey per 30 days.
DEFAULT_MAX_SURVEYS = 1
DEFAULT_WINDOW_DAYS = 30

CHANNEL_CONSENT_KEY = {
    'email': 'email_updates',
    'whatsapp': 'whatsapp_updates',
    'sms': 'sms_updates',
}


def _suppression_id(customer_id: int, channel: str) -> str:
    return hashlib.sha256(f'survey_suppression:{customer_id}:{channel}'.encode()).hexdigest()[:32]


def _frequency_policy_id(group_id: int) -> str:
    return hashlib.sha256(f'survey_frequency:{group_id}'.encode()).hexdigest()[:32]


def is_suppressed(db, customer_id: int, channel: str) -> str | None:
    """Return the suppression reason if the customer is suppressed for
    this channel (or for all channels), else None. Removed suppressions
    do not count."""
    for scope in ('all', channel):
        row = db.get(WorkspaceRecord, _suppression_id(customer_id, scope))
        if row is not None and row.kind == 'survey_suppressions':
            data = row.data or {}
            if data.get('status') == 'active':
                return data.get('reason') or 'suppressed'
    return None


def _frequency_policy(db, group_id: int) -> dict:
    row = db.get(WorkspaceRecord, _frequency_policy_id(group_id))
    if row is None:
        return {'max_surveys': DEFAULT_MAX_SURVEYS, 'window_days': DEFAULT_WINDOW_DAYS}
    data = row.data or {}
    return {'max_surveys': data.get('max_surveys', DEFAULT_MAX_SURVEYS),
            'window_days': data.get('window_days', DEFAULT_WINDOW_DAYS)}


def check_sendable(db, customer_id: int, channel: str, group_id: int) -> tuple[bool, str]:
    """The four send gates. Returns (True, 'ok') or (False, reason)."""
    reason = is_suppressed(db, customer_id, channel)
    if reason:
        return False, 'suppressed'
    if channel in CHANNEL_CONSENT_KEY:
        consent = _read_consent(db, customer_id)
        if not consent.get(CHANNEL_CONSENT_KEY[channel]):
            return False, 'unsubscribed'
    policy = _frequency_policy(db, group_id)
    since = utcnow() - timedelta(days=policy['window_days'])
    recent = list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'survey_invitations',
               WorkspaceRecord.group_id == group_id,
               WorkspaceRecord.created_at >= since)
    ))
    sent = sum(1 for row in recent if (row.data or {}).get('customer_id') == customer_id)
    if sent >= policy['max_surveys']:
        return False, 'frequency_cap'
    return True, 'ok'


def _view(row: WorkspaceRecord) -> dict:
    return {'id': row.id, 'group_id': row.group_id, 'ticket_id': row.ticket_id,
            'author_id': row.author_id, **(row.data or {}),
            'created_at': timestamp(row.created_at)}


# ---------------------------------------------------------------- suppressions

class SuppressionPayload(StrictModel):
    customer_id: int = Field(gt=0, strict=True)
    channel: str = Field(pattern='^(all|email|whatsapp|sms|portal)$')
    reason: str = Field(min_length=3, max_length=300)


@router.post('/desk/surveys/suppressions', status_code=201, dependencies=[Depends(mutation)])
def add_suppression(payload: SuppressionPayload, request: Request, user=Depends(manager)):
    from .customers import _verified_customer
    _verified_customer(user, payload.customer_id)
    sid = _suppression_id(payload.customer_id, payload.channel)
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, sid)
        now = utcnow()
        if row is None:
            row = WorkspaceRecord(
                id=sid, kind='survey_suppressions', group_id=1,
                ticket_id=payload.customer_id, author_id=user.id,
                data={'customer_id': payload.customer_id, 'channel': payload.channel,
                      'reason': payload.reason, 'status': 'active'},
                created_at=now, updated_at=now)
            db.add(row)
            db.flush()
        else:
            data = dict(row.data or {})
            if data.get('status') == 'active':
                raise HTTPException(409, 'This customer is already suppressed for this channel.')
            data.update({'reason': payload.reason, 'status': 'active'})
            row.data = data
            row.updated_at = now
            row.version += 1
        audit(db, row, user, 'survey.suppressed',
              {'customer_id': payload.customer_id, 'channel': payload.channel})
    return _view(row)


@router.get('/desk/surveys/suppressions')
def list_suppressions(request: Request, customer_id: int | None = Query(default=None, gt=0),
                      user=Depends(identity)):
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'survey_suppressions')
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    items = [_view(r) for r in rows]
    if customer_id is not None:
        items = [i for i in items if i.get('customer_id') == customer_id]
    return {'items': items}


@router.post('/desk/surveys/suppressions/{suppression_id}/remove', dependencies=[Depends(mutation)])
def remove_suppression(suppression_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, suppression_id)
        if row is None or row.kind != 'survey_suppressions':
            raise HTTPException(404, 'Suppression not found.')
        data = dict(row.data or {})
        if data.get('status') != 'active':
            raise HTTPException(409, 'This suppression is already removed.')
        data['status'] = 'removed'
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        audit(db, row, user, 'survey.unsuppressed',
              {'customer_id': data.get('customer_id'), 'channel': data.get('channel')})
    return _view(row)


# ---------------------------------------------------------------- frequency caps

class FrequencyPolicyPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    max_surveys: int = Field(ge=1, le=10, strict=True)
    window_days: int = Field(ge=1, le=365, strict=True)


@router.put('/desk/surveys/frequency-policy', dependencies=[Depends(mutation)])
def set_frequency_policy(payload: FrequencyPolicyPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    pid = _frequency_policy_id(payload.group_id)
    now = utcnow()
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, pid)
        data = {'max_surveys': payload.max_surveys, 'window_days': payload.window_days}
        if row is None:
            row = WorkspaceRecord(id=pid, kind='survey_frequency_policies',
                                  group_id=payload.group_id, ticket_id=None,
                                  author_id=user.id, data=data,
                                  created_at=now, updated_at=now)
            db.add(row)
            db.flush()
        else:
            row.data = data
            row.updated_at = now
            row.version += 1
        audit(db, row, user, 'survey.frequency_policy_set', data)
    return {'group_id': payload.group_id, **data}


@router.get('/desk/surveys/frequency-policy')
def get_frequency_policy(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        policy = _frequency_policy(db, group_id)
    return {'group_id': group_id, **policy,
            'note': 'Default is 1 survey per 30 days when no policy is set.'}


# ---------------------------------------------------------------- definitions

class SurveyDefinitionPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=3, max_length=120)
    kind: str = Field(pattern='^(nps|ces)$')
    trigger: str = Field(pattern='^(ticket_closed|manual)$')
    channel: str = Field(pattern='^(email|portal|whatsapp)$')


@router.post('/desk/surveys/definitions', status_code=201, dependencies=[Depends(mutation)])
def create_definition(payload: SurveyDefinitionPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    row = WorkspaceRecord(
        id=secrets.token_hex(16), kind='survey_definitions',
        group_id=payload.group_id, ticket_id=None, author_id=user.id,
        data={'name': payload.name, 'kind': payload.kind,
              'trigger': payload.trigger, 'channel': payload.channel,
              'active': True},
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
        db.flush()
        audit(db, row, user, 'survey.definition_created',
              {'kind': payload.kind, 'trigger': payload.trigger})
    return _view(row)


@router.get('/desk/surveys/definitions')
def list_definitions(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'survey_definitions',
                   WorkspaceRecord.group_id == group_id)
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    return {'items': [_view(r) for r in rows]}


# ---------------------------------------------------------------- invitations

class InvitationPayload(StrictModel):
    survey_id: str = Field(min_length=8, max_length=64)
    customer_id: int = Field(gt=0, strict=True)
    ticket_id: int | None = Field(default=None, gt=0, strict=True)


@router.post('/desk/surveys/invitations', status_code=201, dependencies=[Depends(mutation)])
def create_invitation(payload: InvitationPayload, request: Request, user=Depends(manager)):
    from .customers import _verified_customer
    _verified_customer(user, payload.customer_id)
    with request.app.state.sessions.begin() as db:
        survey = db.get(WorkspaceRecord, payload.survey_id)
        if survey is None or survey.kind != 'survey_definitions':
            raise HTTPException(404, 'Survey not found.')
        user.group(survey.group_id, write=True)
        data = survey.data or {}
        channel = data.get('channel', 'portal')
        if data.get('trigger') == 'ticket_closed':
            if not payload.ticket_id:
                raise HTTPException(422, 'This survey triggers on ticket closure: link a ticket.')
            # Real Zammad 7.3.0 returns the state NAME only with
            # expand=true (attributes_with_association_names); the plain
            # ticket read carries state_id only, so ticket['state'] is
            # never present there and every closed ticket was refused
            # with "the ticket is not closed yet" (CI run 9). Read the
            # expanded ticket for the closure check.
            ticket = user.fresh_ticket(payload.ticket_id)
            if ticket.get('group_id') != survey.group_id:
                raise HTTPException(422, 'The linked ticket belongs to a different support group.')
            if ticket.get('customer_id') != payload.customer_id:
                raise HTTPException(422, 'The linked ticket belongs to a different customer.')
            if ticket.get('state') != 'closed':
                raise HTTPException(409, 'This survey triggers on ticket closure: the ticket is not closed yet.')
        ok, reason = check_sendable(db, payload.customer_id, channel, survey.group_id)
        if not ok:
            # No invitation record is created: a failed gate means no
            # survey is sent, by construction, not by convention.
            raise HTTPException(409, f'Survey not sent: {reason}.')
        row = WorkspaceRecord(
            id=secrets.token_hex(16), kind='survey_invitations',
            group_id=survey.group_id, ticket_id=payload.ticket_id,
            author_id=user.id,
            data={'survey_id': survey.id, 'survey_kind': data.get('kind'),
                  'channel': channel, 'customer_id': payload.customer_id,
                  'status': 'invited',
                  'delivery': 'pending_provider',
                  'delivery_note': 'Invitation recorded. No delivery provider is configured; nothing was sent.'},
        )
        db.add(row)
        db.flush()
        audit(db, row, user, 'survey.invitation_created',
              {'survey_id': survey.id, 'customer_id': payload.customer_id,
               'channel': channel})
    return _view(row)


@router.get('/desk/surveys/invitations')
def list_invitations(request: Request, group_id: int = Query(gt=0),
                     customer_id: int | None = Query(default=None, gt=0),
                     user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'survey_invitations',
                   WorkspaceRecord.group_id == group_id)
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    items = [_view(r) for r in rows]
    if customer_id is not None:
        items = [i for i in items if i.get('customer_id') == customer_id]
    return {'items': items}


# ---------------------------------------------------------------- responses

class SurveyResponsePayload(StrictModel):
    score: int = Field(strict=True)


def _score_range(kind: str) -> tuple[int, int]:
    return (0, 10) if kind == 'nps' else (1, 7)


@router.post('/portal/surveys/invitations/{invitation_id}/respond', status_code=201,
             dependencies=[Depends(mutation)])
def respond_to_survey(invitation_id: str, payload: SurveyResponsePayload,
                      request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions.begin() as db:
        invitation = db.get(WorkspaceRecord, invitation_id)
        if invitation is None or invitation.kind != 'survey_invitations':
            raise HTTPException(404, 'Survey invitation not found.')
        idata = invitation.data or {}
        if idata.get('customer_id') != user.id:
            raise HTTPException(404, 'Survey invitation not found.')
        if idata.get('status') == 'responded':
            raise HTTPException(409, 'This survey has already been answered.')
        kind = idata.get('survey_kind', 'nps')
        low, high = _score_range(kind)
        if not low <= payload.score <= high:
            raise HTTPException(422, f'{kind.upper()} scores must be {low}-{high}.')
        response_row = WorkspaceRecord(
            id=secrets.token_hex(16), kind='survey_responses',
            group_id=invitation.group_id, ticket_id=invitation.ticket_id,
            author_id=user.id,
            data={'invitation_id': invitation.id, 'survey_id': idata.get('survey_id'),
                  'survey_kind': kind, 'customer_id': user.id,
                  'score': payload.score},
        )
        db.add(response_row)
        db.flush()
        idata = dict(idata)
        idata['status'] = 'responded'
        invitation.data = idata
        invitation.updated_at = utcnow()
        invitation.version += 1
        followup = None
        negative = (kind == 'nps' and payload.score <= 6) or (kind == 'ces' and payload.score <= 2)
        if negative:
            followup = WorkspaceRecord(
                id=secrets.token_hex(16), kind='survey_followups',
                group_id=invitation.group_id, ticket_id=invitation.ticket_id,
                author_id=user.id,
                data={'invitation_id': invitation.id,
                      'survey_id': idata.get('survey_id'),
                      'survey_kind': kind, 'customer_id': user.id,
                      'score': payload.score,
                      'reason': 'detractor' if kind == 'nps' else 'high_effort',
                      'status': 'open'},
            )
            db.add(followup)
            db.flush()
            audit(db, followup, user, 'survey.followup_opened',
                  {'score': payload.score, 'kind': kind})
    result = _view(response_row)
    result['followup_opened'] = followup is not None
    if followup is not None:
        result['followup_id'] = followup.id
    return result


@router.get('/desk/surveys/followups')
def list_followups(request: Request, group_id: int = Query(gt=0),
                   status: str | None = Query(default=None, pattern='^(open|actioned)$'),
                   user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'survey_followups',
                   WorkspaceRecord.group_id == group_id)
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    items = [_view(r) for r in rows]
    if status:
        items = [i for i in items if i.get('status') == status]
    return {'items': items}


@router.post('/desk/surveys/followups/{followup_id}/action', dependencies=[Depends(mutation)])
def action_followup(followup_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, followup_id)
        if row is None or row.kind != 'survey_followups':
            raise HTTPException(404, 'Follow-up not found.')
        user.group(row.group_id, write=True)
        data = dict(row.data or {})
        if data.get('status') != 'open':
            raise HTTPException(409, 'This follow-up has already been actioned.')
        data['status'] = 'actioned'
        data['actioned_by'] = user.id
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        audit(db, row, user, 'survey.followup_actioned', {})
    return _view(row)


# ---------------------------------------------------------------- report

@router.get('/desk/surveys/report')
def survey_report(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        invitations = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'survey_invitations',
                   WorkspaceRecord.group_id == group_id)))
        responses = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'survey_responses',
                   WorkspaceRecord.group_id == group_id)))
        followups = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'survey_followups',
                   WorkspaceRecord.group_id == group_id)))
    nps_scores = [r.data['score'] for r in responses if r.data.get('survey_kind') == 'nps']
    ces_scores = [r.data['score'] for r in responses if r.data.get('survey_kind') == 'ces']
    nps = None
    if nps_scores:
        promoters = sum(1 for s in nps_scores if s >= 9)
        detractors = sum(1 for s in nps_scores if s <= 6)
        nps = round(100 * (promoters - detractors) / len(nps_scores), 1)
    return {
        'group_id': group_id,
        'invitations': len(invitations),
        'responses': len(responses),
        'response_rate_percent': round(100 * len(responses) / len(invitations), 1) if invitations else None,
        'nps_score': nps,
        'nps_responses': len(nps_scores),
        'ces_average': round(sum(ces_scores) / len(ces_scores), 2) if ces_scores else None,
        'ces_responses': len(ces_scores),
        'followups_open': sum(1 for f in followups if (f.data or {}).get('status') == 'open'),
        'delivery': 'pending_provider',
        'delivery_note': 'Invitations are recorded, not delivered: no survey delivery provider is configured.',
    }
