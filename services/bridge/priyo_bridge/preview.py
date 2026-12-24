"""Preview-only sample workspace backend.

This is the fake native (Zammad) service and the synthetic seed data that
``scripts/preview_workspace.py`` runs locally on 127.0.0.1:8111, moved into
the bridge package so the real bridge can serve the same sample workspace
in-process on Vercel, where there is no second process, no second port and
no real Zammad.

How it works on Vercel (preview mode only, ``BRIDGE_PREVIEW=true``):

* ``api.create_app`` sets ``app.state.native_transport`` to
  ``preview_transport()`` — an ``httpx.MockTransport`` whose handler is
  :func:`preview_native_handler`. Every bridge call that would normally
  talk to Zammad (``native.identity``, portal, widget, ...) then hits
  :func:`dispatch_preview_native` in-process instead. This is the same
  injection point the bridge tests already use.
* The bridge also runs ``migrate`` + :func:`seed` on startup in preview
  mode, against a SQLite database (``BRIDGE_DATABASE_URL``), so the
  workspace modules (incidents, approvals, forms, ...) have sample rows.
* ``/cx/preview/session`` (registered in ``api.py``, preview only) sets
  the ``priyo_preview=sample-supervisor`` cookie, exactly like the local
  preview app. The frontend's "Open sample workspace" button uses it.

Safety: this module is inert unless ``config.preview`` is true. It holds
only synthetic data (``*.example.invalid`` addresses, sample ticket
numbers), never real customer data, and it is never reachable in
production because the preview routes return 404 and no preview
transport is installed when preview mode is off.
"""

import base64
import hashlib
import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import httpx

from .db import WorkspaceAudit, WorkspaceRecord, utcnow

PREVIEW_COOKIE_NAME = 'priyo_preview'
PREVIEW_AGENT_COOKIE = 'sample-supervisor'
PREVIEW_CUSTOMER_COOKIE = 'sample-customer'

PEOPLE = {3: 'Nadia Rahman', 4: 'Sadia Islam', 7: 'Rafi Ahmed', 8: 'Mehedi Hasan', 12: 'Tasnim Akter', 16: 'Imran Khan'}
GROUPS = [{'id': 1, 'name': 'Customer support', 'active': True}, {'id': 2, 'name': 'Specialist operations', 'active': True}]
CUSTOMERS = {30: ('Amina Begum', 'amina@example.invalid'), 31: ('Nabil Hassan', 'nabil@example.invalid'), 32: ('Farhan Ahmed', 'farhan@example.invalid'), 33: ('Nusrat Jahan', 'nusrat@example.invalid'), 34: ('Arif Rahman', 'arif@example.invalid'), 35: ('Jannat Islam', 'jannat@example.invalid')}
PREVIEW_CUSTOMER_DETAILS = {}
PREVIEW_REPLY_READ_DELAY = 0
PREVIEW_SAVED_REPLIES = [
    {'id': 1, 'name': 'Payment investigation acknowledgement', 'keywords': 'payment follow-up', 'active': True, 'group_ids': [], 'content': '<p>Hello #{ticket.customer.firstname},</p><p>Thank you for contacting us about case ##{ticket.number}. We are checking the details and will update you in this conversation.</p>'},
    {'id': 2, 'name': 'ব্যক্তিগত তদন্ত নোট', 'keywords': 'internal Bengali', 'active': True, 'group_ids': [1], 'content': '<p>অভ্যন্তরীণ নোট: প্রাসঙ্গিক তথ্য যাচাই করে পরবর্তী পদক্ষেপ ঠিক করুন।</p>'},
    {'id': 3, 'name': 'Native-only dynamic reply', 'keywords': 'unsupported', 'active': True, 'group_ids': [], 'content': '<p>Review #{config.product_name} before sending.</p>'},
    {'id': 4, 'name': 'Specialist handover', 'keywords': 'specialist', 'active': True, 'group_ids': [2], 'content': '<p>Internal specialist investigation summary.</p>'},
]

SAMPLE_FILE = b'Priyo CX synthetic attachment for local preview.\n'


def _build_sample_tickets():
    """Fresh copies of the sample tickets/messages/files (see reset below)."""
    tickets = []
    messages = {}
    files = {}
    for i, (title, channel, state, owner, priority) in enumerate([
        ('Payment confirmation taking longer than expected', 'email', 'open', 7, '3 high'),
        ('Help updating verification details', 'whatsapp message', 'open', 3, '2 normal'),
        ('Cannot receive the sign-in code', 'chat', 'new', 1, '3 high'),
        ('Question about my account settings', 'email', 'open', 3, '2 normal'),
        ('A refund is still showing as pending', 'telegram personal-message', 'pending reminder', 4, '2 normal'),
        ('Thank you for helping with my account', 'facebook feed comment', 'closed', 7, '1 low')]):
        id = 101 + i
        customer = 30 + i
        created = (utcnow() - timedelta(minutes=48 - i * 5)).isoformat()
        tickets.append({'id': id, 'number': str(10430 + i), 'title': title, 'group_id': 1, 'group': 'Customer support', 'owner_id': owner, 'owner': PEOPLE.get(owner, 'Unassigned'), 'customer_id': customer, 'customer': CUSTOMERS[customer][0], 'state': state, 'state_type': state, 'state_id': {'new': 1, 'open': 2, 'pending reminder': 3, 'closed': 4}[state], 'priority': priority, 'priority_id': int(priority[0]), 'created_at': created, 'updated_at': created, 'escalation_at': None, 'create_article_type': channel})
        customer_body = ['Hi, I completed a payment about an hour ago, but the confirmation has not appeared in my account. Could you help me check it?', 'I need to update my verification details. Which documents should I provide?', 'I have tried requesting a sign-in code twice, but nothing has arrived yet.', 'Where can I update the notification preferences for my account?', 'My refund was confirmed yesterday. Can you check when it will appear?', 'Everything is working now. Thank you for your help!'][i]
        messages[id] = [{'id': id * 10, 'ticket_id': id, 'created_at': created, 'created_by_id': customer, 'from': CUSTOMERS[customer][0], 'to': 'Priyo Support', 'subject': title, 'type': channel, 'sender': 'Customer', 'internal': False, 'body': customer_body, 'content_type': 'text/plain', 'attachments': []}]
        if i == 0:
            for j, (body, sender, internal) in enumerate([('Hi Amina, thanks for letting us know. I’m checking the payment status with our team. Please avoid making another payment while we investigate.', 'Agent', False), ('Thank you. The payment reference is SAMPLE-TX-0142. Please let me know if you need anything else.', 'Customer', False), ('Matched to the payment processing incident. Follow up once the pending queue has cleared.', 'Agent', True)], 1):
                messages[id].append({'id': id * 10 + j, 'ticket_id': id, 'created_at': (utcnow() - timedelta(minutes=35 - j * 8)).isoformat(), 'created_by_id': customer if sender == 'Customer' else 7, 'from': CUSTOMERS[customer][0] if sender == 'Customer' else 'Rafi Ahmed', 'to': 'Priyo Support' if sender == 'Customer' else CUSTOMERS[customer][1], 'subject': title, 'type': channel if not internal else 'note', 'sender': sender, 'internal': internal, 'body': body, 'content_type': 'text/plain', 'attachments': []})
    messages[101][0]['attachments'] = [{'id': 1, 'filename': 'sample-attachment.txt', 'size': len(SAMPLE_FILE)}]
    files[101, messages[101][0]['id'], 1] = SAMPLE_FILE
    return tickets, messages, files


PREVIEW_TICKETS, PREVIEW_MESSAGES, PREVIEW_FILES = _build_sample_tickets()


def reset_preview_state():
    """Rebuild the in-memory sample tickets/messages (tests only).

    The fake native keeps its state in module globals, so a test that
    creates a sample ticket would otherwise leak into the next test.
    """
    global PREVIEW_TICKETS, PREVIEW_MESSAGES, PREVIEW_FILES
    PREVIEW_TICKETS, PREVIEW_MESSAGES, PREVIEW_FILES = _build_sample_tickets()
    PREVIEW_CUSTOMER_DETAILS.clear()


def scan_sample(content):
    # Only the known synthetic fixture is allowed through this preview-only stub.
    if content != SAMPLE_FILE:
        from fastapi import HTTPException
        raise HTTPException(422, 'Use the sample-attachment.txt file from ticket #10430 in this preview.')


@dataclass
class PreviewNativeResult:
    """One fake-native response, before it is wrapped for a transport."""

    status: int = 200
    headers: dict = field(default_factory=dict)
    content_type: str = 'application/json'
    json_body: object = None
    raw_body: bytes | None = None

    def to_httpx_response(self) -> httpx.Response:
        if self.raw_body is not None:
            return httpx.Response(self.status, headers={'content-type': self.content_type, **self.headers}, content=self.raw_body)
        return httpx.Response(self.status, headers={'content-type': self.content_type, **self.headers}, json=self.json_body)


def _json(status, payload):
    return PreviewNativeResult(status=status, json_body=payload)


def _html(status, text):
    return PreviewNativeResult(status=status, content_type='text/html', raw_body=text.encode())


def _bytes(status, content):
    return PreviewNativeResult(status=status, content_type='application/octet-stream', raw_body=content)


def _redirect(location):
    return PreviewNativeResult(status=302, headers={'location': location}, raw_body=b'')


def _parse_cookies(header):
    cookies = {}
    for part in (header or '').split(';'):
        if '=' in part:
            key, value = part.strip().split('=', 1)
            cookies[key.strip()] = value.strip()
    return cookies


class _Query:
    """Multi-value query params, Starlette-style (.get / .getlist)."""

    def __init__(self, items):
        self._items = dict(items)

    def get(self, key, default=None):
        values = self._items.get(key)
        return values[0] if values else default

    def getlist(self, key):
        return list(self._items.get(key, []))


def dispatch_preview_native(method, path, query, cookies, body):
    """Route one fake-native request. ``path`` has no leading slash.

    This is the request logic of the ``native`` FastAPI app in
    ``scripts/preview_workspace.py``, factored out so the same sample
    service can run as a FastAPI app locally and as an in-process
    ``httpx.MockTransport`` handler on Vercel. Keep the two in sync:
    the FastAPI app in ``scripts/preview_workspace.py`` is a thin
    adapter over this function.
    """
    query = query if isinstance(query, _Query) else _Query(query or {})
    if path == 'help':
        return _redirect('/help/en-us')
    if path == 'help/en-us':
        return _html(200, """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Priyo Help Centre</title>
<link rel="stylesheet" href="/help/assets/help.css"></head><body>
<header class="help-header"><div class="help-header-in"><a class="help-brand" href="/help/en-us"><span class="help-logo" aria-hidden="true">P</span>Priyo Help Centre</a>
<nav class="help-nav" aria-label="Help"><a href="/help/en-us" aria-current="page">Help home</a><a href="/priyo/workspace/#portal">My requests</a><a href="/priyo/workspace/#tickets">Staff sign-in</a></nav></div></header>
<main><h1>Priyo Help Centre</h1><p>Local preview · sample help articles. Published articles are open to everyone — no sign-in needed.</p>
<form class="help-search" action="/help/en-us" method="get" role="search"><label for="q" hidden>Search help articles</label><input id="q" name="q" type="search" placeholder="Search help articles…" aria-label="Search help articles"> <button type="submit">Search</button></form>
<h2>Categories</h2><div class="help-categories"><section class="help-category"><h2><a href="/help/en-us/1">Customer support</a></h2><p class="help-count">2 Articles</p><ul>
<li><a href="/help/en-us/1/1">Checking a delayed payment confirmation</a></li>
<li><a href="/help/en-us/1/2">Troubleshooting a missing sign-in code</a></li></ul></section></div>
<section class="help-contact"><h2>Still need help?</h2><p><a class="help-cta" href="/priyo/workspace/#portal?new=1">New support request</a></p></section></main>
<footer class="help-footer"><div class="help-footer-in"><span>Priyo Support · Times shown in Asia/Dhaka.</span><a href="/help/en-us">Help home</a><a href="/priyo/workspace/#portal">My requests</a><a href="/priyo/workspace/#tickets">Staff sign-in</a></div></footer>
</body></html>""")
    if path.startswith('help/en-us/1/'):
        articles = {1: 'Check your payment history and keep the transaction reference.', 2: 'Confirm your contact details and keep your sign-in code private.'}
        try:
            id = int(path.rsplit('/', 1)[1])
        except ValueError:
            return _json(404, {})
        if id not in articles:
            return _json(404, {})
        return _html(200, f'<article><div class="article-content"><p>{articles[id]}</p></div></article>')
    if method == 'POST' and path == 'api/v1/knowledge_bases/search':
        query_text = ((body or {}).get('query') or '').casefold()
        items = [
            {'title': 'Checking a delayed payment confirmation', 'body': 'Check your payment history and keep the transaction reference.'},
            {'title': 'Troubleshooting a missing sign-in code', 'body': 'Confirm your contact details and keep your sign-in code private.'},
        ]
        return _json(200, {'details': [
            {**row, 'type': 'KnowledgeBase::Answer::Translation', 'url': f'/help/en-us/1/{i}'}
            for i, row in enumerate(items, 1)
            if query_text in (row['title'] + ' ' + row['body']).casefold()
        ]})
    if method == 'POST' and path == 'api/v1/knowledge_bases/init':
        if cookies.get(PREVIEW_COOKIE_NAME) != PREVIEW_AGENT_COOKIE:
            return _json(401, {})
        data = body or {}
        titles = ['Checking a delayed payment confirmation', 'Helping a customer update verification details', 'Troubleshooting a missing sign-in code']
        bodies = ['Sample procedure for interface review.\n\n1. Confirm the customer’s payment reference.\n2. Check the current processing status.\n3. Review any active incident before giving a timeline.\n4. Record the findings and agree on the next update.', 'Sample procedure for interface review.\n\nExplain which approved verification route to use. Never request a password or sign-in code. Record the customer’s question without copying identity documents into a public reply.', 'Sample procedure for interface review.\n\nConfirm the delivery channel and whether the customer requested the code recently. Avoid requesting repeated codes too quickly. Escalate persistent delivery failures with the time and channel.']
        assets = {'KnowledgeBase': {'1': {'id': 1, 'active': True}}, 'KnowledgeBaseCategory': {'1': {'id': 1, 'knowledge_base_id': 1}}, 'KnowledgeBaseCategoryTranslation': {'1': {'id': 1, 'category_id': 1, 'kb_locale_id': 1, 'title': 'Customer support'}}}
        assets['KnowledgeBase::Locale'] = {'1': {'id': 1, 'knowledge_base_id': 1, 'system_locale_id': 1, 'primary': True, 'active': True}}
        assets['KnowledgeBase::Translation'] = {'1': {'id': 1, 'kb_locale_id': 1, 'title': 'Priyo Knowledge Base', 'footer_note': '© Priyo'}}
        assets['KnowledgeBaseAnswer'] = {str(i): {'id': i, 'category_id': 1, 'published_at': '2026-11-20T08:00:00Z'} for i in range(1, 4)}
        assets['KnowledgeBaseAnswer']['2'].update(published_at=None, internal_at='2026-11-20T08:00:00Z')
        assets['KnowledgeBaseAnswerTranslation'] = {str(i): {'id': i, 'answer_id': i, 'content_id': i, 'title': titles[i - 1], 'kb_locale_id': 1, 'updated_at': '2026-11-25T08:00:00Z'} for i in range(1, 4)}
        assets['KnowledgeBaseAnswerTranslationContent'] = {str(i): {'id': i, 'body': bodies[i - 1]} for i in data.get('answer_translation_content_ids', []) if i in range(1, 4)}
        return _json(200, assets)
    if method == 'POST' and path == 'api/v1/users':
        if cookies.get(PREVIEW_COOKIE_NAME) != PREVIEW_AGENT_COOKIE:
            return _json(401, {})
        data = body or {}
        if any(email.lower() == data['email'].lower() for _, email in CUSTOMERS.values()):
            return _json(422, {'error': 'Email already exists'})
        id = max(CUSTOMERS) + 1
        CUSTOMERS[id] = (' '.join(filter(None, [data['firstname'], data['lastname']])), data['email'])
        PREVIEW_CUSTOMER_DETAILS[id] = {**data, 'id': id, 'created_at': utcnow().isoformat()}
        return _json(201, PREVIEW_CUSTOMER_DETAILS[id])
    if method == 'POST' and path == 'api/v1/tickets':
        mode = cookies.get(PREVIEW_COOKIE_NAME)
        if mode not in (PREVIEW_AGENT_COOKIE, PREVIEW_CUSTOMER_COOKIE):
            return _json(401, {})
        data = body or {}
        customer_id = 33 if mode == PREVIEW_CUSTOMER_COOKIE else data['customer_id']
        if mode == PREVIEW_CUSTOMER_COOKIE and (data['group_id'] != 1 or data['article']['type'] != 'web' or data['article']['internal'] is not False):
            return _json(422, {})
        data.setdefault('priority_id', 2)
        id = max(r['id'] for r in PREVIEW_TICKETS) + 1
        created = utcnow().isoformat()
        ticket = {'id': id, 'number': str(10430 + id - 101), 'title': data['title'], 'group_id': data['group_id'], 'group': next(g['name'] for g in GROUPS if g['id'] == data['group_id']), 'owner_id': 1, 'owner': 'Unassigned', 'customer_id': customer_id, 'customer': CUSTOMERS[customer_id][0], 'state': data.get('state', 'new'), 'state_type': data.get('state', 'new'), 'state_id': 2 if data.get('state') == 'open' else 1, 'priority_id': data['priority_id'], 'priority': {1: '1 low', 2: '2 normal', 3: '3 high'}[data['priority_id']], 'created_at': created, 'updated_at': created, 'escalation_at': None, 'create_article_type': data['article']['type']}
        PREVIEW_TICKETS.append(ticket)
        row = {**data['article'], 'id': id * 10, 'ticket_id': id, 'created_at': created, 'created_by_id': 33 if mode == PREVIEW_CUSTOMER_COOKIE else 3, 'from': CUSTOMERS[customer_id][0] if data['article']['sender'] == 'Customer' else data['article'].get('from', PEOPLE[3]), 'to': data['article'].get('to', 'Priyo Support'), 'attachments': []}
        _save_sample_attachments(data['article'], row)
        PREVIEW_MESSAGES[id] = [row]
        return _json(201, ticket)
    if method == 'POST' and path == 'api/v1/ticket_articles':
        customer_session = cookies.get(PREVIEW_COOKIE_NAME) == PREVIEW_CUSTOMER_COOKIE
        if cookies.get(PREVIEW_COOKIE_NAME) not in (PREVIEW_AGENT_COOKIE, PREVIEW_CUSTOMER_COOKIE):
            return _json(401, {})
        data = body or {}
        id = data['ticket_id']
        if customer_session:
            if not any(row['id'] == id and row['customer_id'] == 33 for row in PREVIEW_TICKETS):
                return _json(403, {})
            data.update(sender='Customer', type='web', internal=False)
        import time as _time
        row = {**data, 'id': int(_time.time() * 1000000), 'created_at': utcnow().isoformat(), 'created_by_id': 33 if customer_session else 3, 'from': CUSTOMERS[33][0] if customer_session else 'Nadia Rahman', 'attachments': []}
        _save_sample_attachments(data, row)
        PREVIEW_MESSAGES.setdefault(id, []).append(row)
        for ticket in PREVIEW_TICKETS:
            if ticket['id'] == id:
                ticket['updated_at'] = row['created_at']
                if row.get('internal') is False:
                    if row.get('sender') == 'Customer':
                        ticket['last_contact_customer_at'] = row['created_at']
                    else:
                        ticket['last_contact_agent_at'] = row['created_at']
        return _json(201, row)
    if method == 'PUT' and path.startswith('api/v1/tickets/'):
        if cookies.get(PREVIEW_COOKIE_NAME) != PREVIEW_AGENT_COOKIE:
            return _json(401, {})
        try:
            id = int(path.rsplit('/', 1)[1])
        except ValueError:
            return _json(404, {})
        data = body or {}
        ticket = next((t for t in PREVIEW_TICKETS if t['id'] == id), None)
        if not ticket:
            return _json(404, {})
        prev_state_id = ticket.get('state_id')
        ticket.update(data)
        ticket['updated_at'] = utcnow().isoformat()
        ticket['state'] = {1: 'new', 2: 'open', 3: 'pending reminder', 4: 'closed'}[ticket['state_id']]
        ticket['state_type'] = ticket['state']
        ticket['owner'] = PEOPLE.get(ticket['owner_id'], 'Unassigned')
        ticket['priority'] = {1: '1 low', 2: '2 normal', 3: '3 high'}[ticket['priority_id']]
        if ticket['state'] == 'closed':
            if ticket.get('state_id') != prev_state_id or not ticket.get('last_close_at'):
                ticket['last_close_at'] = ticket['updated_at']
            if not ticket.get('close_at'):
                ticket['close_at'] = ticket['updated_at']
        return _json(200, ticket)
    if method == 'GET' and path.startswith('api/v1/'):
        return _dispatch_native_get(path[len('api/v1/'):], query, cookies)
    return _json(404, {})


def _save_sample_attachments(data, row):
    for index, attachment in enumerate(data.get('attachments', []), 1):
        content = base64.b64decode(attachment['data'])
        PREVIEW_FILES[row['ticket_id'], row['id'], index] = content
        row['attachments'].append({'id': index, 'filename': attachment['filename'], 'size': len(content)})


def _dispatch_native_get(path, query, cookies):
    customer_session = cookies.get(PREVIEW_COOKIE_NAME) == PREVIEW_CUSTOMER_COOKIE
    if cookies.get(PREVIEW_COOKIE_NAME) not in (PREVIEW_AGENT_COOKIE, PREVIEW_CUSTOMER_COOKIE):
        return _json(401, {'error': 'No sample session'})
    if customer_session:
        if path == 'users/me':
            return _json(200, {'id': 33, 'active': True, 'firstname': 'Nusrat', 'lastname': 'Jahan', 'role_ids': [2], 'group_ids': {}})
        if path == 'roles/2':
            return _json(200, {'id': 2, 'active': True, 'permissions': ['ticket.customer']})
        if path == 'signshow':
            return _json(200, {'session': {'id': 33}, 'config': {'customer_ticket_create': True, 'customer_ticket_create_group_ids': [1]}})
        if path == 'groups':
            return _json(200, [{**group, 'active': True} for group in GROUPS])
        allowed = path == 'tickets/search' or path.startswith(('tickets/', 'ticket_articles/by_ticket/', 'ticket_attachment/'))
        if not allowed:
            return _json(403, {})
    if path in ('text_modules', 'text_modules/search'):
        rows = [r for r in PREVIEW_SAVED_REPLIES if query.get('query', '').lower() in (r['name'] + ' ' + r['keywords']).lower()]
        page = int(query.get('page', '1'))
        size = int(query.get('per_page', '20'))
        return _json(200, rows[(page - 1) * size:page * size])
    if path.startswith('text_modules/'):
        if PREVIEW_REPLY_READ_DELAY:
            time.sleep(PREVIEW_REPLY_READ_DELAY)
        found = next((r for r in PREVIEW_SAVED_REPLIES if str(r['id']) == path.rsplit('/', 1)[1]), None)
        return _json(200, found) if found is not None else _json(404, {})
    if path == 'roles':
        return _json(200, [{'id': 2, 'active': True, 'default_at_signup': True, 'permissions': ['ticket.customer', 'user_preferences']}])
    if path == 'signshow':
        return _json(200, {'config': {'chat': True}, 'assets': {'TicketArticleType': {str(i): {'id': i, 'name': name} for i, name in enumerate(['email', 'whatsapp message', 'facebook feed post', 'facebook feed comment', 'facebook direct-message', 'telegram personal-message', 'sms', 'phone', 'web', 'twitter status', 'twitter direct-message', 'chat'], 1)}, 'TicketStateType': {str(i): {'id': i, 'name': name} for i, name in [(1, 'new'), (2, 'open'), (3, 'pending reminder'), (4, 'closed')]}, 'TicketState': {str(i): {'id': i, 'state_type_id': i} for i in range(1, 5)}}})
    if path == 'ticket_overview':
        return _json(200, {'form_meta': {'dependencies': {'group_id': {str(id): {'owner_id': list(PEOPLE)} for id in (1, 2)}}}})
    if path == 'users/me':
        return _json(200, {'id': 3, 'active': True, 'firstname': 'Nadia', 'lastname': 'Rahman', 'role_ids': [1], 'group_ids': {'1': ['full'], '2': ['full']}})
    if path.startswith('roles/'):
        return _json(200, {'id': 1, 'active': True, 'permissions': ['ticket.agent', 'admin.role', 'chat.agent']})
    if path == 'users/search' and query.get('permissions[]') == 'ticket.customer':
        return _json(200, [{**{'id': id, 'active': True, 'firstname': name.split()[0], 'lastname': ' '.join(name.split()[1:]), 'email': email}, **PREVIEW_CUSTOMER_DETAILS.get(id, {})} for id, (name, email) in CUSTOMERS.items() if query.get('query', '').lower() in (name + ' ' + email).lower() and (not query.get('ids[]') or str(id) == query.get('ids[]'))])
    if path == 'users/search':
        return _json(200, [{'id': id, 'active': True, 'role_ids': [1] if id in (3, 4) else [2], 'firstname': name.split()[0], 'lastname': ' '.join(name.split()[1:])} for id, name in PEOPLE.items() if query.get('query', '').lower() in name.lower() and (not query.get('ids[]') or str(id) == query.get('ids[]')) and (query.get('permissions[]') != 'admin.role' or id in (3, 4))])
    if path == 'users':
        return _json(200, [{**{'id': id, 'active': True, 'role_ids': [2], 'firstname': name.split()[0], 'lastname': ' '.join(name.split()[1:]), 'email': email}, **PREVIEW_CUSTOMER_DETAILS.get(id, {})} for id, (name, email) in CUSTOMERS.items()] + [{'id': id, 'active': True, 'role_ids': [1], 'firstname': name.split()[0], 'lastname': ' '.join(name.split()[1:])} for id, name in PEOPLE.items()])
    if path.startswith('users/') and path.rsplit('/', 1)[1].isdigit() and int(path.rsplit('/', 1)[1]) in CUSTOMERS:
        id = int(path.rsplit('/', 1)[1])
        name, email = CUSTOMERS[id]
        if id in PREVIEW_CUSTOMER_DETAILS:
            return _json(200, PREVIEW_CUSTOMER_DETAILS[id])
        return _json(200, {'id': id, 'active': True, 'firstname': name.split()[0], 'lastname': ' '.join(name.split()[1:]), 'email': email, 'phone': '+880 1XXX XXX XXX', 'created_at': '2026-05-14T08:00:00Z', 'organization_id': None})
    if path.startswith('users/'):
        try:
            id = int(path.rsplit('/', 1)[1])
        except ValueError:
            return _json(404, {})
        return _json(200, {'id': id, 'active': id in PEOPLE, 'firstname': PEOPLE.get(id, 'Unknown').split()[0], 'lastname': ' '.join(PEOPLE.get(id, 'Unknown').split()[1:])})
    if path == 'groups':
        return _json(200, GROUPS)
    if path.startswith('groups/'):
        return _json(200, {**GROUPS[int(path.rsplit('/', 1)[1]) - 1], 'email_address_id': 1})
    if path.startswith('email_addresses/'):
        return _json(200, {'id': 1, 'email': 'support@priyo.example.invalid', 'active': True})
    if path == 'ticket_states':
        return _json(200, [{'id': i, 'name': name, 'active': True, 'state_type': name} for i, name in [(1, 'new'), (2, 'open'), (3, 'pending reminder'), (4, 'closed')]])
    if path == 'ticket_priorities':
        return _json(200, [{'id': i, 'name': name, 'active': True} for i, name in [(1, '1 low'), (2, '2 normal'), (3, '3 high')]])
    if path.startswith('ticket_attachment/'):
        if customer_session:
            keys = path.split('/')[1:]
            if not all(value.isdigit() for value in keys) or len(keys) != 3:
                return _json(404, {})
            case, article, file = map(int, keys)
            own = next((row for row in PREVIEW_TICKETS if row['id'] == case and row['customer_id'] == 33), None)
            public = next((row for row in PREVIEW_MESSAGES.get(case, []) if row['id'] == article and row['internal'] is False and any(a['id'] == file for a in row['attachments'])), None)
            if not own or not public:
                return _json(403, {})
        keys = path.split('/')[1:]
        content = PREVIEW_FILES.get(tuple(map(int, keys))) if all(key.isdigit() for key in keys) else None
        return _bytes(200, content) if content is not None else _json(404, {})
    if path.startswith('ticket_articles/by_ticket/'):
        case = int(path.rsplit('/', 1)[1])
        if customer_session and not any(row['id'] == case and row['customer_id'] == 33 for row in PREVIEW_TICKETS):
            return _json(403, {})
        return _json(200, [row for row in PREVIEW_MESSAGES.get(case, []) if not customer_session or row['internal'] is False])
    if path.startswith('tickets/') and path != 'tickets/search':
        try:
            id = int(path.rsplit('/', 1)[1])
        except ValueError:
            return _json(404, {})
        if customer_session and not any(row['id'] == id and row['customer_id'] == 33 for row in PREVIEW_TICKETS):
            return _json(403, {})
        found = next((row for row in PREVIEW_TICKETS if row['id'] == id), None)
        if found:
            return _json(200, found)
        return _json(200, {'id': id, 'group_id': 1 if id < 200 else 2, 'title': 'Sample support case', 'customer_id': 30, 'updated_at': utcnow().isoformat()}) if 100 <= id <= 299 else _json(404, {})
    if path in ('tickets', 'tickets/search'):
        query_text = query.get('query', '')
        rows = [row for row in PREVIEW_TICKETS if not customer_session or row['customer_id'] == 33]
        type_names = ['email', 'whatsapp message', 'facebook feed post', 'facebook feed comment', 'facebook direct-message', 'telegram personal-message', 'sms', 'phone', 'web', 'twitter status', 'twitter direct-message', 'chat']
        ids = query.getlist('condition[ticket.create_article_type_id][value][]')
        if ids:
            allowed = {name for i, name in enumerate(type_names, 1) if str(i) in ids}
            rows = [r for r in rows if r.get('create_article_type') in allowed]
        for field in ('state_id', 'group_id', 'customer_id', 'owner_id', 'priority_id', 'id'):
            values = query.getlist('condition[ticket.' + field + '][value][]')
            if values:
                rows = [r for r in rows if str(r.get(field)) in values]
        if 'state_type:closed' in query_text:
            rows = [r for r in rows if r['state'] == 'closed']
        elif 'state_type:' in query_text and 'state_type:open' not in query_text:
            rows = [r for r in rows if r['state'] in ('pending reminder', 'pending action')]
        elif 'state_type:' in query_text:
            rows = [r for r in rows if r['state'] != 'closed' and ('pending reminder' in query_text or r['state'] != 'pending reminder')]
        match = re.search(r'owner_id:(\d+)', query_text)
        if match:
            rows = [r for r in rows if r['owner_id'] == int(match.group(1))]
        if 'priority_id:3' in query_text:
            rows = [r for r in rows if r['priority_id'] == 3]
        customer_match = re.search(r'customer_id:(\d+)', query_text)
        if customer_match:
            rows = [r for r in rows if r['customer_id'] == int(customer_match.group(1))]
        group_match = re.search(r'group_id:(\d+)', query_text)
        if group_match:
            rows = [r for r in rows if r['group_id'] == int(group_match.group(1))]
        ticket_match = re.search(r'(?<![\w_])id:(\d+)', query_text)
        if ticket_match:
            rows = [r for r in rows if r['id'] == int(ticket_match.group(1))]
        for expression in re.findall(r'\(([^()]*)\)', query_text):
            if not re.search(r'\w+:', expression):
                needle = expression.strip(' "').casefold()
                rows = [r for r in rows if needle in (r['title'] + ' ' + r['customer'] + ' ' + r['number']).casefold()]
        if query_text != '*' and not re.search(r'[():]', query_text):
            needle = query_text.strip(' "*').casefold()
            rows = [r for r in rows if needle in (r['title'] + ' ' + r['customer'] + ' ' + r['number']).casefold()]
        if query.get('only_total_count') == 'true':
            return _json(200, {'total_count': len(rows)})
        rows.sort(key=lambda r: r['updated_at'], reverse=True)
        page = int(query.get('page', 1))
        size = int(query.get('per_page', 30))
        return _json(200, rows[(page - 1) * size:page * size])
    return _json(404, {})


def preview_native_handler(request: httpx.Request) -> httpx.Response:
    """httpx transport handler: route a native request to the fake native."""
    import json as _json_module
    cookies = _parse_cookies(request.headers.get('cookie', ''))
    params = {}
    for key, value in request.url.params.multi_items():
        params.setdefault(key, []).append(value)
    body = None
    if request.content:
        try:
            body = _json_module.loads(request.content)
        except ValueError:
            body = None
    result = dispatch_preview_native(request.method, request.url.path.lstrip('/'), _Query(params), cookies, body)
    return result.to_httpx_response()


def preview_transport():
    """The in-process fake native, as an httpx transport for the bridge."""
    return httpx.MockTransport(preview_native_handler)


def seed(sessions):
    """Seed the bridge database with synthetic workspace records.

    Copied from ``scripts/preview_workspace.py`` unchanged. Only called
    in preview mode, and only when the database is empty (see
    ``api.create_app`` lifespan), so a redeploy never duplicates rows.
    """
    stamp = utcnow()
    with sessions.begin() as db:
        def add(kind, data, group=1, ticket=None, author=3, minutes=0):
            id = secrets.token_hex(16)
            created = stamp - timedelta(minutes=minutes)
            db.add(WorkspaceRecord(id=id, kind=kind, group_id=group, ticket_id=ticket, author_id=author, data=data, created_at=created, updated_at=created))
            db.flush()
            db.add(WorkspaceAudit(id=secrets.token_hex(16), record_id=id, actor_id=author, action='created', detail={'sample': True}, created_at=created))
            return id
        incidents = [('Delayed payment confirmations', 'major', 'identified', 3, 'Some customers are waiting longer for a payment confirmation. The team has isolated a delayed processing queue and is checking the affected cases.'), ('Intermittent sign-in errors', 'critical', 'investigating', 12, 'Collecting affected sessions and confirming whether retries succeed. Support agents should preserve the error details on each linked case.'), ('Document uploads timing out', 'major', 'monitoring', 8, 'The upload service has recovered. Continue monitoring new submissions and follow up on cases that still need documents.'), ('Verification email delays', 'minor', 'investigating', 16, 'Reviewing delivery queues and bounced addresses before recommending another attempt.'), ('Help center search unavailable', 'minor', 'resolved', 3, 'Search indexing has recovered and article access is working normally.')]
        for i, (title, severity, status, coordinator, summary) in enumerate(incidents):
            add('incidents', {'title': title, 'severity': severity, 'status': status, 'coordinator_id': coordinator, 'summary': summary, 'resolution': 'Index rebuild completed and sample searches verified.' if status == 'resolved' else ''}, minutes=i * 37 + 8)
        add('approvals', {'title': 'Approve a case correction', 'reason': 'The supporting evidence has been collected. Please review the proposed correction before the specialist team proceeds.', 'approver_ids': [3, 4], 'status': 'pending', 'decisions': []}, ticket=101, author=7, minutes=30)
        add('approvals', {'title': 'Release a customer update', 'reason': 'The incident update is ready for a supervisor review.', 'approver_ids': [3], 'status': 'pending', 'decisions': []}, ticket=102, author=12, minutes=50)
        add('approvals', {'title': 'Confirm a document exception', 'reason': 'The submitted document has been reviewed by the specialist team.', 'approver_ids': [3], 'status': 'approved', 'decisions': [{'actor_id': 3, 'decision': 'approved', 'comment': 'The evidence is sufficient for the documented exception.', 'created_at': (stamp - timedelta(hours=2)).isoformat()}]}, ticket=103, author=8, minutes=140)
        add('approvals', {'title': 'Approve a refund exception', 'reason': 'The refund is outside the usual window. Please confirm the exception before the payment team releases it.', 'approver_ids': [3, 4], 'status': 'pending', 'decisions': []}, ticket=105, author=7, minutes=160)
        add('approvals', {'title': 'Release the incident update', 'reason': 'The sign-in incident update is drafted and ready for a supervisor review.', 'approver_ids': [3], 'status': 'pending', 'decisions': []}, ticket=103, author=12, minutes=200)
        fields = [{'key': 'issue_type', 'label': 'What does the customer need help with?', 'type': 'select', 'required': True, 'options': ['Payment confirmation', 'Account access', 'Document review'], 'visible_if': None}, {'key': 'reference', 'label': 'Payment reference', 'type': 'text', 'required': True, 'options': [], 'visible_if': {'field': 'issue_type', 'equals': 'Payment confirmation'}}, {'key': 'details', 'label': 'What has already been checked?', 'type': 'textarea', 'required': True, 'options': [], 'visible_if': None}]
        add('forms', {'title': 'Payment confirmation', 'description': 'Share the details of your sample payment.', 'status': 'published', 'audience': 'customer', 'fields': [
            {'key': 'method', 'label': 'Payment method', 'type': 'select', 'required': True, 'options': ['Bank transfer', 'Card'], 'visible_if': None},
            {'key': 'reference', 'label': 'Transfer reference', 'type': 'text', 'required': True, 'options': [], 'visible_if': {'field': 'method', 'equals': 'Bank transfer'}},
        ]})
        form_id = add('forms', {'title': 'Specialist investigation intake', 'description': 'Gather the essentials before a case moves to specialist operations.', 'status': 'published', 'fields': fields}, minutes=240)
        add('forms', {'title': 'Document review checklist', 'description': 'Collect the document context without duplicating sensitive files.', 'status': 'draft', 'fields': [{'key': 'document_type', 'label': 'Document type', 'type': 'text', 'required': True, 'options': [], 'visible_if': None}]}, minutes=360)
        add('forms', {'title': 'Refund request intake', 'description': 'Collect the payment reference and the reason for the refund.', 'status': 'draft', 'fields': [{'key': 'reference', 'label': 'Payment reference', 'type': 'text', 'required': True, 'options': [], 'visible_if': None}, {'key': 'reason', 'label': 'Why is a refund needed?', 'type': 'textarea', 'required': True, 'options': [], 'visible_if': None}]}, minutes=420)
        add('submissions', {'title': 'Specialist investigation intake', 'form_id': form_id, 'form_version': 1, 'fields': fields, 'values': {'issue_type': 'Payment confirmation', 'reference': 'SAMPLE-TX-0142', 'details': 'The customer has confirmed the payment time. No duplicate transaction was found.'}}, ticket=101, author=7, minutes=55)
        add('submissions', {'title': 'Specialist investigation intake', 'form_id': form_id, 'form_version': 1, 'fields': fields, 'values': {'issue_type': 'Account access', 'reference': '', 'details': 'The sign-in code never arrived. The customer confirmed the phone number on file.'}}, ticket=103, author=4, minutes=35)
        steps = [{'id': 'check', 'title': 'Confirm the customer’s connection', 'instruction': 'Ask the customer to check their internet connection and try the action once more. Did the action succeed?', 'outcome': 'continue', 'options': [{'label': 'Yes, it works now', 'next': 'done'}, {'label': 'The issue continues', 'next': 'details'}]}, {'id': 'details', 'title': 'Collect the error details', 'instruction': 'Record the visible error message, the time of the attempt, and the affected screen. Check the known incidents before escalating.', 'outcome': 'continue', 'options': [{'label': 'Matches a known incident', 'next': 'handoff'}, {'label': 'Needs specialist investigation', 'next': 'handoff'}]}, {'id': 'done', 'title': 'Confirm the resolution', 'instruction': 'Confirm the customer can continue and record the successful outcome on the linked case.', 'outcome': 'resolved', 'options': []}, {'id': 'handoff', 'title': 'Hand over to a specialist', 'instruction': 'Assign the ticket to the responsible specialist team. Include the attempted steps and the error details.', 'outcome': 'escalate', 'options': []}]
        guide = add('guides', {'title': 'Troubleshoot a failed customer action', 'status': 'published', 'steps': steps}, minutes=180)
        add('guide_sessions', {'title': 'Troubleshoot a failed customer action', 'guide_id': guide, 'guide_version': 1, 'steps': steps, 'current_step': 'details', 'status': 'continue', 'history': [{'step_id': 'check', 'choice': 'The issue continues', 'actor_id': 7, 'created_at': (stamp - timedelta(minutes=15)).isoformat()}]}, ticket=103, author=7, minutes=15)
        add('reviews', {'title': 'Clear explanation and next steps', 'agent_id': 7, 'status': 'published', 'criteria': [{'name': 'Accuracy', 'score': 5, 'weight': 2, 'comment': 'Used the approved investigation steps.'}, {'name': 'Empathy', 'score': 4, 'weight': 1, 'comment': 'Acknowledged the customer’s concern.'}, {'name': 'Resolution', 'score': 4, 'weight': 2, 'comment': 'Add the expected follow-up time.'}], 'score': 88.0, 'feedback': 'The explanation was clear and well grounded. In the next conversation, confirm when the customer should expect an update.'}, ticket=101, minutes=70)
        add('reviews', {'title': 'Verification case review', 'agent_id': 12, 'status': 'draft', 'criteria': [{'name': 'Accuracy', 'score': 5, 'weight': 2, 'comment': ''}, {'name': 'Communication', 'score': 4, 'weight': 1, 'comment': ''}], 'score': 93.3, 'feedback': 'Review the final customer acknowledgement before publishing this evaluation.'}, ticket=102, minutes=100)
        add('reviews', {'title': 'Payment follow-up review', 'agent_id': 4, 'status': 'published', 'criteria': [{'name': 'Accuracy', 'score': 4, 'weight': 2, 'comment': 'Checked the settlement queue before replying.'}, {'name': 'Empathy', 'score': 5, 'weight': 1, 'comment': 'Acknowledged the wait clearly.'}, {'name': 'Resolution', 'score': 4, 'weight': 2, 'comment': 'Agreed on the next update time.'}], 'score': 86.0, 'feedback': 'A solid follow-up. Keep confirming the next update time in every reply.'}, ticket=105, minutes=130)
        tomorrow = (stamp + timedelta(days=1)).date()
        start = datetime.fromisoformat(str(tomorrow) + 'T09:00:00+06:00')
        for i, (agent, title) in enumerate([(7, 'Morning support'), (12, 'Specialist coverage'), (8, 'Evening support'), (16, 'Late support'), (3, 'Weekend cover'), (4, 'Early support')]):
            begins = start + timedelta(hours=i * 3)
            add('shifts', {'title': title, 'agent_id': agent, 'starts_at': begins.astimezone(timezone.utc).isoformat(), 'ends_at': (begins + timedelta(hours=8)).astimezone(timezone.utc).isoformat(), 'timezone': 'Asia/Dhaka', 'note': 'Review pending handovers and near-due cases at the start of the shift.'}, minutes=i * 20 + 20)
        add('sla_policies', {'name': 'Standard', 'priority_id': None, 'first_response_minutes': 30, 'resolution_minutes': 240, 'warn_percent': 80}, group=1, minutes=300)
        add('sla_policies', {'name': 'Priority', 'priority_id': 3, 'first_response_minutes': 15, 'resolution_minutes': 90, 'warn_percent': 80}, group=1, minutes=290)
        add('sla_policies', {'name': 'Premium', 'priority_id': None, 'first_response_minutes': 10, 'resolution_minutes': 60, 'warn_percent': 80}, group=2, minutes=285)
        add('routing_rules', {'name': 'Payment priority escalation', 'keyword': 'Payment', 'priority_id': None, 'target_owner_id': 7, 'set_priority_id': 3, 'active': True}, group=1, minutes=280)
        add('routing_rules', {'name': 'Sign-in triage', 'keyword': 'sign-in', 'priority_id': None, 'target_owner_id': 4, 'set_priority_id': None, 'active': True}, group=1, minutes=270)
        add('routing_rules', {'name': 'Refund triage', 'keyword': 'refund', 'priority_id': None, 'target_owner_id': 7, 'set_priority_id': None, 'active': True}, group=1, minutes=265)
        add('macros', {'title': 'Pending verification follow-up', 'state_id': 3, 'priority_id': None, 'note_body': 'Waiting for customer verification details.'}, group=1, minutes=260)
        add('macros', {'title': 'Escalate to high priority', 'state_id': 2, 'priority_id': 3, 'note_body': 'Escalated via quick macro.'}, group=1, minutes=250)
        add('macros', {'title': 'Close with thanks', 'state_id': 4, 'priority_id': None, 'note_body': 'Confirmed the customer is happy to close this case.'}, group=1, minutes=245)
        topic1 = add('community_topics', {'title': 'How do I download my payment receipt?', 'body': 'Where can I find the PDF receipt for a completed payment?', 'category': 'Billing', 'author_name': CUSTOMERS[30][0], 'voter_ids': [30, 31], 'accepted_reply_id': None}, group=1, author=30, minutes=120)
        reply1 = add('community_replies', {'topic_id': topic1, 'body': 'Open your closed support request in the portal and click the PDF attachment.', 'author_name': PEOPLE[3], 'staff': True}, group=1, author=3, minutes=110)
        db.get(WorkspaceRecord, topic1).data = {**db.get(WorkspaceRecord, topic1).data, 'accepted_reply_id': reply1}
        topic2 = add('community_topics', {'title': 'Verification code delayed on mobile sign-in', 'body': 'My SMS code arrived 10 minutes late. Should I open a ticket or wait?', 'category': 'Account', 'author_name': CUSTOMERS[33][0], 'voter_ids': [33], 'accepted_reply_id': None}, group=1, author=33, minutes=40)
        add('community_replies', {'topic_id': topic2, 'body': 'Same issue happened to me earlier today.', 'author_name': CUSTOMERS[31][0], 'staff': False}, group=1, author=31, minutes=25)
        topic3 = add('community_topics', {'title': 'Where can I see my closed support requests?', 'body': 'I closed a request last week and want to check what the agent said. Is it still visible in the portal?', 'category': 'Account', 'author_name': CUSTOMERS[34][0], 'voter_ids': [34, 35], 'accepted_reply_id': None}, group=1, author=34, minutes=300)
        reply3 = add('community_replies', {'topic_id': topic3, 'body': 'Yes — open the portal and look under your requests. Closed ones stay listed with the full conversation.', 'author_name': PEOPLE[4], 'staff': True}, group=1, author=4, minutes=280)
        db.get(WorkspaceRecord, topic3).data = {**db.get(WorkspaceRecord, topic3).data, 'accepted_reply_id': reply3}
        topic4 = add('community_topics', {'title': 'Refund showing as pending for two days', 'body': 'My refund was confirmed but the status still says pending. How long does it usually take to appear?', 'category': 'Billing', 'author_name': CUSTOMERS[35][0], 'voter_ids': [35], 'accepted_reply_id': None}, group=1, author=35, minutes=180)
        add('community_replies', {'topic_id': topic4, 'body': 'Mine took a day to show up. Check the payment reference in your history first.', 'author_name': CUSTOMERS[32][0], 'staff': False}, group=1, author=32, minutes=150)
        for cid, consent_data, mins in [
            (30, {'email_updates': True, 'whatsapp_updates': True, 'sms_updates': False, 'proactive_campaigns': True, 'suppression_reason': ''}, 90),
            (31, {'email_updates': True, 'whatsapp_updates': False, 'sms_updates': False, 'proactive_campaigns': False, 'suppression_reason': 'Customer requested opt-out'}, 75),
            (32, {'email_updates': True, 'whatsapp_updates': True, 'sms_updates': True, 'proactive_campaigns': False, 'suppression_reason': ''}, 60),
        ]:
            rec_id = hashlib.sha256(f'consent:{cid}'.encode()).hexdigest()[:32]
            created = stamp - timedelta(minutes=mins)
            db.add(WorkspaceRecord(id=rec_id, kind='customer_consent', group_id=1, ticket_id=cid, author_id=3, data=consent_data, created_at=created, updated_at=created))
            db.flush()
            db.add(WorkspaceAudit(id=secrets.token_hex(16), record_id=rec_id, actor_id=3, action='consent.updated', detail={'customer_id': cid, 'sample': True}, created_at=created))
        for ticket_id, mins, cat, billable, note, age in [
            (101, 25, 'investigation', True, 'Checked payment settlement queue.', 40),
            (102, 15, 'customer_call', False, 'Confirmed verification requirements with customer.', 30),
            (106, 20, 'resolution', True, 'Finalized account update and closed ticket.', 20),
            (103, 35, 'investigation', True, 'Traced the delayed sign-in code with the provider.', 15),
            (105, 10, 'customer_call', False, 'Confirmed the refund timeline with the customer.', 10),
        ]:
            add('time_entries', {'minutes': mins, 'category': cat, 'billable': billable, 'note': note}, group=1, ticket=ticket_id, author=7, minutes=age)
