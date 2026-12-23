"""Interpret native email attempts without claiming recipient delivery.

Unified delivery states (Phase 2): ``queued`` -> ``transport_accepted`` ->
``delivered`` / ``failed`` / ``read``. A state is only ever advanced by
provider evidence (a receipt carrying a provider message id). ``delivered``
and ``read`` are never asserted from a local send, a queue acknowledgement,
or a transport acceptance. An ambiguous send (timeout / dropped
connection) lands on ``unknown`` and is never retried automatically.
"""
from datetime import datetime


# Canonical delivery states. Email's historical wire values
# (``transport_accepted`` / ``attempt_failed`` / ``unconfirmed``) are kept
# by email_delivery() for backward compatibility; channel_delivery() maps
# every channel onto this vocabulary.
DELIVERY_STATES = ('queued', 'transport_accepted', 'delivered', 'read', 'failed', 'unknown')
# States a provider receipt may assert. Only these transitions need a
# provider message id; anything else is not provider evidence.
RECEIPT_STATES = ('delivered', 'read', 'failed')


def reconcile_delivery(current, event):
    """Advance a delivery state from provider evidence only.

    ``current`` is a canonical state (or an email legacy value, mapped:
    ``attempt_failed`` -> ``failed``, ``unconfirmed`` -> ``unknown``).
    ``event`` is a dict with ``kind`` and, for receipts, ``provider_status``
    and ``provider_message_id``. Returns the new state.

    Rules: no ``delivered``/``read``/``failed`` without a provider message
    id; ``delivered`` may advance to ``read``; ``read`` and ``failed`` are
    terminal; nothing moves backwards; an ambiguous timeout yields
    ``unknown`` and never triggers a retry.
    """
    legacy = {'attempt_failed': 'failed', 'unconfirmed': 'unknown'}
    state = legacy.get(current, current)
    if state not in DELIVERY_STATES:
        state = 'unknown'
    if not isinstance(event, dict):
        return state
    kind = event.get('kind')
    if kind == 'queued':
        return state if state != 'unknown' else 'queued'
    if kind == 'transport_accepted':
        return 'transport_accepted' if state in ('queued', 'unknown') else state
    if kind == 'provider_receipt':
        provider_status = event.get('provider_status')
        provider_message_id = event.get('provider_message_id')
        if provider_status not in RECEIPT_STATES:
            return state
        if not isinstance(provider_message_id, str) or not provider_message_id.strip():
            # A receipt without a provider message id is not evidence.
            return state
        if provider_status == 'read':
            return 'read' if state in ('queued', 'transport_accepted', 'delivered', 'read') else state
        if provider_status == 'delivered':
            return 'delivered' if state in ('queued', 'transport_accepted', 'delivered') else state
        return 'failed' if state in ('queued', 'transport_accepted', 'failed') else state
    if kind == 'timeout':
        # Ambiguous: the send may or may not have happened. Never claim a
        # state, never retry automatically; an operator checks the provider.
        return 'unknown' if state in ('queued', 'transport_accepted') else state
    if kind == 'send_failed':
        return 'failed' if state in ('queued', 'transport_accepted') else state
    return state


def channel_delivery(article):
    """Unified delivery for one native article, from provider evidence only.

    Email keeps its native attempt reading (see email_delivery). WhatsApp
    reads ``preferences.whatsapp_delivery_status`` plus
    ``preferences.whatsapp_provider_message_id`` — both are written only
    from a provider receipt by the channel adapter, so a ``delivered``
    or ``read`` value here always traces to provider evidence. Private
    notes and inbound articles have no delivery state (None).

    Increment 12: the same provider-preference rule covers every
    generic channel adapter (messenger, telegram, sms, facebook,
    instagram), keyed on the native article type. A status without a
    provider message id is never evidence.

    Increment 23: the same rule now covers the five new adapters
    (LINE, WeChat, WeCom, X, Discord) — see
    ``_GENERIC_ARTICLE_PROVIDERS``.
    """
    if not isinstance(article, dict) or article.get('internal') is not False:
        return None
    if article.get('sender') not in ('Agent', 'System'):
        return None
    article_type = article.get('type')
    if article_type == 'email':
        value = email_delivery(article)
        if value is None:
            return None
        return {'status': value['status'], 'attempts': value['attempts'], 'updated_at': value['updated_at']}
    if article_type == 'whatsapp message':
        return _provider_delivery(article, 'whatsapp')
    generic_provider = _GENERIC_ARTICLE_PROVIDERS.get(article_type)
    if generic_provider is not None:
        return _provider_delivery(article, generic_provider)
    return None


# Native article type -> provider key used in article preferences.
_GENERIC_ARTICLE_PROVIDERS = {
    'facebook direct-message': 'messenger',
    'facebook feed comment': 'facebook',
    'facebook feed post': 'facebook',
    'instagram direct-message': 'instagram',
    'telegram': 'telegram',
    'telegram personal-message': 'telegram',
    'api message': 'api',
    'sms': 'sms',
    # Increment 23: the five new test-transport adapters.
    'line message': 'line',
    'wechat message': 'wechat',
    'wecom message': 'wecom',
    'twitter direct-message': 'x',
    'twitter status': 'x',
    'discord message': 'discord',
}


def _provider_delivery(article, provider):
    """Delivery for one provider article, from receipt evidence only."""
    preferences = article.get('preferences')
    if not isinstance(preferences, dict):
        preferences = {}
    status = preferences.get('%s_delivery_status' % provider)
    provider_message_id = preferences.get('%s_provider_message_id' % provider)
    mapped = {'queued': 'queued', 'sent': 'transport_accepted', 'delivered': 'delivered',
              'read': 'read', 'failed': 'failed'}.get(status)
    if mapped in ('delivered', 'read', 'failed') and (not isinstance(provider_message_id, str) or not provider_message_id.strip()):
        # Provider status without a provider message id is not evidence.
        mapped = None
    if mapped is None:
        return {'status': 'unknown', 'attempts': None, 'updated_at': None}
    return {'status': mapped, 'attempts': None, 'updated_at': None,
            'provider_message_id': provider_message_id if isinstance(provider_message_id, str) else None}


def retry_decision(current_state, failure_kind, retry_after_seconds=None):
    """What happens after a failed or ambiguous outbound send.

    The bridge NEVER automatically retries an outbound customer
    message. ``failure_kind`` is one of ``timeout`` (ambiguous: the
    provider did not confirm), ``send_failed`` (the provider
    definitively refused), ``rate_limited`` (provider throttling) or
    ``not_sent`` (the item never left the outbox). Every case returns
    ``auto_retry: False``; a human operator reviews the provider
    receipt (or its absence) and decides whether a deliberate,
    separately confirmed resend is safe. Re-sending an ambiguous
    message risks a duplicate delivery to the customer.
    """
    if failure_kind not in ('timeout', 'send_failed', 'rate_limited', 'not_sent'):
        raise ValueError('Unknown failure kind: %r.' % (failure_kind,))
    if failure_kind == 'not_sent':
        return {'auto_retry': False, 'action': 'send_once',
                'reason': 'This item never left the outbox. It may be sent once by the operator; after an attempt it is never re-sent automatically.'}
    if failure_kind == 'timeout':
        return {'auto_retry': False, 'action': 'operator_review',
                'reason': 'Ambiguous send: the provider did not confirm. The message may already have been delivered; check the provider before any resend.'}
    if failure_kind == 'rate_limited':
        return {'auto_retry': False, 'action': 'operator_review',
                'reason': 'Provider rate limit reached. Do not retry automatically; wait out the provider window and let an operator resend.',
                'retry_after_seconds': retry_after_seconds}
    return {'auto_retry': False, 'action': 'operator_review',
            'reason': 'The provider definitively refused this send. Fix the cause (recipient, template, credentials) before any deliberate resend.'}


def email_delivery(article):
    if article.get('type') != 'email' or article.get('sender') not in ('Agent', 'System') or article.get('internal') is not False:
        return None
    preferences = article.get('preferences')
    if not isinstance(preferences, dict):
        preferences = {}
    if preferences.get('imported'):
        return None  # history copied from another help desk: it was sent there, not from here
    native = preferences.get('delivery_status')
    status = 'transport_accepted' if native == 'success' else 'attempt_failed' if native == 'fail' else 'unconfirmed'
    attempts = preferences.get('delivery_retry')
    if type(attempts) is not int or not 0 <= attempts <= 1000000:
        attempts = None
    updated = preferences.get('delivery_status_date')
    try:
        if not isinstance(updated, str) or datetime.fromisoformat(updated.replace('Z', '+00:00')).tzinfo is None:
            updated = None
    except ValueError:
        updated = None
    # Raw SMTP/provider error strings can include configuration details. Keep
    # them out of the agent payload; administrators inspect native diagnostics.
    return {'status': status, 'attempts': attempts, 'updated_at': updated}
