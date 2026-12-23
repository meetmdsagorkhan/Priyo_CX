"""Settings for the website chat as an inbox (round 2.5), edited in Setup › Channels › Inbox settings.

Like a mailbox or messenger connection (``inboxes.py``) the website chat has a greeting, business hours and an
away message; outside business hours the widget says so and offers the request form instead of a chat. On top:

* **ticket_group_id** — the department each ended chat is filed in as a ticket (None = chats are not filed; an
  agent can still turn one into a ticket by hand);
* **transcript_email** — a visitor who gave an email can ask for the transcript by email;
* **followup_email** — replies the visitor left before seeing are emailed to them;
* **identity_enabled** — the website may tell the widget who the visitor is, signed with HMAC-SHA256
  (``hash = hex(HMAC(secret, identifier))``, computed on the website's server). A signed visitor is shown as
  verified; an unsigned or wrongly signed one is treated as a guest. The secret is stored encrypted and shown
  once, when it is made.

All off until an administrator turns them on. Stored in ``core_settings``; no migration.
"""
import base64
import hashlib
import hmac
import secrets

from . import inboxes
from .models import CoreGroup, CoreSetting
from .security import decrypt, encrypt

KEY = 'inbox:website:1'
SECRET_KEY = 'website_chat_identity_secret'
SECRET_PURPOSE = 'core.website_chat_identity'
EXTRA = {'ticket_group_id': None, 'transcript_email': False, 'followup_email': False, 'identity_enabled': False}
SHARED = ('greeting_enabled', 'greeting', 'hours_enabled', 'timezone', 'hours', 'away_enabled', 'away_message')
DEFAULTS = {**{k: inboxes.DEFAULTS[k] for k in SHARED}, **EXTRA}


def get(db):
    row = db.get(CoreSetting, KEY)
    stored = (row.value or {}).get('value') if row is not None else None
    out = {**DEFAULTS, 'hours': inboxes.default_hours()}
    if isinstance(stored, dict):
        out.update({k: v for k, v in stored.items() if k in DEFAULTS})
    out['identity_secret_set'] = has_secret(db)
    return out


def clean(db, given, existing):
    """The settings after applying ``given``. Raises inboxes.InboxError."""
    if not isinstance(given, dict):
        raise inboxes.InboxError('Invalid settings.')
    unknown = set(given) - set(DEFAULTS)
    if unknown:
        raise inboxes.InboxError(f'Unknown setting: {sorted(unknown)[0]}.')
    base = {k: existing[k] for k in SHARED}
    out = {**{k: existing[k] for k in EXTRA}, **inboxes.clean({k: v for k, v in given.items() if k in SHARED},
                                                                 {**inboxes.DEFAULTS, **base})}
    out = {k: out[k] for k in DEFAULTS}
    for name in ('transcript_email', 'followup_email', 'identity_enabled'):
        if name in given:
            if type(given[name]) is not bool:
                raise inboxes.InboxError(f'{name} must be on or off.')
            out[name] = given[name]
    if 'ticket_group_id' in given:
        value = given['ticket_group_id']
        if value is not None:
            group = db.get(CoreGroup, value) if type(value) is int else None
            if group is None or not group.active:
                raise inboxes.InboxError('Choose an active department for chats, or none.')
        out['ticket_group_id'] = value
    if (out['transcript_email'] or out['followup_email']) and out['ticket_group_id'] is None:
        raise inboxes.InboxError('Emails about a chat are sent from its ticket: choose a department for chats first.')
    if out['identity_enabled'] and not has_secret(db):
        raise inboxes.InboxError('Make the identity secret first, then switch signed visitors on.')
    return out


def put(db, value):
    row = db.get(CoreSetting, KEY)
    if row is None:
        db.add(CoreSetting(key=KEY, value={'value': value}))
    else:
        row.value = {'value': value}


def availability(settings, now):
    """('open', None) or ('away', away text or None) for the widget right now."""
    if inboxes.is_open(settings, now):
        return 'open', None
    text = settings.get('away_message') if settings.get('away_enabled') else None
    return 'away', (text or None)


# ------------------------------------------------------------------ signed visitors

def has_secret(db):
    row = db.get(CoreSetting, SECRET_KEY)
    return bool(row is not None and (row.value or {}).get('value'))


def make_secret(db, master_key):
    """A new identity secret, returned once (the old one stops working). Needs the core secret key."""
    if not master_key:
        raise inboxes.InboxError('The server has no BRIDGE_CORE_SECRET_KEY, so it cannot keep a secret safely.', 409)
    secret = secrets.token_hex(32)
    blob = base64.b64encode(encrypt(master_key, secret, SECRET_PURPOSE)).decode('ascii')
    row = db.get(CoreSetting, SECRET_KEY)
    if row is None:
        db.add(CoreSetting(key=SECRET_KEY, value={'value': blob}))
    else:
        row.value = {'value': blob}
    return secret


def _secret(db, master_key):
    row = db.get(CoreSetting, SECRET_KEY)
    blob = (row.value or {}).get('value') if row is not None else None
    if not blob or not master_key:
        return None
    try:
        return decrypt(master_key, base64.b64decode(blob), SECRET_PURPOSE)
    except (ValueError, TypeError):
        return None


def signature(secret, identifier):
    return hmac.new(secret.encode('utf-8'), identifier.encode('utf-8'), hashlib.sha256).hexdigest()


def verified(db, master_key, identifier, given_hash):
    """True only when signed visitors are on and ``given_hash`` is the HMAC of ``identifier``."""
    if not isinstance(identifier, str) or not isinstance(given_hash, str) or not identifier or len(identifier) > 200:
        return False
    if not get(db)['identity_enabled']:
        return False
    secret = _secret(db, master_key)
    if not secret:
        return False
    return hmac.compare_digest(signature(secret, identifier), given_hash.strip().lower())
