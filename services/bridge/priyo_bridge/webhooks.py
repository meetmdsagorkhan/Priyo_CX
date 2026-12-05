"""Generic provider webhook receiver (Increment 12).

One receiver for every channel that has a bridge adapter on the
test transport. Providers sign their callbacks; the receiver verifies
the signature before accepting anything, using timing-safe comparison.

Signature schemes (per channel, from the registry):

* ``hmac-sha256`` — Meta-style ``X-Hub-Signature-256: sha256=<hex>``
  (WhatsApp, Messenger, Facebook, Instagram, LINE, WeCom, X, Discord).
  The generic endpoint also accepts ``X-Priyo-Channel-Signature``.
* ``hmac-sha1`` — ``X-Twilio-Signature`` (SMS) or WeChat-style
  ``X-Hub-Signature: sha1=<hex>``.
* ``secret-token`` — Telegram-style ``X-Telegram-Bot-Api-Secret-Token``,
  compared in constant time against the expected token.

Secret handling (limitation, recorded honestly): the bridge stores no
per-provider webhook secret — connection records hold only a
``secret_ref`` name, never a value. Until per-channel secrets exist in
the operator secret store, verification uses the bridge's own
``webhook_secret`` (the same precedent as the Phase 2 channel
webhook): the operator must configure the provider's webhook secret
to that value. A channel whose connection record says its webhook is
not configured, or that is not connected on the test transport, is
refused with 409 before any signature work.

Accepted events are the bridge-normalized envelope
``{provider_message_id, from, type, body, media_id}`` — the same
envelope the WhatsApp adapter validates. A live provider needs a
provider-to-envelope translator before its events reach this
endpoint; that translator is not implemented and is part of live
qualification. Media events carry only a media id on the test
transport, so there are no provider bytes to scan: the file is
quarantined by metadata and no article is produced — exactly the
Phase 2/3 rule that an unscanned file is never released.

Increment 23: LINE, WeChat, WeCom, X and Discord now have
test-transport adapters, so the generic receiver admits them too —
no code change was needed beyond the registry and adapter specs; the
``CHANNEL_ADAPTER_SPECS`` gate below accepts exactly the channels
with an adapter. Their signatures verify on the schemes above
(LINE/WeCom/X/Discord ``hmac-sha256``, WeChat ``hmac-sha1``).
"""
import base64
import hashlib
import hmac
import json

from fastapi import APIRouter, HTTPException, Request

from .channel_adapter import validate_whatsapp_event
from .channel_adapters import CHANNEL_ADAPTER_SPECS, make_adapter, validate_channel_event
from .channel_registry import CHANNELS
from .connections import CONNECTION_KIND, connection_record_id
from .db import WorkspaceRecord
from .ingress_scan import IngressScanBlocked, scan_inbound_media
from .service_identity import resolve_webhook_actor

router = APIRouter(prefix='/cx/webhooks')

# Header names per signature scheme.
SIGNATURE_HEADERS = {
    'hmac-sha256': ('X-Hub-Signature-256', 'X-Priyo-Channel-Signature'),
    'hmac-sha1': ('X-Twilio-Signature', 'X-Hub-Signature'),
    'secret-token': ('X-Telegram-Bot-Api-Secret-Token',),
}


def verify_hmac_sha256(secret, raw, header_value):
    """Verify a ``sha256=<hex>`` HMAC header. Returns False on any mismatch."""
    if not isinstance(header_value, str) or not header_value.startswith('sha256='):
        return False
    expected = 'sha256=' + hmac.new(secret, raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(header_value.encode(), expected.encode())


def verify_hmac_sha1(secret, raw, header_value):
    """Verify an HMAC-SHA1 signature header.

    Accepts ``sha1=<hex>`` and Twilio-style base64 HMAC-SHA1.
    Returns False on any mismatch.
    """
    if not isinstance(header_value, str) or not header_value:
        return False
    if header_value.startswith('sha1='):
        expected = 'sha1=' + hmac.new(secret, raw, hashlib.sha1).hexdigest()
        return hmac.compare_digest(header_value.encode(), expected.encode())
    try:
        expected = base64.b64encode(hmac.new(secret, raw, hashlib.sha1).digest()).decode()
    except Exception:  # noqa: BLE001 - any encoding failure is a failed verification
        return False
    return hmac.compare_digest(header_value, expected)


def verify_secret_token(expected, provided):
    """Constant-time comparison of a secret-token header value."""
    if not isinstance(expected, str) or not isinstance(provided, str):
        return False
    return hmac.compare_digest(provided, expected)


def verify_webhook_signature(channel, secret, raw, headers):
    """Verify a webhook request for a channel.

    ``secret`` is bytes (the bridge webhook secret until per-channel
    secrets exist). ``headers`` is a case-insensitive mapping.
    Returns True only when the channel's declared scheme verifies.
    Channels with no declared scheme accept only requests that carry
    no signature expectation — they are still gated by the connection
    record, and the caller must not treat acceptance as provider
    authentication.
    """
    scheme = CHANNELS[channel]['signature']
    if scheme is None:
        return True
    header_names = SIGNATURE_HEADERS[scheme]
    provided = None
    for name in header_names:
        value = headers.get(name)
        if value:
            provided = value
            break
    if provided is None:
        return False
    if scheme == 'hmac-sha256':
        return verify_hmac_sha256(secret, raw, provided)
    if scheme == 'hmac-sha1':
        return verify_hmac_sha1(secret, raw, provided)
    if scheme == 'secret-token':
        return verify_secret_token(secret.decode(), provided)
    return False


def webhook_event_record_id(channel, provider_message_id):
    return hashlib.sha256(('%s:%s' % (channel, provider_message_id)).encode()).hexdigest()[:32]


@router.post('/{channel}', status_code=202)
async def receive_webhook(channel: str, request: Request):
    if channel not in CHANNELS:
        raise HTTPException(404, 'Unknown channel: %s.' % channel)
    if channel not in CHANNEL_ADAPTER_SPECS and channel != 'whatsapp':
        raise HTTPException(501, 'No bridge adapter exists for %s. This event was not accepted or queued.' % channel)
    with request.app.state.sessions() as db:
        row = db.get(WorkspaceRecord, connection_record_id(channel))
        record = dict(row.data) if row is not None else None
    if record is None or record.get('status') != 'connected_test' or not record.get('enabled'):
        raise HTTPException(409, 'Channel %s is not connected on the test transport. Connect it before sending webhooks.' % channel)
    if not record.get('webhook_configured'):
        raise HTTPException(409, 'Webhook is not configured for %s. Configure the provider webhook before sending events.' % channel)

    raw = await request.body()
    secret = request.app.state.config.webhook_secret.get_secret_value().encode()
    if not verify_webhook_signature(channel, secret, raw, request.headers):
        raise HTTPException(401, 'Invalid webhook signature.')

    try:
        event = json.loads(raw)
    except json.JSONDecodeError:
        raise HTTPException(422, 'Webhook body must be JSON.') from None

    # WhatsApp keeps its Phase 2 validator; the other adapters share the generic one.
    try:
        if channel == 'whatsapp':
            normalized = validate_whatsapp_event(event)
            normalized = {'provider_message_id': normalized['provider_message_id'], 'from': normalized['from_phone'],
                          'type': normalized['type'], 'body': normalized['body'], 'media_id': normalized['media_id']}
        else:
            normalized = validate_channel_event(channel, event)
    except ValueError:
        raise HTTPException(422, 'Invalid %s event.' % channel) from None

    if normalized['type'] != 'text':
        # No provider bytes on the test transport, so nothing can be
        # scanned: quarantine by metadata, produce no article.
        def _no_media_download(media_id):
            raise RuntimeError('test-fake transport has no provider media download; live media download is not implemented.')

        with request.app.state.sessions() as db:
            try:
                scan_inbound_media(
                    {'provider': channel, 'media_id': normalized['media_id']},
                    fetch_media=_no_media_download,
                    scan_fn=lambda content: None, db=db)
            except IngressScanBlocked as blocked:
                db.commit()
                return {'accepted': False, 'quarantined': True, 'quarantine_id': blocked.quarantine_id,
                        'transport': 'test-fake', 'provider_message_id': normalized['provider_message_id']}
        raise HTTPException(500, 'Ingress scan did not block unfetchable media.')  # pragma: no cover

    record_id = webhook_event_record_id(channel, normalized['provider_message_id'])
    # M2: the actor this channel's automated routing runs as. A
    # provider webhook carries no user session, so the event itself
    # is attributed to the dedicated service identity (or the
    # channel's per-channel override). The ticket this event belongs
    # to is routed later by the background routing sweep under that
    # same actor — see service_identity / sla_scheduler.
    actor = resolve_webhook_actor(request.app.state.sessions, channel)
    with request.app.state.sessions() as db:
        if db.get(WorkspaceRecord, record_id) is not None:
            return {'accepted': False, 'duplicate': True, 'transport': 'test-fake',
                    'provider_message_id': normalized['provider_message_id']}
        db.add(WorkspaceRecord(id=record_id, kind='webhook_event', group_id=0, ticket_id=None, author_id=0,
                               data={'channel': channel, 'provider_message_id': normalized['provider_message_id'],
                                     'from': normalized['from'], 'type': normalized['type'], 'transport': 'test-fake',
                                     'actor': actor}))
        db.commit()
    adapter = make_adapter(channel)
    adapter_event = event if channel == 'whatsapp' else {
        'provider_message_id': normalized['provider_message_id'], 'from': normalized['from'],
        'type': 'text', 'body': normalized['body'], 'media_id': None}
    normalized_article = adapter.normalize_inbound(adapter_event)
    return {'accepted': True, 'duplicate': False, 'transport': 'test-fake',
            'provider_message_id': normalized['provider_message_id'],
            'article': normalized_article['article']}
