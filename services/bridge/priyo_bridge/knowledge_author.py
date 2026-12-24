"""In-app knowledge base authoring: draft -> approve -> publish -> revoke.

Editorial approval and publication are separate steps, and approval
never publishes anything by itself:

* ``POST /drafts`` — any agent with group write access drafts, in
  English and optionally Bengali (``translations``), with governance
  metadata (category, review/expiry dates, related articles,
  attachments).
* ``POST /drafts/{id}/approve`` — a supervisor approves. The approver
  must differ from the author (four-eyes), except when no other
  manager exists in the workspace: then the sole manager may
  self-approve with an explicit acknowledgement, recorded in the
  audit log as ``knowledge.self_approved`` (D53). Categories are
  chosen from the picker (``bridge_category_id``); the native
  category id is resolved server-side, never typed by hand.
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

Increment 21 additions (Zoho rebuild — article depth, not a
publication change):

* Drafts carry SEO fields (``seo_title`` / ``seo_keywords`` /
  ``seo_description``), ``tags``, a staff audience (``visible_to``:
  all agents, named departments, or public) and an ``add_as_feedback``
  toggle. These are bridge-side editorial fields; they do not change
  the native publication contract.
* ``PATCH /drafts/{id}`` edits a draft or approved draft. Each edit
  snapshots the previous title/body into ``versions`` (latest 20),
  which the article HISTORY tab reads.
* ``POST /knowledge/{id}/edit-draft`` starts a new draft from a
  published article. Publishing it updates the *same* native answer
  (``knowledge_publish.update_native_answer``) instead of creating a
  duplicate.
* ``POST /drafts/{id}/recycle`` and ``POST /knowledge/{id}/recycle``
  move an article to the recycle bin (``knowledge_manage`` owns the
  restore / purge side). A published article is revoked natively
  first, exactly like ``revoke``.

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
from .inbox import knowledge_article, knowledge_assets, knowledge_rows
from .knowledge_publish import (
    KNOWLEDGE_BASE_ID,
    NativeKnowledgeError,
    create_native_answer,
    resolve_locale_ids,
    set_answer_visibility,
    translation_ids_for_answer,
    update_native_answer,
    verify_visibility,
)
from .native import identity, manager, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk/knowledge')

LOCALE_PATTERN = r'^[a-z]{2,3}(?:-[a-z0-9]{2,8})?$'
DATE_PATTERN = re.compile(r'^\d{4}-\d{2}-\d{2}$')
MAX_RELATED = 10
MAX_TAGS = 10
MAX_VERSIONS = 20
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


def _tags_valid(tags):
    return (isinstance(tags, list) and len(tags) <= MAX_TAGS
            and all(isinstance(tag, str) and 1 <= len(tag) <= 40 for tag in tags))


def draft_view(row):
    data = dict(row.data or {})
    attachments = data.get('attachments') or []
    return {
        'id': row.id, 'group_id': row.group_id, 'author_id': row.author_id,
        'title': data.get('title'), 'body': data.get('body'),
        'audience': data.get('audience'), 'locale': data.get('locale'),
        'translations': data.get('translations') or [],
        'category_id': data.get('category_id'),
        'bridge_category_id': data.get('bridge_category_id'),
        'category_name': data.get('category_name'),
        'self_approved': bool(data.get('self_approved')),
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
        'tags': data.get('tags') or [],
        'seo_title': data.get('seo_title'), 'seo_keywords': data.get('seo_keywords'),
        'seo_description': data.get('seo_description'),
        'visible_to': data.get('visible_to', 'agents'),
        'visible_group_ids': data.get('visible_group_ids') or [],
        'add_as_feedback': bool(data.get('add_as_feedback')),
        'recycled': bool(data.get('recycled')),
        'other_managers_exist': bool(data.get('_other_managers_exist')),
        'publication_label': (
            'Published to the help centre' if data.get('status') == 'published' and data.get('audience') == 'public'
            else 'Published for staff only — not in the help centre' if data.get('status') == 'published'
            else None),
        'versions': [{'title': v.get('title'), 'updated_at': v.get('updated_at')}
                     for v in (data.get('versions') or []) if isinstance(v, dict)],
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


def _record_recycle(db, *, item_type, title, group_id, user, native_answer_id=None,
                    native_translation_id=None, previous_visibility=None, draft_id=None,
                    snapshot=None):
    """A recycle-bin row. The row is the restore handle: it remembers
    where the item came from so restore can put it back."""
    record = WorkspaceRecord(id=secrets.token_hex(16), kind='knowledge_recycle',
                             group_id=group_id, ticket_id=native_answer_id, author_id=user.id,
                             data={'item_type': item_type, 'title': title,
                                   'native_answer_id': native_answer_id,
                                   'native_translation_id': native_translation_id,
                                   'previous_visibility': previous_visibility,
                                   'draft_id': draft_id, 'deleted_by': user.id,
                                   'deleted_at': utcnow().isoformat().replace('+00:00', 'Z'),
                                   'snapshot': snapshot or {}})
    db.add(record)
    return record



def _other_managers_exist(request, db, author_id):
    """True when someone other than the author could approve (local core).

    A manager is an active person with the admin permission or a
    configured manager role, excluding the built-in automation account.
    On a non-local backend the bridge cannot enumerate managers, so it
    answers True: four-eyes stays the rule there.
    """
    if request.app.state.config.core_backend != 'local':
        return True
    from .core.directory import has_permission, permissions_of
    from .core.models import CoreUser, CoreUserRole
    from .core.service_account import SERVICE_EMAIL
    manager_roles = set(request.app.state.config.manager_role_ids or [])
    candidates = [row for row in db.scalars(select(CoreUser).where(CoreUser.active.is_(True)))
                  if row.id != author_id and row.email != SERVICE_EMAIL and row.id != 1]
    for person in candidates:
        if has_permission(permissions_of(db, person.id), 'admin'):
            return True
        if manager_roles and manager_roles.intersection(
                db.scalars(select(CoreUserRole.role_id)
                           .where(CoreUserRole.user_id == person.id))):
            return True
    return False


def _resolve_category(request, db, data):
    """Resolve the picked bridge category to a native category id (D53).

    The picker is the only input: a bridge category without a native
    mapping gets (or reuses, by name) a help-centre category on the
    local core, and the mapping is stored back on the bridge record.
    """
    bridge_id = data.get('bridge_category_id')
    if not bridge_id:
        return data
    row = db.get(WorkspaceRecord, bridge_id)
    if row is None or row.kind != 'knowledge_categories' or (row.data or {}).get('deleted'):
        raise HTTPException(422, 'Choose a category from the list.')
    category = dict(row.data or {})
    data = {**data, 'category_name': category.get('name')}
    if category.get('native_category_id'):
        data['category_id'] = category['native_category_id']
        return data
    if request.app.state.config.core_backend != 'local':
        raise HTTPException(409, 'This category is not linked to the help centre yet. '
                                 'Ask an administrator to link it, or choose another category.')
    from .core.models import CoreKbCategory
    name = category.get('name') or 'General'
    existing = next((c for c in db.scalars(select(CoreKbCategory))
                     if (c.titles or {}).get('1') == name), None)
    if existing is None:
        position = len(list(db.scalars(select(CoreKbCategory.id))))
        existing = CoreKbCategory(position=position, titles={'1': name, '2': name})
        db.add(existing)
        db.flush()
    category['native_category_id'] = existing.id
    row.data = category
    data['category_id'] = existing.id
    return data


def _audience_visible_problem(audience, visible_to):
    """Audience and Visible-to must tell the same story (A2-D-5).

    Audience decides native publication (public help centre vs staff
    only); Visible-to is the editorial mirror of that choice. A public
    article that claims to be agents-only (or an internal one claiming
    everyone) would publish under one label and read under another, so
    the contradiction is refused at save time, not discovered live.
    """
    if audience == 'public' and visible_to != 'public':
        return ('A public help-centre article must be visible to everyone. '
                'Set Visible to "Everyone (help center)", or change the audience to Internal only.')
    if audience == 'internal' and visible_to == 'public':
        return ('An internal-only article cannot be visible to everyone. '
                'Set Visible to "All agents" or "Named departments", or change the audience to Public help center.')
    return None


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
    bridge_category_id: str | None = Field(default=None, max_length=64)
    translations: list[KnowledgeTranslation] = Field(default_factory=list, max_length=5)
    review_at: str | None = None
    expires_at: str | None = None
    related_article_ids: list[int] = Field(default_factory=list, max_length=MAX_RELATED)
    tags: list[str] = Field(default_factory=list, max_length=MAX_TAGS)
    seo_title: str | None = Field(default=None, max_length=70)
    seo_keywords: str | None = Field(default=None, max_length=255)
    seo_description: str | None = Field(default=None, max_length=160)
    visible_to: str = Field(default='agents', pattern='^(agents|departments|public)$')
    visible_group_ids: list[int] = Field(default_factory=list, max_length=50)
    add_as_feedback: bool = False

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
        if not _tags_valid(self.tags):
            raise ValueError('Each tag must be 1-40 characters, at most 10 tags.')
        if any(type(value) is not int or value <= 0 for value in self.visible_group_ids):
            raise ValueError('Visible departments must be positive group ids.')
        if self.visible_to == 'departments' and not self.visible_group_ids:
            raise ValueError('Department visibility needs at least one department.')
        if 'visible_to' not in self.model_fields_set:
            # Not chosen by the caller: mirror the audience instead of
            # inventing a contradiction from the field default.
            self.visible_to = 'public' if self.audience == 'public' else 'agents'
        problem = _audience_visible_problem(self.audience, self.visible_to)
        if problem:
            raise ValueError(problem)
        return self


class DraftPatch(StrictModel):
    """Partial edit of a draft (or approved draft). Every field is
    optional; only the fields present are changed. An edit snapshots
    the previous title/body into ``versions``."""
    title: str | None = Field(default=None, min_length=3, max_length=240)
    body: str | None = Field(default=None, min_length=10, max_length=20000)
    audience: str | None = Field(default=None, pattern='^(public|internal)$')
    locale: str | None = Field(default=None, pattern=LOCALE_PATTERN)
    category_id: int | None = Field(default=None, gt=0)
    bridge_category_id: str | None = Field(default=None, max_length=64)
    translations: list[KnowledgeTranslation] | None = Field(default=None, max_length=5)
    review_at: str | None = None
    expires_at: str | None = None
    related_article_ids: list[int] | None = Field(default=None, max_length=MAX_RELATED)
    tags: list[str] | None = Field(default=None, max_length=MAX_TAGS)
    seo_title: str | None = Field(default=None, max_length=70)
    seo_keywords: str | None = Field(default=None, max_length=255)
    seo_description: str | None = Field(default=None, max_length=160)
    visible_to: str | None = Field(default=None, pattern='^(agents|departments|public)$')
    visible_group_ids: list[int] | None = Field(default=None, max_length=50)
    add_as_feedback: bool | None = None


class EditDraftPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)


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
        # The UI must only offer sole-manager self-approval when it is
        # actually available (A2-D-2): tell it, per author, whether a
        # second manager exists. The approve endpoint re-checks anyway.
        by_author = {}
        items = []
        for r in rows:
            if (r.data or {}).get('recycled'):
                continue
            if r.author_id not in by_author:
                by_author[r.author_id] = _other_managers_exist(request, db, r.author_id)
            view = draft_view(r)
            view['other_managers_exist'] = by_author[r.author_id]
            items.append(view)
    return {'items': items}


@router.post('/drafts', status_code=201, dependencies=[Depends(mutation)])
def create_draft(payload: KnowledgeDraftPayload, request: Request, user=Depends(identity)):
    user.group(payload.group_id, write=True)
    data = {**payload.model_dump(), 'status': 'draft', 'approved_by': None,
            'attachments': [], 'native_answer_id': None, 'native_translation_ids': {}, 'published_at': None,
            'versions': [], 'recycled': False, 'category_name': None, 'self_approved': False}
    row = WorkspaceRecord(id=secrets.token_hex(16), kind='knowledge_drafts', group_id=payload.group_id,
                          ticket_id=None, author_id=user.id, data=data)
    with request.app.state.sessions.begin() as db:
        row.data = _resolve_category(request, db, data)
        db.add(row)
    return draft_view(row)


@router.patch('/drafts/{draft_id}', dependencies=[Depends(mutation)])
def update_draft(draft_id: str, payload: DraftPatch, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = _get_draft(db, draft_id)
        user.group(row.group_id, write=True)
        data = dict(row.data)
        if data.get('status') not in ('draft', 'approved'):
            raise HTTPException(409, 'Only a draft or an approved draft can be edited.')
        if data.get('recycled'):
            raise HTTPException(409, 'This draft is in the recycle bin. Restore it first.')
        # Validate the merged dates / locales / tags before writing anything.
        merged = dict(data)
        for field in ('title', 'body', 'audience', 'locale', 'category_id', 'bridge_category_id', 'translations',
                      'review_at', 'expires_at', 'related_article_ids', 'tags', 'seo_title',
                      'seo_keywords', 'seo_description', 'visible_to', 'visible_group_ids',
                      'add_as_feedback'):
            value = getattr(payload, field)
            if value is None:
                continue
            if field == 'translations':
                merged[field] = [item.model_dump() for item in value]
            else:
                merged[field] = value
        if merged.get('translations') is not None:
            locales = [t['locale'] for t in merged['translations']]
            if merged.get('locale') in locales or len(set(locales)) != len(locales):
                raise HTTPException(422, 'Translation locales must be distinct from the primary locale.')
        review = _parse_date(merged.get('review_at'), 'review_at') if merged.get('review_at') else None
        expires = _parse_date(merged.get('expires_at'), 'expires_at') if merged.get('expires_at') else None
        if review and expires and review > expires:
            raise HTTPException(422, 'review_at must be on or before expires_at.')
        if merged.get('tags') is not None and not _tags_valid(merged['tags']):
            raise HTTPException(422, 'Each tag must be 1-40 characters, at most 10 tags.')
        if merged.get('visible_to') == 'departments' and not merged.get('visible_group_ids'):
            raise HTTPException(422, 'Department visibility needs at least one department.')
        problem = _audience_visible_problem(merged.get('audience'), merged.get('visible_to', 'agents'))
        if problem:
            raise HTTPException(422, problem)
        versions = list(data.get('versions') or [])
        versions.append({'title': data.get('title'), 'body': data.get('body'),
                         # timestamp() returns a datetime; the JSON `data`
                         # column needs a string, so store ISO text here.
                         'updated_at': row.updated_at.isoformat().replace('+00:00', 'Z')})
        merged = _resolve_category(request, db, merged)
        merged['versions'] = versions[-MAX_VERSIONS:]
        row.data = merged
        row.updated_at = utcnow()
        row.version += 1
        _audit(db, row, user, 'knowledge.draft_edited', {'title': merged.get('title')})
    return draft_view(row)


class ApprovePayload(StrictModel):
    self_approve: bool = False
    acknowledge: bool = False


@router.post('/drafts/{draft_id}/approve', dependencies=[Depends(mutation)])
def approve_draft(draft_id: str, payload: ApprovePayload, request: Request,
                  user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = _get_draft(db, draft_id)
        user.group(row.group_id, write=True)
        if row.data.get('status') != 'draft':
            raise HTTPException(409, 'Only a draft can be approved.')
        self_approved = False
        if row.author_id == user.id:
            # Four-eyes, with a sole-manager path (D53): self-approval is
            # only possible when no other manager exists, the author asks
            # for it explicitly, and acknowledges there was no second pair
            # of eyes. It is audited as self-approval, never as approval.
            if _other_managers_exist(request, db, row.author_id):
                raise HTTPException(403, 'Another manager must approve your draft. '
                                         'Ask a second manager to review it.')
            if not (payload.self_approve and payload.acknowledge):
                raise HTTPException(403, 'You are the only manager, so nobody else can approve '
                                         'this draft. Confirm self-approval to continue; '
                                         'it will be recorded in the audit log.')
            self_approved = True
        data = dict(row.data)
        data['status'] = 'approved'
        data['approved_by'] = user.id
        data['self_approved'] = self_approved
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        _audit(db, row, user,
               'knowledge.self_approved' if self_approved else 'knowledge.approved',
               {'audience': data['audience'], 'self_approved': self_approved,
                'warning': 'Sole manager self-approved; no second manager exists.'
                if self_approved else None})
    return {'id': row.id, 'status': 'approved', 'approved_by': user.id,
            'self_approved': self_approved}


def _translations_for_publish(data):
    primary = {'locale': data['locale'], 'title': data['title'], 'body': data['body']}
    return [primary, *({'locale': t['locale'], 'title': t['title'], 'body': t['body']}
                         for t in (data.get('translations') or []))]


def _publish_native(user, data):
    """Create (or update) the native answer; returns (answer_id, translation_ids, unresolved_related).

    Raises HTTPException(502) on any native failure, without changing
    the draft. The caller re-reads native state before recording
    anything as published.
    """
    category_id = data.get('category_id')
    if not category_id:
        raise HTTPException(409, 'Choose a category before publishing this draft.')
    translations = _translations_for_publish(data)
    try:
        locale_assets = knowledge_assets(user)
        locale_ids = resolve_locale_ids(user.client, assets=locale_assets,
                                        locales=[t['locale'] for t in translations])
        existing_answer = data.get('native_answer_id')
        if existing_answer:
            # Re-publish into the same native answer (edit-draft flow).
            stored = data.get('native_translation_ids') or {}
            by_locale = {locale: stored.get(str(locale_id))
                         for locale, locale_id in locale_ids.items()}
            update_native_answer(user.client, kb_id=KNOWLEDGE_BASE_ID, answer_id=existing_answer,
                                 category_id=category_id, translations=translations,
                                 locale_ids=locale_ids, translation_ids=by_locale)
            answer_id = existing_answer
        else:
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
        from .webhooks_out import enqueue_article_published  # round 2.9: only while webhooks are switched on
        enqueue_article_published(db, row, answer_id)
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


@router.post('/{translation_id}/edit-draft', status_code=201, dependencies=[Depends(mutation)])
def edit_draft_from_article(translation_id: int, payload: EditDraftPayload, request: Request,
                            user=Depends(identity)):
    """Start a new draft from a published article so it can be edited
    and re-published into the same native answer. The draft starts as
    ``draft`` and must go through approve -> publish again; the live
    article is untouched until that publish succeeds. The native
    category is not carried over (the native list carries names, not
    ids) — the editor picks it again before publishing.

    Any agent with group write access and the native editor permission
    may start the draft (like creating a draft); approval stays
    four-eyes, so a supervisor other than the author must approve it.
    Requiring a supervisor here instead would make approval
    impossible whenever the supervisor is also the author."""
    user.group(payload.group_id, write=True)
    _require_editor(user)
    article = knowledge_article(translation_id, user)
    data = {'group_id': payload.group_id, 'title': article['title'], 'body': article.get('body') or '',
            'audience': 'public' if article.get('visibility') == 'public' else 'internal',
            'locale': 'en-us', 'category_id': None, 'translations': [],
            'review_at': None, 'expires_at': None, 'related_article_ids': [],
            'tags': [], 'seo_title': None, 'seo_keywords': None, 'seo_description': None,
            'visible_to': 'public' if article.get('visibility') == 'public' else 'agents', 'visible_group_ids': [], 'add_as_feedback': False,
            'status': 'draft', 'approved_by': None, 'attachments': [],
            'native_answer_id': article['answer_id'],
            'native_translation_ids': {str(article.get('locale_id')): translation_id}
            if article.get('locale_id') else {},
            'published_at': None, 'versions': [], 'recycled': False}
    row = WorkspaceRecord(id=secrets.token_hex(16), kind='knowledge_drafts', group_id=payload.group_id,
                          ticket_id=None, author_id=user.id, data=data)
    with request.app.state.sessions.begin() as db:
        db.add(row)
        db.flush()  # The audit row FK-references this record; flush it first.
        _audit(db, row, user, 'knowledge.edit_draft_created',
               {'native_answer_id': article['answer_id']})
    return draft_view(row)


@router.post('/drafts/{draft_id}/recycle', dependencies=[Depends(mutation)])
def recycle_draft(draft_id: str, request: Request, user=Depends(manager)):
    """Move a draft (or its published article) to the recycle bin. A
    published article is revoked natively first, exactly like revoke;
    a draft is simply flagged and hidden from the drafts list until
    restored. Restore / permanent delete live in ``knowledge_manage``."""
    with request.app.state.sessions() as db:
        row = _get_draft(db, draft_id)
        user.group(row.group_id, write=True)
        data = dict(row.data)
        if data.get('recycled'):
            raise HTTPException(409, 'This draft is already in the recycle bin.')
        _require_editor(user)
        answer_id = data.get('native_answer_id')
        previous = 'public' if data.get('audience') == 'public' else 'internal'
        needs_revoke = data.get('status') == 'published' and answer_id
    if needs_revoke:
        _revoke_native(user, answer_id)
    with request.app.state.sessions.begin() as db:
        row = _get_draft(db, draft_id)
        data = dict(row.data)
        if data.get('recycled'):
            raise HTTPException(409, 'This draft changed while recycling was in progress.')
        if needs_revoke:
            data['status'] = 'revoked'
        data['recycled'] = True
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        recycle = _record_recycle(db, item_type='article', title=data.get('title'),
                                  group_id=row.group_id, user=user, native_answer_id=answer_id,
                                  native_translation_id=(data.get('native_translation_ids') or {}).get('1'),
                                  previous_visibility=previous if needs_revoke else None,
                                  draft_id=row.id, snapshot={'status': data.get('status')})
        _audit(db, row, user, 'knowledge.article_recycled', {'native_answer_id': answer_id})
    return {'id': draft_id, 'status': 'recycled', 'recycle_id': recycle.id}


@router.post('/{translation_id}/recycle', dependencies=[Depends(mutation)])
def recycle_native_article(translation_id: int, request: Request, user=Depends(manager)):
    """Move a native article with no draft to the recycle bin (revoked
    natively first, restorable to its previous visibility)."""
    _require_editor(user)
    rows = knowledge_rows(knowledge_assets(user))
    row = next((r for r in rows if r['id'] == translation_id), None)
    if row is None:
        raise HTTPException(404, 'Knowledge article not found or not accessible.')
    if row['visibility'] == 'archived':
        raise HTTPException(409, 'This article is already revoked.')
    previous = row['visibility']
    _revoke_native(user, row['answer_id'])
    with request.app.state.sessions.begin() as db:
        recycle = _record_recycle(db, item_type='article', title=row['title'], group_id=0,
                                  user=user, native_answer_id=row['answer_id'],
                                  native_translation_id=translation_id,
                                  previous_visibility=previous if previous in ('public', 'internal') else None)
    return {'id': translation_id, 'answer_id': row['answer_id'], 'status': 'recycled',
            'recycle_id': recycle.id}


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

    scan(request, content)  # scan before release, like upload
    return Response(content=content, media_type=stored.get('mime-type') or 'application/octet-stream',
                    headers=download_headers(filename))


@router.post('/drafts/{draft_id}/attachments/{filename}/delete', dependencies=[Depends(mutation)])
def delete_draft_attachment(draft_id: str, filename: str, request: Request, user=Depends(identity)):
    """Remove one draft attachment (authoring/approved drafts only)."""
    with request.app.state.sessions.begin() as db:
        row = _get_draft(db, draft_id)
        user.group(row.group_id, write=True)
        if row.data.get('status') not in ('draft', 'approved'):
            raise HTTPException(409, 'Attachments can only be removed while a draft is being authored or approved.')
        data = dict(row.data)
        existing = list(data.get('attachments') or [])
        kept = [a for a in existing if a.get('filename') != filename]
        if len(kept) == len(existing):
            raise HTTPException(404, 'Attachment not found on this draft.')
        data['attachments'] = kept
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        _audit(db, row, user, 'knowledge.attachment_removed', {'filename': filename})
    return {'removed': filename, 'draft_id': draft_id}
