"""Chat operations (Increment 29 — SalesIQ operator parity, audit supplement).

Zoho SalesIQ, verified end to end in the 2026-12-05 supplement
(ZOHO-AUDIT.md): operator console (department queues Active /
Missed / Reopened / Closed / Monitored / Active > 5 mins, Feedback
tab, Operators panel, status Available / Busy / Break); 9 default
canned replies with "/" in the composer; departments; chat + visitor
routing rules (First available / Least loaded / Route one by one /
Simultaneous routing); proactive triggers (invite on landing after N
seconds, audience rules, JS API); visitors / leads / users lists;
Answer Hub (FAQs + articles); Zobot bot builder (none built in Zoho).

This module builds the Priyo equivalents on the existing bridge chat
model (``live_chat.py`` sessions: waiting -> active -> closed) and
on the existing copilot provider interface (``ai_provider``) for the
bot — no live model is called; the default provider is the
deterministic grounded matcher, the test provider is ``fake``.

Zoho bugs this module is built to NOT reproduce:

* Split presence: SalesIQ said "Available" while the Desk profile
  said "Chat Offline". Here presence is ONE record per agent
  (``chat_presence``) and every surface — the operator console, the
  Desk profile area and the widget — reads the same endpoint.
  Inc-17 owns the top-bar toggle surface; this module owns the
  source of truth it reads.
* False "No Operators Available": the operators panel is computed
  from the same presence rows as routing, so an available operator
  who is handling chats is listed as available, with their load.
* Unsynced KB in chat: the Answer Hub article list is a live read of
  the same knowledge base the KB module publishes (``knowledge_rows``)
  — there is no second copy to drift.

One-click chat -> ticket conversion (the differentiator — Zoho has NO
manual button anywhere; supplement-checked in the active/closed chat
Options menus, the Desk chat module and triggers): ``POST
/cx/chat/sessions/{id}/convert-to-ticket`` creates a native ticket
from the chat with the full transcript attached, pre-filled from the
visitor, idempotent on the chat id (the conversion record's id is a
deterministic digest of the chat id — see ``_conversion_id`` — so a
second click — or a retry after an ambiguous result — returns the
first ticket instead of creating another), and audited.

Record kinds (``WorkspaceRecord``, no schema change):
* ``chat_presence`` — one row per agent {status, note}
* ``chat_departments`` — {name, public, operator_ids,
  notify_transcript, notify_feedback, notify_missed, enabled}
* ``chat_canned_replies`` — {title, body, visibility, tags,
  enabled, seeded}
* ``chat_routing_rules`` — {name, kind, audience, target,
  department_id, routing_type, last_routed_agent_id}
* ``chat_triggers`` — {name, audience, action, delay_seconds,
  greeting, operator_id, enabled}
* ``chat_visitors`` — {name, email, phone, origin, referrer,
  page_title, verified}
* ``chat_feedback`` — {session_id, rating, comment}
* ``chat_answer_faqs`` — {question, answer, category,
  department_id, published, enabled}
* ``chat_bot_flows`` — {name, steps, published}
* ``chat_conversions`` — one row per converted session, id
  ``chat-conversion-{sha256(session_id)[:16]}`` {ticket_id,
  ticket_number, customer_id, converted_by}
"""
import hashlib
import re
import secrets
from datetime import datetime, timezone

from uuid import NAMESPACE_URL, uuid5

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .ai_provider import resolve_provider
from .customers import customer_roles
from .db import NativeAction, WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .inbox import knowledge_assets, knowledge_rows, result, ticket_summary
from .live_chat import CHAT_SESSION_KIND, link_ticket
from .native import identity, manager, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/chat')

PRESENCE_STATUSES = ('available', 'busy', 'break', 'offline')
ROUTING_TYPES = ('first_available', 'least_loaded', 'one_by_one', 'simultaneous')
AUDIENCE_FIELDS = ('page_title', 'referrer', 'page_url', 'country')
AUDIENCE_OPERATORS = ('is', 'is_not', 'contains', 'starts_with')
RATINGS = ('bad', 'okay', 'good')

# Priyo's own default canned replies (redesign S14). Six replies with
# Priyo wording — not Zoho's nine default titles.
DEFAULT_CANNED_REPLIES = [
    ('Acknowledge', 'Thank you — I have received your message and I am looking into it.'),
    ('Apology', 'I am sorry for the trouble. Thank you for your patience while we sort this out.'),
    ('Issue fixed', 'Good news — this should be fixed now. Please try again and let me know if it still happens.'),
    ('Pricing question', 'Thank you for asking. Our current pricing is listed on the Priyo website — can you tell me which plan you are asking about so I can confirm the details?'),
    ('Transfer', 'Thank you — I am passing this to a colleague who can help further. You will not need to repeat anything.'),
    ('Greeting', 'Hello, and welcome to Priyo. How can I help you today?'),
]


def _audit(db, row, user, action, detail=None):
    db.add(WorkspaceAudit(id=secrets.token_hex(16), record_id=row.id, actor_id=user.id,
                          action=action, detail=detail or {}))


def _get(db, record_id, kind):
    row = db.get(WorkspaceRecord, record_id)
    if row is None or row.kind != kind:
        raise HTTPException(404, 'Record not found.')
    return row


def _readable_groups(user):
    return {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}


# --------------------------------------------------------------------------
# Pure helpers (mirrored in apps/workspace/src/chatOps.ts; keep in step)
# --------------------------------------------------------------------------

def match_audience(audience, context):
    """One audience rule: {field, operator, value} against a context
    of {page_title, referrer, page_url, country}. An empty audience
    matches everyone."""
    if not audience:
        return True
    field = audience.get('field')
    operator = audience.get('operator')
    value = str(audience.get('value') or '')
    if field not in AUDIENCE_FIELDS or operator not in AUDIENCE_OPERATORS:
        return False
    actual = str((context or {}).get(field) or '')
    if operator == 'is':
        return actual == value
    if operator == 'is_not':
        return actual != value
    if operator == 'contains':
        return value in actual
    return actual.startswith(value)


def order_agents(agents, routing_type, last_routed_id=None):
    """Order available agents for a routing type. ``agents`` are
    {agent_id, active_chats, available_since}. first_available keeps
    the order given (longest-available first); least_loaded sorts by
    load; one_by_one rotates past the last routed agent; simultaneous
    returns everyone (the caller invites all at once)."""
    if routing_type == 'least_loaded':
        return sorted(agents, key=lambda a: (a['active_chats'], a['agent_id']))
    if routing_type == 'one_by_one' and last_routed_id is not None:
        ids = [a['agent_id'] for a in agents]
        if last_routed_id in ids:
            index = ids.index(last_routed_id) + 1
            return agents[index:] + agents[:index]
        return list(agents)
    return list(agents)


def trigger_fires(trigger, context, seconds_on_page):
    if not (trigger or {}).get('enabled', True):
        return False
    if not match_audience((trigger or {}).get('audience'), context):
        return False
    return seconds_on_page >= int((trigger or {}).get('delay_seconds') or 0)


def pick_canned(replies, query):
    """Replies matching a "/" picker query, by title or tag."""
    needle = (query or '').strip().casefold()
    matched = [r for r in replies if r.get('enabled', True)]
    if needle:
        matched = [r for r in matched
                   if needle in str(r.get('title', '')).casefold()
                   or any(needle in str(t).casefold() for t in r.get('tags') or [])]
    return matched


def format_transcript(session, visitor_name=None):
    """The full chat transcript as plain text, for the ticket article."""
    lines = ['Live chat transcript',
             'Visitor: %s' % (visitor_name or session.get('visitor_id') or 'Website visitor'),
             'Chat id: %s' % session.get('id'),
             'Started: %s' % session.get('created_at'),
             '']
    for message in session.get('messages') or []:
        who = 'Visitor' if message.get('sender') == 'visitor' else 'Agent'
        lines.append('[%s] %s: %s' % (message.get('created_at', ''), who, message.get('body', '')))
    if session.get('state') == 'closed':
        lines.append('')
        lines.append('Chat closed: %s' % (session.get('closed_at') or ''))
    return '\n'.join(lines)


def _tokens(text):
    return {w for w in re.findall(r'[\w\u0980-\u09ff]{3,}', text.casefold())}


# --------------------------------------------------------------------------
# Unified presence — the single source of truth
# --------------------------------------------------------------------------

class PresencePayload(StrictModel):
    status: str = Field(pattern='^(available|busy|break|offline)$')
    note: str = Field(default='', max_length=200)


def _presence_rows(db):
    return list(db.scalars(select(WorkspaceRecord).where(
        WorkspaceRecord.kind == 'chat_presence')))


def _presence_view(row):
    from .agent_status import view as status_view
    data = dict(row.data or {})
    return {'agent_id': row.author_id, 'status': status_view(row)['status'],
            'set': status_view(row)['set'],
            'note': data.get('note', ''),
            'updated_at': timestamp(row.updated_at)}


def _active_chat_counts(db):
    counts: dict[int, int] = {}
    for row in db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == CHAT_SESSION_KIND)):
        data = row.data or {}
        if data.get('state') == 'active' and data.get('agent_id'):
            counts[data['agent_id']] = counts.get(data['agent_id'], 0) + 1
    return counts


@router.post('/presence', dependencies=[Depends(mutation)])
def set_presence(payload: PresencePayload, request: Request, user=Depends(identity)):
    """Set my chat availability. This one record is what the operator
    console, the Desk profile area and the widget all read — there is
    no second, separate status to disagree with it."""
    with request.app.state.sessions.begin() as db:
        row = next((r for r in _presence_rows(db) if r.author_id == user.id), None)
        if row is None:
            row = WorkspaceRecord(id=secrets.token_hex(16), kind='chat_presence',
                                  group_id=0, ticket_id=None, author_id=user.id,
                                  data={'status': payload.status, 'status_set': True, 'note': payload.note})
            db.add(row)
            db.flush()
            _audit(db, row, user, 'chat.presence_set', {'status': payload.status})
        else:
            # Keep other keys (the live-chat socket's "screen open" time) so a status change never hides the agent.
            row.data = {**(row.data or {}), 'status': payload.status, 'status_set': True, 'note': payload.note}
            row.updated_at = utcnow()
            row.version += 1
    return _presence_view(row)


@router.get('/presence')
def list_presence(request: Request, user=Depends(identity)):
    """Every operator's presence, with live load. The available count
    is computed from these rows — an available operator handling chats
    is listed as available, never hidden behind a stale panel."""
    with request.app.state.sessions() as db:
        rows = _presence_rows(db)
        counts = _active_chat_counts(db)
    operators = []
    for row in rows:
        view = _presence_view(row)
        view['active_chats'] = counts.get(row.author_id, 0)
        operators.append(view)
    operators.sort(key=lambda o: o['agent_id'])
    return {'operators': operators,
            'available_count': len([o for o in operators if o['status'] == 'available']),
            'available_operators': [o['agent_id'] for o in operators
                                    if o['status'] == 'available']}


@router.get('/presence/me')
def my_presence(request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = next((r for r in _presence_rows(db) if r.author_id == user.id), None)
    if row is None:
        # Never-set is Available, exactly as the status menu shows (D25).
        return {'agent_id': user.id, 'status': 'available', 'set': False, 'note': '',
                'updated_at': None}
    return _presence_view(row)


def _available_agents(db):
    """Agents whose presence is 'available', longest-available first,
    with their live active-chat load."""
    rows = _presence_rows(db)
    counts = _active_chat_counts(db)
    agents = [{'agent_id': r.author_id,
               'active_chats': counts.get(r.author_id, 0),
               'available_since': timestamp(r.updated_at)}
              for r in rows if (r.data or {}).get('status') == 'available']
    agents.sort(key=lambda a: a['available_since'])
    return agents


# --------------------------------------------------------------------------
# Chat departments
# --------------------------------------------------------------------------

class DepartmentPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=1, max_length=120)
    public: bool = True
    operator_ids: list[int] = Field(default_factory=list, max_length=100)
    notify_transcript: bool = True
    notify_feedback: bool = True
    notify_missed: bool = True


def department_view(row):
    data = dict(row.data or {})
    return {'id': row.id, 'group_id': row.group_id, 'name': data.get('name'),
            'public': bool(data.get('public', True)),
            'operator_ids': data.get('operator_ids') or [],
            'notify_transcript': bool(data.get('notify_transcript', True)),
            'notify_feedback': bool(data.get('notify_feedback', True)),
            'notify_missed': bool(data.get('notify_missed', True)),
            'enabled': bool(data.get('enabled', True)),
            'updated_at': timestamp(row.updated_at)}


@router.get('/departments')
def list_departments(request: Request, user=Depends(identity)):
    readable = _readable_groups(user)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'chat_departments',
            WorkspaceRecord.group_id.in_(readable) if readable else False)
            .order_by(WorkspaceRecord.created_at))) if readable else []
    return {'items': [department_view(r) for r in rows]}


@router.post('/departments', status_code=201, dependencies=[Depends(mutation)])
def create_department(payload: DepartmentPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        row = WorkspaceRecord(id=secrets.token_hex(16), kind='chat_departments',
                              group_id=payload.group_id, ticket_id=None, author_id=user.id,
                              data={**payload.model_dump(), 'enabled': True})
        db.add(row)
        db.flush()
        _audit(db, row, user, 'chat.department_created', {'name': payload.name})
    return department_view(row)


class DepartmentPatch(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    public: bool | None = None
    operator_ids: list[int] | None = Field(default=None, max_length=100)
    notify_transcript: bool | None = None
    notify_feedback: bool | None = None
    notify_missed: bool | None = None
    enabled: bool | None = None


@router.patch('/departments/{department_id}', dependencies=[Depends(mutation)])
def update_department(department_id: str, payload: DepartmentPatch,
                      request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = _get(db, department_id, 'chat_departments')
        user.group(row.group_id, write=True)
        data = dict(row.data)
        data.update({k: v for k, v in payload.model_dump().items() if v is not None})
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
    return department_view(row)


# --------------------------------------------------------------------------
# Canned replies (inside the chat composer)
# --------------------------------------------------------------------------

class CannedReplyPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=4000)
    visibility: str = Field(default='public', pattern='^(public|tagged)$')
    tags: list[str] = Field(default_factory=list, max_length=10)
    department_id: str | None = Field(default=None, max_length=64)


def canned_view(row):
    data = dict(row.data or {})
    return {'id': row.id, 'group_id': row.group_id, 'title': data.get('title'),
            'body': data.get('body'), 'visibility': data.get('visibility', 'public'),
            'tags': data.get('tags') or [], 'department_id': data.get('department_id'),
            'enabled': bool(data.get('enabled', True)),
            'seeded': bool(data.get('seeded', False))}


@router.post('/canned-replies/seed-defaults', dependencies=[Depends(mutation)])
def seed_canned_replies(request: Request, user=Depends(manager)):
    """Create the 9 default replies once. Idempotent: replies already
    seeded are not duplicated."""
    with request.app.state.sessions.begin() as db:
        existing = {(r.data or {}).get('title') for r in db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'chat_canned_replies'))}
        created = 0
        for title, body in DEFAULT_CANNED_REPLIES:
            if title in existing:
                continue
            row = WorkspaceRecord(id=secrets.token_hex(16), kind='chat_canned_replies',
                                  group_id=0, ticket_id=None, author_id=user.id,
                                  data={'title': title, 'body': body, 'visibility': 'public',
                                        'tags': [], 'department_id': None,
                                        'enabled': True, 'seeded': True})
            db.add(row)
            created += 1
    return {'created': created, 'total_defaults': len(DEFAULT_CANNED_REPLIES)}


@router.get('/canned-replies')
def list_canned_replies(request: Request, q: str = Query(default='', max_length=200),
                        tag: str | None = Query(default=None, max_length=60),
                        user=Depends(identity)):
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'chat_canned_replies')
            .order_by(WorkspaceRecord.created_at)))
    items = [canned_view(r) for r in rows]
    if q:
        items = pick_canned(items, q)
    if tag is not None:
        items = [i for i in items if tag in (i['tags'] or [])]
    return {'items': items}


@router.post('/canned-replies', status_code=201, dependencies=[Depends(mutation)])
def create_canned_reply(payload: CannedReplyPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    if any(len(t) > 40 or not t.strip() for t in payload.tags):
        raise HTTPException(422, 'Tags must be 1-40 characters.')
    with request.app.state.sessions.begin() as db:
        row = WorkspaceRecord(id=secrets.token_hex(16), kind='chat_canned_replies',
                              group_id=payload.group_id, ticket_id=None, author_id=user.id,
                              data={**payload.model_dump(), 'enabled': True, 'seeded': False})
        db.add(row)
        db.flush()
        _audit(db, row, user, 'chat.canned_reply_created', {'title': payload.title})
    return canned_view(row)


@router.post('/canned-replies/{reply_id}/delete', dependencies=[Depends(mutation)])
def delete_canned_reply(reply_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = _get(db, reply_id, 'chat_canned_replies')
        if row.group_id:
            user.group(row.group_id, write=True)
        for audit_row in db.scalars(select(WorkspaceAudit).where(
                WorkspaceAudit.record_id == row.id)):
            db.delete(audit_row)
        db.delete(row)
    return {'id': reply_id, 'status': 'deleted'}


# --------------------------------------------------------------------------
# Routing rules (chat + visitor) and proactive triggers
# --------------------------------------------------------------------------

class AudiencePayload(StrictModel):
    field: str = Field(pattern='^(page_title|referrer|page_url|country)$')
    operator: str = Field(pattern='^(is|is_not|contains|starts_with)$')
    value: str = Field(min_length=1, max_length=500)


class RoutingRulePayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=1, max_length=120)
    kind: str = Field(default='chat', pattern='^(chat|visitor)$')
    audience: AudiencePayload | None = None
    target: str = Field(default='all_available', pattern='^(all_available|department)$')
    department_id: str | None = Field(default=None, max_length=64)
    routing_type: str = Field(default='first_available',
                              pattern='^(first_available|least_loaded|one_by_one|simultaneous)$')


def routing_view(row):
    data = dict(row.data or {})
    return {'id': row.id, 'group_id': row.group_id, 'name': data.get('name'),
            'kind': data.get('kind', 'chat'), 'audience': data.get('audience'),
            'target': data.get('target', 'all_available'),
            'department_id': data.get('department_id'),
            'routing_type': data.get('routing_type', 'first_available'),
            'enabled': bool(data.get('enabled', True))}


@router.get('/routing-rules')
def list_routing_rules(request: Request, kind: str | None = Query(default=None),
                       user=Depends(identity)):
    if kind is not None and kind not in ('chat', 'visitor'):
        raise HTTPException(422, 'Use a valid routing rule kind.')
    readable = _readable_groups(user)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'chat_routing_rules',
            WorkspaceRecord.group_id.in_(readable) if readable else False)
            .order_by(WorkspaceRecord.created_at))) if readable else []
    items = [routing_view(r) for r in rows]
    if kind:
        items = [i for i in items if i['kind'] == kind]
    return {'items': items}


@router.post('/routing-rules', status_code=201, dependencies=[Depends(mutation)])
def create_routing_rule(payload: RoutingRulePayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    if payload.target == 'department' and not payload.department_id:
        raise HTTPException(422, 'Routing to a department needs a department.')
    with request.app.state.sessions.begin() as db:
        row = WorkspaceRecord(id=secrets.token_hex(16), kind='chat_routing_rules',
                              group_id=payload.group_id, ticket_id=None, author_id=user.id,
                              data={**payload.model_dump(), 'enabled': True,
                                    'last_routed_agent_id': None})
        db.add(row)
        db.flush()
        _audit(db, row, user, 'chat.routing_rule_created', {'name': payload.name})
    return routing_view(row)


class EvaluatePayload(StrictModel):
    page_title: str = Field(default='', max_length=500)
    referrer: str = Field(default='', max_length=500)
    page_url: str = Field(default='', max_length=500)
    country: str = Field(default='', max_length=120)
    department_id: str | None = Field(default=None, max_length=64)
    kind: str = Field(default='chat', pattern='^(chat|visitor)$')


@router.post('/routing/evaluate', dependencies=[Depends(mutation)])
def evaluate_routing(payload: EvaluatePayload, request: Request, user=Depends(identity)):
    """Decide who a new chat goes to. Only agents whose unified
    presence is 'available' are candidates — never an offline agent,
    never a stale panel."""
    context = {'page_title': payload.page_title, 'referrer': payload.referrer,
               'page_url': payload.page_url, 'country': payload.country}
    with request.app.state.sessions.begin() as db:
        rules = [r for r in db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'chat_routing_rules')
            .order_by(WorkspaceRecord.created_at))
            if (r.data or {}).get('kind', 'chat') == payload.kind
            and (r.data or {}).get('enabled', True)
            and match_audience((r.data or {}).get('audience'), context)]
        agents = _available_agents(db)
        if payload.department_id:
            department = db.get(WorkspaceRecord, payload.department_id)
            if department is not None and department.kind == 'chat_departments':
                allowed = set((department.data or {}).get('operator_ids') or [])
                agents = [a for a in agents if a['agent_id'] in allowed]
        rule = rules[0] if rules else None
        if rule is not None and (rule.data or {}).get('target') == 'department' \
                and (rule.data or {}).get('department_id'):
            department = db.get(WorkspaceRecord, (rule.data or {}).get('department_id'))
            if department is not None and department.kind == 'chat_departments':
                allowed = set((department.data or {}).get('operator_ids') or [])
                agents = [a for a in agents if a['agent_id'] in allowed]
        routing_type = (rule.data or {}).get('routing_type', 'first_available') if rule else 'first_available'
        ordered = order_agents(agents, routing_type,
                               (rule.data or {}).get('last_routed_agent_id') if rule else None)
        if rule is not None and routing_type == 'one_by_one' and ordered:
            data = dict(rule.data)
            data['last_routed_agent_id'] = ordered[0]['agent_id']
            rule.data = data
            rule.updated_at = utcnow()
            rule.version += 1
    return {'rule_id': rule.id if rule else None,
            'rule_name': (rule.data or {}).get('name') if rule else None,
            'routing_type': routing_type,
            'agent_ids': [a['agent_id'] for a in ordered],
            'first_agent_id': ordered[0]['agent_id'] if ordered else None,
            'note': ('No available operator matched.' if not ordered else
                     'Simultaneous routing invites every available operator at once.'
                     if routing_type == 'simultaneous' else
                     'First available operator, in availability order.'
                     if routing_type == 'first_available' else
                     'Least loaded available operator first.'
                     if routing_type == 'least_loaded' else
                     'Operators are tried one by one, rotating after each chat.')}


class TriggerPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=1, max_length=120)
    audience: AudiencePayload | None = None
    action: str = Field(default='invite', pattern='^(invite|js_api)$')
    delay_seconds: int = Field(default=10, ge=0, le=3600)
    greeting: str = Field(default='', max_length=1000)
    operator_id: int | None = Field(default=None, gt=0)


def trigger_view(row):
    data = dict(row.data or {})
    return {'id': row.id, 'group_id': row.group_id, 'name': data.get('name'),
            'audience': data.get('audience'), 'action': data.get('action', 'invite'),
            'delay_seconds': data.get('delay_seconds', 10),
            'greeting': data.get('greeting', ''), 'operator_id': data.get('operator_id'),
            'enabled': bool(data.get('enabled', True))}


@router.get('/triggers')
def list_triggers(request: Request, user=Depends(identity)):
    readable = _readable_groups(user)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'chat_triggers',
            WorkspaceRecord.group_id.in_(readable) if readable else False)
            .order_by(WorkspaceRecord.created_at))) if readable else []
    return {'items': [trigger_view(r) for r in rows]}


@router.post('/triggers', status_code=201, dependencies=[Depends(mutation)])
def create_trigger(payload: TriggerPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        row = WorkspaceRecord(id=secrets.token_hex(16), kind='chat_triggers',
                              group_id=payload.group_id, ticket_id=None, author_id=user.id,
                              data={**payload.model_dump(), 'enabled': True})
        db.add(row)
        db.flush()
        _audit(db, row, user, 'chat.trigger_created', {'name': payload.name})
    return trigger_view(row)


class TriggerEvaluatePayload(StrictModel):
    page_title: str = Field(default='', max_length=500)
    referrer: str = Field(default='', max_length=500)
    page_url: str = Field(default='', max_length=500)
    country: str = Field(default='', max_length=120)
    seconds_on_page: int = Field(default=0, ge=0)


@router.post('/triggers/evaluate', dependencies=[Depends(mutation)])
def evaluate_triggers(payload: TriggerEvaluatePayload, request: Request,
                      user=Depends(identity)):
    """Which proactive invite fires for this visitor right now, if any.
    Triggers only invite or call the JS API — they never create a
    ticket (Zoho offers no ticket action here either)."""
    context = {'page_title': payload.page_title, 'referrer': payload.referrer,
               'page_url': payload.page_url, 'country': payload.country}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'chat_triggers')
            .order_by(WorkspaceRecord.created_at)))
    for row in rows:
        data = dict(row.data or {})
        if trigger_fires(data, context, payload.seconds_on_page):
            return {'fire': True, 'trigger_id': row.id, 'name': data.get('name'),
                    'action': data.get('action', 'invite'),
                    'greeting': data.get('greeting', ''),
                    'operator_id': data.get('operator_id')}
    return {'fire': False, 'trigger_id': None, 'name': None,
            'action': None, 'greeting': '', 'operator_id': None}


# --------------------------------------------------------------------------
# Visitors / leads / users
# --------------------------------------------------------------------------

class VisitorPayload(StrictModel):
    name: str = Field(default='', max_length=120)
    email: str = Field(default='', max_length=200)
    phone: str = Field(default='', max_length=100)
    origin: str = Field(default='', max_length=500)
    referrer: str = Field(default='', max_length=500)
    page_title: str = Field(default='', max_length=500)
    verified: bool = False


def visitor_view(row):
    data = dict(row.data or {})
    has_contact = bool(data.get('email') or data.get('phone'))
    return {'id': row.id, 'name': data.get('name') or 'Website visitor',
            'email': data.get('email') or '', 'phone': data.get('phone') or '',
            'origin': data.get('origin') or '', 'referrer': data.get('referrer') or '',
            'page_title': data.get('page_title') or '',
            'verified': bool(data.get('verified')),
            'kind': 'user' if has_contact else 'lead',
            'created_at': timestamp(row.created_at)}


@router.post('/visitors', status_code=201, dependencies=[Depends(mutation)])
def record_visitor(payload: VisitorPayload, request: Request, user=Depends(identity)):
    """Record a website visitor. A visitor with no email or phone is a
    lead; one with contact details is a user. Nothing here claims a
    live-visitor list — a visitor appears only when the widget reports
    them, which is why an empty list is an honest empty state."""
    with request.app.state.sessions.begin() as db:
        row = WorkspaceRecord(id=secrets.token_hex(16), kind='chat_visitors',
                              group_id=0, ticket_id=None, author_id=user.id,
                              data=payload.model_dump())
        db.add(row)
    return visitor_view(row)


@router.get('/visitors')
def list_visitors(request: Request, kind: str = Query(default='all'),
                  user=Depends(identity)):
    if kind not in ('all', 'leads', 'users'):
        raise HTTPException(422, 'Use a valid visitor list.')
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'chat_visitors')
            .order_by(WorkspaceRecord.created_at.desc())))
    items = [visitor_view(r) for r in rows]
    if kind != 'all':
        items = [i for i in items if i['kind'] == ('lead' if kind == 'leads' else 'user')]
    return {'items': items, 'count': len(items)}


# --------------------------------------------------------------------------
# Chat feedback (rating after close) and the operator console
# --------------------------------------------------------------------------

class FeedbackPayload(StrictModel):
    rating: str = Field(pattern='^(bad|okay|good)$')
    comment: str = Field(default='', max_length=2000)


def _load_session(db, session_id):
    row = db.get(WorkspaceRecord, session_id)
    if row is None or row.kind != CHAT_SESSION_KIND:
        raise HTTPException(404, 'Chat session not found.')
    return row


@router.post('/sessions/{session_id}/feedback', status_code=201,
             dependencies=[Depends(mutation)])
def record_chat_feedback(session_id: str, payload: FeedbackPayload,
                         request: Request, user=Depends(identity)):
    """Visitor rating + comment after a chat closes (Bad / Okay /
    Good, as Zoho shows it). One feedback row per session: a second
    rating replaces the first instead of stacking."""
    with request.app.state.sessions.begin() as db:
        session = _load_session(db, session_id)
        if (session.data or {}).get('state') != 'closed':
            raise HTTPException(409, 'A chat can only be rated after it closes.')
        existing = next((r for r in db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'chat_feedback'))
            if (r.data or {}).get('session_id') == session_id), None)
        if existing is None:
            row = WorkspaceRecord(id=secrets.token_hex(16), kind='chat_feedback',
                                  group_id=0, ticket_id=None, author_id=user.id,
                                  data={'session_id': session_id, 'rating': payload.rating,
                                        'comment': payload.comment})
            db.add(row)
        else:
            data = dict(existing.data)
            data.update({'rating': payload.rating, 'comment': payload.comment})
            existing.data = data
            existing.updated_at = utcnow()
            existing.version += 1
            row = existing
    return {'session_id': session_id, 'rating': payload.rating,
            'comment': payload.comment, 'recorded_at': timestamp(row.updated_at)}


@router.get('/feedback')
def list_chat_feedback(request: Request, session_id: str | None = Query(default=None),
                       rating: str | None = Query(default=None), user=Depends(identity)):
    if rating is not None and rating not in RATINGS:
        raise HTTPException(422, 'Use a valid rating.')
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'chat_feedback')
            .order_by(WorkspaceRecord.created_at.desc())))
    items = [{'session_id': (r.data or {}).get('session_id'),
              'rating': (r.data or {}).get('rating'),
              'comment': (r.data or {}).get('comment') or '',
              'recorded_at': timestamp(r.updated_at)} for r in rows]
    if session_id:
        items = [i for i in items if i['session_id'] == session_id]
    if rating:
        items = [i for i in items if i['rating'] == rating]
    return {'items': items, 'count': len(items)}


@router.post('/sessions/{session_id}/reopen', dependencies=[Depends(mutation)])
def reopen_session(session_id: str, request: Request, user=Depends(identity)):
    """Reopen a closed chat back into the waiting queue. Zoho shows a
    'Reopened' department queue; Priyo's reopen is explicit and
    audited, and the chat waits for an agent to accept it again."""
    if 'chat.agent' not in user.permissions:
        raise HTTPException(403, 'Reopening a chat needs native chat.agent permission.')
    with request.app.state.sessions.begin() as db:
        row = _load_session(db, session_id)
        session = dict(row.data or {})
        if session.get('state') != 'closed':
            raise HTTPException(409, 'Only a closed chat can be reopened.')
        session.update({'state': 'waiting', 'agent_id': None,
                        'accepted_at': None, 'closed_at': None, 'was_closed': True})
        session.pop('closed_by', None)
        row.data = session
        row.updated_at = utcnow()
        row.version += 1
        db.flush()
        from .chat_socket import _index_put
        _index_put(db, session)
        _audit(db, row, user, 'chat.session_reopened', {'session_id': session_id})
    return {**session, 'messages_count': len(session.get('messages') or [])}


@router.get('/console')
def operator_console(request: Request, user=Depends(identity)):
    """The operator console in one read: department queues, feedback
    and the operators panel — all from the same presence and session
    rows, so the panel can never disagree with routing."""
    now = timestamp(utcnow())
    with request.app.state.sessions() as db:
        sessions = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == CHAT_SESSION_KIND)))
        feedback = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'chat_feedback')
            .order_by(WorkspaceRecord.created_at.desc())))
        presence = _presence_rows(db)
        counts = _active_chat_counts(db)
        departments = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'chat_departments')))
    active = [r for r in sessions if (r.data or {}).get('state') == 'active']
    waiting = [r for r in sessions if (r.data or {}).get('state') == 'waiting']
    closed = [r for r in sessions if (r.data or {}).get('state') == 'closed']
    missed = [r for r in closed if not (r.data or {}).get('accepted_at')]
    active_over_5 = []
    for row in active:
        accepted = (row.data or {}).get('accepted_at')
        if accepted:
            try:
                moment = timestamp(datetime.fromisoformat(accepted.replace('Z', '+00:00')))
            except ValueError:
                continue
            if (now - moment).total_seconds() > 300:
                active_over_5.append(row)
    operators = []
    for row in presence:
        view = _presence_view(row)
        view['active_chats'] = counts.get(row.author_id, 0)
        operators.append(view)
    operators.sort(key=lambda o: o['agent_id'])
    return {
        'queues': {
            'active': len(active), 'missed': len(missed),
            'reopened': len([r for r in waiting
                             if (r.data or {}).get('was_closed') is True]),
            'closed': len(closed), 'monitored': 0,
            'active_over_5_mins': len(active_over_5),
            'waiting': len(waiting),
        },
        'queue_note': ('Reopened counts chats that were closed and then '
                       'reopened into the queue. Monitored is 0: Priyo has '
                       'no silent chat-monitoring feature yet, and the '
                       'console does not pretend otherwise.'),
        'departments': [{'id': r.id, 'name': (r.data or {}).get('name')}
                        for r in departments],
        'feedback': [{'session_id': (r.data or {}).get('session_id'),
                      'rating': (r.data or {}).get('rating'),
                      'comment': (r.data or {}).get('comment') or '',
                      'recorded_at': timestamp(r.updated_at)} for r in feedback[:20]],
        'operators': operators,
        'available_count': len([o for o in operators if o['status'] == 'available']),
    }


# --------------------------------------------------------------------------
# Answer Hub — one knowledge base, synced into chat
# --------------------------------------------------------------------------

class FaqPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    question: str = Field(min_length=1, max_length=500)
    answer: str = Field(min_length=1, max_length=10000)
    category: str = Field(default='General', min_length=1, max_length=120)
    department_id: str | None = Field(default=None, max_length=64)
    published: bool = True


def faq_view(row):
    data = dict(row.data or {})
    return {'id': row.id, 'group_id': row.group_id, 'question': data.get('question'),
            'answer': data.get('answer'), 'category': data.get('category', 'General'),
            'department_id': data.get('department_id'),
            'published': bool(data.get('published', True)),
            'enabled': bool(data.get('enabled', True))}


@router.get('/answer-hub/faqs')
def list_faqs(request: Request, published_only: bool = Query(default=False),
              user=Depends(identity)):
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'chat_answer_faqs')
            .order_by(WorkspaceRecord.created_at)))
    items = [faq_view(r) for r in rows if (r.data or {}).get('enabled', True)]
    if published_only:
        items = [i for i in items if i['published']]
    return {'items': items}


@router.post('/answer-hub/faqs', status_code=201, dependencies=[Depends(mutation)])
def create_faq(payload: FaqPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        row = WorkspaceRecord(id=secrets.token_hex(16), kind='chat_answer_faqs',
                              group_id=payload.group_id, ticket_id=None, author_id=user.id,
                              data={**payload.model_dump(), 'enabled': True})
        db.add(row)
        db.flush()
        _audit(db, row, user, 'chat.faq_created', {'question': payload.question})
    return faq_view(row)


@router.get('/answer-hub/articles')
def answer_hub_articles(request: Request, q: str = Query(default='', max_length=200),
                        user=Depends(identity)):
    """Articles inside chat, read live from the same knowledge base
    the KB module publishes. There is no second copy: when an article
    is published, revoked or edited in the KB, chat sees the same
    change on the next read. (Zoho's Desk KB articles did NOT appear
    in SalesIQ help — that unsynced copy is the bug this avoids.)"""
    try:
        rows = knowledge_rows(knowledge_assets(user))
    except HTTPException:
        return {'items': [], 'synced_from': 'knowledge_base', 'native_unavailable': True}
    needle = q.strip().casefold()
    items = [{'id': r['id'], 'title': r.get('title'), 'category': r.get('category'),
              'visibility': r.get('visibility')}
             for r in rows if r.get('visibility') in ('public', 'internal')
             and (not needle or needle in (str(r.get('title') or '') + ' '
                                           + str(r.get('category') or '')).casefold())]
    return {'items': items, 'synced_from': 'knowledge_base', 'native_unavailable': False}


# --------------------------------------------------------------------------
# Zobot-equivalent bot builder — no-code flow, provider-backed answers
# --------------------------------------------------------------------------

BOT_STEP_KINDS = ('message', 'question', 'kb_search', 'create_ticket', 'end')


def validate_bot_flow(steps):
    """Graph validation for a bot flow: unique ids, edges to known
    steps, no loops, every step reachable from the first."""
    if not isinstance(steps, list) or not steps:
        raise ValueError('A bot flow needs at least one step.')
    if len(steps) > 50:
        raise ValueError('A bot flow holds at most 50 steps.')
    ids = []
    for step in steps:
        if not isinstance(step, dict) or not isinstance(step.get('id'), str) or not step['id']:
            raise ValueError('Every bot step needs a non-empty id.')
        if step.get('kind') not in BOT_STEP_KINDS:
            raise ValueError('Bot step kind must be message, question, kb_search, create_ticket or end.')
        ids.append(step['id'])
    if len(set(ids)) != len(ids):
        raise ValueError('Bot step ids must be unique.')
    known = set(ids)
    for step in steps:
        nxt = step.get('next')
        if step.get('kind') == 'end':
            if nxt is not None:
                raise ValueError('An end step has no next step.')
            continue
        if nxt is not None and nxt not in known:
            raise ValueError('Bot step %s points to an unknown step.' % step['id'])
    reachable = set()
    current = steps[0]['id']
    guard = 0
    while current is not None and guard <= len(steps):
        if current in reachable:
            raise ValueError('The bot flow loops back on itself.')
        reachable.add(current)
        step = next(s for s in steps if s['id'] == current)
        current = step.get('next')
        guard += 1
    if reachable != known:
        raise ValueError('Every bot step must be reachable from the first step.')
    return True


class BotFlowPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=1, max_length=120)
    steps: list[dict] = Field(min_length=1, max_length=50)


def bot_view(row):
    data = dict(row.data or {})
    return {'id': row.id, 'group_id': row.group_id, 'name': data.get('name'),
            'steps': data.get('steps') or [], 'published': bool(data.get('published', False))}


@router.get('/bots')
def list_bots(request: Request, user=Depends(identity)):
    readable = _readable_groups(user)
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'chat_bot_flows',
            WorkspaceRecord.group_id.in_(readable) if readable else False)
            .order_by(WorkspaceRecord.created_at))) if readable else []
    return {'items': [bot_view(r) for r in rows]}


@router.post('/bots', status_code=201, dependencies=[Depends(mutation)])
def create_bot(payload: BotFlowPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    try:
        validate_bot_flow(payload.steps)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    with request.app.state.sessions.begin() as db:
        row = WorkspaceRecord(id=secrets.token_hex(16), kind='chat_bot_flows',
                              group_id=payload.group_id, ticket_id=None, author_id=user.id,
                              data={**payload.model_dump(), 'published': False})
        db.add(row)
        db.flush()
        _audit(db, row, user, 'chat.bot_created', {'name': payload.name})
    return bot_view(row)


@router.post('/bots/{bot_id}/publish', dependencies=[Depends(mutation)])
def publish_bot(bot_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = _get(db, bot_id, 'chat_bot_flows')
        user.group(row.group_id, write=True)
        data = dict(row.data)
        data['published'] = True
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
    return bot_view(row)


class BotRunPayload(StrictModel):
    message: str = Field(min_length=1, max_length=4000)
    provider: str | None = Field(default=None, max_length=60)


@router.post('/bots/{bot_id}/run', dependencies=[Depends(mutation)])
def run_bot(bot_id: str, payload: BotRunPayload, request: Request, user=Depends(identity)):
    """Answer one visitor message through a bot flow. Keyword matching
    against published KB articles runs first; anything else goes
    through the copilot provider interface (default: deterministic
    grounded matching — no live model call, no data leaves the
    bridge). Every answer is labelled with its provider and its
    sources, and a ``create_ticket`` step never creates a ticket —
    it returns a prefilled ticket for the visitor to submit."""
    with request.app.state.sessions() as db:
        row = _get(db, bot_id, 'chat_bot_flows')
    data = dict(row.data or {})
    if not data.get('published'):
        raise HTTPException(409, 'Publish the bot before running it.')
    try:
        articles = knowledge_rows(knowledge_assets(user))
    except HTTPException:
        articles = []
    needle = _tokens(payload.message)
    scored = []
    for article in articles:
        if article.get('visibility') not in ('public', 'internal'):
            continue
        title_tokens = _tokens(str(article.get('title') or ''))
        overlap = needle & title_tokens
        if overlap:
            scored.append((len(overlap), article))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    sources = [{'id': a.get('id'), 'title': a.get('title'),
                'excerpt': str(a.get('title') or ''),
                'category': a.get('category')}
               for a in articles[:5] if a.get('visibility') in ('public', 'internal')]
    steps = data.get('steps') or []
    ticket_step = next((s for s in steps if s.get('kind') == 'create_ticket'), None)
    ticket_offer = ({'title': ticket_step.get('title') or payload.message[:120],
                     'prefill': True} if ticket_step else None)
    if scored:
        article = scored[0][1]
        return {'bot_id': bot_id, 'answered_by': 'keyword_match',
                'provider': 'deterministic', 'model': 'keyword-matching',
                'reply': 'Here is the help article that matches: %s' % article.get('title'),
                'sources': [{'id': article.get('id'), 'title': article.get('title'),
                             'category': article.get('category')}],
                'create_ticket': ticket_offer}
    try:
        provider = resolve_provider(payload.provider)
    except ValueError as error:
        raise HTTPException(409, str(error)) from None
    result_out = provider.generate(payload.message, sources)
    return {'bot_id': bot_id, 'answered_by': 'provider',
            'provider': result_out.provider, 'model': result_out.model,
            'reply': result_out.draft or 'I could not find a matching help article. Would you like to raise a ticket?',
            'sources': result_out.sources,
            'create_ticket': ticket_offer,
            'note': 'A bot answer is model output, not a verified fact. It never sends itself.'}


# --------------------------------------------------------------------------
# One-click chat -> ticket conversion (the differentiator)
# --------------------------------------------------------------------------

class ConvertPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    customer_id: int | None = Field(default=None, gt=0)
    visitor_name: str = Field(default='', max_length=120)
    visitor_email: str = Field(default='', max_length=200)
    title: str | None = Field(default=None, max_length=200)
    priority_id: int = Field(default=2, gt=0)


def _conversion_id(session_id):
    # WorkspaceRecord.id is String(32). 'chat-conversion-' (16 chars)
    # plus the raw 32-hex-char session id is 48 chars, and Postgres
    # rejects it ("value too long for type character varying(32)") —
    # SQLite does not enforce varchar length, so the two convert
    # tests only failed under test_postgres.py (CI run 3). The row is
    # already namespaced by kind='chat_conversions', so a 16-hex-char
    # (64-bit) digest of the session id is enough. It stays
    # deterministic, so every read and the idempotency check go
    # through this helper and resolve to the same row.
    return 'chat-conversion-' + hashlib.sha256(session_id.encode()).hexdigest()[:16]


def _split_name(name):
    parts = (name or '').strip().split()
    if not parts:
        return 'Website', 'visitor'
    if len(parts) == 1:
        return parts[0], ''
    return parts[0], ' '.join(parts[1:])


@router.get('/sessions/{session_id}/conversion')
def conversion_status(session_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = db.get(WorkspaceRecord, _conversion_id(session_id))
    if row is None:
        return {'session_id': session_id, 'converted': False, 'ticket_id': None}
    data = dict(row.data or {})
    return {'session_id': session_id, 'converted': True,
            'ticket_id': data.get('ticket_id'),
            'ticket_number': data.get('ticket_number'),
            'customer_id': data.get('customer_id'),
            'converted_by': row.author_id}


def _conversion_receipt_key(session_id):
    return str(uuid5(NAMESPACE_URL, f'priyo-cx:chat-convert:{session_id}'))


def _conversion_marker(session_id):
    return f'[priyo-chat-session:{session_id}]'


def _claim_conversion(request, key, actor_id):
    """Claim the one ticket creation for a chat before anything is written to Zammad. Returns the receipt's status
    when it cannot be claimed: ``posted`` (made, with ``ticket_id``), or ``sending``/``unknown`` (another request is
    making it, or an earlier one never learned whether it landed). A definite earlier failure (``rejected``) is
    claimed again."""
    fingerprint = hashlib.sha256(key.encode()).hexdigest()
    with request.app.state.sessions() as db:
        if db.get(NativeAction, key) is None:
            try:
                db.add(NativeAction(id=key, actor_id=actor_id, ticket_id=0, fingerprint=fingerprint,
                                    status='sending'))
                db.commit()
                return None
            except IntegrityError:
                db.rollback()
        claim = db.execute(update(NativeAction)
                           .where(NativeAction.id == key, NativeAction.status == 'rejected')
                           .values(status='sending', actor_id=actor_id))
        db.commit()
        if claim.rowcount == 1:
            return None
        action = db.get(NativeAction, key)
        return (action.status, action.ticket_id) if action is not None else ('sending', 0)


def _settle_conversion(request, key, status):
    with request.app.state.sessions.begin() as db:
        db.execute(update(NativeAction).where(NativeAction.id == key, NativeAction.status == 'sending')
                   .values(status=status))


def _recover_converted_ticket(user, session_id, marker):
    """The ticket an earlier, unanswered conversion of this chat created, found by the marker in its transcript."""
    try:
        res = user.client.get('/api/v1/tickets/search',
                              params={'query': session_id, 'expand': 'true', 'per_page': 20, 'page': 1})
    except httpx.HTTPError:
        return None
    if res.status_code != 200:
        return None
    try:
        rows = res.json()
    except (ValueError, TypeError):
        return None
    for row in rows if isinstance(rows, list) else []:
        tid = row.get('id') if isinstance(row, dict) else None
        if type(tid) is not int or tid <= 0:
            continue
        if not set(user.groups.get(row.get('group_id'), [])).intersection({'read', 'change', 'full'}):
            continue
        try:
            art_res = user.client.get(f'/api/v1/ticket_articles/by_ticket/{tid}', params={'expand': 'true'})
            articles = art_res.json() if art_res.status_code == 200 else []
        except (httpx.HTTPError, ValueError, TypeError):
            continue
        if isinstance(articles, list) and any(isinstance(a, dict) and marker in (a.get('body') or '')
                                              for a in articles):
            return row
    return None


@router.post('/sessions/{session_id}/convert-to-ticket', dependencies=[Depends(mutation)])
def convert_to_ticket(session_id: str, payload: ConvertPayload,
                      request: Request, user=Depends(identity)):
    """One click, operator side: turn this chat into a ticket with the
    full transcript attached. Idempotent on the chat id — converting
    the same chat twice returns the first ticket. The visitor is
    pre-filled from the chat; when they have no customer record yet
    and gave an email, one is created for them (same role rules as
    the customer form); when they gave neither, the conversion stops
    with 422 and says exactly what is missing instead of inventing a
    customer."""
    if 'chat.agent' not in user.permissions:
        raise HTTPException(403, 'Converting a chat to a ticket needs native chat.agent permission.')
    user.group(payload.group_id, write=True)
    with request.app.state.sessions() as db:
        existing = db.get(WorkspaceRecord, _conversion_id(session_id))
        if existing is not None:
            data = dict(existing.data or {})
            return {'session_id': session_id, 'ticket_id': data.get('ticket_id'),
                    'ticket_number': data.get('ticket_number'), 'duplicate': True,
                    'already_converted': True}
        session_row = _load_session(db, session_id)
    session = dict(session_row.data or {})
    key = _conversion_receipt_key(session_id)
    marker = _conversion_marker(session_id)
    held = _claim_conversion(request, key, user.id)
    if held is not None:
        # Another request is converting this chat, or an earlier one never learned whether its ticket was made:
        # never create a second one. Adopt the ticket it made when it can be found.
        status, ticket_id = held
        native = None
        if status == 'posted' and ticket_id > 0:
            native = result(user.client.get(f'/api/v1/tickets/{ticket_id}', params={'expand': 'true'}))
        elif status == 'unknown':
            native = _recover_converted_ticket(user, session_id, marker)
        if not isinstance(native, dict) or type(native.get('id')) is not int:
            raise HTTPException(409, 'This chat is already being converted, or an earlier conversion was not '
                                     'confirmed. Check the queue before converting again.')
        return _record_conversion(request, session_id, key, native, payload.group_id,
                                  native.get('customer_id'), user, recovered=True)
    try:
        return _convert(request, session_id, session, key, marker, payload, user)
    except BaseException:
        # Anything that escaped before the ticket POST moved nothing; the POST itself settles its own receipt.
        _settle_conversion(request, key, 'rejected')
        raise


def _customer_by_email(user, email):
    """The id of the one active user with exactly this email, or None (no match, or the search failed)."""
    try:
        response = user.client.get('/api/v1/users/search', params={'query': email, 'limit': 10})
        rows = response.json() if response.status_code == 200 else []
    except (httpx.HTTPError, ValueError):
        return None
    found = [r for r in rows if isinstance(r, dict) and (r.get('email') or '').casefold() == email.casefold()
             and r.get('active', True) and type(r.get('id')) is int]
    return found[0]['id'] if len(found) == 1 else None


def _convert(request, session_id, session, key, marker, payload, user):
    # The name and email the visitor gave in the widget fill in what the operator left empty.
    visitor_name = payload.visitor_name.strip() or (session.get('visitor_name') or '').strip() or None
    visitor_email = payload.visitor_email.strip() or (session.get('visitor_email') or '').strip() or None
    # Resolve the customer: explicit id, else an existing customer with the visitor's email, else create one.
    customer_id = payload.customer_id
    if customer_id is None and visitor_email:
        customer_id = _customer_by_email(user, visitor_email)
    if customer_id is not None:
        customer = result(user.client.get('/api/v1/users/' + str(customer_id)))
        if not isinstance(customer, dict) or not customer.get('active', True):
            raise HTTPException(422, 'Choose an active customer for the ticket.')
    else:
        if not visitor_email:
            raise HTTPException(422, 'This visitor has no customer record and gave no email. '
                                     'Create a customer from the visitor details first, '
                                     'then convert the chat.')
        if '@' not in visitor_email:
            raise HTTPException(422, 'The visitor email does not look like an email address.')
        firstname, lastname = _split_name(visitor_name or 'Website visitor')
        roles = customer_roles(user)
        try:
            response = user.client.post('/api/v1/users', params={'expand': 'true'},
                                        json={'firstname': firstname, 'lastname': lastname,
                                              'email': visitor_email, 'active': True,
                                              'role_ids': roles})
        except httpx.HTTPError:
            raise HTTPException(409, 'Customer creation was not confirmed. Check the directory before converting again.') from None
        if response.status_code not in (200, 201):
            raise HTTPException(409, 'Customer creation was not confirmed. Check the directory before converting again.')
        created = response.json()
        if not isinstance(created, dict) or type(created.get('id')) is not int or created['id'] <= 0:
            raise HTTPException(409, 'Customer creation was not confirmed. Check the directory before converting again.')
        returned_roles = created.get('role_ids')
        if not isinstance(returned_roles, list) or not returned_roles or not set(returned_roles).issubset(roles):
            raise HTTPException(409, 'Customer creation returned unexpected roles. Check the directory before converting again.')
        customer_id = created['id']
    title = (payload.title or '').strip() or 'Live chat with %s' % (visitor_name or 'website visitor')
    transcript = format_transcript(session, visitor_name) + '\n\n' + marker
    data = {'title': title, 'group_id': payload.group_id, 'customer_id': customer_id,
            'priority_id': payload.priority_id, 'state': 'open',
            'article': {'subject': title, 'body': transcript, 'content_type': 'text/plain',
                        'type': 'note', 'sender': 'Agent', 'internal': True}}
    unconfirmed = HTTPException(409, 'Ticket creation was not confirmed. Check the queue before converting again.')
    try:
        response = user.client.post('/api/v1/tickets', params={'expand': 'true'}, json=data)
    except httpx.HTTPError:
        _settle_conversion(request, key, 'unknown')
        raise unconfirmed from None
    if response.status_code not in (200, 201):
        # A 4xx is Zammad refusing it: nothing was made. A 5xx may have landed.
        _settle_conversion(request, key, 'rejected' if response.status_code < 500 else 'unknown')
        raise unconfirmed
    try:
        native = response.json()
    except ValueError:
        native = None
    if not isinstance(native, dict) or type(native.get('id')) is not int or native['id'] <= 0:
        _settle_conversion(request, key, 'unknown')
        raise unconfirmed
    # Committed on its own first: if linking the chat fails below, a retry adopts this ticket instead of making one.
    with request.app.state.sessions.begin() as db:
        db.execute(update(NativeAction).where(NativeAction.id == key)
                   .values(status='posted', ticket_id=native['id']))
    return _record_conversion(request, session_id, key, native, payload.group_id, customer_id, user)


def _record_conversion(request, session_id, key, native, group_id, customer_id, user, recovered=False):
    """Link the chat to the ticket made for it and mark the receipt posted, in one transaction."""
    with request.app.state.sessions.begin() as db:
        action = db.get(NativeAction, key)
        if action is not None:
            action.status, action.ticket_id = 'posted', native['id']
        again = db.get(WorkspaceRecord, _conversion_id(session_id))
        if again is not None:
            data_again = dict(again.data or {})
            return {'session_id': session_id, 'ticket_id': data_again.get('ticket_id'),
                    'ticket_number': data_again.get('ticket_number'), 'duplicate': True,
                    'already_converted': True}
        session_row = _load_session(db, session_id)
        updated = link_ticket(dict(session_row.data or {}), native['id'])
        session_row.data = updated
        session_row.updated_at = utcnow()
        session_row.version += 1
        conversion = WorkspaceRecord(id=_conversion_id(session_id), kind='chat_conversions',
                                     group_id=group_id, ticket_id=native['id'],
                                     author_id=user.id,
                                     data={'ticket_id': native['id'],
                                           'ticket_number': native.get('number'),
                                           'customer_id': customer_id,
                                           'session_id': session_id})
        db.add(conversion)
        db.flush()
        _audit(db, session_row, user, 'chat.converted_to_ticket',
               {'ticket_id': native['id'], 'customer_id': customer_id, **({'recovered': True} if recovered else {})})
    return {'session_id': session_id, 'ticket_id': native['id'],
            'ticket_number': native.get('number'), 'duplicate': recovered,
            'already_converted': False,
            'ticket': ticket_summary(native)}
