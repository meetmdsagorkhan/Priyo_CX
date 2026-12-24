"""Knowledge Base management: categories, templates, moderation, recycle
bin, access control, article interaction and the KB dashboard.

Increment 21 (Zoho rebuild). This module extends around the publication
core — draft -> approve -> publish -> revoke stays in
``knowledge_author`` / ``knowledge_publish`` and is not rebuilt here.

What lives here:

* Categories — bridge-side organisation (name, parent, active/inactive,
  sort order, departments). A bridge category maps to one native
  category id (``native_category_id``) for publication; the native
  category itself stays authoritative in Zammad.
* Templates — reusable article starters, draft or published.
* Moderation — article comments are held as ``pending`` until a
  supervisor approves or rejects them. No comment is ever shown to
  readers before approval.
* Recycle bin — deleted articles and categories are kept restorable.
  Restoring an article re-publishes it natively to its previous
  visibility and re-reads native state before recording anything.
* Access — per-category audience rules (which departments / roles may
  use a category). This is a bridge-side rule; native visibility
  (public/internal) is unchanged.
* Article interaction — view counts, like/dislike votes, reader
  feedback, article attachments (max 20 MB, scan-gated through the
  existing ClamAV gate) and version history from the audit trail.
* Dashboard — Priyo's own KB overview, computed from bridge records
  plus a live read of native articles. Zoho's own KB dashboard iframe
  was blank in the audit (ZOHO-AUDIT.md §6), so there is nothing to
  copy here; the numbers below are Priyo's, from Priyo data.

Record kinds (all ``WorkspaceRecord`` rows, no schema change — the
kind column is a free string, as for ``knowledge_drafts``):

* ``knowledge_categories``, ``knowledge_templates``,
  ``knowledge_comments``, ``knowledge_feedback``,
  ``knowledge_article_attachments``, ``knowledge_access``,
  ``knowledge_recycle``.
* ``knowledge_stats`` — one row per native article translation id
  (stored in ``ticket_id``), holding ``views`` / ``likes`` /
  ``dislikes`` / ``helpful_yes`` / ``helpful_no`` counters. Counts
  are reads, not unique readers — the bridge has no per-reader
  identity for public help-center traffic.
"""
import base64
import secrets

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import Field, model_validator
from sqlalchemy import select

from .attachments import download_headers, prepare_uploads, scan, scanner_configured, scanner_status
from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .inbox import knowledge_assets, knowledge_rows
from .knowledge_publish import (
    KNOWLEDGE_BASE_ID,
    NativeKnowledgeError,
    set_answer_visibility,
    verify_visibility,
)
from .knowledge_visibility import summarize_visibility
from .native import identity, manager, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk/knowledge')

LOCALE_PATTERN = r'^[a-z]{2,3}(?:-[a-z0-9]{2,8})?$'
MAX_ARTICLE_ATTACHMENT_BYTES = 20 * 1024 * 1024
MAX_ARTICLE_ATTACHMENTS = 5
MAX_CATEGORIES = 200
MAX_TEMPLATES = 200


def _audit(db, row, user, action, detail=None):
    db.add(WorkspaceAudit(id=secrets.token_hex(16), record_id=row.id, actor_id=user.id,
                          action=action, detail=detail or {}))


def _get_record(db, record_id, kind):
    row = db.get(WorkspaceRecord, record_id)
    if row is None or row.kind != kind:
        raise HTTPException(404, 'Record not found.')
    return row


def _readable_groups(user):
    return {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}


def _native_article(user, translation_id):
    """Native article row for a translation id, or 404. Archived articles are gone."""
    rows = knowledge_rows(knowledge_assets(user))
    row = next((r for r in rows if r['id'] == translation_id), None)
    if row is None or row['visibility'] == 'archived':
        raise HTTPException(404, 'Knowledge article not found or not accessible.')
    return row


def _tags_ok(tags):
    return (isinstance(tags, list) and len(tags) <= 10
            and all(isinstance(t, str) and 1 <= len(t) <= 40 for t in tags))


# --------------------------------------------------------------------------
# Categories
# --------------------------------------------------------------------------

class CategoryPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=1, max_length=120)
    parent_id: str | None = Field(default=None, max_length=32)
    native_category_id: int | None = Field(default=None, gt=0)
    departments: list[int] = Field(default_factory=list, max_length=50)


class CategoryPatch(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    parent_id: str | None = Field(default=None, max_length=32)
    native_category_id: int | None = Field(default=None, gt=0)
    departments: list[int] | None = Field(default=None, max_length=50)


def category_view(row):
    data = dict(row.data or {})
    return {
        'id': row.id, 'group_id': row.group_id, 'name': data.get('name'),
        'parent_id': data.get('parent_id'), 'native_category_id': data.get('native_category_id'),
        'departments': data.get('departments') or [], 'active': data.get('active', True),
        'deleted': bool(data.get('deleted')), 'sort_order': data.get('sort_order', 0),
        'updated_at': timestamp(row.updated_at),
    }


@router.get('/categories')
def list_categories(request: Request, include_inactive: bool = Query(default=False), user=Depends(identity)):
    readable = _readable_groups(user)
    if not readable:
        return {'items': []}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'knowledge_categories',
                   WorkspaceRecord.group_id.in_(readable))
            .order_by(WorkspaceRecord.created_at)))
        if not rows and request.app.state.config.core_backend == 'local':
            # The picker must never be empty on the local core (D53): mirror
            # the help centre's own categories (seeded: General) as bridge
            # categories already mapped to their native ids.
            from .core.models import CoreKbCategory
            for position, category in enumerate(db.scalars(
                    select(CoreKbCategory).order_by(CoreKbCategory.position, CoreKbCategory.id))):
                title = (category.titles or {}).get('1') or 'General'
                row = WorkspaceRecord(
                    id=secrets.token_hex(16), kind='knowledge_categories',
                    group_id=sorted(readable)[0], ticket_id=None, author_id=user.id,
                    data={'name': title, 'parent_id': None,
                          'native_category_id': category.id, 'departments': [],
                          'active': True, 'deleted': False, 'sort_order': position})
                db.add(row)
                rows.append(row)
            db.commit()
        # Sort in Python so ordering is exact on every backend.
        rows.sort(key=lambda r: ((r.data or {}).get('sort_order', 0), r.created_at.isoformat()))
    items = [category_view(r) for r in rows if not (r.data or {}).get('deleted')]
    if not include_inactive:
        items = [item for item in items if item['active']]
    return {'items': items}


@router.post('/categories', status_code=201, dependencies=[Depends(mutation)])
def create_category(payload: CategoryPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    if payload.parent_id:
        with request.app.state.sessions() as db:
            parent = db.get(WorkspaceRecord, payload.parent_id)
            if parent is None or parent.kind != 'knowledge_categories' or (parent.data or {}).get('deleted'):
                raise HTTPException(422, 'The parent category does not exist.')
    with request.app.state.sessions.begin() as db:
        count = len(list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_categories'))))
        if count >= MAX_CATEGORIES:
            raise HTTPException(409, 'The knowledge base already holds the maximum number of categories.')
        order = len(list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_categories',
            WorkspaceRecord.group_id == payload.group_id))))
        row = WorkspaceRecord(id=secrets.token_hex(16), kind='knowledge_categories',
                              group_id=payload.group_id, ticket_id=None, author_id=user.id,
                              data={**payload.model_dump(), 'active': True, 'deleted': False,
                                    'sort_order': order})
        db.add(row)
        db.flush()  # The audit row FK-references this record; flush it first.
        _audit(db, row, user, 'knowledge.category_created', {'name': payload.name})
    return category_view(row)


@router.patch('/categories/{category_id}', dependencies=[Depends(mutation)])
def update_category(category_id: str, payload: CategoryPatch, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = _get_record(db, category_id, 'knowledge_categories')
        user.group(row.group_id, write=True)
        if (row.data or {}).get('deleted'):
            raise HTTPException(409, 'This category is in the recycle bin. Restore it first.')
        data = dict(row.data)
        for field in ('name', 'parent_id', 'native_category_id', 'departments'):
            value = getattr(payload, field)
            if value is not None:
                data[field] = value
        if data.get('parent_id') == category_id:
            raise HTTPException(422, 'A category cannot be its own parent.')
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        _audit(db, row, user, 'knowledge.category_updated', {'name': data.get('name')})
    return category_view(row)


@router.post('/categories/{category_id}/disable', dependencies=[Depends(mutation)])
def disable_category(category_id: str, request: Request, user=Depends(manager)):
    return _set_category_active(category_id, request, user, False)


@router.post('/categories/{category_id}/enable', dependencies=[Depends(mutation)])
def enable_category(category_id: str, request: Request, user=Depends(manager)):
    return _set_category_active(category_id, request, user, True)


def _set_category_active(category_id, request, user, active):
    with request.app.state.sessions.begin() as db:
        row = _get_record(db, category_id, 'knowledge_categories')
        user.group(row.group_id, write=True)
        if (row.data or {}).get('deleted'):
            raise HTTPException(409, 'This category is in the recycle bin. Restore it first.')
        data = dict(row.data)
        data['active'] = active
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        _audit(db, row, user, 'knowledge.category_disabled' if not active else 'knowledge.category_enabled')
    return category_view(row)


@router.post('/categories/sort', dependencies=[Depends(mutation)])
def sort_categories(payload: dict, request: Request, user=Depends(manager)):
    ordered = payload.get('ordered_ids')
    if not isinstance(ordered, list) or not ordered or len(ordered) > MAX_CATEGORIES or \
            any(not isinstance(v, str) for v in ordered) or len(set(ordered)) != len(ordered):
        raise HTTPException(422, 'ordered_ids must be a list of distinct category ids.')
    with request.app.state.sessions.begin() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_categories',
            WorkspaceRecord.id.in_(ordered))))
        if len(rows) != len(ordered):
            raise HTTPException(404, 'One of the categories does not exist.')
        by_id = {row.id: row for row in rows}
        for position, category_id in enumerate(ordered):
            row = by_id[category_id]
            user.group(row.group_id, write=True)
            data = dict(row.data)
            data['sort_order'] = position
            row.data = data
            row.updated_at = utcnow()
            row.version += 1
    return {'ordered_ids': ordered}


@router.post('/categories/{category_id}/delete', dependencies=[Depends(mutation)])
def delete_category(category_id: str, request: Request, user=Depends(manager)):
    """Move a category to the recycle bin (soft delete). Nothing is lost yet."""
    with request.app.state.sessions.begin() as db:
        row = _get_record(db, category_id, 'knowledge_categories')
        user.group(row.group_id, write=True)
        data = dict(row.data)
        if data.get('deleted'):
            raise HTTPException(409, 'This category is already in the recycle bin.')
        data['deleted'] = True
        data['active'] = False
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        recycle = WorkspaceRecord(id=secrets.token_hex(16), kind='knowledge_recycle',
                                  group_id=row.group_id, ticket_id=None, author_id=user.id,
                                  data={'item_type': 'category', 'title': data.get('name'),
                                        'category_record_id': row.id, 'deleted_by': user.id,
                                        'deleted_at': utcnow().isoformat().replace('+00:00', 'Z'),
                                        'snapshot': data})
        db.add(recycle)
        _audit(db, row, user, 'knowledge.category_recycled', {'name': data.get('name')})
    return {'id': category_id, 'status': 'recycled', 'recycle_id': recycle.id}


# --------------------------------------------------------------------------
# Templates
# --------------------------------------------------------------------------

class TemplatePayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    title: str = Field(min_length=3, max_length=240)
    body: str = Field(min_length=10, max_length=20000)
    locale: str = Field(default='en-us', pattern=LOCALE_PATTERN)
    category_id: str | None = Field(default=None, max_length=32)
    native_category_id: int | None = Field(default=None, gt=0)
    tags: list[str] = Field(default_factory=list, max_length=10)
    seo_title: str | None = Field(default=None, max_length=70)
    seo_keywords: str | None = Field(default=None, max_length=255)
    seo_description: str | None = Field(default=None, max_length=160)

    @model_validator(mode='after')
    def _tags(self):
        if not _tags_ok(self.tags):
            raise ValueError('Each tag must be 1-40 characters, at most 10 tags.')
        return self


class TemplatePatch(StrictModel):
    title: str | None = Field(default=None, min_length=3, max_length=240)
    body: str | None = Field(default=None, min_length=10, max_length=20000)
    category_id: str | None = Field(default=None, max_length=32)
    native_category_id: int | None = Field(default=None, gt=0)
    tags: list[str] | None = Field(default=None, max_length=10)
    seo_title: str | None = Field(default=None, max_length=70)
    seo_keywords: str | None = Field(default=None, max_length=255)
    seo_description: str | None = Field(default=None, max_length=160)

    @model_validator(mode='after')
    def _tags(self):
        if self.tags is not None and not _tags_ok(self.tags):
            raise ValueError('Each tag must be 1-40 characters, at most 10 tags.')
        return self


def template_view(row):
    data = dict(row.data or {})
    return {
        'id': row.id, 'group_id': row.group_id, 'title': data.get('title'), 'body': data.get('body'),
        'locale': data.get('locale'), 'category_id': data.get('category_id'),
        'native_category_id': data.get('native_category_id'), 'tags': data.get('tags') or [],
        'seo_title': data.get('seo_title'), 'seo_keywords': data.get('seo_keywords'),
        'seo_description': data.get('seo_description'), 'status': data.get('status'),
        'updated_at': timestamp(row.updated_at),
    }


@router.get('/templates')
def list_templates(request: Request, status: str = Query(default='', pattern='^(|draft|published)$'),
                   user=Depends(identity)):
    readable = _readable_groups(user)
    if not readable:
        return {'items': []}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'knowledge_templates',
                   WorkspaceRecord.group_id.in_(readable))
            .order_by(WorkspaceRecord.updated_at.desc())))
    items = [template_view(r) for r in rows]
    if status:
        items = [item for item in items if item['status'] == status]
    return {'items': items}


@router.post('/templates', status_code=201, dependencies=[Depends(mutation)])
def create_template(payload: TemplatePayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        count = len(list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_templates'))))
        if count >= MAX_TEMPLATES:
            raise HTTPException(409, 'The knowledge base already holds the maximum number of templates.')
        row = WorkspaceRecord(id=secrets.token_hex(16), kind='knowledge_templates',
                              group_id=payload.group_id, ticket_id=None, author_id=user.id,
                              data={**payload.model_dump(), 'status': 'draft'})
        db.add(row)
        db.flush()  # The audit row FK-references this record; flush it first.
        _audit(db, row, user, 'knowledge.template_created', {'title': payload.title})
    return template_view(row)


@router.get('/templates/{template_id}')
def get_template(template_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = _get_record(db, template_id, 'knowledge_templates')
        user.group(row.group_id)
    return template_view(row)


@router.patch('/templates/{template_id}', dependencies=[Depends(mutation)])
def update_template(template_id: str, payload: TemplatePatch, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = _get_record(db, template_id, 'knowledge_templates')
        user.group(row.group_id, write=True)
        data = dict(row.data)
        for field in ('title', 'body', 'category_id', 'native_category_id', 'tags',
                      'seo_title', 'seo_keywords', 'seo_description'):
            value = getattr(payload, field)
            if value is not None:
                data[field] = value
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        _audit(db, row, user, 'knowledge.template_updated', {'title': data.get('title')})
    return template_view(row)


def _set_template_status(template_id, request, user, status):
    with request.app.state.sessions.begin() as db:
        row = _get_record(db, template_id, 'knowledge_templates')
        user.group(row.group_id, write=True)
        data = dict(row.data)
        data['status'] = status
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        _audit(db, row, user, 'knowledge.template_published' if status == 'published'
               else 'knowledge.template_unpublished')
    return template_view(row)


@router.post('/templates/{template_id}/publish', dependencies=[Depends(mutation)])
def publish_template(template_id: str, request: Request, user=Depends(manager)):
    return _set_template_status(template_id, request, user, 'published')


@router.post('/templates/{template_id}/unpublish', dependencies=[Depends(mutation)])
def unpublish_template(template_id: str, request: Request, user=Depends(manager)):
    return _set_template_status(template_id, request, user, 'draft')


@router.post('/templates/{template_id}/delete', dependencies=[Depends(mutation)])
def delete_template(template_id: str, request: Request, user=Depends(manager)):
    """Templates are deleted permanently (Zoho's recycle bin covers
    articles and categories only). The template's own audit rows go with
    it, as the privacy erasure does for erased records; no audit row can
    survive a permanent delete. The delete is manager-only and returns
    the deleted id."""
    with request.app.state.sessions.begin() as db:
        row = _get_record(db, template_id, 'knowledge_templates')
        user.group(row.group_id, write=True)
        for audit in db.scalars(select(WorkspaceAudit).where(
                WorkspaceAudit.record_id == template_id)):
            db.delete(audit)
        db.delete(row)
    return {'id': template_id, 'status': 'deleted'}


# --------------------------------------------------------------------------
# Comments + moderation
# --------------------------------------------------------------------------

class CommentPayload(StrictModel):
    body: str = Field(min_length=3, max_length=4000)


def comment_view(row):
    data = dict(row.data or {})
    return {
        'id': row.id, 'article_id': row.ticket_id, 'body': data.get('body'),
        'author_id': row.author_id, 'author_name': data.get('author_name'),
        'status': data.get('status'), 'moderated_by': data.get('moderated_by'),
        'created_at': timestamp(row.created_at),
    }


@router.post('/articles/{translation_id:int}/comments', status_code=201, dependencies=[Depends(mutation)])
def post_comment(translation_id: int, payload: CommentPayload, request: Request, user=Depends(identity)):
    """A comment starts as ``pending`` — it is never visible to readers
    until a supervisor approves it in the moderation queue."""
    _native_article(user, translation_id)
    row = WorkspaceRecord(id=secrets.token_hex(16), kind='knowledge_comments',
                          group_id=0, ticket_id=translation_id, author_id=user.id,
                          data={'body': payload.body, 'author_name': user.name,
                                'status': 'pending', 'moderated_by': None})
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return comment_view(row)


@router.get('/articles/{translation_id:int}/comments')
def list_comments(translation_id: int, request: Request, user=Depends(identity)):
    """Approved comments only — the reader-facing view."""
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'knowledge_comments',
                   WorkspaceRecord.ticket_id == translation_id)
            .order_by(WorkspaceRecord.created_at)))
    return {'items': [comment_view(r) for r in rows if (r.data or {}).get('status') == 'approved']}


@router.get('/moderation')
def moderation_queue(request: Request, user=Depends(manager)):
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'knowledge_comments')
            .order_by(WorkspaceRecord.created_at.desc())))
    waiting = [comment_view(r) for r in rows if (r.data or {}).get('status') == 'pending']
    moderated = [comment_view(r) for r in rows if (r.data or {}).get('status') in ('approved', 'rejected')]
    return {'waiting': waiting, 'moderated': moderated}


def _moderate(comment_id, request, user, status):
    with request.app.state.sessions.begin() as db:
        row = _get_record(db, comment_id, 'knowledge_comments')
        if (row.data or {}).get('status') != 'pending':
            raise HTTPException(409, 'Only a comment awaiting approval can be moderated.')
        data = dict(row.data)
        data['status'] = status
        data['moderated_by'] = user.id
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        _audit(db, row, user, 'knowledge.comment_approved' if status == 'approved'
               else 'knowledge.comment_rejected', {'article_id': row.ticket_id})
    return comment_view(row)


@router.post('/moderation/{comment_id}/approve', dependencies=[Depends(mutation)])
def approve_comment(comment_id: str, request: Request, user=Depends(manager)):
    return _moderate(comment_id, request, user, 'approved')


@router.post('/moderation/{comment_id}/reject', dependencies=[Depends(mutation)])
def reject_comment(comment_id: str, request: Request, user=Depends(manager)):
    return _moderate(comment_id, request, user, 'rejected')


# --------------------------------------------------------------------------
# Article interaction: views, votes, feedback, attachments, history
# --------------------------------------------------------------------------

def _stats_row(db, translation_id):
    return db.scalar(select(WorkspaceRecord).where(
        WorkspaceRecord.kind == 'knowledge_stats',
        WorkspaceRecord.ticket_id == translation_id))


def _stats_data(row):
    data = dict((row.data or {}) if row else {})
    return {'views': data.get('views', 0), 'likes': data.get('likes', 0),
            'dislikes': data.get('dislikes', 0), 'helpful_yes': data.get('helpful_yes', 0),
            'helpful_no': data.get('helpful_no', 0)}


def _helpfulness(counts):
    total = counts['helpful_yes'] + counts['helpful_no']
    if not total:
        return None
    return round(100 * counts['helpful_yes'] / total)


@router.post('/articles/{translation_id:int}/view', dependencies=[Depends(mutation)])
def record_view(translation_id: int, request: Request, user=Depends(identity)):
    """Count one article read. The count is reads, not unique readers."""
    _native_article(user, translation_id)
    with request.app.state.sessions.begin() as db:
        # One read, both stores (A2-D-8): the cumulative counter and the
        # view event the insights series/source/trending read, so the
        # numbers can never contradict each other.
        db.add(WorkspaceRecord(id=secrets.token_hex(16),
                               kind='knowledge_view_events', group_id=0,
                               ticket_id=translation_id, author_id=user.id,
                               data={'audience': 'registered', 'source': 'agent'}))
        row = _stats_row(db, translation_id)
        if row is None:
            row = WorkspaceRecord(id=secrets.token_hex(16), kind='knowledge_stats',
                                  group_id=0, ticket_id=translation_id, author_id=user.id,
                                  data={'views': 1, 'likes': 0, 'dislikes': 0,
                                        'helpful_yes': 0, 'helpful_no': 0})
            db.add(row)
        else:
            data = dict(row.data)
            data['views'] = data.get('views', 0) + 1
            row.data = data
            row.updated_at = utcnow()
            row.version += 1
    return _stats_data(row)


class VotePayload(StrictModel):
    vote: str = Field(pattern='^(like|dislike)$')


@router.post('/articles/{translation_id:int}/vote', dependencies=[Depends(mutation)])
def record_vote(translation_id: int, payload: VotePayload, request: Request, user=Depends(identity)):
    _native_article(user, translation_id)
    with request.app.state.sessions.begin() as db:
        row = _stats_row(db, translation_id)
        if row is None:
            row = WorkspaceRecord(id=secrets.token_hex(16), kind='knowledge_stats',
                                  group_id=0, ticket_id=translation_id, author_id=user.id,
                                  data={'views': 0, 'likes': 0, 'dislikes': 0,
                                        'helpful_yes': 0, 'helpful_no': 0})
            db.add(row)
        data = dict(row.data)
        data['likes' if payload.vote == 'like' else 'dislikes'] = \
            data.get('likes' if payload.vote == 'like' else 'dislikes', 0) + 1
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
    return _stats_data(row)


@router.get('/articles/{translation_id:int}/insights')
def article_insights(translation_id: int, request: Request, user=Depends(identity)):
    _native_article(user, translation_id)
    with request.app.state.sessions() as db:
        row = _stats_row(db, translation_id)
        counts = _stats_data(row)
        comments = len([r for r in db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_comments',
            WorkspaceRecord.ticket_id == translation_id))
            if (r.data or {}).get('status') == 'approved'])
        feedback = len(list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_feedback',
            WorkspaceRecord.ticket_id == translation_id))))
    return {**counts, 'helpfulness_pct': _helpfulness(counts),
            'comments_count': comments, 'feedback_count': feedback}


class FeedbackPayload(StrictModel):
    helpful: bool
    comment: str = Field(default='', max_length=4000)


def feedback_view(row):
    data = dict(row.data or {})
    return {
        'id': row.id, 'article_id': row.ticket_id, 'helpful': data.get('helpful'),
        'comment': data.get('comment') or '', 'author_id': row.author_id,
        'author_name': data.get('author_name'), 'created_at': timestamp(row.created_at),
    }


@router.post('/articles/{translation_id:int}/feedback', status_code=201, dependencies=[Depends(mutation)])
def post_feedback(translation_id: int, payload: FeedbackPayload, request: Request, user=Depends(identity)):
    """Reader feedback: a helpful / not-helpful answer plus an optional
    comment. The vote also feeds the article's helpfulness counts."""
    _native_article(user, translation_id)
    with request.app.state.sessions.begin() as db:
        stats = _stats_row(db, translation_id)
        if stats is None:
            stats = WorkspaceRecord(id=secrets.token_hex(16), kind='knowledge_stats',
                                    group_id=0, ticket_id=translation_id, author_id=user.id,
                                    data={'views': 0, 'likes': 0, 'dislikes': 0,
                                          'helpful_yes': 0, 'helpful_no': 0})
            db.add(stats)
        data = dict(stats.data)
        data['helpful_yes' if payload.helpful else 'helpful_no'] = \
            data.get('helpful_yes' if payload.helpful else 'helpful_no', 0) + 1
        stats.data = data
        stats.updated_at = utcnow()
        stats.version += 1
        row = WorkspaceRecord(id=secrets.token_hex(16), kind='knowledge_feedback',
                              group_id=0, ticket_id=translation_id, author_id=user.id,
                              data={'helpful': payload.helpful, 'comment': payload.comment,
                                    'author_name': user.name})
        db.add(row)
    return feedback_view(row)


@router.get('/articles/{translation_id:int}/feedback')
def list_feedback(translation_id: int, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'knowledge_feedback',
                   WorkspaceRecord.ticket_id == translation_id)
            .order_by(WorkspaceRecord.created_at.desc())))
    return {'items': [feedback_view(r) for r in rows]}


class ArticleUpload(StrictModel):
    filename: str = Field(min_length=1, max_length=180)
    data: str = Field(min_length=4, max_length=4 * ((MAX_ARTICLE_ATTACHMENT_BYTES + 2) // 3))


@router.post('/articles/{translation_id:int}/attachments', status_code=201, dependencies=[Depends(mutation)])
def add_article_attachment(translation_id: int, payload: ArticleUpload, request: Request,
                           user=Depends(identity)):
    """One article attachment, at most 20 MB. The file must pass the
    existing scan gate (``attachments.scan``) before it is stored —
    a blocked or unscannable file is refused, never stored."""
    article = _native_article(user, translation_id)
    with request.app.state.sessions.begin() as db:
        existing = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_article_attachments',
            WorkspaceRecord.ticket_id == translation_id)))
        if len(existing) >= MAX_ARTICLE_ATTACHMENTS:
            raise HTTPException(409, 'An article holds at most 5 attachments.')
        prepared = prepare_uploads([payload], max_file_bytes=MAX_ARTICLE_ATTACHMENT_BYTES,
                                   max_total_bytes=MAX_ARTICLE_ATTACHMENT_BYTES)
        stored, raw = prepared[0]
        scan(request, raw)
        stored = dict(stored)
        stored['size'] = len(raw)
        row = WorkspaceRecord(id=secrets.token_hex(16), kind='knowledge_article_attachments',
                              group_id=0, ticket_id=translation_id, author_id=user.id, data=stored)
        db.add(row)
        db.flush()  # The audit row FK-references this record; flush it first.
        _audit(db, row, user, 'knowledge.article_attachment_added',
               {'article_id': translation_id, 'filename': stored['filename']})
    return {'filename': stored['filename'], 'size': stored['size'], 'mime-type': stored['mime-type'],
            'article_title': article['title']}


@router.get('/articles/{translation_id:int}/attachments')
def list_article_attachments(translation_id: int, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_article_attachments',
            WorkspaceRecord.ticket_id == translation_id)))
    return {'items': [{'filename': (r.data or {}).get('filename'), 'size': (r.data or {}).get('size'),
                       'mime-type': (r.data or {}).get('mime-type')} for r in rows],
            'attachment_uploads': scanner_configured(request),
            'attachment_scanner': scanner_status(request)}


@router.get('/articles/{translation_id:int}/attachments/{filename}')
def download_article_attachment(translation_id: int, filename: str, request: Request,
                                user=Depends(identity)):
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_article_attachments',
            WorkspaceRecord.ticket_id == translation_id)))
        stored = next((r.data for r in rows if (r.data or {}).get('filename') == filename), None)
        if stored is None:
            raise HTTPException(404, 'Attachment not found on this article.')
        content = base64.b64decode(stored['data'])
    # Scan before release, exactly like upload: a blocked or
    # unscannable file returns no bytes.
    scan(request, content)
    return Response(content=content, media_type=stored.get('mime-type') or 'application/octet-stream',
                    headers=download_headers(filename))


@router.post('/articles/{translation_id:int}/attachments/{filename}/delete',
             dependencies=[Depends(mutation)])
def delete_article_attachment(translation_id: int, filename: str, request: Request,
                              user=Depends(manager)):
    """Remove one article attachment. Removal releases no bytes, so it
    needs no scan; it is audited like the upload was."""
    _native_article(user, translation_id)
    with request.app.state.sessions.begin() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_article_attachments',
            WorkspaceRecord.ticket_id == translation_id)))
        row = next((r for r in rows if (r.data or {}).get('filename') == filename), None)
        if row is None:
            raise HTTPException(404, 'Attachment not found on this article.')
        for audit_row in db.scalars(select(WorkspaceAudit).where(
                WorkspaceAudit.record_id == row.id)):
            db.delete(audit_row)
        db.delete(row)
        db.flush()
        removal = WorkspaceRecord(
            id=secrets.token_hex(16), kind='knowledge_attachment_removals',
            group_id=0, ticket_id=translation_id, author_id=user.id,
            data={'filename': filename, 'removed_by': user.id})
        db.add(removal)
        db.flush()
        _audit(db, removal, user, 'knowledge.article_attachment_removed',
               {'article_id': translation_id, 'filename': filename})
    return {'removed': filename, 'article_id': translation_id}


@router.get('/articles/{translation_id:int}/history')
def article_history(translation_id: int, request: Request, user=Depends(identity)):
    """Version history for one article: the editorial audit trail of
    every draft that produced it (create / edit / approve / publish /
    revoke), plus recycle events. Version snapshots themselves live on
    the draft (``knowledge_author`` records the previous title/body on
    each edit)."""
    article = _native_article(user, translation_id)
    answer_id = article['answer_id']
    with request.app.state.sessions() as db:
        drafts = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_drafts')))
        mine = [d for d in drafts if (d.data or {}).get('native_answer_id') == answer_id]
        events = []
        for draft in mine:
            audits = list(db.scalars(select(WorkspaceAudit).where(
                WorkspaceAudit.record_id == draft.id).order_by(WorkspaceAudit.created_at)))
            for entry in audits:
                events.append({'at': timestamp(entry.created_at), 'actor_id': entry.actor_id,
                               'action': entry.action, 'detail': entry.detail or {},
                               'draft_id': draft.id})
            for version in (draft.data or {}).get('versions') or []:
                events.append({'at': version.get('updated_at') or timestamp(draft.updated_at),
                               'actor_id': draft.author_id, 'action': 'knowledge.version_snapshot',
                               'detail': {'title': version.get('title')}, 'draft_id': draft.id})
        recycled = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_recycle')))
        for item in recycled:
            data = item.data or {}
            if data.get('native_answer_id') == answer_id:
                events.append({'at': data.get('deleted_at'), 'actor_id': data.get('deleted_by'),
                               'action': 'knowledge.article_recycled',
                               'detail': {'title': data.get('title')}, 'draft_id': data.get('draft_id')})
        events.sort(key=lambda e: str(e.get('at') or ''))
    return {'article_id': translation_id, 'answer_id': answer_id, 'events': events}


# --------------------------------------------------------------------------
# Access management
# --------------------------------------------------------------------------

class AccessPayload(StrictModel):
    group_ids: list[int] = Field(default_factory=list, max_length=50)
    roles: list[str] = Field(default_factory=list, max_length=5)
    audience: str = Field(default='agents', pattern='^(agents|departments|public)$')

    @model_validator(mode='after')
    def _roles(self):
        if any(role not in ('agent', 'manager') for role in self.roles):
            raise ValueError('Roles must be agent or manager.')
        if self.audience == 'departments' and not self.group_ids:
            raise ValueError('Department audience needs at least one department.')
        return self


def access_view(row):
    data = dict(row.data or {})
    return {
        'category_id': data.get('category_id'), 'group_ids': data.get('group_ids') or [],
        'roles': data.get('roles') or [], 'audience': data.get('audience'),
        'updated_at': timestamp(row.updated_at),
    }


@router.get('/access')
def list_access(request: Request, user=Depends(manager)):
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_access')))
    return {'items': [access_view(r) for r in rows]}


@router.put('/access/{category_id}', dependencies=[Depends(mutation)])
def set_access(category_id: str, payload: AccessPayload, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        category = _get_record(db, category_id, 'knowledge_categories')
        user.group(category.group_id, write=True)
        row = next((r for r in db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_access'))
            if (r.data or {}).get('category_id') == category_id), None)
        data = {'category_id': category_id, **payload.model_dump()}
        if row is None:
            row = WorkspaceRecord(id=secrets.token_hex(16), kind='knowledge_access',
                                  group_id=category.group_id, ticket_id=None, author_id=user.id,
                                  data=data)
            db.add(row)
            db.flush()  # The audit row FK-references this record; flush it first.
        else:
            row.data = data
            row.updated_at = utcnow()
            row.version += 1
        _audit(db, row, user, 'knowledge.access_updated', {'category_id': category_id})
    return access_view(row)


# --------------------------------------------------------------------------
# Recycle bin
# --------------------------------------------------------------------------

def recycle_view(row):
    data = dict(row.data or {})
    return {
        'id': row.id, 'item_type': data.get('item_type'), 'title': data.get('title'),
        'native_answer_id': data.get('native_answer_id'),
        'native_translation_id': data.get('native_translation_id'),
        'category_record_id': data.get('category_record_id'),
        'draft_id': data.get('draft_id'), 'previous_visibility': data.get('previous_visibility'),
        'deleted_by': data.get('deleted_by'), 'deleted_at': data.get('deleted_at'),
    }


@router.get('/recycle')
def list_recycle(request: Request, user=Depends(manager)):
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_recycle')
            .order_by(WorkspaceRecord.created_at.desc())))
    return {'items': [recycle_view(r) for r in rows]}


def _restore_native(user, answer_id, visibility):
    """Re-publish a recycled article natively, verified by re-read."""
    try:
        set_answer_visibility(user.client, kb_id=KNOWLEDGE_BASE_ID, answer_id=answer_id,
                              visibility=visibility)
        assets = knowledge_assets(user)
    except NativeKnowledgeError as error:
        raise HTTPException(502, f'Native knowledge restore did not complete: {error}') from error
    if not verify_visibility(assets, answer_id, visibility):
        raise HTTPException(502, 'Native knowledge restore could not be confirmed. The article was not restored.')


@router.post('/recycle/{recycle_id}/restore', dependencies=[Depends(mutation)])
def restore_recycled(recycle_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions() as db:
        item = _get_record(db, recycle_id, 'knowledge_recycle')
        data = dict(item.data or {})
        if item.group_id:
            user.group(item.group_id, write=True)
    if data.get('item_type') == 'article' and data.get('native_answer_id'):
        visibility = data.get('previous_visibility') or 'internal'
        if visibility not in ('public', 'internal'):
            visibility = 'internal'
        _restore_native(user, data['native_answer_id'], visibility)
    with request.app.state.sessions.begin() as db:
        item = _get_record(db, recycle_id, 'knowledge_recycle')
        data = dict(item.data or {})
        if data.get('item_type') == 'category' and data.get('category_record_id'):
            category = db.get(WorkspaceRecord, data['category_record_id'])
            if category is not None and category.kind == 'knowledge_categories':
                cdata = dict(category.data)
                cdata['deleted'] = False
                cdata['active'] = True
                # A restored category joins the end of the list: its old
                # position may belong to a category sorted after it, and the
                # snapshot was taken after the delete, not before the sort.
                siblings = db.scalars(select(WorkspaceRecord).where(
                    WorkspaceRecord.kind == 'knowledge_categories',
                    WorkspaceRecord.group_id == category.group_id))
                cdata['sort_order'] = 1 + max(
                    ((s.data or {}).get('sort_order') or 0 for s in siblings
                     if s.id != category.id and not (s.data or {}).get('deleted')),
                    default=0)
                category.data = cdata
                category.updated_at = utcnow()
                category.version += 1
        if data.get('draft_id'):
            draft = db.get(WorkspaceRecord, data['draft_id'])
            if draft is not None and draft.kind == 'knowledge_drafts':
                ddata = dict(draft.data)
                ddata['recycled'] = False
                if ddata.get('status') == 'revoked' and data.get('item_type') == 'article':
                    ddata['status'] = 'published'
                draft.data = ddata
                draft.updated_at = utcnow()
                draft.version += 1
        db.delete(item)
    return {'id': recycle_id, 'status': 'restored'}


def _delete_with_audits(db, record):
    """Permanently delete a record: its own audit rows go with it, as the
    privacy erasure does for erased records. Audit rows FK-reference the
    record and would otherwise block the delete."""
    for audit in db.scalars(select(WorkspaceAudit).where(
            WorkspaceAudit.record_id == record.id)):
        db.delete(audit)
    db.delete(record)


@router.post('/recycle/{recycle_id}/purge', dependencies=[Depends(mutation)])
def purge_recycled(recycle_id: str, request: Request, user=Depends(manager)):
    """Delete permanently. A purged article stays archived natively
    (revocation already happened when it was recycled); a purged
    category row and a purged recycled draft row are deleted."""
    with request.app.state.sessions.begin() as db:
        item = _get_record(db, recycle_id, 'knowledge_recycle')
        data = dict(item.data or {})
        if item.group_id:
            user.group(item.group_id, write=True)
        if data.get('item_type') == 'category' and data.get('category_record_id'):
            category = db.get(WorkspaceRecord, data['category_record_id'])
            if category is not None and category.kind == 'knowledge_categories':
                _delete_with_audits(db, category)
        if data.get('draft_id'):
            draft = db.get(WorkspaceRecord, data['draft_id'])
            if draft is not None and draft.kind == 'knowledge_drafts' and (draft.data or {}).get('recycled'):
                _delete_with_audits(db, draft)
        db.delete(item)
    return {'id': recycle_id, 'status': 'deleted_permanently'}


@router.post('/recycle/empty', dependencies=[Depends(mutation)])
def empty_recycle(request: Request, user=Depends(manager)):
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_recycle')))
        ids = [row.id for row in rows]
    purged = 0
    for recycle_id in ids:
        try:
            purge_recycled(recycle_id, request, user)
            purged += 1
        except HTTPException:
            continue
    return {'purged': purged}


# --------------------------------------------------------------------------
# Dashboard
# --------------------------------------------------------------------------

@router.get('/dashboard')
def kb_dashboard(request: Request, user=Depends(identity)):
    """Priyo's own KB overview. Native counts come from a live read of
    native articles; when the native service is unavailable the bridge
    counts are still returned and ``native_unavailable`` says so —
    the dashboard never invents native numbers."""
    readable = _readable_groups(user)
    with request.app.state.sessions() as db:
        if readable:
            draft_rows = list(db.scalars(select(WorkspaceRecord).where(
                WorkspaceRecord.kind == 'knowledge_drafts',
                WorkspaceRecord.group_id.in_(readable))))
        else:
            draft_rows = []
        drafts = [r for r in draft_rows if not (r.data or {}).get('recycled')]
        stats = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_stats')))
        comments = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_comments')))
        feedback = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_feedback')))
        templates = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_templates')))
        categories = [r for r in db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'knowledge_categories'))
            if not (r.data or {}).get('deleted')]
    draft_counts = {'draft': 0, 'approved': 0, 'published': 0, 'revoked': 0}
    for draft in drafts:
        status = (draft.data or {}).get('status')
        if status in draft_counts:
            draft_counts[status] += 1
    total_views = sum((r.data or {}).get('views', 0) for r in stats)
    total_likes = sum((r.data or {}).get('likes', 0) for r in stats)
    total_dislikes = sum((r.data or {}).get('dislikes', 0) for r in stats)
    helpful_yes = sum((r.data or {}).get('helpful_yes', 0) for r in stats)
    helpful_no = sum((r.data or {}).get('helpful_no', 0) for r in stats)
    top = sorted(({'article_id': r.ticket_id, **_stats_data(r)}
                  for r in stats), key=lambda item: item['views'], reverse=True)[:10]
    try:
        rows = knowledge_rows(knowledge_assets(user))
        by_id = {row['id']: row for row in rows}
        seen_answers: dict[int, str] = {}
        for row in rows:
            seen_answers.setdefault(row['answer_id'], row['visibility'])
        native_counts = summarize_visibility(
            [{'visibility': visibility} for visibility in seen_answers.values()])
        views_by_category: dict[str, int] = {}
        for item in top:
            category = (by_id.get(item['article_id']) or {}).get('category', 'Knowledge base')
            views_by_category[category] = views_by_category.get(category, 0) + item['views']
        for item in top:
            item['title'] = (by_id.get(item['article_id']) or {}).get('title', 'Article')
            item['category'] = (by_id.get(item['article_id']) or {}).get('category', 'Knowledge base')
        native_unavailable = False
    except HTTPException:
        native_counts = {'public': 0, 'internal': 0, 'draft': 0, 'archived': 0}
        views_by_category = {}
        for item in top:
            item['title'] = 'Article'
            item['category'] = 'Knowledge base'
        native_unavailable = True
    helpful_total = helpful_yes + helpful_no
    return {
        'native_unavailable': native_unavailable,
        'articles_by_visibility': native_counts,
        'drafts_by_status': draft_counts,
        'total_views': total_views, 'total_likes': total_likes, 'total_dislikes': total_dislikes,
        'helpfulness_pct': round(100 * helpful_yes / helpful_total) if helpful_total else None,
        'feedback_total': len(feedback),
        'feedback_helpful': len([r for r in feedback if (r.data or {}).get('helpful') is True]),
        'comments_pending': len([r for r in comments if (r.data or {}).get('status') == 'pending']),
        'comments_total': len(comments),
        'templates_published': len([r for r in templates if (r.data or {}).get('status') == 'published']),
        'templates_draft': len([r for r in templates if (r.data or {}).get('status') == 'draft']),
        'categories_active': len([r for r in categories if (r.data or {}).get('active', True)]),
        'categories_total': len(categories),
        'top_articles': top,
        'views_by_category': [{'category': k, 'views': v}
                              for k, v in sorted(views_by_category.items(),
                                                 key=lambda pair: pair[1], reverse=True)],
    }
