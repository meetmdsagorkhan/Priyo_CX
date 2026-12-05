"""Generic channel adapters on the test transport (Increment 12).

One adapter framework for every channel that does not already have its
own adapter class (WhatsApp keeps ``WhatsAppAdapter`` in
``channel_adapter.py``). Every adapter here runs on
``FakeTransport``, an in-memory test double labelled ``test-fake``.
No adapter here contacts a provider, holds a credential, or qualifies
a live connection.

Shared policy, enforced for every channel:

* Private notes are never sent; inbound events never create one.
* Repeat delivery of the same provider message id returns a
  duplicate marker and must not create a second article.
* Media is released only with ``scanned=True`` (Phase 3 scan gate);
  outbound media without a passing scan is refused.
* An ambiguous send (transport timeout) lands on ``unknown`` and is
  never retried automatically — see ``delivery.retry_decision``.
* Delivery state advances only from a provider receipt carrying a
  provider message id (``delivery.reconcile_delivery``).
* Channels that do not support outbound sends (phone call logs, web
  forms) refuse ``send_*`` with ``ChannelNotSupported`` instead of
  pretending to send.

Increment 23: adapters added for LINE, WeChat, WeCom, X and Discord
on the same test transport, plus ``publish_post`` for public social
posts (used by ``social.py``). Per-channel text/media limits below are
the adapter's own; live qualification must confirm each against the
provider's current limits before any live send.
"""
from datetime import datetime, timedelta, timezone

from .attachments import safe_filename
from .channel_adapter import FakeWhatsAppTransport, WhatsAppAdapter
from .channel_registry import ADAPTER_CHANNELS, CHANNELS
from .delivery import reconcile_delivery

TEST_TRANSPORT = 'test-fake'

# Per-channel adapter policy. Limits are the adapter's own; live
# qualification must confirm each against the provider's current
# limits before any live send.
CHANNEL_ADAPTER_SPECS = {
    'email': {
        'article_type': 'email', 'text_max_chars': 100000,
        'media_types': ('image', 'audio', 'video', 'document'),
        'media_max_bytes': 10 * 1024 * 1024, 'window_hours': None,
        'supports_outbound': True, 'requires_consent': False,
        'id_prefix': 'email', 'template': False,
    },
    'messenger': {
        'article_type': 'facebook direct-message', 'text_max_chars': 2000,
        'media_types': ('image', 'audio', 'video', 'document'),
        'media_max_bytes': 25 * 1024 * 1024, 'window_hours': 24,
        'supports_outbound': True, 'requires_consent': False,
        'id_prefix': 'm_mid', 'template': False,
    },
    'instagram': {
        'article_type': 'instagram direct-message', 'text_max_chars': 1000,
        'media_types': ('image', 'video'),
        'media_max_bytes': 8 * 1024 * 1024, 'window_hours': 24,
        'supports_outbound': True, 'requires_consent': False,
        'id_prefix': 'ig_mid', 'template': False,
    },
    'telegram': {
        'article_type': 'telegram', 'text_max_chars': 4096,
        'media_types': ('image', 'audio', 'video', 'document', 'sticker'),
        'media_max_bytes': 20 * 1024 * 1024, 'window_hours': None,
        'supports_outbound': True, 'requires_consent': False,
        'id_prefix': 'tg', 'template': False,
    },
    'sms': {
        'article_type': 'sms', 'text_max_chars': 1600,
        'media_types': (),
        'media_max_bytes': 0, 'window_hours': None,
        'supports_outbound': True, 'requires_consent': True,
        'id_prefix': 'sm', 'template': False,
    },
    'facebook': {
        'article_type': 'facebook feed comment', 'text_max_chars': 2000,
        'media_types': ('image', 'video'),
        'media_max_bytes': 8 * 1024 * 1024, 'window_hours': None,
        'supports_outbound': True, 'requires_consent': False,
        'id_prefix': 'fb', 'template': False,
    },
    'phone': {
        'article_type': 'phone', 'text_max_chars': 4096,
        'media_types': (),
        'media_max_bytes': 0, 'window_hours': None,
        'supports_outbound': False, 'requires_consent': False,
        'id_prefix': 'call', 'template': False,
    },
    'webform': {
        'article_type': 'web', 'text_max_chars': 10000,
        'media_types': (),
        'media_max_bytes': 0, 'window_hours': None,
        'supports_outbound': False, 'requires_consent': False,
        'id_prefix': 'form', 'template': False,
    },
    # Increment 23: the five channels that were ``missing`` in the
    # registry. Same test-fake policy as the others; every limit is
    # adapter-own and needs live confirmation.
    'line': {
        'article_type': 'line message', 'text_max_chars': 5000,
        'media_types': ('image', 'video', 'audio', 'document'),
        'media_max_bytes': 10 * 1024 * 1024, 'window_hours': None,
        'supports_outbound': True, 'requires_consent': False,
        'id_prefix': 'line', 'template': False,
    },
    'wechat': {
        'article_type': 'wechat message', 'text_max_chars': 2048,
        'media_types': ('image', 'video', 'audio'),
        'media_max_bytes': 10 * 1024 * 1024, 'window_hours': 48,
        'supports_outbound': True, 'requires_consent': False,
        'id_prefix': 'wx', 'template': False,
    },
    'wecom': {
        'article_type': 'wecom message', 'text_max_chars': 2048,
        'media_types': ('image', 'video', 'document'),
        'media_max_bytes': 10 * 1024 * 1024, 'window_hours': None,
        'supports_outbound': True, 'requires_consent': False,
        'id_prefix': 'wecom', 'template': False,
    },
    'x': {
        'article_type': 'twitter direct-message', 'text_max_chars': 10000,
        'media_types': ('image', 'video'),
        'media_max_bytes': 5 * 1024 * 1024, 'window_hours': None,
        'supports_outbound': True, 'requires_consent': False,
        'id_prefix': 'x', 'template': False,
    },
    'discord': {
        'article_type': 'discord message', 'text_max_chars': 2000,
        'media_types': ('image', 'video', 'audio', 'document'),
        'media_max_bytes': 8 * 1024 * 1024, 'window_hours': None,
        'supports_outbound': True, 'requires_consent': False,
        'id_prefix': 'dc', 'template': False,
    },
}

# Inbound event types accepted per channel (normalized envelope).
INBOUND_TYPES = {
    'email': ('text',),
    'messenger': ('text', 'image', 'audio', 'video', 'document'),
    'instagram': ('text', 'image', 'video'),
    'telegram': ('text', 'image', 'audio', 'video', 'document', 'sticker'),
    'sms': ('text',),
    'facebook': ('text', 'image', 'video'),
    'phone': ('text',),  # call-log summary text
    'webform': ('text',),
    'line': ('text', 'image', 'video', 'audio', 'document'),
    'wechat': ('text', 'image', 'video', 'audio'),
    'wecom': ('text', 'image', 'video', 'document'),
    'x': ('text', 'image', 'video'),
    'discord': ('text', 'image', 'video', 'audio', 'document'),
}


class ChannelAdapterError(Exception):
    """Base error for channel adapter failures. Never auto-retried."""


class ChannelNotSupported(ChannelAdapterError):
    """The channel does not support this operation (e.g. outbound on an inbound-only channel)."""


class ChannelWindowExpired(ChannelAdapterError):
    """No customer message inside the channel messaging window."""


class ChannelCredentialsRevoked(ChannelAdapterError):
    """The provider rejected the credentials. Reconfiguration required."""


class ChannelRateLimited(ChannelAdapterError):
    def __init__(self, message, retry_after_seconds=None):
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class ChannelTimeout(ChannelAdapterError):
    """Ambiguous: the provider did not confirm. State is unknown."""


class ChannelScanGateError(ChannelAdapterError):
    """Media must pass the scan gate before dispatch or release."""


class ChannelConsentMissing(ChannelAdapterError):
    """No opt-in / STOP consent record exists for this recipient."""


class FakeTransport:
    """In-memory provider double for one channel. TEST ONLY.

    Every receipt is labelled ``transport: 'test-fake'``. It never
    contacts a provider. Behaviour flags let tests script revoked
    credentials, rate limiting and timeouts.
    """

    TRANSPORT = TEST_TRANSPORT

    def __init__(self, channel):
        self.channel = channel
        self.prefix = CHANNEL_ADAPTER_SPECS[channel]['id_prefix']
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
        if self.revoked:
            raise ChannelCredentialsRevoked('Provider credentials were revoked. Reconfigure the %s account before sending.' % self.channel)
        if self._fail_next is not None:
            error, self._fail_next = self._fail_next, None
            raise error
        if self._rate_limit_after is not None:
            retry_after, self._rate_limit_after = self._rate_limit_after, None
            raise ChannelRateLimited('Provider rate limit reached.', retry_after_seconds=retry_after)
        if self._timeout_next:
            self._timeout_next = False
            raise ChannelTimeout('The provider did not confirm this send. The outcome is unknown; do not resend automatically.')
        self._counter += 1
        provider_message_id = '%s.test-%d' % (self.prefix, self._counter)
        self.sent.append({**payload, 'provider_message_id': provider_message_id})
        return {'provider_message_id': provider_message_id, 'status': 'sent', 'transport': self.TRANSPORT}


def validate_channel_event(channel, event):
    """Validate a raw normalized provider event; return a normalized copy.

    The normalized envelope is ``{provider_message_id, from,
    type, body, media_id}``. Raises ValueError on any malformed event.
    Never invents a provider message id, a sender, or content.
    """
    if channel not in CHANNEL_ADAPTER_SPECS:
        raise ValueError('Unknown channel: %r.' % (channel,))
    if not isinstance(event, dict):
        raise ValueError('Channel event must be an object.')
    provider_message_id = event.get('provider_message_id')
    if not isinstance(provider_message_id, str) or not provider_message_id.strip():
        raise ValueError('Channel event needs a provider message id.')
    sender = event.get('from')
    if not isinstance(sender, str) or not sender.strip():
        raise ValueError('Channel event needs a sender.')
    kind = event.get('type')
    if kind not in INBOUND_TYPES[channel]:
        raise ValueError('Unsupported %s event type: %r.' % (channel, kind))
    body = event.get('body')
    spec = CHANNEL_ADAPTER_SPECS[channel]
    if kind == 'text':
        if not isinstance(body, str) or not body.strip() or len(body) > spec['text_max_chars']:
            raise ValueError('%s text must be 1-%d characters.' % (channel, spec['text_max_chars']))
    elif not isinstance(event.get('media_id'), str) or not event['media_id'].strip():
        raise ValueError('%s media event needs a provider media id.' % channel)
    return {
        'provider_message_id': provider_message_id.strip(),
        'from': sender.strip(), 'type': kind,
        'body': body if isinstance(body, str) else '',
        'media_id': event.get('media_id') if isinstance(event.get('media_id'), str) else None,
    }


class BaseChannelAdapter:
    """Send/receive policy for one channel over an injected transport.

    The adapter owns policy — messaging windows, identity mapping,
    repeat-delivery dedup, consent (SMS), private-note exclusion, scan
    gate — and the transport owns provider I/O. It never writes a
    native article itself: ``normalize_inbound`` returns the article
    payload for the caller to post through the authenticated desk path.

    The adapter is stateless across requests: ``last_inbound_at`` is
    an in-memory map for one process only. Durable window state lives
    in the conversation record (see ``im_hub.window_open_from``);
    callers that send on a windowed channel must seed
    ``last_inbound_at`` from the stored conversation before sending,
    or the window check will (correctly) refuse.
    """

    def __init__(self, channel, transport=None, identity_store=None, now=None):
        if channel not in CHANNEL_ADAPTER_SPECS:
            raise ValueError('No generic adapter for channel: %r.' % (channel,))
        self.channel = channel
        self.spec = CHANNEL_ADAPTER_SPECS[channel]
        self.transport = transport or FakeTransport(channel)
        self.identities = dict(identity_store or {})
        self.last_inbound_at = {}
        self.seen_provider_ids = set()
        self.outbox = []
        self.consented = set()
        self._now = now

    def _utcnow(self):
        return self._now or datetime.now(timezone.utc)

    def resolve_identity(self, sender):
        if sender in self.identities:
            return {'sender': sender, 'customer_id': self.identities[sender], 'new': False}
        return {'sender': sender, 'customer_id': None, 'new': True}

    def record_consent(self, recipient):
        """Record an opt-in for SMS. Consent is per recipient, explicit, and never inferred."""
        self.consented.add(recipient)

    def window_open(self, sender, now=None):
        window_hours = self.spec['window_hours']
        if window_hours is None:
            return True
        last = self.last_inbound_at.get(sender)
        if last is None:
            return False
        return (now or self._utcnow()) - last <= timedelta(hours=window_hours)

    def _check_sendable(self, recipient, *, internal=False, now=None):
        if not self.spec['supports_outbound']:
            raise ChannelNotSupported(
                '%s does not support outbound sends. Phone records call logs; web forms are inbound only.' % self.channel)
        if internal:
            raise ValueError('Private notes are never sent to %s.' % self.channel)
        if self.spec['requires_consent'] and recipient not in self.consented:
            raise ChannelConsentMissing(
                'No opt-in consent record exists for this recipient. Record consent before sending SMS.')
        if self.spec['window_hours'] is not None and not self.window_open(recipient, now):
            raise ChannelWindowExpired(
                'No customer message in the last %d hours on %s. Wait for the customer to message first.' % (
                    self.spec['window_hours'], self.channel))

    def send_text(self, recipient, body, *, internal=False, now=None):
        if not isinstance(body, str) or not body.strip() or len(body) > self.spec['text_max_chars']:
            raise ValueError('%s text must be 1-%d characters.' % (self.channel, self.spec['text_max_chars']))
        if not isinstance(recipient, str) or not recipient.strip():
            raise ValueError('%s send needs a recipient.' % self.channel)
        self._check_sendable(recipient.strip(), internal=internal, now=now)
        payload = {'to': recipient.strip(), 'type': 'text', 'body': body}
        try:
            receipt = self.transport.send(payload)
        except ChannelTimeout:
            self.outbox.append({**payload, 'provider_message_id': None, 'state': 'unknown',
                                'transport': getattr(self.transport, 'TRANSPORT', 'unknown')})
            raise
        record = {**payload, 'provider_message_id': receipt['provider_message_id'],
                  'state': 'transport_accepted', 'transport': receipt.get('transport', 'unknown')}
        self.outbox.append(record)
        return record

    def publish_post(self, text, *, in_reply_to=None):
        """Publish a public social post (Increment 23, ``social.py``).

        A public post is not a direct message: it has no recipient,
        so no messaging window and no consent record apply. The
        channel's own text ceiling is enforced as a backstop; the
        per-channel public-post limit (e.g. 280 characters for X) is
        enforced by the caller in ``social.py`` before this is called.
        Text only in this increment — a post with media needs the scan
        gate first and is not implemented yet. A timeout leaves the
        post ``unknown``; it is never republished automatically.
        """
        if not self.spec['supports_outbound']:
            raise ChannelNotSupported(
                '%s does not support outbound sends. Phone records call logs; web forms are inbound only.' % self.channel)
        if not isinstance(text, str) or not text.strip() or len(text) > self.spec['text_max_chars']:
            raise ValueError('%s post text must be 1-%d characters.' % (self.channel, self.spec['text_max_chars']))
        if in_reply_to is not None and (not isinstance(in_reply_to, str) or not in_reply_to.strip()):
            raise ValueError('A reply needs the provider id of the post it answers.')
        payload = {'type': 'text', 'body': text, 'visibility': 'public',
                   'in_reply_to': in_reply_to.strip() if isinstance(in_reply_to, str) else None}
        try:
            receipt = self.transport.send(payload)
        except ChannelTimeout:
            self.outbox.append({**payload, 'provider_message_id': None, 'state': 'unknown',
                                'transport': getattr(self.transport, 'TRANSPORT', 'unknown')})
            raise
        record = {**payload, 'provider_message_id': receipt['provider_message_id'],
                  'state': 'transport_accepted', 'transport': receipt.get('transport', 'unknown')}
        self.outbox.append(record)
        return record

    def send_media(self, recipient, media_type, filename, content, *, scanned, internal=False, now=None):
        if media_type not in self.spec['media_types']:
            raise ValueError('Unsupported %s media type: %r.' % (self.channel, media_type))
        if not safe_filename(filename):
            raise ValueError('Choose a file with a valid name.')
        if not isinstance(content, (bytes, bytearray)) or not content or len(content) > self.spec['media_max_bytes']:
            raise ValueError('%s media must be nonempty and at most %d bytes.' % (self.channel, self.spec['media_max_bytes']))
        if scanned is not True:
            raise ChannelScanGateError('Media must pass the scan gate before dispatch.')
        if not isinstance(recipient, str) or not recipient.strip():
            raise ValueError('%s send needs a recipient.' % self.channel)
        self._check_sendable(recipient.strip(), internal=internal, now=now)
        payload = {'to': recipient.strip(), 'type': media_type, 'filename': filename, 'size': len(content)}
        try:
            receipt = self.transport.send(payload)
        except ChannelTimeout:
            self.outbox.append({**payload, 'provider_message_id': None, 'state': 'unknown',
                                'transport': getattr(self.transport, 'TRANSPORT', 'unknown')})
            raise
        record = {**payload, 'provider_message_id': receipt['provider_message_id'],
                  'state': 'transport_accepted', 'transport': receipt.get('transport', 'unknown')}
        self.outbox.append(record)
        return record

    def normalize_inbound(self, event, now=None, *, media_decision=None):
        """Normalize one inbound provider event to a native-article payload.

        Repeat delivery returns ``{'duplicate': True, ...}``. Media
        events need a passing scan decision or raise
        ``ChannelScanGateError`` and produce no article. Inbound events
        never produce a private note.
        """
        normalized = validate_channel_event(self.channel, event)
        if normalized['type'] != 'text':
            if not isinstance(media_decision, dict) or media_decision.get('allowed') is not True:
                raise ChannelScanGateError('Inbound %s media must pass the scan gate before release.' % self.channel)
        provider_message_id = normalized['provider_message_id']
        if provider_message_id in self.seen_provider_ids:
            return {'duplicate': True, 'provider_message_id': provider_message_id}
        self.seen_provider_ids.add(provider_message_id)
        moment = now or self._utcnow()
        self.last_inbound_at[normalized['from']] = moment
        identity = self.resolve_identity(normalized['from'])
        article = {'type': self.spec['article_type'], 'sender': 'Customer', 'internal': False,
                   'body': normalized['body'],
                   'media_type': normalized['type'] if normalized['type'] != 'text' else None,
                   'media_id': normalized['media_id']}
        return {'duplicate': False, 'provider_message_id': provider_message_id,
                'sender': normalized['from'], 'customer_id': identity['customer_id'],
                'identity_new': identity['new'], 'article': article}

    def apply_receipt(self, provider_message_id, provider_status, current_state='queued'):
        return reconcile_delivery(current_state, {
            'kind': 'provider_receipt', 'provider_status': provider_status,
            'provider_message_id': provider_message_id})


def make_adapter(channel, transport=None, **kwargs):
    """Build the adapter for a channel.

    WhatsApp returns its Phase 2 ``WhatsAppAdapter``; every other
    adapter channel returns ``BaseChannelAdapter`` on a
    ``FakeTransport`` unless a transport is injected. Raises
    ValueError for channels with no adapter (gmail, outlook, livechat,
    widget). Since Increment 23 there is no channel left without an
    adapter: LINE, WeChat, WeCom, X and Discord are test-transport
    adapters too.
    """
    if channel not in ADAPTER_CHANNELS:
        raise ValueError('No bridge adapter exists for channel: %r.' % (channel,))
    if channel == 'whatsapp':
        return WhatsAppAdapter(transport or FakeWhatsAppTransport(), **kwargs)
    return BaseChannelAdapter(channel, transport=transport, **kwargs)
