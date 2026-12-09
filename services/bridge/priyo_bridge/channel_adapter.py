"""External channel adapter registry and signed webhook contract.

WhatsApp adapter (Phase 2) lives in this module. It is implemented
against a transport interface; the only transport shipped here is
``FakeWhatsAppTransport``, an in-memory test double explicitly labelled
``test-fake``. There is NO live WhatsApp provider transport in this
checkout: no Meta credentials, no Cloud API client, no live account.
Live qualification against a real (non-production) WhatsApp Business
account is still required and blocked on the user supplying a test
number/account — see docs/CHANNEL_MATRIX.md. Nothing in this module
may be read as live qualification.
"""
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select

from .attachments import safe_filename
from .db import WorkspaceRecord
from .delivery import reconcile_delivery
from .ingress_scan import IngressScanBlocked, scan_inbound_media
from .domain import StrictModel
from .native import manager, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx')


# ---------------------------------------------------------------------------
# WhatsApp adapter (Phase 2, test transport only)
# ---------------------------------------------------------------------------

WHATSAPP_WINDOW = timedelta(hours=24)
WHATSAPP_TEXT_MAX_CHARS = 4096
# Bridge-enforced media cap for WhatsApp dispatches. This is the adapter's
# own limit; live qualification must confirm it against the current Meta
# Cloud API limits before any live send.
WHATSAPP_MEDIA_MAX_BYTES = 16 * 1024 * 1024
WHATSAPP_MEDIA_TYPES = ('image', 'audio', 'video', 'document', 'sticker')
WHATSAPP_TRANSPORT_TEST_FAKE = 'test-fake'


class WhatsAppAdapterError(Exception):
    """Base error for WhatsApp adapter failures. Never auto-retried."""


class WhatsAppWindowExpired(WhatsAppAdapterError):
    """No customer message inside the 24-hour messaging window."""


class WhatsAppTemplateNotApproved(WhatsAppAdapterError):
    """The requested template is not in the approved-template set."""


class WhatsAppCredentialsRevoked(WhatsAppAdapterError):
    """The provider rejected the credentials. Reconfiguration required."""


class WhatsAppRateLimited(WhatsAppAdapterError):
    def __init__(self, message, retry_after_seconds=None):
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class WhatsAppTimeout(WhatsAppAdapterError):
    """Ambiguous: the provider did not confirm. State is unknown."""


class WhatsAppScanGateError(WhatsAppAdapterError):
    """Media must pass the scan gate before dispatch (Phase 3 owns scanning)."""


class FakeWhatsAppTransport:
    """In-memory WhatsApp provider double. TEST ONLY.

    Every receipt it produces is labelled ``transport: 'test-fake'``.
    It never contacts Meta, never sends a real message, and must never
    be wired to a live credential. Behaviour flags let tests script
    revoked credentials, rate limiting and timeouts.
    """

    TRANSPORT = WHATSAPP_TRANSPORT_TEST_FAKE

    def __init__(self):
        self.sent = []
        self._counter = 0
        self.revoked = False
        self._rate_limit_after = None
        self._timeout_next = False
        self._fail_next = None

    def revoke_credentials(self):
        self.revoked = True

    def rate_limit_next(self, retry_after_seconds):
        self._rate_limit_after = retry_after_seconds

    def timeout_next(self):
        self._timeout_next = True

    def fail_next(self, error):
        self._fail_next = error

    def send(self, payload):
        """Record one outbound payload; return a provider receipt or raise."""
        if self.revoked:
            raise WhatsAppCredentialsRevoked('Provider credentials were revoked. Reconfigure the WhatsApp account before sending.')
        if self._fail_next is not None:
            error, self._fail_next = self._fail_next, None
            raise error
        if self._rate_limit_after is not None:
            retry_after, self._rate_limit_after = self._rate_limit_after, None
            raise WhatsAppRateLimited('Provider rate limit reached.', retry_after_seconds=retry_after)
        if self._timeout_next:
            self._timeout_next = False
            raise WhatsAppTimeout('The provider did not confirm this send. The outcome is unknown; do not resend automatically.')
        self._counter += 1
        provider_message_id = 'wamid.test-%d' % self._counter
        self.sent.append({**payload, 'provider_message_id': provider_message_id})
        return {'provider_message_id': provider_message_id, 'status': 'sent', 'transport': self.TRANSPORT}


def validate_whatsapp_event(event):
    """Validate a raw provider event dict; return a normalized copy.

    Raises ValueError on any malformed event. Never invents a provider
    message id, a sender, or message content.
    """
    if not isinstance(event, dict):
        raise ValueError('WhatsApp event must be an object.')
    provider_message_id = event.get('provider_message_id')
    if not isinstance(provider_message_id, str) or not provider_message_id.strip():
        raise ValueError('WhatsApp event needs a provider message id.')
    phone = event.get('from_phone')
    if not isinstance(phone, str) or not phone.strip():
        raise ValueError('WhatsApp event needs a sender phone number.')
    kind = event.get('type')
    if kind not in ('text',) + WHATSAPP_MEDIA_TYPES:
        raise ValueError('Unsupported WhatsApp event type.')
    body = event.get('body')
    if kind == 'text':
        if not isinstance(body, str) or not body.strip() or len(body) > WHATSAPP_TEXT_MAX_CHARS:
            raise ValueError('WhatsApp text must be 1-4096 characters.')
    else:
        if not isinstance(event.get('media_id'), str) or not event['media_id'].strip():
            raise ValueError('WhatsApp media event needs a provider media id.')
    return {'provider_message_id': provider_message_id.strip(), 'from_phone': phone.strip(), 'type': kind, 'body': body if isinstance(body, str) else '', 'media_id': event.get('media_id') if isinstance(event.get('media_id'), str) else None}


class WhatsAppAdapter:
    """WhatsApp send/receive rules over an injected transport.

    The adapter owns policy — 24-hour window, approved templates,
    identity mapping, repeat-delivery dedup, private-note exclusion —
    and the transport owns provider I/O. The adapter never writes a
    native article itself: ``normalize_inbound`` returns the article
    payload for the caller to post through the authenticated desk path,
    so there is still exactly one ticket database.
    """

    def __init__(self, transport, approved_templates=(), identity_store=None, now=None):
        self.transport = transport
        self.approved_templates = set(approved_templates)
        self.identities = dict(identity_store or {})
        self.last_inbound_at = {}
        self.seen_provider_ids = set()
        self.outbox = []
        self._now = now

    def _utcnow(self):
        return self._now or datetime.now(timezone.utc)

    def resolve_identity(self, phone):
        """Map a sender phone to a customer id, or None for a new identity.

        A reconnecting phone re-maps to the same customer id. A new phone
        never silently merges into an existing customer; the caller must
        attach it to a customer record explicitly.
        """
        if phone in self.identities:
            return {'phone': phone, 'customer_id': self.identities[phone], 'new': False}
        return {'phone': phone, 'customer_id': None, 'new': True}

    def window_open(self, phone, now=None):
        last = self.last_inbound_at.get(phone)
        if last is None:
            return False
        return (now or self._utcnow()) - last <= WHATSAPP_WINDOW

    def _check_window_or_template(self, phone, template_name, now=None):
        if template_name is not None:
            if template_name not in self.approved_templates:
                raise WhatsAppTemplateNotApproved('Template %r is not approved. Send only templates Meta has approved.' % template_name)
            return
        if not self.window_open(phone, now):
            raise WhatsAppWindowExpired('No customer message in the last 24 hours. Send an approved template instead of free-form text.')

    def send_text(self, phone, body, *, template_name=None, internal=False, now=None):
        """Send plain/Unicode/Bengali text. Private notes are never sent."""
        if internal:
            raise ValueError('Private notes are never sent to WhatsApp.')
        if not isinstance(body, str) or not body.strip() or len(body) > WHATSAPP_TEXT_MAX_CHARS:
            raise ValueError('WhatsApp text must be 1-4096 characters.')
        if not isinstance(phone, str) or not phone.strip():
            raise ValueError('WhatsApp send needs a recipient phone number.')
        self._check_window_or_template(phone, template_name, now)
        payload = {'to': phone.strip(), 'type': 'text', 'body': body, 'template_name': template_name}
        try:
            receipt = self.transport.send(payload)
        except WhatsAppTimeout:
            self.outbox.append({**payload, 'provider_message_id': None, 'state': 'unknown', 'transport': getattr(self.transport, 'TRANSPORT', 'unknown')})
            raise
        record = {**payload, 'provider_message_id': receipt['provider_message_id'], 'state': 'transport_accepted', 'transport': receipt.get('transport', 'unknown')}
        self.outbox.append(record)
        return record

    def send_media(self, phone, media_type, filename, content, *, scanned, template_name=None, now=None):
        """Send one media message. ``scanned`` must be True (scan gate)."""
        if media_type not in WHATSAPP_MEDIA_TYPES:
            raise ValueError('Unsupported WhatsApp media type: %r.' % (media_type,))
        if not safe_filename(filename):
            raise ValueError('Choose a file with a valid name.')
        if not isinstance(content, (bytes, bytearray)) or not content or len(content) > WHATSAPP_MEDIA_MAX_BYTES:
            raise ValueError('WhatsApp media must be nonempty and at most 16 MiB.')
        if scanned is not True:
            raise WhatsAppScanGateError('Media must pass the scan gate before dispatch.')
        if not isinstance(phone, str) or not phone.strip():
            raise ValueError('WhatsApp send needs a recipient phone number.')
        self._check_window_or_template(phone, template_name, now)
        payload = {'to': phone.strip(), 'type': media_type, 'filename': filename, 'size': len(content), 'template_name': template_name}
        try:
            receipt = self.transport.send(payload)
        except WhatsAppTimeout:
            self.outbox.append({**payload, 'provider_message_id': None, 'state': 'unknown', 'transport': getattr(self.transport, 'TRANSPORT', 'unknown')})
            raise
        record = {**payload, 'provider_message_id': receipt['provider_message_id'], 'state': 'transport_accepted', 'transport': receipt.get('transport', 'unknown')}
        self.outbox.append(record)
        return record

    def normalize_inbound(self, event, now=None, *, media_decision=None):
        """Normalize one inbound provider event to a native-article payload.

        Repeat delivery of the same provider message id returns
        ``{'duplicate': True, ...}`` and must not create a second article.
        Inbound events never produce a private note.

        Media events are scan-before-release (Phase 3): the caller must
        pass the ``scan_ingress_media`` decision for the downloaded
        bytes as ``media_decision``. A media event without a passing
        scan decision raises ``WhatsAppScanGateError`` and produces no
        article — an unscanned file is never delivered to an agent or
        customer. Text events need no scan.
        """
        normalized = validate_whatsapp_event(event)
        if normalized['type'] != 'text':
            if not isinstance(media_decision, dict) or media_decision.get('allowed') is not True:
                raise WhatsAppScanGateError('Inbound WhatsApp media must pass the scan gate before release.')
        provider_message_id = normalized['provider_message_id']
        if provider_message_id in self.seen_provider_ids:
            return {'duplicate': True, 'provider_message_id': provider_message_id}
        self.seen_provider_ids.add(provider_message_id)
        moment = now or self._utcnow()
        self.last_inbound_at[normalized['from_phone']] = moment
        identity = self.resolve_identity(normalized['from_phone'])
        article = {'type': 'whatsapp message', 'sender': 'Customer', 'internal': False, 'body': normalized['body'], 'media_type': normalized['type'] if normalized['type'] != 'text' else None, 'media_id': normalized['media_id']}
        return {'duplicate': False, 'provider_message_id': provider_message_id, 'phone': normalized['from_phone'], 'customer_id': identity['customer_id'], 'identity_new': identity['new'], 'article': article}

    def apply_receipt(self, provider_message_id, provider_status, current_state='queued'):
        """Reconcile one provider receipt into a delivery state.

        Only receipts carrying a provider message id and a known status
        move the state; anything else leaves it unchanged. No ``delivered``
        or ``read`` without provider evidence.
        """
        return reconcile_delivery(current_state, {'kind': 'provider_receipt', 'provider_status': provider_status, 'provider_message_id': provider_message_id})


def whatsapp_inbound_record_id(provider_message_id):
    return hashlib.sha256(provider_message_id.encode()).hexdigest()[:32]


class ChannelAdapterPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    provider: Literal['messenger', 'instagram', 'line', 'wechat', 'wecom', 'discord', 'x', 'whatsapp', 'sms', 'telegram', 'email', 'facebook', 'phone', 'webform']
    account_label: str = Field(min_length=2, max_length=120)
    webhook_secret_configured: bool = False
    enabled: bool = False
    # 'test-fake' registers the in-memory test transport only. It never
    # carries live credentials and never qualifies a live provider.
    transport: Literal['live', 'test-fake'] | None = None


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
        from .channel_registry import ADAPTER_CHANNELS
        if payload.transport == 'test-fake' and payload.provider in ADAPTER_CHANNELS:
            # Test-only registration against the in-memory fake transport.
            # The stored record is explicitly not live-qualified; a live
            # adapter still needs a real account and credentials.
            pass
        else:
            raise HTTPException(501, 'Live provider adapters are not implemented. Register this adapter disabled; a configuration flag does not establish credentials or delivery.')
    data = payload.model_dump(exclude={'group_id'})
    if payload.transport == 'test-fake' and payload.provider in ADAPTER_CHANNELS:
        data['live_qualified'] = False
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='channel_adapters',
        group_id=payload.group_id,
        ticket_id=None,
        author_id=user.id,
        data=data,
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
        # Capture plain values now: the row is detached once this session closes.
        adapter_data = dict(adapter.data or {})
        adapter_group_id = adapter.group_id

    raw = await request.body()
    expected = 'sha256=' + hmac.new(request.app.state.config.webhook_secret.get_secret_value().encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(request.headers.get('x-priyo-channel-signature', '').encode(), expected.encode()):
        raise HTTPException(401, 'Invalid channel webhook signature.')

    if adapter_data.get('provider') == 'whatsapp' and adapter_data.get('transport') == 'test-fake':
        # Test-only ingress: validate, dedup by provider message id, and
        # return the normalized article payload. This webhook does NOT
        # write a native article — there is no user session here, and a
        # native write belongs to the authenticated desk path. Repeat
        # delivery returns accepted=False/duplicate=True, never a second
        # article. Nothing here is live-provider evidence.
        try:
            normalized = validate_whatsapp_event(json.loads(raw))
        except (ValueError, json.JSONDecodeError):
            raise HTTPException(422, 'Invalid WhatsApp test event.') from None
        if normalized['type'] != 'text':
            # Scan-before-release (Phase 3): a test-fake event carries
            # only a media id, never provider bytes, so there is nothing
            # to scan — the file is quarantined by metadata and no
            # article is produced. A live adapter must download the
            # provider bytes and pass them through scan_ingress_media
            # before normalize_inbound; until then media ingress stays
            # refused, never silently released.
            def _no_media_download(media_id):
                raise RuntimeError('test-fake transport has no provider media download; live media download is not implemented.')

            with request.app.state.sessions() as db:
                try:
                    scan_inbound_media(
                        {'provider': 'whatsapp', 'media_id': normalized['media_id']},
                        fetch_media=_no_media_download,
                        scan_fn=lambda content: None, db=db)
                except IngressScanBlocked as blocked:
                    db.commit()
                    return {'accepted': False, 'quarantined': True, 'quarantine_id': blocked.quarantine_id, 'transport': 'test-fake', 'provider_message_id': normalized['provider_message_id']}
        record_id = whatsapp_inbound_record_id(normalized['provider_message_id'])
        with request.app.state.sessions() as db:
            if db.get(WorkspaceRecord, record_id) is not None:
                return {'accepted': False, 'duplicate': True, 'transport': 'test-fake', 'provider_message_id': normalized['provider_message_id']}
            db.add(WorkspaceRecord(id=record_id, kind='whatsapp_inbound', group_id=adapter_group_id, ticket_id=None, author_id=0, data={'provider_message_id': normalized['provider_message_id'], 'from_phone': normalized['from_phone'], 'type': normalized['type'], 'transport': 'test-fake'}))
            db.commit()
        return {'accepted': True, 'duplicate': False, 'transport': 'test-fake', 'provider_message_id': normalized['provider_message_id'], 'article': {'type': 'whatsapp message', 'sender': 'Customer', 'internal': False, 'body': normalized['body'], 'media_type': normalized['type'] if normalized['type'] != 'text' else None, 'media_id': normalized['media_id']}}

    raise HTTPException(501, 'Provider event processing is not implemented. This event was not accepted or queued.')
