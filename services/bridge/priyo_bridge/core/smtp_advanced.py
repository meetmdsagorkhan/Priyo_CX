"""Custom SMTP (Advanced) email connection (Wave 2, E2) — option 5, last
and labelled Advanced; never the primary path (Sagor's rule: updated
ways first, manual settings only as Advanced legacy).

* Host/port/TLS/auth; password masked, vault-only (adapter), rotate/revoke.
* Test connection BEFORE save: creating a connection runs a real SMTP
  handshake (EHLO, STARTTLS/SSL, AUTH) first and saves nothing on
  failure. ``/check`` tests unsaved settings and saves nothing.
* Field-level plain-language errors (host/port/security/username/password).
* Health, last error and retry with backoff on the connection card.
* Not live until a test send passes. A password is never sent in the
  clear: security "none" is refused with auth except on localhost
  (local test servers only).
"""
import smtplib
import socket
import ssl
from datetime import timedelta
from email.message import EmailMessage
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..db import utcnow
from ..native import mutation
from .email_platform_adapter import get_adapter, public_connection
from .mail_admin import _admin, _key
from .models import CoreGroup
from .sendgrid import _actor

router = APIRouter(prefix='/cx/core/email/smtp-advanced')

EMAIL = r'^[^@\s<>"]{1,64}@[A-Za-z0-9.-]{1,253}$'
HOST = r'^[A-Za-z0-9.-]{1,253}$'
LOCAL_HOSTS = {'localhost', '127.0.0.1', '::1'}


class SmtpIn(BaseModel):
    model_config = {'extra': 'forbid'}
    sender_email: str = Field(pattern=EMAIL, max_length=254)
    sender_name: str = Field(default='', max_length=120)
    group_id: int = Field(gt=0, strict=True)
    host: str = Field(pattern=HOST, max_length=253)
    port: int = Field(default=587, ge=1, le=65535)
    security: Literal['starttls', 'ssl', 'none'] = 'starttls'
    username: str = Field(default='', max_length=254)
    password: str | None = Field(default=None, max_length=500)


class TestSendIn(BaseModel):
    model_config = {'extra': 'forbid'}
    to: str = Field(pattern=EMAIL, max_length=254)


class RotateIn(BaseModel):
    model_config = {'extra': 'forbid'}
    password: str = Field(min_length=1, max_length=500)


def validate_settings(body):
    """Field-level plain-language problems, {} when the form is usable."""
    errors = {}
    if body.security == 'none' and body.username and body.host.lower() not in LOCAL_HOSTS:
        errors['security'] = ('Choose STARTTLS or SSL/TLS: with “No encryption” the password would '
                              'travel in plain text. “No encryption” is only for a local test server.')
    if body.username and not body.password:
        errors['password'] = 'Enter the SMTP password for this username. It is stored securely and never shown again.'
    if body.password and not body.username:
        errors['username'] = 'Enter the username this password belongs to, or clear the password.'
    if body.security == 'ssl' and body.port == 587:
        errors['port'] = 'Port 587 usually uses STARTTLS. For SSL/TLS the port is usually 465.'
    if body.security == 'starttls' and body.port == 465:
        errors['port'] = 'Port 465 usually uses SSL/TLS. For STARTTLS the port is usually 587.'
    return errors


def connect_smtp(host, port, security, username, password, timeout=15):
    """Real SMTP handshake. Returns the connected client (caller quits)."""
    context = ssl.create_default_context()
    if security == 'ssl':
        smtp = smtplib.SMTP_SSL(host, port, timeout=timeout, context=context)
    else:
        smtp = smtplib.SMTP(host, port, timeout=timeout)
        smtp.ehlo()
        if security == 'starttls':
            smtp.starttls(context=context)
            smtp.ehlo()
    if username:
        smtp.login(username, password or '')
    return smtp


def test_connection(body, connect=connect_smtp):
    """Handshake only; sends nothing, saves nothing. Returns
    {'ok': bool, 'field_errors': {...}, 'message': plain language}."""
    errors = validate_settings(body)
    if errors:
        return {'ok': False, 'field_errors': errors,
                'message': 'Fix the highlighted fields, then test again.'}
    try:
        smtp = connect(body.host, body.port, body.security, body.username, body.password)
        smtp.quit()
        return {'ok': True, 'field_errors': {},
                'message': f'Connected to {body.host}:{body.port} and signed in. Nothing was sent.'}
    except smtplib.SMTPAuthenticationError:
        return {'ok': False,
                'field_errors': {'username': 'The server refused this sign-in. Check the username.',
                                 'password': 'The server refused this sign-in. Check the password (some providers need an app password).'},
                'message': 'The server refused the sign-in. Check the username and password.'}
    except ssl.SSLError:
        return {'ok': False,
                'field_errors': {'security': 'The encrypted connection failed. Check STARTTLS vs SSL/TLS matches this port (587 = STARTTLS, 465 = SSL/TLS).'},
                'message': 'The encrypted connection failed. Check the security setting and port.'}
    except (socket.timeout, TimeoutError):
        return {'ok': False,
                'field_errors': {'host': 'The server did not answer in time. Check the host name and that outbound mail ports are not blocked.'},
                'message': 'The server did not answer in time. Check the host and port.'}
    except (OSError, smtplib.SMTPException):
        return {'ok': False,
                'field_errors': {'host': f'Could not connect to {body.host}:{body.port}. Check the host name.',
                                 'port': 'Check the port (587 for STARTTLS, 465 for SSL/TLS).'},
                'message': f'Could not connect to {body.host}:{body.port}. Check the host and port.'}


def _settings(body):
    return {'sender_email': body.sender_email.lower(), 'sender_name': body.sender_name,
            'host': body.host, 'port': body.port, 'security': body.security,
            'username': body.username, 'advanced': True}


def _get(request, db, connection_id):
    record = get_adapter(request).get(db, connection_id)
    if record is None or record.get('kind') != 'smtp':
        raise HTTPException(404, 'Custom SMTP connection not found.')
    return record


def _connect_factory(request):
    return getattr(request.app.state, 'smtp_advanced_connect', None) or connect_smtp


def send_email(adapter, db, record, master_key, *, to, subject, body, connect, purpose='reply'):
    """One send over the stored SMTP settings; delivery-logged. Accepted
    by the server is not claimed as delivered."""
    if record.get('disconnected'):
        # Disconnect stops sending (gap-fix F1): refuse plainly, never
        # contact the server, ignore the vaulted password until reconnect.
        entry = adapter.log_delivery(db, record, {
            'to': to, 'subject': subject, 'purpose': purpose, 'state': 'disconnected',
            'provider_message_id': None,
            'detail': 'Not sent: this SMTP connection is disconnected. Reconnect it and send a test email to go live again.'})
        adapter.save(db, record)
        return entry
    settings = record['settings']
    password = adapter.vault_get(db, record, master_key) if settings.get('username') else ''
    mail = EmailMessage()
    mail['From'] = f"{settings.get('sender_name') or ''} <{settings['sender_email']}>".strip()
    mail['To'] = to
    mail['Subject'] = subject
    mail.set_content(body)
    try:
        smtp = connect(settings['host'], settings['port'], settings['security'],
                       settings.get('username', ''), password)
        try:
            refused = smtp.send_message(mail)
        finally:
            smtp.quit()
    except smtplib.SMTPAuthenticationError:
        detail = 'The mail server refused the sign-in. Rotate the password on the connection card.'
        return _failed(adapter, db, record, to, subject, purpose, detail)
    except (OSError, smtplib.SMTPException):
        detail = (f"Could not send through {settings['host']}:{settings['port']}. "
                  'Check the host, port and security setting, then use Retry on the connection card.')
        return _failed(adapter, db, record, to, subject, purpose, detail)
    if refused:
        return _failed(adapter, db, record, to, subject, purpose,
                       'The mail server refused the recipient address.')
    entry = adapter.log_delivery(db, record, {'to': to, 'subject': subject, 'purpose': purpose,
                                          'state': 'transport_accepted', 'provider_message_id': None,
                                          'detail': 'Accepted by the mail server. A later bounce can still mark it failed.'})
    record['last_error'] = ''
    record['last_event'] = {'kind': 'send_accepted', 'at': entry['at']}
    record['retry'] = {'count': 0, 'next_retry_at': None}
    adapter.save(db, record)
    return entry


def _failed(adapter, db, record, to, subject, purpose, detail):
    entry = adapter.log_delivery(db, record, {'to': to, 'subject': subject, 'purpose': purpose,
                                          'state': 'failed', 'provider_message_id': None, 'detail': detail})
    record['last_error'] = detail
    count = (record.get('retry') or {}).get('count', 0) + 1
    backoff = min(3600, 60 * 2 ** min(count, 6))
    record['retry'] = {'count': count,
                       'next_retry_at': (utcnow() + timedelta(seconds=backoff)).isoformat().replace('+00:00', 'Z')}
    adapter.save(db, record)
    return entry


# ------------------------------------------------------------------ routes

@router.get('')
def list_connections(request: Request):
    config = _admin(request)
    adapter = get_adapter(request)
    with request.app.state.sessions() as db:
        items = [public_connection(r) for r in adapter.list(db, 'smtp_advanced')]
    return {'items': items, 'secret_key_configured': bool(_key(config))}


@router.post('/check', dependencies=[Depends(mutation)])
def check_unsaved(body: SmtpIn, request: Request):
    """Test connection BEFORE save: handshake with the form's settings."""
    _admin(request)
    return test_connection(body, _connect_factory(request))


@router.post('', status_code=201, dependencies=[Depends(mutation)])
def create(body: SmtpIn, request: Request):
    """Save only after a successful handshake with these exact settings."""
    config = _admin(request)
    result = test_connection(body, _connect_factory(request))
    if not result['ok']:
        raise HTTPException(422, {'message': result['message'] + ' Nothing was saved.',
                                  'field_errors': result['field_errors']})
    if body.password and not _key(config):
        raise HTTPException(503, 'Set BRIDGE_CORE_SECRET_KEY on the server before storing a password.')
    adapter = get_adapter(request)
    with request.app.state.sessions() as db:
        if db.get(CoreGroup, body.group_id) is None:
            raise HTTPException(422, 'Unknown department.')
        record = adapter.create(db, kind='smtp_advanced', identity=body.sender_email.lower(),
                                group_id=body.group_id, settings=_settings(body),
                                secret=body.password, master_key=_key(config),
                                actor_id=_actor(request))
        if not body.password:
            # No-auth relay: the handshake is the credential proof; mark a
            # placeholder so status logic can go live after the test send.
            record['secret_blob'] = record['secret_blob'] or 'no-auth'
            record['secret_hint'] = 'No sign-in'
            adapter.save(db, record)
        db.commit()
        return public_connection(record)


@router.post('/{connection_id}/check', dependencies=[Depends(mutation)])
def check_saved(connection_id: str, request: Request):
    config = _admin(request)
    adapter = get_adapter(request)
    with request.app.state.sessions() as db:
        record = _get(request, db, connection_id)
        s = record['settings']
        body = SmtpIn(sender_email=s['sender_email'], sender_name=s.get('sender_name', ''),
                      group_id=record['group_id'], host=s['host'], port=s['port'],
                      security=s['security'], username=s.get('username', ''),
                      password=adapter.vault_get(db, record, _key(config)) if s.get('username') else None)
        result = test_connection(body, _connect_factory(request))
        record['last_error'] = '' if result['ok'] else result['message']
        record['last_event'] = {'kind': 'connection_check', 'ok': result['ok'],
                                'at': utcnow().isoformat().replace('+00:00', 'Z')}
        adapter.save(db, record)
        db.commit()
        return {**result, 'connection': public_connection(record)}


def _refuse_disconnected(record):
    if record.get('disconnected'):
        raise HTTPException(409, 'This SMTP connection is disconnected, so nothing was sent. '
                                 'Reconnect it, then send a test email to go live again.')


@router.post('/{connection_id}/test-send', dependencies=[Depends(mutation)])
def test_send(connection_id: str, body: TestSendIn, request: Request):
    config = _admin(request)
    adapter = get_adapter(request)
    with request.app.state.sessions() as db:
        record = _get(request, db, connection_id)
        _refuse_disconnected(record)
        entry = send_email(adapter, db, record, _key(config), to=body.to,
                           subject='Priyo Helpdesk test email',
                           body='This is a test email from Priyo Helpdesk via your custom SMTP server. '
                                'If you received it, outbound sending works.',
                           connect=_connect_factory(request), purpose='test')
        if entry['state'] == 'transport_accepted':
            record.setdefault('tests', {})['outbound_passed_at'] = entry['at']
            adapter.audit(db, record, 'test_send_passed', _actor(request), body.to)
            adapter.save(db, record)
        db.commit()
        return {'delivery': entry, 'connection': public_connection(record)}


@router.post('/{connection_id}/retry-test', dependencies=[Depends(mutation)])
def retry_test(connection_id: str, body: TestSendIn, request: Request):
    """Card Retry action after a failure (backoff shown on the card)."""
    return test_send(connection_id, body, request)


@router.post('/{connection_id}/rotate', dependencies=[Depends(mutation)])
def rotate(connection_id: str, body: RotateIn, request: Request):
    """Test-before-save, like create (gap-fix F1): handshake with the new
    password first; on failure nothing is saved and the old password
    keeps working. Rotating never un-disconnects."""
    config = _admin(request)
    adapter = get_adapter(request)
    with request.app.state.sessions() as db:
        record = _get(request, db, connection_id)
        s = record['settings']
        if not s.get('username'):
            raise HTTPException(422, {'message': 'This connection has no SMTP username, so there is '
                                                 'no password to rotate. Nothing was saved.',
                                      'field_errors': {'password': 'Add a username first, then rotate.'}})
        candidate = SmtpIn(sender_email=s['sender_email'], sender_name=s.get('sender_name', ''),
                           group_id=record['group_id'], host=s['host'], port=s['port'],
                           security=s['security'], username=s.get('username', ''),
                           password=body.password)
        result = test_connection(candidate, _connect_factory(request))
        if not result['ok']:
            raise HTTPException(422, {'message': result['message'] + ' Nothing was saved; '
                                                 'the old password is unchanged.',
                                      'field_errors': result['field_errors']})
        adapter.vault_rotate(db, record, body.password, _key(config), _actor(request))
        db.commit()
        return public_connection(record)


@router.post('/{connection_id}/revoke', dependencies=[Depends(mutation)])
def revoke(connection_id: str, request: Request):
    _admin(request)
    adapter = get_adapter(request)
    with request.app.state.sessions() as db:
        record = _get(request, db, connection_id)
        adapter.vault_revoke(db, record, _actor(request))
        db.commit()
        return public_connection(record)


@router.post('/{connection_id}/disconnect', dependencies=[Depends(mutation)])
def disconnect(connection_id: str, request: Request):
    _admin(request)
    adapter = get_adapter(request)
    with request.app.state.sessions() as db:
        record = _get(request, db, connection_id)
        record['disconnected'] = True
        adapter.audit(db, record, 'disconnected', _actor(request))
        adapter.save(db, record)
        db.commit()
        return public_connection(record)


@router.post('/{connection_id}/reconnect', dependencies=[Depends(mutation)])
def reconnect(connection_id: str, request: Request):
    _admin(request)
    adapter = get_adapter(request)
    with request.app.state.sessions() as db:
        record = _get(request, db, connection_id)
        record['disconnected'] = False
        record['tests'] = {}
        adapter.audit(db, record, 'reconnect_started', _actor(request))
        adapter.save(db, record)
        db.commit()
        return public_connection(record)
