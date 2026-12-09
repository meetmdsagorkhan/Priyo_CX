"""Instant-messaging hub (Increment 23).

One "All Conversations" view for WhatsApp, Telegram, LINE, WeChat,
WeCom, Business Messaging, Messenger and Instagram — Zoho Desk's IM
module is the capability reference (audit §14: one platform for those
channels, "All Conversations"). Zoho's "Business Messaging" is not a
separate channel here: it is Meta's umbrella name for business
messaging on Messenger, Instagram and WhatsApp, which are already
listed. The hub is Priyo's own design, and it is a panel inside the
unified TicketDesk, not a second inbox: conversations that become
tickets live in the normal ticket queue, and the hub shows the
pre-ticket IM conversations plus their channel state.

Everything here runs on the test transport only. A reply only sends
while its channel is ``connected_test`` (see
``connections.require_test_connected``). Delivery advances only from
a provider receipt carrying a provider message id
(``delivery.reconcile_delivery``); an ambiguous send lands on
``unknown`` and is never retried automatically
(``delivery.retry_decision``). Inbound media is quarantined by the
generic webhook receiver, never released unscanned.

Messaging windows: the adapter is stateless across requests, so the
durable window clock is the conversation record itself
(``last_customer_at``). Before sending on a windowed channel the
adapter is seeded from the stored conversation
(``window_open_from``); a reply with no customer message inside the
window is refused, never sent as if the window were open.

Records (``WorkspaceRecord``):

* ``im_conversations`` — id ``imconv-<hex>``; ``{channel, sender,
  state, key, last_customer_at, last_activity_at,
  agent_last_seen_at}``. ``key`` is the stable
  ``channel + sender`` fingerprint; ``sender`` is the provider
  handle, not a customer id — linking an IM sender to a customer
  record is not implemented yet.
* ``im_messages`` — id ``immsg-<hex>``; ``{conversation_id, channel,
  direction, body, provider_message_id, state}``. Inbound messages
  carry state ``received``; outbound messages carry the delivery
  state (``queued`` / ``transport_accepted`` / ``delivered`` /
  ``read`` / ``failed`` / ``unknown``).

Live ingress: the generic webhook receiver (``webhooks.py``) verifies
signatures and quarantines media; the test seam for inbound traffic
is ``POST /cx/im/ingest`` with the normalized envelope. A live
provider-to-envelope translator is still missing and is part of live
qualification.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select

from .channel_adapter import (
    WhatsAppTimeout,
    WhatsAppWindowExpired,
    validate_whatsapp_event,
)
from .channel_adapters import (
    ChannelTimeout,
    ChannelWindowExpired,
    make_adapter,
    validate_channel_event,
)
from .channel_registry import CHANNELS, IM_CHANNELS
from .connections import connection_view, load_connections, require_test_connected
from .db import WorkspaceRecord
from .delivery import reconcile_delivery, retry_decision
from .domain import StrictModel
from .native import identity, manager, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/im')

CONVERSATION_KIND = 'im_conversations'
MESSAGE_KIND = 'im_messages'
RECEIPT_STATUSES = ('delivered', 'read', 'failed')


def conversation_key(channel, sender):
    """Stable fingerprint for one (channel, sender) conversation."""
    return hashlib.sha256(('im:%s:%s' % (channel, sender)).encode()).hexdigest()[:32]


def window_open_from(last_customer_at, window_hours, now=None):
    """Is the messaging window open, from the stored last-customer time?

    ``window_hours`` None means the channel has no window. A missing
    last-customer time means no customer message has been recorded,
    so the window is closed. Pure, so tests can assert it without a
    database.
    """
    if window_hours is None:
        return True
    if last_customer_at is None:
        return False
    moment = now or datetime.now(timezone.utc)
    if last_customer_at.tzinfo is None:
        last_customer_at = last_customer_at.replace(tzinfo=timezone.utc)
    return moment - last_customer_at <= timedelta(hours=window_hours)


def _ts(value):
    return timestamp(value).isoformat().replace('+00:00', 'Z')


def _parse_ts(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


def conversation_view(row, messages=()):
    data = dict(row.data)
    last = None
    unread = 0
    seen_at = _parse_ts(data.get('agent_last_seen_at'))
    for message in messages:
        mdata = dict(message.data)
        # created_at is aware when the row was just inserted in this
        # session and naive when read back from SQLite; normalise
        # through timestamp() before comparing (see
        # _conversation_messages). seen_at is already aware.
        if last is None or timestamp(message.created_at) > timestamp(last.created_at):
            last = message
        if (mdata.get('direction') == 'inbound'
                and (seen_at is None or timestamp(message.created_at) > seen_at)):
            unread += 1
    return {
        'id': row.id, 'channel': data['channel'], 'sender': data['sender'],
        'state': data['state'], 'key': data['key'],
        'last_customer_at': data.get('last_customer_at'),
        'last_activity_at': data.get('last_activity_at'),
        'unread': unread,
        'last_message': message_view(last) if last is not None else None,
        'created_at': _ts(row.created_at), 'updated_at': _ts(row.updated_at),
    }


def message_view(row):
    if row is None:
        return None
    data = dict(row.data)
    return {
        'id': row.id, 'conversation_id': data['conversation_id'],
        'channel': data['channel'], 'direction': data['direction'],
        'body': data['body'],
        'provider_message_id': data.get('provider_message_id'),
        'state': data['state'],
        'uncertain': data.get('state') == 'unknown',
        'created_at': _ts(row.created_at),
    }


class ConversationOpen(StrictModel):
    # Channel names are 1+ characters: 'x' is a single character.
    channel: str = Field(min_length=1, max_length=40)
    sender: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=10000)


class MessageSend(StrictModel):
    body: str = Field(min_length=1, max_length=10000)


class ReceiptIn(StrictModel):
    provider_message_id: str = Field(min_length=1, max_length=200)
    provider_status: str = Field(pattern='^(delivered|read|failed)$')


class IngestEvent(StrictModel):
    channel: str = Field(min_length=1, max_length=40)
    provider_message_id: str = Field(min_length=1, max_length=200)
    from_handle: str = Field(min_length=1, max_length=200)
    type: str = Field(default='text', pattern='^text$')
    body: str = Field(min_length=1, max_length=10000)


def _get_conversation(db, conversation_id):
    row = db.get(WorkspaceRecord, conversation_id)
    if row is None or row.kind != CONVERSATION_KIND:
        raise HTTPException(404, 'IM conversation not found.')
    return row


def _conversation_messages(db, conversation_id):
    rows = list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == MESSAGE_KIND)))
    rows = [row for row in rows if row.data.get('conversation_id') == conversation_id]
    # SQLite drops timezone metadata, so rows read back from the
    # database are naive while a row just inserted in this session is
    # still aware. Normalise through timestamp() (stored values are
    # UTC) or the sort throws TypeError once a conversation holds
    # messages from more than one request.
    rows.sort(key=lambda row: timestamp(row.created_at))
    return rows


def _find_by_key(db, key):
    rows = list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == CONVERSATION_KIND)))
    for row in rows:
        if row.data.get('key') == key:
            return row
    return None


def _touch_conversation(db, row, now, last_customer_at=None):
    data = dict(row.data)
    data['last_activity_at'] = now.isoformat().replace('+00:00', 'Z')
    if last_customer_at is not None:
        data['last_customer_at'] = last_customer_at.isoformat().replace('+00:00', 'Z')
    row.data = data
    return row


def _store_message(db, conversation_id, channel, direction, body, provider_message_id, state, author_id):
    row = WorkspaceRecord(
        id='immsg-' + secrets.token_hex(8), kind=MESSAGE_KIND, group_id=0,
        ticket_id=None, author_id=author_id,
        data={'conversation_id': conversation_id, 'channel': channel,
              'direction': direction, 'body': body,
              'provider_message_id': provider_message_id, 'state': state})
    db.add(row)
    return row


@router.get('/channels')
def im_channels(request: Request, user=Depends(identity)):
    """Every IM hub channel with its registry entry and connection state."""
    with request.app.state.sessions() as db:
        stored = load_connections(db)
    items = []
    for channel in sorted(IM_CHANNELS):
        entry = CHANNELS[channel]
        items.append({
            'channel': channel, 'label': entry['label'],
            'implementation': entry['implementation'],
            'transport': entry['transport'],
            'window_hours': entry['window_hours'],
            'signature': entry['signature'],
            'connection': connection_view(channel, stored.get(channel)),
            'user_supply': list(entry['user_supply']),
        })
    return {'items': items, 'transport': 'test-fake',
            'note': 'Business Messaging is Meta\'s umbrella name for business messaging on Messenger, Instagram and WhatsApp; it is not a separate channel. No IM channel is live-connected.'}


@router.get('/conversations')
def list_conversations(request: Request, channel: str | None = None,
                       state: str | None = None, q: str | None = None,
                       limit: int = 50, user=Depends(identity)):
    """All Conversations: the unified IM list, newest activity first."""
    if limit < 1 or limit > 100:
        raise HTTPException(422, 'Use a limit between 1 and 100.')
    if channel is not None and channel not in IM_CHANNELS:
        raise HTTPException(422, 'Not an IM channel: %s.' % channel)
    if state is not None and state not in ('open', 'closed'):
        raise HTTPException(422, 'State must be open or closed.')
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == CONVERSATION_KIND)))
        messages = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == MESSAGE_KIND)))
    items = rows
    if channel is not None:
        items = [row for row in items if row.data.get('channel') == channel]
    if state is not None:
        items = [row for row in items if row.data.get('state') == state]
    if q:
        needle = q.strip().lower()
        items = [row for row in items if needle in (row.data.get('sender') or '').lower()]
    items.sort(key=lambda row: row.data.get('last_activity_at') or '', reverse=True)
    by_conversation = {}
    for message in messages:
        by_conversation.setdefault(message.data.get('conversation_id'), []).append(message)
    return {'items': [conversation_view(row, by_conversation.get(row.id, ()))
                      for row in items[:limit]],
            'transport': 'test-fake',
            'note': 'Pre-ticket IM conversations. A conversation that becomes a ticket moves into the normal ticket queue.'}


@router.get('/conversations/{conversation_id}')
def get_conversation(conversation_id: str, request: Request, limit: int = 100, user=Depends(identity)):
    if limit < 1 or limit > 200:
        raise HTTPException(422, 'Use a limit between 1 and 200.')
    with request.app.state.sessions() as db:
        row = _get_conversation(db, conversation_id)
        messages = _conversation_messages(db, conversation_id)
    return {'conversation': conversation_view(row, messages),
            'messages': [message_view(m) for m in messages[-limit:]]}


@router.post('/conversations', status_code=201, dependencies=[Depends(identity), Depends(mutation)])
def open_conversation(payload: ConversationOpen, request: Request, user=Depends(identity)):
    if payload.channel not in IM_CHANNELS:
        raise HTTPException(422, 'Not an IM channel: %s.' % payload.channel)
    with request.app.state.sessions() as db:
        try:
            require_test_connected(db, payload.channel)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        existing = _find_by_key(db, conversation_key(payload.channel, payload.sender))
        if existing is not None and dict(existing.data).get('state') == 'open':
            raise HTTPException(409, 'An open conversation with this sender already exists on %s.' % payload.channel)
    adapter = make_adapter(payload.channel)
    try:
        receipt = adapter.send_text(payload.sender, payload.body)
    except (ChannelWindowExpired, WhatsAppWindowExpired) as error:
        raise HTTPException(422, str(error)) from None
    except (ChannelTimeout, WhatsAppTimeout):
        # Ambiguous first send: no conversation is opened, so there is
        # nothing to reconcile against. The operator checks the
        # provider before trying again; nothing is auto-retried.
        raise HTTPException(202, 'The first message was not confirmed. Check the provider before trying again; it will not be resent automatically.') from None
    now = datetime.now(timezone.utc)
    with request.app.state.sessions() as db:
        row = WorkspaceRecord(
            id='imconv-' + secrets.token_hex(8), kind=CONVERSATION_KIND, group_id=0,
            ticket_id=None, author_id=user.id,
            data={'channel': payload.channel, 'sender': payload.sender,
                  'state': 'open', 'key': conversation_key(payload.channel, payload.sender),
                  'last_customer_at': None,
                  'last_activity_at': now.isoformat().replace('+00:00', 'Z'),
                  'agent_last_seen_at': now.isoformat().replace('+00:00', 'Z')})
        db.add(row)
        db.flush()
        message = _store_message(db, row.id, payload.channel, 'outbound', payload.body,
                                 receipt['provider_message_id'], 'transport_accepted', user.id)
        db.commit()
    return {'conversation': conversation_view(row, [message]),
            'messages': [message_view(message)]}


@router.post('/conversations/{conversation_id}/messages', status_code=201, dependencies=[Depends(identity), Depends(mutation)])
def send_message(conversation_id: str, payload: MessageSend, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = _get_conversation(db, conversation_id)
        data = dict(row.data)
        if data.get('state') != 'open':
            raise HTTPException(409, 'This conversation is closed. Reopen it by recording a new inbound message first.')
        try:
            require_test_connected(db, data['channel'])
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
    adapter = make_adapter(data['channel'])
    # Seed the window clock from the stored conversation: the adapter
    # is stateless across requests and its in-memory map is empty.
    # Fail closed: only a parseable stored time seeds the window. A
    # missing or unparseable time leaves the window closed, so a
    # windowed channel refuses rather than sending as if it were open.
    last_customer = _parse_ts(data.get('last_customer_at'))
    if last_customer is not None:
        adapter.last_inbound_at[data['sender']] = last_customer
    try:
        receipt = adapter.send_text(data['sender'], payload.body)
    except (ChannelWindowExpired, WhatsAppWindowExpired) as error:
        raise HTTPException(422, str(error)) from None
    except (ChannelTimeout, WhatsAppTimeout):
        now = datetime.now(timezone.utc)
        with request.app.state.sessions() as db:
            row = _get_conversation(db, conversation_id)
            message = _store_message(db, row.id, data['channel'], 'outbound', payload.body,
                                     None, 'unknown', user.id)
            _touch_conversation(db, row, now)
            db.commit()
        return {**message_view(message), 'uncertain': True,
                'notice': 'The message was not confirmed. Check the provider conversation before sending again; it will not be resent automatically.'}
    now = datetime.now(timezone.utc)
    with request.app.state.sessions() as db:
        row = _get_conversation(db, conversation_id)
        message = _store_message(db, row.id, data['channel'], 'outbound', payload.body,
                                 receipt['provider_message_id'], 'transport_accepted', user.id)
        _touch_conversation(db, row, now)
        db.commit()
    return message_view(message)


@router.post('/conversations/{conversation_id}/receipts', dependencies=[Depends(identity), Depends(mutation)])
def apply_receipt(conversation_id: str, payload: ReceiptIn, request: Request, user=Depends(identity)):
    """Advance one outbound message from a provider receipt only.

    A receipt without a provider message id, or for a message this
    hub never sent, changes nothing. A failed receipt never triggers
    an automatic retry — ``retry_decision`` says what the operator
    may do instead.
    """
    with request.app.state.sessions() as db:
        row = _get_conversation(db, conversation_id)
        messages = _conversation_messages(db, conversation_id)
        target = None
        for message in messages:
            if (message.data.get('direction') == 'outbound'
                    and message.data.get('provider_message_id') == payload.provider_message_id):
                target = message
                break
        if target is None:
            raise HTTPException(404, 'No outbound message with that provider id in this conversation.')
        current = dict(target.data).get('state', 'queued')
        new_state = reconcile_delivery(current, {
            'kind': 'provider_receipt', 'provider_status': payload.provider_status,
            'provider_message_id': payload.provider_message_id})
        data = dict(target.data)
        data['state'] = new_state
        target.data = data
        db.commit()
    result = {'message': message_view(target), 'delivery': new_state, 'auto_retry': False}
    if new_state == 'failed':
        result['retry'] = retry_decision(current, 'send_failed')
    return result


@router.post('/conversations/{conversation_id}/read', dependencies=[Depends(identity), Depends(mutation)])
def mark_read(conversation_id: str, request: Request, user=Depends(identity)):
    now = datetime.now(timezone.utc)
    with request.app.state.sessions() as db:
        row = _get_conversation(db, conversation_id)
        data = dict(row.data)
        data['agent_last_seen_at'] = now.isoformat().replace('+00:00', 'Z')
        row.data = data
        db.commit()
        messages = _conversation_messages(db, conversation_id)
    return conversation_view(row, messages)


@router.post('/conversations/{conversation_id}/close', dependencies=[Depends(identity), Depends(mutation)])
def close_conversation(conversation_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = _get_conversation(db, conversation_id)
        data = dict(row.data)
        data['state'] = 'closed'
        row.data = data
        db.commit()
        messages = _conversation_messages(db, conversation_id)
    return conversation_view(row, messages)


@router.post('/ingest', status_code=201, dependencies=[Depends(manager), Depends(mutation)])
def ingest_event(payload: IngestEvent, request: Request, user=Depends(manager)):
    """Test-only ingest of one normalized inbound IM event.

    Accepts the same normalized envelope as the webhook receiver and
    appends it to the matching (channel, sender) conversation,
    creating the conversation when it does not exist. Text only:
    media events must arrive through the webhook receiver, which
    quarantines unscanned media. A repeat delivery of the same
    provider message id returns a duplicate marker and stores nothing
    twice. An inbound message on a closed conversation reopens it.
    """
    if payload.channel not in IM_CHANNELS:
        raise HTTPException(422, 'Not an IM channel: %s.' % payload.channel)
    # WhatsApp keeps its own adapter and validator (Phase 2): its
    # events carry `from_phone`, not `from`. Every other IM channel
    # shares the generic validator. The normalized envelope below is
    # the same shape for both, so the rest of this endpoint is shared.
    if payload.channel == 'whatsapp':
        adapter_event = {'provider_message_id': payload.provider_message_id,
                         'from_phone': payload.from_handle, 'type': payload.type,
                         'body': payload.body, 'media_id': None}
        try:
            validated = validate_whatsapp_event(adapter_event)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        normalized = {'provider_message_id': validated['provider_message_id'],
                      'from': validated['from_phone'], 'type': validated['type'],
                      'body': validated['body'], 'media_id': validated['media_id']}
    else:
        adapter_event = {'provider_message_id': payload.provider_message_id,
                         'from': payload.from_handle, 'type': payload.type,
                         'body': payload.body, 'media_id': None}
        try:
            normalized = validate_channel_event(payload.channel, adapter_event)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
    now = datetime.now(timezone.utc)
    with request.app.state.sessions() as db:
        try:
            require_test_connected(db, payload.channel)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        key = conversation_key(payload.channel, normalized['from'])
        row = _find_by_key(db, key)
        if row is not None:
            for message in _conversation_messages(db, row.id):
                if message.data.get('provider_message_id') == normalized['provider_message_id']:
                    return {'accepted': False, 'duplicate': True, 'transport': 'test-fake',
                            'provider_message_id': normalized['provider_message_id']}
        adapter = make_adapter(payload.channel)
        result = adapter.normalize_inbound(adapter_event, now=now)
        if result['duplicate']:
            return {'accepted': False, 'duplicate': True, 'transport': 'test-fake',
                    'provider_message_id': normalized['provider_message_id']}
        if row is None:
            row = WorkspaceRecord(
                id='imconv-' + secrets.token_hex(8), kind=CONVERSATION_KIND, group_id=0,
                ticket_id=None, author_id=user.id,
                data={'channel': payload.channel, 'sender': normalized['from'],
                      'state': 'open', 'key': key,
                      'last_customer_at': now.isoformat().replace('+00:00', 'Z'),
                      'last_activity_at': now.isoformat().replace('+00:00', 'Z'),
                      'agent_last_seen_at': None})
            db.add(row)
            db.flush()
        data = dict(row.data)
        data['state'] = 'open'
        row.data = data
        _touch_conversation(db, row, now, last_customer_at=now)
        message = _store_message(db, row.id, payload.channel, 'inbound', normalized['body'],
                                 normalized['provider_message_id'], 'received', user.id)
        db.commit()
        messages = _conversation_messages(db, row.id)
    return {'accepted': True, 'duplicate': False, 'transport': 'test-fake',
            'provider_message_id': normalized['provider_message_id'],
            'conversation': conversation_view(row, messages),
            'message': message_view(message)}
