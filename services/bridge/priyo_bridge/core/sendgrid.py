"""SendGrid API email connection (Wave 2, E2) — option 4 in Sagor's
email connection order. Outbound via the SendGrid API, not SMTP relay.

* API key in once, masked, vault-only (email_platform_adapter); guidance:
  create a restricted key with Mail Send permission only.
* Sender identity + domain authentication (SPF/DKIM) status with fix
  guidance, checked through a DNS lookup abstraction (fake in tests).
* Event Webhook receiver: delivered/bounce/blocked/spam-report with
  ECDSA signature verification ON (SendGrid signed event webhook) and
  idempotency per sg_event_id. Bounce/blocked/spam suppress the address
  from future sends; admins see and can unsuppress.
* Optional Inbound Parse webhook -> ticket (token in the URL path,
  deduplicated on Message-ID).
* "Send test email" + per-message delivery log. Not live until the test
  send passes (and the inbound test, when inbound is enabled).
* Rotate/revoke the key in the UI (adapter vault + audit).

No real account is contacted in tests: the transport is injectable via
``app.state.sendgrid_transport`` and DNS via ``app.state.sendgrid_dns``.
"""
import base64
import email as email_lib
import json
import re
import secrets
from email import policy
from email.utils import parseaddr

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..db import utcnow
from ..native import mutation
from . import channel_platform as platform
from . import mail as core_mail
from .auth import _local, _signed_in
from .email_platform_adapter import get_adapter, public_connection
from .mail_admin import _admin, _key
from .models import CoreGroup, CoreMessage, CoreTicket

router = APIRouter(prefix='/cx/core/email/sendgrid')
hooks = APIRouter(prefix='/cx/hooks/sendgrid')

EMAIL = r'^[^@\s<>"]{1,64}@[A-Za-z0-9.-]{1,253}$'
API_KEY = re.compile(r'^SG\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}$')
SUPPRESSING = {'bounce': 'bounced', 'blocked': 'blocked', 'spamreport': 'spam_report', 'dropped': 'dropped'}
EVENT_STATES = {'delivered': 'delivered', 'bounce': 'failed', 'blocked': 'failed',
                'spamreport': 'failed', 'dropped': 'failed', 'deferred': 'deferred',
                'processed': 'transport_accepted'}


class SendGridIn(BaseModel):
    model_config = {'extra': 'forbid'}
    sender_email: str = Field(pattern=EMAIL, max_length=254)
    sender_name: str = Field(default='', max_length=120)
    group_id: int = Field(gt=0, strict=True)
    api_key: str = Field(min_length=1, max_length=500)
    domain: str = Field(default='', max_length=253)
    webhook_public_key: str = Field(default='', max_length=2000)
    inbound_enabled: bool = False


class TestSendIn(BaseModel):
    model_config = {'extra': 'forbid'}
    to: str = Field(pattern=EMAIL, max_length=254)


class SendIn(BaseModel):
    model_config = {'extra': 'forbid'}
    to: str = Field(pattern=EMAIL, max_length=254)
    subject: str = Field(min_length=1, max_length=250)
    body: str = Field(min_length=1, max_length=100_000)


class RotateIn(BaseModel):
    model_config = {'extra': 'forbid'}
    api_key: str = Field(min_length=1, max_length=500)


def _actor(request):
    with request.app.state.sessions() as db:
        user, _ = _signed_in(request, db)
        return user.id


def _get(request, db, connection_id):
    record = get_adapter(request).get(db, connection_id)
    if record is None or record.get('kind') != 'sendgrid':
        raise HTTPException(404, 'SendGrid connection not found.')
    return record


def _public(request, record):
    item = public_connection(record)
    origin = (request.app.state.config.public_origin or '').rstrip('/')
    item['event_webhook_url'] = f"{origin}/priyo/cx/hooks/sendgrid/{record['id']}/events"
    if record.get('settings', {}).get('inbound_enabled'):
        token = record['settings'].get('inbound_token', '')
        item['inbound_webhook_url'] = f"{origin}/priyo/cx/hooks/sendgrid/{record['id']}/inbound/{token}"
    return item


def validate_api_key(value):
    """Plain-language problem or None. Format only; SendGrid proves the rest."""
    if not API_KEY.match((value or '').strip()):
        return ('That does not look like a SendGrid API key (it starts with “SG.”). '
                'In SendGrid: Settings → API Keys → Create API Key → Restricted Access → '
                'give Mail Send “Full Access” and leave everything else off, then paste the key here.')
    return None


# ------------------------------------------------------------------ DNS

def default_dns_lookup(name, record_type):
    """TXT/CNAME lookup abstraction. No dnspython dependency: use it when
    present, otherwise report unknown honestly instead of guessing."""
    try:
        import dns.resolver  # type: ignore
    except ImportError:
        return None
    try:
        answers = dns.resolver.resolve(name, record_type, lifetime=5)
        return [answer.to_text().strip('"') for answer in answers]
    except Exception:  # noqa: BLE001 — NXDOMAIN/timeout both mean "not found/unknown" to the admin
        return []


def domain_auth_status(domain, lookup):
    """SPF + DKIM status with fix guidance. ``lookup(name, type)`` returns
    a list of records, [] for none, or None when it cannot check."""
    domain = (domain or '').strip().lower()
    if not domain:
        return {'domain': '', 'checks': [], 'ok': False,
                'guidance': 'Enter the sending domain to check SPF and DKIM.'}
    checks = []
    spf_records = lookup(domain, 'TXT')
    if spf_records is None:
        checks.append({'name': 'SPF', 'status': 'unknown',
                       'detail': 'Could not check DNS from this server.',
                       'fix': 'Check the domain TXT record in your DNS provider: it should include include:sendgrid.net.'})
    elif any('include:sendgrid.net' in r for r in spf_records):
        checks.append({'name': 'SPF', 'status': 'pass', 'detail': 'include:sendgrid.net found.', 'fix': ''})
    else:
        checks.append({'name': 'SPF', 'status': 'missing',
                       'detail': 'No SendGrid SPF include found on the domain.',
                       'fix': f'In SendGrid: Settings → Sender Authentication → Authenticate Your Domain, then add the CNAME records it shows for {domain} at your DNS provider. If you use SPF directly, merge include:sendgrid.net into the existing v=spf1 TXT record (keep only one SPF record).'})
    for selector in ('s1', 's2'):
        name = f'{selector}._domainkey.{domain}'
        records = lookup(name, 'CNAME')
        if records is None:
            status, detail = 'unknown', 'Could not check DNS from this server.'
        elif any('sendgrid' in r.lower() for r in records):
            status, detail = 'pass', f'{name} points to SendGrid.'
        else:
            status, detail = 'missing', f'{name} does not point to SendGrid yet.'
        checks.append({'name': f'DKIM ({selector})', 'status': status, 'detail': detail,
                       'fix': '' if status == 'pass' else
                       f'Add the CNAME record SendGrid shows for {name} (Settings → Sender Authentication → Authenticate Your Domain) at your DNS provider, then check again. DNS can take up to 48 hours.'})
    return {'domain': domain, 'checks': checks,
            'ok': all(c['status'] == 'pass' for c in checks)}


# ------------------------------------------------------------------ send

def _default_transport(api_key, payload):
    import httpx
    response = httpx.post('https://api.sendgrid.com/v3/mail/send', json=payload, timeout=20,
                          headers={'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json'})
    return response.status_code, dict(response.headers), response.text


def _plain_send_error(status):
    if status in (401, 403):
        return ('SendGrid refused the API key. Check the key is active and has Mail Send permission, '
                'then rotate it here if you created a new one.')
    if status == 400:
        return ('SendGrid refused the message. Check the sender address is a verified sender identity '
                'or on an authenticated domain in SendGrid.')
    if status == 429:
        return 'SendGrid rate limit reached. Wait a little, then send again.'
    return f'SendGrid could not accept the message (HTTP {status}). Check the SendGrid activity feed.'


def send_email(adapter, db, record, master_key, *, to, subject, body, transport, purpose='reply'):
    """One outbound send via the SendGrid API. Suppressed addresses are
    never sent to. 202 = transport accepted, never claimed delivered."""
    to = to.strip().lower()
    delivery_id = secrets.token_hex(8)
    if record.get('disconnected'):
        # Disconnect stops sending (gap-fix F1): refuse plainly, never
        # call the transport, ignore the vaulted key until reconnect.
        entry = adapter.log_delivery(db, record, {
            'id': delivery_id, 'to': to, 'subject': subject, 'purpose': purpose,
            'state': 'disconnected', 'provider_message_id': None,
            'detail': 'Not sent: this SendGrid connection is disconnected. Reconnect it and send a test email to go live again.'})
        adapter.save(db, record)
        return entry
    suppressed = next((s for s in record.get('suppressions') or [] if s['email'] == to), None)
    if suppressed:
        entry = adapter.log_delivery(db, record, {
            'id': delivery_id, 'to': to, 'subject': subject, 'purpose': purpose,
            'state': 'suppressed', 'provider_message_id': None,
            'detail': f"Not sent: this address is suppressed ({suppressed['reason'].replace('_', ' ')}). Unsuppress it on the connection card if it should receive mail again."})
        adapter.save(db, record)
        return entry
    api_key = adapter.vault_get(db, record, master_key)
    if not api_key:
        entry = adapter.log_delivery(db, record, {
            'id': delivery_id, 'to': to, 'subject': subject, 'purpose': purpose,
            'state': 'failed', 'provider_message_id': None,
            'detail': 'No usable API key is stored. Rotate the key on the connection card.'})
        record['last_error'] = entry['detail']
        adapter.save(db, record)
        return entry
    settings = record['settings']
    payload = {
        'personalizations': [{'to': [{'email': to}],
                              'custom_args': {'priyo_delivery_id': delivery_id,
                                              'priyo_connection_id': record['id']}}],
        'from': {'email': settings['sender_email'], 'name': settings.get('sender_name') or ''},
        'subject': subject,
        'content': [{'type': 'text/plain', 'value': body}],
    }
    try:
        status, headers, _text = transport(api_key, payload)
    except Exception:  # noqa: BLE001 — ambiguous: may have been accepted; never auto-retry
        entry = adapter.log_delivery(db, record, {
            'id': delivery_id, 'to': to, 'subject': subject, 'purpose': purpose,
            'state': 'unknown', 'provider_message_id': None,
            'detail': 'SendGrid did not answer, so this may or may not have been sent. Check the SendGrid activity feed before sending again.'})
        record['last_error'] = entry['detail']
        adapter.save(db, record)
        return entry
    if status in (200, 202):
        provider_id = headers.get('X-Message-Id') or headers.get('x-message-id')
        entry = adapter.log_delivery(db, record, {
            'id': delivery_id, 'to': to, 'subject': subject, 'purpose': purpose,
            'state': 'transport_accepted', 'provider_message_id': provider_id,
            'detail': 'Accepted by SendGrid. Delivery is confirmed by the event webhook.'})
        record['last_error'] = ''
        record['last_event'] = {'kind': 'send_accepted', 'at': entry['at']}
    else:
        entry = adapter.log_delivery(db, record, {
            'id': delivery_id, 'to': to, 'subject': subject, 'purpose': purpose,
            'state': 'failed', 'provider_message_id': None, 'detail': _plain_send_error(status)})
        record['last_error'] = entry['detail']
    adapter.save(db, record)
    return entry


# ------------------------------------------------------------------ admin routes

@router.get('')
def list_connections(request: Request):
    config = _admin(request)
    adapter = get_adapter(request)
    with request.app.state.sessions() as db:
        items = [_public(request, r) for r in adapter.list(db, 'sendgrid')]
    return {'items': items, 'secret_key_configured': bool(_key(config))}


@router.post('', status_code=201, dependencies=[Depends(mutation)])
def create(body: SendGridIn, request: Request):
    config = _admin(request)
    problem = validate_api_key(body.api_key)
    if problem:
        raise HTTPException(422, {'message': problem, 'field_errors': {'api_key': problem}})
    if not _key(config):
        raise HTTPException(503, 'Set BRIDGE_CORE_SECRET_KEY on the server before storing an API key.')
    adapter = get_adapter(request)
    domain = body.domain.strip().lower() or body.sender_email.rpartition('@')[2]
    settings = {'sender_email': body.sender_email.lower(), 'sender_name': body.sender_name,
                'domain': domain, 'webhook_public_key': body.webhook_public_key.strip(),
                'inbound_enabled': body.inbound_enabled,
                'inbound_token': secrets.token_urlsafe(24) if body.inbound_enabled else ''}
    with request.app.state.sessions() as db:
        if db.get(CoreGroup, body.group_id) is None:
            raise HTTPException(422, 'Unknown department.')
        record = adapter.create(db, kind='sendgrid', identity=body.sender_email.lower(),
                                group_id=body.group_id, settings=settings,
                                secret=body.api_key.strip(), master_key=_key(config),
                                actor_id=_actor(request))
        db.commit()
        return _public(request, record)


def _refuse_disconnected(record):
    if record.get('disconnected'):
        raise HTTPException(409, 'This SendGrid connection is disconnected, so nothing was sent. '
                                 'Reconnect it, then send a test email to go live again.')


@router.post('/{connection_id}/test-send', dependencies=[Depends(mutation)])
def test_send(connection_id: str, body: TestSendIn, request: Request):
    config = _admin(request)
    adapter = get_adapter(request)
    transport = getattr(request.app.state, 'sendgrid_transport', None) or _default_transport
    with request.app.state.sessions() as db:
        record = _get(request, db, connection_id)
        _refuse_disconnected(record)
        entry = send_email(adapter, db, record, _key(config), to=body.to,
                           subject='Priyo Helpdesk test email',
                           body='This is a test email from Priyo Helpdesk via SendGrid. '
                                'If you received it, outbound sending works.',
                           transport=transport, purpose='test')
        if entry['state'] == 'transport_accepted':
            record.setdefault('tests', {})['outbound_passed_at'] = entry['at']
            adapter.audit(db, record, 'test_send_passed', _actor(request), body.to)
            adapter.save(db, record)
        db.commit()
        return {'delivery': entry, 'connection': _public(request, record)}


@router.post('/{connection_id}/send', dependencies=[Depends(mutation)])
def send(connection_id: str, body: SendIn, request: Request):
    """Admin-triggered send through the same path the outbox will use."""
    config = _admin(request)
    adapter = get_adapter(request)
    transport = getattr(request.app.state, 'sendgrid_transport', None) or _default_transport
    with request.app.state.sessions() as db:
        record = _get(request, db, connection_id)
        _refuse_disconnected(record)
        entry = send_email(adapter, db, record, _key(config), to=body.to, subject=body.subject,
                           body=body.body, transport=transport)
        db.commit()
        return {'delivery': entry, 'connection': _public(request, record)}


@router.get('/{connection_id}/domain-auth')
def domain_auth(connection_id: str, request: Request):
    _admin(request)
    adapter = get_adapter(request)
    lookup = getattr(request.app.state, 'sendgrid_dns', None) or default_dns_lookup
    with request.app.state.sessions() as db:
        record = _get(request, db, connection_id)
        return domain_auth_status(record['settings'].get('domain', ''), lookup)


@router.post('/{connection_id}/rotate', dependencies=[Depends(mutation)])
def rotate(connection_id: str, body: RotateIn, request: Request):
    config = _admin(request)
    problem = validate_api_key(body.api_key)
    if problem:
        raise HTTPException(422, {'message': problem, 'field_errors': {'api_key': problem}})
    adapter = get_adapter(request)
    with request.app.state.sessions() as db:
        record = _get(request, db, connection_id)
        adapter.vault_rotate(db, record, body.api_key.strip(), _key(config), _actor(request))
        db.commit()
        return _public(request, record)


@router.post('/{connection_id}/revoke', dependencies=[Depends(mutation)])
def revoke(connection_id: str, request: Request):
    _admin(request)
    adapter = get_adapter(request)
    with request.app.state.sessions() as db:
        record = _get(request, db, connection_id)
        adapter.vault_revoke(db, record, _actor(request))
        db.commit()
        return _public(request, record)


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
        return _public(request, record)


@router.post('/{connection_id}/reconnect', dependencies=[Depends(mutation)])
def reconnect(connection_id: str, request: Request):
    """Reconnect = clear disconnect; tests must pass again before live."""
    _admin(request)
    adapter = get_adapter(request)
    with request.app.state.sessions() as db:
        record = _get(request, db, connection_id)
        record['disconnected'] = False
        record['tests'] = {}
        adapter.audit(db, record, 'reconnect_started', _actor(request))
        adapter.save(db, record)
        db.commit()
        return _public(request, record)


@router.post('/{connection_id}/suppressions/{email}/unsuppress', dependencies=[Depends(mutation)])
def unsuppress(connection_id: str, email: str, request: Request):
    _admin(request)
    adapter = get_adapter(request)
    with request.app.state.sessions() as db:
        record = _get(request, db, connection_id)
        before = len(record.get('suppressions') or [])
        record['suppressions'] = [s for s in record.get('suppressions') or []
                                  if s['email'] != email.strip().lower()]
        adapter.audit(db, record, 'unsuppressed', _actor(request), email.strip().lower())
        adapter.save(db, record)
        db.commit()
        return {'removed': before - len(record['suppressions']), 'connection': _public(request, record)}


# ------------------------------------------------------------------ event webhook

def verify_event_signature(public_key_b64, signature_b64, timestamp, raw_body):
    """SendGrid signed Event Webhook: ECDSA P-256/SHA-256 over
    ``timestamp + raw body``; public key is base64 DER (SubjectPublicKeyInfo)."""
    if not public_key_b64 or not signature_b64 or not timestamp:
        return False
    try:
        key = serialization.load_der_public_key(base64.b64decode(public_key_b64))
        key.verify(base64.b64decode(signature_b64), timestamp.encode() + raw_body,
                   ec.ECDSA(hashes.SHA256()))
        return True
    except (ValueError, InvalidSignature, TypeError):
        return False


# Delivery state only moves forwards (gap-fix F1): an out-of-order
# processed/deferred must not regress a delivered message, and terminal
# states (delivered/failed/suppressed) never change.
_STATE_RANK = {'transport_accepted': 1, 'unknown': 1, 'deferred': 2,
               'delivered': 3, 'failed': 3, 'suppressed': 3, 'disconnected': 3}


def _advance_state(entry, new_state):
    if not new_state:
        return False
    current = entry.get('state') or ''
    if _STATE_RANK.get(new_state, 0) <= _STATE_RANK.get(current, 0):
        return False
    entry['state'] = new_state
    return True


def apply_events(adapter, db, record, events):
    """Idempotent event application. Returns (applied, duplicates)."""
    applied = duplicates = 0
    for event in events:
        if not isinstance(event, dict):
            continue
        event_id = str(event.get('sg_event_id') or '')
        if not event_id or not adapter.claim_event(record, event_id):
            duplicates += 1
            continue
        applied += 1
        kind = event.get('event') if isinstance(event.get('event'), str) else ''
        email = event.get('email').strip().lower() if isinstance(event.get('email'), str) else ''
        record['last_event'] = {'kind': kind, 'email': email, 'at': utcnow().isoformat().replace('+00:00', 'Z')}
        state = EVENT_STATES.get(kind)
        delivery_id = event.get('priyo_delivery_id')
        sg_message_id = str(event.get('sg_message_id') or '').split('.')[0]
        for entry in record.get('deliveries') or []:
            if (delivery_id and entry['id'] == delivery_id) or \
               (sg_message_id and (entry.get('provider_message_id') or '').split('.')[0] == sg_message_id):
                if _advance_state(entry, state) and kind in SUPPRESSING:
                    entry['detail'] = str(event.get('reason') or kind)[:300]
                break
        if kind in SUPPRESSING and email:
            suppressions = record.setdefault('suppressions', [])
            if not any(s['email'] == email for s in suppressions):
                suppressions.append({'email': email, 'reason': SUPPRESSING[kind],
                                     'detail': str(event.get('reason') or '')[:300],
                                     'at': record['last_event']['at']})
    adapter.save(db, record)
    return applied, duplicates


@hooks.post('/{connection_id}/events')
async def event_webhook(connection_id: str, request: Request):
    """Signed Event Webhook, filed through the E1 gateway (signature verify,
    idempotency, retry/backoff, dead-letter + replay)."""
    config = _local(request)
    raw = await request.body()
    adapter = get_adapter(request)
    with request.app.state.sessions() as db:
        record = adapter.get(db, connection_id)
        if record is None or record.get('kind') != 'sendgrid':
            raise HTTPException(404, 'Not found')
        try:
            events = json.loads(raw or b'[]')
        except ValueError:
            raise HTTPException(422, 'Event webhook body is not JSON.') from None
        if not isinstance(events, list):
            raise HTTPException(422, 'Event webhook body must be a list of events.')
        from . import channel_integration  # noqa: F401  (registers the provider)
        ctx = platform.PlatformContext(master_key=_key(config), config=config)
        try:
            result = platform.receive_webhook(
                db, ctx, 'sendgrid', connection_id, raw, dict(request.headers), None,
                payload={'_sendgrid': 'events', 'events': events})
        except platform.SignatureError:
            # Signature verification is on: unsigned/badly signed events
            # change nothing (no suppression, no delivery state).
            raise HTTPException(401, 'Event webhook signature check failed.') from None
        if result.get('duplicate'):
            return {'applied': 0, 'duplicates': len(events)}
        if result.get('ignored'):
            return {'applied': 0, 'duplicates': 0, 'ignored': result['ignored']}
        return result.get('result') or {'applied': 0, 'duplicates': 0, 'state': result.get('state')}


# ------------------------------------------------------------------ inbound parse

def parse_multipart(content_type, raw):
    """SendGrid Inbound Parse posts multipart/form-data. Parse with the
    stdlib email package (no python-multipart dependency)."""
    message = email_lib.message_from_bytes(
        b'Content-Type: ' + content_type.encode() + b'\r\nMIME-Version: 1.0\r\n\r\n' + raw,
        policy=policy.default)
    fields = {}
    if message.is_multipart():
        for part in message.iter_parts():
            name = part.get_param('name', header='content-disposition')
            if name:
                payload = part.get_payload(decode=True) or b''
                fields[name] = payload.decode('utf-8', 'replace')
    return fields


def inbound_message_id(fields):
    match = re.search(r'(?im)^Message-ID:\s*(<[^>]+>)', fields.get('headers') or '')
    return (match.group(1) if match else '')[:255]


def _inbound_header(fields, name):
    match = re.search(r'(?im)^%s:\s*(.+)$' % re.escape(name), fields.get('headers') or '')
    return match.group(1).strip() if match else ''


def file_inbound(adapter, db, record, fields):
    """File one Inbound Parse email as a ticket (gateway handler body).
    Deduplicated on Message-ID; passes the inbound test."""
    if not isinstance(fields, dict):
        raise ValueError('Inbound email fields were not an object.')
    fields = {key: value if isinstance(value, str) else '' for key, value in fields.items()}
    _, sender = parseaddr(fields.get('from') or '')
    sender = sender.strip().lower()
    if not sender or '@' not in sender:
        raise ValueError('Inbound email has no sender address.')
    message_id = inbound_message_id(fields)
    if message_id and db.scalar(select(CoreMessage.id).where(
            CoreMessage.mail_message_id == message_id)) is not None:
        return {'filed': False, 'duplicate': True}
    display, _ = parseaddr(fields.get('from') or '')
    subject = (fields.get('subject') or '(no subject)')[:250]
    body = (fields.get('text') or '')[:core_mail.MAX_BODY]
    # Thread on In-Reply-To/References (gap-fix F1): a reply joins the
    # existing ticket instead of opening a second one. Reuse the shared
    # email filer (dedupe + threading + inbound test) on the platform
    # connection record.
    from . import email_oauth
    conn = platform.get_connection(db, record['id'])
    if conn is not None:
        result = email_oauth.file_email(
            db, conn, sender=sender, sender_name=display, subject=subject, body=body,
            message_id=message_id,
            in_reply_to=_inbound_header(fields, 'In-Reply-To'),
            references=_inbound_header(fields, 'References'),
            to=(fields.get('to') or '')[:1000], cc=(fields.get('cc') or '')[:1000],
            headers={name: _inbound_header(fields, name) for name in
                     ('Auto-Submitted', 'Precedence', 'List-Id', 'X-Spam-Flag', 'X-Spam-Status')})
        if result.get('duplicate'):
            return {'filed': False, 'duplicate': True}
        ticket_id = result.get('ticket_id')
    else:  # pragma: no cover - adapter records always have a platform row
        ticket_id = None
    record.setdefault('tests', {})['inbound_passed_at'] = utcnow().isoformat().replace('+00:00', 'Z')
    record['last_event'] = {'kind': 'inbound_email', 'email': sender,
                            'at': record['tests']['inbound_passed_at']}
    adapter.save(db, record)
    ticket = db.get(CoreTicket, ticket_id) if ticket_id else None
    return {'filed': ticket is not None, 'ticket_id': ticket_id,
            'ticket_number': ticket.number if ticket else None}

@hooks.post('/{connection_id}/inbound/{token}')
async def inbound_parse(connection_id: str, token: str, request: Request):
    """Inbound Parse, filed through the E1 gateway. The URL token is the
    signature; a wrong token answers 404 like an unknown connection."""
    config = _local(request)
    raw = await request.body()
    adapter = get_adapter(request)
    with request.app.state.sessions() as db:
        record = adapter.get(db, connection_id)
        if record is None or record.get('kind') != 'sendgrid' or \
                not record['settings'].get('inbound_enabled'):
            raise HTTPException(404, 'Not found')
        fields = parse_multipart(request.headers.get('content-type', ''), raw)
        if not fields and raw:  # tolerate a JSON test post
            try:
                fields = json.loads(raw)
            except ValueError:
                fields = {}
        # Shape first (sibling audit): a non-object body or non-text
        # fields is a plain 422, never an AttributeError/TypeError 500
        # in parseaddr or the filer.
        if not isinstance(fields, dict) or any(
                not isinstance(value, str) for value in fields.values()):
            raise HTTPException(422, 'Inbound email fields must be text.')
        _, sender = parseaddr(fields.get('from') or '')
        if not sender.strip() or '@' not in sender:
            raise HTTPException(422, 'Inbound email has no sender address.')
        from . import channel_integration  # noqa: F401  (registers the provider)
        ctx = platform.PlatformContext(master_key=_key(config), config=config)
        headers = {**dict(request.headers), 'x-priyo-inbound-token': token}
        try:
            result = platform.receive_webhook(
                db, ctx, 'sendgrid', connection_id, raw, headers,
                inbound_message_id(fields) or None,
                payload={'_sendgrid': 'inbound', 'fields': fields})
        except platform.SignatureError:
            raise HTTPException(404, 'Not found') from None
        if result.get('duplicate'):
            return {'filed': False, 'duplicate': True}
        if result.get('ignored'):
            return {'filed': False, 'ignored': result['ignored']}
        return result.get('result') or {'filed': False, 'state': result.get('state')}
