"""Phase 2: tickets, messages, attachments, queues and saved replies in the local core.

Answers the ticket calls of the Zammad API in Zammad's shape, so the
desk, portal, SLA, routing, reports and automation modules run
unchanged. Rules kept from Zammad and from Priyo's own boundaries:

* agents see tickets of departments they can read and change tickets of
  departments where they have change or full access; customers see and
  answer only their own tickets (and their organisation's, if shared);
* a private note (``internal: true``) is never shown to a customer and
  never sent anywhere;
* an outgoing email is recorded as queued in the outbox, never as
  delivered: only the mail worker (Phase 3) can move it on, and an
  ambiguous send is never retried automatically;
* every change is one database transaction with the ticket row locked,
  so two agents cannot silently overwrite each other (the PRD's open
  "native ticket-update race" is closed here: there is no second system).
"""
import base64
import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

import httpx
from sqlalchemy import and_, func, or_, select, update

from ..db import utcnow
from .accounts import _id, endpoint
from .directory import DirectoryError, has_permission, page_args, permissions_of, user_groups
from .models import (CoreAttachment, CoreFile, CoreGroup, CoreGroupMember, CoreMessage, CoreOrganization, CoreOutbox,
                     CoreTextModule, CoreTicket, CoreTicketEvent, CoreUser, CoreTag, CoreTicketTag)
from .reference import ARTICLE_TYPES, PRIORITIES, SYSTEM_USER_ID, TICKET_STATES, setting

STATE_NAME = dict(TICKET_STATES)
STATE_ID = {name: id for id, name in TICKET_STATES}
PRIORITY_NAME = dict(PRIORITIES)
TYPE_ID = {name: i for i, name in enumerate(ARTICLE_TYPES, 1)}
SENDERS = ('Customer', 'Agent', 'System')
SORTABLE = {'created_at', 'updated_at', 'id', 'number', 'title', 'priority_id', 'state_id', 'close_at', 'last_close_at'}
SORT_COLUMN = {'close_at': 'closed_at'}
MAX_PAGE = 500
CONDITION = re.compile(r'^condition\[ticket\.([a-z_]+)\]\[value\]\[\]$')
CONDITION_FIELDS = {'state_id', 'group_id', 'customer_id', 'owner_id', 'priority_id', 'id', 'organization_id', 'create_article_type_id'}


def _aware(value):
    return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value


class _Text(HTMLParser):
    """HTML to display text, keeping paragraph breaks and list structure.

    Numbered items keep their numbers and bullets keep a bullet, so the
    timeline (which renders this text with preserved line breaks) shows
    the list the author wrote, in Bangla or English alike.
    """

    def __init__(self):
        super().__init__()
        self.parts, self.skip, self.lists = [], 0, []  # lists: [kind, counter] stack

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.skip += 1
        elif tag in ('ol', 'ul'):
            self.lists.append([tag, 0])
            self.parts.append('\n')
        elif tag == 'li':
            self.parts.append('\n')
            if self.lists and self.lists[-1][0] == 'ol':
                self.lists[-1][1] += 1
                self.parts.append(f"{self.lists[-1][1]}. ")
            elif self.lists:
                self.parts.append('• ')
        elif tag in ('br', 'blockquote'):
            self.parts.append('\n')
        elif tag in ('p', 'div'):
            self.parts.append('\n\n')

    def handle_endtag(self, tag):
        if tag in ('script', 'style') and self.skip:
            self.skip -= 1
        elif tag in ('ol', 'ul') and self.lists:
            self.lists.pop()
            self.parts.append('\n')
        elif tag in ('p', 'div', 'blockquote'):
            self.parts.append('\n\n')

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def plain_text(body, content_type):
    if 'html' not in (content_type or ''):
        return body or ''
    parser = _Text()
    parser.feed(body or '')
    return re.sub(r'\n{3,}', '\n\n', ''.join(parser.parts)).strip()


# ------------------------------------------------------------------ access

def _is_agent(ctx):
    return has_permission(ctx.permissions, 'ticket.agent')


def _rights(ctx):
    if not hasattr(ctx, '_rights'):
        ctx._rights = {int(k): set(v) for k, v in user_groups(ctx.db, [ctx.user.id])[ctx.user.id].items()}
    return ctx._rights


def _readable_groups(ctx):
    return [gid for gid, rights in _rights(ctx).items() if rights & {'read', 'change', 'full'}]


def _can_change(ctx, group_id):
    if 'ticket.viewer' in ctx.permissions and 'admin' not in ctx.permissions:
        return False  # Viewer role: read-only whatever the department access says
    return bool(_rights(ctx).get(group_id, set()) & {'change', 'full'})


def _customer_scope(ctx):
    """Tickets a customer may see: their own, plus their organisation's when it is shared."""
    clauses = [CoreTicket.customer_id == ctx.user.id]
    if ctx.user.organization_id:
        org = ctx.db.get(CoreOrganization, ctx.user.organization_id)
        if org is not None and org.shared:
            clauses.append(CoreTicket.organization_id == org.id)
    return or_(*clauses)


def _visible(ctx, ticket):
    if _is_agent(ctx):
        return ticket.group_id in _readable_groups(ctx)
    if has_permission(ctx.permissions, 'ticket.customer'):
        if ticket.customer_id == ctx.user.id:
            return True
        if ctx.user.organization_id and ticket.organization_id == ctx.user.organization_id:
            org = ctx.db.get(CoreOrganization, ctx.user.organization_id)
            return bool(org and org.shared)
    return False


def _ticket_or_error(ctx, ticket_id, *, write=False, lock=False):
    statement = select(CoreTicket).where(CoreTicket.id == ticket_id)
    if lock and ctx.db.bind.dialect.name == 'postgresql':
        statement = statement.with_for_update()
    ticket = ctx.db.scalar(statement)
    if ticket is None or ticket.deleted_at is not None:
        raise DirectoryError(404, 'Not found')
    if not _visible(ctx, ticket):
        raise DirectoryError(403, 'Not authorized')
    if write and _is_agent(ctx) and not _can_change(ctx, ticket.group_id):
        raise DirectoryError(403, 'Not authorized')
    return ticket


# ------------------------------------------------------------------ shapes

def _names(ctx, user_ids):
    ids = {i for i in user_ids if i}
    rows = ctx.db.execute(select(CoreUser.id, CoreUser.firstname, CoreUser.lastname, CoreUser.email).where(CoreUser.id.in_(ids))).all() if ids else []
    return {row.id: (' '.join(p for p in (row.firstname, row.lastname) if p) or row.email or '-') for row in rows}


def tickets_json(ctx, tickets):
    """Zammad's expanded ticket shape, with one query per lookup table for the whole page."""
    if not tickets:
        return []
    groups = {g.id: g.name for g in ctx.db.scalars(select(CoreGroup).where(CoreGroup.id.in_({t.group_id for t in tickets})))}
    names = _names(ctx, {t.owner_id for t in tickets} | {t.customer_id for t in tickets})
    counts = dict(ctx.db.execute(select(CoreMessage.ticket_id, func.count()).where(CoreMessage.ticket_id.in_([t.id for t in tickets]))
                                 .group_by(CoreMessage.ticket_id)).all())
    rows = []
    for t in tickets:
        state = t.state
        row = {**(t.fields or {}),
               'id': t.id, 'number': t.number, 'title': t.title, 'group_id': t.group_id, 'group': groups.get(t.group_id),
               'owner_id': t.owner_id, 'owner': names.get(t.owner_id, '-') if t.owner_id != SYSTEM_USER_ID else '-',
               'customer_id': t.customer_id, 'customer': names.get(t.customer_id), 'organization_id': t.organization_id,
               'state_id': STATE_ID[state], 'state': state, 'state_type': state,
               'priority_id': t.priority, 'priority': PRIORITY_NAME[t.priority],
               'create_article_type_id': TYPE_ID.get(t.channel), 'create_article_type': t.channel,
               'article_count': counts.get(t.id, 0), 'pending_time': t.pending_until, 'escalation_at': t.escalation_at,
               'first_response_at': t.first_response_at, 'close_at': t.closed_at, 'last_close_at': t.last_close_at,
               'last_contact_at': max(filter(None, (_aware(t.last_contact_customer_at), _aware(t.last_contact_agent_at))), default=None),
               'last_contact_customer_at': t.last_contact_customer_at, 'last_contact_agent_at': t.last_contact_agent_at,
               'merged_into_id': t.merged_into_id, 'deleted_at': t.deleted_at,
               'created_at': t.created_at, 'updated_at': t.updated_at}
        rows.append(row)
    return rows


def _sender(message):
    if message.kind == 'customer':
        return 'Customer'
    if message.kind == 'system' or (message.kind == 'note' and message.author_id is None):
        return 'System'
    return 'Agent'


def messages_json(ctx, messages):
    files = {}
    if messages:
        for a in ctx.db.scalars(select(CoreAttachment).where(CoreAttachment.message_id.in_([m.id for m in messages])).order_by(CoreAttachment.id)):
            files.setdefault(a.message_id, []).append({'id': a.id, 'filename': a.filename, 'size': a.size,
                                                       'preferences': {'Content-Type': a.content_type}})
    return [{'id': m.id, 'ticket_id': m.ticket_id, 'type': m.channel, 'type_id': TYPE_ID.get(m.channel), 'sender': _sender(m),
             'internal': m.kind == 'note', 'from': m.sender, 'to': m.to, 'cc': m.cc, 'subject': m.subject, 'body': m.body,
             'content_type': m.content_type, 'message_id': m.mail_message_id, 'in_reply_to': m.in_reply_to,
             'preferences': dict(m.preferences or {}), 'created_by_id': m.author_id or SYSTEM_USER_ID,
             'created_at': m.created_at, 'updated_at': m.created_at, 'attachments': files.get(m.id, []),
             'merged_from': (m.preferences or {}).get('merged_from')}
            for m in messages]


# ------------------------------------------------------------------ search

_TOKEN = re.compile(r'([a-z_.]+):(\[[^\]]*\]|"[^"]*"|\S+)|"([^"]+)"|(\S+)')


def _when(text):
    text = text.strip()
    if text in ('*', ''):
        return None
    if text.startswith('now'):
        match = re.fullmatch(r'now(?:([+-])(\d+)([dhm]))?', text)
        if not match:
            raise DirectoryError(422, 'Invalid date in search.')
        delta = timedelta(**{{'d': 'days', 'h': 'hours', 'm': 'minutes'}[match[3]]: int(match[2])}) if match[2] else timedelta()
        return utcnow() + (delta if match[1] == '+' else -delta)
    try:
        value = datetime.fromisoformat(text.replace('Z', '+00:00'))
    except ValueError:
        raise DirectoryError(422, 'Invalid date in search.') from None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _date_range(column, raw):
    low, _, high = raw.strip('[]').partition(' TO ')
    clauses = []
    if (start := _when(low)) is not None:
        clauses.append(column >= start)
    if (end := _when(high)) is not None:
        # A date-only upper bound includes that whole day, like Elasticsearch.
        clauses.append(column < end + timedelta(days=1) if len(high.strip()) == 10 else column <= end)
    return and_(*clauses) if clauses else None


def _query_clauses(text):
    """The small part of Zammad's search syntax the bridge uses, plus free text."""
    clauses = []
    for field, value, phrase, word in _TOKEN.findall(text or ''):
        if word in ('*', 'AND', 'OR', '&&', '||') and not field:
            continue
        if field:
            value = value.strip('"')
            if field in ('created_at', 'updated_at', 'close_at', 'last_close_at', 'pending_time', 'escalation_at'):
                column = getattr(CoreTicket, {'close_at': 'closed_at', 'pending_time': 'pending_until'}.get(field, field))
                clause = _date_range(column, value) if value.startswith('[') else None
                if clause is not None:
                    clauses.append(clause)
                continue
            if field in ('state', 'state.name', 'state_type', 'state_type.name'):
                wanted = {'open': ['new', 'open'], 'pending': ['pending', 'pending reminder', 'pending close']}.get(value, [value])
                clauses.append(CoreTicket.state.in_(wanted))
                continue
            if field in ('owner_id', 'customer_id', 'group_id', 'priority_id', 'id', 'organization_id') and value.isdigit():
                clauses.append(getattr(CoreTicket, 'priority' if field == 'priority_id' else field) == int(value))
                continue
            if field == 'number':
                clauses.append(CoreTicket.number == value)
                continue
            if field in ('tag', 'tags'):  # round 2.3: labels kept in core_ticket_tags
                clauses.append(CoreTicket.id.in_(select(CoreTicketTag.ticket_id).join(CoreTag, CoreTag.id == CoreTicketTag.tag_id)
                                                 .where(CoreTag.name == value.casefold())))
                continue
            word = value  # an unknown field searches its value as text
        term = (phrase or word).casefold()
        if not term:
            continue
        # D-T8: %/_/\ in the query are literal text, never wildcards
        # (desk and portal search share this path).
        from ..like_escape import like_contains
        like = like_contains(term)
        clauses.append(or_(func.lower(CoreTicket.title).like(like, escape='\\'),
                           CoreTicket.number == term,
                           func.lower(CoreTicket.search_text).like(like, escape='\\'),
                           CoreTicket.customer_id.in_(select(CoreUser.id).where(or_(
                               func.lower(CoreUser.firstname).like(like, escape='\\'),
                               func.lower(CoreUser.lastname).like(like, escape='\\'),
                               func.lower(CoreUser.email).like(like, escape='\\'))))))
    return clauses


def search(ctx, query, *, with_text):
    statement = select(CoreTicket).where(CoreTicket.deleted_at.is_(None))  # recycle bin is not a queue
    if _is_agent(ctx):
        statement = statement.where(CoreTicket.group_id.in_(_readable_groups(ctx) or [-1]))
    else:
        statement = statement.where(_customer_scope(ctx))
    statement = statement.where(CoreTicket.state != 'merged') if not any(
        CONDITION.match(k) and CONDITION.match(k)[1] == 'state_id' for k in query.params.keys()) else statement
    for key in set(query.params.keys()):
        match = CONDITION.match(key)
        if not match or match[1] not in CONDITION_FIELDS:
            continue
        values = query.getlist(key)
        if match[1] == 'create_article_type_id':
            channels = [ARTICLE_TYPES[int(v) - 1] for v in values if str(v).isdigit() and 0 < int(v) <= len(ARTICLE_TYPES)]
            statement = statement.where(CoreTicket.channel.in_(channels or ['-']))
        elif match[1] == 'state_id':
            statement = statement.where(CoreTicket.state.in_([STATE_NAME[int(v)] for v in values if str(v).isdigit() and int(v) in STATE_NAME] or ['-']))
        else:
            column = CoreTicket.priority if match[1] == 'priority_id' else getattr(CoreTicket, match[1])
            statement = statement.where(column.in_([int(v) for v in values if str(v).isdigit()] or [-1]))
    if with_text:
        for clause in _query_clauses(query.get('query')):
            statement = statement.where(clause)
    if query.get('only_total_count') == 'true':
        return {'total_count': ctx.db.scalar(select(func.count()).select_from(statement.subquery()))}
    sort = query.get('sort_by') or 'updated_at'
    column = getattr(CoreTicket, SORT_COLUMN.get(sort, 'priority' if sort == 'priority_id' else sort)) if sort in SORTABLE else CoreTicket.updated_at
    descending = (query.get('order_by') or 'desc') != 'asc'
    order = [column.desc(), CoreTicket.id.desc()] if descending else [column.asc(), CoreTicket.id.asc()]
    if query.get('limit') and not query.get('per_page'):
        page, per_page = 1, min(MAX_PAGE, max(1, int(query.get('limit')) if str(query.get('limit')).isdigit() else 50))
    else:
        page, per_page = page_args(query, default=50, limit=MAX_PAGE)
    rows = list(ctx.db.scalars(statement.order_by(*order).offset((page - 1) * per_page).limit(per_page)))
    return tickets_json(ctx, rows)


@endpoint('GET', '/api/v1/tickets/search')
def tickets_search(ctx, path):
    return 200, search(ctx, ctx.query, with_text=True)


@endpoint('GET', '/api/v1/tickets')
def tickets_list(ctx, path):
    return 200, search(ctx, ctx.query, with_text=False)


@endpoint('GET', '/api/v1/tickets/{id}')
def ticket_get(ctx, path):
    return 200, tickets_json(ctx, [_ticket_or_error(ctx, _id(path))])[0]


HISTORY_ATTRIBUTE = {'group_id': 'group', 'owner_id': 'owner', 'priority_id': 'priority', 'customer_id': 'customer'}
MAX_HISTORY = 500


@endpoint('GET', '/api/v1/ticket_history/{id}', agent=True)
def ticket_history(ctx, path):
    """The ticket's change log in Zammad's ticket_history shape (newest last), for agents who can read the ticket.

    Names are resolved here (department, owner, customer, priority), with the raw ids kept in id_from/id_to.
    A message entry says only what kind of message was added, never its text."""
    ticket = _ticket_or_error(ctx, _id(path))
    events = list(ctx.db.scalars(select(CoreTicketEvent).where(CoreTicketEvent.ticket_id == ticket.id)
                                 .order_by(CoreTicketEvent.id.desc()).limit(MAX_HISTORY)))[::-1]
    def ids(field):
        return {int(v) for e in events if e.field == field for v in (e.old_value, e.new_value) if v.isdigit()}
    people = _names(ctx, ids('owner_id') | ids('customer_id') | {e.actor_id for e in events})
    group_ids = ids('group_id')
    groups = {g.id: g.name for g in ctx.db.scalars(select(CoreGroup).where(CoreGroup.id.in_(group_ids)))} if group_ids else {}
    def shown(field, value):
        if not value.isdigit():
            return value
        number = int(value)
        if field == 'owner_id':
            return '-' if number == SYSTEM_USER_ID else people.get(number, f'#{number}')
        if field == 'customer_id':
            return people.get(number, f'#{number}')
        if field == 'group_id':
            return groups.get(number, f'#{number}')
        if field == 'priority_id':
            return PRIORITY_NAME.get(number, value)
        return value
    history = []
    for e in events:
        row = {'id': e.id, 'o_id': ticket.id, 'object': 'Ticket', 'created_by_id': e.actor_id or SYSTEM_USER_ID,
               'created_at': e.created_at, 'type': e.action, 'attribute': None, 'value_from': None, 'value_to': None}
        if e.action == 'update':
            row.update(type='updated', attribute=HISTORY_ATTRIBUTE.get(e.field, e.field),
                       value_from=shown(e.field, e.old_value), value_to=shown(e.field, e.new_value))
            if e.field in HISTORY_ATTRIBUTE:
                row.update(id_from=int(e.old_value) if e.old_value.isdigit() else None,
                           id_to=int(e.new_value) if e.new_value.isdigit() else None)
        elif e.action == 'state':
            row.update(type='updated', attribute='state', value_from=e.old_value, value_to=e.new_value)
        elif e.action == 'merged':
            into = ctx.db.get(CoreTicket, int(e.new_value)) if e.new_value.isdigit() else None
            row.update(type='merged_into', id_to=int(e.new_value) if e.new_value.isdigit() else None,
                       value_to=into.number if into is not None else e.new_value)
        elif e.action in ('message', 'delivery'):
            row.update(object='Ticket::Article', type='created' if e.action == 'message' else 'delivery',
                       value_to=e.new_value)
        else:  # created, imported
            row.update(value_to=e.new_value)
        history.append(row)
    users = {i: {'id': i, 'name': n} for i, n in people.items() if i in {e.actor_id for e in events}}
    return 200, {'history': history, 'assets': {'User': users}}


# ------------------------------------------------------------------ writes

def _event(ctx, ticket, action, field='', old='', new=''):
    ctx.db.add(CoreTicketEvent(ticket_id=ticket.id, actor_id=ctx.user.id, action=action, field=field,
                               old_value='' if old is None else str(old), new_value='' if new is None else str(new)))


def _group(ctx, group_id):
    group = ctx.db.get(CoreGroup, group_id) if type(group_id) is int else None
    if group is None or not group.active:
        raise DirectoryError(422, 'Unknown or inactive department.')
    return group


def _eligible_owner(ctx, owner_id, group_id):
    if owner_id in (None, SYSTEM_USER_ID):
        return SYSTEM_USER_ID
    if type(owner_id) is not int:
        raise DirectoryError(422, 'Invalid owner.')
    owner = ctx.db.get(CoreUser, owner_id)
    member = ctx.db.get(CoreGroupMember, (group_id, owner_id))
    if owner is None or not owner.active or member is None or member.access not in ('change', 'full') \
            or not has_permission(permissions_of(ctx.db, owner_id), 'ticket.agent'):
        raise DirectoryError(422, 'This person cannot own tickets in this department.')
    return owner_id


def _state(data):
    if 'state_id' in data:
        if data['state_id'] not in STATE_NAME:
            raise DirectoryError(422, 'Unknown state.')
        return STATE_NAME[data['state_id']]
    if 'state' in data:
        if data['state'] not in STATE_ID:
            raise DirectoryError(422, 'Unknown state.')
        return data['state']
    return None


def _set_state(ctx, ticket, state, data):
    if state == ticket.state:
        return
    if state == 'merged':
        raise DirectoryError(422, 'Use ticket merge to merge tickets.')
    _event(ctx, ticket, 'state', 'state', ticket.state, state)
    ticket.state = state
    now = utcnow()
    if state == 'closed':
        ticket.closed_at = ticket.closed_at or now
        ticket.last_close_at = now
    if state in ('pending reminder', 'pending close'):
        pending = data.get('pending_time')
        if pending is not None:
            ticket.pending_until = _when(str(pending))
    else:  # plain 'pending' is a status, not a snooze: no wake-up time
        ticket.pending_until = None


def mark_merged(db, ticket_id, into_id, actor_id):
    """Put a ticket in the merged state (only ticket merge does this; a plain update refuses it). Returns the old state."""
    ticket = db.get(CoreTicket, ticket_id)
    if ticket is None:
        raise DirectoryError(404, 'Ticket not found.')
    if ticket.state == 'merged':
        raise DirectoryError(409, 'This ticket was already merged.')
    old = ticket.state
    now = utcnow()
    db.add(CoreTicketEvent(ticket_id=ticket.id, actor_id=actor_id, action='state', field='state', old_value=old,
                           new_value='merged'))
    db.add(CoreTicketEvent(ticket_id=ticket.id, actor_id=actor_id, action='merged', field='ticket_id', old_value='',
                           new_value=str(into_id)))
    ticket.state = 'merged'
    ticket.merged_into_id = into_id
    ticket.pending_until = None
    ticket.closed_at = ticket.closed_at or now
    ticket.last_close_at = now
    ticket.updated_at = now
    return old


def carry_merged_messages(db, source_id, survivor_id, actor_id):
    """Copy the merged ticket's conversation onto the survivor (D50).

    Authorship, kind (private stays private), channel, body and the
    original time are preserved; each copy records where it came from
    in ``preferences.merged_from``. The originals stay on the merged
    ticket, which remains readable through its link. Attachments are
    copied as new rows over the same stored files. Returns how many
    messages were carried. Safe to call once per merge: a ticket can
    only be merged once (``mark_merged`` refuses a second merge).
    """
    source = db.get(CoreTicket, source_id)
    survivor = db.get(CoreTicket, survivor_id)
    if source is None or survivor is None:
        raise DirectoryError(404, 'Ticket not found.')
    messages = list(db.scalars(select(CoreMessage).where(CoreMessage.ticket_id == source_id)
                               .order_by(CoreMessage.created_at, CoreMessage.id)))
    carried = 0
    for message in messages:
        preferences = dict(message.preferences or {})
        preferences['merged_from'] = {'ticket_id': source.id, 'number': source.number,
                                      'message_id': message.id}
        copy = CoreMessage(
            ticket_id=survivor_id, kind=message.kind, channel=message.channel,
            author_id=message.author_id, subject=message.subject, body=message.body,
            content_type=message.content_type, body_text=message.body_text,
            sender=message.sender, to=message.to, cc=message.cc, bcc=message.bcc,
            preferences=preferences, delivery='none', in_reply_to=message.in_reply_to,
            created_at=message.created_at)
        db.add(copy)
        db.flush()
        for attachment in db.scalars(select(CoreAttachment)
                                     .where(CoreAttachment.message_id == message.id)):
            db.add(CoreAttachment(message_id=copy.id, sha256=attachment.sha256,
                                  filename=attachment.filename,
                                  content_type=attachment.content_type, size=attachment.size,
                                  scan_state=attachment.scan_state))
        carried += 1
    if carried:
        survivor.search_text = (survivor.search_text + '\n' + source.search_text)[-200_000:]
    survivor.updated_at = utcnow()
    db.add(CoreTicketEvent(ticket_id=survivor_id, actor_id=actor_id, action='merged_from',
                           field='ticket_id', old_value=str(source_id),
                           new_value=f'{carried} messages'))
    return carried


def soft_delete_ticket(db, ticket_id, actor_id):
    """Move a ticket to the recycle bin (D51). Nothing is destroyed."""
    ticket = db.get(CoreTicket, ticket_id)
    if ticket is None or ticket.deleted_at is not None:
        raise DirectoryError(404, 'Ticket not found.')
    ticket.deleted_at = utcnow()
    ticket.deleted_by_id = actor_id
    ticket.updated_at = ticket.deleted_at
    db.add(CoreTicketEvent(ticket_id=ticket.id, actor_id=actor_id, action='deleted',
                           field='state', old_value=ticket.state, new_value='recycle bin'))
    return ticket


def restore_ticket(db, ticket_id, actor_id):
    ticket = db.get(CoreTicket, ticket_id)
    if ticket is None or ticket.deleted_at is None:
        raise DirectoryError(404, 'This ticket is not in the recycle bin.')
    ticket.deleted_at = None
    ticket.deleted_by_id = None
    ticket.updated_at = utcnow()
    db.add(CoreTicketEvent(ticket_id=ticket.id, actor_id=actor_id, action='restored',
                           field='state', old_value='recycle bin', new_value=ticket.state))
    return ticket


def purge_ticket(db, ticket_id):
    """Hard-delete a ticket. Only ever from the recycle bin."""
    ticket = db.get(CoreTicket, ticket_id)
    if ticket is None:
        raise DirectoryError(404, 'Ticket not found.')
    if ticket.deleted_at is None:
        raise DirectoryError(409, 'Move the ticket to the recycle bin first; only binned tickets can be deleted for good.')
    message_ids = select(CoreMessage.id).where(CoreMessage.ticket_id == ticket.id).scalar_subquery()
    db.execute(update(CoreOutbox).where(CoreOutbox.message_id.in_(message_ids)).values(message_id=None))
    # Tickets merged into this one keep their history; only the pointer goes.
    db.execute(update(CoreTicket).where(CoreTicket.merged_into_id == ticket.id).values(merged_into_id=None))
    db.delete(ticket)


def _store_file(ctx, attachment):
    if not isinstance(attachment, dict) or not isinstance(attachment.get('filename'), str) or not isinstance(attachment.get('data'), str):
        raise DirectoryError(422, 'Invalid attachment.')
    try:
        content = base64.b64decode(attachment['data'], validate=True)
    except ValueError:
        raise DirectoryError(422, 'An attachment could not be read.') from None
    from .config import get as config_get
    limit_mb = config_get(ctx.db, 'attachment_max_mb')
    if not content or len(content) > limit_mb * 1024 * 1024:
        raise DirectoryError(413, f'Attachments must be nonempty and at most {limit_mb} MB each.')
    digest = hashlib.sha256(content).hexdigest()
    if ctx.db.get(CoreFile, digest) is None:
        ctx.db.add(CoreFile(sha256=digest, content=content, size=len(content)))
        ctx.db.flush()
    name = attachment['filename'].replace('/', '_').replace('\\', '_')[:255] or 'attachment'
    mime = str(attachment.get('mime-type') or attachment.get('mime_type') or 'application/octet-stream')[:127]
    return digest, name, mime, len(content)


def add_message(ctx, ticket, data, *, first=False):
    """One article on a ticket; returns the message. Private notes never reach the outbox."""
    if not isinstance(data, dict):
        raise DirectoryError(422, 'Invalid message.')
    customer_session = not _is_agent(ctx)
    channel = data.get('type') or ('web' if customer_session else 'note')
    if channel not in TYPE_ID:
        raise DirectoryError(422, 'Unknown message type.')
    internal = data.get('internal')
    sender = data.get('sender') or ('Customer' if customer_session else 'Agent')
    if customer_session:
        # A customer can only write public web messages as themselves, whatever the request says.
        channel, internal, sender = 'web', False, 'Customer'
    if sender not in SENDERS:
        raise DirectoryError(422, 'Unknown sender.')
    internal = True if internal is None and channel == 'note' else bool(internal)
    kind = 'note' if internal else {'Customer': 'customer', 'Agent': 'reply', 'System': 'system'}[sender]
    body = data.get('body') or ''
    content_type = data.get('content_type') or 'text/plain'
    if not isinstance(body, str) or len(body) > 1_000_000 or content_type not in ('text/plain', 'text/html'):
        raise DirectoryError(422, 'Invalid message body.')
    def line(key, limit=1000):
        value = data.get(key) or ''
        if not isinstance(value, str) or len(value) > limit or any(c in value for c in '\r\n'):
            raise DirectoryError(422, f'Invalid {key}.')
        return value
    text = plain_text(body, content_type)
    # A customer's words logged by an agent (phone, walk-in) are the customer's, not the agent's.
    # A customer writing for themself (portal, shared organisation) is the author, not the ticket's customer.
    author_id = (ticket.customer_id if _is_agent(ctx) else ctx.user.id) if sender == 'Customer' else ctx.user.id
    message = CoreMessage(ticket_id=ticket.id, kind=kind, channel=channel, author_id=author_id, subject=line('subject', 250),
                          body=body, content_type=content_type, body_text=text, sender=line('from', 254) or _names(ctx, [author_id]).get(author_id, ''),
                          to=line('to'), cc=line('cc'), bcc=line('bcc'), preferences={}, delivery='none',
                          in_reply_to=line('in_reply_to', 255))
    outgoing_email = channel == 'email' and not internal and sender in ('Agent', 'System')
    from . import channels as messengers
    outgoing_messenger = channel in messengers.TYPE_TO_KIND and not internal and sender in ('Agent', 'System')
    if outgoing_messenger:
        # Checked before anything is stored, so the agent sees why at once and nothing is queued.
        if data.get('attachments'):
            raise DirectoryError(422, 'Files cannot be sent on messengers yet. Send the text, or reply by email with the file.')
        problem = messengers.reply_check(ctx.db, ticket)
        if problem:
            raise DirectoryError(409, problem)
        message.delivery = 'queued'
    if outgoing_email:
        if not message.to or '@' not in message.to:
            raise DirectoryError(422, 'An email needs a recipient.')
        message.delivery = 'queued'
    ctx.db.add(message)
    ctx.db.flush()
    if customer_session and not internal and ticket.state in ('closed', 'pending', 'pending close', 'pending reminder'):
        # A customer writing again on a closed request reopens it, so it shows up in the open views (as for email).
        ctx.db.add(CoreTicketEvent(ticket_id=ticket.id, actor_id=ctx.user.id, action='state', field='state',
                                   old_value=ticket.state, new_value='open'))
        ticket.state, ticket.pending_until = 'open', None
    for attachment in data.get('attachments') or []:
        digest, name, mime, size = _store_file(ctx, attachment)
        ctx.db.add(CoreAttachment(message_id=message.id, sha256=digest, filename=name, content_type=mime, size=size, scan_state='pending'))
    if outgoing_email:
        # Queued, not sent: the mail worker sends it and records what the server answered.
        ctx.db.add(CoreOutbox(request_id=f'message:{message.id}', message_id=message.id, purpose='reply', recipient=message.to,
                              payload={'ticket_id': ticket.id}, state='queued'))
    if outgoing_messenger:
        # Queued, not sent: the worker sends it and records what the provider answered.
        try:
            messengers.queue_reply(ctx.db, message, ticket)
        except messengers.ChannelError as error:
            raise DirectoryError(422, str(error)) from None
    now = utcnow()
    ticket.updated_at = now
    ticket.search_text = (ticket.search_text + '\n' + text)[-200_000:] if not first else text[-200_000:]
    if not internal:
        if sender == 'Customer':
            ticket.last_contact_customer_at = now
        else:
            ticket.last_contact_agent_at = now
            if ticket.first_response_at is None and not first and sender == 'Agent':
                ticket.first_response_at = now
    _event(ctx, ticket, 'message', 'kind', '', kind)
    return message


@endpoint('POST', '/api/v1/tickets')
def ticket_create(ctx, path):
    data = ctx.body
    article = data.get('article')
    if not isinstance(article, dict):
        raise DirectoryError(422, 'A new ticket needs its first message.')
    title = data.get('title')
    if not isinstance(title, str) or not title.strip() or len(title) > 250:
        raise DirectoryError(422, 'Give the ticket a title.')
    group = _group(ctx, data.get('group_id'))
    if _is_agent(ctx):
        if not _can_change(ctx, group.id):
            raise DirectoryError(403, 'Not authorized')
        customer = ctx.db.get(CoreUser, data.get('customer_id')) if type(data.get('customer_id')) is int else None
        if customer is None or customer.id == SYSTEM_USER_ID:
            raise DirectoryError(422, 'Choose an existing customer.')
        owner_id = _eligible_owner(ctx, data.get('owner_id'), group.id)
    elif has_permission(ctx.permissions, 'ticket.customer'):
        if not setting(ctx.db, 'customer_ticket_create'):
            raise DirectoryError(403, 'Customers cannot create tickets here.')
        allowed = setting(ctx.db, 'customer_ticket_create_group_ids')
        if allowed is not None and group.id not in allowed:
            raise DirectoryError(422, 'Choose another department.')
        customer, owner_id = ctx.user, SYSTEM_USER_ID
    else:
        raise DirectoryError(403, 'Not authorized')
    priority = data.get('priority_id', 2)
    if priority not in PRIORITY_NAME:
        raise DirectoryError(422, 'Unknown priority.')
    state = (_state(data) if _is_agent(ctx) else None) or 'new'
    channel = article.get('type') if _is_agent(ctx) else 'web'
    ticket = CoreTicket(number='pending-' + secrets.token_hex(10), title=title.strip(),
                        group_id=group.id, owner_id=owner_id, customer_id=customer.id, organization_id=customer.organization_id,
                        state='new', priority=priority, channel=channel if channel in TYPE_ID else 'web', fields={}, search_text='')
    ctx.db.add(ticket)
    ctx.db.flush()
    ticket.number = str(10000 + ticket.id)  # Zammad-style increasing numbers; the id makes them unique
    _event(ctx, ticket, 'created')
    if owner_id != SYSTEM_USER_ID:
        # Owner chosen at creation is an assignment like any other: audited,
        # and core_events tells the owner from this event (its created-ticket
        # handler sees this later owner event and does not notify twice).
        _event(ctx, ticket, 'update', 'owner_id', SYSTEM_USER_ID, owner_id)
    _set_state(ctx, ticket, state, data)
    add_message(ctx, ticket, article, first=True)
    ctx.db.flush()
    return 201, tickets_json(ctx, [ticket])[0]


@endpoint('PUT', '/api/v1/tickets/{id}')
def ticket_update(ctx, path):
    if not _is_agent(ctx):
        raise DirectoryError(403, 'Not authorized')
    ticket = _ticket_or_error(ctx, _id(path), write=True, lock=True)
    if ticket.state == 'merged':
        raise DirectoryError(422, 'This ticket was merged into another one. Work on the surviving ticket.')
    data = ctx.body
    if 'title' in data:
        title = data['title']
        if not isinstance(title, str) or not title.strip() or len(title) > 250:
            raise DirectoryError(422, 'Give the ticket a title.')
        if title.strip() != ticket.title:
            _event(ctx, ticket, 'update', 'title', ticket.title, title.strip())
            ticket.title = title.strip()
    if 'group_id' in data and data['group_id'] != ticket.group_id:
        group = _group(ctx, data['group_id'])
        _event(ctx, ticket, 'update', 'group_id', ticket.group_id, group.id)
        ticket.group_id = group.id
        if ticket.owner_id != SYSTEM_USER_ID and 'owner_id' not in data:
            try:
                _eligible_owner(ctx, ticket.owner_id, group.id)
            except DirectoryError:
                # The owner has no access to the new department. Recorded, so history shows it and the
                # "left unassigned" automation rules run.
                _event(ctx, ticket, 'update', 'owner_id', ticket.owner_id, SYSTEM_USER_ID)
                ticket.owner_id = SYSTEM_USER_ID
    if 'owner_id' in data:
        owner = _eligible_owner(ctx, data['owner_id'], ticket.group_id)
        if owner != ticket.owner_id:
            _event(ctx, ticket, 'update', 'owner_id', ticket.owner_id, owner)
            ticket.owner_id = owner
            if owner != SYSTEM_USER_ID:
                from .mail import notify_owner
                notify_owner(ctx.db, ticket, ctx.db.get(CoreUser, owner), ctx.user)
    if 'priority_id' in data:
        if data['priority_id'] not in PRIORITY_NAME:
            raise DirectoryError(422, 'Unknown priority.')
        if data['priority_id'] != ticket.priority:
            _event(ctx, ticket, 'update', 'priority_id', ticket.priority, data['priority_id'])
            ticket.priority = data['priority_id']
    if 'customer_id' in data and data['customer_id'] != ticket.customer_id:
        customer = ctx.db.get(CoreUser, data['customer_id']) if type(data['customer_id']) is int else None
        if customer is None or customer.id == SYSTEM_USER_ID:
            raise DirectoryError(422, 'Choose an existing customer.')
        _event(ctx, ticket, 'update', 'customer_id', ticket.customer_id, customer.id)
        ticket.customer_id, ticket.organization_id = customer.id, customer.organization_id
    state = _state(data)
    if state is not None:
        _set_state(ctx, ticket, state, data)
    elif 'pending_time' in data and ticket.state in ('pending reminder', 'pending close'):
        ticket.pending_until = _when(str(data['pending_time'])) if data['pending_time'] else None
    if isinstance(data.get('article'), dict):
        add_message(ctx, ticket, data['article'])
    ticket.updated_at = utcnow()
    ctx.db.flush()
    return 200, tickets_json(ctx, [ticket])[0]


@endpoint('DELETE', '/api/v1/tickets/{id}')
def ticket_delete(ctx, path):
    """Delete means recycle bin first (D51); deleting a binned ticket purges it for good."""
    if not _is_agent(ctx):
        raise DirectoryError(403, 'Not authorized')
    ticket = ctx.db.get(CoreTicket, _id(path))
    if ticket is None or not _visible(ctx, ticket):
        raise DirectoryError(404, 'Not found')
    if 'full' not in _rights(ctx).get(ticket.group_id, set()) and not has_permission(ctx.permissions, 'admin'):
        raise DirectoryError(403, 'Deleting a ticket needs full access to its department.')
    if ticket.deleted_at is None:
        soft_delete_ticket(ctx.db, ticket.id, ctx.user.id)
        return 200, {'status': 'recycled', 'clear_selection': True}
    purge_ticket(ctx.db, ticket.id)
    return 200, {'status': 'purged'}


# ------------------------------------------------------------------ messages and files

@endpoint('GET', '/api/v1/ticket_articles/by_ticket/{id}')
def articles(ctx, path):
    ticket = _ticket_or_error(ctx, _id(path))
    statement = select(CoreMessage).where(CoreMessage.ticket_id == ticket.id)
    if not _is_agent(ctx):
        statement = statement.where(CoreMessage.kind != 'note')  # private notes never reach a customer
    return 200, messages_json(ctx, list(ctx.db.scalars(statement.order_by(CoreMessage.created_at, CoreMessage.id))))


@endpoint('POST', '/api/v1/ticket_articles')
def article_create(ctx, path):
    data = ctx.body
    ticket_id = data.get('ticket_id')
    if type(ticket_id) is not int:
        raise DirectoryError(422, 'Which ticket?')
    ticket = _ticket_or_error(ctx, ticket_id, write=True, lock=True)
    if ticket.state == 'merged':
        raise DirectoryError(422, 'This ticket was merged into another one.')
    message = add_message(ctx, ticket, data)
    ctx.db.flush()
    return 201, messages_json(ctx, [message])[0]


@endpoint('GET', '/api/v1/ticket_attachment/{id}/{id}/{id}')
def attachment_download(ctx, path):
    ticket_id, message_id, attachment_id = (int(part) for part in path.rstrip('/').split('/')[-3:])
    ticket = _ticket_or_error(ctx, ticket_id)
    message = ctx.db.get(CoreMessage, message_id)
    attachment = ctx.db.get(CoreAttachment, attachment_id)
    if message is None or message.ticket_id != ticket.id or attachment is None or attachment.message_id != message.id:
        raise DirectoryError(404, 'Not found')
    if message.kind == 'note' and not _is_agent(ctx):
        raise DirectoryError(403, 'Not authorized')
    content = ctx.db.get(CoreFile, attachment.sha256).content
    safe = re.sub(r'[^\w.\- ]', '_', attachment.filename)
    return httpx.Response(200, content=content, headers={'content-type': attachment.content_type,
                                                          'content-disposition': f'attachment; filename="{safe}"',
                                                          'content-length': str(len(content))})


# ------------------------------------------------------------------ reference lists

@endpoint('GET', '/api/v1/ticket_states')
def ticket_states(ctx, path):
    return 200, [{'id': i, 'name': name, 'state_type_id': i, 'state_type': name, 'active': True} for i, name in TICKET_STATES]


@endpoint('GET', '/api/v1/ticket_priorities')
def ticket_priorities(ctx, path):
    return 200, [{'id': i, 'name': name, 'active': True} for i, name in PRIORITIES]


@endpoint('GET', '/api/v1/ticket_overview', agent=True)
def ticket_overview(ctx, path):
    """Who may own tickets in each department: active agents with change or full access."""
    # Only department members can own tickets, so check just them (not every customer), with the roles read once.
    from .directory import role_rows
    members = list(ctx.db.scalars(select(CoreGroupMember).where(CoreGroupMember.access.in_(('change', 'full')))))
    roles = role_rows(ctx.db)
    candidates = set(ctx.db.scalars(select(CoreUser.id).where(CoreUser.id.in_({m.user_id for m in members} or {0}),
                                                             CoreUser.active.is_(True), CoreUser.id != SYSTEM_USER_ID)))
    agents = {uid for uid in candidates if has_permission(permissions_of(ctx.db, uid, roles), 'ticket.agent')}
    owners = {}
    for member in members:
        if member.user_id in agents:
            owners.setdefault(str(member.group_id), []).append(member.user_id)
    groups = {str(g) for g in ctx.db.scalars(select(CoreGroup.id))}
    return 200, {'form_meta': {'dependencies': {'group_id': {g: {'owner_id': sorted(owners.get(g, []))} for g in groups}}}}


def _text_module_json(row):
    return {'id': row.id, 'name': row.name, 'keywords': row.keywords, 'content': row.content, 'active': row.active,
            'group_ids': list(row.group_ids or []), 'created_at': row.created_at, 'updated_at': row.updated_at}


@endpoint('GET', '/api/v1/text_modules', agent=True)
def text_modules(ctx, path):
    page, per_page = page_args(ctx.query, default=50)
    rows = ctx.db.scalars(select(CoreTextModule).order_by(CoreTextModule.id).offset((page - 1) * per_page).limit(per_page))
    return 200, [_text_module_json(row) for row in rows]


@endpoint('GET', '/api/v1/text_modules/{id}', agent=True)
def text_module(ctx, path):
    row = ctx.db.get(CoreTextModule, _id(path))
    return (200, _text_module_json(row)) if row is not None else (404, {'error': 'Not found'})
