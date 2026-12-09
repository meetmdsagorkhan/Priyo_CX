"""Consent-gated proactive campaigns and audience suppression preview."""
import secrets
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select

from .consent import _read_consent
from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, manager, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk/campaigns')


class CampaignPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    title: str = Field(min_length=3, max_length=160)
    channel: Literal['email', 'whatsapp', 'sms'] = 'email'
    subject: str = Field(default='', max_length=200)
    body: str = Field(min_length=10, max_length=8000)
    customer_ids: list[int] = Field(min_length=1, max_length=50)


@router.get('')
def list_campaigns(request: Request, user=Depends(identity)):
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    if not readable:
        return {'items': []}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'campaigns', WorkspaceRecord.group_id.in_(readable))
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    return {'items': [{'id': r.id, 'group_id': r.group_id, **r.data, 'created_at': timestamp(r.created_at)} for r in rows]}


@router.post('', status_code=201, dependencies=[Depends(mutation)])
def create_campaign(payload: CampaignPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    if payload.channel == 'email' and not payload.subject.strip():
        raise HTTPException(422, 'Email campaigns require a subject line.')
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='campaigns',
        group_id=payload.group_id,
        ticket_id=None,
        author_id=user.id,
        data={
            'title': payload.title,
            'channel': payload.channel,
            'subject': payload.subject.strip(),
            'body': payload.body,
            'customer_ids': list(dict.fromkeys(payload.customer_ids)),
            'status': 'draft',
            'approved_by': None,
        },
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return {'id': row.id, 'group_id': row.group_id, **row.data, 'created_at': timestamp(row.created_at)}


@router.get('/{campaign_id}/audience-preview')
def preview_audience(campaign_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = db.get(WorkspaceRecord, campaign_id)
        if row is None or row.kind != 'campaigns':
            raise HTTPException(404, 'Campaign not found.')
        user.group(row.group_id)
        channel = row.data.get('channel', 'email')
        channel_key = {'email': 'email_updates', 'whatsapp': 'whatsapp_updates', 'sms': 'sms_updates'}[channel]
        # Phase 7 (CX-10-014): the suppression list applies to campaign
        # audiences too — a suppressed customer is never eligible,
        # whatever their consent ledger says. Frequency caps are not
        # enforced here: campaign delivery is not built (decision D8),
        # so there is no send to cap; caps are enforced on survey
        # invitations, the only send decision that exists.
        from .surveys import is_suppressed
        eligible, suppressed = [], []
        for cid in row.data.get('customer_ids', []):
            consent = _read_consent(db, cid)
            suppression = is_suppressed(db, cid, channel)
            if suppression:
                suppressed.append({'customer_id': cid, 'reason': suppression})
            elif consent.get('proactive_campaigns') and consent.get(channel_key) and not consent.get('suppression_reason'):
                eligible.append(cid)
            else:
                suppressed.append({'customer_id': cid, 'reason': consent.get('suppression_reason') or 'missing_opt_in'})
    return {'campaign_id': campaign_id, 'eligible_customer_ids': eligible, 'suppressed': suppressed}


@router.post('/{campaign_id}/approve', dependencies=[Depends(mutation)])
def approve_campaign(campaign_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, campaign_id)
        if row is None or row.kind != 'campaigns':
            raise HTTPException(404, 'Campaign not found.')
        user.group(row.group_id, write=True)
        if row.author_id == user.id:
            raise HTTPException(403, 'Another supervisor must approve this campaign.')
        data = dict(row.data)
        data['status'] = 'approved'
        data['approved_by'] = user.id
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        db.add(WorkspaceAudit(id=secrets.token_hex(16), record_id=row.id, actor_id=user.id, action='campaign.approved', detail={}))
    return {'id': row.id, 'status': 'approved', 'approved_by': user.id}
