"""Setup › Email for the local core: mailboxes, a connection check, and the send log with operator decisions.

Administrators only, and only when BRIDGE_CORE_BACKEND=local (404 otherwise).
The mailbox password goes in once and is stored encrypted; no route returns it.
"""
import imaplib
import smtplib
import socket
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..db import utcnow
from ..native import mutation
from . import mail as core_mail
from .auth import _local, _signed_in
from .directory import has_permission, permissions_of
from .models import CoreGroup, CoreMailAccount, CoreOutbox

router = APIRouter(prefix='/cx/core/mail')

HOST = r'^[A-Za-z0-9.-]{0,253}$'
EMAIL = r'^[^@\s<>"]{1,64}@[A-Za-z0-9.-]{1,253}$'


class Mailbox(BaseModel):
    model_config = {'extra': 'forbid'}
    email: str = Field(pattern=EMAIL, max_length=254)
    display_name: str = Field(default='', max_length=120)
    group_id: int = Field(gt=0, strict=True)
    username: str = Field(min_length=1, max_length=254)
    password: str | None = Field(default=None, max_length=500)  # None or '' keeps the stored one
    imap_host: str = Field(default='', pattern=HOST)
    imap_port: int = Field(default=993, ge=1, le=65535)
    imap_folder: str = Field(default='INBOX', min_length=1, max_length=200)
    smtp_host: str = Field(default='', pattern=HOST)
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_security: Literal['starttls', 'ssl'] = 'starttls'
    # Only when SMTP signs in differently from the mailbox (relay services such as SES, SendGrid, Brevo).
    smtp_username: str = Field(default='', max_length=254)
    smtp_password: str | None = Field(default=None, max_length=500)  # None or '' keeps the stored one
    clear_smtp_password: bool = False
    mode: Literal['live', 'import_only'] = 'live'
    active: bool = False


class Decision(BaseModel):
    model_config = {'extra': 'forbid'}
    decision: Literal['confirmed_sent', 'resend', 'abandon']


def _admin(request: Request):
    config = _local(request)
    with request.app.state.sessions() as db:
        user, _ = _signed_in(request, db)
        if not has_permission(permissions_of(db, user.id), 'admin'):
            raise HTTPException(403, 'Only administrators manage mailboxes.')
    return config


def _key(config):
    return config.core_secret_key.get_secret_value() if config.core_secret_key else ''


def _connectors(request):
    return getattr(request.app.state, 'core_mail_connectors', (core_mail._smtp_connect, core_mail._imap_connect))


@router.get('/accounts')
def accounts(request: Request):
    _admin(request)
    with request.app.state.sessions() as db:
        return {'items': [core_mail.account_json(a) for a in db.scalars(select(CoreMailAccount).order_by(CoreMailAccount.id))],
                'secret_key_configured': bool(_key(request.app.state.config))}


def _save(request, account, body):
    config = _admin(request)
    if body.password and not _key(config):
        raise HTTPException(503, 'Set BRIDGE_CORE_SECRET_KEY on the server before storing a mailbox password.')
    with request.app.state.sessions() as db:
        if db.get(CoreGroup, body.group_id) is None:
            raise HTTPException(422, 'Unknown department.')
        clash = db.scalar(select(CoreMailAccount.id).where(CoreMailAccount.email == body.email.lower()))
        if clash is not None and (account is None or clash != account):
            raise HTTPException(409, 'This address is already set up.')
        row = db.get(CoreMailAccount, account) if account else CoreMailAccount()
        if row is None:
            raise HTTPException(404, 'Not found')
        folder = (row.imap_host, row.username, row.imap_folder)
        for field, value in body.model_dump(exclude={'password', 'smtp_password', 'clear_smtp_password'}).items():
            setattr(row, field, value.lower() if field == 'email' else value)
        if account and folder != (row.imap_host, row.username, row.imap_folder):
            row.uid_validity, row.last_uid, row.last_fetch_at = None, 0, None  # another folder: start afresh there
        if (body.password or body.smtp_password) and not _key(config):
            raise HTTPException(503, 'Set BRIDGE_CORE_SECRET_KEY on the server before storing a mailbox password.')
        if body.password:
            core_mail.set_password(row, _key(config), body.password)
        if body.smtp_password:
            core_mail.set_smtp_password(row, _key(config), body.smtp_password)
        elif body.clear_smtp_password:
            row.smtp_secret = None
        if row.active and not row.imap_host and not row.smtp_host:
            raise HTTPException(422, 'Enter an incoming (IMAP) or outgoing (SMTP) server before turning the mailbox on.')
        if row.active and row.imap_host and not row.secret:
            raise HTTPException(422, 'Enter the mailbox password before turning it on.')
        if row.active and row.smtp_host and not (row.smtp_secret or row.secret):
            raise HTTPException(422, 'Enter the SMTP password (or the mailbox password) before turning it on.')
        row.updated_at = utcnow()
        db.add(row)
        # The department's sender address is what lets agents reply by email from the desk.
        # An import-only (or switched-off) mailbox must never make a department look able to send.
        group = db.get(CoreGroup, row.group_id)
        sends = row.active and row.mode == 'live' and bool(row.smtp_host)
        if sends and not group.email_address:
            group.email_address = row.email
        elif not sends and (group.email_address or '').lower() == row.email:
            group.email_address = ''
        db.commit()
        return core_mail.account_json(row)


@router.post('/accounts', dependencies=[Depends(mutation)])
def create(body: Mailbox, request: Request):
    return _save(request, None, body)


@router.put('/accounts/{account_id}', dependencies=[Depends(mutation)])
def update(account_id: int, body: Mailbox, request: Request):
    return _save(request, account_id, body)


@router.post('/accounts/{account_id}/check', dependencies=[Depends(mutation)])
def check(account_id: int, request: Request):
    """Sign in to IMAP and SMTP once, send nothing. Answers short results, never server text or secrets."""
    config = _admin(request)
    smtp_connect, imap_connect = _connectors(request)
    with request.app.state.sessions() as db:
        account = db.get(CoreMailAccount, account_id)
        if account is None:
            raise HTTPException(404, 'Not found')
        result = {'imap': 'not_used', 'smtp': 'not_used'}
        account.timeout_seconds = 15
        if account.imap_host:
            result['imap'] = _check_imap(account, imap_connect, _key(config))
        if account.smtp_host:
            try:
                smtp_connect(account, core_mail._smtp_password(account, _key(config))).quit()
                result['smtp'] = 'ok'
            except core_mail.MailConfigError as error:
                result['smtp'] = str(error)
            except smtplib.SMTPAuthenticationError:
                result['smtp'] = 'sign_in_refused'
            except (OSError, smtplib.SMTPException):
                result['smtp'] = 'cannot_connect'
        return result


def _check_imap(account, imap_connect, key):
    try:
        password = core_mail._password(account, key)
    except core_mail.MailConfigError as error:
        return str(error)
    try:
        imap = imap_connect(account, password)
        status, _ = imap.select(core_mail._quote(account.imap_folder), readonly=True)
        imap.logout()
        return 'ok' if status == 'OK' else 'folder_missing'
    except imaplib.IMAP4.error:
        return 'sign_in_refused'
    except (OSError, socket.timeout):
        return 'cannot_connect'


@router.get('/outbox')
def outbox(request: Request, state: str | None = None):
    _admin(request)
    with request.app.state.sessions() as db:
        statement = select(CoreOutbox).order_by(CoreOutbox.id.desc()).limit(200)
        if state:
            statement = statement.where(CoreOutbox.state == state)
        return {'items': [{'id': r.id, 'channel': r.channel, 'purpose': r.purpose, 'recipient': r.recipient, 'state': r.state, 'attempts': r.attempts,
                           'last_error': r.last_error, 'created_at': r.created_at, 'sent_at': r.sent_at, 'message_id': r.message_id}
                          for r in db.scalars(statement)]}


@router.post('/outbox/{row_id}/decision', dependencies=[Depends(mutation)])
def decide(row_id: int, body: Decision, request: Request):
    """An operator settles an uncertain or failed send after checking the mailbox's Sent folder."""
    _admin(request)
    with request.app.state.sessions() as db:
        row = db.get(CoreOutbox, row_id)
        if row is None:
            raise HTTPException(404, 'Not found')
        try:
            state = core_mail.operator_decision(db, row, body.decision)
        except ValueError as error:
            raise HTTPException(409, str(error)) from None
        db.commit()
        return {'id': row.id, 'state': state}
