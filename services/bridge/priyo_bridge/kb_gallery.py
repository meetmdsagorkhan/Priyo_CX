"""KB Gallery (Increment 29 — audit supplement).

Zoho's KB Gallery, verified in the 2026-12-05 supplement (ZOHO-AUDIT.md):
Recent / Favorites / Folders; All / Images / PDF / Audio / Videos tabs;
New menu (Folder / Upload Files / Upload Folder); List / Grid view;
Choose Files upload; search. Only a test folder was created in Zoho —
no file was uploaded — so the upload contract below is Priyo's own.

Storage is test-fake by design: media bytes are held as base64 inside
the bridge record (``content_b64``), capped at 10 MB per file, so the
gallery works end to end in verification without a file store, a CDN,
or any live account. A production file store is a follow-up: the
record shape (folder, name, media type, mime, size, content) is the
stable contract a store would back. Nothing here claims a file is
served from a public URL — downloads return the stored bytes through
the bridge, agent-authenticated.

Record kinds (``WorkspaceRecord``, no schema change):
* ``kb_gallery_folders`` — {name, parent_id, favorite}
* ``kb_gallery_items`` — {folder_id, name, media_type, mime,
  size_bytes, content_b64, favorite, uploaded_by}
"""
import base64
import binascii
import secrets

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select

from .attachments import scan, scanner_configured, scanner_status
from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, manager, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk/knowledge/gallery')

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_FOLDERS = 200
MAX_ITEMS = 2000

MIME_TO_TYPE = {
    'image/png': 'image', 'image/jpeg': 'image', 'image/gif': 'image',
    'image/webp': 'image', 'application/pdf': 'pdf',
    'audio/mpeg': 'audio', 'audio/wav': 'audio', 'audio/ogg': 'audio',
    'audio/x-wav': 'audio', 'video/mp4': 'video', 'video/webm': 'video',
}
TABS = ('all', 'images', 'pdf', 'audio', 'videos')
TAB_TO_TYPE = {'images': 'image', 'pdf': 'pdf', 'audio': 'audio', 'videos': 'video'}


def _audit(db, row, user, action, detail=None):
    db.add(WorkspaceAudit(id=secrets.token_hex(16), record_id=row.id, actor_id=user.id,
                          action=action, detail=detail or {}))


def _readable_groups(user):
    return {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}


def _get(db, record_id, kind):
    row = db.get(WorkspaceRecord, record_id)
    if row is None or row.kind != kind:
        raise HTTPException(404, 'Record not found.')
    return row


def folder_view(row):
    data = dict(row.data or {})
    return {'id': row.id, 'group_id': row.group_id, 'name': data.get('name'),
            'parent_id': data.get('parent_id'), 'favorite': bool(data.get('favorite')),
            'updated_at': timestamp(row.updated_at)}


def item_view(row, include_content=False):
    data = dict(row.data or {})
    view = {'id': row.id, 'group_id': row.group_id, 'folder_id': data.get('folder_id'),
            'name': data.get('name'), 'media_type': data.get('media_type'),
            'mime': data.get('mime'), 'size_bytes': data.get('size_bytes', 0),
            'favorite': bool(data.get('favorite')), 'uploaded_by': data.get('uploaded_by'),
            'updated_at': timestamp(row.updated_at)}
    if include_content:
        view['content_b64'] = data.get('content_b64', '')
    return view


# --------------------------------------------------------------------------
# Folders
# --------------------------------------------------------------------------

class FolderPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=1, max_length=120)
    parent_id: str | None = Field(default=None, max_length=64)


@router.get('/folders')
def list_folders(request: Request, user=Depends(identity)):
    readable = _readable_groups(user)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'kb_gallery_folders',
            WorkspaceRecord.group_id.in_(readable) if readable else False)
            .order_by(WorkspaceRecord.created_at))) if readable else []
    return {'items': [folder_view(r) for r in rows]}


@router.post('/folders', status_code=201, dependencies=[Depends(mutation)])
def create_folder(payload: FolderPayload, request: Request, user=Depends(identity)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        if payload.parent_id:
            parent = db.get(WorkspaceRecord, payload.parent_id)
            if parent is None or parent.kind != 'kb_gallery_folders':
                raise HTTPException(422, 'The parent folder does not exist.')
        count = len(list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'kb_gallery_folders'))))
        if count >= MAX_FOLDERS:
            raise HTTPException(409, 'The gallery already holds the maximum number of folders.')
        row = WorkspaceRecord(id=secrets.token_hex(16), kind='kb_gallery_folders',
                              group_id=payload.group_id, ticket_id=None, author_id=user.id,
                              data={**payload.model_dump(), 'favorite': False})
        db.add(row)
        db.flush()
        _audit(db, row, user, 'kb_gallery.folder_created', {'name': payload.name})
    return folder_view(row)


@router.post('/folders/{folder_id}/favorite', dependencies=[Depends(mutation)])
def favorite_folder(folder_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = _get(db, folder_id, 'kb_gallery_folders')
        user.group(row.group_id, write=True)
        data = dict(row.data)
        data['favorite'] = not data.get('favorite', False)
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
    return folder_view(row)


@router.post('/folders/{folder_id}/delete', dependencies=[Depends(mutation)])
def delete_folder(folder_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = _get(db, folder_id, 'kb_gallery_folders')
        user.group(row.group_id, write=True)
        children = [r for r in db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'kb_gallery_items'))
            if (r.data or {}).get('folder_id') == folder_id]
        if children:
            raise HTTPException(409, 'Empty the folder before deleting it.')
        subfolders = [r for r in db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'kb_gallery_folders'))
            if (r.data or {}).get('parent_id') == folder_id]
        if subfolders:
            raise HTTPException(409, 'Delete the subfolders before deleting this folder.')
        for audit_row in db.scalars(select(WorkspaceAudit).where(
                WorkspaceAudit.record_id == row.id)):
            db.delete(audit_row)
        db.delete(row)
    return {'id': folder_id, 'status': 'deleted'}


# --------------------------------------------------------------------------
# Items (media)
# --------------------------------------------------------------------------

class UploadPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    folder_id: str | None = Field(default=None, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    mime: str = Field(min_length=1, max_length=100)
    content_b64: str = Field(min_length=1, max_length=MAX_FILE_BYTES * 2)


def _decode_upload(payload):
    media_type = MIME_TO_TYPE.get(payload.mime)
    if media_type is None:
        raise HTTPException(422, 'This file type is not accepted in the gallery. '
                                 'Use an image, PDF, audio or video file.')
    try:
        raw = base64.b64decode(payload.content_b64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(422, 'The uploaded file could not be read.')
    if not raw or len(raw) > MAX_FILE_BYTES:
        raise HTTPException(422, 'The uploaded file must be between 1 byte and 10 MB.')
    return media_type, raw


@router.get('/items')
def list_items(request: Request, folder_id: str | None = Query(default=None),
               tab: str = Query(default='all'), q: str = Query(default='', max_length=200),
               favorites: bool = Query(default=False),
               user=Depends(identity)):
    if tab not in TABS:
        raise HTTPException(422, 'Use a valid gallery tab.')
    readable = _readable_groups(user)
    needle = q.strip().casefold()
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'kb_gallery_items',
            WorkspaceRecord.group_id.in_(readable) if readable else False)
            .order_by(WorkspaceRecord.created_at.desc()))) if readable else []
    items = []
    for row in rows:
        data = row.data or {}
        if folder_id and data.get('folder_id') != folder_id:
            continue
        if tab != 'all' and data.get('media_type') != TAB_TO_TYPE[tab]:
            continue
        if favorites and not data.get('favorite'):
            continue
        if needle and needle not in str(data.get('name', '')).casefold():
            continue
        items.append(item_view(row))
    return {'items': items, 'count': len(items), 'attachment_uploads': scanner_configured(request), 'attachment_scanner': scanner_status(request)}


@router.get('/recent')
def recent_items(request: Request, user=Depends(identity)):
    readable = _readable_groups(user)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'kb_gallery_items',
            WorkspaceRecord.group_id.in_(readable) if readable else False)
            .order_by(WorkspaceRecord.created_at.desc()))) if readable else []
    return {'items': [item_view(r) for r in rows[:20]]}


@router.post('/items', status_code=201, dependencies=[Depends(mutation)])
def upload_item(payload: UploadPayload, request: Request, user=Depends(identity)):
    user.group(payload.group_id, write=True)
    media_type, raw = _decode_upload(payload)
    # Same scan gate as every other upload: no scanner, no file stored.
    scan(request, raw)
    with request.app.state.sessions.begin() as db:
        if payload.folder_id:
            folder = db.get(WorkspaceRecord, payload.folder_id)
            if folder is None or folder.kind != 'kb_gallery_folders':
                raise HTTPException(422, 'The folder does not exist.')
        count = len(list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'kb_gallery_items'))))
        if count >= MAX_ITEMS:
            raise HTTPException(409, 'The gallery already holds the maximum number of files.')
        row = WorkspaceRecord(id=secrets.token_hex(16), kind='kb_gallery_items',
                              group_id=payload.group_id, ticket_id=None, author_id=user.id,
                              data={'folder_id': payload.folder_id, 'name': payload.name,
                                    'media_type': media_type, 'mime': payload.mime,
                                    'size_bytes': len(raw),
                                    'content_b64': base64.b64encode(raw).decode('ascii'),
                                    'favorite': False, 'uploaded_by': user.id})
        db.add(row)
        db.flush()
        _audit(db, row, user, 'kb_gallery.item_uploaded',
               {'name': payload.name, 'media_type': media_type, 'size_bytes': len(raw)})
    return item_view(row)


@router.get('/items/{item_id}')
def get_item(item_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = _get(db, item_id, 'kb_gallery_items')
    if row.group_id not in _readable_groups(user):
        raise HTTPException(404, 'Record not found.')
    # Scan before release: stored bytes are only returned after a
    # clean scan, exactly like ticket/article downloads.
    scan(request, base64.b64decode((row.data or {}).get('content_b64') or ''))
    return item_view(row, include_content=True)


@router.post('/items/{item_id}/favorite', dependencies=[Depends(mutation)])
def favorite_item(item_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = _get(db, item_id, 'kb_gallery_items')
        user.group(row.group_id, write=True)
        data = dict(row.data)
        data['favorite'] = not data.get('favorite', False)
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
    return item_view(row)


class MovePayload(StrictModel):
    folder_id: str | None = Field(default=None, max_length=64)


@router.post('/items/{item_id}/move', dependencies=[Depends(mutation)])
def move_item(item_id: str, payload: MovePayload, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        row = _get(db, item_id, 'kb_gallery_items')
        user.group(row.group_id, write=True)
        if payload.folder_id:
            folder = db.get(WorkspaceRecord, payload.folder_id)
            if folder is None or folder.kind != 'kb_gallery_folders':
                raise HTTPException(422, 'The folder does not exist.')
        data = dict(row.data)
        data['folder_id'] = payload.folder_id
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
    return item_view(row)


@router.post('/items/{item_id}/delete', dependencies=[Depends(mutation)])
def delete_item(item_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = _get(db, item_id, 'kb_gallery_items')
        user.group(row.group_id, write=True)
        for audit_row in db.scalars(select(WorkspaceAudit).where(
                WorkspaceAudit.record_id == row.id)):
            db.delete(audit_row)
        db.delete(row)
    return {'id': item_id, 'status': 'deleted'}
