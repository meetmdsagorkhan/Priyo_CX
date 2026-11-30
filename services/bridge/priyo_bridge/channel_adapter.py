"""External channel adapter registry and signed webhook contract."""
import hashlib
import hmac
import secrets
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select

from .db import WorkspaceRecord
from .domain import StrictModel
from .native import manager, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx')


class ChannelAdapterPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    provider: Literal['messenger', 'instagram', 'line', 'wechat', 'wecom', 'discord', 'x', 'whatsapp', 'sms', 'telegram']
    account_label: str = Field(min_length=2, max_length=120)
    webhook_secret_configured: bool = False
    enabled: bool = False


@router.get('/desk/channels/adapters')
def list_adapters(request: Request, user=Depends(manager)):
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'channel_adapters', WorkspaceRecord.group_id.in_(readable))
            .order_by(WorkspaceRecord.created_at.desc())
        ))
    return {'items': [{'id': r.id, 'group_id': r.group_id, **r.data, 'created_at': timestamp(r.created_at)} for r in rows]}


@router.post('/desk/channels/adapters', status_code=201, dependencies=[Depends(mutation)])
def register_adapter(payload: ChannelAdapterPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    if payload.enabled and not payload.webhook_secret_configured:
        raise HTTPException(422, 'Configure provider webhook credentials before enabling this channel adapter.')
    if payload.enabled:
        raise HTTPException(501, 'Live provider adapters are not implemented. Register this adapter disabled; a configuration flag does not establish credentials or delivery.')
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='channel_adapters',
        group_id=payload.group_id,
        ticket_id=None,
        author_id=user.id,
        data=payload.model_dump(exclude={'group_id'}),
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return {'id': row.id, 'group_id': row.group_id, **row.data, 'created_at': timestamp(row.created_at)}


@router.post('/webhooks/channel/{adapter_id}', status_code=202)
async def channel_webhook(adapter_id: str, request: Request):
    with request.app.state.sessions() as db:
        adapter = db.get(WorkspaceRecord, adapter_id)
        if adapter is None or adapter.kind != 'channel_adapters':
            raise HTTPException(404, 'Channel adapter not found.')
        if not (adapter.data or {}).get('enabled'):
            raise HTTPException(409, 'Channel adapter is disabled until provider credentials are configured.')

    raw = await request.body()
    expected = 'sha256=' + hmac.new(request.app.state.config.webhook_secret.get_secret_value().encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(request.headers.get('x-priyo-channel-signature', '').encode(), expected.encode()):
        raise HTTPException(401, 'Invalid channel webhook signature.')

    raise HTTPException(501, 'Provider event processing is not implemented. This event was not accepted or queued.')
