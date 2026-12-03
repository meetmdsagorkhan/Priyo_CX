"""In-app knowledge base authoring: draft -> approve -> publish -> revoke.

Editorial approval and publication are separate steps, and approval
never publishes anything by itself:

* ``POST /drafts`` — any agent with group write access drafts, in
  English and optionally Bengali (``translations``), with governance
  metadata (category, review/expiry dates, related articles,
  attachments).
* ``POST /drafts/{id}/approve`` — a supervisor approves. The approver
  must differ from the author (four-eyes: an author cannot approve
  their own draft).
* ``POST /drafts/{id}/publish`` — a supervisor with the native
  ``knowledge_base.editor`` permission publishes an *approved* draft
  through the native knowledge API (see ``knowledge_publish``). The
  draft stays ``approved`` — never ``published`` — unless native
  creation + visibility change both succeed *and* a re-read of the
  native init bundle classifies the answer as published/internal.
  There is no code path that returns 200 ``published`` while the
  native article is still a draft.
* ``POST /drafts/{id}/revoke`` and ``POST /knowledge/{id}/revoke``
  — a supervisor archives the native answer (``archived_at``). The
  re-read must classify it ``archived`` before the bridge records
  the revocation; a revoked article then disappears from the agent
  library (``inbox.knowledge`` excludes archived articles) and from
  the public portal/widget search (native public search only returns
  currently published answers).

Publication decision: see ``knowledge_publish`` module docstring.
Live native verification is deferred to CI (``scripts/test_native.py``
publish/revoke probe); local tests use a test double for the native
API and prove the state machine, the permission gates and the
visibility re-read — not a live Zammad.
"""
import base64
import re
import secrets
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import Field, model_validator
from sqlalchemy import select

from .attachments import Upload, prepare_uploads, scan
from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .inbox import knowledge_assets, knowledge_rows
from .knowledge_publish import (
    KNOWLEDGE_BASE_ID,
    NativeKnowledgeError,
    create_native_answer,
    resolve_locale_ids,
    set_answer_visibility,
    translation_ids_for_answer,
    verify_visibility,
)
from .native import identity, manager, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk/knowledge')

LOCALE_PATTERN = r'^[a-z]{2,3}(?:-[a-z0-9]{2,8})?$'
DATE_PATTERN = re.compile(r'^\d{4}-\d{2}-\d{2}$')
MAX_RELATED = 10
MAX_ATTACHMENTS = 3


def _parse_date(value, field):
    if value is None:
        return None
    if not isinstance(value, str) or not DATE_PATTERN.match(value):
        raise HTTPException(422, f'{field} must be a YYYY-MM-DD date.')
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise HTTPException(422, f'{field} must be a valid calendar date.') from None


def _governance_flags(data):
    today = utcnow().date()
    review_at = _parse_date(data.get('review_at'), 'review_at') if data.get('review_at') else None
    expires_at = _parse_date(data.get('expires_at'), 'expires_at') if data.get('expires_at') else None
    return {
        'review_overdue': bool(review_at and review_at < today and data.get('status') in ('draft', 'approved', 'published')),
        'expired': bool(expires_at and expires_at < today and data.get('status') in ('draft', 'approved', 'published')),
    }


def draft_view(row):
    data = dict(row.data or {})
    attachments = data.get('attachments') or []
    return {
        'id': row.id, 'group_id': row.group_id, 'author_id': row.author_id,
        'title': data.get('title'), 'body': data.get('body'),
        'audience': data.get('audience'), 'locale': data.get('locale'),
        'translations': data.get('translations') or [],
        'category_id': data.get('category_id'),
        'review_at': data.get('review_at'), 'expires_at': data.get('expires_at'),
        'related_article_ids': data.get('related_article_ids') or [],
        'related_unresolved': data.get('related_unresolved') or [],
        'attachments': [{'filename': a.get('filename'), 'size': a.get('size'), 'mime-type': a.get('mime-type')}
                        for a in attachments if isinstance(a, dict)],
        'status': data.get('status'), 'approved_by': data.get('approved_by'),
        'native_answer_id': data.get('native_answer_id'),
        'native_translation_ids': data.get('native_translation_ids') or {},
        'published_at': data.get('published_at'),
        'updated_at': timestamp(row.updated_at),
        **_governance_flags(data),
    }


def _require_editor(user):
    # Native knowledge editing is a distinct permission
    # (``knowledge_base.editor``); a ticket-agent or admin-only session
    # must not publish or revoke native articles through the bridge.
    if 'knowledge_base.editor' not in user.permissions:
        raise HTTPException(403, 'A native knowledge-base editor must perform this action.')


def _get_draft(db, draft_id):
    row = db.get(WorkspaceRecord, draft_id)
    if row is None or row.kind != 'knowledge_drafts':
        raise HTTPException(404, 'Knowledge draft not found.')
    return row


def _audit(db, row, user, action, detail=None):
    db.add(WorkspaceAudit(id=secrets.token_hex(16), record_id=row.id, actor_id=user.id,
                          action=action, detail=detail or {}))


class KnowledgeTranslation(StrictModel):
    locale: str = Field(pattern=LOCALE_PATTERN)
    title: str = Field(min_length=3, max_length=240)
    body: str = Field(min_length=10, max_length=20000)


class KnowledgeDraftPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    title: str = Field(min_length=3, max_length=240)
    body: str = Field(min_length=10, max_length=20000)
    audience: str = Field(default='internal', pattern='^(public|internal)$')
    locale: str = Field(default='en-us', pattern=LOCALE_PATTERN)
    category_id: int | None = Field(default=None, gt=0)
    translations: list[KnowledgeTranslation] = Field(default_factory=list, max_length=5)
    review_at: str | None = None
    expires_at: str | None = None
    related_article_ids: list[int] = Field(default_factory=list, max_length=MAX_RELATED)

    @model_validator(mode='after')
    def _governance(self):
        locales = [t.locale for t in self.translations]
        if self.locale in locales:
            raise ValueError('The primary locale must not repeat a translation locale.')
        if len(set(locales)) != len(locales):
            raise ValueError('Each translation locale may appear only once.')
        review = _parse_date(self.review_at, 'review_at')
        expires = _parse_date(self.expires_at, 'expires_at')
        if review and expires and review > expires:
            raise ValueError('review_at must be on or before expires_at.')
        if any(type(value) is not int or value <= 0 for value in self.related_article_ids):
            raise ValueError('Related articles must be positive native article ids.')
        self.related_article_ids = sorted(set(self.related_article_ids))
        return self


@router.get('/drafts')
def list_drafts(request: Request, user=Depends(identity)):
    readable = {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}
    if not readable:
        return {'items': []}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'knowledge_drafts', WorkspaceRecord.group_id.in_(readable))
            .order_by(WorkspaceRecord.updated_at.desc())
        ))
    return {'items': [draft_view(r) for r in rows]}


@router.post('/drafts', status_code=201, dependencies=[Depends(mutation)])
def create_draft(payload: KnowledgeDraftPayload, request: Request, user=Depends(identity)):
    user.group(payload.group_id, write=True)
    data = {**payload.model_dump(), 'status': 'draft', 'approved_by': None,
            'attachments': [], 'native_answer_id': None, 'native_translation_ids': {}, 'published_at': None}
    row = WorkspaceRecord(id=secrets.token_hex(16), kind='knowledge_drafts', group_id=payload.group_id,
                          ticket_id=None, author_id=user.id, data=data)
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return draft_view(row)


@router.post('/drafts/{draft_id}/approve', dependencies=[Depends(mutation)])
def approve_draft(draft_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = _get_draft(db, draft_id)
        user.group(row.group_id, write=True)
        if row.author_id == user.id:
            raise HTTPException(403, 'The draft author cannot approve their own draft.')
        if row.data.get('status') != 'draft':
            raise HTTPException(409, 'Only a draft can be approved.')
        data = dict(row.data)
        data['status'] = 'approved'
        data['approved_by'] = user.id
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        _audit(db, row, user, 'knowledge.approved', {'audience': data['audience']})
    return {'id': row.id, 'status': 'approved', 'approved_by': user.id}


def _translations_for_publish(data):
    primary = {'locale': data['locale'], 'title': data['title'], 'body': data['body']}
    return [primary, *({'locale': t['locale'], 'title': t['title'], 'body': t['body']}
                         for t in (data.get('translations') or []))]


def _publish_native(user, data):
    """Create + publish the native answer; returns (answer_id, translation_ids, unresolved_related).

    Raises HTTPException(502) on any native failure, without changing
    the draft. The caller re-reads native state before recording
    anything as published.
    """
    category_id = data.get('category_id')
    if not category_id:
        raise HTTPException(409, 'Add a native category before publishing this draft.')
    translations = _translations_for_publish(data)
    try:
        locale_ids = resolve_locale_ids(user.client)
        answer_id = create_native_answer(user.client, kb_id=KNOWLEDGE_BASE_ID, category_id=category_id,
                                         translations=translations, locale_ids=locale_ids)
        set_answer_visibility(user.client, kb_id=KNOWLEDGE_BASE_ID, answer_id=answer_id,
                              visibility='public' if data.get('audience') == 'public' else 'internal')
        assets = knowledge_assets(user)
    except NativeKnowledgeError as error:
        raise HTTPException(502, f'Native knowledge publication did not complete: {error}') from error
    expected = 'public' if data.get('audience') == 'public' else 'internal'
    if not verify_visibility(assets, answer_id, expected):
        raise HTTPException(502, 'Native knowledge publication could not be confirmed. The draft was not published.')
    related = set(data.get('related_article_ids') or [])
    unresolved = []
    if related:
        known = {row['id'] for row in knowledge_rows(assets)}
        unresolved = sorted(related - known)
    by_locale = translation_ids_for_answer(assets, answer_id)
    return answer_id, {str(k): v for k, v in by_locale.items()}, unresolved


@router.post('/drafts/{draft_id}/publish', dependencies=[Depends(mutation)])
def publish_draft(draft_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions() as db:
        row = _get_draft(db, draft_id)
        user.group(row.group_id, write=True)
        if row.data.get('status') != 'approved':
            raise HTTPException(409, 'Only an approved draft can be published. Approve it first.')
        _require_editor(user)
        data = dict(row.data)
    # Native calls happen outside the DB transaction: a native failure
    # must not leave a half-written local record behind.
    answer_id, translation_ids, unresolved = _publish_native(user, data)
    with request.app.state.sessions.begin() as db:
        row = _get_draft(db, draft_id)
        data = dict(row.data)
        if data.get('status') != 'approved':
            raise HTTPException(409, 'This draft changed while publication was in progress. It was not published.')
        data['status'] = 'published'
        data['native_answer_id'] = answer_id
        data['native_translation_ids'] = translation_ids
        data['published_at'] = utcnow().isoformat().replace('+00:00', 'Z')
        if unresolved:
            data['related_article_ids'] = sorted(set(data.get('related_article_ids') or []) - set(unresolved))
            data['related_unresolved'] = unresolved
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        _audit(db, row, user, 'knowledge.published',
               {'audience': data['audience'], 'native_answer_id': answer_id})
    return draft_view(row)


def _revoke_native(user, answer_id):
    try:
        set_answer_visibility(user.client, kb_id=KNOWLEDGE_BASE_ID, answer_id=answer_id, visibility='archived')
        assets = knowledge_assets(user)
    except NativeKnowledgeError as error:
        raise HTTPException(502, f'Native knowledge revocation did not complete: {error}') from error
    if not verify_visibility(assets, answer_id, 'archived'):
        raise HTTPException(502, 'Native knowledge revocation could not be confirmed. The article was not revoked.')
    return assets


@router.post('/drafts/{draft_id}/revoke', dependencies=[Depends(mutation)])
def revoke_draft(draft_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions() as db:
        row = _get_draft(db, draft_id)
        user.group(row.group_id, write=True)
        if row.data.get('status') != 'published' or not row.data.get('native_answer_id'):
            raise HTTPException(409, 'Only a published draft can be revoked.')
        _require_editor(user)
        answer_id = row.data['native_answer_id']
    _revoke_native(user, answer_id)
    with request.app.state.sessions.begin() as db:
        row = _get_draft(db, draft_id)
        data = dict(row.data)
        if data.get('status') != 'published':
            raise HTTPException(409, 'This draft changed while revocation was in progress.')
        data['status'] = 'revoked'
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        _audit(db, row, user, 'knowledge.revoked', {'native_answer_id': answer_id})
    return draft_view(row)


@router.post('/{translation_id}/revoke', dependencies=[Depends(mutation)])
def revoke_native_article(translation_id: int, request: Request, user=Depends(manager)):
    """Revoke a native article by translation id (not only draft-originated ones)."""
    _require_editor(user)
    rows = knowledge_rows(knowledge_assets(user))
    row = next((r for r in rows if r['id'] == translation_id), None)
    if row is None:
        raise HTTPException(404, 'Knowledge article not found or not accessible.')
    if row['visibility'] == 'archived':
        raise HTTPException(409, 'This article is already revoked.')
    _revoke_native(user, row['answer_id'])
    return {'id': translation_id, 'answer_id': row['answer_id'], 'status': 'revoked'}


@router.post('/drafts/{draft_id}/attachments', status_code=201, dependencies=[Depends(mutation)])
def add_draft_attachment(draft_id: str, payload: Upload, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = _get_draft(db, draft_id)
        user.group(row.group_id, write=True)
        if row.data.get('status') not in ('draft', 'approved'):
            raise HTTPException(409, 'Attachments can only be added while a draft is being authored or approved.')
        data = dict(row.data)
        existing = list(data.get('attachments') or [])
        if len(existing) >= MAX_ATTACHMENTS:
            raise HTTPException(409, 'A draft holds at most 3 attachments.')
        # prepare_uploads returns [(meta, raw_bytes), ...]; unpack the
        # single tuple — do not index into the raw bytes.
        prepared = prepare_uploads([payload])
        stored, raw = prepared[0]
        scan(request, raw)
        stored = dict(stored)
        stored['size'] = len(raw)
        existing.append(stored)
        data['attachments'] = existing
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        _audit(db, row, user, 'knowledge.attachment_added', {'filename': stored['filename']})
    return {'filename': stored['filename'], 'size': stored['size'], 'mime-type': stored['mime-type']}


@router.get('/drafts/{draft_id}/attachments/{filename}')
def download_draft_attachment(draft_id: str, filename: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = _get_draft(db, draft_id)
        user.group(row.group_id)
        stored = next((a for a in (row.data.get('attachments') or []) if a.get('filename') == filename), None)
        if stored is None:
            raise HTTPException(404, 'Attachment not found on this draft.')
        content = base64.b64decode(stored['data'])
    from .attachments import download_headers

    return Response(content=content, media_type=stored.get('mime-type') or 'application/octet-stream',
                    headers=download_headers(filename))
