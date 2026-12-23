"""Website chat extras over HTTP (round 2.5, local core): files, transcript by email, website chat settings.

* ``POST /cx/chat/visitor/files`` — the visitor sends a file into their open chat. The chat id kept in the widget
  is the only key, as for the socket. ``POST /cx/chat/sessions/{id}/files`` — the chat's agent does the same.
  Both need Setup › Channels › Website chat › files on, a PNG, JPEG, PDF or text file whose content matches,
  within the size limit, at most 20 files a chat, and a clean result from the attachment scanner (no scanner, no
  file). The file is kept in the core's file store; the message shows its name and a link.
* ``GET /cx/chat/visitor/files/{chat}/{file}`` (the visitor, by chat id) and ``GET /cx/chat/sessions/{chat}/files/
  {file}`` (agents with chat.agent) download it.
* ``POST /cx/chat/visitor/transcript`` — the visitor asks for the transcript by email (``chat_followup``).
* ``GET|PUT /cx/core/website-chat`` and ``POST /cx/core/website-chat/identity-secret`` — administrators.
"""
import base64
import logging
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import Field

from .attachments import download_headers, safe_filename, scan, upload_mime
from .domain import StrictModel
from .native import identity, mutation

log = logging.getLogger(__name__)
router = APIRouter(prefix='/cx/chat')
admin_router = APIRouter(prefix='/cx/core')
MAX_FILES_PER_CHAT = 20
MAX_B64 = 4 * ((5 * 1024 * 1024 + 2) // 3)


class ChatFile(StrictModel):
    session_id: str = Field(min_length=8, max_length=64)
    filename: str = Field(min_length=1, max_length=180)
    data: str = Field(min_length=4, max_length=MAX_B64)


class AgentChatFile(StrictModel):
    filename: str = Field(min_length=1, max_length=180)
    data: str = Field(min_length=4, max_length=MAX_B64)


class TranscriptAsk(StrictModel):
    session_id: str = Field(min_length=8, max_length=64)
    email: str | None = Field(default=None, max_length=200)


def _local(request):
    if request.app.state.config.core_backend != 'local':
        raise HTTPException(404, 'Not found')


def _content(request, db, filename, data):
    from .chat_socket import chat_settings
    settings = chat_settings(db)
    if not settings['enabled'] or not settings['files']:
        raise HTTPException(409, 'Files cannot be shared in this chat.')
    if not safe_filename(filename):
        raise HTTPException(422, 'Choose a file with a valid name.')
    try:
        content = base64.b64decode(data, validate=True)
    except (ValueError, UnicodeError):
        raise HTTPException(422, 'The file could not be read.') from None
    if not content or len(content) > settings['file_max_mb'] * 1024 * 1024:
        raise HTTPException(413, f"Files can be at most {settings['file_max_mb']} MB.")
    mime = upload_mime(filename, content)  # 422 unless PNG, JPEG, PDF or text with matching content
    return content, mime


def _add_file(request, session_id, sender, filename, data, agent=None):
    """Store the file and add it to the chat as a message. Returns the stored session."""
    from .chat_socket import _hub, _lock, _store
    from .core.channels import _store_file
    from .live_chat import ChatSessionError, post_message
    with request.app.state.sessions() as db:
        content, mime = _content(request, db, filename, data)
        db.rollback()
    scan(request, content)  # 422 when blocked, 424 when scanning is unavailable: nothing is stored
    with request.app.state.sessions() as db:
        row = _lock(db, session_id)
        if row is None:
            db.rollback()
            raise HTTPException(404, 'This chat was not found.')
        session = dict(row.data or {})
        if agent is not None and session.get('agent_id') != agent.id:
            db.rollback()
            raise HTTPException(403, 'Only the agent who accepted this chat can send files in it.')
        if sum(1 for m in session.get('messages') or [] if m.get('file')) >= MAX_FILES_PER_CHAT:
            db.rollback()
            raise HTTPException(409, f'A chat can have at most {MAX_FILES_PER_CHAT} files.')
        try:
            session = post_message(session, sender, f'📎 {filename}')
        except (ChatSessionError, ValueError) as error:
            db.rollback()
            raise HTTPException(409, str(error)) from None
        digest = _store_file(db, content)
        message = session['messages'][-1]
        message['file'] = {'id': secrets.token_hex(8), 'sha256': digest, 'name': filename, 'type': mime, 'size': len(content)}
        if agent is not None:
            message['agent_id'] = agent.id
        _store(db, row, session, agent.id if agent is not None else row.author_id)
        db.commit()
    _hub(request.app).notify()
    return session


def _serve(request, session_id, file_id):
    from .core.models import CoreFile
    from .db import WorkspaceRecord
    from .live_chat import CHAT_SESSION_KIND
    if not isinstance(file_id, str) or len(file_id) > 32:
        raise HTTPException(404, 'File not found.')
    with request.app.state.sessions() as db:
        row = db.get(WorkspaceRecord, session_id)
        if row is None or row.kind != CHAT_SESSION_KIND:
            raise HTTPException(404, 'File not found.')
        file = next((m['file'] for m in (row.data or {}).get('messages') or []
                     if isinstance(m.get('file'), dict) and m['file'].get('id') == file_id), None)
        stored = db.get(CoreFile, file['sha256']) if file else None
        if stored is None:
            raise HTTPException(404, 'File not found.')
        content = stored.content
    headers = {**download_headers(file['name']), 'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'private, no-store',
               'Content-Security-Policy': "default-src 'none'; sandbox"}
    if file['type'] in ('image/png', 'image/jpeg'):
        headers['Content-Disposition'] = headers['Content-Disposition'].replace('attachment;', 'inline;', 1)
    return Response(content, media_type=file['type'], headers=headers)


def _wire(session, side):
    from .chat_socket import wire_message
    return {'session_id': session['id'], 'message': wire_message(session['messages'][-1], session, side)}


@router.post('/visitor/files', status_code=201, dependencies=[Depends(mutation)])
def visitor_file(body: ChatFile, request: Request):
    _local(request)
    return _wire(_add_file(request, body.session_id, 'visitor', body.filename, body.data), 'visitor')


@router.get('/visitor/files/{session_id}/{file_id}')
def visitor_download(session_id: str, file_id: str, request: Request):
    _local(request)
    return _serve(request, session_id, file_id)


@router.post('/sessions/{session_id}/files', status_code=201, dependencies=[Depends(mutation)])
def agent_file(session_id: str, body: AgentChatFile, request: Request, user=Depends(identity)):
    _local(request)
    if 'chat.agent' not in user.permissions:
        raise HTTPException(403, 'Sending files in a chat needs chat.agent permission.')
    return _wire(_add_file(request, session_id, 'agent', body.filename, body.data, agent=user), 'agent')


@router.get('/sessions/{session_id}/files/{file_id}')
def agent_download(session_id: str, file_id: str, request: Request, user=Depends(identity)):
    _local(request)
    if 'chat.agent' not in user.permissions:
        raise HTTPException(403, 'Chat files need chat.agent permission.')
    return _serve(request, session_id, file_id)


@router.post('/visitor/transcript', dependencies=[Depends(mutation)])
def visitor_transcript(body: TranscriptAsk, request: Request):
    from .chat_followup import request_transcript
    _local(request)
    with request.app.state.sessions() as db:
        try:
            outcome = request_transcript(db, body.session_id, (body.email or '').strip() or None)
        except LookupError as error:
            raise HTTPException(404, str(error)) from None
        except ValueError as error:
            raise HTTPException(409, str(error)) from None
    return {'state': outcome}


# ------------------------------------------------------------------ administrators

class WebsiteChatIn(StrictModel):
    settings: dict


def _groups(db):
    from sqlalchemy import select
    from .core.models import CoreGroup
    return [{'id': g.id, 'name': g.name} for g in db.scalars(select(CoreGroup).where(CoreGroup.active.is_(True)).order_by(CoreGroup.name))]


@admin_router.get('/website-chat')
def website_chat_settings(request: Request):
    from zoneinfo import available_timezones
    from .core import website_chat
    from .core.mail import sender_account
    from .core.mail_admin import _admin
    _admin(request)
    with request.app.state.sessions() as db:
        settings = website_chat.get(db)
        group = settings['ticket_group_id']
        mailbox = sender_account(db, group) if group is not None else None
        return {'settings': settings, 'groups': _groups(db), 'timezones': sorted(available_timezones()),
                'mailbox': mailbox.email if mailbox is not None and mailbox.mode == 'live' else None}


@admin_router.put('/website-chat', dependencies=[Depends(mutation)])
def save_website_chat(body: WebsiteChatIn, request: Request):
    from .core import inboxes, website_chat
    from .core.mail_admin import _admin
    _admin(request)
    with request.app.state.sessions() as db:
        try:
            value = website_chat.clean(db, body.settings, website_chat.get(db))
        except inboxes.InboxError as error:
            raise HTTPException(error.status, str(error)) from None
        website_chat.put(db, value)
        db.commit()
        log.info('website_chat_settings_saved')
        return {'settings': website_chat.get(db)}


@admin_router.post('/website-chat/identity-secret', dependencies=[Depends(mutation)])
def new_identity_secret(request: Request):
    from .core import inboxes, website_chat
    from .core.mail_admin import _admin, _key
    config = _admin(request)
    with request.app.state.sessions() as db:
        try:
            secret = website_chat.make_secret(db, _key(config))
        except inboxes.InboxError as error:
            raise HTTPException(error.status, str(error)) from None
        db.commit()
    log.info('website_chat_identity_secret_made')
    return {'secret': secret, 'shown_once': True}
