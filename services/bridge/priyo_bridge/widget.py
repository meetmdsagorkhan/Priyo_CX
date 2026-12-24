"""Customer support widget settings, diagnostics, guest tickets and public knowledge search.

Audit wave 1 (D55/D60-D67): the widget must never fail silently. This
module therefore resolves the exact public config the visitor gets
(chat topic from the livechat switch, knowledge only when articles are
actually published), reports publish readiness and per-origin detection
to the admin, and serves the origin-checked, rate-limited guest ticket
route that is the widget's primary submission path (the signed-in
cookie is SameSite=Lax and never reaches a cross-site iframe).
"""
import hashlib
import re
import time
from collections import defaultdict, deque
from urllib.parse import unquote, urlsplit
from uuid import UUID

from fastapi.responses import Response
from sqlalchemy import func, select

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, field_validator
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from typing import Literal

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .inbox import PlainText, body_text
from .native import identity, mutation
from .workspace import audit

router = APIRouter(prefix='/cx/widget')
SETTINGS_ID = 'cf3ec025c9ed47668d8815805ba88963'
ANSWER_TYPE = 'KnowledgeBase::Answer::Translation'
ORIGIN_ERROR = 'Use an exact HTTPS website origin, without a path, query or wildcard.'


def website_origin(value):
    parsed = urlsplit(value)
    host = parsed.hostname
    if not host or parsed.username or parsed.password or parsed.path not in ('', '/') or parsed.query or parsed.fragment:
        raise ValueError(ORIGIN_ERROR)
    loopback = host in ('localhost', '127.0.0.1')
    if (parsed.scheme != 'https' and not (parsed.scheme == 'http' and loopback)) or not all(c.isascii() and (c.isalnum() or c in '.-') for c in host):
        raise ValueError(ORIGIN_ERROR)
    port = parsed.port
    default_port = 443 if parsed.scheme == 'https' else 80
    return f'{parsed.scheme}://{host}' + (f':{port}' if port and port != default_port else '')


class WidgetSettings(StrictModel):
    enabled: bool = False
    origins: list[str] = Field(default_factory=list, max_length=25)
    title: str = Field(default='Priyo Support', min_length=1, max_length=60)
    greeting: str = Field(default='How can we help?', min_length=1, max_length=180)
    launcher: str = Field(default='Support', min_length=1, max_length=30)
    chat_label: str = Field(default='Live chat', min_length=1, max_length=32)
    ticket_label: str = Field(default='Create a ticket', min_length=1, max_length=32)
    knowledge_label: str = Field(default='Help articles', min_length=1, max_length=32)
    accent: str = Field(default='#196e4b', pattern=r'^#[0-9a-fA-F]{6}$')
    background: str = Field(default='#ffffff', pattern=r'^#[0-9a-fA-F]{6}$')
    text: str = Field(default='#263d2d', pattern=r'^#[0-9a-fA-F]{6}$')
    theme: Literal['light', 'dark', 'system'] = 'system'
    font: Literal['manrope', 'system', 'serif', 'mono'] = 'manrope'
    font_size: int = Field(default=14, ge=12, le=20)
    radius: int = Field(default=16, ge=0, le=28)
    position: Literal['left', 'right'] = 'right'
    chat_topic: int | None = Field(default=None, gt=0)
    tickets: bool = True
    knowledge_base: int | None = Field(default=None, gt=0)
    knowledge_locale: str = Field(default='en-us', pattern=r'^[a-z]{2,3}(?:-[a-z0-9]{2,8}){0,2}$')

    @field_validator('origins')
    @classmethod
    def valid_origins(cls, values):
        return list(dict.fromkeys(website_origin(value) for value in values))


class WidgetUpdate(StrictModel):
    version: int = Field(ge=0, strict=True)
    settings: WidgetSettings


def stored_settings(request):
    with request.app.state.sessions() as db:
        row = db.get(WorkspaceRecord, SETTINGS_ID)
        if row is not None:
            return WidgetSettings.model_validate(row.data), row.version
    if request.app.state.config.preview:
        return WidgetSettings(enabled=True, chat_topic=1, knowledge_base=1,
                              origins=['http://127.0.0.1:5173', 'http://localhost:5173']), 0
    return WidgetSettings(), 0


def admin(user=Depends(identity)):
    if not {'admin', 'admin.channel_chat', 'admin.role'}.intersection(user.permissions):
        raise HTTPException(403, 'A native administrator must manage the support widget.')
    return user


def resolved_public(request, settings):
    """The exact config a visitor receives, resolved server-side.

    Preview and production both consume this shape, so the admin preview
    can never promise a mode production drops (D63): in the local core
    the chat topic comes from the livechat switch, and knowledge is
    only available when published articles exist (empty KB is hidden,
    not a broken-looking tab). knowledge_published is None where the
    backend cannot answer cheaply (Zammad), meaning 'unknown'.
    """
    public = settings.model_dump(exclude={'origins'}) | {'preview': request.app.state.config.preview}
    public['knowledge_published'] = None
    from .attachments import scanner_configured
    public['guest_attachments'] = scanner_configured(request)
    if request.app.state.config.core_backend == 'local':
        from .core import config as tunables
        from .core.models import CoreKbAnswer
        with request.app.state.sessions() as db:
            if not request.app.state.config.preview:
                public['chat_topic'] = 1 if tunables.get(db, 'livechat_enabled') else None
            if settings.knowledge_base:
                count = db.scalar(select(func.count()).select_from(CoreKbAnswer).where(
                    CoreKbAnswer.published_at.is_not(None), CoreKbAnswer.archived_at.is_(None)))
                public['knowledge_published'] = bool(count)
    return public


def mode_availability(settings, public):
    return {
        'chat': bool(public.get('chat_topic')),
        'ticket': bool(settings.tickets),
        'knowledge': bool(settings.knowledge_base) and public.get('knowledge_published') is not False,
    }


def readiness(request, settings, public=None):
    """Publish readiness checklist (D62): every item named, none silent."""
    public = public if public is not None else resolved_public(request, settings)
    modes = mode_availability(settings, public)
    detections = {row['origin']: row for row in detection_rows(request)}
    items = [
        {'key': 'published', 'label': 'Widget published', 'ok': settings.enabled,
         'detail': 'Visitors can load the widget.' if settings.enabled else 'Not published: visitors see nothing, and the preview is labelled preview-only.'},
        {'key': 'origins', 'label': 'Allowed website origin added', 'ok': bool(settings.origins),
         'detail': ', '.join(settings.origins) if settings.origins else 'Add the exact origin of each website (scheme + host, e.g. https://www.priyo.com). Without one the browser blocks the widget frame.'},
        {'key': 'detected', 'label': 'Widget detected on your site',
         'ok': any(origin in detections for origin in settings.origins),
         'detail': '; '.join(f"{origin} last seen {detections[origin]['last_seen']}" for origin in settings.origins if origin in detections)
                   or 'Not seen yet. Install the script on an allowed origin and open that page; detection appears here.'},
        {'key': 'modes', 'label': 'At least one visitor action available', 'ok': any(modes.values()),
         'detail': ', '.join(name for name, on in modes.items() if on) or 'No action is available: enable tickets, live chat, or a knowledge base with published articles.'},
        {'key': 'chat', 'label': 'Live chat', 'ok': modes['chat'],
         'detail': 'Chat tab is shown (away hours show the offline message).' if modes['chat'] else 'Chat is off, so the Live chat tab is hidden from visitors.'},
        {'key': 'knowledge', 'label': 'Help articles', 'ok': modes['knowledge'],
         'detail': 'Help articles tab is shown.' if modes['knowledge'] else (
             'Knowledge base is set but has no published articles, so the tab is hidden until an article is published.'
             if settings.knowledge_base else 'No knowledge base ID set, so the Help articles tab is hidden from visitors.')},
        {'key': 'tickets', 'label': 'Create a ticket (guest + signed-in)', 'ok': modes['ticket'],
         'detail': 'Visitors can create a ticket without signing in.' if modes['ticket'] else 'Ticket creation is off, so that tab is hidden from visitors.'},
    ]
    warnings = [item['detail'] for item in items if not item['ok'] and item['key'] in ('origins', 'modes')]
    if settings.enabled and warnings:
        warnings = ['Published but not usable: ' + ' '.join(warnings)]
    return {'items': items, 'warnings': warnings, 'modes': modes,
            'can_publish': bool(settings.origins) and any(modes.values())}


DETECTION_KIND = 'widget_detection'


def detection_rows(request):
    with request.app.state.sessions() as db:
        rows = db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == DETECTION_KIND).order_by(WorkspaceRecord.updated_at.desc()).limit(50)).all()
        return [{'origin': row.data.get('origin'), 'last_seen': row.data.get('last_seen'),
                 'state': row.data.get('state'), 'count': row.data.get('count', 1)} for row in rows]


_ping_hits = defaultdict(deque)


def record_detection(request, origin, state):
    """Last-seen ping from the loader/widget (D66/D67).

    Recorded for any well-formed origin, allowed or not, so the admin can
    see a wrong-origin install ('seen at https://example.com, which is
    not on the allowed list') instead of silence. Rate-limited per IP and
    capped; stores origin + timestamp + state only, never visitor data.
    """
    try:
        origin = website_origin(origin)
    except (ValueError, TypeError):
        return False
    now = time.time()
    hits = _ping_hits[request.client.host if request.client else '']
    while hits and hits[0] < now - 60:
        hits.popleft()
    if len(hits) >= 120:
        return False
    hits.append(now)
    record_id = hashlib.sha256(('widget-detection:' + origin).encode()).hexdigest()[:32]
    with request.app.state.sessions() as db:
        row = db.get(WorkspaceRecord, record_id)
        stamp = utcnow().isoformat()
        if row is None:
            db.add(WorkspaceRecord(id=record_id, kind=DETECTION_KIND, group_id=0, author_id=0,
                                   data={'origin': origin, 'last_seen': stamp, 'state': state, 'count': 1}))
        else:
            row.data = {'origin': origin, 'last_seen': stamp, 'state': state,
                        'count': int(row.data.get('count', 0)) + 1}
            row.updated_at = utcnow()
        db.commit()
    return True


@router.get('/ping.gif')
def ping_gif(request: Request, origin: str = Query(max_length=300), state: str = Query(default='loaded', max_length=40)):
    # Image beacon from the loader on the host page: works cross-origin
    # without CORS and fires even when the iframe itself is blocked, so a
    # wrong-origin install is visible in the admin instead of silent.
    record_detection(request, origin, state if state in ('loaded', 'ready', 'hidden', 'failed') else 'loaded')
    return Response(status_code=204)


class WidgetPing(StrictModel):
    origin: str = Field(max_length=300)
    state: str = Field(default='ready', max_length=60)


@router.post('/ping')
def ping(payload: WidgetPing, request: Request):
    # Same-origin ping from inside the widget iframe, with the parent
    # origin and the exact state/reason (ready, unpublished, no-modes,
    # config-error) so the admin detection list distinguishes them.
    state = payload.state if re.fullmatch(r'[a-z-]{1,60}', payload.state) else 'ready'
    return {'recorded': record_detection(request, payload.origin, state)}


@router.get('/settings')
def settings(request: Request, user=Depends(admin)):
    config, version = stored_settings(request)
    public = resolved_public(request, config)
    return {'settings': config, 'version': version, 'public': public,
            'readiness': readiness(request, config, public), 'detections': detection_rows(request)}


@router.put('/settings', dependencies=[Depends(mutation)])
def save_settings(payload: WidgetUpdate, request: Request, user=Depends(admin)):
    data = payload.settings.model_dump()
    conflict = 'The widget was edited elsewhere. Reload its settings before saving.'
    with request.app.state.sessions() as db:
        if payload.version == 0:
            row = WorkspaceRecord(id=SETTINGS_ID, kind='widget_settings', group_id=0, author_id=user.id, data=data)
            db.add(row)
            try:
                db.flush()
            except IntegrityError:
                raise HTTPException(409, conflict) from None
        else:
            result = db.execute(update(WorkspaceRecord).where(
                WorkspaceRecord.id == SETTINGS_ID, WorkspaceRecord.version == payload.version,
            ).values(data=data, version=WorkspaceRecord.version+1, updated_at=utcnow()))
            if result.rowcount != 1:
                raise HTTPException(409, conflict)
            row = db.get(WorkspaceRecord, SETTINGS_ID)
        audit(db, row, user, 'widget.settings.saved')
        db.commit()
        saved = WidgetSettings.model_validate(row.data)
        public = resolved_public(request, saved)
        return {'settings': row.data, 'version': row.version, 'public': public,
                'readiness': readiness(request, saved, public), 'detections': detection_rows(request)}


@router.get('/config')
def config(request: Request):
    settings, _ = stored_settings(request)
    if not settings.enabled:
        return {'enabled': False}
    return resolved_public(request, settings)


@router.get('/knowledge')
def knowledge(request: Request, q: str = Query(min_length=1, max_length=160)):
    settings, _ = stored_settings(request)
    if not settings.enabled or not settings.knowledge_base:
        raise HTTPException(404, 'Help articles are unavailable.')
    if not q.strip():
        return {'items': []}
    try:
        with httpx.Client(base_url=request.app.state.config.zammad_url, timeout=10, trust_env=False,
                          transport=getattr(request.app.state, 'native_transport', None)) as client:
            response = client.post('/api/v1/knowledge_bases/search', params={'per_page': 12}, json={
                'query': q.strip(), 'knowledge_base_id': settings.knowledge_base,
                'locale': settings.knowledge_locale, 'flavor': 'public', 'index': ANSWER_TYPE,
                'url_type': 'public', 'highlight_enabled': False,
            })
            response.raise_for_status()
            rows = response.json()['details']
            if not isinstance(rows, list):
                raise ValueError('Invalid search result')
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise HTTPException(503, 'Help article search is temporarily unavailable.') from None
    items = []
    for row in rows[:12]:
        if not isinstance(row, dict) or row.get('type') != ANSWER_TYPE:
            continue
        url = row.get('url')
        if not isinstance(url, str) or not public_article_path(url):
            continue
        title = row.get('title')
        body = row.get('body')
        if isinstance(title, str) and isinstance(body, str):
            items.append({'title': body_text({'body': title, 'content_type': 'text/html'}),
                          'excerpt': body_text({'body': body, 'content_type': 'text/html'}), 'url': url})
    return {'items': items}


def public_article_path(path):
    decoded = unquote(path)
    if len(decoded) > 1000 or '\\' in decoded or any(c.isspace() or ord(c) < 32 for c in decoded):
        return False
    return re.fullmatch(r'/help/[a-z0-9-]+/[0-9][^/?#]*/[0-9][^/?#]*', decoded) is not None


class PublicArticleText(PlainText):
    """Read only the public answer body from the pinned help page."""
    level = 0
    found = False

    def handle_starttag(self, tag, attrs):
        if tag == 'div':
            if self.level:
                self.level += 1
            elif 'article-content' in dict(attrs).get('class', '').split():
                self.found = True
                self.level = 1
        if self.level:
            super().handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if self.level:
            super().handle_endtag(tag)
            if tag == 'div':
                self.level -= 1

    def handle_data(self, data):
        if self.level:
            super().handle_data(data)


@router.get('/article')
def article(request: Request, path: str = Query(max_length=1500)):
    settings, _ = stored_settings(request)
    if not settings.enabled or not settings.knowledge_base or not public_article_path(path):
        raise HTTPException(404, 'Help article unavailable.')
    parser = PublicArticleText()
    try:
        with httpx.Client(base_url=request.app.state.config.zammad_url, timeout=10, trust_env=False,
                          transport=getattr(request.app.state, 'native_transport', None)) as client:
            with client.stream('GET', path, headers={'Accept': 'text/html'}) as response:
                if response.status_code == 404 or not response.headers.get('content-type', '').startswith('text/html'):
                    raise HTTPException(404, 'Help article unavailable.')
                response.raise_for_status()
                size = 0
                for chunk in response.iter_text():
                    size += len(chunk)
                    if size > 1_000_000:
                        raise HTTPException(413, 'This help article is too large to open in the widget.')
                    parser.feed(chunk)
                parser.close()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503, 'Could not open the help article.') from None
    if not parser.found:
        raise HTTPException(404, 'Help article unavailable.')
    return {'body': ''.join(parser.parts).strip()[:40000]}


# ---------------------------------------------------------------------------
# Guest ticket route (D55/D61) + thread visibility (agent public replies).
# Origin-checked against the allowed origins, rate-limited, honeypot and
# spam guarded. The custom header requirement means a cross-site form post
# cannot reach it (it would need a CORS preflight this service never
# answers); the origin value is the embedding page's origin, which the
# frame-ancestors policy has already vetted for real browsers.
_guest_hits = defaultdict(deque)
GUEST_LIMITS = (('ip', 10, 3600), ('email', 5, 3600))


def _guest_rate_check(request, email):
    now = time.time()
    keys = {'ip': 'ip:' + (request.client.host if request.client else ''),
            'email': 'email:' + email.strip().lower()}
    for kind, limit, window in GUEST_LIMITS:
        hits = _guest_hits[keys[kind]]
        while hits and hits[0] < now - window:
            hits.popleft()
        if len(hits) >= limit:
            raise HTTPException(429, 'Too many requests from here. Wait a while and try again, or email us instead.')
    for kind, _, _ in GUEST_LIMITS:
        _guest_hits[keys[kind]].append(now)


def _guest_origin(request, settings, origin):
    try:
        origin = website_origin(origin)
    except (ValueError, TypeError):
        raise HTTPException(403, 'This website is not allowed to use the support widget. '
                                 'The site owner must add its exact origin in the widget settings.') from None
    if origin != request.app.state.config.public_origin and origin not in settings.origins:
        raise HTTPException(403, f'{origin} is not on the support widget allowed-origins list. '
                                 'The site owner must add this exact origin (scheme + host) in the widget settings.')
    return origin


def _guest_gate(request, origin, write=True):
    if write and request.headers.get('x-priyo-request') != '1':
        raise HTTPException(403, 'Refresh the page and try again.')
    settings, _ = stored_settings(request)
    if not settings.enabled:
        raise HTTPException(404, 'The support widget is not published.')
    if not settings.tickets:
        raise HTTPException(403, 'Ticket creation is switched off in the support widget.')
    return settings, _guest_origin(request, settings, origin)


class GuestTicket(StrictModel):
    request_id: UUID
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    subject: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1, max_length=20000)
    origin: str = Field(max_length=300)
    website: str = Field(default='', max_length=200)  # honeypot: humans never fill this
    attachments: list = Field(default_factory=list, max_length=3)


@router.post('/guest/tickets')
def guest_create(payload: GuestTicket, request: Request):
    settings, origin = _guest_gate(request, payload.origin)
    if payload.website.strip():
        raise HTTPException(422, 'Your request could not be accepted. Remove anything from the hidden field and try again.')
    email = payload.email.strip().lower()
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email):
        raise HTTPException(422, 'Enter a valid email address so we can reply to you.')
    if len(re.findall(r'https?://', payload.message)) > 5:
        raise HTTPException(422, 'Your message has too many links. Remove some and try again.')
    _guest_rate_check(request, email)
    files = []
    if payload.attachments:
        from .attachments import Upload, prepare_uploads, scan, scanner_configured
        if not scanner_configured(request):
            raise HTTPException(422, 'Attachments are not available right now. Send the request without files, or sign in.')
        uploads = [Upload.model_validate(item) for item in payload.attachments]
        files = prepare_uploads(uploads)
        for _, content in files:
            scan(request, content)
    from .portal_create import create_guest_ticket, guest_token
    ticket_id, number, duplicate = create_guest_ticket(
        request, name=payload.name, email=email, subject=payload.subject,
        message=payload.message, origin=origin, request_id=payload.request_id, files=files)
    return {'ticket': {'id': ticket_id, 'number': number, 'subject': payload.subject.strip(),
                       'state': 'new', 'source': 'widget'},
            'token': guest_token(request, ticket_id, email), 'duplicate': duplicate}


@router.get('/guest/tickets/{ticket_id}')
def guest_thread(ticket_id: int, request: Request, origin: str = Query(max_length=300)):
    _guest_gate(request, origin, write=False)
    from .portal_create import guest_ticket_thread
    return guest_ticket_thread(request, ticket_id, request.headers.get('x-priyo-guest-token', ''))


class GuestMessage(StrictModel):
    message: str = Field(min_length=1, max_length=20000)
    origin: str = Field(max_length=300)
    website: str = Field(default='', max_length=200)


@router.post('/guest/tickets/{ticket_id}/messages')
def guest_reply(ticket_id: int, payload: GuestMessage, request: Request):
    settings, origin = _guest_gate(request, payload.origin)
    if payload.website.strip():
        raise HTTPException(422, 'Your message could not be accepted.')
    _guest_rate_check(request, f'ticket:{ticket_id}')
    from .portal_create import add_guest_message
    return add_guest_message(request, ticket_id, request.headers.get('x-priyo-guest-token', ''), payload.message)


@router.get('/guest/tickets/{ticket_id}/attachments/{attachment_id}')
def guest_attachment(ticket_id: int, attachment_id: int, request: Request,
                     origin: str = Query(max_length=300)):
    _guest_gate(request, origin, write=False)
    from .portal_create import guest_attachment_download
    return guest_attachment_download(request, ticket_id, attachment_id,
                                     request.headers.get('x-priyo-guest-token', ''))


class GuestAttachmentDelete(StrictModel):
    origin: str = Field(max_length=300)


@router.post('/guest/tickets/{ticket_id}/attachments/{attachment_id}/delete')
def guest_attachment_delete(ticket_id: int, attachment_id: int,
                            payload: GuestAttachmentDelete, request: Request):
    _guest_gate(request, payload.origin)
    from .portal_create import guest_attachment_remove
    return guest_attachment_remove(request, ticket_id, attachment_id,
                                   request.headers.get('x-priyo-guest-token', ''))
