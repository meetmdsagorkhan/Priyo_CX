"""Phase 4: knowledge base storage and the public help centre in the local core.

Answers the knowledge-base calls of the Zammad API that the bridge's
authoring, publishing, desk-insertion and widget modules make, in the
same shape, and serves the public help centre (``/help``) as plain HTML.

Visibility follows Zammad: an article is public when ``published_at``
is set, staff-only when ``internal_at`` is set, archived when
``archived_at`` is set, and a draft otherwise. Only editors
(``knowledge_base.editor``) write or see drafts; readers see public and
staff-only articles; the public (no sign-in) sees only public articles.
Article bodies are sanitised with the desk's allow-list when saved.
"""
import html
import re
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import func, or_, select

from ..db import utcnow
from .accounts import _id, endpoint
from .directory import DirectoryError, has_permission
from .models import CoreKbAnswer, CoreKbCategory, CoreKbLocale, CoreKbTranslation

KB_ID = 1
ANSWER_TYPE = 'KnowledgeBase::Answer::Translation'
KB_TRANSLATION_TYPE = 'KnowledgeBase::Translation'


def _editor(ctx):
    return ctx.user is not None and has_permission(ctx.permissions, 'knowledge_base.editor')


def _reader(ctx):
    return _editor(ctx) or (ctx.user is not None and has_permission(ctx.permissions, 'knowledge_base.reader'))


def visibility(answer):
    if answer.archived_at is not None:
        return 'archived'
    if answer.published_at is not None:
        return 'public'
    if answer.internal_at is not None:
        return 'internal'
    return 'draft'


def _readable(ctx, answer):
    state = visibility(answer)
    if state == 'public':
        return True
    if state == 'internal':
        return _reader(ctx)
    return _editor(ctx)


def _answer_json(db, answer):
    return {'id': answer.id, 'knowledge_base_id': KB_ID, 'category_id': answer.category_id, 'position': answer.position,
            'published_at': answer.published_at, 'internal_at': answer.internal_at, 'archived_at': answer.archived_at,
            'created_at': answer.created_at, 'updated_at': answer.updated_at,
            'translation_ids': list(db.scalars(select(CoreKbTranslation.id).where(CoreKbTranslation.answer_id == answer.id)))}


def _sanitise(body):
    from ..inbox import sanitize_html_body
    from .tickets import plain_text
    if not isinstance(body, str) or len(body) > 1_000_000:
        raise DirectoryError(422, 'Invalid article body.')
    clean = sanitize_html_body(body)
    return clean, plain_text(clean, 'text/html')


# ------------------------------------------------------------------ agent API

@endpoint('POST', '/api/v1/knowledge_bases/init')
def init(ctx, path):
    if not _reader(ctx):
        raise DirectoryError(403, 'Not authorized')
    db = ctx.db
    locales = list(db.scalars(select(CoreKbLocale).where(CoreKbLocale.active.is_(True)).order_by(CoreKbLocale.id)))
    categories = list(db.scalars(select(CoreKbCategory).order_by(CoreKbCategory.position, CoreKbCategory.id)))
    answers = [a for a in db.scalars(select(CoreKbAnswer).order_by(CoreKbAnswer.id)) if _readable(ctx, a)]
    translations = list(db.scalars(select(CoreKbTranslation).where(CoreKbTranslation.answer_id.in_([a.id for a in answers] or [-1]))
                                   .order_by(CoreKbTranslation.id)))
    wanted = {i for i in (ctx.body.get('answer_translation_content_ids') or []) if type(i) is int}
    assets = {
        'KnowledgeBase': {str(KB_ID): {'id': KB_ID, 'active': True, 'kb_locale_ids': [l.id for l in locales]}},
        'KnowledgeBase::Locale': {str(l.id): {'id': l.id, 'knowledge_base_id': KB_ID, 'system_locale_id': l.id, 'primary': l.primary,
                                              'active': l.active} for l in locales},
        'KnowledgeBase::Translation': {str(l.id): {'id': l.id, 'kb_locale_id': l.id, 'title': l.title} for l in locales},
        'KnowledgeBaseCategory': {str(c.id): {'id': c.id, 'knowledge_base_id': KB_ID, 'parent_id': c.parent_id, 'position': c.position}
                                  for c in categories},
        'KnowledgeBaseCategoryTranslation': {str(c.id * 1000 + int(lid)): {'id': c.id * 1000 + int(lid), 'category_id': c.id,
                                                                          'kb_locale_id': int(lid), 'title': title}
                                             for c in categories for lid, title in (c.titles or {}).items()},
        'KnowledgeBaseAnswer': {str(a.id): {'id': a.id, 'category_id': a.category_id, 'position': a.position, 'published_at': a.published_at,
                                            'internal_at': a.internal_at, 'archived_at': a.archived_at, 'updated_at': a.updated_at}
                                for a in answers},
        'KnowledgeBaseAnswerTranslation': {str(t.id): {'id': t.id, 'answer_id': t.answer_id, 'content_id': t.id, 'title': t.title,
                                                       'kb_locale_id': t.locale_id, 'updated_at': t.updated_at} for t in translations},
        'KnowledgeBaseAnswerTranslationContent': {str(t.id): {'id': t.id, 'body': t.body} for t in translations if t.id in wanted},
    }
    return 200, assets


def _locale(db, code):
    if code:
        return db.scalar(select(CoreKbLocale).where(func.lower(CoreKbLocale.code) == str(code).lower(), CoreKbLocale.active.is_(True)))
    return db.scalar(select(CoreKbLocale).where(CoreKbLocale.primary.is_(True)))


def article_url(locale, answer):
    return f'/help/{locale.code}/{answer.category_id}/{answer.id}'


def search(db, *, query, locale_code=None, public=True, ctx=None, index=ANSWER_TYPE, limit=10):
    locale = _locale(db, locale_code)
    if locale is None:
        return []
    words = [w for w in re.split(r'\s+', (query or '').casefold()) if w][:8]
    if index == KB_TRANSLATION_TYPE:
        hit = all(w in locale.title.casefold() for w in words)
        return [{'type': KB_TRANSLATION_TYPE, 'id': locale.id, 'title': locale.title, 'url': f'/help/{locale.code}'}] if hit else []
    statement = (select(CoreKbTranslation, CoreKbAnswer).join(CoreKbAnswer, CoreKbAnswer.id == CoreKbTranslation.answer_id)
                 .where(CoreKbTranslation.locale_id == locale.id))
    if public:
        statement = statement.where(CoreKbAnswer.published_at.is_not(None), CoreKbAnswer.archived_at.is_(None))
    for word in words:
        like = f'%{word}%'
        statement = statement.where(or_(func.lower(CoreKbTranslation.title).like(like), func.lower(CoreKbTranslation.body_text).like(like)))
    rows = db.execute(statement.order_by(CoreKbAnswer.position, CoreKbAnswer.id).limit(200)).all()
    details = []
    for translation, answer in rows:
        if not public and not _readable(ctx, answer):
            continue
        details.append({'type': ANSWER_TYPE, 'id': translation.id, 'answer_id': answer.id, 'title': html.escape(translation.title),
                        'body': html.escape(translation.body_text[:300]), 'url': article_url(locale, answer)})
        if len(details) >= limit:
            break
    return details


@endpoint('POST', '/api/v1/knowledge_bases/search', signed_in=False)
def kb_search(ctx, path):
    body = ctx.body
    public = body.get('flavor') != 'agent'
    if not public and not _reader(ctx):
        raise DirectoryError(403, 'Not authorized')
    limit = body.get('limit') if type(body.get('limit')) is int else None
    if limit is None:
        per_page = ctx.query.get('per_page')
        limit = int(per_page) if per_page and per_page.isdigit() else 10
    details = search(ctx.db, query=str(body.get('query') or ''), locale_code=body.get('locale'), public=public, ctx=ctx,
                     index=body.get('index') or ANSWER_TYPE, limit=max(1, min(limit, 50)))
    return 200, {'details': details}


def _translations(ctx, answer, items):
    if not isinstance(items, list) or not items:
        raise DirectoryError(422, 'An article needs at least one language.')
    now = utcnow()
    for item in items:
        if not isinstance(item, dict):
            raise DirectoryError(422, 'Invalid translation.')
        title = item.get('title')
        body = (item.get('content_attributes') or {}).get('body', '')
        if not isinstance(title, str) or not title.strip() or len(title) > 250:
            raise DirectoryError(422, 'Give the article a title.')
        clean, text = _sanitise(body)
        if type(item.get('id')) is int:
            row = ctx.db.get(CoreKbTranslation, item['id'])
            if row is None or row.answer_id != answer.id:
                raise DirectoryError(422, 'Unknown translation.')
        else:
            locale = ctx.db.get(CoreKbLocale, item.get('kb_locale_id')) if type(item.get('kb_locale_id')) is int else None
            if locale is None:
                raise DirectoryError(422, 'Unknown language.')
            row = ctx.db.scalar(select(CoreKbTranslation).where(CoreKbTranslation.answer_id == answer.id, CoreKbTranslation.locale_id == locale.id))
            if row is None:
                row = CoreKbTranslation(answer_id=answer.id, locale_id=locale.id)
                ctx.db.add(row)
        row.title, row.body, row.body_text, row.updated_at = title.strip(), clean, text, now
    answer.updated_at = now


@endpoint('POST', '/api/v1/knowledge_bases/{id}/answers')
def answer_create(ctx, path):
    if not _editor(ctx):
        raise DirectoryError(403, 'Not authorized')
    category_id = ctx.body.get('category_id')
    if type(category_id) is not int or ctx.db.get(CoreKbCategory, category_id) is None:
        raise DirectoryError(422, 'Unknown category.')
    answer = CoreKbAnswer(category_id=category_id, position=0)
    ctx.db.add(answer)
    ctx.db.flush()
    _translations(ctx, answer, ctx.body.get('translations_attributes'))
    ctx.db.flush()
    return 201, _answer_json(ctx.db, answer)


def _answer(ctx, path):
    if not _editor(ctx):
        raise DirectoryError(403, 'Not authorized')
    parts = path.rstrip('/').split('/')
    answer_id = int(parts[parts.index('answers') + 1])
    answer = ctx.db.get(CoreKbAnswer, answer_id)
    if answer is None:
        raise DirectoryError(404, 'Not found')
    return answer


@endpoint('PATCH', '/api/v1/knowledge_bases/{id}/answers/{id}')
def answer_update(ctx, path):
    answer = _answer(ctx, path)
    if 'category_id' in ctx.body:
        if type(ctx.body['category_id']) is not int or ctx.db.get(CoreKbCategory, ctx.body['category_id']) is None:
            raise DirectoryError(422, 'Unknown category.')
        answer.category_id = ctx.body['category_id']
    if 'translations_attributes' in ctx.body:
        _translations(ctx, answer, ctx.body['translations_attributes'])
    ctx.db.flush()
    return 200, _answer_json(ctx.db, answer)


def _stamp(value):
    if value is None:
        return None
    if value == '--now--':
        return utcnow()
    try:
        stamp = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        raise DirectoryError(422, 'Invalid date.') from None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


@endpoint('POST', '/api/v1/knowledge_bases/{id}/answers/{id}/has_publishing_update')
def publishing(ctx, path):
    answer = _answer(ctx, path)
    for field in ('published_at', 'internal_at', 'archived_at'):
        if field in ctx.body:
            setattr(answer, field, _stamp(ctx.body[field]))
    answer.updated_at = utcnow()
    ctx.db.flush()
    return 200, _answer_json(ctx.db, answer)


# ------------------------------------------------------------------ public help centre

STYLE = """body{font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;color:#1d2b27;background:#f7faf8;margin:0}
main{max-width:760px;margin:0 auto;padding:32px 20px 64px}a{color:#0f6b4f}h1{font-size:1.7rem;margin:.2em 0 .6em}
h2{font-size:1.15rem;margin:1.6em 0 .4em}ul{padding-left:1.1em}li{margin:.3em 0}nav{font-size:.9rem;margin-bottom:12px}
.article-content{background:#fff;border:1px solid #dde7e2;border-radius:10px;padding:20px 24px}
.langs{font-size:.85rem;margin-top:40px;color:#5c6b66}form{margin:16px 0}input{font:inherit;padding:8px 10px;width:70%;
border:1px solid #c6d4ce;border-radius:8px}button{font:inherit;padding:8px 14px;border-radius:8px;border:0;background:#0f6b4f;color:#fff}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}"""


def _page(locale, title, body, locales):
    switch = ' · '.join(f'<a href="/help/{html.escape(l.code)}" lang="{html.escape(l.code)}">{html.escape(l.title)}</a>' for l in locales)
    return (f'<!doctype html><html lang="{html.escape(locale.code)}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{html.escape(title)}</title><link rel="stylesheet" href="/help/assets/help.css"></head>'
            f'<body><main>{body}<p class="langs">{switch}</p>'
            '<p><a href="/priyo/workspace/#portal">Go to your support requests</a></p></main></body></html>')


def _leading_id(segment):
    match = re.match(r'(\d{1,9})', segment or '')
    return int(match[1]) if match else None


def render_help(db, path, query=''):
    """(status, content_type, body, location) for a public help-centre path. Public articles only."""
    if path in ('/help', '/help/'):
        primary = _locale(db, None)
        return 302, '', '', f'/help/{primary.code}'
    if path == '/help/assets/help.css':
        return 200, 'text/css', STYLE, None
    parts = [p for p in path.split('/') if p][1:]
    locale = _locale(db, parts[0]) if parts else None
    if locale is None or len(parts) > 3:
        return 404, 'text/html', '<!doctype html><title>Not found</title><p>This help page does not exist.</p>', None
    locales = list(db.scalars(select(CoreKbLocale).where(CoreKbLocale.active.is_(True)).order_by(CoreKbLocale.id)))
    public = (select(CoreKbTranslation, CoreKbAnswer).join(CoreKbAnswer, CoreKbAnswer.id == CoreKbTranslation.answer_id)
              .where(CoreKbTranslation.locale_id == locale.id, CoreKbAnswer.published_at.is_not(None), CoreKbAnswer.archived_at.is_(None)))
    lid = str(locale.id)
    if len(parts) == 3:
        answer_id, category_id = _leading_id(parts[2]), _leading_id(parts[1])
        row = db.execute(public.where(CoreKbAnswer.id == (answer_id or -1), CoreKbAnswer.category_id == (category_id or -1))).first()
        if row is None:
            return 404, 'text/html', _page(locale, 'Not found', '<h1>This article is not available.</h1>', locales), None
        translation, answer = row
        category = db.get(CoreKbCategory, answer.category_id)
        crumb = (f'<nav><a href="/help/{locale.code}">{html.escape(locale.title)}</a> › '
                 f'<a href="/help/{locale.code}/{category.id}">{html.escape((category.titles or {}).get(lid, ""))}</a></nav>')
        body = f'{crumb}<article><h1>{html.escape(translation.title)}</h1><div class="article-content">{translation.body}</div></article>'
        return 200, 'text/html', _page(locale, translation.title, body, locales), None
    categories = list(db.scalars(select(CoreKbCategory).order_by(CoreKbCategory.position, CoreKbCategory.id)))
    if len(parts) == 2:
        category_id = _leading_id(parts[1])
        categories = [c for c in categories if c.id == category_id]
        if not categories:
            return 404, 'text/html', _page(locale, 'Not found', '<h1>This section does not exist.</h1>', locales), None
    rows = db.execute(public.order_by(CoreKbAnswer.position, CoreKbAnswer.id)).all()
    q = (query or '').strip()[:160]
    if q:
        found = search(db, query=q, locale_code=locale.code, public=True, limit=30)
        items = ''.join(f'<li><a href="{html.escape(d["url"])}">{d["title"]}</a></li>' for d in found) or '<li>No articles match.</li>'
        sections = f'<h2>Results for “{html.escape(q)}”</h2><ul>{items}</ul>'
    else:
        sections = ''
        for category in categories:
            items = ''.join(f'<li><a href="/help/{locale.code}/{category.id}/{a.id}">{html.escape(t.title)}</a></li>'
                            for t, a in rows if a.category_id == category.id)
            if items or len(parts) == 2:
                title = html.escape((category.titles or {}).get(lid) or 'Articles')
                sections += f'<h2><a href="/help/{locale.code}/{category.id}">{title}</a></h2><ul>{items or "<li>No articles yet.</li>"}</ul>'
        sections = sections or '<p>No articles have been published yet.</p>'
    form = (f'<form action="/help/{locale.code}" method="get" role="search"><label for="q" hidden>Search</label>'
            f'<input id="q" name="q" type="search" value="{html.escape(q)}" placeholder="Search help articles"> <button>Search</button></form>')
    return 200, 'text/html', _page(locale, locale.title, f'<h1>{html.escape(locale.title)}</h1>{form}{sections}', locales), None


def _as_httpx(status, content_type, body, location):
    headers = {'location': location} if location else {'content-type': f'{content_type}; charset=utf-8'}
    return httpx.Response(status, content=body.encode('utf-8'), headers=headers)


@endpoint('GET', '/help', signed_in=False)
def help_root(ctx, path):
    return _as_httpx(*render_help(ctx.db, '/help'))


@endpoint('GET', '/help/{rest}', signed_in=False)
def help_page(ctx, path):
    return _as_httpx(*render_help(ctx.db, path, ctx.query.get('q') or ''))


# The same pages for browsers, served by the bridge when it runs the local core (Caddy sends /help here).
router = APIRouter()


def _serve(request: Request, path: str):
    if request.app.state.config.core_backend != 'local':
        raise HTTPException(404, 'Not found')
    with request.app.state.sessions() as db:
        status, content_type, body, location = render_help(db, path, request.query_params.get('q') or '')
    if location:
        return RedirectResponse(location, status_code=status)
    headers = {'Cache-Control': 'public, max-age=300' if content_type == 'text/css' else 'no-cache'}
    if content_type == 'text/html':
        return HTMLResponse(body, status_code=status, headers=headers)
    return Response(body, status_code=status, media_type=content_type, headers=headers)


@router.get('/help', include_in_schema=False)
def public_root(request: Request):
    return _serve(request, '/help')


@router.get('/help/{rest:path}', include_in_schema=False)
def public_page(rest: str, request: Request):
    return _serve(request, '/help/' + rest)


# ------------------------------------------------------------------ chat sessions (for the chat report)

def _chat_json(session):
    agent_id = session.get('agent_id')
    messages = [{'created_by_id': agent_id if m.get('sender') == 'agent' else None, 'created_at': m.get('created_at')}
                for m in session.get('messages') or [] if isinstance(m, dict)]
    return {'type': 'Chat::Session', 'id': session.get('id'), 'session_id': session.get('id'), 'state': session.get('state'),
            'user_id': agent_id, 'created_at': session.get('created_at'),
            'updated_at': session.get('closed_at') or session.get('accepted_at') or session.get('created_at'), 'messages': messages}


@endpoint('GET', '/api/v1/search')
def global_search(ctx, path):
    """Only the chat report's fallback uses the global search; it answers with tagged chat sessions."""
    return chat_sessions(ctx, path)


@endpoint('GET', '/api/v1/search/chat_session')
def chat_sessions(ctx, path):
    """Live chat is stored by the bridge (live_chat.py); this answers the report's search from those records."""
    from ..db import WorkspaceRecord
    from ..live_chat import CHAT_SESSION_KIND
    from .tickets import _date_range
    if not (has_permission(ctx.permissions, 'chat.agent') or has_permission(ctx.permissions, 'report')
            or has_permission(ctx.permissions, 'admin')):
        raise DirectoryError(403, 'Not authorized')
    statement = select(WorkspaceRecord).where(WorkspaceRecord.kind == CHAT_SESSION_KIND)
    match = re.search(r'created_at:(\[[^\]]*\])', ctx.query.get('query') or '')
    if match:
        clause = _date_range(WorkspaceRecord.created_at, match[1])
        if clause is not None:
            statement = statement.where(clause)
    limit = ctx.query.get('limit')
    limit = max(1, min(int(limit), 500)) if limit and limit.isdigit() else 100
    rows = ctx.db.scalars(statement.order_by(WorkspaceRecord.created_at.desc()).limit(limit))
    return 200, [_chat_json(row.data) for row in rows if isinstance(row.data, dict)]
