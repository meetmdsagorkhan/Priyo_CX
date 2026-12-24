"""Email connections the updated way (Wave 2, E1): Google and Microsoft
OAuth mailbox sync, and a forwarding address. Manual IMAP/app-password
mailboxes stay as Advanced legacy in ``core/mail.py``; nothing here asks
an admin for a password, host or port.

Transports are injectable (``PlatformContext.transports[kind]``). Tests
use the fakes below — no real Google/Microsoft call, no real account.
OAuth client credentials come from the environment only
(BRIDGE_GOOGLE_OAUTH_CLIENT_ID/SECRET, BRIDGE_MICROSOFT_OAUTH_*).
"""
import base64
import hashlib
import hmac
import json
import logging
import re
import secrets as _secrets
import socket
import struct
import time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr
from urllib.parse import urlencode

import httpx
from sqlalchemy import select

from ..db import utcnow
from . import channel_platform as platform
from .channel_platform import PlatformError, Provider
from .models import CoreMessage, CoreTicket, CoreTicketEvent, CoreUser

log = logging.getLogger('priyo.core.email_oauth')

GOOGLE_SCOPES = 'openid email https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/gmail.send'
MICROSOFT_SCOPES = 'openid email offline_access Mail.Read Mail.Send User.Read'


def _cfg(config, name, default=''):
    value = getattr(config, name, default) if config is not None else default
    if value is None:
        return default
    return value.get_secret_value() if hasattr(value, 'get_secret_value') else value


def _iso(value):
    return value.isoformat().replace('+00:00', 'Z')


# ------------------------------------------------------------------ filing inbound mail as tickets

def file_email(db, conn, *, sender, sender_name='', subject='', body='', message_id='',
               in_reply_to='', references='', to='', thread_id=None, cc='', headers=None):
    """File one inbound email. Dedupes on Message-ID, threads on
    In-Reply-To/References and the provider thread id, and passes the
    inbound test. Our own test message coming back files no ticket
    (forwarding verification is the exception: it opens its ticket)."""
    from . import mail as core_mail
    from .tickets import plain_text
    sender = (sender or '').strip().lower()
    subject = (subject or '').strip()[:250]
    message_id = (message_id or '').strip()[:255]
    meta = conn.get('meta') or {}
    code = meta.get('test_code') or ''
    if code and code in subject + (body or ''):
        if conn['kind'] == 'forwarding' and meta.get('verification_pending'):
            pass  # fall through: verification opens a ticket below
        else:
            platform.note_inbound(db, conn, subject, body)
            return {'ticket_id': None, 'duplicate': False, 'test': True}
    if message_id and db.scalar(select(CoreMessage.id).where(CoreMessage.mail_message_id == message_id)) is not None:
        return {'ticket_id': None, 'duplicate': True, 'test': False}
    if not sender or '@' not in sender:
        return {'ticket_id': None, 'duplicate': False, 'ignored': 'no sender address'}
    # Loop prevention on every provider (Wave 3): our own mail, automatic
    # mail and spam never open a ticket here either — same rules as the
    # mailbox filer (core/mail.py). Threaded automatic mail still files.
    headers = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    identity = (conn.get('identity') or '').strip().lower()
    if sender == identity or (message_id and core_mail.OUR_ID.fullmatch(message_id)):
        return {'ticket_id': None, 'duplicate': False, 'ignored': 'our own message'}
    # Present-but-empty (SendGrid passes every header it looked for,
    # '' when absent) is not automatic mail — same `or 'no'` rule as
    # the mailbox filer in core/mail.py.
    automatic = ((headers.get('auto-submitted') or 'no').strip().lower() != 'no'
                 or headers.get('precedence', '').strip().lower() in ('bulk', 'list', 'junk', 'auto_reply')
                 or bool(headers.get('list-id')) or bool(headers.get('x-autoreply'))
                 or bool(core_mail.AUTOMATIC_SENDERS.match(sender)))
    spam = (headers.get('x-spam-flag', '').strip().lower() in ('yes', 'true')
            or headers.get('x-spam-status', '').strip().lower().startswith('yes'))
    ticket = None
    refs = re.findall(r'<[^>]+>', '%s %s' % (in_reply_to, references))
    if refs:
        ticket_id = db.scalar(select(CoreMessage.ticket_id).where(CoreMessage.mail_message_id.in_(refs[-50:]))
                              .order_by(CoreMessage.id.desc()).limit(1))
        ticket = db.get(CoreTicket, ticket_id) if ticket_id else None
    threads = dict(meta.get('threads') or {})
    if ticket is None and thread_id and str(thread_id) in threads:
        ticket = db.get(CoreTicket, threads[str(thread_id)])
    if ticket is None:
        # Subject ticket number, only from someone already on that ticket.
        match = core_mail.NUMBER_IN_SUBJECT.search(subject)
        if match:
            candidate = db.scalars(select(CoreTicket).where(CoreTicket.number == match[1])).first()
            if candidate is not None:
                customer_row = db.get(CoreUser, candidate.customer_id)
                if ((customer_row is not None and (customer_row.email or '').lower() == sender)
                        or core_mail._sender_on_ticket(db, candidate.id, sender)):
                    ticket = candidate
    if ticket is None and spam:
        return {'ticket_id': None, 'duplicate': False, 'ignored': 'spam (no ticket opened)'}
    if ticket is None and automatic:
        return {'ticket_id': None, 'duplicate': False, 'ignored': 'automatic message (no ticket opened)'}
    customer = core_mail._customer(db, sender, sender_name)
    now = utcnow()
    verification = bool(conn['kind'] == 'forwarding' and meta.get('verification_pending')
                        and (meta.get('test_code') or '') in subject + (body or ''))
    if ticket is None:
        ticket = CoreTicket(number='pending-' + _secrets.token_hex(10),
                            title=('Forwarding verification' if verification else core_mail.FORWARD_PREFIX.sub('', subject).strip() or '(no subject)'),
                            group_id=conn['group_id'], owner_id=1, customer_id=customer.id,
                            organization_id=customer.organization_id, state='new', priority=2,
                            channel='email', fields={}, search_text='')
        db.add(ticket)
        db.flush()
        ticket.number = str(10000 + ticket.id)
        db.add(CoreTicketEvent(ticket_id=ticket.id, actor_id=None, action='created', field='', old_value='',
                               new_value='email:' + conn['kind']))
    elif ticket.state in ('closed', 'pending close', 'pending reminder'):
        ticket.state, ticket.pending_until = 'open', None
    text = plain_text(body or '', 'text/plain')
    message = CoreMessage(ticket_id=ticket.id, kind='customer', channel='email', author_id=customer.id,
                          subject=subject, body=body or '', content_type='text/plain', body_text=text,
                          sender=formataddr((sender_name or '', sender))[:254], to=(to or conn['identity'])[:1000],
                          cc=(cc or '')[:1000], bcc='', delivery='none', mail_message_id=message_id or None,
                          in_reply_to=(in_reply_to or '')[:255],
                          preferences={'connection_id': conn['id'], 'kind': conn['kind'],
                                       'thread_id': thread_id, 'verification': verification,
                                       **({'automatic': True} if automatic else {}),
                                       **({'spam_flagged': True} if spam else {}),
                                       **({'forwarded': True} if core_mail.FORWARD_PREFIX.match(subject) else {})})
    db.add(message)
    db.flush()
    ticket.search_text = (ticket.search_text + '\n' + text)[-200_000:]
    ticket.updated_at = now
    ticket.last_contact_customer_at = now
    db.add(CoreTicketEvent(ticket_id=ticket.id, actor_id=None, action='message', field='kind',
                           old_value='', new_value='customer'))
    if thread_id or verification:
        if thread_id:
            threads[str(thread_id)] = ticket.id
        fresh = platform.get_connection(db, conn['id'])
        fresh['meta'] = {**(fresh.get('meta') or {}), 'threads': dict(list(threads.items())[-200:])}
        if verification:
            # Verification is done: the pending flag must not linger
            # (forwarding has no thread_id, so this cannot hide in that
            # branch — gap-fix F1). The test code stays internal-only so
            # a later copy is treated as the test return, not a ticket.
            fresh['meta'].pop('verification_pending', None)
        platform.save_connection(db, fresh)
    platform.note_inbound(db, platform.get_connection(db, conn['id']), subject, body)
    return {'ticket_id': ticket.id, 'duplicate': False, 'test': verification}


# ------------------------------------------------------------------ transports

class _Http:
    def request(self, method, url, **kwargs):
        try:
            with httpx.Client(timeout=30, follow_redirects=False) as client:
                response = client.request(method, url, **kwargs)
        except httpx.HTTPError:
            raise PlatformError('The provider could not be reached.', 'Check the server connection, then use Reconnect.',
                                'provider_unreachable') from None
        if response.status_code >= 400:
            code = 'token_expired' if response.status_code in (401, 403) else 'provider_error'
            raise PlatformError('The provider refused the request (%s).' % response.status_code,
                                'Use Reconnect to sign in again.' if code == 'token_expired' else 'Try again shortly.',
                                code)
        return response.json() if response.content else {}


class GoogleTransport(_Http):
    """Real Gmail API transport. Never used in tests."""

    def exchange_code(self, code, verifier, redirect_uri, client_id, client_secret):
        return self.request('POST', 'https://oauth2.googleapis.com/token', data={
            'code': code, 'client_id': client_id, 'client_secret': client_secret,
            'redirect_uri': redirect_uri, 'grant_type': 'authorization_code', 'code_verifier': verifier})

    def refresh(self, refresh_token, client_id, client_secret):
        return self.request('POST', 'https://oauth2.googleapis.com/token', data={
            'refresh_token': refresh_token, 'client_id': client_id, 'client_secret': client_secret,
            'grant_type': 'refresh_token'})

    def profile(self, access):
        return self.request('GET', 'https://gmail.googleapis.com/gmail/v1/users/me/profile',
                            headers={'Authorization': 'Bearer ' + access})

    def watch(self, access, topic):
        return self.request('POST', 'https://gmail.googleapis.com/gmail/v1/users/me/watch',
                            headers={'Authorization': 'Bearer ' + access},
                            json={'topicName': topic, 'labelIds': ['INBOX']})

    def stop_watch(self, access):
        return self.request('POST', 'https://gmail.googleapis.com/gmail/v1/users/me/stop',
                            headers={'Authorization': 'Bearer ' + access})

    def history(self, access, start_history_id):
        data = self.request('GET', 'https://gmail.googleapis.com/gmail/v1/users/me/history',
                            headers={'Authorization': 'Bearer ' + access},
                            params={'startHistoryId': start_history_id, 'historyTypes': 'messageAdded'})
        ids = [m['message']['id'] for h in data.get('history', []) for m in h.get('messagesAdded', [])]
        return {'historyId': data.get('historyId', start_history_id), 'message_ids': ids}

    def list_recent(self, access, limit=20):
        data = self.request('GET', 'https://gmail.googleapis.com/gmail/v1/users/me/messages',
                            headers={'Authorization': 'Bearer ' + access},
                            params={'maxResults': limit, 'q': 'newer_than:1d in:inbox'})
        return [m['id'] for m in data.get('messages', [])]

    def get_message(self, access, message_id):
        data = self.request('GET', 'https://gmail.googleapis.com/gmail/v1/users/me/messages/' + message_id,
                            headers={'Authorization': 'Bearer ' + access}, params={'format': 'full'})
        return _parse_gmail_message(data)

    def send(self, access, raw_b64, thread_id=None):
        payload = {'raw': raw_b64}
        if thread_id:
            payload['threadId'] = thread_id
        return self.request('POST', 'https://gmail.googleapis.com/gmail/v1/users/me/messages/send',
                            headers={'Authorization': 'Bearer ' + access}, json=payload)

    def revoke(self, token):
        return self.request('POST', 'https://oauth2.googleapis.com/revoke', data={'token': token})

    def jwks(self):
        return self.request('GET', 'https://www.googleapis.com/oauth2/v3/certs')


def _parse_gmail_message(data):
    headers = {h['name'].lower(): h['value'] for h in data.get('payload', {}).get('headers', [])}
    body = ''

    def walk(part):
        nonlocal body
        if part.get('mimeType') == 'text/plain' and part.get('body', {}).get('data'):
            body = base64.urlsafe_b64decode(part['body']['data'] + '==').decode('utf-8', 'replace')
        for child in part.get('parts', []) or []:
            walk(child)
    walk(data.get('payload', {}))
    name, sender = parseaddr(headers.get('from', ''))
    return {'id': data.get('id'), 'threadId': data.get('threadId'), 'message_id': headers.get('message-id', ''),
            'from': sender, 'from_name': name, 'subject': headers.get('subject', ''), 'body': body or data.get('snippet', ''),
            'in_reply_to': headers.get('in-reply-to', ''), 'references': headers.get('references', ''),
            'to': headers.get('to', '')}


class MicrosoftTransport(_Http):
    """Real Microsoft Graph transport. Never used in tests."""

    def __init__(self, tenant='common'):
        self.tenant = tenant or 'common'

    def _token(self, data):
        return self.request('POST', 'https://login.microsoftonline.com/%s/oauth2/v2.0/token' % self.tenant, data=data)

    def exchange_code(self, code, verifier, redirect_uri, client_id, client_secret):
        return self._token({'code': code, 'client_id': client_id, 'client_secret': client_secret,
                            'redirect_uri': redirect_uri, 'grant_type': 'authorization_code',
                            'code_verifier': verifier, 'scope': MICROSOFT_SCOPES})

    def refresh(self, refresh_token, client_id, client_secret):
        return self._token({'refresh_token': refresh_token, 'client_id': client_id, 'client_secret': client_secret,
                            'grant_type': 'refresh_token', 'scope': MICROSOFT_SCOPES})

    def me(self, access):
        return self.request('GET', 'https://graph.microsoft.com/v1.0/me',
                            headers={'Authorization': 'Bearer ' + access})

    def create_subscription(self, access, notification_url, client_state):
        expiry = _iso(utcnow() + timedelta(days=2))
        return self.request('POST', 'https://graph.microsoft.com/v1.0/subscriptions',
                            headers={'Authorization': 'Bearer ' + access},
                            json={'changeType': 'created', 'notificationUrl': notification_url,
                                  'resource': '/me/mailFolders/inbox/messages', 'expirationDateTime': expiry,
                                  'clientState': client_state})

    def renew_subscription(self, access, subscription_id):
        expiry = _iso(utcnow() + timedelta(days=2))
        return self.request('PATCH', 'https://graph.microsoft.com/v1.0/subscriptions/' + subscription_id,
                            headers={'Authorization': 'Bearer ' + access}, json={'expirationDateTime': expiry})

    def delete_subscription(self, access, subscription_id):
        return self.request('DELETE', 'https://graph.microsoft.com/v1.0/subscriptions/' + subscription_id,
                            headers={'Authorization': 'Bearer ' + access})

    def delta(self, access, delta_link=None):
        # Follow @odata.nextLink until @odata.deltaLink: a large delta
        # page must never be skipped (gap-fix F1).
        url = delta_link or 'https://graph.microsoft.com/v1.0/me/mailFolders/inbox/messages/delta'
        messages = []
        for _page in range(100):  # hard cap: a looping nextLink cannot spin forever
            data = self.request('GET', url, headers={'Authorization': 'Bearer ' + access})
            for item in data.get('value', []):
                sender = (item.get('sender') or {}).get('emailAddress') or {}
                messages.append({'id': item.get('id'), 'message_id': item.get('internetMessageId', ''),
                                 'from': sender.get('address', ''), 'from_name': sender.get('name', ''),
                                 'subject': item.get('subject', ''),
                                 'body': (item.get('body') or {}).get('content', '') or item.get('bodyPreview', ''),
                                 'thread_id': item.get('conversationId'), 'to': ''})
            if data.get('@odata.deltaLink'):
                return {'messages': messages, 'delta_link': data['@odata.deltaLink']}
            url = data.get('@odata.nextLink')
            if not url:
                break
        return {'messages': messages, 'delta_link': delta_link}

    def send_mail(self, access, message):
        return self.request('POST', 'https://graph.microsoft.com/v1.0/me/sendMail',
                            headers={'Authorization': 'Bearer ' + access}, json={'message': message, 'saveToSentItems': True})


# ------------------------------------------------------------------ fakes (tests + local demo only)

class FakeGoogleTransport:
    def __init__(self, identity='support@example.invalid'):
        self.identity, self.inbox, self.sent = identity, [], []
        self.history_id, self.revoked, self.watching = 100, False, False
        self._seq = 0
        self._rsa = None

    def seed(self, sender='customer@example.invalid', subject='Help', body='Please help.', message_id=None):
        self._seq += 1
        self.history_id += 1
        msg = {'id': 'g%d' % self._seq, 'threadId': 't%d' % self._seq,
               'message_id': message_id or '<seed%d@example.invalid>' % self._seq,
               'from': sender, 'from_name': '', 'subject': subject, 'body': body,
               'in_reply_to': '', 'references': '', 'to': self.identity, 'history_id': self.history_id}
        self.inbox.append(msg)
        return msg

    def exchange_code(self, code, verifier, redirect_uri, client_id, client_secret):
        if code == 'bad-code':
            raise PlatformError('Google refused the sign-in code.', 'Use Connect with Google again.', 'token_expired')
        return {'access_token': 'fake-google-access', 'refresh_token': 'fake-google-refresh',
                'expires_in': 3600, 'scope': GOOGLE_SCOPES}

    def refresh(self, refresh_token, client_id, client_secret):
        return {'access_token': 'fake-google-access-2', 'expires_in': 3600}

    def profile(self, access):
        return {'emailAddress': self.identity, 'historyId': str(self.history_id), 'messagesTotal': len(self.inbox)}

    def watch(self, access, topic):
        self.watching = True
        return {'historyId': str(self.history_id),
                'expiration': str(int((utcnow() + timedelta(days=6)).timestamp() * 1000))}

    def stop_watch(self, access):
        self.watching = False
        return {}

    def history(self, access, start_history_id):
        start = int(start_history_id or 0)
        return {'historyId': str(self.history_id),
                'message_ids': [m['id'] for m in self.inbox if m['history_id'] > start]}

    def list_recent(self, access, limit=20):
        return [m['id'] for m in self.inbox[-limit:]]

    def get_message(self, access, message_id):
        return next(m for m in self.inbox if m['id'] == message_id)

    def send(self, access, raw_b64, thread_id=None):
        raw = base64.urlsafe_b64decode(raw_b64 + '==').decode('utf-8', 'replace')
        self.sent.append({'raw': raw, 'threadId': thread_id})
        # The test message lands in the same mailbox, like a real self-send.
        subject = re.search(r'(?im)^Subject:\s*(.+)$', raw)
        self.seed(sender=self.identity, subject=subject.group(1).strip() if subject else '', body=raw)
        return {'id': 'sent%d' % len(self.sent), 'threadId': thread_id or 't-sent'}

    def revoke(self, token):
        self.revoked = True
        return {}

    def _key(self):
        if self._rsa is None:
            from cryptography.hazmat.primitives.asymmetric import rsa
            self._rsa = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        return self._rsa

    def jwks(self):
        numbers = self._key().public_key().public_numbers()
        enc = lambda n: base64.urlsafe_b64encode(n.to_bytes((n.bit_length() + 7) // 8, 'big')).rstrip(b'=').decode()
        return {'keys': [{'kid': 'fake-key', 'kty': 'RSA', 'alg': 'RS256', 'n': enc(numbers.n), 'e': enc(numbers.e)}]}

    def sign_jwt(self, audience, email='pubsub@example.invalid'):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding
        enc = lambda b: base64.urlsafe_b64encode(b).rstrip(b'=').decode()
        header = enc(json.dumps({'alg': 'RS256', 'kid': 'fake-key', 'typ': 'JWT'}).encode())
        claims = enc(json.dumps({'iss': 'https://accounts.google.com', 'aud': audience, 'email': email,
                                 'exp': int(time.time()) + 600, 'iat': int(time.time())}).encode())
        signature = self._key().sign(('%s.%s' % (header, claims)).encode(), padding.PKCS1v15(), hashes.SHA256())
        return '%s.%s.%s' % (header, claims, enc(signature))


class FakeMicrosoftTransport:
    def __init__(self, identity='support@outlook.example.invalid'):
        self.identity, self.inbox, self.sent = identity, [], []
        self.subscriptions, self._seq = {}, 0

    def seed(self, sender='customer@example.invalid', subject='Help', body='Please help.', message_id=None):
        self._seq += 1
        msg = {'id': 'm%d' % self._seq, 'message_id': message_id or '<mseed%d@example.invalid>' % self._seq,
               'from': sender, 'from_name': '', 'subject': subject, 'body': body,
               'thread_id': 'c%d' % self._seq, 'to': self.identity}
        self.inbox.append(msg)
        return msg

    def exchange_code(self, code, verifier, redirect_uri, client_id, client_secret):
        if code == 'bad-code':
            raise PlatformError('Microsoft refused the sign-in code.', 'Use Connect with Microsoft again.', 'token_expired')
        return {'access_token': 'fake-ms-access', 'refresh_token': 'fake-ms-refresh', 'expires_in': 3600}

    def refresh(self, refresh_token, client_id, client_secret):
        return {'access_token': 'fake-ms-access-2', 'expires_in': 3600}

    def me(self, access):
        return {'mail': self.identity, 'userPrincipalName': self.identity, 'id': 'fake-user'}

    def create_subscription(self, access, notification_url, client_state):
        sub = {'id': 'sub-%d' % (len(self.subscriptions) + 1),
               'expirationDateTime': _iso(utcnow() + timedelta(days=2)), 'clientState': client_state}
        self.subscriptions[sub['id']] = sub
        return sub

    def renew_subscription(self, access, subscription_id):
        self.subscriptions[subscription_id]['expirationDateTime'] = _iso(utcnow() + timedelta(days=2))
        return self.subscriptions[subscription_id]

    def delete_subscription(self, access, subscription_id):
        self.subscriptions.pop(subscription_id, None)
        return {}

    def delta(self, access, delta_link=None):
        seen = int((delta_link or 'delta:0').split(':')[-1])
        return {'messages': self.inbox[seen:], 'delta_link': 'delta:%d' % len(self.inbox)}

    def send_mail(self, access, message):
        self.sent.append(message)
        self.seed(sender=self.identity, subject=message.get('subject', ''),
                  body=(message.get('body') or {}).get('content', ''))
        return {}


class FakeForwardingTransport:
    def __init__(self):
        self.sent = []

    def send(self, from_address, to, subject, body):
        self.sent.append({'from': from_address, 'to': to, 'subject': subject, 'body': body})
        return {'provider_id': 'fwd-%d' % len(self.sent)}


def transport_for(ctx, kind):
    if kind in ctx.transports:
        return ctx.transports[kind]
    if _cfg(ctx.config, 'channel_fake_transports', False):
        fake = {'google': FakeGoogleTransport, 'microsoft': FakeMicrosoftTransport,
                'forwarding': FakeForwardingTransport}[kind]()
        ctx.transports[kind] = fake
        return fake
    if kind == 'google':
        return GoogleTransport()
    if kind == 'microsoft':
        return MicrosoftTransport(_cfg(ctx.config, 'microsoft_oauth_tenant', 'common'))
    return None


# ------------------------------------------------------------------ OAuth

def pkce_pair():
    verifier = base64.urlsafe_b64encode(_secrets.token_bytes(32)).rstrip(b'=').decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    return verifier, challenge


def oauth_configured(ctx, kind):
    return bool(_cfg(ctx.config, kind + '_oauth_client_id')) or kind in ctx.transports \
        or bool(_cfg(ctx.config, 'channel_fake_transports', False))


def build_auth_url(ctx, kind, state, challenge, redirect_uri):
    if kind == 'google':
        params = {'client_id': _cfg(ctx.config, 'google_oauth_client_id') or 'fake-client',
                  'redirect_uri': redirect_uri, 'response_type': 'code', 'scope': GOOGLE_SCOPES,
                  'access_type': 'offline', 'prompt': 'consent', 'include_granted_scopes': 'true',
                  'state': state, 'code_challenge': challenge, 'code_challenge_method': 'S256'}
        return 'https://accounts.google.com/o/oauth2/v2/auth?' + urlencode(params)
    tenant = _cfg(ctx.config, 'microsoft_oauth_tenant', 'common')
    params = {'client_id': _cfg(ctx.config, 'microsoft_oauth_client_id') or 'fake-client',
              'redirect_uri': redirect_uri, 'response_type': 'code', 'scope': MICROSOFT_SCOPES,
              'response_mode': 'query', 'state': state, 'code_challenge': challenge, 'code_challenge_method': 'S256'}
    return 'https://login.microsoftonline.com/%s/oauth2/v2.0/authorize?' % tenant + urlencode(params)


def _client(ctx, kind):
    return (_cfg(ctx.config, kind + '_oauth_client_id') or 'fake-client',
            _cfg(ctx.config, kind + '_oauth_client_secret') or 'fake-secret')


def _store_tokens(db, ctx, conn, tokens, existing=None):
    merged = dict(existing or {})
    merged.update({k: tokens[k] for k in ('access_token', 'refresh_token', 'scope') if tokens.get(k)})
    if tokens.get('expires_in'):
        merged['expires_at'] = _iso(utcnow() + timedelta(seconds=int(tokens['expires_in'])))
    platform.vault_store(db, ctx.master_key, conn['id'], merged)
    return merged


def ensure_access(db, ctx, conn):
    secrets_dict = platform.vault_read(db, ctx.master_key, conn['id']) or {}
    expires = secrets_dict.get('expires_at') or ''
    if secrets_dict.get('access_token') and expires > _iso(utcnow() + timedelta(seconds=60)):
        return secrets_dict['access_token'], secrets_dict
    if not secrets_dict.get('refresh_token'):
        raise PlatformError('This mailbox sign-in has expired.', 'Use Reconnect to sign in again.', 'token_expired')
    transport = transport_for(ctx, conn['kind'])
    client_id, client_secret = _client(ctx, conn['kind'])
    tokens = transport.refresh(secrets_dict['refresh_token'], client_id, client_secret)
    merged = _store_tokens(db, ctx, conn, tokens, secrets_dict)
    db.commit()
    return merged['access_token'], merged


def exchange_and_connect(db, ctx, kind, code, verifier, redirect_uri, group_id, actor_id,
                         connection_id=None, notification_url=''):
    transport = transport_for(ctx, kind)
    client_id, client_secret = _client(ctx, kind)
    tokens = transport.exchange_code(code, verifier, redirect_uri, client_id, client_secret)
    access = tokens['access_token']
    if kind == 'google':
        profile = transport.profile(access)
        identity, meta = profile['emailAddress'], {'history_id': str(profile.get('historyId', '')),
                                                   'messages_total': profile.get('messagesTotal'),
                                                   'last_sync_at': _iso(utcnow())}
        topic = _cfg(ctx.config, 'google_pubsub_topic')
        if topic:
            watch = transport.watch(access, topic)
            meta['watch_expiration'] = _watch_expiry(watch)
            meta['history_id'] = str(watch.get('historyId') or meta['history_id'])
            meta['watch_status'] = 'active'
            meta['live_blocker'] = None
        else:
            # No topic = no new-mail alerts. Never invent one, and the
            # card cannot go live until the watch exists (gap-fix F1).
            meta['watch_status'] = 'not_configured'
            meta['live_blocker'] = platform.WATCH_BLOCKER
    else:
        me = transport.me(access)
        identity = me.get('mail') or me.get('userPrincipalName')
        meta = {'last_sync_at': _iso(utcnow())}
    if connection_id:
        conn = platform.get_connection(db, connection_id)
        conn.update({'identity': identity, 'status': 'not_live', 'last_error': None,
                     'test': {'inbound': False, 'outbound': False, 'inbound_at': None, 'outbound_at': None}})
        conn['meta'] = {**(conn.get('meta') or {}), **meta}
        platform.save_connection(db, conn)
        platform.audit(db, conn['id'], 'reconnect', actor_id, {'kind': kind, 'identity': identity})
    else:
        conn = platform.create_connection(db, kind, identity, group_id, actor_id, meta)
    _store_tokens(db, ctx, conn, tokens)
    if kind == 'microsoft':
        client_state = _secrets.token_urlsafe(24)
        subscription = transport.create_subscription(
            access, notification_url.replace('/pending', '/' + conn['id']), client_state)
        fresh = platform.get_connection(db, conn['id'])
        fresh['meta'] = {**(fresh.get('meta') or {}), 'subscription_id': subscription['id'],
                         'subscription_expiration': subscription.get('expirationDateTime')}
        platform.save_connection(db, fresh)
        platform.vault_update(db, ctx.master_key, conn['id'], {'client_state': client_state})
        # Baseline delta so only new mail files.
        access, _ = ensure_access(db, ctx, fresh)
        baseline = transport.delta(access, None)
        fresh = platform.get_connection(db, conn['id'])
        fresh['meta'] = {**(fresh.get('meta') or {}), 'delta_link': baseline.get('delta_link')}
        platform.save_connection(db, fresh)
    if kind == 'google' and meta.get('watch_status') == 'not_configured':
        blocker = platform.WATCH_BLOCKER
        platform.record_error(db, platform.get_connection(db, conn['id']), PlatformError(
            blocker['message'], blocker['fix'], blocker['code']))
    db.commit()
    return platform.card(platform.get_connection(db, conn['id']))


def _watch_expiry(watch):
    raw = watch.get('expiration')
    if not raw:
        return None
    try:
        return _iso(datetime.fromtimestamp(int(raw) / 1000, tz=timezone.utc))
    except (TypeError, ValueError, OSError):
        return str(raw)


# ------------------------------------------------------------------ sync + send

def google_sync(db, ctx, conn, new_history_id=None):
    transport = transport_for(ctx, 'google')
    access, _ = ensure_access(db, ctx, conn)
    start = (conn.get('meta') or {}).get('history_id') or '0'
    try:
        result = transport.history(access, start)
        message_ids, history_id = result['message_ids'], str(result.get('historyId') or new_history_id or start)
    except PlatformError as error:
        if error.code not in ('provider_error', 'token_expired'):
            raise
        # History expired (Google keeps ~a week): resync from recent mail, dedupe protects us.
        message_ids = transport.list_recent(access)
        history_id = str(transport.profile(access).get('historyId') or start)
    filed = []
    for message_id in message_ids:
        msg = transport.get_message(access, message_id)
        filed.append(file_email(db, platform.get_connection(db, conn['id']), sender=msg['from'],
                                sender_name=msg.get('from_name', ''), subject=msg['subject'], body=msg['body'],
                                message_id=msg['message_id'], in_reply_to=msg.get('in_reply_to', ''),
                                references=msg.get('references', ''), to=msg.get('to', ''),
                                thread_id=msg.get('threadId')))
    fresh = platform.get_connection(db, conn['id'])
    fresh['meta'] = {**(fresh.get('meta') or {}), 'history_id': history_id, 'last_sync_at': _iso(utcnow())}
    platform.save_connection(db, fresh)
    platform.clear_error(db, platform.get_connection(db, conn['id']))
    db.commit()
    return {'filed': filed, 'history_id': history_id}


def microsoft_sync(db, ctx, conn):
    transport = transport_for(ctx, 'microsoft')
    access, _ = ensure_access(db, ctx, conn)
    result = transport.delta(access, (conn.get('meta') or {}).get('delta_link'))
    filed = [file_email(db, platform.get_connection(db, conn['id']), sender=m['from'],
                        sender_name=m.get('from_name', ''), subject=m['subject'], body=m['body'],
                        message_id=m['message_id'], to=m.get('to', ''), thread_id=m.get('thread_id'))
             for m in result['messages']]
    fresh = platform.get_connection(db, conn['id'])
    fresh['meta'] = {**(fresh.get('meta') or {}), 'delta_link': result.get('delta_link'),
                     'last_sync_at': _iso(utcnow())}
    platform.save_connection(db, fresh)
    platform.clear_error(db, platform.get_connection(db, conn['id']))
    db.commit()
    return {'filed': filed}


def _raw_email(from_address, to, subject, body, in_reply_to='', references=''):
    message = EmailMessage()
    message['From'], message['To'], message['Subject'] = from_address, to, subject
    message['Message-ID'] = make_msgid(domain=(from_address.rpartition('@')[2] or 'example.invalid'))
    if in_reply_to:
        message['In-Reply-To'] = in_reply_to
    if references:
        message['References'] = references
    message.set_content(body)
    return message


def send_reply(db, ctx, conn, to, subject, body, in_reply_to='', references='', thread_id=None):
    """Outbound reply through the connected mailbox (threading headers kept)."""
    if conn['status'] == 'disconnected':
        raise PlatformError('This connection is disconnected.', 'Use Reconnect first.', 'disconnected')
    if conn['kind'] == 'google':
        access, _ = ensure_access(db, ctx, conn)
        raw = _raw_email(conn['identity'], to, subject, body, in_reply_to, references)
        result = transport_for(ctx, 'google').send(
            access, base64.urlsafe_b64encode(raw.as_bytes()).decode(), thread_id)
        provider_id = result.get('id')
    elif conn['kind'] == 'microsoft':
        access, _ = ensure_access(db, ctx, conn)
        # Graph only accepts x- custom internetMessageHeaders; a bare
        # In-Reply-To/References header is invalid there (gap-fix F1).
        # Carry the threading ids in valid x- headers instead of sending
        # a header real Graph would reject/ignore.
        headers = []
        if in_reply_to:
            headers.append({'name': 'x-priyo-in-reply-to', 'value': in_reply_to[:255]})
        if references:
            headers.append({'name': 'x-priyo-references', 'value': references[:1000]})
        transport_for(ctx, 'microsoft').send_mail(access, {
            'subject': subject, 'body': {'contentType': 'Text', 'content': body},
            'toRecipients': [{'emailAddress': {'address': to}}],
            'internetMessageHeaders': headers})
        provider_id = None
    elif conn['kind'] == 'forwarding':
        fake = ctx.transports.get('forwarding')
        if fake is not None:
            provider_id = fake.send(conn['identity'], to, subject, body).get('provider_id')
        else:
            provider_id = _queue_legacy_send(db, conn, to, subject, body)
    else:
        raise PlatformError('Sending is not available for %s here.' % conn['kind'], code='no_send')
    platform.log_delivery(db, conn['id'], 'outbound', 'sent', 'reply to ' + to, provider_id)
    platform.touch_event(db, platform.get_connection(db, conn['id']))
    db.commit()
    return {'ok': True, 'provider_id': provider_id}


def _queue_legacy_send(db, conn, to, subject, body):
    from . import mail as core_mail
    from .models import CoreOutbox
    if core_mail.sender_account(db, conn['group_id']) is None:
        raise PlatformError('A forwarding address receives mail but cannot send by itself.',
                            'Connect Google/Microsoft for sending, or add an Advanced legacy sending mailbox.',
                            'no_sending_mailbox')
    row = CoreOutbox(request_id='channel-test:' + _secrets.token_hex(8), message_id=None, purpose='notification',
                     recipient=to, payload={'subject': subject, 'body': body}, state='queued')
    db.add(row)
    db.flush()
    return 'outbox-%d' % row.id


def _send_test(kind):
    def send(db, conn, secrets_dict, to, code, ctx):
        subject = 'Priyo Helpdesk test %s' % code
        body = ('This is a test from Priyo Helpdesk for %s. Reply to this email (keep the subject) '
                'and the connection will show as live once your reply arrives.' % conn['identity'])
        result = send_reply(db, ctx, conn, to, subject, body)
        # One immediate sync: a self-send often lands straight back.
        try:
            if kind == 'google':
                google_sync(db, ctx, platform.get_connection(db, conn['id']))
            elif kind == 'microsoft':
                microsoft_sync(db, ctx, platform.get_connection(db, conn['id']))
        except PlatformError:
            pass  # push/delta will file it when it arrives
        return result
    return send


def _disconnect(kind):
    def disconnect(db, conn, secrets_dict, ctx):
        transport = transport_for(ctx, kind)
        if kind == 'google':
            access = secrets_dict.get('access_token')
            if access:
                try:
                    transport.stop_watch(access)
                except PlatformError:
                    pass
            token = secrets_dict.get('refresh_token') or access
            if token:
                transport.revoke(token)
        elif kind == 'microsoft':
            subscription_id = (conn.get('meta') or {}).get('subscription_id')
            if subscription_id and secrets_dict.get('access_token'):
                transport.delete_subscription(secrets_dict['access_token'], subscription_id)
    return disconnect


def renew_watches(db, ctx, now=None):
    """Renew Gmail watches (7-day life) and Graph subscriptions before expiry."""
    now = now or utcnow()
    renewed = []
    for conn in platform.list_connections(db):
        if conn['status'] == 'disconnected' or conn['kind'] not in ('google', 'microsoft'):
            continue
        meta = conn.get('meta') or {}
        expiry = meta.get('watch_expiration') or meta.get('subscription_expiration') or ''
        if expiry and expiry > _iso(now + timedelta(days=1)):
            continue
        if conn['kind'] == 'google' and not _cfg(ctx.config, 'google_pubsub_topic'):
            # No topic configured: report not-configured, never call watch
            # with an invented topic (gap-fix F1).
            fresh = platform.get_connection(db, conn['id'])
            fresh['meta'] = {**(fresh.get('meta') or {}), 'watch_status': 'not_configured',
                             'live_blocker': platform.WATCH_BLOCKER}
            platform.save_connection(db, fresh)
            blocker = platform.WATCH_BLOCKER
            platform.record_error(db, platform.get_connection(db, conn['id']), PlatformError(
                blocker['message'], blocker['fix'], blocker['code']))
            continue
        try:
            access, _ = ensure_access(db, ctx, conn)
            fresh = platform.get_connection(db, conn['id'])
            if conn['kind'] == 'google':
                watch = transport_for(ctx, 'google').watch(
                    access, _cfg(ctx.config, 'google_pubsub_topic'))
                fresh['meta'] = {**(fresh.get('meta') or {}), 'watch_expiration': _watch_expiry(watch),
                                 'watch_status': 'active', 'live_blocker': None}
            else:
                sub = transport_for(ctx, 'microsoft').renew_subscription(access, meta.get('subscription_id'))
                fresh['meta'] = {**(fresh.get('meta') or {}), 'subscription_expiration': sub.get('expirationDateTime')}
            platform.save_connection(db, fresh)
            platform.clear_error(db, platform.get_connection(db, conn['id']))
            renewed.append(conn['id'])
        except PlatformError as error:
            platform.record_error(db, platform.get_connection(db, conn['id']), error)
        except Exception:  # one broken connection must not stop the others
            log.exception('channel_watch_renew_failed kind=%s', conn['kind'])
            platform.record_error(db, platform.get_connection(db, conn['id']),
                                  PlatformError('Watch renewal failed.', 'Use Reconnect, then send a test message.',
                                                'renew_failed'))
    db.commit()
    return {'renewed': renewed}


# ------------------------------------------------------------------ forwarding

def create_forwarding(db, ctx, group_id, actor_id, from_address=''):
    domain = (_cfg(ctx.config, 'channel_forwarding_domain') or '').strip().lower()
    if not domain:
        # Honest not-set-up state naming the exact env var; never present
        # a fake placeholder address as real (gap-fix F1).
        raise PlatformError(
            'Forwarding is not set up on this server yet, so no forwarding address can be generated.',
            'An administrator sets BRIDGE_CHANNEL_FORWARDING_DOMAIN to the inbound mail domain, then try again.',
            'forwarding_not_configured')
    address = 'helpdesk+%s@%s' % (_secrets.token_hex(6), domain)
    identity = (from_address or address).strip().lower()
    conn = platform.create_connection(db, 'forwarding', identity, group_id, actor_id, {
        'forwarding_address': address, 'from_address': identity,
        'guidance': ('Forward your support mailbox to this address (keep a copy in the mailbox). '
                     'Replies send from %s; make sure that domain\'s SPF record allows Priyo Helpdesk, '
                     'or connect Google/Microsoft instead for sending.' % identity)})
    signing_secret = 'fwdsec_' + _secrets.token_urlsafe(32)
    platform.vault_store(db, ctx.master_key, conn['id'], {'signing_secret': signing_secret})
    db.commit()
    return platform.card(platform.get_connection(db, conn['id'])), signing_secret


def _forwarding_verify(headers, raw, conn, secrets_dict, ctx):
    return platform.hmac_verify(secrets_dict.get('signing_secret', ''), raw,
                                headers.get('x-priyo-signature', ''))


def _forwarding_handle(db, conn, payload, ctx):
    if not isinstance(payload, dict):  # generic gateway path: never crash the filer
        raise PlatformError('The forwarding payload was not an object.', code='bad_payload')
    return file_email(db, conn, sender=payload.get('from', ''), sender_name=payload.get('from_name', ''),
                      subject=payload.get('subject', ''), body=payload.get('body', ''),
                      message_id=payload.get('message_id', ''), in_reply_to=payload.get('in_reply_to', ''),
                      references=payload.get('references', ''), to=payload.get('to', ''))


def _forwarding_send_test(db, conn, secrets_dict, to, code, ctx):
    subject = 'Priyo Helpdesk test %s' % code
    body = ('This is a test from Priyo Helpdesk. Forward or reply to %s keeping the subject, '
            'and the connection will show as live.' % (conn.get('meta') or {}).get('forwarding_address', ''))
    return send_reply(db, ctx, conn, to, subject, body)


def _forwarding_disconnect(db, conn, secrets_dict, ctx):
    return None  # vault drop in platform.disconnect kills the signing secret


# ------------------------------------------------------------------ Pub/Sub JWT

def verify_pubsub_jwt(ctx, token, audience):
    """Verify Google's Pub/Sub push JWT (RS256 against Google's JWKS)."""
    try:
        header_b64, claims_b64, signature_b64 = token.split('.')
        pad = lambda s: s + '=' * (-len(s) % 4)
        header = json.loads(base64.urlsafe_b64decode(pad(header_b64)))
        claims = json.loads(base64.urlsafe_b64decode(pad(claims_b64)))
        signature = base64.urlsafe_b64decode(pad(signature_b64))
    except (ValueError, AttributeError):
        return None
    # Shape first (sibling audit): non-object header/claims or a
    # non-numeric exp is a bad token (401), never a 500.
    if not isinstance(header, dict) or not isinstance(claims, dict):
        return None
    if header.get('alg') != 'RS256':
        return None
    if claims.get('iss') not in ('accounts.google.com', 'https://accounts.google.com'):
        return None
    try:
        expires = int(claims.get('exp', 0))
    except (TypeError, ValueError):
        return None
    if claims.get('aud') != audience or expires < int(time.time()):
        return None
    expected_email = _cfg(ctx.config, 'google_pubsub_service_account')
    if expected_email and claims.get('email') != expected_email:
        return None
    transport = transport_for(ctx, 'google')
    jwks = transport.jwks() if hasattr(transport, 'jwks') else GoogleTransport().jwks()
    key = next((k for k in jwks.get('keys', []) if k.get('kid') == header.get('kid')), None)
    if key is None:
        return None
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    numbers = rsa.RSAPublicNumbers(
        int.from_bytes(base64.urlsafe_b64decode(key['e'] + '=='), 'big'),
        int.from_bytes(base64.urlsafe_b64decode(key['n'] + '=='), 'big'))
    try:
        numbers.public_key().verify(signature, ('%s.%s' % (header_b64, claims_b64)).encode(),
                                    padding.PKCS1v15(), hashes.SHA256())
    except InvalidSignature:
        return None
    return claims


# ------------------------------------------------------------------ SPF / DKIM / DMARC

def _dns_txt(name, server='1.1.1.1'):
    """Minimal DNS TXT lookup (stdlib only). Returns [] on any failure."""
    query_id = _secrets.randbelow(65535)
    question = b''.join(bytes([len(part)]) + part.encode() for part in name.split('.')) + b'\x00'
    packet = struct.pack('>HHHHHH', query_id, 0x0100, 1, 0, 0, 0) + question + struct.pack('>HH', 16, 1)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(3)
            sock.sendto(packet, (server, 53))
            data, _ = sock.recvfrom(4096)
    except OSError:
        return []
    try:
        _, _, qd, an, _, _ = struct.unpack('>HHHHHH', data[:12])
        offset = 12
        for _ in range(qd):
            while data[offset]:
                offset += data[offset] + 1
            offset += 5
        records = []
        for _ in range(an):
            offset += 2 if data[offset] & 0xC0 == 0xC0 else 0
            if not data[offset - 2] & 0xC0 == 0xC0:
                while data[offset]:
                    offset += data[offset] + 1
                offset += 1
            rtype, _, _, rdlen = struct.unpack('>HHIH', data[offset:offset + 10])
            offset += 10
            rdata = data[offset:offset + rdlen]
            offset += rdlen
            if rtype == 16:
                text, pos = '', 0
                while pos < len(rdata):
                    length = rdata[pos]
                    text += rdata[pos + 1:pos + 1 + length].decode('utf-8', 'replace')
                    pos += 1 + length
                records.append(text)
        return records
    except (IndexError, struct.error):
        return []


def check_domain_auth(domain, resolver=None):
    resolver = resolver or _dns_txt
    domain = (domain or '').strip().lower().rpartition('@')[2] or (domain or '').strip().lower()
    spf = [r for r in resolver(domain) if r.lower().startswith('v=spf1')]
    dmarc = [r for r in resolver('_dmarc.' + domain) if r.lower().startswith('v=dmarc1')]
    dkim = []
    for selector in ('google', 'selector1', 'selector2', 'default'):
        dkim += [r for r in resolver('%s._domainkey.%s' % (selector, domain)) if 'v=dkim1' in r.lower() or 'p=' in r]
    def entry(found, ok_detail, missing_fix, weak=None):
        if weak:
            return {'status': 'weak', 'detail': weak[0], 'fix': weak[1]}
        return ({'status': 'ok', 'detail': ok_detail, 'fix': ''} if found else
                {'status': 'missing', 'detail': 'No record found.', 'fix': missing_fix})
    spf_weak = None
    if spf and ('+all' in spf[0] or '?all' in spf[0]):
        spf_weak = ('SPF ends with +all/?all, so anyone can send as this domain.',
                    'Change the end of the SPF record to -all (or ~all while testing).')
    dmarc_weak = None
    if dmarc and 'p=none' in dmarc[0].replace(' ', ''):
        dmarc_weak = ('DMARC is monitor-only (p=none).', 'Move to p=quarantine, then p=reject, once reports look clean.')
    return {
        'domain': domain,
        'spf': entry(spf, spf[0] if spf else '', 'Add a TXT record: v=spf1 include:_spf.google.com -all (adjust for your sender).', spf_weak),
        'dkim': entry(dkim, 'DKIM key published.', 'Turn on DKIM signing in Google Workspace / Microsoft 365 and publish the TXT record it gives you.'),
        'dmarc': entry(dmarc, dmarc[0] if dmarc else '', 'Add a TXT record at _dmarc.%s: v=DMARC1; p=none; rua=mailto:dmarc@%s' % (domain, domain), dmarc_weak),
    }


# ------------------------------------------------------------------ provider registration

def _google_handle(db, conn, payload, ctx):
    if not isinstance(payload, dict):
        raise PlatformError('The Pub/Sub payload was not an object.', code='bad_payload')
    return google_sync(db, ctx, conn, payload.get('historyId'))


def _microsoft_handle(db, conn, payload, ctx):
    return microsoft_sync(db, ctx, conn)


def _microsoft_verify(headers, raw, conn, secrets_dict, ctx):
    """Every notification item must carry our clientState AND our
    subscriptionId. An empty value list verifies nothing and is rejected
    (gap-fix F1: all([]) is vacuously True and filed mail)."""
    try:
        payload = json.loads(raw or b'{}')
    except ValueError:
        return False
    expected = secrets_dict.get('client_state', '')
    subscription_id = (conn.get('meta') or {}).get('subscription_id', '')
    value = payload.get('value') if isinstance(payload, dict) else None
    if not expected or not subscription_id or not isinstance(value, list) or not value:
        return False
    return all(isinstance(item, dict)
               and hmac.compare_digest(str(item.get('clientState') or ''), expected)
               and str(item.get('subscriptionId') or '') == str(subscription_id)
               for item in value)


def register_email_providers():
    platform.register_provider(Provider('google', handle=_google_handle, send_test=_send_test('google'),
                                        disconnect=_disconnect('google')))
    platform.register_provider(Provider('microsoft', verify=_microsoft_verify, handle=_microsoft_handle,
                                        send_test=_send_test('microsoft'), disconnect=_disconnect('microsoft')))
    platform.register_provider(Provider('forwarding', verify=_forwarding_verify, handle=_forwarding_handle,
                                        send_test=_forwarding_send_test, disconnect=_forwarding_disconnect))


register_email_providers()
