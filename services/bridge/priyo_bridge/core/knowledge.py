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
import base64
import html
import re
import secrets
import time
import unicodedata
from collections import defaultdict, deque
from urllib.parse import parse_qs, quote, urlsplit
from datetime import datetime, timedelta, timezone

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
    words = [w for w in re.split(r'\s+', unicodedata.normalize('NFC', query or '').casefold()) if w][:8]
    if index == KB_TRANSLATION_TYPE:
        hit = all(w in locale.title.casefold() for w in words)
        return [{'type': KB_TRANSLATION_TYPE, 'id': locale.id, 'title': locale.title, 'url': f'/help/{locale.code}'}] if hit else []
    statement = (select(CoreKbTranslation, CoreKbAnswer).join(CoreKbAnswer, CoreKbAnswer.id == CoreKbTranslation.answer_id)
                 .where(CoreKbTranslation.locale_id == locale.id))
    if public:
        statement = statement.where(CoreKbAnswer.published_at.is_not(None), CoreKbAnswer.archived_at.is_(None))
        disabled = _disabled_native_categories(db)
        if disabled:
            statement = statement.where(CoreKbAnswer.category_id.not_in(disabled))
    for word in words:
        like = '%' + word.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        statement = statement.where(or_(func.lower(CoreKbTranslation.title).like(like, escape='\\'),
                                        func.lower(CoreKbTranslation.body_text).like(like, escape='\\')))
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
#
# D27 (Wave 3, G3): the public help centre is public-first — no sign-in
# wall for published articles — and carries the Priyo evergreen brand,
# a header nav with clear customer/staff paths, categories, search,
# article reading, a footer and a way back on every page (including
# 404s). Bangla chrome ships for the bn locale; dates render
# DD MMM YYYY in Asia/Dhaka.

HELP_STRINGS = {
    'en': {
        'brand': 'Priyo Help Centre', 'home': 'Help home', 'my_requests': 'My requests',
        'staff': 'Staff sign-in', 'new_request': 'New support request',
        'search_label': 'Search help articles', 'search_placeholder': 'Search help articles…',
        'search': 'Search', 'categories': 'Categories', 'articles': 'Articles',
        'no_articles': 'No articles have been published yet.',
        'no_articles_hint': 'You can still contact Priyo Support — open a new support request or use the support widget on our website.',
        'no_match': 'No articles match your search.',
        'results': 'Results for', 'back': 'Back to help home', 'updated': 'Last updated',
        'not_found': 'This help page does not exist.',
        'article_gone': 'This article is not available.',
        'section_gone': 'This section does not exist.',
        'footer': 'Priyo Support · Times shown in Asia/Dhaka.',
        'contact': 'Still need help?', 'language': 'Language',
        'comments': 'Comments', 'no_comments': 'No comments yet. Be the first to ask a question or suggest an improvement.',
        'add_comment': 'Add a comment', 'your_name': 'Your name',
        'comment_placeholder': 'Ask a question or suggest an improvement…',
        'post_comment': 'Post comment',
        'comment_note': 'Comments appear after a supervisor approves them, so yours will not show straight away.',
        'comment_received': 'Thank you — your comment was received and is waiting for approval.',
        'helpful_q': 'Was this article helpful?', 'helpful_yes': 'Yes, it helped', 'helpful_no': 'No, it did not help',
        'feedback_comment': 'What could be better? (optional)',
        'feedback_thanks': 'Thank you for your feedback.',
        'helpful_count': '{yes} of {total} readers found this article helpful.',
        'attachments': 'Attachments', 'download': 'Download',
        'comments_closed': 'Comments are closed for this article.',
    },
    'bn': {
        'brand': 'প্রিয় সহায়তা কেন্দ্র', 'home': 'সহায়তার মূল পাতা', 'my_requests': 'আমার অনুরোধ',
        'staff': 'কর্মী সাইন-ইন', 'new_request': 'নতুন সহায়তার অনুরোধ',
        'search_label': 'সহায়তার লেখা খুঁজুন', 'search_placeholder': 'সহায়তার লেখা খুঁজুন…',
        'search': 'খুঁজুন', 'categories': 'বিভাগ', 'articles': 'লেখা',
        'no_articles': 'এখনো কোনো লেখা প্রকাশিত হয়নি।',
        'no_articles_hint': 'তবুও প্রিয় সাপোর্টে যোগাযোগ করতে পারবেন — নতুন সহায়তার অনুরোধ খুলুন অথবা আমাদের ওয়েবসাইটের সাপোর্ট উইজেট ব্যবহার করুন।',
        'no_match': 'আপনার খোঁজের সঙ্গে কোনো লেখা মেলেনি।',
        'results': 'খোঁজের ফলাফল:', 'back': 'সহায়তার মূল পাতায় ফিরুন', 'updated': 'সর্বশেষ হালনাগাদ',
        'not_found': 'এই সহায়তার পাতাটি নেই।',
        'article_gone': 'এই লেখাটি পাওয়া যাচ্ছে না।',
        'section_gone': 'এই বিভাগটি নেই।',
        'footer': 'প্রিয় সাপোর্ট · সময় এশিয়া/ঢাকা অনুযায়ী দেখানো হয়েছে।',
        'contact': 'আরও সাহায্য দরকার?', 'language': 'ভাষা',
        'comments': 'মন্তব্য', 'no_comments': 'এখনো কোনো মন্তব্য নেই। প্রশ্ন করুন বা উন্নতির পরামর্শ দিন।',
        'add_comment': 'মন্তব্য যোগ করুন', 'your_name': 'আপনার নাম',
        'comment_placeholder': 'প্রশ্ন করুন বা উন্নতির পরামর্শ দিন…',
        'post_comment': 'মন্তব্য পাঠান',
        'comment_note': 'সুপারভাইজার অনুমোদন করলে মন্তব্য দেখা যাবে, তাই আপনার মন্তব্য এখনই দেখা যাবে না।',
        'comment_received': 'ধন্যবাদ — আপনার মন্তব্য পেয়েছি, অনুমোদনের অপেক্ষায় আছে।',
        'helpful_q': 'এই লেখাটি কি উপকারী ছিল?', 'helpful_yes': 'হ্যাঁ, উপকার হয়েছে', 'helpful_no': 'না, উপকার হয়নি',
        'feedback_comment': 'কী আরও ভালো করা যায়? (ঐচ্ছিক)',
        'feedback_thanks': 'আপনার মতামতের জন্য ধন্যবাদ।',
        'helpful_count': '{total} জন পাঠকের মধ্যে {yes} জন এই লেখাটি উপকারী পেয়েছেন।',
        'attachments': 'সংযুক্ত ফাইল', 'download': 'ডাউনলোড',
        'comments_closed': 'এই লেখায় মন্তব্য বন্ধ আছে।',
    },
}

# Priyo evergreen tokens (DESIGN.md): rail #063e2d, primary #196e4b,
# canvas #f7faf7, ink #263d2d, muted #617668, border #dce5df.
STYLE = """*{box-sizing:border-box}body{font:16px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif;color:#263d2d;background:#f7faf7;margin:0}
a{color:#196e4b}a:focus-visible,button:focus-visible,input:focus-visible{outline:2px solid #16865b;outline-offset:2px}
.help-header{background:#063e2d;color:#fff}.help-header-in{max-width:960px;margin:0 auto;padding:14px 20px;display:flex;flex-wrap:wrap;align-items:center;gap:10px 22px}
.help-brand{display:flex;align-items:center;gap:10px;color:#fff;text-decoration:none;font-weight:700;font-size:1.05rem}
.help-logo{display:grid;place-items:center;width:34px;height:34px;border-radius:9px;background:#fff;color:#063e2d;font-weight:800}
.help-nav{display:flex;flex-wrap:wrap;gap:6px 18px;margin-left:auto}.help-nav a{color:#bfd9c9;text-decoration:none;font-size:.95rem}
.help-nav a:hover,.help-nav a[aria-current]{color:#fff;text-decoration:underline}
main{max-width:960px;margin:0 auto;padding:28px 20px 56px}h1{font-size:1.7rem;line-height:1.25;margin:.2em 0 .5em;color:#263d2d}
h2{font-size:1.15rem;margin:1.5em 0 .4em}ul{padding-left:1.1em}li{margin:.35em 0}
.help-crumbs{font-size:.92rem;margin-bottom:14px;color:#617668}
.help-search{display:flex;flex-wrap:wrap;gap:8px;margin:18px 0 8px}.help-search input{flex:1 1 240px;min-height:44px;font:inherit;padding:8px 12px;border:1px solid #7a8d80;border-radius:7px;background:#fafcf9;color:#263d2d}
.help-search button,.help-cta{min-height:44px;font:inherit;padding:8px 16px;border-radius:7px;border:0;background:#196e4b;color:#fff;cursor:pointer;text-decoration:none;display:inline-flex;align-items:center}
.help-search button:hover,.help-cta:hover{background:#125b3c}
.help-categories{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:14px;margin:18px 0}
.help-category{background:#fff;border:1px solid #dce5df;border-radius:12px;padding:16px 18px}.help-category h2{margin:0 0 .4em}
.help-category ul{margin:0}.help-count{color:#617668;font-size:.88rem}
.article-content{background:#fff;border:1px solid #dce5df;border-radius:12px;padding:22px 26px;max-width:72ch;overflow-wrap:break-word}
.help-meta{color:#617668;font-size:.92rem}.help-empty{background:#fff;border:1px solid #dce5df;border-radius:12px;padding:22px 26px;max-width:72ch}
.help-contact{margin-top:28px;background:#eaf4ed;border:1px solid #cfe4d6;border-radius:12px;padding:18px 22px;max-width:72ch}
.help-footer{border-top:1px solid #dce5df;background:#fff}.help-footer-in{max-width:960px;margin:0 auto;padding:18px 20px;display:flex;flex-wrap:wrap;gap:8px 22px;color:#617668;font-size:.92rem}
.help-footer a{color:#196e4b}.langs{display:flex;flex-wrap:wrap;gap:6px 14px;margin-left:auto}
@media (max-width:480px){main{padding:20px 16px 44px}.help-nav{margin-left:0}.article-content,.help-empty{padding:16px}}
.help-feedback,.help-comments,.help-attachments{margin-top:28px;background:#fff;border:1px solid #dce5df;border-radius:12px;padding:18px 22px;max-width:72ch}
.help-feedback h2,.help-comments h2,.help-attachments h2{margin-top:0}
.help-comment{border-top:1px solid #e4ebe4;padding:12px 0}.help-comment:first-of-type{border-top:0}
.help-comment p{margin:.25em 0;white-space:pre-wrap;overflow-wrap:break-word}
.help-form label{display:block;margin:12px 0;font-weight:600}
.help-form input[type=text],.help-form textarea{display:block;width:100%;font:inherit;font-weight:400;margin-top:6px;padding:8px 12px;border:1px solid #7a8d80;border-radius:7px;background:#fafcf9;color:#263d2d}
.help-form button{min-height:44px;font:inherit;padding:8px 16px;margin:4px 8px 4px 0;border-radius:7px;border:1px solid #196e4b;background:#196e4b;color:#fff;cursor:pointer}
.help-form button.secondary{background:#fff;color:#196e4b}
.help-notice{background:#e5f3e9;border:1px solid #cfe4d6;border-radius:7px;padding:10px 14px}
.help-honeypot{position:absolute;left:-9999px;width:1px;height:1px;overflow:hidden}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}"""


def _strings(locale):
    return HELP_STRINGS['bn'] if (locale.code or '').lower().startswith('bn') else HELP_STRINGS['en']


def _dhaka_date(value):
    """DD MMM YYYY in Asia/Dhaka (UTC+06:00, no DST), e.g. 24 Dec 2026."""
    if value is None:
        return ''
    stamp = value if isinstance(value, datetime) else None
    if stamp is None:
        try:
            stamp = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        except ValueError:
            return ''
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return (stamp + timedelta(hours=6)).strftime('%d %b %Y')


def _page(locale, title, body, locales, *, current='home'):
    text = _strings(locale)
    code = html.escape(locale.code)
    switch = ' · '.join(
        f'<a href="/help/{html.escape(l.code)}" lang="{html.escape(l.code)}"'
        f'{" aria-current=\"true\"" if l.id == locale.id else ""}>{html.escape(l.title)}</a>' for l in locales)
    nav = (
        f'<nav class="help-nav" aria-label="Help">'
        f'<a href="/help/{code}"{" aria-current=\"page\"" if current == "home" else ""}>{text["home"]}</a>'
        f'<a href="/priyo/workspace/#portal">{text["my_requests"]}</a>'
        f'<a href="/priyo/workspace/#tickets">{text["staff"]}</a></nav>')
    contact = (
        f'<section class="help-contact"><h2>{text["contact"]}</h2>'
        f'<p><a class="help-cta" href="/priyo/workspace/#portal?new=1">{text["new_request"]}</a></p></section>')
    return (
        f'<!doctype html><html lang="{code}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{html.escape(title)} · {html.escape(text["brand"])}</title>'
        '<link rel="stylesheet" href="/help/assets/help.css"></head><body>'
        f'<header class="help-header"><div class="help-header-in">'
        f'<a class="help-brand" href="/help/{code}"><span class="help-logo" aria-hidden="true">P</span>{html.escape(text["brand"])}</a>'
        f'{nav}</div></header>'
        f'<main>{body}{contact}</main>'
        f'<footer class="help-footer"><div class="help-footer-in"><span>{text["footer"]}</span>'
        f'<a href="/help/{code}">{text["home"]}</a><a href="/priyo/workspace/#portal">{text["my_requests"]}</a>'
        f'<a href="/priyo/workspace/#tickets">{text["staff"]}</a>'
        f'<span class="langs" aria-label="{text["language"]}">{switch}</span></div></footer>'
        '</body></html>')


def _leading_id(segment):
    match = re.match(r'(\d{1,9})', segment or '')
    return int(match[1]) if match else None


# ------------------------------------------------------------------ reader interaction
#
# Approved comments, helpful votes and article attachments reach the
# public reader here (A2-D-1). Comments/feedback/stats/attachments are
# the same WorkspaceRecords the desk moderation and insights read
# (knowledge_manage), keyed by translation id in ``ticket_id`` — one
# store, so approving in Moderation is what makes a comment appear.

def _disabled_native_categories(db):
    """Native category ids a manager disabled (or recycled) in Manage
    knowledge. Disabling must hide the category and its articles from
    the public help centre and public search (A2-D-6); the desk still
    sees them so they can be re-enabled."""
    from ..db import WorkspaceRecord
    disabled = set()
    for row in db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_categories')):
        data = row.data or {}
        native_id = data.get('native_category_id')
        if type(native_id) is int and (data.get('active') is False or data.get('deleted')):
            disabled.add(native_id)
    return disabled


def _public_article(db, locale, category_id, answer_id):
    """(translation, answer) when the article is public in a live
    category, else None. The one gate every public reader route uses."""
    if category_id in _disabled_native_categories(db):
        return None
    return db.execute(
        select(CoreKbTranslation, CoreKbAnswer)
        .join(CoreKbAnswer, CoreKbAnswer.id == CoreKbTranslation.answer_id)
        .where(CoreKbTranslation.locale_id == locale.id,
               CoreKbAnswer.id == answer_id,
               CoreKbAnswer.category_id == category_id,
               CoreKbAnswer.published_at.is_not(None),
               CoreKbAnswer.archived_at.is_(None))).first()


def _comments_enabled(db, answer_id):
    """The draft's "let readers comment" choice, when a published draft
    recorded one. Articles with no draft (seeded/imported) accept
    comments: moderation still gates every one before it shows."""
    from ..db import WorkspaceRecord
    for row in db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_drafts')):
        data = row.data or {}
        if data.get('native_answer_id') == answer_id and data.get('status') == 'published':
            return bool(data.get('add_as_feedback', True))
    return True


def _approved_comments(db, translation_id):
    from ..db import WorkspaceRecord
    rows = db.scalars(select(WorkspaceRecord).where(
        WorkspaceRecord.kind == 'knowledge_comments',
        WorkspaceRecord.ticket_id == translation_id)
        .order_by(WorkspaceRecord.created_at)).all()
    return [r for r in rows if (r.data or {}).get('status') == 'approved']


def _article_attachments(db, translation_id):
    from ..db import WorkspaceRecord
    return db.scalars(select(WorkspaceRecord).where(
        WorkspaceRecord.kind == 'knowledge_article_attachments',
        WorkspaceRecord.ticket_id == translation_id)).all()


def _helpful_counts(db, translation_id):
    from ..db import WorkspaceRecord
    row = db.scalar(select(WorkspaceRecord).where(
        WorkspaceRecord.kind == 'knowledge_stats',
        WorkspaceRecord.ticket_id == translation_id))
    data = (row.data or {}) if row else {}
    return data.get('helpful_yes', 0), data.get('helpful_no', 0)


def _reader_section(db, locale, translation, answer, notice):
    """Attachments + helpful vote + approved comments + comment form."""
    text = _strings(locale)
    base = f'/help/{locale.code}/{answer.category_id}/{answer.id}'
    parts = []
    attachments = _article_attachments(db, translation.id)
    if attachments:
        items = ''.join(
            f'<li><a href="{base}/attachments/{quote(str((r.data or {}).get("filename") or ""), safe="")}">'
            f'{html.escape(str((r.data or {}).get("filename") or "Attachment"))}</a> '
            f'<span class="help-count">({text["download"]})</span></li>' for r in attachments)
        parts.append(f'<section class="help-attachments"><h2>{text["attachments"]}</h2><ul>{items}</ul></section>')
    yes, no = _helpful_counts(db, translation.id)
    total = yes + no
    count = (f'<p class="help-meta">{text["helpful_count"].format(yes=yes, total=total)}</p>'
             if total else '')
    thanks = (f'<p class="help-notice" role="status">{text["feedback_thanks"]}</p>'
              if notice.get('feedback') == 'thanks' else '')
    parts.append(
        f'<section class="help-feedback"><h2>{text["helpful_q"]}</h2>{count}{thanks}'
        f'<form class="help-form" method="post" action="{base}/feedback">'
        f'<label>{text["feedback_comment"]}'
        f'<textarea name="comment" rows="2" maxlength="4000"></textarea></label>'
        f'<label class="help-honeypot" aria-hidden="true">Website'
        f'<input type="text" name="website" tabindex="-1" autocomplete="off"></label>'
        f'<button type="submit" name="helpful" value="yes">{text["helpful_yes"]}</button>'
        f'<button type="submit" name="helpful" value="no" class="secondary">{text["helpful_no"]}</button>'
        f'</form></section>')
    comments = _approved_comments(db, translation.id)
    rendered = ''.join(
        f'<div class="help-comment"><p><strong>{html.escape(str((r.data or {}).get("author_name") or "Reader"))}</strong> '
        f'<span class="help-meta">{_dhaka_date(r.created_at)}</span></p>'
        f'<p>{html.escape(str((r.data or {}).get("body") or ""))}</p></div>' for r in comments)
    received = (f'<p class="help-notice" role="status">{text["comment_received"]}</p>'
                if notice.get('comment') == 'pending' else '')
    if _comments_enabled(db, answer.id):
        form = (
            f'<form class="help-form" method="post" action="{base}/comments">'
            f'<label>{text["your_name"]}<input type="text" name="name" maxlength="80" required autocomplete="name"></label>'
            f'<label>{text["add_comment"]}'
            f'<textarea name="body" rows="3" minlength="3" maxlength="4000" required '
            f'placeholder="{html.escape(text["comment_placeholder"])}"></textarea></label>'
            f'<label class="help-honeypot" aria-hidden="true">Website'
            f'<input type="text" name="website" tabindex="-1" autocomplete="off"></label>'
            f'<p class="help-meta">{text["comment_note"]}</p>'
            f'<button type="submit">{text["post_comment"]}</button></form>')
    else:
        form = f'<p class="help-meta">{text["comments_closed"]}</p>'
    parts.append(
        f'<section class="help-comments" id="comments"><h2>{text["comments"]} ({len(comments)})</h2>'
        f'{received}{rendered or '<p>' + text['no_comments'] + '</p>'}{form}</section>')
    return ''.join(parts)


def render_help(db, path, query=''):
    """(status, content_type, body, location) for a public help-centre path. Public articles only.

    ``query`` is the search text, or a dict of query params (q plus the
    comment/feedback notices the reader forms redirect back with).
    """
    params = query if isinstance(query, dict) else {'q': query or ''}
    if path in ('/help', '/help/'):
        primary = _locale(db, None)
        return 302, '', '', f'/help/{primary.code}'
    if path == '/help/assets/help.css':
        return 200, 'text/css', STYLE, None
    parts = [p for p in path.split('/') if p][1:]
    locale = _locale(db, parts[0]) if parts else None
    locales = list(db.scalars(select(CoreKbLocale).where(CoreKbLocale.active.is_(True)).order_by(CoreKbLocale.id)))
    if locale is None or len(parts) > 3:
        fallback = locales[0] if locales else CoreKbLocale(code='en-us', title='Priyo Help Center')
        text = _strings(fallback)
        body = f'<h1>{text["not_found"]}</h1><p><a href="/help">{text["back"]}</a></p>'
        return 404, 'text/html', _page(fallback, text['not_found'], body, locales, current=''), None
    text = _strings(locale)
    disabled = _disabled_native_categories(db)
    public = (select(CoreKbTranslation, CoreKbAnswer).join(CoreKbAnswer, CoreKbAnswer.id == CoreKbTranslation.answer_id)
              .where(CoreKbTranslation.locale_id == locale.id, CoreKbAnswer.published_at.is_not(None), CoreKbAnswer.archived_at.is_(None)))
    if disabled:
        public = public.where(CoreKbAnswer.category_id.not_in(disabled))
    lid = str(locale.id)
    if len(parts) == 3:
        answer_id, category_id = _leading_id(parts[2]), _leading_id(parts[1])
        row = db.execute(public.where(CoreKbAnswer.id == (answer_id or -1), CoreKbAnswer.category_id == (category_id or -1))).first()
        if row is None:
            body = f'<h1>{text["article_gone"]}</h1><p><a href="/help/{locale.code}">{text["back"]}</a></p>'
            return 404, 'text/html', _page(locale, text['article_gone'], body, locales, current=''), None
        translation, answer = row
        category = db.get(CoreKbCategory, answer.category_id)
        category_title = html.escape((category.titles or {}).get(lid, '') or text['articles']) if category else text['articles']
        crumb = (f'<nav class="help-crumbs" aria-label="Breadcrumb"><a href="/help/{locale.code}">{text["home"]}</a> › '
                 f'<a href="/help/{locale.code}/{answer.category_id}">{category_title}</a></nav>')
        updated = _dhaka_date(answer.updated_at or answer.published_at)
        meta = f'<p class="help-meta">{text["updated"]}: {updated} (Asia/Dhaka)</p>' if updated else ''
        body = (f'{crumb}<article><h1>{html.escape(translation.title)}</h1>{meta}'
                f'<div class="article-content">{translation.body}</div></article>'
                + _reader_section(db, locale, translation, answer, params)
                + f'<p><a href="/help/{locale.code}">{text["back"]}</a></p>')
        return 200, 'text/html', _page(locale, translation.title, body, locales, current=''), None
    categories = [c for c in db.scalars(select(CoreKbCategory).order_by(CoreKbCategory.position, CoreKbCategory.id))
                  if c.id not in disabled]
    single = None
    if len(parts) == 2:
        category_id = _leading_id(parts[1])
        categories = [c for c in categories if c.id == category_id]
        if not categories:
            body = f'<h1>{text["section_gone"]}</h1><p><a href="/help/{locale.code}">{text["back"]}</a></p>'
            return 404, 'text/html', _page(locale, text['section_gone'], body, locales, current=''), None
        single = categories[0]
    rows = db.execute(public.order_by(CoreKbAnswer.position, CoreKbAnswer.id)).all()
    q = unicodedata.normalize('NFC', str(params.get('q') or '').strip())[:160]
    form = (f'<form class="help-search" action="/help/{locale.code}" method="get" role="search">'
            f'<label for="q" hidden>{text["search_label"]}</label>'
            f'<input id="q" name="q" type="search" value="{html.escape(q)}" placeholder="{text["search_placeholder"]}" '
            f'aria-label="{text["search_label"]}"> <button type="submit">{text["search"]}</button></form>')
    if q:
        found = search(db, query=q, locale_code=locale.code, public=True, limit=30)
        items = ''.join(f'<li><a href="{html.escape(d["url"])}">{d["title"]}</a></li>' for d in found)
        sections = (f'<h2>{text["results"]} “{html.escape(q)}”</h2>'
                    + (f'<ul>{items}</ul>' if items else f'<div class="help-empty"><p>{text["no_match"]}</p></div>'))
        heading = html.escape(locale.title)
    elif single is not None:
        title = html.escape((single.titles or {}).get(lid) or text['articles'])
        items = ''.join(f'<li><a href="/help/{locale.code}/{single.id}/{a.id}">{html.escape(t.title)}</a></li>'
                        for t, a in rows if a.category_id == single.id)
        sections = (f'<nav class="help-crumbs" aria-label="Breadcrumb"><a href="/help/{locale.code}">{text["home"]}</a> › {title}</nav>'
                    + (f'<ul>{items}</ul>' if items else
                       f'<div class="help-empty"><p>{text["no_articles"]}</p><p>{text["no_articles_hint"]}</p></div>'))
        heading = title
    else:
        cards = ''
        for category in categories:
            mine = [(t, a) for t, a in rows if a.category_id == category.id]
            if not mine:
                continue
            title = html.escape((category.titles or {}).get(lid) or text['articles'])
            items = ''.join(f'<li><a href="/help/{locale.code}/{category.id}/{a.id}">{html.escape(t.title)}</a></li>'
                            for t, a in mine[:8])
            cards += (f'<section class="help-category"><h2><a href="/help/{locale.code}/{category.id}">{title}</a></h2>'
                      f'<p class="help-count">{len(mine)} {text["articles"]}</p><ul>{items}</ul></section>')
        sections = (f'<h2>{text["categories"]}</h2><div class="help-categories">{cards}</div>' if cards else
                    f'<div class="help-empty"><p>{text["no_articles"]}</p><p>{text["no_articles_hint"]}</p></div>')
        heading = html.escape(locale.title)
    return 200, 'text/html', _page(locale, locale.title, f'<h1>{heading}</h1>{form}{sections}', locales), None


def _as_httpx(status, content_type, body, location):
    headers = {'location': location} if location else {'content-type': f'{content_type}; charset=utf-8'}
    return httpx.Response(status, content=body.encode('utf-8'), headers=headers)


@endpoint('GET', '/help', signed_in=False)
def help_root(ctx, path):
    return _as_httpx(*render_help(ctx.db, '/help'))


@endpoint('GET', '/help/{rest}', signed_in=False)
def help_page(ctx, path):
    return _as_httpx(*render_help(ctx.db, path, {k: ctx.query.get(k) for k in ('q', 'comment', 'feedback')}))


# The same pages for browsers, served by the bridge when it runs the local core (Caddy sends /help here).
router = APIRouter()


def _serve(request: Request, path: str):
    if request.app.state.config.core_backend != 'local':
        raise HTTPException(404, 'Not found')
    with request.app.state.sessions() as db:
        status, content_type, body, location = render_help(db, path, dict(request.query_params))
    if location:
        return RedirectResponse(location, status_code=status)
    headers = {'Cache-Control': 'public, max-age=300' if content_type == 'text/css' else 'no-cache'}
    if content_type == 'text/html':
        return HTMLResponse(body, status_code=status, headers=headers)
    return Response(body, status_code=status, media_type=content_type, headers=headers)


@router.get('/help', include_in_schema=False)
def public_root(request: Request):
    return _serve(request, '/help')




_reader_hits = defaultdict(deque)


def _reader_rate_check(request, kind, limit):
    now = time.time()
    hits = _reader_hits[(kind, request.client.host if request.client else '')]
    while hits and hits[0] < now - 3600:
        hits.popleft()
    if len(hits) >= limit:
        raise HTTPException(429, 'Too many submissions from here. Wait a while and try again.')
    hits.append(now)


async def _reader_form(request):
    """One urlencoded reader form, same-origin only, honeypot checked."""
    origin = request.headers.get('origin')
    if origin and urlsplit(origin).netloc != request.headers.get('host', ''):
        raise HTTPException(403, 'This form must be submitted from the help centre.')
    body = await request.body()
    if len(body) > 32768:
        raise HTTPException(413, 'That submission is too large.')
    fields = {k: v[0] for k, v in parse_qs(body.decode('utf-8', 'replace')).items()}
    if (fields.get('website') or '').strip():
        raise HTTPException(422, 'Your submission could not be accepted.')
    return fields


def _reader_target(request, locale_code, category_id, answer_id):
    if request.app.state.config.core_backend != 'local':
        raise HTTPException(404, 'Not found')
    db = request.app.state.sessions()
    locale = _locale(db, locale_code)
    row = _public_article(db, locale, category_id, answer_id) if locale else None
    if row is None:
        db.close()
        raise HTTPException(404, 'This article is not available.')
    return db, locale, row[0], row[1]


@router.post('/help/{locale_code}/{category_id}/{answer_id}/comments', include_in_schema=False)
async def public_comment(locale_code: str, category_id: int, answer_id: int, request: Request):
    """A reader comment: stored pending, shown only after moderation."""
    from ..db import WorkspaceRecord
    fields = await _reader_form(request)
    _reader_rate_check(request, 'comment', 5)
    name = (fields.get('name') or '').strip()[:80]
    body = (fields.get('body') or '').strip()
    if not name or not 3 <= len(body) <= 4000:
        raise HTTPException(422, 'Give your name and a comment of at least 3 characters.')
    db, locale, translation, answer = _reader_target(request, locale_code, category_id, answer_id)
    try:
        if not _comments_enabled(db, answer.id):
            raise HTTPException(403, 'Comments are closed for this article.')
        db.add(WorkspaceRecord(
            id=secrets.token_hex(16), kind='knowledge_comments', group_id=0,
            ticket_id=translation.id, author_id=0,
            data={'body': body, 'author_name': name, 'status': 'pending',
                  'moderated_by': None, 'source': 'help_centre'}))
        db.commit()
    finally:
        db.close()
    return RedirectResponse(
        f'/help/{locale.code}/{category_id}/{answer_id}?comment=pending#comments', status_code=303)


@router.post('/help/{locale_code}/{category_id}/{answer_id}/feedback', include_in_schema=False)
async def public_feedback(locale_code: str, category_id: int, answer_id: int, request: Request):
    """A helpful / not-helpful vote plus an optional comment. Feeds the
    same stats + feedback records the desk Insights tab reads."""
    from ..db import WorkspaceRecord
    fields = await _reader_form(request)
    _reader_rate_check(request, 'feedback', 20)
    helpful = fields.get('helpful')
    if helpful not in ('yes', 'no'):
        raise HTTPException(422, 'Choose whether this article helped.')
    comment = (fields.get('comment') or '').strip()[:4000]
    db, locale, translation, answer = _reader_target(request, locale_code, category_id, answer_id)
    try:
        stats = db.scalar(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_stats',
            WorkspaceRecord.ticket_id == translation.id))
        if stats is None:
            stats = WorkspaceRecord(
                id=secrets.token_hex(16), kind='knowledge_stats', group_id=0,
                ticket_id=translation.id, author_id=0,
                data={'views': 0, 'likes': 0, 'dislikes': 0,
                      'helpful_yes': 0, 'helpful_no': 0})
            db.add(stats)
        data = dict(stats.data or {})
        key = 'helpful_yes' if helpful == 'yes' else 'helpful_no'
        data[key] = data.get(key, 0) + 1
        stats.data = data
        stats.updated_at = utcnow()
        stats.version = (stats.version or 0) + 1
        db.add(WorkspaceRecord(
            id=secrets.token_hex(16), kind='knowledge_feedback', group_id=0,
            ticket_id=translation.id, author_id=0,
            data={'helpful': helpful == 'yes', 'comment': comment,
                  'author_name': 'Help centre reader', 'source': 'help_centre'}))
        db.commit()
    finally:
        db.close()
    return RedirectResponse(
        f'/help/{locale.code}/{category_id}/{answer_id}?feedback=thanks', status_code=303)


@router.get('/help/{locale_code}/{category_id}/{answer_id}/attachments/{filename}',
            include_in_schema=False)
def public_attachment(locale_code: str, category_id: int, answer_id: int,
                      filename: str, request: Request):
    """A public article's attachment, scan-gated before release."""
    from ..attachments import download_headers, scan
    db, locale, translation, answer = _reader_target(request, locale_code, category_id, answer_id)
    try:
        row = next((r for r in _article_attachments(db, translation.id)
                    if (r.data or {}).get('filename') == filename), None)
        if row is None:
            raise HTTPException(404, 'Attachment not found on this article.')
        stored = row.data or {}
        content = base64.b64decode(stored.get('data') or '')
    finally:
        db.close()
    scan(request, content)
    return Response(content=content,
                    media_type=stored.get('mime-type') or 'application/octet-stream',
                    headers=download_headers(filename))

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
