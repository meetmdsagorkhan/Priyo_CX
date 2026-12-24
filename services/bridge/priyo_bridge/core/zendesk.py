"""Import Zendesk history into the local core: organizations, people, tickets, comments and files.

Configured in Setup › Import (address, an agent's email and API token, which tickets, which department
each Zendesk group goes to); nothing is in code or the environment. The worker runs it a little at a time.

Rules:

* **Read-only on the Zendesk side.** The client sends GET requests only (``Zendesk.get`` refuses anything
  else) and only to the configured ``https://<name>.zendesk.com``; files only from Zendesk's own hosts.
* **No customer is contacted.** Records are written straight into the core tables: no acknowledgement,
  no assignment notice, no outbox row, no automation.
* **Never a second copy.** Every Zendesk record imported is remembered (``core_import_links``); a re-run,
  a resumed run or a catch-up updates or skips it. People are matched by email first.
* **A ticket appears whole or not at all.** A ticket and all its comments and files are written in one
  transaction; one that fails is listed with the reason and can be tried again.
* **Resumable.** The position in each Zendesk export is saved after every page; pausing, a worker restart
  or a rate limit (HTTP 429, ``Retry-After``) continues from there.
* **Catch-up.** With "keep importing changes" on, a finished import looks again every N minutes for
  tickets changed in Zendesk since (useful while Zendesk is still answering customers before the cut-over).

Zendesk agents become authors only when someone with the same email is staff here; otherwise their
comments keep their name ("Name (Zendesk)") and no account is created for them.
"""
import hashlib
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import httpx
from sqlalchemy import func, select

from ..db import utcnow
from . import config as tunables
from .models import (CoreAttachment, CoreFile, CoreGroup, CoreGroupMember, CoreImportLink, CoreImportSource, CoreMessage,
                     CoreOrganization, CoreTag, CoreTicket, CoreTicketEvent, CoreTicketTag, CoreUser, CoreUserRole)
from .reference import ROLE_CUSTOMER, SYSTEM_USER_ID
from .security import decrypt, encrypt

log = logging.getLogger('priyo.core.zendesk')

SECRET_PURPOSE = 'core.import_token'
HOST = re.compile(r'^[a-z0-9][a-z0-9-]{0,62}\.zendesk\.com$')
FILE_HOSTS = re.compile(r'(^|\.)(zendesk\.com|zdusercontent\.com|zdassets\.com)$')
EMAIL = re.compile(r'^[^@\s]{1,64}@[^@\s]{1,189}$')
PHASES = ('organizations', 'users', 'tickets')
MAX_BODY = 1_000_000
STATE = {'new': 'new', 'open': 'open', 'pending': 'pending', 'hold': 'pending', 'solved': 'closed', 'closed': 'closed'}
PRIORITY = {'low': 1, 'normal': 2, 'high': 3, 'urgent': 4}
CHANNEL = {'email': 'email', 'web': 'web', 'web_form': 'web', 'web_widget': 'web', 'chat': 'chat', 'native_messaging': 'chat',
           'voice': 'phone', 'phone': 'phone'}

http_transport = None  # tests replace this with an httpx.MockTransport


class ImportError_(Exception):
    """Base for problems talking to Zendesk."""


class AuthRefused(ImportError_):
    pass


class RateLimited(ImportError_):
    def __init__(self, seconds):
        super().__init__(f'Zendesk asked us to wait {seconds} seconds.')
        self.seconds = seconds


class Unavailable(ImportError_):
    pass


class NotFound(ImportError_):
    pass


# ------------------------------------------------------------------ settings

def zendesk_url(value):
    """https://<name>.zendesk.com from 'name', 'name.zendesk.com' or a full address; ValueError otherwise."""
    text = str(value or '').strip().lower().rstrip('/')
    if '://' not in text:
        text = 'https://' + (text if '.' in text else text + '.zendesk.com')
    parts = urlsplit(text)
    if parts.scheme != 'https' or parts.username or parts.password or parts.port or parts.path not in ('', '/') \
            or parts.query or not HOST.match(parts.hostname or ''):
        raise ValueError('Enter your Zendesk address, for example priyo.zendesk.com.')
    return f'https://{parts.hostname}'


def clean_settings(db, data, current=None):
    """Validated source settings; ValueError with a message for the person editing them."""
    out = dict(current or {})
    if 'url' in data:
        out['url'] = zendesk_url(data['url'])
    if 'email' in data:
        email = str(data['email'] or '').strip().lower()
        if not EMAIL.match(email):
            raise ValueError('Enter the email of a Zendesk agent or administrator.')
        out['email'] = email
    if 'start_date' in data:
        start = str(data['start_date'] or '').strip()
        if start:
            try:
                datetime.strptime(start, '%Y-%m-%d')
            except ValueError:
                raise ValueError('Enter the start date as YYYY-MM-DD, or leave it empty for all tickets.') from None
        out['start_date'] = start
    if 'default_group_id' in data:
        group = db.get(CoreGroup, data['default_group_id']) if type(data['default_group_id']) is int else None
        if group is None or not group.active:
            raise ValueError('Choose the department for imported tickets.')
        out['default_group_id'] = group.id
    if 'group_map' in data:
        mapping = data['group_map'] or {}
        if not isinstance(mapping, dict):
            raise ValueError('Invalid department mapping.')
        clean = {}
        for key, value in mapping.items():
            if value in (None, '', 0):
                continue
            group = db.get(CoreGroup, value) if type(value) is int else None
            if not str(key).isdigit() or group is None or not group.active:
                raise ValueError('Each Zendesk group must go to an active department.')
            clean[str(key)] = group.id
        out['group_map'] = clean
    for key in ('private_notes', 'attachments', 'follow_changes'):
        if key in data:
            if not isinstance(data[key], bool):
                raise ValueError('Choose on or off.')
            out[key] = data[key]
    if 'follow_minutes' in data:
        value = data['follow_minutes']
        if isinstance(value, bool) or not isinstance(value, int) or not 5 <= value <= 1440:
            raise ValueError('Look for changes every 5 to 1440 minutes.')
        out['follow_minutes'] = value
    out.setdefault('start_date', '')
    out.setdefault('group_map', {})
    out.setdefault('private_notes', True)
    out.setdefault('attachments', True)
    out.setdefault('follow_changes', False)
    out.setdefault('follow_minutes', 15)
    return out


def missing(source):
    s = source.settings or {}
    need = []
    if not s.get('url'):
        need.append('Zendesk address')
    if not s.get('email'):
        need.append('Sign-in email')
    if not source.secret:
        need.append('API token')
    if not s.get('default_group_id'):
        need.append('Department')
    return need


def set_token(source, key, token):
    source.secret = encrypt(key, token, SECRET_PURPOSE) if token else None


def source_json(db, source):
    def count(*conditions):
        return db.scalar(select(func.count(CoreImportLink.id)).where(CoreImportLink.source_id == source.id, *conditions)) or 0
    pending = count(CoreImportLink.kind == 'ticket', CoreImportLink.state == 'pending')
    failed = count(CoreImportLink.state == 'failed')
    started = count() > 0
    return {'id': source.id, 'kind': source.kind, 'name': source.name, 'settings': source.settings, 'has_token': bool(source.secret),
            'state': source.state, 'phase': source.phase, 'counts': source.counts or {}, 'waiting': pending,
            'failed': failed, 'started': started, 'missing': missing(source), 'last_error': source.last_error,
            'last_check': source.last_check or {},
            'next_run_at': _iso(source.next_run_at), 'started_at': _iso(source.started_at), 'finished_at': _iso(source.finished_at),
            'updated_at': _iso(source.updated_at)}


def _iso(value):
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat().replace('+00:00', 'Z')


def _time(value):
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


# ------------------------------------------------------------------ the client (GET only)

class Zendesk:
    def __init__(self, url, email, token, *, timeout=30, per_minute=60, export_per_minute=10, deadline=None):
        self.base = zendesk_url(url)
        self.host = urlsplit(self.base).hostname
        self.client = httpx.Client(base_url=self.base, auth=(email + '/token', token), timeout=timeout,
                                   transport=http_transport, follow_redirects=False, trust_env=False,
                                   headers={'Accept': 'application/json', 'User-Agent': 'Priyo Helpdesk import'})
        self.spacing = 60.0 / per_minute
        self.export_spacing = 60.0 / export_per_minute
        self.last = self.last_export = 0.0
        self.deadline = deadline
        self.requests = 0

    def close(self):
        self.client.close()

    def _wait(self, export):
        gap = self.export_spacing if export else self.spacing
        last = self.last_export if export else self.last
        delay = last + gap - time.monotonic()
        if delay > 0:
            if self.deadline is not None and time.monotonic() + delay > self.deadline:
                raise RateLimited(max(1, int(delay) + 1))  # continue next round instead of sleeping past it
            time.sleep(delay)

    def request(self, method, path, params=None):
        if method != 'GET':
            raise RuntimeError('The Zendesk import only reads; it never writes to Zendesk.')
        if path.startswith('https://'):
            parts = urlsplit(path)
            if parts.hostname != self.host:
                raise Unavailable('Zendesk returned a link to another site; it was not followed.')
        export = '/incremental/' in path
        self._wait(export)
        try:
            response = self.client.request('GET', path, params=params)
        except httpx.HTTPError as error:
            raise Unavailable(f'Zendesk could not be reached ({type(error).__name__}).') from None
        finally:
            now = time.monotonic()
            if export:
                self.last_export = now
            self.last = now
            self.requests += 1
        if response.status_code == 429:
            try:
                seconds = int(float(response.headers.get('Retry-After', '60')))
            except ValueError:
                seconds = 60
            raise RateLimited(max(1, min(seconds, 3600)))
        if response.status_code in (401, 403):
            raise AuthRefused('Zendesk refused the sign-in email or API token (HTTP %d).' % response.status_code)
        if response.status_code == 404:
            raise NotFound('Not found in Zendesk.')
        if response.status_code >= 400:
            raise Unavailable('Zendesk answered HTTP %d.' % response.status_code)
        try:
            return response.json()
        except ValueError:
            raise Unavailable('Zendesk returned something that is not JSON.') from None

    def get(self, path, params=None):
        return self.request('GET', path, params)

    def download(self, url, limit):
        """A file from Zendesk's own hosts, at most ``limit`` bytes; None if it is bigger. Sign-in only to our Zendesk."""
        parts = urlsplit(url)
        if parts.scheme != 'https' or not FILE_HOSTS.search(parts.hostname or ''):
            raise Unavailable('A file link pointed outside Zendesk; it was not downloaded.')
        self._wait(False)
        auth = self.client.auth if parts.hostname == self.host else None
        try:
            with httpx.Client(timeout=self.client.timeout, transport=http_transport, follow_redirects=False,
                              trust_env=False) as files:
                target = url
                for _ in range(4):  # follow a few redirects, only to Zendesk hosts, sign-in only to our own
                    with files.stream('GET', target, auth=auth) as response:
                        if response.status_code in (301, 302, 303, 307, 308):
                            target = response.headers.get('location', '')
                            hop = urlsplit(target)
                            if hop.scheme != 'https' or not FILE_HOSTS.search(hop.hostname or ''):
                                raise Unavailable('A file redirected outside Zendesk; it was not downloaded.')
                            auth = self.client.auth if hop.hostname == self.host else None
                            continue
                        if response.status_code != 200:
                            raise Unavailable('The file answered HTTP %d.' % response.status_code)
                        data = bytearray()
                        for chunk in response.iter_bytes():
                            data.extend(chunk)
                            if len(data) > limit:
                                return None
                        return bytes(data)
                raise Unavailable('The file redirected too often.')
        except httpx.HTTPError as error:
            raise Unavailable(f'The file could not be downloaded ({type(error).__name__}).') from None
        finally:
            self.last = time.monotonic()
            self.requests += 1


def client_for(db, source, key, deadline=None):
    s = source.settings or {}
    token = decrypt(key, source.secret, SECRET_PURPOSE)
    return Zendesk(s['url'], s['email'], token, timeout=tunables.get(db, 'delivery_timeout_seconds'),
                   per_minute=tunables.get(db, 'import_requests_per_minute'),
                   export_per_minute=tunables.get(db, 'import_export_requests_per_minute'), deadline=deadline)


def check(db, source, key):
    """Who the token belongs to, how many tickets there are, and the Zendesk groups (for the department mapping)."""
    zd = client_for(db, source, key)
    try:
        me = (zd.get('/api/v2/users/me.json') or {}).get('user') or {}
        if not me.get('id') or me.get('role') not in ('agent', 'admin'):
            raise AuthRefused('Zendesk did not accept this sign-in as an agent. Check the email and API token.')
        groups = [{'id': g.get('id'), 'name': g.get('name') or ''} for g in (zd.get('/api/v2/groups.json') or {}).get('groups') or []
                  if isinstance(g, dict) and not g.get('deleted')]
        try:
            count = ((zd.get('/api/v2/tickets/count.json') or {}).get('count') or {}).get('value')
        except ImportError_:
            count = None
        return {'ok': True, 'user': me.get('name') or '', 'role': me.get('role'), 'groups': groups, 'tickets': count,
                'checked_at': _iso(utcnow())}
    finally:
        zd.close()


# ------------------------------------------------------------------ links

def _link(db, source, kind, external_id):
    return db.scalars(select(CoreImportLink).where(CoreImportLink.source_id == source.id, CoreImportLink.kind == kind,
                                                   CoreImportLink.external_id == str(external_id))).first()


def _remember(db, source, kind, external_id, local_id, state='done', detail=None):
    link = _link(db, source, kind, external_id)
    if link is None:
        link = CoreImportLink(source_id=source.id, kind=kind, external_id=str(external_id), local_id=local_id, state=state,
                              detail=detail or {})
        db.add(link)
    else:
        link.local_id, link.state, link.detail = local_id, state, detail or {}
    link.updated_at = utcnow()
    return link


def _count(source, key, n=1):
    counts = dict(source.counts or {})
    counts[key] = counts.get(key, 0) + n
    source.counts = counts


# ------------------------------------------------------------------ organizations and people

def _organization(db, source, org):
    if not isinstance(org, dict) or not org.get('id'):
        return
    if org.get('deleted_at'):
        return
    link = _link(db, source, 'organization', org['id'])
    name = str(org.get('name') or '').strip()[:200]
    if not name:
        return
    if link is not None and link.local_id and db.get(CoreOrganization, link.local_id) is not None:
        return
    local = db.scalars(select(CoreOrganization).where(CoreOrganization.name == name)).first()
    if local is None:
        local = CoreOrganization(name=name, shared=bool(org.get('shared_tickets')), active=True)
        db.add(local)
        db.flush()
        _count(source, 'organizations')
    _remember(db, source, 'organization', org['id'], local.id, detail={'name': name})


def _staff_ids(db):
    from .directory import has_permission, permissions_of
    ids = set()
    for user_id in db.scalars(select(CoreUserRole.user_id).where(CoreUserRole.role_id != ROLE_CUSTOMER)).all():
        if has_permission(permissions_of(db, user_id), 'ticket.agent'):
            ids.add(user_id)
    return ids


def _split(name):
    parts = str(name or '').strip().split()
    if not parts:
        return '', ''
    return parts[0][:100], ' '.join(parts[1:])[:100]


def _user(db, source, user, staff=None, as_customer=False):
    """Link (and for customers, create) the person; returns the local id, or None for a Zendesk agent with no
    account here. ``as_customer``: such an agent asked for a ticket, so they get a customer record (no staff rights)."""
    if not isinstance(user, dict) or not user.get('id'):
        return None
    link = _link(db, source, 'user', user['id'])
    if link is not None and link.local_id and db.get(CoreUser, link.local_id) is not None:
        return link.local_id
    email = str(user.get('email') or '').strip().lower()
    email = email if EMAIL.match(email) and len(email) <= 254 else ''
    name = str(user.get('name') or '').strip()
    role = user.get('role') if user.get('role') in ('agent', 'admin') else None
    local = db.scalars(select(CoreUser).where(CoreUser.email == email)).first() if email else None
    if role:
        staff = staff if staff is not None else _staff_ids(db)
        if local is not None and local.id in staff:
            _remember(db, source, 'user', user['id'], local.id, detail={'name': name, 'role': role})
            return local.id
        if not as_customer:
            # No account here: keep the name for their comments; an import never creates staff accounts.
            _remember(db, source, 'user', user['id'], None, detail={'name': name, 'email': email, 'role': role})
            return None
    if local is None:
        first, last = _split(name or (email.split('@')[0] if email else 'Customer'))
        org_link = _link(db, source, 'organization', user['organization_id']) if user.get('organization_id') else None
        local = CoreUser(email=email or None, firstname=first, lastname=last, phone=str(user.get('phone') or '')[:40],
                         organization_id=org_link.local_id if org_link is not None else None,
                         active=not user.get('suspended') and user.get('active', True) is not False,
                         note=str(user.get('notes') or '')[:5000], extra={'zendesk_id': user['id']})
        db.add(local)
        db.flush()
        db.add(CoreUserRole(user_id=local.id, role_id=ROLE_CUSTOMER))
        _count(source, 'customers')
    _remember(db, source, 'user', user['id'], local.id, detail={'name': name, **({'role': role} if role else {})})
    return local.id


def _customer_for(db, source, zd, user_id, staff):
    """The local customer for a Zendesk requester; fetched from Zendesk if the people export has not reached them."""
    link = _link(db, source, 'user', user_id)
    if link is not None and link.local_id and db.get(CoreUser, link.local_id) is not None:
        return link.local_id
    try:
        user = (zd.get(f'/api/v2/users/{int(user_id)}.json') or {}).get('user')
    except NotFound:
        user = None
    if not isinstance(user, dict):
        user = {'id': user_id, 'name': f'Zendesk user {user_id}', 'role': 'end-user'}
    # A Zendesk agent with no account here who asked for a ticket gets a customer record (no staff rights).
    return _user(db, source, user, staff, as_customer=True)


# ------------------------------------------------------------------ tickets and comments

def _tags(db, ticket, names):
    have = {row for row in db.scalars(select(CoreTicketTag.tag_id).where(CoreTicketTag.ticket_id == ticket.id)).all()}
    for raw in names:
        name = str(raw or '').strip().lower()[:80]
        if not name:
            continue
        tag = db.scalars(select(CoreTag).where(CoreTag.name == name)).first()
        if tag is None:
            tag = CoreTag(name=name)
            db.add(tag)
            db.flush()
        if tag.id not in have:
            db.add(CoreTicketTag(ticket_id=ticket.id, tag_id=tag.id))
            have.add(tag.id)


def _owner(db, source, assignee_id, group_id, staff):
    if not assignee_id:
        return SYSTEM_USER_ID
    link = _link(db, source, 'user', assignee_id)
    local = link.local_id if link is not None else None
    if local and local in staff:
        member = db.get(CoreGroupMember, (group_id, local))
        if member is not None and member.access in ('change', 'full'):
            return local
    return SYSTEM_USER_ID


def _text(comment):
    from .tickets import plain_text
    from ..inbox import sanitize_html_body
    html = comment.get('html_body')
    if isinstance(html, str) and html.strip():
        body = sanitize_html_body(html)[:MAX_BODY]
        plain = comment.get('plain_body') if isinstance(comment.get('plain_body'), str) else plain_text(body, 'text/html')
        return body, 'text/html', plain[:MAX_BODY]
    body = str(comment.get('body') or comment.get('plain_body') or '')[:MAX_BODY]
    return body, 'text/plain', body


def _comments(zd, ticket_id):
    """Every comment of one Zendesk ticket, oldest first (cursor pages of 100)."""
    found, url, params = [], f'/api/v2/tickets/{ticket_id}/comments.json', {'page[size]': 100}
    for _ in range(1000):
        page = zd.get(url, params) or {}
        found.extend(c for c in page.get('comments') or [] if isinstance(c, dict))
        nxt = (page.get('links') or {}).get('next') if (page.get('meta') or {}).get('has_more') else page.get('next_page')
        if not nxt:
            break
        url, params = nxt, None
    found.sort(key=lambda c: (str(c.get('created_at') or ''), c.get('id') or 0))
    return found


def _files(db, zd, source, comment, limit_bytes, warnings):
    """Download a comment's attachments before anything is written; returns [(name, type, bytes)]."""
    if not (source.settings or {}).get('attachments', True):
        return []
    files = []
    for item in comment.get('attachments') or []:
        if not isinstance(item, dict) or not item.get('content_url'):
            continue
        name = str(item.get('file_name') or 'attachment').replace('/', '_').replace('\\', '_')[:255]
        if isinstance(item.get('size'), int) and item['size'] > limit_bytes:
            warnings.append(f'{name}: larger than the attachment limit, not copied')
            continue
        try:
            data = zd.download(item['content_url'], limit_bytes)
        except RateLimited:
            raise
        except ImportError_ as error:
            warnings.append(f'{name}: {error}')
            continue
        if data is None:
            warnings.append(f'{name}: larger than the attachment limit, not copied')
            continue
        if data:
            files.append((name, str(item.get('content_type') or 'application/octet-stream')[:127], data))
    return files


def import_ticket(db, source, zd, ticket, staff):
    """Write (or update) one Zendesk ticket with all its comments; the caller commits. Returns the local ticket id."""
    s = source.settings or {}
    zid = ticket['id']
    requester = ticket.get('requester_id') or ticket.get('submitter_id')
    if not requester:
        raise ValueError('The ticket has no requester.')
    customer_id = _customer_for(db, source, zd, requester, staff)
    customer = db.get(CoreUser, customer_id)
    group_id = (s.get('group_map') or {}).get(str(ticket.get('group_id'))) or s['default_group_id']
    if db.get(CoreGroup, group_id) is None:
        group_id = s['default_group_id']
    comments = _comments(zd, zid)
    limit_bytes = tunables.get(db, 'attachment_max_mb') * 1024 * 1024
    staged, warnings = [], []
    for comment in comments:
        if _link(db, source, 'comment', comment.get('id')) is not None:
            continue
        if not comment.get('public', True) and not s.get('private_notes', True):
            continue
        staged.append((comment, _files(db, zd, source, comment, limit_bytes, warnings)))

    link = _link(db, source, 'ticket', zid)
    local = db.get(CoreTicket, link.local_id) if link is not None and link.local_id else None
    created = _time(ticket.get('created_at')) or utcnow()
    updated = _time(ticket.get('updated_at')) or created
    state = STATE.get(ticket.get('status'), 'open')
    title = str(ticket.get('subject') or ticket.get('raw_subject') or '').strip()
    if not title:
        first = str(ticket.get('description') or '').strip().splitlines()
        title = (first[0] if first else '')[:120] or f'Zendesk ticket {zid}'
    title = title[:250]
    channel = CHANNEL.get(((ticket.get('via') or {}).get('channel') or ''), 'web')
    owner_id = _owner(db, source, ticket.get('assignee_id'), group_id, staff)
    fields = {'zendesk_id': zid, 'zendesk_status': ticket.get('status') or '',
              'zendesk_channel': (ticket.get('via') or {}).get('channel') or ''}
    if local is None:
        local = CoreTicket(number='pending-import-' + str(zid), title=title, group_id=group_id, owner_id=owner_id,
                           customer_id=customer_id, organization_id=customer.organization_id if customer else None, state=state,
                           priority=PRIORITY.get(ticket.get('priority') or 'normal', 2), channel=channel, fields=fields,
                           search_text=f'{title}\nZendesk #{zid}', created_at=created, updated_at=updated)
        db.add(local)
        db.flush()
        local.number = str(10000 + local.id)  # the same numbering as tickets made here
        db.add(CoreTicketEvent(ticket_id=local.id, actor_id=None, action='imported', field='zendesk', old_value='',
                               new_value=f'Zendesk #{zid}', created_at=created))
        _count(source, 'tickets')
    else:
        # A catch-up: Zendesk is where the ticket is being worked until the cut-over, so its status wins.
        if local.state != state and local.state != 'merged':
            db.add(CoreTicketEvent(ticket_id=local.id, actor_id=None, action='state', field='state', old_value=local.state,
                                   new_value=state))
            local.state = state
        local.title, local.priority, local.owner_id = title, PRIORITY.get(ticket.get('priority') or 'normal', 2), owner_id
        local.fields = {**(local.fields or {}), **fields}
        local.updated_at = max(_aware(local.updated_at), updated)
        _count(source, 'tickets_updated')
    if state == 'closed':
        local.closed_at = local.closed_at or updated
        local.last_close_at = updated
    _tags(db, local, ['zendesk', *(ticket.get('tags') or []), *(['urgent'] if ticket.get('priority') == 'urgent' else []),
                      *([f"zendesk-{ticket.get('status')}"] if ticket.get('status') in ('pending', 'hold') else [])])

    for comment, files in staged:
        author = comment.get('author_id')
        author_link = _link(db, source, 'user', author) if author else None
        if author_link is None and author:
            try:
                person = (zd.get(f'/api/v2/users/{int(author)}.json') or {}).get('user')
            except NotFound:
                person = None
            if isinstance(person, dict):
                _user(db, source, person, staff)
                author_link = _link(db, source, 'user', author)
        role = (author_link.detail or {}).get('role') if author_link is not None else None
        is_staff = role in ('agent', 'admin') or (author_link is not None and author_link.local_id in staff)
        internal = not comment.get('public', True)
        kind = 'note' if internal else ('reply' if is_staff else 'customer')
        author_id = author_link.local_id if author_link is not None else None
        name = (author_link.detail or {}).get('name') if author_link is not None else ''
        sender = (name + ' (Zendesk)') if is_staff and author_id is None and name else (name or '')
        body, content_type, plain = _text(comment)
        when = _time(comment.get('created_at')) or created
        via = ((comment.get('via') or {}).get('channel') or '')
        message = CoreMessage(ticket_id=local.id, kind=kind, channel='note' if internal else CHANNEL.get(via, channel),
                              author_id=author_id, subject='', body=body, content_type=content_type, body_text=plain,
                              sender=sender[:254], preferences={'imported': 'zendesk', 'zendesk_comment_id': comment.get('id')},
                              delivery='none', created_at=when)
        db.add(message)
        db.flush()
        for filename, mime, data in files:
            digest = hashlib.sha256(data).hexdigest()
            if db.get(CoreFile, digest) is None:
                db.add(CoreFile(sha256=digest, content=data, size=len(data)))
                db.flush()
            db.add(CoreAttachment(message_id=message.id, sha256=digest, filename=filename, content_type=mime, size=len(data),
                                  scan_state='pending'))
            _count(source, 'files')
        _remember(db, source, 'comment', comment.get('id'), message.id)
        _count(source, 'comments')
        local.search_text = (local.search_text + '\n' + plain)[-200_000:]
        if not internal:
            if kind == 'customer':
                local.last_contact_customer_at = when
            else:
                local.last_contact_agent_at = when
                if local.first_response_at is None and when > created:
                    local.first_response_at = when
    if warnings:
        _count(source, 'file_warnings', len(warnings))
    return local.id, warnings


def _aware(value):
    return value if value is None or value.tzinfo else value.replace(tzinfo=timezone.utc)


# ------------------------------------------------------------------ one worker round

def _start_epoch(source):
    start = (source.settings or {}).get('start_date')
    if not start:
        return 0
    return int(datetime.strptime(start, '%Y-%m-%d').replace(tzinfo=timezone.utc).timestamp())


def _created_too_early(source, ticket):
    start = (source.settings or {}).get('start_date')
    if not start:
        return False
    created = _time(ticket.get('created_at'))
    return created is not None and created < datetime.strptime(start, '%Y-%m-%d').replace(tzinfo=timezone.utc)


def _export_page(db, source, zd, phase):
    """Read the next page of one Zendesk export and stage it; returns True when that export is at its end."""
    cursors = dict(source.cursors or {})
    if phase == 'organizations':
        params = {'start_time': cursors.get('organizations_time', 0)}
        page = zd.get('/api/v2/incremental/organizations.json', params) or {}
        for org in page.get('organizations') or []:
            _organization(db, source, org)
        if page.get('end_time'):
            cursors['organizations_time'] = page['end_time']
        source.cursors = cursors
        return bool(page.get('end_of_stream')) or not page.get('organizations')
    path = '/api/v2/incremental/users/cursor.json' if phase == 'users' else '/api/v2/incremental/tickets/cursor.json'
    cursor = cursors.get(phase + '_cursor')
    params = {'cursor': cursor} if cursor else {'start_time': 0 if phase == 'users' else _start_epoch(source)}
    if phase == 'tickets':
        params['exclude_deleted'] = 'true'
    page = zd.get(path, params) or {}
    if phase == 'users':
        staff = _staff_ids(db)
        for person in page.get('users') or []:
            _user(db, source, person, staff)
    else:
        for ticket in page.get('tickets') or []:
            if not isinstance(ticket, dict) or not ticket.get('id'):
                continue
            if ticket.get('status') == 'deleted':
                continue
            if _created_too_early(source, ticket):
                _remember(db, source, 'ticket', ticket['id'], None, state='skipped', detail={'reason': 'before the start date'})
                continue
            link = _link(db, source, 'ticket', ticket['id'])
            if link is not None and link.state == 'done' and (link.detail or {}).get('updated_at') == ticket.get('updated_at'):
                continue  # unchanged since it was imported
            entry = _remember(db, source, 'ticket', ticket['id'], link.local_id if link else None, state='pending',
                              detail={'ticket': ticket})
            entry.attempts = 0
    if page.get('after_cursor'):
        cursors[phase + '_cursor'] = page['after_cursor']
    source.cursors = cursors
    return bool(page.get('end_of_stream'))


def _next_pending(db, source):
    return db.scalars(select(CoreImportLink).where(CoreImportLink.source_id == source.id, CoreImportLink.kind == 'ticket',
                                                   CoreImportLink.state == 'pending').order_by(CoreImportLink.id).limit(1)).first()


def _work(sessions, source_id, key, deadline, beat=None):
    """Import until the deadline; every step commits on its own. Returns the number of steps done."""
    steps = 0
    with sessions() as db:
        source = db.get(CoreImportSource, source_id)
        zd = client_for(db, source, key, deadline=deadline)
        max_attempts = tunables.get(db, 'import_max_attempts')
    try:
        while time.monotonic() < deadline:
            if beat is not None:
                beat()  # one large ticket can take a while; the worker's health check must still see it alive
            with sessions() as db:
                source = db.get(CoreImportSource, source_id)
                if source is None or source.state != 'running':
                    return steps
                phase = source.phase if source.phase in PHASES else 'organizations'
                if phase != 'tickets':
                    done = _export_page(db, source, zd, phase)
                    if done:
                        source.phase = PHASES[PHASES.index(phase) + 1]
                    source.updated_at = utcnow()
                    db.commit()
                    steps += 1
                    continue
                link = _next_pending(db, source)
                if link is None:
                    if (source.cursors or {}).get('tickets_end'):
                        _finish(db, source)
                        db.commit()
                        return steps
                    if _export_page(db, source, zd, 'tickets'):
                        source.cursors = {**(source.cursors or {}), 'tickets_end': True}
                    source.updated_at = utcnow()
                    db.commit()
                    steps += 1
                    continue
                ticket, link_id = (link.detail or {}).get('ticket') or {}, link.id
            # One ticket, in its own transaction: whole or not at all.
            with sessions() as db:
                source = db.get(CoreImportSource, source_id)
                link = db.get(CoreImportLink, link_id)
                try:
                    local_id, warnings = import_ticket(db, source, zd, ticket, _staff_ids(db))
                    link.local_id, link.state = local_id, 'done'
                    link.detail = {'updated_at': ticket.get('updated_at'), **({'warnings': warnings[:20]} if warnings else {})}
                    link.updated_at = utcnow()
                    source.updated_at = utcnow()
                    db.commit()
                except (RateLimited, AuthRefused, Unavailable):
                    db.rollback()
                    raise
                except Exception as error:  # bad data in one ticket: list it, go on with the next
                    db.rollback()
                    log.warning('zendesk_ticket_failed source=%s ticket=%s error=%s', source_id, ticket.get('id'), type(error).__name__)
                    link = db.get(CoreImportLink, link_id)
                    link.attempts += 1
                    if link.attempts >= max_attempts:
                        link.state = 'failed'
                        link.detail = {**(link.detail or {}), 'reason': str(error)[:300] or type(error).__name__}
                        source = db.get(CoreImportSource, source_id)
                        _count(source, 'failed')
                    db.commit()
            steps += 1
    finally:
        zd.close()
    return steps


def _finish(db, source):
    s = source.settings or {}
    source.phase = ''
    source.finished_at = utcnow()
    source.last_error = ''
    if s.get('follow_changes'):
        source.state = 'done'
        source.next_run_at = utcnow() + timedelta(minutes=s.get('follow_minutes', 15))
    else:
        source.state = 'done'
        source.next_run_at = None


def run_round(sessions, key, now=None, beat=None):
    """The worker's import step: one source, for at most the configured seconds. Returns what it did."""
    if not key:
        return {}
    now = now or utcnow()
    with sessions() as db:
        candidates = db.scalars(select(CoreImportSource).where(CoreImportSource.state.in_(('running', 'done')))
                                .order_by(CoreImportSource.id)).all()
        chosen = None
        for source in candidates:
            due = source.next_run_at is None or _aware(source.next_run_at) <= now
            locked = source.locked_until is not None and _aware(source.locked_until) > now
            if locked or not due:
                continue
            if source.state == 'done':
                if not (source.settings or {}).get('follow_changes') or source.next_run_at is None:
                    continue
                source.state, source.phase = 'running', 'organizations'  # catch-up from the saved positions
                cursors = dict(source.cursors or {})
                cursors.pop('tickets_end', None)
                source.cursors = cursors
            chosen = source
            break
        if chosen is None:
            return {}
        seconds = tunables.get(db, 'import_round_seconds')
        chosen.locked_until = now + timedelta(seconds=seconds + 120)
        chosen.next_run_at = None
        source_id = chosen.id
        db.commit()
    deadline = time.monotonic() + seconds
    outcome = {'source': source_id}
    try:
        outcome['steps'] = _work(sessions, source_id, key, deadline, beat)
        error, wait = '', None
    except RateLimited as error_:
        error, wait = '', error_.seconds
    except AuthRefused as error_:
        error, wait = str(error_), None
        with sessions() as db:
            source = db.get(CoreImportSource, source_id)
            source.state = 'failed'
            db.commit()
    except Unavailable as error_:
        error, wait = str(error_), 60
    except Exception as error_:  # never let the import stop the worker's other work
        log.exception('zendesk_round_failed source=%s', source_id)
        error, wait = f'Unexpected problem: {type(error_).__name__}. The import will try again.', 300
    with sessions() as db:
        source = db.get(CoreImportSource, source_id)
        if source is not None:
            source.locked_until = None
            if error or source.state == 'failed':
                source.last_error = error[:500]
            elif source.state == 'running':
                source.last_error = ''
            if wait is not None and source.state == 'running':
                source.next_run_at = utcnow() + timedelta(seconds=wait)
            db.commit()
    outcome['error'] = error
    return outcome


# ------------------------------------------------------------------ dry run + rollback (Wave 3)

def dry_run(db, source, key, *, max_pages=20):
    """Mapping preview with counts that reconcile, writing nothing.

    Reads the same incremental exports the import reads (GET only, bounded
    pages) and reports, per kind, how many records would be created,
    updated (already linked), skipped (deleted / before the start date)
    or left unmapped — plus the group → department mapping as it stands.
    Local state is only read; the caller must not commit anything this
    touched (it touches nothing).
    """
    settings = source.settings or {}
    group_map = settings.get('group_map') or {}
    default_group = settings.get('default_group_id')
    departments = {g.id: g.name for g in db.scalars(select(CoreGroup))}
    zd = client_for(db, source, key)
    try:
        def pages(path, params, key_name):
            cursor, seen_pages = None, 0
            while seen_pages < max_pages:
                page_params = {'cursor': cursor} if cursor else dict(params)
                page = zd.get(path, page_params) or {}
                rows = [r for r in page.get(key_name) or [] if isinstance(r, dict)]
                yield rows
                seen_pages += 1
                cursor = page.get('after_cursor')
                if page.get('end_of_stream') or not cursor:
                    return
            return

        orgs = {'seen': 0, 'create': 0, 'already': 0, 'skipped': 0}
        org_pages, start_time = [], 0
        for _ in range(max_pages):
            page = zd.get('/api/v2/incremental/organizations.json', {'start_time': start_time}) or {}
            rows = [r for r in page.get('organizations') or [] if isinstance(r, dict)]
            org_pages.append(rows)
            if page.get('end_of_stream') or not rows or not page.get('end_time'):
                break
            start_time = page['end_time']
        for rows in org_pages:
            for org in rows:
                orgs['seen'] += 1
                if org.get('deleted_at') or not str(org.get('name') or '').strip():
                    orgs['skipped'] += 1
                elif _link(db, source, 'organization', org.get('id')) is not None:
                    orgs['already'] += 1
                else:
                    orgs['create'] += 1
        users = {'seen': 0, 'customers_create': 0, 'staff_matched': 0, 'staff_unmatched': 0, 'already': 0}
        staff = _staff_ids(db)
        for rows in pages('/api/v2/incremental/users/cursor.json', {'start_time': 0}, 'users'):
            for person in rows:
                users['seen'] += 1
                if _link(db, source, 'user', person.get('id')) is not None:
                    users['already'] += 1
                elif person.get('role') in ('agent', 'admin'):
                    email = str(person.get('email') or '').strip().lower()
                    local = db.scalars(select(CoreUser).where(CoreUser.email == email)).first() if email else None
                    users['staff_matched' if local is not None and local.id in staff else 'staff_unmatched'] += 1
                else:
                    users['customers_create'] += 1
        tickets = {'seen': 0, 'create': 0, 'update': 0, 'skipped': 0, 'custom_fields': 0,
                   'by_status': {}, 'by_priority': {}}
        mapping = {}
        for rows in pages('/api/v2/incremental/tickets/cursor.json',
                          {'start_time': _start_epoch(source), 'exclude_deleted': 'true'}, 'tickets'):
            for ticket in rows:
                tickets['seen'] += 1
                status = str(ticket.get('status') or 'unknown')
                priority = str(ticket.get('priority') or 'normal')
                tickets['by_status'][status] = tickets['by_status'].get(status, 0) + 1
                tickets['by_priority'][priority] = tickets['by_priority'].get(priority, 0) + 1
                tickets['custom_fields'] += len(ticket.get('custom_fields') or [])
                gid = ticket.get('group_id')
                target = group_map.get(str(gid)) if gid is not None else None
                entry = mapping.setdefault(str(gid), {
                    'zendesk_group_id': gid, 'tickets': 0,
                    'department_id': target or default_group,
                    'department': departments.get(target or default_group),
                    'mapped': bool(target)})
                entry['tickets'] += 1
                if status == 'deleted' or _created_too_early(source, ticket):
                    tickets['skipped'] += 1
                elif _link(db, source, 'ticket', ticket.get('id')) is not None:
                    tickets['update'] += 1
                else:
                    tickets['create'] += 1
        reconciled = (
            orgs['seen'] == orgs['create'] + orgs['already'] + orgs['skipped']
            and users['seen'] == users['customers_create'] + users['staff_matched']
            + users['staff_unmatched'] + users['already']
            and tickets['seen'] == tickets['create'] + tickets['update'] + tickets['skipped'])
        return {'dry_run': True, 'writes': 0, 'reconciled': reconciled,
                'organizations': orgs, 'users': users, 'tickets': tickets,
                'group_mapping': sorted(mapping.values(), key=lambda e: -e['tickets']),
                'default_department': departments.get(default_group),
                'note': ('Nothing was written. Attachments are counted during the real import, '
                         'when each ticket\'s comments are read.')}
    finally:
        zd.close()


def rollback(db, source):
    """Remove everything this import created locally; the caller commits.

    Imported tickets go with their messages/events/tags. A customer or
    organization the import created goes only when nothing else references
    it; people matched to existing accounts are never deleted. Links and
    cursors are cleared so a fresh import can start clean. Refused while
    the import is running.
    """
    if source.state == 'running' and source.locked_until is not None:
        raise ImportError_('Pause the import before rolling it back.')
    from .models import CoreMessage, CoreTicket, CoreTicketEvent, CoreTicketTag, CoreUserRole
    links = list(db.scalars(select(CoreImportLink).where(CoreImportLink.source_id == source.id)))
    removed = {'tickets': 0, 'customers': 0, 'organizations': 0, 'links': len(links)}
    ticket_ids = [link.local_id for link in links if link.kind == 'ticket' and link.local_id]
    for ticket_id in ticket_ids:
        ticket = db.get(CoreTicket, ticket_id)
        if ticket is None:
            continue
        from sqlalchemy import delete as sa_delete
        for model in (CoreTicketTag, CoreTicketEvent, CoreMessage):
            db.execute(sa_delete(model).where(model.ticket_id == ticket_id)
                       .execution_options(synchronize_session=False))
        db.flush()
        db.delete(ticket)
        removed['tickets'] += 1
    db.flush()
    for link in links:
        if link.kind != 'user' or not link.local_id:
            continue
        user = db.get(CoreUser, link.local_id)
        if user is None or (user.extra or {}).get('zendesk_id') is None:
            continue  # matched to an existing account: never delete
        referenced = (db.scalar(select(CoreTicket.id).where(
            (CoreTicket.customer_id == user.id) | (CoreTicket.owner_id == user.id)).limit(1))
            or db.scalar(select(CoreMessage.id).where(CoreMessage.author_id == user.id).limit(1)))
        if referenced:
            continue
        from sqlalchemy import delete as sa_delete
        db.execute(sa_delete(CoreUserRole).where(CoreUserRole.user_id == user.id)
                   .execution_options(synchronize_session=False))
        db.delete(user)
        removed['customers'] += 1
    db.flush()
    for link in links:
        if link.kind != 'organization' or not link.local_id:
            continue
        org = db.get(CoreOrganization, link.local_id)
        if org is None:
            continue
        referenced = (db.scalar(select(CoreUser.id).where(CoreUser.organization_id == org.id).limit(1))
                      or db.scalar(select(CoreTicket.id).where(CoreTicket.organization_id == org.id).limit(1)))
        if referenced:
            continue
        db.delete(org)
        removed['organizations'] += 1
    for link in links:
        db.delete(link)
    source.state, source.phase, source.cursors, source.counts = 'draft', '', {}, {}
    source.next_run_at, source.locked_until, source.last_error = None, None, ''
    source.started_at = source.finished_at = None
    source.updated_at = utcnow()
    return removed


def crisp_dry_run(payload):
    """Mapping preview for a Crisp export (conversations + people), no writes.

    Crisp has no import source here yet; this previews exactly how an
    export would map (state → ticket state, visitor → customer) with
    reconciling counts, so the mapping is agreed before anything is built
    on it.
    """
    conversations = [c for c in (payload.get('conversations') or []) if isinstance(c, dict)]
    people = [p for p in (payload.get('people') or payload.get('users') or []) if isinstance(p, dict)]
    state_map = {'unresolved': 'open', 'resolved': 'closed', 'pending': 'pending'}
    by_state, visitors, skipped = {}, set(), 0
    for conversation in conversations:
        state = state_map.get(str(conversation.get('state') or '').lower())
        if state is None or not conversation.get('session_id'):
            skipped += 1
            continue
        by_state[state] = by_state.get(state, 0) + 1
        visitor = ((conversation.get('meta') or {}).get('email')
                   or (conversation.get('visitor') or {}).get('email'))
        if visitor:
            visitors.add(str(visitor).lower())
    mapped = sum(by_state.values())
    return {'dry_run': True, 'writes': 0, 'source': 'crisp',
            'conversations': {'seen': len(conversations), 'create': mapped, 'skipped': skipped,
                              'by_ticket_state': by_state},
            'people': {'seen': len(people), 'visitors_on_conversations': len(visitors)},
            'mapping': [{'crisp_state': k, 'ticket_state': v} for k, v in sorted(state_map.items())],
            'reconciled': len(conversations) == mapped + skipped,
            'note': 'Nothing was written. Crisp import itself is not switched on; this is the mapping preview.'}
