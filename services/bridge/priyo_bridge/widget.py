"""Customer support widget settings and public knowledge search."""
import re
from urllib.parse import unquote, urlsplit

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


@router.get('/settings')
def settings(request: Request, user=Depends(admin)):
    config, version = stored_settings(request)
    return {'settings': config, 'version': version}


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
        return {'settings': row.data, 'version': row.version}


@router.get('/config')
def config(request: Request):
    settings, _ = stored_settings(request)
    if not settings.enabled:
        return {'enabled': False}
    public = settings.model_dump(exclude={'origins'}) | {'preview': request.app.state.config.preview}
    if request.app.state.config.core_backend == 'local' and not request.app.state.config.preview:
        # Priyo's own core has one website chat, switched on in Setup › Channels › Website chat.
        from .core import config as tunables
        with request.app.state.sessions() as db:
            public['chat_topic'] = 1 if tunables.get(db, 'livechat_enabled') else None
    return public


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
