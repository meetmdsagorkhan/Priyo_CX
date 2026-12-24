"""Authenticated Customer & Staff Q&A Community Forum.

Increment 18 (Zoho rebuild, ZOHO-AUDIT.md §12): forums, topic types /
statuses / tags / SEO / sticky / follow / featured image, scan-gated
topic & reply attachments (20 MB), topic detail + insights, a staff
community dashboard, and a recycle bin built on the existing
suppression-based moderation queue. The moderation queue itself
(report / suppress / restore / block / resolve) is unchanged.

Topic -> ticket: Zoho auto-creates a ticket when a topic is published.
Priyo does NOT silently create one here. Creating a native ticket in a
staff group needs ``Identity.group(write=True)`` rights, which a
customer session does not have, and weakening that check (or inventing
a service identity) is not this increment's call. Instead a portal
question can carry ``wants_ticket`` (stored as ``ticket_requested``),
which the dashboard and the topic detail surface; one staff click on
the existing ``POST /desk/community/{id}/escalate`` endpoint then
creates the ticket through the receipt-checked, deduped escalation
path. Staff-published topics (announcements, discussions) never
auto-create a ticket: the ticket would be filed under the announcing
agent as the customer.
"""
import base64
import hashlib
import json
import re
import secrets
from uuid import NAMESPACE_URL, UUID, uuid5

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .attachments import download_headers, prepare_uploads, safe_filename, scan
from .db import NativeAction, WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .inbox import checked
from .native import customer_identity, identity, manager, mutation
from .workspace import audit, timestamp

router = APIRouter(prefix='/cx')

TOPIC_TYPES = ('question', 'discussion', 'announcement', 'idea')
TOPIC_STATUSES = ('open', 'answered', 'closed')
TOPIC_SORTS = ('recent', 'newest', 'most_viewed', 'most_liked', 'most_replied')
MAX_TAGS = 10
MAX_TAG_LENGTH = 40
MAX_EMAIL_TO = 5
MAX_TOPIC_ATTACHMENTS = 3
TOPIC_ATTACHMENT_MAX_FILE_BYTES = 20 * 1024 * 1024
TOPIC_ATTACHMENT_MAX_TOTAL_BYTES = 20 * 1024 * 1024
FEATURED_IMAGE_MAX_BYTES = 1 * 1024 * 1024
FEATURED_IMAGE_MIME_TYPES = ('image/jpeg', 'image/png', 'image/gif')
EMAIL_PATTERN = re.compile(r'^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$')
TAG_PATTERN = re.compile(r'^[A-Za-z0-9][A-Za-z0-9 _\-]{0,39}$')


def _clean_tags(raw) -> list[str]:
    tags: list[str] = []
    seen: set[str] = set()
    for tag in raw or []:
        cleaned = str(tag).strip()
        if not cleaned or len(cleaned) > MAX_TAG_LENGTH or not TAG_PATTERN.match(cleaned):
            raise HTTPException(422, 'Tags use letters, numbers, spaces, hyphens and underscores, at most 40 characters each.')
        if cleaned.casefold() in seen:
            continue
        seen.add(cleaned.casefold())
        tags.append(cleaned)
    if len(tags) > MAX_TAGS:
        raise HTTPException(422, 'A topic holds at most %d tags.' % MAX_TAGS)
    return tags


def _clean_email_to(raw) -> list[str]:
    emails: list[str] = []
    for address in raw or []:
        cleaned = str(address).strip()
        if not EMAIL_PATTERN.match(cleaned):
            raise HTTPException(422, 'Email addresses for this post must be valid email addresses.')
        if cleaned.casefold() not in {e.casefold() for e in emails}:
            emails.append(cleaned)
    if len(emails) > MAX_EMAIL_TO:
        raise HTTPException(422, 'A post can be emailed to at most %d people.' % MAX_EMAIL_TO)
    return emails


def _is_deleted(data) -> bool:
    return bool((data or {}).get('deleted_at'))


class SeoPayload(StrictModel):
    title_tag: str = Field(default='', max_length=70)
    use_in_title: bool = False
    meta_keywords: str = Field(default='', max_length=255)
    meta_description: str = Field(default='', max_length=160)


class CommunityUpload(StrictModel):
    filename: str = Field(min_length=1, max_length=180)
    data: str = Field(min_length=4, max_length=4 * ((TOPIC_ATTACHMENT_MAX_FILE_BYTES + 2) // 3))


class FeaturedImageUpload(StrictModel):
    filename: str = Field(min_length=1, max_length=180)
    data: str = Field(min_length=4, max_length=4 * ((FEATURED_IMAGE_MAX_BYTES + 2) // 3))


class TopicPayload(StrictModel):
    title: str = Field(min_length=4, max_length=200)
    body: str = Field(min_length=10, max_length=8000)
    category: str = Field(default='General', min_length=2, max_length=60)
    type: str = Field(default='question', pattern='^(question|discussion|announcement|idea)$')
    forum_id: str | None = Field(default=None, max_length=32)
    tags: list[str] = Field(default_factory=list, max_length=MAX_TAGS)
    seo: SeoPayload = Field(default_factory=SeoPayload)
    email_to: list[str] = Field(default_factory=list, max_length=MAX_EMAIL_TO)
    follow: bool = False
    wants_ticket: bool = False


class DeskTopicPayload(TopicPayload):
    sticky: bool = False


class ReplyPayload(StrictModel):
    body: str = Field(min_length=2, max_length=8000)
    attachments: list[CommunityUpload] = Field(default_factory=list, max_length=MAX_TOPIC_ATTACHMENTS)


class ForumPayload(StrictModel):
    name: str = Field(min_length=3, max_length=80)
    description: str = Field(default='', max_length=500)
    category: str = Field(default='General', min_length=2, max_length=60)
    position: int = Field(default=0, ge=0, le=1000)


class ForumUpdatePayload(StrictModel):
    name: str | None = Field(default=None, min_length=3, max_length=80)
    description: str | None = Field(default=None, max_length=500)
    category: str | None = Field(default=None, min_length=2, max_length=60)
    position: int | None = Field(default=None, ge=0, le=1000)


class TopicStatusPayload(StrictModel):
    status: str = Field(pattern='^(open|answered|closed)$')


class StickyPayload(StrictModel):
    sticky: bool


def _blocked_user_ids(db) -> set[int]:
    """User ids with an active community block."""
    rows = list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'community_blocks')
    ))
    return {int((r.data or {}).get('user_id')) for r in rows
            if (r.data or {}).get('status') == 'active'
            and isinstance((r.data or {}).get('user_id'), int)}


def _block_id(user_id: int) -> str:
    return hashlib.sha256(f'community_block:{user_id}'.encode()).hexdigest()[:32]


def _require_not_blocked(db, user_id: int):
    if user_id in _blocked_user_ids(db):
        raise HTTPException(403, 'Your community access is restricted. Contact support.')


def _get_topic_or_404(db, topic_id: str) -> WorkspaceRecord:
    row = db.get(WorkspaceRecord, topic_id)
    if row is None or row.kind != 'community_topics' or _is_deleted(row.data or {}):
        raise HTTPException(404, 'Community topic not found.')
    return row


def _get_forum_or_404(db, forum_id: str) -> WorkspaceRecord:
    row = db.get(WorkspaceRecord, forum_id)
    if row is None or row.kind != 'community_forums':
        raise HTTPException(404, 'Community forum not found.')
    return row


def _attachment_meta(stored: dict) -> dict:
    return {'filename': stored.get('filename'), 'mime-type': stored.get('mime-type'),
            'size': stored.get('size')}


def _featured_image_meta(stored: dict | None) -> dict | None:
    if not stored:
        return None
    return {'filename': stored.get('filename'), 'mime-type': stored.get('mime-type'),
            'size': stored.get('size')}


def _featured_image_bytes(filename: str, content: bytes) -> str:
    """Magic-byte check for a featured image (JPEG/PNG/GIF only, 1 MB)."""
    if content.startswith(b'\xff\xd8\xff'):
        mime = 'image/jpeg'
        extension = filename.rpartition('.')[2].lower()
        if extension not in ('jpg', 'jpeg'):
            raise HTTPException(422, 'A featured image must be a JPEG, PNG or GIF file with matching content.')
    elif content.startswith(b'\x89PNG\r\n\x1a\n'):
        mime = 'image/png'
        if filename.rpartition('.')[2].lower() != 'png':
            raise HTTPException(422, 'A featured image must be a JPEG, PNG or GIF file with matching content.')
    elif content[:6] in (b'GIF87a', b'GIF89a'):
        mime = 'image/gif'
        if filename.rpartition('.')[2].lower() != 'gif':
            raise HTTPException(422, 'A featured image must be a JPEG, PNG or GIF file with matching content.')
    else:
        raise HTTPException(422, 'A featured image must be a JPEG, PNG or GIF file with matching content.')
    if not content or len(content) > FEATURED_IMAGE_MAX_BYTES:
        raise HTTPException(413, 'A featured image must be nonempty and at most 1 MB.')
    return mime


def _scan_and_store_uploads(request, uploads: list[CommunityUpload]) -> list[dict]:
    """Validate + scan-gate topic attachments (20 MB each, 20 MB combined).

    Uses the same accepted file set as the rest of the desk (PDF, PNG,
    JPEG, UTF-8 text — see ``attachments.upload_mime``) and the same
    fail-closed ClamAV gate as knowledge-draft attachments. A file that
    fails the scan is refused here and never stored.
    """
    if len(uploads) > MAX_TOPIC_ATTACHMENTS:
        raise HTTPException(413, 'A topic or reply holds at most %d attachments.' % MAX_TOPIC_ATTACHMENTS)
    prepared = prepare_uploads(
        uploads,
        max_file_bytes=TOPIC_ATTACHMENT_MAX_FILE_BYTES,
        max_total_bytes=TOPIC_ATTACHMENT_MAX_TOTAL_BYTES,
    )
    stored: list[dict] = []
    for meta, raw in prepared:
        scan(request, raw)
        item = dict(meta)
        item['size'] = len(raw)
        stored.append(item)
    return stored


def _reply_view(reply: WorkspaceRecord, *, portal: bool) -> dict:
    rdata = reply.data or {}
    entry = {
        'id': reply.id,
        'body': rdata.get('body', ''),
        'author_name': rdata.get('author_name', 'Member'),
        'staff': bool(rdata.get('staff')),
        'attachments': [_attachment_meta(a) for a in (rdata.get('attachments') or [])],
        'created_at': timestamp(reply.created_at),
    }
    if not portal:
        entry['moderation'] = rdata.get('moderation')
    return entry


def _topic_view(topic: WorkspaceRecord, replies: list[dict], *, portal: bool,
                include_escalation: bool = False, viewer_id: int | None = None,
                include_featured_data: bool = False) -> dict:
    data = topic.data or {}
    featured = data.get('featured_image')
    item = {
        'id': topic.id,
        'title': data.get('title', ''),
        'body': data.get('body', ''),
        'category': data.get('category', 'General'),
        'type': data.get('type', 'question'),
        'status': data.get('status', 'open'),
        'forum_id': data.get('forum_id'),
        'tags': list(data.get('tags') or []),
        'seo': dict(data.get('seo') or {}),
        'email_to': list(data.get('email_to') or []),
        'sticky': bool(data.get('sticky')),
        'views': int(data.get('views') or 0),
        'comments': len(replies),
        'likes': len(data.get('voter_ids', [])),
        'votes': len(data.get('voter_ids', [])),
        'followers': len(data.get('follower_ids') or []),
        'following': viewer_id in (data.get('follower_ids') or []) if viewer_id is not None else False,
        'ticket_requested': bool(data.get('ticket_requested')),
        'featured_image': _featured_image_meta(featured),
        'attachments': [_attachment_meta(a) for a in (data.get('attachments') or [])],
        'author_id': topic.author_id,
        'author_name': data.get('author_name', 'Customer'),
        'accepted_reply_id': data.get('accepted_reply_id'),
        'replies': replies,
        'created_at': timestamp(topic.created_at),
        'updated_at': timestamp(topic.updated_at),
        'last_activity_at': timestamp(max(
            [topic.updated_at] + [r['created_at_raw'] for r in replies if r.get('created_at_raw') is not None]
        )) if replies else timestamp(topic.updated_at),
    }
    if include_featured_data and featured and featured.get('data'):
        item['featured_image'] = {**_featured_image_meta(featured), 'data': featured['data']}
    if not portal:
        item['moderation'] = data.get('moderation')
    if include_escalation:
        item['escalated_ticket_id'] = data.get('escalated_ticket_id')
    return item


def _forum_view(forum: WorkspaceRecord, topic_count: int = 0, reply_count: int = 0,
                view_count: int = 0) -> dict:
    data = forum.data or {}
    return {'id': forum.id, 'name': data.get('name', ''), 'description': data.get('description', ''),
            'category': data.get('category', 'General'), 'position': int(data.get('position') or 0),
            'topics': topic_count, 'replies': reply_count, 'views': view_count,
            'created_at': timestamp(forum.created_at)}


def _list_topics(db, q: str, *, include_escalation: bool = False, portal: bool = False,
                 forum_id: str | None = None, type_: str | None = None,
                 status: str | None = None, sort: str = 'recent',
                 viewer_id: int | None = None):
    blocked = _blocked_user_ids(db)
    topics = list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'community_topics')
        .order_by(WorkspaceRecord.created_at.desc())
        .limit(200)
    ))
    replies = list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'community_replies')
        .order_by(WorkspaceRecord.created_at.asc())
    ))
    by_topic: dict[str, list] = {}
    for reply in replies:
        rdata = reply.data or {}
        if _is_deleted(rdata):
            continue
        if portal and rdata.get('moderation') == 'suppressed':
            continue
        tid = rdata.get('topic_id')
        if isinstance(tid, str):
            entry = _reply_view(reply, portal=portal)
            entry['created_at_raw'] = reply.created_at
            by_topic.setdefault(tid, []).append(entry)
    needle = q.strip().casefold()
    items = []
    for topic in topics:
        data = topic.data or {}
        if _is_deleted(data):
            continue
        if portal and data.get('moderation') == 'suppressed':
            continue
        if portal and topic.author_id in blocked:
            continue
        if forum_id and data.get('forum_id') != forum_id:
            continue
        if type_ and data.get('type', 'question') != type_:
            continue
        if status and data.get('status', 'open') != status:
            continue
        if needle and needle not in (data.get('title', '') + ' ' + data.get('body', '')
                                     + ' ' + ' '.join(data.get('tags') or [])).casefold():
            continue
        topic_replies = by_topic.get(topic.id, [])
        item = _topic_view(topic, topic_replies, portal=portal,
                           include_escalation=include_escalation, viewer_id=viewer_id)
        if not portal:
            # Base behaviour (phase 7): staff lists flag blocked authors.
            item['author_blocked'] = topic.author_id in blocked
        for reply in item['replies']:
            reply.pop('created_at_raw', None)
        items.append(item)
    sticky = [item for item in items if item['sticky']]
    rest = [item for item in items if not item['sticky']]
    if sort == 'newest':
        rest.sort(key=lambda item: item['created_at'], reverse=True)
    elif sort == 'most_viewed':
        rest.sort(key=lambda item: item['views'], reverse=True)
    elif sort == 'most_liked':
        rest.sort(key=lambda item: item['likes'], reverse=True)
    elif sort == 'most_replied':
        rest.sort(key=lambda item: item['comments'], reverse=True)
    else:  # 'recent': most recently active first (reply or update)
        rest.sort(key=lambda item: item['last_activity_at'], reverse=True)
    ordered = sticky + rest
    return {'items': ordered[:50], 'total': len(ordered)}


def _list_forums(db):
    forums = list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'community_forums')
        .order_by(WorkspaceRecord.created_at.asc())
    ))
    topics = list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'community_topics')
    ))
    replies = list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'community_replies')
    ))
    reply_counts: dict[str, int] = {}
    for reply in replies:
        tid = (reply.data or {}).get('topic_id')
        if isinstance(tid, str) and not _is_deleted(reply.data or {}):
            reply_counts[tid] = reply_counts.get(tid, 0) + 1
    counts: dict[str | None, dict] = {}
    for topic in topics:
        data = topic.data or {}
        if _is_deleted(data):
            continue
        key = data.get('forum_id')
        slot = counts.setdefault(key, {'topics': 0, 'replies': 0, 'views': 0})
        slot['topics'] += 1
        slot['replies'] += reply_counts.get(topic.id, 0)
        slot['views'] += int(data.get('views') or 0)
    result = []
    for f in sorted(forums, key=lambda row: (int((row.data or {}).get('position') or 0), row.created_at)):
        slot = counts.get(f.id, {'topics': 0, 'replies': 0, 'views': 0})
        result.append(_forum_view(f, topic_count=slot['topics'], reply_count=slot['replies'],
                                  view_count=slot['views']))
    unassigned = counts.get(None, {'topics': 0, 'replies': 0, 'views': 0})
    return {'items': result, 'unassigned': unassigned}


# ------------------------------------------------- forums (increment 18)

@router.get('/portal/community/forums')
def portal_forums(request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions() as db:
        return _list_forums(db)


@router.get('/desk/community/forums')
def desk_forums(request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        return _list_forums(db)


@router.post('/desk/community/forums', status_code=201, dependencies=[Depends(mutation)])
def create_forum(payload: ForumPayload, request: Request, user=Depends(manager)):
    row = WorkspaceRecord(
        id=secrets.token_hex(16), kind='community_forums', group_id=1,
        ticket_id=None, author_id=user.id,
        data={'name': payload.name, 'description': payload.description,
              'category': payload.category, 'position': payload.position},
    )
    with request.app.state.sessions.begin() as db:
        db.add(row)
        audit(db, row, user, 'community.forum_created', {'name': payload.name})
    return _forum_view(row)


@router.get('/desk/community/forums/{forum_id}')
def desk_forum_detail(forum_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        forum = _get_forum_or_404(db, forum_id)
        listed = _list_topics(db, '', forum_id=forum_id)
        counts = _list_forums(db)
        view = next((f for f in counts['items'] if f['id'] == forum_id), _forum_view(forum))
        return {**view, 'topic_items': listed['items'], 'total_topics': listed['total']}


@router.put('/desk/community/forums/{forum_id}', dependencies=[Depends(mutation)])
def update_forum(forum_id: str, payload: ForumUpdatePayload, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = _get_forum_or_404(db, forum_id)
        data = dict(row.data or {})
        for key in ('name', 'description', 'category', 'position'):
            value = getattr(payload, key)
            if value is not None:
                data[key] = value
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        audit(db, row, user, 'community.forum_updated', {'forum_id': forum_id})
    return _forum_view(row)


@router.delete('/desk/community/forums/{forum_id}', dependencies=[Depends(mutation)])
def delete_forum(forum_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = _get_forum_or_404(db, forum_id)
        in_use = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'community_topics')
        ))
        if any((t.data or {}).get('forum_id') == forum_id and not _is_deleted(t.data or {})
               for t in in_use):
            raise HTTPException(409, 'This forum still has topics. Move or delete them first.')
        audit(db, row, user, 'community.forum_deleted', {'forum_id': forum_id})
        db.delete(row)
    return {'deleted': forum_id}


# ------------------------------------------------- dashboard (increment 18)

@router.get('/desk/community/dashboard')
def community_dashboard(request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        topics = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'community_topics')
            .order_by(WorkspaceRecord.created_at.desc())
            .limit(500)
        ))
        replies = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'community_replies')
        ))
        reports = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'community_reports')
        ))
        blocks = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'community_blocks')
        ))
        forums = _list_forums(db)
        live_topics = [t for t in topics if not _is_deleted(t.data or {})]
        live_replies = [r for r in replies if not _is_deleted(r.data or {})]
        reply_counts: dict[str, int] = {}
        contributors: dict[str, int] = {}
        for reply in live_replies:
            tid = (reply.data or {}).get('topic_id')
            if isinstance(tid, str):
                reply_counts[tid] = reply_counts.get(tid, 0) + 1
            name = (reply.data or {}).get('author_name', 'Member')
            contributors[name] = contributors.get(name, 0) + 1
        summaries = []
        for topic in live_topics:
            data = topic.data or {}
            summaries.append({
                'id': topic.id, 'title': data.get('title', ''),
                'type': data.get('type', 'question'), 'status': data.get('status', 'open'),
                'category': data.get('category', 'General'), 'forum_id': data.get('forum_id'),
                'author_name': data.get('author_name', 'Customer'),
                'views': int(data.get('views') or 0), 'replies': reply_counts.get(topic.id, 0),
                'votes': len(data.get('voter_ids') or []),
                'sticky': bool(data.get('sticky')),
                'ticket_requested': bool(data.get('ticket_requested')),
                'escalated_ticket_id': data.get('escalated_ticket_id'),
                'created_at': timestamp(topic.created_at),
            })
        by_status = {status: sum(1 for s in summaries if s['status'] == status)
                     for status in TOPIC_STATUSES}
        return {
            'totals': {
                'topics': len(summaries),
                'open': by_status['open'], 'answered': by_status['answered'],
                'closed': by_status['closed'],
                'replies': len(live_replies),
                'views': sum(s['views'] for s in summaries),
                'votes': sum(s['votes'] for s in summaries),
                'forums': len(forums['items']),
                'unassigned_topics': forums['unassigned']['topics'],
                'ticket_requested': sum(1 for s in summaries
                                        if s['ticket_requested'] and not s['escalated_ticket_id']),
                'open_reports': sum(1 for r in reports if (r.data or {}).get('status') == 'open'),
                'suppressed_topics': sum(1 for t in live_topics if (t.data or {}).get('moderation') == 'suppressed'),
                'active_blocks': sum(1 for b in blocks if (b.data or {}).get('status') == 'active'),
                'deleted': len(topics) - len(live_topics),
            },
            'top_topics': sorted(summaries, key=lambda s: s['views'], reverse=True)[:5],
            'most_replied': sorted(summaries, key=lambda s: s['replies'], reverse=True)[:5],
            'recent': summaries[:10],
            'ticket_requests': [s for s in summaries if s['ticket_requested'] and not s['escalated_ticket_id']][:10],
            'forums': forums['items'],
            'top_contributors': sorted(
                [{'name': name, 'replies': count} for name, count in contributors.items()],
                key=lambda row: row['replies'], reverse=True)[:5],
        }


# ------------------------------------------------- topic list & detail (increment 18 extends)

@router.get('/portal/community')
def portal_topics(request: Request, q: str = Query(default='', max_length=120),
                  forum_id: str | None = Query(default=None, max_length=32),
                  type_: str | None = Query(default=None, alias='type', pattern='^(question|discussion|announcement|idea)$'),
                  status: str | None = Query(default=None, pattern='^(open|answered|closed)$'),
                  sort: str = Query(default='recent', pattern='^(recent|newest|most_viewed|most_liked|most_replied)$'),
                  user=Depends(customer_identity)):
    with request.app.state.sessions() as db:
        return _list_topics(db, q, portal=True, forum_id=forum_id, type_=type_,
                            status=status, sort=sort, viewer_id=user.id)


@router.get('/desk/community')
def desk_topics(request: Request, q: str = Query(default='', max_length=120),
                forum_id: str | None = Query(default=None, max_length=32),
                type_: str | None = Query(default=None, alias='type', pattern='^(question|discussion|announcement|idea)$'),
                status: str | None = Query(default=None, pattern='^(open|answered|closed)$'),
                sort: str = Query(default='recent', pattern='^(recent|newest|most_viewed|most_liked|most_replied)$'),
                user=Depends(identity)):
    with request.app.state.sessions() as db:
        return _list_topics(db, q, include_escalation=True, forum_id=forum_id,
                            type_=type_, status=status, sort=sort, viewer_id=user.id)


def _detail_view(db, topic: WorkspaceRecord, *, portal: bool, viewer_id: int | None,
                 include_escalation: bool = False) -> dict:
    data = topic.data or {}
    if portal and data.get('moderation') == 'suppressed':
        raise HTTPException(404, 'Community topic not found.')
    replies = list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'community_replies')
        .order_by(WorkspaceRecord.created_at.asc())
    ))
    entries = []
    for reply in replies:
        rdata = reply.data or {}
        if rdata.get('topic_id') != topic.id or _is_deleted(rdata):
            continue
        if portal and rdata.get('moderation') == 'suppressed':
            continue
        entry = _reply_view(reply, portal=portal)
        entry['created_at_raw'] = reply.created_at
        entries.append(entry)
    view = _topic_view(topic, entries, portal=portal, include_escalation=include_escalation,
                       viewer_id=viewer_id, include_featured_data=True)
    for entry in view['replies']:
        entry.pop('created_at_raw', None)
    staff_replies = [e for e in view['replies'] if e['staff']]
    view['insights'] = {
        'views': view['views'], 'replies': view['comments'], 'votes': view['likes'],
        'accepted': view['accepted_reply_id'] is not None,
        'first_staff_reply_at': staff_replies[0]['created_at'] if staff_replies else None,
        'contributors': sorted(
            {e['author_name'] for e in view['replies']}),
        'tags': view['tags'],
        'followers': view['followers'],
        'ticket_requested': view['ticket_requested'],
    }
    return view


@router.post('/portal/community/{topic_id}/view', dependencies=[Depends(mutation)])
def portal_topic_view(topic_id: str, request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions.begin() as db:
        topic = _get_topic_or_404(db, topic_id)
        if (topic.data or {}).get('moderation') == 'suppressed':
            raise HTTPException(404, 'Community topic not found.')
        data = dict(topic.data or {})
        data['views'] = int(data.get('views') or 0) + 1
        topic.data = data
        topic.updated_at = utcnow()
    return {'views': data['views']}


@router.post('/desk/community/{topic_id}/view', dependencies=[Depends(mutation)])
def desk_topic_view(topic_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        topic = _get_topic_or_404(db, topic_id)
        data = dict(topic.data or {})
        data['views'] = int(data.get('views') or 0) + 1
        topic.data = data
        topic.updated_at = utcnow()
    return {'views': data['views']}


def _topic_row(payload, *, author_id: int, author_name: str, staff: bool):
    tags = _clean_tags(payload.tags)
    email_to = _clean_email_to(payload.email_to)
    followers = [author_id] if payload.follow else []
    data = {
        'title': payload.title, 'body': payload.body, 'category': payload.category,
        'type': payload.type, 'forum_id': payload.forum_id, 'tags': tags,
        'seo': {'title_tag': payload.seo.title_tag, 'use_in_title': payload.seo.use_in_title,
                'meta_keywords': payload.seo.meta_keywords,
                'meta_description': payload.seo.meta_description},
        'email_to': email_to, 'follower_ids': followers,
        'sticky': bool(getattr(payload, 'sticky', False)),
        'status': 'open', 'views': 0, 'voter_ids': [], 'accepted_reply_id': None,
        'ticket_requested': bool(payload.wants_ticket),
        'featured_image': None, 'attachments': [], 'moderation': None,
    }
    return WorkspaceRecord(
        id=secrets.token_hex(16), kind='community_topics', group_id=1,
        ticket_id=None, author_id=author_id, data=data,
    )


@router.post('/portal/community', status_code=201, dependencies=[Depends(mutation)])
def create_portal_topic(payload: TopicPayload, request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions() as db:
        _require_not_blocked(db, user.id)
        if payload.forum_id:
            _get_forum_or_404(db, payload.forum_id)
    row = _topic_row(payload, author_id=user.id, author_name=user.name, staff=False)
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return {'id': row.id, 'title': payload.title, 'category': payload.category,
            'type': payload.type, 'ticket_requested': bool(payload.wants_ticket),
            'created_at': timestamp(row.created_at)}


@router.post('/desk/community', status_code=201, dependencies=[Depends(mutation)])
def create_desk_topic(payload: DeskTopicPayload, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        if payload.forum_id:
            _get_forum_or_404(db, payload.forum_id)
    row = _topic_row(payload, author_id=user.id, author_name=user.name, staff=True)
    with request.app.state.sessions.begin() as db:
        db.add(row)
        audit(db, row, user, 'community.topic_created',
              {'title': payload.title, 'type': payload.type, 'sticky': bool(payload.sticky)})
    return {'id': row.id, 'title': payload.title, 'category': payload.category,
            'type': payload.type, 'sticky': bool(payload.sticky),
            'created_at': timestamp(row.created_at)}


def _add_reply(db, topic_id: str, actor_id: int, actor_name: str, staff: bool, body: str,
               request=None, uploads: list[CommunityUpload] | None = None):
    _require_not_blocked(db, actor_id)
    topic = db.get(WorkspaceRecord, topic_id)
    if topic is None or topic.kind != 'community_topics' or _is_deleted(topic.data or {}):
        raise HTTPException(404, 'Community topic not found.')
    if (topic.data or {}).get('moderation') == 'suppressed':
        raise HTTPException(409, 'This topic is suppressed and no longer accepts replies.')
    if (topic.data or {}).get('status') == 'closed':
        raise HTTPException(409, 'This topic is closed and no longer accepts replies.')
    stored = _scan_and_store_uploads(request, uploads or []) if uploads else []
    row = WorkspaceRecord(
        id=secrets.token_hex(16),
        kind='community_replies',
        group_id=1,
        ticket_id=None,
        author_id=actor_id,
        data={'topic_id': topic_id, 'body': body, 'author_name': actor_name, 'staff': staff,
              'attachments': stored},
    )
    db.add(row)
    return {'id': row.id, 'body': body, 'author_name': actor_name, 'staff': staff,
            'attachments': [_attachment_meta(a) for a in stored],
            'created_at': timestamp(utcnow())}


@router.post('/portal/community/{topic_id}/replies', status_code=201, dependencies=[Depends(mutation)])
def portal_reply(topic_id: str, payload: ReplyPayload, request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions.begin() as db:
        return _add_reply(db, topic_id, user.id, user.name, False, payload.body,
                          request=request, uploads=payload.attachments)


@router.post('/desk/community/{topic_id}/replies', status_code=201, dependencies=[Depends(mutation)])
def desk_reply(topic_id: str, payload: ReplyPayload, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        return _add_reply(db, topic_id, user.id, user.name, True, payload.body,
                          request=request, uploads=payload.attachments)


@router.post('/portal/community/{topic_id}/vote', dependencies=[Depends(mutation)])
def vote_topic(topic_id: str, request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions.begin() as db:
        topic = db.get(WorkspaceRecord, topic_id)
        if topic is None or topic.kind != 'community_topics' or _is_deleted(topic.data or {}):
            raise HTTPException(404, 'Community topic not found.')
        data = dict(topic.data or {})
        voters = list(data.get('voter_ids', []))
        if user.id in voters:
            voters.remove(user.id)
        else:
            voters.append(user.id)
        data['voter_ids'] = voters
        topic.data = data
        topic.updated_at = utcnow()
    return {'votes': len(voters), 'voted': user.id in voters}


@router.post('/portal/community/{topic_id}/accept/{reply_id}', dependencies=[Depends(mutation)])
def portal_accept(topic_id: str, reply_id: str, request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions.begin() as db:
        topic = db.get(WorkspaceRecord, topic_id)
        if topic is None or topic.kind != 'community_topics' or _is_deleted(topic.data or {}):
            raise HTTPException(404, 'Community topic not found.')
        if topic.author_id != user.id:
            raise HTTPException(403, 'Only the topic author can accept a solution.')
        reply = db.get(WorkspaceRecord, reply_id)
        if reply is None or reply.kind != 'community_replies' or (reply.data or {}).get('topic_id') != topic_id:
            raise HTTPException(404, 'Reply not found for this topic.')
        data = dict(topic.data or {})
        data['accepted_reply_id'] = reply_id
        data['status'] = 'answered'
        topic.data = data
        topic.updated_at = utcnow()
    return {'accepted_reply_id': reply_id}


# ------------------------------------------------- follow / status / sticky (increment 18)

def _toggle_follow(db, topic_id: str, user_id: int, *, portal: bool):
    topic = db.get(WorkspaceRecord, topic_id)
    if topic is None or topic.kind != 'community_topics' or _is_deleted(topic.data or {}):
        raise HTTPException(404, 'Community topic not found.')
    if portal and (topic.data or {}).get('moderation') == 'suppressed':
        raise HTTPException(404, 'Community topic not found.')
    data = dict(topic.data or {})
    followers = list(data.get('follower_ids') or [])
    if user_id in followers:
        followers.remove(user_id)
        following = False
    else:
        followers.append(user_id)
        following = True
    data['follower_ids'] = followers
    topic.data = data
    topic.updated_at = utcnow()
    return {'following': following, 'followers': len(followers)}


@router.post('/portal/community/{topic_id}/follow', dependencies=[Depends(mutation)])
def portal_follow(topic_id: str, request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions.begin() as db:
        return _toggle_follow(db, topic_id, user.id, portal=True)


@router.post('/desk/community/{topic_id}/follow', dependencies=[Depends(mutation)])
def desk_follow(topic_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        return _toggle_follow(db, topic_id, user.id, portal=False)


@router.post('/desk/community/{topic_id}/status', dependencies=[Depends(mutation)])
def set_topic_status(topic_id: str, payload: TopicStatusPayload, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        topic = _get_topic_or_404(db, topic_id)
        data = dict(topic.data or {})
        data['status'] = payload.status
        topic.data = data
        topic.updated_at = utcnow()
        topic.version += 1
        audit(db, topic, user, 'community.topic_status', {'status': payload.status})
    return {'id': topic.id, 'status': payload.status}


@router.post('/desk/community/{topic_id}/sticky', dependencies=[Depends(mutation)])
def set_topic_sticky(topic_id: str, payload: StickyPayload, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        topic = _get_topic_or_404(db, topic_id)
        data = dict(topic.data or {})
        data['sticky'] = bool(payload.sticky)
        topic.data = data
        topic.updated_at = utcnow()
        topic.version += 1
        audit(db, topic, user, 'community.topic_sticky', {'sticky': bool(payload.sticky)})
    return {'id': topic.id, 'sticky': bool(payload.sticky)}


# ------------------------------------------------- topic attachments & featured image (increment 18)

def _store_topic_attachments(db, topic: WorkspaceRecord, request, uploads):
    stored = _scan_and_store_uploads(request, uploads)
    data = dict(topic.data or {})
    existing = list(data.get('attachments') or [])
    if len(existing) + len(stored) > MAX_TOPIC_ATTACHMENTS:
        raise HTTPException(413, 'A topic holds at most %d attachments.' % MAX_TOPIC_ATTACHMENTS)
    data['attachments'] = existing + stored
    topic.data = data
    topic.updated_at = utcnow()
    topic.version += 1
    return [_attachment_meta(a) for a in data['attachments']]


@router.post('/desk/community/{topic_id}/attachments', status_code=201, dependencies=[Depends(mutation)])
def add_topic_attachment(topic_id: str, payload: CommunityUpload, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        topic = _get_topic_or_404(db, topic_id)
        stored = _store_topic_attachments(db, topic, request, [payload])
        audit(db, topic, user, 'community.topic_attachment_added', {'filename': payload.filename})
    return {'attachments': stored}


@router.post('/portal/community/{topic_id}/attachments', status_code=201, dependencies=[Depends(mutation)])
def add_portal_topic_attachment(topic_id: str, payload: CommunityUpload, request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions.begin() as db:
        topic = _get_topic_or_404(db, topic_id)
        if topic.author_id != user.id:
            raise HTTPException(403, 'Only the topic author can add attachments to this topic.')
        stored = _store_topic_attachments(db, topic, request, [payload])
    return {'attachments': stored}


def _download_attachment(db, topic_id: str, filename: str, *, portal: bool):
    topic = _get_topic_or_404(db, topic_id)
    if portal and (topic.data or {}).get('moderation') == 'suppressed':
        raise HTTPException(404, 'Community topic not found.')
    if not safe_filename(filename):
        raise HTTPException(404, 'Attachment not found on this topic.')
    stored = next((a for a in ((topic.data or {}).get('attachments') or [])
                   if a.get('filename') == filename), None)
    if stored is None or not stored.get('data'):
        raise HTTPException(404, 'Attachment not found on this topic.')
    return Response(content=base64.b64decode(stored['data']),
                    media_type=stored.get('mime-type') or 'application/octet-stream',
                    headers=download_headers(filename))


@router.get('/desk/community/{topic_id}/attachments/{filename}')
def download_topic_attachment(topic_id: str, filename: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        return _download_attachment(db, topic_id, filename, portal=False)


@router.get('/portal/community/{topic_id}/attachments/{filename}')
def download_portal_topic_attachment(topic_id: str, filename: str, request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions() as db:
        return _download_attachment(db, topic_id, filename, portal=True)


def _set_featured_image(db, topic: WorkspaceRecord, request, payload: FeaturedImageUpload):
    if not safe_filename(payload.filename):
        raise HTTPException(422, 'Choose a file with a valid name.')
    try:
        content = base64.b64decode(payload.data, validate=True)
    except (ValueError, UnicodeError):
        raise HTTPException(422, 'A featured image could not be read.') from None
    mime = _featured_image_bytes(payload.filename, content)
    scan(request, content)
    data = dict(topic.data or {})
    data['featured_image'] = {'filename': payload.filename, 'mime-type': mime,
                              'size': len(content),
                              'data': base64.b64encode(content).decode('ascii')}
    topic.data = data
    topic.updated_at = utcnow()
    topic.version += 1
    return _featured_image_meta(data['featured_image'])


@router.post('/desk/community/{topic_id}/featured-image', status_code=201, dependencies=[Depends(mutation)])
def set_desk_featured_image(topic_id: str, payload: FeaturedImageUpload, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        topic = _get_topic_or_404(db, topic_id)
        meta = _set_featured_image(db, topic, request, payload)
        audit(db, topic, user, 'community.topic_featured_image', {'filename': payload.filename})
    return {'featured_image': meta}


@router.post('/portal/community/{topic_id}/featured-image', status_code=201, dependencies=[Depends(mutation)])
def set_portal_featured_image(topic_id: str, payload: FeaturedImageUpload, request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions.begin() as db:
        topic = _get_topic_or_404(db, topic_id)
        if topic.author_id != user.id:
            raise HTTPException(403, 'Only the topic author can set the featured image for this topic.')
        meta = _set_featured_image(db, topic, request, payload)
    return {'featured_image': meta}


class EscalateTopicPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    request_id: UUID | None = None


def _escalation_receipt_key(topic_id: str) -> str:
    return str(uuid5(NAMESPACE_URL, f'priyo-cx:community-escalate:{topic_id}'))


def _escalation_marker(topic_id: str) -> str:
    return f'[priyo-community-topic:{topic_id}]'


def _persist_escalation_in_tx(db, topic: WorkspaceRecord, ticket_id: int, actor_id: int, *, recovered: bool = False):
    data = dict(topic.data or {})
    if data.get('escalated_ticket_id') == ticket_id:
        return
    data['escalated_ticket_id'] = ticket_id
    topic.data = data
    topic.version = (topic.version or 1) + 1
    topic.updated_at = utcnow()
    detail = {'ticket_id': ticket_id}
    if recovered:
        detail['recovered'] = True
    db.add(WorkspaceAudit(
        id=secrets.token_hex(16),
        record_id=topic.id,
        actor_id=actor_id,
        action='community.escalated',
        detail=detail,
    ))


def _mark_action_status(sessions, key: str, status: str):
    try:
        with sessions.begin() as db:
            db.execute(
                update(NativeAction)
                .where(NativeAction.id == key, NativeAction.status == 'sending')
                .values(status=status)
            )
    except Exception:
        pass


def _recover_escalated_ticket(user, topic_id: str, expected_title: str, customer_id: int, marker: str) -> int | None:
    try:
        res = user.client.get(
            '/api/v1/tickets/search',
            params={
                'query': topic_id,
                'condition[ticket.customer_id][operator]': 'is',
                'condition[ticket.customer_id][value][]': str(customer_id),
                'expand': 'true',
                'per_page': 20,
                'page': 1,
            },
        )
    except httpx.HTTPError:
        return None
    if res.status_code in (401, 403):
        raise HTTPException(res.status_code, 'The support record is unavailable or your access has changed.')
    if res.status_code != 200:
        return None
    try:
        rows = res.json()
    except (ValueError, TypeError):
        return None
    if not isinstance(rows, list):
        return None
    for row in rows:
        if not isinstance(row, dict):
            continue
        tid = row.get('id')
        if type(tid) is not int or tid <= 0:
            continue
        if row.get('customer_id') != customer_id or row.get('title') != expected_title:
            continue
        if not set(user.groups.get(row.get('group_id'), [])).intersection({'read', 'change', 'full'}):
            continue
        try:
            art_res = user.client.get(f'/api/v1/ticket_articles/by_ticket/{tid}', params={'expand': 'true'})
            if art_res.status_code != 200:
                continue
            articles = art_res.json()
        except (httpx.HTTPError, ValueError, TypeError):
            continue
        if isinstance(articles, list) and any(
            isinstance(a, dict) and marker in (a.get('body') or '')
            for a in articles
        ):
            return tid
    return None


@router.post('/desk/community/{topic_id}/escalate', status_code=201, dependencies=[Depends(mutation)])
def escalate_to_ticket(topic_id: str, payload: EscalateTopicPayload, request: Request, user=Depends(identity)):
    if len(topic_id) > 32:
        raise HTTPException(404, 'Community topic not found.')
    user.group(payload.group_id, write=True)

    key = _escalation_receipt_key(topic_id)
    marker = _escalation_marker(topic_id)
    fingerprint = hashlib.sha256(
        json.dumps({'operation': 'community_escalate', 'topic_id': topic_id}, sort_keys=True).encode()
    ).hexdigest()

    existing_ticket_id: int | None = None
    needs_recovery = False
    ticket_title = ''
    customer_id = 0
    ticket_payload: dict | None = None

    with request.app.state.sessions() as db:
        topic = db.scalar(
            select(WorkspaceRecord).where(WorkspaceRecord.id == topic_id).with_for_update()
        )
        if topic is None or topic.kind != 'community_topics':
            raise HTTPException(404, 'Community topic not found.')
        data = dict(topic.data or {})
        if data.get('escalated_ticket_id'):
            existing_ticket_id = int(data['escalated_ticket_id'])
        else:
            if type(topic.author_id) is not int or topic.author_id <= 0:
                raise HTTPException(422, 'Topic author must be a valid customer account.')
            customer_id = topic.author_id
            title = data.get('title') or 'Community question'
            body = data.get('body') or ''
            ticket_title = f'[Community] {title}'[:200]
            ticket_payload = {
                'title': ticket_title,
                'group_id': payload.group_id,
                'customer_id': customer_id,
                'priority_id': 2,
                'state': 'new',
                'article': {
                    'subject': ticket_title,
                    'body': f'Escalated from community topic {topic_id}.\n{marker}\n\n{body}',
                    'content_type': 'text/plain',
                    'type': 'note',
                    'sender': 'Agent',
                    'internal': True,
                },
            }

            action = db.get(NativeAction, key)
            if action is None:
                action = NativeAction(
                    id=key,
                    actor_id=user.id,
                    ticket_id=0,
                    fingerprint=fingerprint,
                    status='pending',
                )
                try:
                    db.add(action)
                    db.commit()
                except IntegrityError:
                    db.rollback()
                    db.expire_all()
                    topic = db.scalar(
                        select(WorkspaceRecord).where(WorkspaceRecord.id == topic_id).with_for_update()
                    )
                    if topic is None or topic.kind != 'community_topics':
                        raise HTTPException(404, 'Community topic not found.')
                    if (topic.data or {}).get('escalated_ticket_id'):
                        existing_ticket_id = int(topic.data['escalated_ticket_id'])
                    action = db.get(NativeAction, key)

            if existing_ticket_id is None:
                if action is not None and action.status == 'posted' and action.ticket_id > 0:
                    _persist_escalation_in_tx(db, topic, action.ticket_id, user.id, recovered=True)
                    db.commit()
                    existing_ticket_id = action.ticket_id
                elif action is not None and action.status in ('sending', 'unknown'):
                    db.rollback()
                    needs_recovery = True
                else:
                    claim = db.execute(
                        update(NativeAction)
                        .where(NativeAction.id == key, NativeAction.status.in_(('pending', 'rejected')))
                        .values(status='sending', actor_id=user.id, fingerprint=fingerprint)
                    )
                    db.commit()
                    if claim.rowcount != 1:
                        db.expire_all()
                        topic = db.get(WorkspaceRecord, topic_id)
                        action = db.get(NativeAction, key)
                        if topic and (topic.data or {}).get('escalated_ticket_id'):
                            existing_ticket_id = int(topic.data['escalated_ticket_id'])
                        elif action and action.status == 'posted' and action.ticket_id > 0:
                            if topic:
                                _persist_escalation_in_tx(db, topic, action.ticket_id, user.id, recovered=True)
                                db.commit()
                            existing_ticket_id = action.ticket_id
                        elif action and action.status in ('sending', 'unknown'):
                            db.rollback()
                            needs_recovery = True
                        else:
                            raise HTTPException(409, 'Ticket escalation is already in progress or uncertain. Check the ticket queue before trying again.')

    if existing_ticket_id is not None:
        checked(user, existing_ticket_id)
        return {'ticket_id': existing_ticket_id, 'duplicate': True}

    if needs_recovery:
        found_tid = _recover_escalated_ticket(user, topic_id, ticket_title, customer_id, marker)
        if found_tid is not None:
            with request.app.state.sessions.begin() as db:
                topic = db.scalar(
                    select(WorkspaceRecord).where(WorkspaceRecord.id == topic_id).with_for_update()
                )
                action = db.get(NativeAction, key)
                final_tid = found_tid
                if topic and (topic.data or {}).get('escalated_ticket_id'):
                    final_tid = int(topic.data['escalated_ticket_id'])
                if action is not None:
                    action.status = 'posted'
                    action.ticket_id = final_tid
                if topic is not None and topic.kind == 'community_topics':
                    _persist_escalation_in_tx(db, topic, final_tid, user.id, recovered=True)
            checked(user, final_tid)
            return {'ticket_id': final_tid, 'duplicate': True}
        raise HTTPException(409, 'Ticket escalation is in progress or uncertain. Check the ticket queue before trying again.')

    try:
        response = user.client.post('/api/v1/tickets', params={'expand': 'true'}, json=ticket_payload)
    except httpx.HTTPError:
        _mark_action_status(request.app.state.sessions, key, 'unknown')
        raise HTTPException(409, 'The connection ended before ticket escalation was confirmed. Check the ticket queue; this request will not be resent automatically.') from None

    if response.status_code not in (200, 201):
        if response.status_code >= 500:
            _mark_action_status(request.app.state.sessions, key, 'unknown')
            raise HTTPException(409, 'Ticket escalation was not confirmed. Check the ticket queue before trying again.')
        _mark_action_status(request.app.state.sessions, key, 'rejected')
        if response.status_code in (401, 403, 404):
            raise HTTPException(response.status_code, 'The support record is unavailable or your access has changed.')
        if response.status_code == 422:
            raise HTTPException(422, 'The support service could not create a ticket for this topic.')
        raise HTTPException(409, 'Ticket escalation was rejected by the support service.')

    try:
        native = response.json()
        ticket_id = native.get('id') if isinstance(native, dict) else None
        if type(ticket_id) is not int or ticket_id <= 0:
            raise ValueError('Invalid ticket response')
    except (ValueError, TypeError):
        _mark_action_status(request.app.state.sessions, key, 'unknown')
        raise HTTPException(409, 'Ticket escalation returned an unreadable response. Check the ticket queue before trying again.') from None

    with request.app.state.sessions.begin() as db:
        topic = db.scalar(
            select(WorkspaceRecord).where(WorkspaceRecord.id == topic_id).with_for_update()
        )
        action = db.get(NativeAction, key)
        if action is not None:
            action.status = 'posted'
            action.ticket_id = ticket_id
        if topic is not None and topic.kind == 'community_topics':
            _persist_escalation_in_tx(db, topic, ticket_id, user.id, recovered=False)
    return {'ticket_id': ticket_id, 'duplicate': False}


# ------------------------------------------------- moderation (Phase 7, module 25)
#
# Report / block / suppress, all audited. Suppressed topics and replies
# disappear from the portal list (staff still see them, flagged);
# blocked users cannot post topics or replies (403) and their topics
# disappear from the portal list. Suppression and blocks are reversible;
# reports stay on record after resolution.


class ReportPayload(StrictModel):
    target: str = Field(pattern='^(topic|reply)$')
    target_id: str = Field(min_length=8, max_length=64)
    reason: str = Field(min_length=5, max_length=1000)


class BlockPayload(StrictModel):
    reason: str = Field(min_length=5, max_length=500)


class ResolveReportPayload(StrictModel):
    action: str = Field(pattern='^(dismiss|suppress_topic|suppress_reply|block_author)$')
    notes: str = Field(default='', max_length=1000)


def _moderation_view(row: WorkspaceRecord) -> dict:
    return {'id': row.id, 'group_id': row.group_id, 'ticket_id': row.ticket_id,
            'author_id': row.author_id, **(row.data or {}),
            'created_at': timestamp(row.created_at)}


def _user_names(db, user, ids) -> dict:
    """{user id: display name} for moderation/recycle rows (D22: the UI
    shows names, never raw ids). Best-effort: core table first, then the
    native directory; a missing name stays missing and the UI says so."""
    wanted = {i for i in ids if isinstance(i, int) and i > 1}
    names = {}
    if not wanted:
        return names
    try:
        from .core.models import CoreUser
        for row in db.scalars(select(CoreUser).where(CoreUser.id.in_(wanted))):
            name = ' '.join(part for part in (row.firstname, row.lastname) if part).strip()
            if name:
                names[row.id] = name
    except Exception:  # noqa: BLE001 - native backend has no core users
        pass
    missing = wanted - set(names)
    if missing and user is not None:
        try:
            response = user.client.get('/api/v1/users/search',
                                       params={'ids[]': sorted(missing), 'per_page': 100, 'page': 1})
            if response.status_code == 200 and isinstance(response.json(), list):
                for row in response.json():
                    name = ' '.join(filter(None, [row.get('firstname'), row.get('lastname')])).strip()
                    if name and row.get('id') in missing:
                        names[row['id']] = name
        except Exception:  # noqa: BLE001 - names are display-only
            pass
    return names


def _report_target(db, target: str, target_id: str) -> WorkspaceRecord:
    kind = 'community_topics' if target == 'topic' else 'community_replies'
    row = db.get(WorkspaceRecord, target_id)
    if row is None or row.kind != kind:
        raise HTTPException(404, 'Reported content not found.')
    return row


def _file_report(db, reporter_id: int, reporter_staff: bool, payload: ReportPayload):
    target_row = _report_target(db, payload.target, payload.target_id)
    # A report's author is its reporter, so the indexed author column narrows this to the reporter's own reports.
    existing = list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'community_reports',
               WorkspaceRecord.author_id == reporter_id)))
    for row in existing:
        data = row.data or {}
        if (data.get('target_id') == payload.target_id
                and data.get('reporter_id') == reporter_id
                and data.get('status') == 'open'):
            raise HTTPException(409, 'You have already reported this content.')
    row = WorkspaceRecord(
        id=secrets.token_hex(16), kind='community_reports', group_id=1,
        ticket_id=None, author_id=reporter_id,
        data={'target': payload.target, 'target_id': payload.target_id,
              'target_author_id': target_row.author_id,
              'reason': payload.reason, 'reporter_staff': reporter_staff,
              'reporter_id': reporter_id, 'status': 'open',
              'decision': None, 'resolved_by': None},
    )
    db.add(row)
    db.flush()
    return row


@router.post('/portal/community/reports', status_code=201, dependencies=[Depends(mutation)])
def portal_report(payload: ReportPayload, request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions.begin() as db:
        row = _file_report(db, user.id, False, payload)
    return _moderation_view(row)


@router.post('/desk/community/reports', status_code=201, dependencies=[Depends(mutation)])
def desk_report(payload: ReportPayload, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = _file_report(db, user.id, True, payload)
    return _moderation_view(row)


def _set_moderation(db, row: WorkspaceRecord, value: str | None, user, action: str):
    data = dict(row.data or {})
    data['moderation'] = value
    row.data = data
    row.updated_at = utcnow()
    row.version += 1
    audit(db, row, user, action, {'target_id': row.id})


@router.post('/desk/community/topics/{topic_id}/suppress', dependencies=[Depends(mutation)])
def suppress_topic(topic_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, topic_id)
        if row is None or row.kind != 'community_topics':
            raise HTTPException(404, 'Community topic not found.')
        if (row.data or {}).get('moderation') == 'suppressed':
            raise HTTPException(409, 'This topic is already suppressed.')
        _set_moderation(db, row, 'suppressed', user, 'community.topic_suppressed')
    return _moderation_view(row)


@router.post('/desk/community/topics/{topic_id}/restore', dependencies=[Depends(mutation)])
def restore_topic(topic_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, topic_id)
        if row is None or row.kind != 'community_topics':
            raise HTTPException(404, 'Community topic not found.')
        if (row.data or {}).get('moderation') != 'suppressed':
            raise HTTPException(409, 'This topic is not suppressed.')
        _set_moderation(db, row, None, user, 'community.topic_restored')
    return _moderation_view(row)


@router.post('/desk/community/replies/{reply_id}/suppress', dependencies=[Depends(mutation)])
def suppress_reply(reply_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, reply_id)
        if row is None or row.kind != 'community_replies':
            raise HTTPException(404, 'Community reply not found.')
        if (row.data or {}).get('moderation') == 'suppressed':
            raise HTTPException(409, 'This reply is already suppressed.')
        _set_moderation(db, row, 'suppressed', user, 'community.reply_suppressed')
    return _moderation_view(row)


@router.post('/desk/community/replies/{reply_id}/restore', dependencies=[Depends(mutation)])
def restore_reply(reply_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, reply_id)
        if row is None or row.kind != 'community_replies':
            raise HTTPException(404, 'Community reply not found.')
        if (row.data or {}).get('moderation') != 'suppressed':
            raise HTTPException(409, 'This reply is not suppressed.')
        _set_moderation(db, row, None, user, 'community.reply_restored')
    return _moderation_view(row)


@router.post('/desk/community/users/{user_id}/block', status_code=201, dependencies=[Depends(mutation)])
def block_user(user_id: int, payload: BlockPayload, request: Request, user=Depends(manager)):
    if user_id == user.id:
        raise HTTPException(422, 'You cannot block yourself.')
    bid = _block_id(user_id)
    now = utcnow()
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, bid)
        if row is not None and (row.data or {}).get('status') == 'active':
            raise HTTPException(409, 'This user is already blocked.')
        if row is None:
            row = WorkspaceRecord(
                id=bid, kind='community_blocks', group_id=1, ticket_id=None,
                author_id=user.id,
                data={'user_id': user_id, 'reason': payload.reason, 'status': 'active'},
                created_at=now, updated_at=now)
            db.add(row)
            db.flush()
        else:
            data = dict(row.data or {})
            data.update({'reason': payload.reason, 'status': 'active'})
            row.data = data
            row.updated_at = now
            row.version += 1
        audit(db, row, user, 'community.user_blocked', {'user_id': user_id})
    return _moderation_view(row)


@router.post('/desk/community/users/{user_id}/unblock', dependencies=[Depends(mutation)])
def unblock_user(user_id: int, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, _block_id(user_id))
        if row is None or row.kind != 'community_blocks':
            raise HTTPException(404, 'No block record found for this user.')
        if (row.data or {}).get('status') != 'active':
            raise HTTPException(409, 'This user is not currently blocked.')
        data = dict(row.data or {})
        data['status'] = 'removed'
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        audit(db, row, user, 'community.user_unblocked', {'user_id': user_id})
    return _moderation_view(row)


@router.post('/desk/community/reports/{report_id}/resolve', dependencies=[Depends(mutation)])
def resolve_report(report_id: str, payload: ResolveReportPayload,
                   request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, report_id)
        if row is None or row.kind != 'community_reports':
            raise HTTPException(404, 'Report not found.')
        data = dict(row.data or {})
        if data.get('status') != 'open':
            raise HTTPException(409, 'This report is already resolved.')
        target_row = _report_target(db, data['target'], data['target_id'])
        if payload.action == 'suppress_topic':
            if data['target'] != 'topic':
                raise HTTPException(422, 'suppress_topic applies to a reported topic, not a reply.')
            _set_moderation(db, target_row, 'suppressed', user, 'community.topic_suppressed')
        elif payload.action == 'suppress_reply':
            if data['target'] != 'reply':
                raise HTTPException(422, 'suppress_reply applies to a reported reply, not a topic.')
            _set_moderation(db, target_row, 'suppressed', user, 'community.reply_suppressed')
        elif payload.action == 'block_author':
            author_id = target_row.author_id
            if author_id == user.id:
                raise HTTPException(422, 'You cannot block yourself.')
            bid = _block_id(author_id)
            block = db.get(WorkspaceRecord, bid)
            now = utcnow()
            if block is None:
                block = WorkspaceRecord(
                    id=bid, kind='community_blocks', group_id=1, ticket_id=None,
                    author_id=user.id,
                    data={'user_id': author_id,
                          'reason': f"Blocked after report {report_id}: {data.get('reason', '')}"[:500],
                          'status': 'active'},
                    created_at=now, updated_at=now)
                db.add(block)
                db.flush()
            elif (block.data or {}).get('status') != 'active':
                bdata = dict(block.data or {})
                bdata['status'] = 'active'
                block.data = bdata
                block.updated_at = now
                block.version += 1
            audit(db, block, user, 'community.user_blocked', {'user_id': author_id})
        data['status'] = 'resolved'
        data['decision'] = payload.action
        data['notes'] = payload.notes
        data['resolved_by'] = user.id
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        audit(db, row, user, 'community.report_resolved', {'decision': payload.action})
    return _moderation_view(row)


@router.get('/desk/community/moderation')
def moderation_queue(request: Request, user=Depends(manager)):
    with request.app.state.sessions() as db:
        reports = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'community_reports')))
        topics = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'community_topics')))
        replies = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'community_replies')))
        blocks = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'community_blocks')))
        names = _user_names(db, user,
                            [(r.data or {}).get('reporter_id') for r in reports]
                            + [(r.data or {}).get('target_author_id') for r in reports]
                            + [(b.data or {}).get('user_id') for b in blocks])
    targets = {t.id: (t.data or {}).get('title') for t in topics}
    targets.update({r.id: ((r.data or {}).get('body') or '')[:120] for r in replies})

    def report_view(row):
        data = row.data or {}
        return {**_moderation_view(row),
                'reporter_name': names.get(data.get('reporter_id')),
                'target_author_name': names.get(data.get('target_author_id')),
                'target_title': targets.get(data.get('target_id')) or None}

    return {
        'open_reports': [report_view(r) for r in reports
                         if (r.data or {}).get('status') == 'open'],
        'resolved_reports': [report_view(r) for r in reports
                             if (r.data or {}).get('status') == 'resolved'],
        'suppressed_topics': [_moderation_view(t) for t in topics
                              if (t.data or {}).get('moderation') == 'suppressed'],
        'suppressed_replies': [_moderation_view(r) for r in replies
                               if (r.data or {}).get('moderation') == 'suppressed'],
        'active_blocks': [{**_moderation_view(b),
                           'user_name': names.get((b.data or {}).get('user_id'))}
                          for b in blocks
                          if (b.data or {}).get('status') == 'active'],
    }


# ------------------------------------------------- recycle bin (increment 18)
#
# Suppression hides content from the portal but keeps it in the working
# lists; deletion moves it here. Soft-delete first (restorable), then
# permanent delete (audited, removes the row and, for a topic, its
# replies). The bin is manager-only.

def _soft_delete(db, row: WorkspaceRecord, user, action: str):
    data = dict(row.data or {})
    if data.get('deleted_at'):
        raise HTTPException(409, 'This item is already in the recycle bin.')
    data['deleted_at'] = utcnow().isoformat()
    data['deleted_by'] = user.id
    row.data = data
    row.updated_at = utcnow()
    row.version += 1
    audit(db, row, user, action, {'target_id': row.id})


def _restore_from_bin(db, row: WorkspaceRecord, user, action: str):
    data = dict(row.data or {})
    if not data.get('deleted_at'):
        raise HTTPException(409, 'This item is not in the recycle bin.')
    data.pop('deleted_at', None)
    data.pop('deleted_by', None)
    row.data = data
    row.updated_at = utcnow()
    row.version += 1
    audit(db, row, user, action, {'target_id': row.id})


def _permanent_delete_topic(db, topic: WorkspaceRecord, user):
    replies = list(db.scalars(
        select(WorkspaceRecord)
        .where(WorkspaceRecord.kind == 'community_replies')
    ))
    for reply in replies:
        if (reply.data or {}).get('topic_id') == topic.id:
            db.delete(reply)
    audit(db, topic, user, 'community.topic_deleted_permanently', {'target_id': topic.id})
    db.delete(topic)


@router.get('/desk/community/recycle-bin')
def recycle_bin(request: Request, user=Depends(manager)):
    with request.app.state.sessions() as db:
        topics = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'community_topics')))
        replies = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'community_replies')))
        names = _user_names(db, user,
                            [(t.data or {}).get('deleted_by') for t in topics]
                            + [(r.data or {}).get('deleted_by') for r in replies])
    return {
        'topics': [{**_moderation_view(t),
                    'deleted_by_name': names.get((t.data or {}).get('deleted_by')),
                    'replies': sum(1 for r in replies
                                   if (r.data or {}).get('topic_id') == t.id)}
                   for t in topics if _is_deleted(t.data or {})],
        'replies': [{**_moderation_view(r),
                     'deleted_by_name': names.get((r.data or {}).get('deleted_by')),
                     'topic_title': next(((t.data or {}).get('title', '')
                                          for t in topics if t.id == (r.data or {}).get('topic_id')),
                                         '')}
                    for r in replies if _is_deleted(r.data or {})],
    }


@router.post('/desk/community/topics/{topic_id}/delete', dependencies=[Depends(mutation)])
def delete_topic_to_bin(topic_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, topic_id)
        if row is None or row.kind != 'community_topics':
            raise HTTPException(404, 'Community topic not found.')
        _soft_delete(db, row, user, 'community.topic_deleted')
    return _moderation_view(row)


@router.post('/desk/community/topics/{topic_id}/restore-from-bin', dependencies=[Depends(mutation)])
def restore_topic_from_bin(topic_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, topic_id)
        if row is None or row.kind != 'community_topics':
            raise HTTPException(404, 'Community topic not found.')
        _restore_from_bin(db, row, user, 'community.topic_restored_from_bin')
    return _moderation_view(row)


@router.post('/desk/community/topics/{topic_id}/delete-permanently', dependencies=[Depends(mutation)])
def delete_topic_permanently(topic_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, topic_id)
        if row is None or row.kind != 'community_topics':
            raise HTTPException(404, 'Community topic not found.')
        if not _is_deleted(row.data or {}):
            raise HTTPException(409, 'Move this topic to the recycle bin before deleting it permanently.')
        _permanent_delete_topic(db, row, user)
    return {'deleted': topic_id}


@router.post('/desk/community/replies/{reply_id}/delete', dependencies=[Depends(mutation)])
def delete_reply_to_bin(reply_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, reply_id)
        if row is None or row.kind != 'community_replies':
            raise HTTPException(404, 'Community reply not found.')
        _soft_delete(db, row, user, 'community.reply_deleted')
    return _moderation_view(row)


@router.post('/desk/community/replies/{reply_id}/restore-from-bin', dependencies=[Depends(mutation)])
def restore_reply_from_bin(reply_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, reply_id)
        if row is None or row.kind != 'community_replies':
            raise HTTPException(404, 'Community reply not found.')
        _restore_from_bin(db, row, user, 'community.reply_restored_from_bin')
    return _moderation_view(row)


@router.post('/desk/community/replies/{reply_id}/delete-permanently', dependencies=[Depends(mutation)])
def delete_reply_permanently(reply_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, reply_id)
        if row is None or row.kind != 'community_replies':
            raise HTTPException(404, 'Community reply not found.')
        if not _is_deleted(row.data or {}):
            raise HTTPException(409, 'Move this reply to the recycle bin before deleting it permanently.')
        audit(db, row, user, 'community.reply_deleted_permanently', {'target_id': row.id})
        db.delete(row)
    return {'deleted': reply_id}


@router.post('/desk/community/recycle-bin/empty', dependencies=[Depends(mutation)])
def empty_recycle_bin(request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        topics = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'community_topics')))
        replies = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'community_replies')))
        deleted_topics = [t for t in topics if _is_deleted(t.data or {})]
        deleted_replies = [r for r in replies if _is_deleted(r.data or {})]
        for topic in deleted_topics:
            _permanent_delete_topic(db, topic, user)
        for reply in deleted_replies:
            if (reply.data or {}).get('topic_id') not in {t.id for t in deleted_topics}:
                audit(db, reply, user, 'community.reply_deleted_permanently', {'target_id': reply.id})
                db.delete(reply)
    return {'deleted_topics': len(deleted_topics), 'deleted_replies': len(deleted_replies)}


# ------------------------------------------------- topic detail (registered last)
#
# FastAPI matches routes in registration order, so the generic
# ``/{topic_id}`` detail routes must come AFTER the fixed sub-paths
# above (``/forums``, ``/dashboard``, ``/moderation``,
# ``/recycle-bin``) — otherwise ``GET /desk/community/moderation``
# would be captured as a topic id.

@router.get('/portal/community/{topic_id}')
def portal_topic_detail(topic_id: str, request: Request, user=Depends(customer_identity)):
    with request.app.state.sessions() as db:
        topic = _get_topic_or_404(db, topic_id)
        if topic.author_id in _blocked_user_ids(db):
            raise HTTPException(404, 'Community topic not found.')
        return _detail_view(db, topic, portal=True, viewer_id=user.id)


@router.get('/desk/community/{topic_id}')
def desk_topic_detail(topic_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        topic = _get_topic_or_404(db, topic_id)
        return _detail_view(db, topic, portal=False, viewer_id=user.id, include_escalation=True)
