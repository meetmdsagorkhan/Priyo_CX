"""Fixed reference data of the local core, and the first-run seed.

Ids follow Zammad's defaults where Zammad had them (roles 1–3, ticket
states), so configuration that names ids (BRIDGE_MANAGER_ROLE_IDS) and
data imported from Zammad keep their meaning.
"""
from sqlalchemy import select

from .models import CoreGroup, CoreKbCategory, CoreKbLocale, CoreRole, CoreSetting, CoreUser

ROLE_ADMIN, ROLE_AGENT, ROLE_CUSTOMER, ROLE_LEAD, ROLE_VIEWER = 1, 2, 3, 4, 5
SYSTEM_USER_ID = 1
PRIORITIES = [(1, '1 low'), (2, '2 normal'), (3, '3 high'), (4, '4 urgent')]

BUILTIN_ROLES = [
    {'id': ROLE_ADMIN, 'name': 'Admin', 'permissions': ['admin', 'user_preferences', 'report', 'knowledge_base.editor']},
    {'id': ROLE_AGENT, 'name': 'Agent', 'permissions': ['ticket.agent', 'chat.agent', 'user_preferences', 'knowledge_base.reader']},
    {'id': ROLE_CUSTOMER, 'name': 'Customer', 'permissions': ['ticket.customer', 'user_preferences'], 'default_at_signup': True},
    # Lead: a working agent who is also a supervisor (manager gate via
    # admin.role) without full administrator rights (no admin.user).
    {'id': ROLE_LEAD, 'name': 'Lead', 'permissions': ['ticket.agent', 'chat.agent', 'admin.role', 'report',
                                                      'user_preferences', 'knowledge_base.reader']},
    # Viewer: read-only desk access. ticket.agent opens the desk;
    # ticket.viewer makes every write path refuse server-side
    # (native.identity, core.accounts endpoint gate, core tickets).
    {'id': ROLE_VIEWER, 'name': 'Viewer', 'permissions': ['ticket.agent', 'ticket.viewer',
                                                          'user_preferences', 'knowledge_base.reader']},
]

# (id, name) — the state type has the same id and name.
# 'pending' (8) is the plain selectable Pending status (waiting on the customer, no timer);
# 'pending reminder'/'pending close' stay the snooze states with a wake-up time.
TICKET_STATES = [(1, 'new'), (2, 'open'), (3, 'pending reminder'), (4, 'closed'), (5, 'merged'), (7, 'pending close'), (8, 'pending')]

ARTICLE_TYPES = ['email', 'sms', 'chat', 'fax', 'phone', 'twitter status', 'twitter direct-message', 'facebook feed post',
                 'facebook feed comment', 'note', 'web', 'telegram personal-message', 'facebook direct-message',
                 'whatsapp message', 'instagram direct-message', 'api message']  # append only: ids are positions

DEFAULT_SETTINGS = {
    'product_name': 'Priyo Helpdesk',
    'chat': True,
    'customer_ticket_create': True,
    'customer_ticket_create_group_ids': None,
    'user_show_password_login': True,
    'user_create_account': False,  # customer self-registration: off until an admin opens it
    'user_lost_password': True,
    # Emails the core sends by itself (Zammad's default triggers did the same). Never from an import-only mailbox.
    'email_ack_new_ticket': True,  # "we received your request" to a customer who opened a ticket by email
    'email_notify_owner': True,  # to an agent when someone else assigns them a ticket
}

DEFAULT_GROUP = 'Customer support'


def seed(db):
    """Create the system user, built-in roles, the first group and default settings. Safe to run again."""
    if db.get(CoreUser, SYSTEM_USER_ID) is None:
        # Id 1 is Zammad's system user "-": owner_id 1 means "unassigned" everywhere in the bridge.
        db.add(CoreUser(id=SYSTEM_USER_ID, email=None, firstname='-', lastname='', active=False, extra={}))
    for role in BUILTIN_ROLES:
        if db.get(CoreRole, role['id']) is None:
            db.add(CoreRole(id=role['id'], name=role['name'], permissions=role['permissions'], active=True, builtin=True,
                            default_at_signup=role.get('default_at_signup', False)))
    if db.scalar(select(CoreKbLocale.id).limit(1)) is None:
        # The help centre: English (primary) and Bangla, with one starting category.
        db.add(CoreKbLocale(id=1, code='en-us', title='Priyo Help Center', primary=True))
        db.add(CoreKbLocale(id=2, code='bn', title='প্রিয় সহায়তা কেন্দ্র', primary=False))
        db.flush()
        db.add(CoreKbCategory(id=1, position=0, titles={'1': 'General', '2': 'সাধারণ'}))
    if db.scalar(select(CoreGroup.id).limit(1)) is None:
        db.add(CoreGroup(name=DEFAULT_GROUP, active=True))
    for key, value in DEFAULT_SETTINGS.items():
        if db.get(CoreSetting, key) is None:
            db.add(CoreSetting(key=key, value={'value': value}))


def setting(db, key):
    row = db.get(CoreSetting, key)
    return row.value.get('value') if row is not None else DEFAULT_SETTINGS.get(key)
