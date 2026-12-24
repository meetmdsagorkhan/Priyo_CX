"""Social brand management (Increment 23).

Priyo's own social module — brands, linked social accounts, keyword
capture, brand streams, public posts, replies and conversion of a
social post into a ticket. Zoho Desk's Social module is the
capability reference (audit §13: brands, link accounts, keyword
capture, create posts, reply to posts, convert tickets); the wording,
flow and screens here are Priyo's own.

Everything here runs on the test transport only. A brand account may
only link while its channel is ``connected_test`` (see
``connections.require_test_connected``); a post or reply only sends
through a test-fake adapter. No provider is contacted, no live
account is linked, and no live qualification exists. A live link
request lands on ``pending_live`` in the connection manager and is
refused here.

Records (``WorkspaceRecord``):

* ``social_brands`` — id ``brand-<hex>``; ``{name, channels,
  keywords, status}``. Keywords live on the brand.
* ``social_accounts`` — id ``socacct-<hex>``; ``{brand_id, channel,
  account_label, secret_ref, webhook_configured, status}``. One linked
  account per (brand, channel). ``secret_ref`` is a secret-store name,
  never a value.
* ``social_posts`` — id ``socpost-<hex>``; ``{brand_id, channel,
  author_handle, text, provider_message_id, kind, parent_provider_id,
  matched_keywords, origin, delivery_state}``. ``kind`` is ``post``
  (agent-published), ``reply`` (agent reply to a post) or ``inbound``
  (captured from an inbound event).
* ``social_conversions`` — id ``socconv-<hex>``; ``{brand_id,
  post_id, group_id, ticket_title, ticket_body, status}``. A
  conversion does NOT create a ticket: it prepares the ticket payload
  and the agent finishes it in the normal new-ticket form, which
  owns the receipt and the uncertain-submission recovery. Converting
  the same post twice returns the first conversion; it never
  overwrites the agent's in-progress new-ticket draft.

Keyword capture: inbound items are matched against the brand's
keywords in memory (``keyword_matches``). Live provider polling /
streaming does not exist; the test seam is ``POST .../ingest`` and,
for real webhooks, the generic receiver in ``webhooks.py`` — a live
provider-to-envelope translator is still missing and is part of live
qualification.
"""
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, field_validator
from sqlalchemy import select

from .channel_adapters import ChannelTimeout, make_adapter, validate_channel_event
from .channel_registry import CHANNELS, SOCIAL_CHANNELS
from .connections import SECRET_REF_PATTERN, require_test_connected
from .db import WorkspaceRecord
from .domain import StrictModel
from .native import identity, manager, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/social')

BRAND_KIND = 'social_brands'
ACCOUNT_KIND = 'social_accounts'
POST_KIND = 'social_posts'
CONVERSION_KIND = 'social_conversions'

MAX_KEYWORDS = 10
MAX_KEYWORD_CHARS = 80

# Public-post text ceilings per social channel, enforced here before
# the adapter's own (direct-message) ceiling. Adapter-own limits;
# live qualification must confirm each against the provider.
SOCIAL_POST_LIMITS = {'facebook': 5000, 'x': 280, 'instagram': 2200}


def normalize_keyword(keyword):
    """Normalize one keyword: trimmed, lower-cased, 2-80 chars."""
    if not isinstance(keyword, str):
        raise ValueError('Keywords must be text.')
    cleaned = keyword.strip().lower()
    if len(cleaned) < 2 or len(cleaned) > MAX_KEYWORD_CHARS:
        raise ValueError('Each keyword must be 2-%d characters.' % MAX_KEYWORD_CHARS)
    return cleaned


def normalize_keywords(keywords):
    """Normalize a keyword list: cleaned, de-duplicated, at most 10."""
    if not isinstance(keywords, list) or len(keywords) > MAX_KEYWORDS:
        raise ValueError('Give at most %d keywords.' % MAX_KEYWORDS)
    seen = []
    for keyword in keywords:
        cleaned = normalize_keyword(keyword)
        if cleaned not in seen:
            seen.append(cleaned)
    return seen


def keyword_matches(text, keywords):
    """Keywords from ``keywords`` that appear in ``text`` (case-insensitive)."""
    if not isinstance(text, str):
        return []
    lowered = text.lower()
    return [keyword for keyword in keywords if keyword and keyword.lower() in lowered]


def social_post_title(channel, text):
    """Ticket subject for a converted post: ``[Channel] <first words>``."""
    label = CHANNELS[channel]['label'].split(' ')[0]
    excerpt = ' '.join((text or '').split())[:120].strip() or 'Social post'
    return ('[%s] %s' % (label, excerpt))[:200]


def ticket_payload_for_post(post, group_id):
    """The new-ticket draft payload for a converted social post.

    The ticket itself is created only when the agent submits the
    normal new-ticket form; this payload is what the form is
    prefilled with (see ``Social.tsx``).
    """
    body = (
        'Converted from a %s post by %s.\n'
        'Provider post id: %s\n\n%s' % (
            CHANNELS[post['channel']]['label'], post['author_handle'],
            post['provider_message_id'] or 'not recorded', post['text']))
    return {
        'title': social_post_title(post['channel'], post['text']),
        'body': body[:40000], 'group_id': group_id, 'priority_id': 2,
        'kind': 'note', 'customer': None,
    }


def _ts(value):
    return timestamp(value).isoformat().replace('+00:00', 'Z')


def brand_view(row, accounts=(), post_count=0):
    data = dict(row.data)
    return {
        'id': row.id, 'name': data['name'], 'channels': data['channels'],
        'keywords': data['keywords'], 'status': data['status'],
        'accounts': [account_view(a) for a in accounts],
        'post_count': post_count,
        'created_at': _ts(row.created_at), 'updated_at': _ts(row.updated_at),
    }


def account_view(row):
    data = dict(row.data)
    return {
        'id': row.id, 'brand_id': data['brand_id'], 'channel': data['channel'],
        'account_label': data['account_label'], 'secret_ref': data.get('secret_ref'),
        'webhook_configured': data.get('webhook_configured', False),
        'status': data['status'],
        'created_at': _ts(row.created_at), 'updated_at': _ts(row.updated_at),
    }


def post_view(row):
    data = dict(row.data)
    return {
        'id': row.id, 'brand_id': data['brand_id'], 'channel': data['channel'],
        'author_handle': data['author_handle'], 'text': data['text'],
        'provider_message_id': data.get('provider_message_id'),
        'kind': data['kind'], 'parent_provider_id': data.get('parent_provider_id'),
        'matched_keywords': data.get('matched_keywords', []),
        'origin': data['origin'], 'delivery_state': data.get('delivery_state', 'unknown'),
        'uncertain': data.get('delivery_state') == 'unknown',
        'created_at': _ts(row.created_at), 'updated_at': _ts(row.updated_at),
    }


def conversion_view(row):
    data = dict(row.data)
    return {
        'id': row.id, 'brand_id': data['brand_id'], 'post_id': data['post_id'],
        'group_id': data['group_id'], 'ticket_title': data['ticket_title'],
        'ticket_body': data['ticket_body'], 'status': data['status'],
        'created_at': _ts(row.created_at), 'updated_at': _ts(row.updated_at),
    }


class BrandCreate(StrictModel):
    name: str = Field(min_length=2, max_length=80)
    channels: list[str] = Field(min_length=1, max_length=3)
    keywords: list[str] = Field(default_factory=list, max_length=MAX_KEYWORDS)

    @field_validator('channels')
    @classmethod
    def channels_are_social(cls, value):
        seen = []
        for channel in value:
            if channel not in SOCIAL_CHANNELS:
                raise ValueError('Not a social brand channel: %r.' % (channel,))
            if channel not in seen:
                seen.append(channel)
        return seen


class AccountLink(StrictModel):
    # Channel names are 1+ characters: 'x' is a single character.
    channel: str = Field(min_length=1, max_length=40)
    account_label: str = Field(min_length=2, max_length=120)
    secret_ref: str | None = Field(default=None, max_length=120)
    webhook_configured: bool = False


class KeywordsReplace(StrictModel):
    keywords: list[str] = Field(default_factory=list, max_length=MAX_KEYWORDS)


class PostCreate(StrictModel):
    channel: str = Field(min_length=1, max_length=40)
    text: str = Field(min_length=1, max_length=5000)


class PostReply(StrictModel):
    body: str = Field(min_length=1, max_length=5000)


class PostConvert(StrictModel):
    group_id: int = Field(gt=0, strict=True)


class IngestEvent(StrictModel):
    channel: str = Field(min_length=1, max_length=40)
    provider_message_id: str = Field(min_length=1, max_length=200)
    from_handle: str = Field(min_length=1, max_length=200)
    type: str = Field(default='text', pattern='^text$')
    body: str = Field(min_length=1, max_length=5000)


def _get_brand(db, brand_id):
    row = db.get(WorkspaceRecord, brand_id)
    if row is None or row.kind != BRAND_KIND:
        raise HTTPException(404, 'Social brand not found.')
    return row


def _brand_accounts(db, brand_id):
    rows = list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == ACCOUNT_KIND)))
    return [row for row in rows if row.data.get('brand_id') == brand_id]


def _linked_account(db, brand_id, channel):
    for row in _brand_accounts(db, brand_id):
        if row.data.get('channel') == channel and row.data.get('status') == 'linked':
            return row
    return None


def _brand_posts(db, brand_id):
    rows = list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == POST_KIND)))
    rows = [row for row in rows if row.data.get('brand_id') == brand_id]
    rows.sort(key=lambda row: timestamp(row.created_at), reverse=True)
    return rows


@router.get('')
def list_brands(request: Request, user=Depends(identity)):
    """All brands with their linked accounts and post counts."""
    with request.app.state.sessions() as db:
        brands = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == BRAND_KIND).order_by(WorkspaceRecord.updated_at.desc())))
        accounts = list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == ACCOUNT_KIND)))
        posts = list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == POST_KIND)))
    return {'items': [
        brand_view(
            row,
            accounts=[a for a in accounts if a.data.get('brand_id') == row.id],
            post_count=sum(1 for p in posts if p.data.get('brand_id') == row.id))
        for row in brands],
        'social_channels': sorted(SOCIAL_CHANNELS),
        'transport': 'test-fake',
        'note': 'No brand here is live-connected. Posts and replies run on the test transport only.'}


@router.post('/brands', status_code=201, dependencies=[Depends(manager), Depends(mutation)])
def create_brand(payload: BrandCreate, request: Request, user=Depends(manager)):
    try:
        keywords = normalize_keywords(payload.keywords)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    row_id = 'brand-' + secrets.token_hex(8)
    with request.app.state.sessions() as db:
        row = WorkspaceRecord(
            id=row_id, kind=BRAND_KIND, group_id=0, ticket_id=None, author_id=user.id,
            data={'name': payload.name, 'channels': payload.channels,
                  'keywords': keywords, 'status': 'active'})
        db.add(row)
        db.commit()
    return brand_view(row)


@router.get('/brands/{brand_id}')
def get_brand(brand_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = _get_brand(db, brand_id)
        accounts = _brand_accounts(db, brand_id)
        posts = _brand_posts(db, brand_id)
    return brand_view(row, accounts=accounts, post_count=len(posts))


@router.post('/brands/{brand_id}/accounts', status_code=201, dependencies=[Depends(manager), Depends(mutation)])
def link_account(brand_id: str, payload: AccountLink, request: Request, user=Depends(manager)):
    if payload.channel not in SOCIAL_CHANNELS:
        raise HTTPException(422, 'Not a social brand channel: %s.' % payload.channel)
    if payload.secret_ref is not None and not SECRET_REF_PATTERN.match(payload.secret_ref):
        raise HTTPException(422, 'The secret name must be the name of a secret in the operator secret store, never a secret value.')
    with request.app.state.sessions() as db:
        _get_brand(db, brand_id)
        try:
            require_test_connected(db, payload.channel)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        if _linked_account(db, brand_id, payload.channel) is not None:
            raise HTTPException(409, 'Brand already has a linked %s account. Unlink it before linking another.' % payload.channel)
        row = WorkspaceRecord(
            id='socacct-' + secrets.token_hex(8), kind=ACCOUNT_KIND, group_id=0,
            ticket_id=None, author_id=user.id,
            data={'brand_id': brand_id, 'channel': payload.channel,
                  'account_label': payload.account_label,
                  'secret_ref': payload.secret_ref,
                  'webhook_configured': payload.webhook_configured,
                  'status': 'linked'})
        db.add(row)
        db.commit()
    return account_view(row)


@router.post('/brands/{brand_id}/accounts/{account_id}/unlink', dependencies=[Depends(manager), Depends(mutation)])
def unlink_account(brand_id: str, account_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions() as db:
        _get_brand(db, brand_id)
        row = db.get(WorkspaceRecord, account_id)
        if row is None or row.kind != ACCOUNT_KIND or row.data.get('brand_id') != brand_id:
            raise HTTPException(404, 'Linked account not found.')
        data = dict(row.data)
        data['status'] = 'unlinked'
        row.data = data
        db.commit()
    return account_view(row)


@router.post('/brands/{brand_id}/keywords', dependencies=[Depends(manager), Depends(mutation)])
def replace_keywords(brand_id: str, payload: KeywordsReplace, request: Request, user=Depends(manager)):
    try:
        keywords = normalize_keywords(payload.keywords)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    with request.app.state.sessions() as db:
        row = _get_brand(db, brand_id)
        data = dict(row.data)
        data['keywords'] = keywords
        row.data = data
        db.commit()
    return brand_view(row, accounts=_brand_accounts(db, brand_id),
                      post_count=len(_brand_posts(db, brand_id)))


@router.get('/brands/{brand_id}/stream')
def brand_stream(brand_id: str, request: Request, channel: str | None = None,
                 matched_only: bool = False, limit: int = 50, user=Depends(identity)):
    if limit < 1 or limit > 100:
        raise HTTPException(422, 'Use a limit between 1 and 100.')
    if channel is not None and channel not in SOCIAL_CHANNELS:
        raise HTTPException(422, 'Not a social brand channel: %s.' % channel)
    with request.app.state.sessions() as db:
        _get_brand(db, brand_id)
        posts = _brand_posts(db, brand_id)
    items = posts
    if channel is not None:
        items = [row for row in items if row.data.get('channel') == channel]
    if matched_only:
        items = [row for row in items if row.data.get('matched_keywords')]
    return {'items': [post_view(row) for row in items[:limit]],
            'transport': 'test-fake',
            'note': 'Stream items come from agent posts and test ingest only. No live provider stream is connected.'}


@router.post('/brands/{brand_id}/posts', status_code=201, dependencies=[Depends(identity), Depends(mutation)])
def create_post(brand_id: str, payload: PostCreate, request: Request, user=Depends(identity)):
    if payload.channel not in SOCIAL_CHANNELS:
        raise HTTPException(422, 'Not a social brand channel: %s.' % payload.channel)
    post_limit = SOCIAL_POST_LIMITS[payload.channel]
    if len(payload.text) > post_limit:
        raise HTTPException(422, '%s posts must be at most %d characters.' % (CHANNELS[payload.channel]['label'], post_limit))
    with request.app.state.sessions() as db:
        brand = _get_brand(db, brand_id)
        if dict(brand.data).get('status') != 'active':
            raise HTTPException(409, 'This brand is not active.')
        if _linked_account(db, brand_id, payload.channel) is None:
            raise HTTPException(409, 'No linked %s account on this brand. Link an account before posting.' % payload.channel)
        try:
            require_test_connected(db, payload.channel)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
    adapter = make_adapter(payload.channel)
    try:
        receipt = adapter.publish_post(payload.text)
    except ChannelTimeout:
        # Ambiguous: the post may already have been published. Store it
        # as unknown and never republish automatically.
        with request.app.state.sessions() as db:
            row = WorkspaceRecord(
                id='socpost-' + secrets.token_hex(8), kind=POST_KIND, group_id=0,
                ticket_id=None, author_id=user.id,
                data={'brand_id': brand_id, 'channel': payload.channel,
                      'author_handle': 'Priyo', 'text': payload.text,
                      'provider_message_id': None, 'kind': 'post',
                      'parent_provider_id': None,
                      'matched_keywords': keyword_matches(payload.text, dict(_get_brand_data(db, brand_id)).get('keywords', [])),
                      'origin': 'agent-post', 'delivery_state': 'unknown'})
            db.add(row)
            db.commit()
        return {**post_view(row), 'uncertain': True,
                'notice': 'The post was not confirmed. Check the provider account before posting again; it will not be republished automatically.'}
    with request.app.state.sessions() as db:
        keywords = dict(_get_brand(db, brand_id).data).get('keywords', [])
        row = WorkspaceRecord(
            id='socpost-' + secrets.token_hex(8), kind=POST_KIND, group_id=0,
            ticket_id=None, author_id=user.id,
            data={'brand_id': brand_id, 'channel': payload.channel,
                  'author_handle': 'Priyo', 'text': payload.text,
                  'provider_message_id': receipt['provider_message_id'], 'kind': 'post',
                  'parent_provider_id': None,
                  'matched_keywords': keyword_matches(payload.text, keywords),
                  'origin': 'agent-post', 'delivery_state': 'transport_accepted'})
        db.add(row)
        db.commit()
    return post_view(row)


def _get_brand_data(db, brand_id):
    return dict(db.get(WorkspaceRecord, brand_id).data)


@router.post('/posts/{post_id}/reply', status_code=201, dependencies=[Depends(identity), Depends(mutation)])
def reply_to_post(post_id: str, payload: PostReply, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        post = db.get(WorkspaceRecord, post_id)
        if post is None or post.kind != POST_KIND:
            raise HTTPException(404, 'Social post not found.')
        data = dict(post.data)
        brand_id, channel = data['brand_id'], data['channel']
        if _linked_account(db, brand_id, channel) is None:
            raise HTTPException(409, 'No linked %s account on this brand. Link an account before replying.' % channel)
        try:
            require_test_connected(db, channel)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
    post_limit = SOCIAL_POST_LIMITS[channel]
    if len(payload.body) > post_limit:
        raise HTTPException(422, '%s replies must be at most %d characters.' % (CHANNELS[channel]['label'], post_limit))
    adapter = make_adapter(channel)
    try:
        # A reply to a post is a public reply, not a direct message, so
        # no messaging window applies. The test-fake adapter records it
        # against the parent provider id.
        receipt = adapter.publish_post(payload.body, in_reply_to=data.get('provider_message_id'))
    except ChannelTimeout:
        with request.app.state.sessions() as db:
            row = WorkspaceRecord(
                id='socpost-' + secrets.token_hex(8), kind=POST_KIND, group_id=0,
                ticket_id=None, author_id=user.id,
                data={'brand_id': brand_id, 'channel': channel,
                      'author_handle': 'Priyo', 'text': payload.body,
                      'provider_message_id': None, 'kind': 'reply',
                      'parent_provider_id': data.get('provider_message_id'),
                      'matched_keywords': [], 'origin': 'agent-reply',
                      'delivery_state': 'unknown'})
            db.add(row)
            db.commit()
        return {**post_view(row), 'uncertain': True,
                'notice': 'The reply was not confirmed. Check the provider account before replying again; it will not be resent automatically.'}
    with request.app.state.sessions() as db:
        row = WorkspaceRecord(
            id='socpost-' + secrets.token_hex(8), kind=POST_KIND, group_id=0,
            ticket_id=None, author_id=user.id,
            data={'brand_id': brand_id, 'channel': channel,
                  'author_handle': 'Priyo', 'text': payload.body,
                  'provider_message_id': receipt['provider_message_id'], 'kind': 'reply',
                  'parent_provider_id': data.get('provider_message_id'),
                  'matched_keywords': [], 'origin': 'agent-reply',
                  'delivery_state': 'transport_accepted'})
        db.add(row)
        db.commit()
    return post_view(row)


@router.post('/posts/{post_id}/convert', status_code=201, dependencies=[Depends(identity), Depends(mutation)])
def convert_post(post_id: str, payload: PostConvert, request: Request, user=Depends(identity)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions() as db:
        post = db.get(WorkspaceRecord, post_id)
        if post is None or post.kind != POST_KIND:
            raise HTTPException(404, 'Social post not found.')
        data = dict(post.data)
        existing = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == CONVERSION_KIND)))
        for row in existing:
            if row.data.get('post_id') == post_id:
                return {'already_converted': True, 'conversion': conversion_view(row),
                        'ticket_payload': ticket_payload_for_post(data, int(row.data['group_id'])),
                        'note': 'This post was already converted. The earlier draft was left untouched; finish it in the new-ticket form.'}
        ticket_payload = ticket_payload_for_post(data, payload.group_id)
        row = WorkspaceRecord(
            id='socconv-' + secrets.token_hex(8), kind=CONVERSION_KIND, group_id=payload.group_id,
            ticket_id=None, author_id=user.id,
            data={'brand_id': data['brand_id'], 'post_id': post_id,
                  'group_id': payload.group_id,
                  'ticket_title': ticket_payload['title'],
                  'ticket_body': ticket_payload['body'], 'status': 'draft-ready'})
        db.add(row)
        db.commit()
    return {'already_converted': False, 'conversion': conversion_view(row),
            'ticket_payload': ticket_payload,
            'note': 'Draft ready. No ticket exists yet — the agent finishes it in the new-ticket form, which owns the receipt.'}


@router.post('/brands/{brand_id}/ingest', status_code=201, dependencies=[Depends(manager), Depends(mutation)])
def ingest_event(brand_id: str, payload: IngestEvent, request: Request, user=Depends(manager)):
    """Test-only ingest of one normalized inbound social event.

    Accepts the same normalized envelope as the webhook receiver
    (``{provider_message_id, from, type, body, media_id}``) and stores
    it as an inbound stream item with its matched keywords. Text
    only: media events must arrive through the webhook receiver,
    which quarantines unscanned media. Live provider events need the
    provider-to-envelope translator first; until then this endpoint
    is how a stream item is recorded for testing.
    """
    if payload.channel not in SOCIAL_CHANNELS:
        raise HTTPException(422, 'Not a social brand channel: %s.' % payload.channel)
    event = {'provider_message_id': payload.provider_message_id,
             'from': payload.from_handle, 'type': payload.type,
             'body': payload.body, 'media_id': None}
    try:
        normalized = validate_channel_event(payload.channel, event)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    with request.app.state.sessions() as db:
        brand = _get_brand(db, brand_id)
        keywords = dict(brand.data).get('keywords', [])
        if payload.channel not in dict(brand.data).get('channels', []):
            raise HTTPException(422, 'This brand does not follow %s.' % payload.channel)
        for row in _brand_posts(db, brand_id):
            if (row.data.get('channel') == payload.channel
                    and row.data.get('provider_message_id') == normalized['provider_message_id']):
                return {'accepted': False, 'duplicate': True, 'transport': 'test-fake',
                        'provider_message_id': normalized['provider_message_id']}
        adapter = make_adapter(payload.channel)
        result = adapter.normalize_inbound(event)
        if result['duplicate']:
            return {'accepted': False, 'duplicate': True, 'transport': 'test-fake',
                    'provider_message_id': normalized['provider_message_id']}
        row = WorkspaceRecord(
            id='socpost-' + secrets.token_hex(8), kind=POST_KIND, group_id=0,
            ticket_id=None, author_id=user.id,
            data={'brand_id': brand_id, 'channel': payload.channel,
                  'author_handle': normalized['from'], 'text': normalized['body'],
                  'provider_message_id': normalized['provider_message_id'],
                  'kind': 'inbound', 'parent_provider_id': None,
                  'matched_keywords': keyword_matches(normalized['body'], keywords),
                  'origin': 'ingest', 'delivery_state': 'received'})
        db.add(row)
        db.commit()
    return {'accepted': True, 'duplicate': False, 'transport': 'test-fake',
            'provider_message_id': normalized['provider_message_id'], 'item': post_view(row)}
