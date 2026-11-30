"""Stateful Fake Zammad 7.3.0 HTTP transport for opaque-box E2E tests."""
from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timezone
from http.cookies import SimpleCookie
import json
import re
from typing import Any
from urllib.parse import parse_qs

import httpx


def _iso_now(offset_seconds: int = 0) -> str:
    ts = datetime.now(timezone.utc).timestamp() + offset_seconds
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


PERSONA_ALIASES: dict[str, str] = {
    'manager': 'manager1',
    'manager1': 'manager1',
    'manager2': 'manager2',
    'agent_a': 'agent_a',
    'agent1': 'agent_a',
    'agent_b': 'agent_b',
    'agent_group2': 'agent_b',
    'agent_ro': 'agent_ro',
    'agent_readonly': 'agent_ro',
    'agent_no_chat': 'agent_no_chat',
    'customer_1': 'customer_1',
    'customer1': 'customer_1',
    'customer_2': 'customer_2',
    'customer2': 'customer_2',
}


@dataclass
class FaultRule:
    method: str
    pattern: re.Pattern[str]
    status: int | None = None
    exc: Exception | None = None
    invalid_json: bool = False
    body: Any = None
    remaining: int = 1
    commit_before_fault: bool = False


class FakeZammadServer(httpx.BaseTransport):
    """In-memory stateful Zammad 7.3.0 REST & Help Center server."""

    def __init__(self) -> None:
        self._tick = 0
        self.chat_enabled = True
        self.customer_ticket_create = True
        self.customer_ticket_create_group_ids = [1, 2]
        self.record_requests: list[dict[str, Any]] = []
        self._faults: list[FaultRule] = []

        self.permissions_catalog: dict[int, dict[str, Any]] = {
            101: {'id': 101, 'name': 'ticket.customer', 'active': True},
            102: {'id': 102, 'name': 'user_preferences', 'active': True},
            103: {'id': 103, 'name': 'ticket.agent', 'active': True},
            104: {'id': 104, 'name': 'admin.role', 'active': True},
            105: {'id': 105, 'name': 'chat.agent', 'active': True},
        }

        self.roles: dict[int, dict[str, Any]] = {
            1: {
                'id': 1,
                'name': 'Supervisor',
                'active': True,
                'default_at_signup': False,
                'permissions': ['ticket.agent', 'admin.role', 'chat.agent'],
            },
            2: {
                'id': 2,
                'name': 'Agent',
                'active': True,
                'default_at_signup': False,
                'permissions': ['ticket.agent', 'chat.agent'],
            },
            3: {
                'id': 3,
                'name': 'Customer',
                'active': True,
                'default_at_signup': True,
                'permissions': ['ticket.customer', 'user_preferences'],
                'permission_ids': [101, 102],
                'use_permission_ids_on_show': True,
            },
            4: {
                'id': 4,
                'name': 'Basic Agent',
                'active': True,
                'default_at_signup': False,
                'permissions': ['ticket.agent'],
            },
        }

        self.email_addresses: dict[int, dict[str, Any]] = {
            1: {'id': 1, 'email': 'support@priyo.example.invalid', 'active': True},
            2: {'id': 2, 'email': 'specialist@priyo.example.invalid', 'active': True},
        }

        self.groups: dict[int, dict[str, Any]] = {
            1: {'id': 1, 'name': 'Customer support', 'active': True, 'email_address_id': 1},
            2: {'id': 2, 'name': 'Specialist operations', 'active': True, 'email_address_id': 2},
            3: {'id': 3, 'name': 'Internal triage', 'active': True, 'email_address_id': None},
        }

        now = _iso_now(-3600)
        self.users: dict[int, dict[str, Any]] = {
            1: {
                'id': 1,
                'active': False,
                'firstname': '-',
                'lastname': '',
                'login': '-',
                'email': '',
                'phone': '',
                'note': '',
                'vip': False,
                'organization_id': None,
                'organization': None,
                'role_ids': [],
                'group_ids': {},
                'preferences': {'timezone': 'Asia/Dhaka'},
                'created_at': now,
                'updated_at': now,
            },
            3: {
                'id': 3,
                'active': True,
                'firstname': 'Nadia',
                'lastname': 'Rahman',
                'login': 'nadia.rahman',
                'email': 'nadia@priyo.example.invalid',
                'phone': '+8801700000003',
                'note': '',
                'vip': False,
                'organization_id': None,
                'organization': None,
                'role_ids': [1],
                'group_ids': {'1': ['full'], '2': ['full'], '3': ['full']},
                'preferences': {'timezone': 'Asia/Dhaka'},
                'created_at': now,
                'updated_at': now,
            },
            4: {
                'id': 4,
                'active': True,
                'firstname': 'Tariq',
                'lastname': 'Mahmood',
                'login': 'tariq.mahmood',
                'email': 'tariq@priyo.example.invalid',
                'phone': '+8801700000004',
                'note': '',
                'vip': False,
                'organization_id': None,
                'organization': None,
                'role_ids': [1],
                'group_ids': {'1': ['full'], '2': ['full'], '3': ['full']},
                'preferences': {'timezone': 'Asia/Dhaka'},
                'created_at': now,
                'updated_at': now,
            },
            7: {
                'id': 7,
                'active': True,
                'firstname': 'Rafi',
                'lastname': 'Ahmed',
                'login': 'rafi.ahmed',
                'email': 'rafi@priyo.example.invalid',
                'phone': '+8801700000007',
                'note': '',
                'vip': False,
                'organization_id': None,
                'organization': None,
                'role_ids': [2],
                'group_ids': {'1': ['full', 'change', 'read']},
                'preferences': {'timezone': 'Asia/Dhaka'},
                'created_at': now,
                'updated_at': now,
            },
            8: {
                'id': 8,
                'active': True,
                'firstname': 'Mehedi',
                'lastname': 'Hasan',
                'login': 'mehedi.hasan',
                'email': 'mehedi@priyo.example.invalid',
                'phone': '+8801700000008',
                'note': '',
                'vip': False,
                'organization_id': None,
                'organization': None,
                'role_ids': [2],
                'group_ids': {'2': ['full', 'change', 'read']},
                'preferences': {'timezone': 'Asia/Dhaka'},
                'created_at': now,
                'updated_at': now,
            },
            10: {
                'id': 10,
                'active': True,
                'firstname': 'Sadia',
                'lastname': 'Karim',
                'login': 'sadia.karim',
                'email': 'sadia@priyo.example.invalid',
                'phone': '+8801700000010',
                'note': '',
                'vip': False,
                'organization_id': None,
                'organization': None,
                'role_ids': [4],
                'group_ids': {'1': ['full', 'change', 'read']},
                'preferences': {'timezone': 'Asia/Dhaka'},
                'created_at': now,
                'updated_at': now,
            },
            12: {
                'id': 12,
                'active': True,
                'firstname': 'Tasnim',
                'lastname': 'Akter',
                'login': 'tasnim.akter',
                'email': 'tasnim@priyo.example.invalid',
                'phone': '+8801700000012',
                'note': '',
                'vip': False,
                'organization_id': None,
                'organization': None,
                'role_ids': [2],
                'group_ids': {'1': ['read']},
                'preferences': {'timezone': 'Asia/Dhaka'},
                'created_at': now,
                'updated_at': now,
            },
            30: {
                'id': 30,
                'active': True,
                'firstname': 'Amina',
                'lastname': 'Begum',
                'login': 'amina.begum',
                'email': 'amina@example.invalid',
                'phone': '+8801700000030',
                'note': 'VIP retail buyer',
                'vip': False,
                'organization_id': 10,
                'organization': 'Acme Corp',
                'role_ids': [3],
                'group_ids': {},
                'preferences': {'timezone': 'Asia/Dhaka'},
                'created_at': now,
                'updated_at': now,
            },
            31: {
                'id': 31,
                'active': True,
                'firstname': 'Nabil',
                'lastname': 'Hassan',
                'login': 'nabil.hassan',
                'email': 'nabil@example.invalid',
                'phone': '+8801700000031',
                'note': '',
                'vip': False,
                'organization_id': 10,
                'organization': 'Acme Corp',
                'role_ids': [3],
                'group_ids': {},
                'preferences': {'timezone': 'Asia/Dhaka'},
                'created_at': now,
                'updated_at': now,
            },
        }
        self._next_user_id = 50

        self.sessions: dict[str, dict[str, Any]] = {
            'sess-mgr1': {'user_id': 3, 'csrf_token': 'csrf-mgr1'},
            'sess-mgr2': {'user_id': 4, 'csrf_token': 'csrf-mgr2'},
            'sess-agt-a': {'user_id': 7, 'csrf_token': 'csrf-agt-a'},
            'sess-agt-b': {'user_id': 8, 'csrf_token': 'csrf-agt-b'},
            'sess-agt-nc': {'user_id': 10, 'csrf_token': 'csrf-agt-nc'},
            'sess-agt-ro': {'user_id': 12, 'csrf_token': 'csrf-agt-ro'},
            'sess-cust-1': {'user_id': 30, 'csrf_token': 'csrf-cust-1'},
            'sess-cust-2': {'user_id': 31, 'csrf_token': 'csrf-cust-2'},
        }
        self.persona_tokens: dict[str, str] = {
            'manager1': 'sess-mgr1',
            'manager2': 'sess-mgr2',
            'agent_a': 'sess-agt-a',
            'agent_b': 'sess-agt-b',
            'agent_no_chat': 'sess-agt-nc',
            'agent_ro': 'sess-agt-ro',
            'customer_1': 'sess-cust-1',
            'customer_2': 'sess-cust-2',
        }

        self.state_types: list[dict[str, Any]] = [
            {'id': 1, 'name': 'new'},
            {'id': 2, 'name': 'open'},
            {'id': 3, 'name': 'pending reminder'},
            {'id': 4, 'name': 'pending action'},
            {'id': 5, 'name': 'closed'},
            {'id': 6, 'name': 'merged'},
            {'id': 7, 'name': 'removed'},
        ]
        self.states: dict[int, dict[str, Any]] = {
            1: {'id': 1, 'name': 'new', 'state_type_id': 1, 'state_type': 'new', 'active': True},
            2: {'id': 2, 'name': 'open', 'state_type_id': 2, 'state_type': 'open', 'active': True},
            3: {'id': 3, 'name': 'pending reminder', 'state_type_id': 3, 'state_type': 'pending reminder', 'active': True},
            4: {'id': 4, 'name': 'closed', 'state_type_id': 5, 'state_type': 'closed', 'active': True},
            5: {'id': 5, 'name': 'pending close', 'state_type_id': 4, 'state_type': 'pending action', 'active': True},
        }
        self.priorities: dict[int, dict[str, Any]] = {
            1: {'id': 1, 'name': '1 low', 'active': True},
            2: {'id': 2, 'name': '2 normal', 'active': True},
            3: {'id': 3, 'name': '3 high', 'active': True},
        }
        self.article_types: dict[int, dict[str, Any]] = {
            1: {'id': 1, 'name': 'email'},
            2: {'id': 2, 'name': 'whatsapp message'},
            3: {'id': 3, 'name': 'facebook feed post'},
            4: {'id': 4, 'name': 'facebook feed comment'},
            5: {'id': 5, 'name': 'facebook direct-message'},
            6: {'id': 6, 'name': 'telegram personal-message'},
            7: {'id': 7, 'name': 'sms'},
            8: {'id': 8, 'name': 'phone'},
            9: {'id': 9, 'name': 'web'},
            10: {'id': 10, 'name': 'twitter status'},
            11: {'id': 11, 'name': 'twitter direct-message'},
            12: {'id': 12, 'name': 'note'},
            13: {'id': 13, 'name': 'chat'},
        }
        self._article_type_ids_by_name = {v['name']: k for k, v in self.article_types.items()}
        self._state_ids_by_name = {v['name']: k for k, v in self.states.items()}

        self.tickets: dict[int, dict[str, Any]] = {}
        self.articles: dict[int, list[dict[str, Any]]] = {}
        self.attachments: dict[tuple[int, int, int], dict[str, Any]] = {}
        self._next_ticket_id = 200
        self._next_article_id = 2000
        self._next_attachment_id = 3000

        self.text_modules: dict[int, dict[str, Any]] = {
            1: {
                'id': 1,
                'name': 'Greeting with customer name',
                'keywords': 'hello greeting',
                'active': True,
                'group_ids': [1],
                'content': '<p>Hello #{ticket.customer.firstname}, regarding ticket ##{ticket.number}.</p>',
            },
            2: {
                'id': 2,
                'name': 'Global escalation acknowledgement',
                'keywords': 'escalate ack',
                'active': True,
                'group_ids': [],
                'content': '<p>Hi #{ticket.customer.fullname}, we are reviewing #{ticket.title}.</p>',
            },
            3: {
                'id': 3,
                'name': 'Group 2 specialist template',
                'keywords': 'specialist',
                'active': True,
                'group_ids': [2],
                'content': '<p>Specialist update for #{ticket.number}.</p>',
            },
            4: {
                'id': 4,
                'name': 'Unresolved placeholder template',
                'keywords': 'broken',
                'active': True,
                'group_ids': [1],
                'content': '<p>Hello #{ticket.unknown_field}</p>',
            },
        }

        self.kb_categories: dict[int, dict[str, Any]] = {
            1: {'id': 1, 'title': 'Getting Started', 'kb_locale_id': 1},
            2: {'id': 2, 'title': 'Internal Runbooks', 'kb_locale_id': 1},
        }
        self.kb_answers: dict[int, dict[str, Any]] = {
            1: {
                'id': 1,
                'category_id': 1,
                'title': 'How to verify your invoice',
                'body': '<div class="article-content"><p>Open billing settings and download your PDF invoice.</p></div>',
                'published_at': '2025-01-01T00:00:00Z',
                'internal_at': None,
                'archived_at': None,
                'locale_id': 1,
                'locale': 'en-us',
            },
            2: {
                'id': 2,
                'category_id': 2,
                'title': 'Internal refund threshold escalation',
                'body': '<div class="article-content"><p>Internal SOP: refunds over 5000 BDT require supervisor approval.</p></div>',
                'published_at': None,
                'internal_at': '2025-01-01T00:00:00Z',
                'archived_at': None,
                'locale_id': 1,
                'locale': 'en-us',
            },
            3: {
                'id': 3,
                'category_id': 1,
                'title': 'Draft upcoming billing policy',
                'body': '<div class="article-content"><p>Draft content not yet approved.</p></div>',
                'published_at': None,
                'internal_at': None,
                'archived_at': None,
                'locale_id': 1,
                'locale': 'en-us',
            },
            4: {
                'id': 4,
                'category_id': 1,
                'title': 'Archived legacy payment guide',
                'body': '<div class="article-content"><p>Deprecated legacy payment flow.</p></div>',
                'published_at': '2024-01-01T00:00:00Z',
                'internal_at': None,
                'archived_at': '2025-02-01T00:00:00Z',
                'locale_id': 1,
                'locale': 'en-us',
            },
        }
        self._next_kb_id = 10

        self._seed_baseline_tickets()

    def _next_stamp(self) -> str:
        self._tick += 1
        return _iso_now(-1800 + self._tick)

    def _seed_baseline_tickets(self) -> None:
        self.seed_ticket(
            ticket_id=101,
            title='Order #8841 invoice question',
            group_id=1,
            customer_id=30,
            owner_id=7,
            state='open',
            priority_id=2,
            article_type='email',
            body='Hello support, please send the VAT invoice for order 8841.',
            sender='Customer',
            internal=False,
            attachments=[{
                'filename': 'receipt.txt',
                'mime-type': 'text/plain',
                'data': base64.b64encode(b'Order 8841 receipt\n').decode('ascii'),
            }],
        )
        self.seed_ticket(
            ticket_id=102,
            title='Portal login feedback',
            group_id=1,
            customer_id=31,
            owner_id=1,
            state='open',
            priority_id=2,
            article_type='web',
            body='I noticed a delay when loading my portal requests.',
            sender='Customer',
            internal=False,
        )
        self.seed_ticket(
            ticket_id=103,
            title='Specialist escalation case',
            group_id=2,
            customer_id=30,
            owner_id=8,
            state='closed',
            priority_id=3,
            article_type='email',
            body='Specialist billing issue resolved.',
            sender='Customer',
            internal=False,
        )
        self.seed_ticket(
            ticket_id=104,
            title='Resolved portal inquiry',
            group_id=1,
            customer_id=30,
            owner_id=7,
            state='closed',
            priority_id=2,
            article_type='web',
            body='Need help resetting my portal preferences.',
            sender='Customer',
            internal=False,
        )
        self._add_article(
            104,
            {
                'body': 'Your portal preferences have been reset.',
                'content_type': 'text/plain',
                'type': 'web',
                'sender': 'Agent',
                'internal': False,
            },
            created_by_id=7,
        )

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        return self.handle(request)

    def cookie_header(self, persona_key: str) -> str:
        canonical = PERSONA_ALIASES.get(persona_key, persona_key)
        token = self.persona_tokens[canonical]
        return f'zammad_session={token}'

    def resolve_user_for_persona(self, persona_key: str) -> dict[str, Any]:
        canonical = PERSONA_ALIASES.get(persona_key, persona_key)
        token = self.persona_tokens[canonical]
        return self.users[self.sessions[token]['user_id']]

    def get_ticket(self, ticket_id: int) -> dict[str, Any] | None:
        t = self.tickets.get(ticket_id)
        return dict(t) if t is not None else None

    def get_articles(self, ticket_id: int) -> list[dict[str, Any]]:
        return [dict(a) for a in self.articles.get(ticket_id, [])]

    def get_user(self, user_id: int) -> dict[str, Any] | None:
        u = self.users.get(user_id)
        return dict(u) if u is not None else None

    def writes(self) -> list[dict[str, Any]]:
        return [
            dict(item) for item in self.record_requests
            if item['method'] in ('POST', 'PUT', 'PATCH', 'DELETE')
        ]

    def inject_next_fault(
        self,
        method: str,
        path_pattern: str,
        *,
        status: int | None = None,
        exc: Exception | None = None,
        invalid_json: bool = False,
        body: Any = None,
        count: int = 1,
        commit_before_fault: bool = False,
    ) -> None:
        self._faults.append(
            FaultRule(
                method=method.upper(),
                pattern=re.compile(path_pattern),
                status=status,
                exc=exc,
                invalid_json=invalid_json,
                body=body,
                remaining=count,
                commit_before_fault=commit_before_fault,
            )
        )

    def simulate_next_write_failure(
        self,
        status_code: int | str = 502,
        *,
        path_pattern: str = r'^/api/v1/(tickets|ticket_articles|users)$',
        method: str = 'POST',
        commit_before_fault: bool = False,
    ) -> None:
        if status_code == 'timeout':
            self.inject_next_fault(
                method,
                path_pattern,
                exc=httpx.ReadTimeout('Simulated Zammad write timeout'),
                commit_before_fault=commit_before_fault,
            )
        else:
            self.inject_next_fault(
                method,
                path_pattern,
                status=int(status_code),
                body={'error': f'Simulated Zammad failure {status_code}'},
                commit_before_fault=commit_before_fault,
            )

    def seed_ticket(
        self,
        *,
        ticket_id: int | None = None,
        title: str = 'Seeded support ticket',
        group_id: int = 1,
        customer_id: int = 30,
        owner_id: int = 1,
        state: str = 'open',
        priority_id: int = 2,
        article_type: str = 'email',
        body: str = 'Initial seeded message.',
        sender: str = 'Customer',
        internal: bool = False,
        attachments: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if ticket_id is None:
            ticket_id = self._next_ticket_id
            self._next_ticket_id += 1
        elif ticket_id >= self._next_ticket_id:
            self._next_ticket_id = ticket_id + 1

        state_id = self._state_ids_by_name.get(state, 2)
        create_type_id = self._article_type_ids_by_name.get(article_type, 1)
        stamp = self._next_stamp()
        ticket = {
            'id': ticket_id,
            'number': str(10000 + ticket_id),
            'title': title,
            'group_id': group_id,
            'owner_id': owner_id,
            'customer_id': customer_id,
            'state_id': state_id,
            'priority_id': priority_id,
            'create_article_type_id': create_type_id,
            'created_at': stamp,
            'updated_at': stamp,
            'escalation_at': None,
            'last_contact_agent_at': None,
            'last_contact_customer_at': None,
        }
        self._refresh_ticket_labels(ticket)
        self.tickets[ticket_id] = ticket
        self.articles[ticket_id] = []
        created_by = customer_id if sender == 'Customer' else (owner_id if owner_id > 1 else 3)
        self._add_article(
            ticket_id,
            {
                'subject': title,
                'body': body,
                'content_type': 'text/plain',
                'type': article_type,
                'sender': sender,
                'internal': internal,
                'attachments': attachments or [],
            },
            created_by_id=created_by,
        )
        return dict(self.tickets[ticket_id])

    def seed_kb_article(
        self,
        *,
        title: str,
        body: str,
        visibility: str = 'public',
        category_id: int = 1,
        locale: str = 'en-us',
    ) -> dict[str, Any]:
        ans_id = self._next_kb_id
        self._next_kb_id += 1
        html_body = body if '<div class="article-content">' in body else f'<div class="article-content"><p>{body}</p></div>'
        row = {
            'id': ans_id,
            'category_id': category_id,
            'title': title,
            'body': html_body,
            'published_at': '2025-01-01T00:00:00Z' if visibility == 'public' else None,
            'internal_at': '2025-01-01T00:00:00Z' if visibility == 'internal' else None,
            'archived_at': '2025-02-01T00:00:00Z' if visibility == 'archived' else None,
            'locale_id': 1,
            'locale': locale,
        }
        self.kb_answers[ans_id] = row
        return dict(row)

    def _display_name(self, user: dict[str, Any] | None) -> str:
        if not user or user.get('id') == 1:
            return '-'
        name = ' '.join(p for p in (user.get('firstname'), user.get('lastname')) if p)
        return name or user.get('login') or f"User #{user['id']}"

    def _refresh_ticket_labels(self, ticket: dict[str, Any]) -> None:
        state_obj = self.states.get(ticket['state_id'], self.states[2])
        prio_obj = self.priorities.get(ticket['priority_id'], self.priorities[2])
        grp_obj = self.groups.get(ticket['group_id'], {'name': f"Group {ticket['group_id']}"})
        owner_obj = self.users.get(ticket['owner_id'])
        cust_obj = self.users.get(ticket['customer_id'])
        ticket['state'] = state_obj['name']
        ticket['state_type'] = state_obj['state_type']
        ticket['priority'] = prio_obj['name']
        ticket['group'] = grp_obj['name']
        ticket['owner'] = self._display_name(owner_obj)
        ticket['customer'] = self._display_name(cust_obj)

    def _add_article(self, ticket_id: int, payload: dict[str, Any], *, created_by_id: int) -> dict[str, Any]:
        art_id = self._next_article_id
        self._next_article_id += 1
        stamp = self._next_stamp()
        stored_atts = []
        for raw_att in payload.get('attachments') or []:
            att_id = self._next_attachment_id
            self._next_attachment_id += 1
            raw_bytes = base64.b64decode(raw_att['data'])
            self.attachments[(ticket_id, art_id, att_id)] = {
                'id': att_id,
                'filename': raw_att.get('filename', 'attachment'),
                'mime-type': raw_att.get('mime-type', 'application/octet-stream'),
                'bytes': raw_bytes,
            }
            stored_atts.append({
                'id': att_id,
                'filename': raw_att.get('filename', 'attachment'),
                'size': len(raw_bytes),
                'preferences': {'Content-Type': raw_att.get('mime-type', 'application/octet-stream')},
            })

        sender = payload.get('sender', 'Agent')
        internal = bool(payload.get('internal', False))
        art_type = payload.get('type', 'note')
        prefs = {}
        if art_type == 'email' and sender in ('Agent', 'System') and not internal:
            prefs = {'delivery_status': None, 'delivery_retry': 0}

        article = {
            'id': art_id,
            'ticket_id': ticket_id,
            'created_at': stamp,
            'created_by_id': created_by_id,
            'from': payload.get('from') or (self.users[created_by_id].get('email') if created_by_id in self.users else None),
            'to': payload.get('to'),
            'subject': payload.get('subject') or self.tickets[ticket_id]['title'],
            'type': art_type,
            'sender': sender,
            'internal': internal,
            'body': payload.get('body', ''),
            'content_type': payload.get('content_type', 'text/plain'),
            'preferences': prefs,
            'attachments': stored_atts,
            'inline_attachments': [],
        }
        self.articles.setdefault(ticket_id, []).append(article)
        ticket = self.tickets[ticket_id]
        ticket['updated_at'] = stamp
        if not internal:
            if sender == 'Customer':
                ticket['last_contact_customer_at'] = stamp
            elif sender == 'Agent':
                ticket['last_contact_agent_at'] = stamp
        return article

    def _session_from_request(self, request: httpx.Request) -> tuple[dict[str, Any], dict[str, Any]] | None:
        cookie_hdr = request.headers.get('cookie', '')
        if not cookie_hdr:
            return None
        parsed = SimpleCookie()
        parsed.load(cookie_hdr)
        morsel = parsed.get('zammad_session')
        if not morsel:
            return None
        sess = self.sessions.get(morsel.value)
        if not sess:
            return None
        user = self.users.get(sess['user_id'])
        if not user:
            return None
        return sess, user

    def _user_permissions(self, user: dict[str, Any]) -> set[str]:
        perms: set[str] = set()
        for rid in user.get('role_ids', []):
            role = self.roles.get(rid)
            if role and role.get('active'):
                perms.update(role.get('permissions', []))
        return perms

    def _can_read_ticket(self, user: dict[str, Any], ticket: dict[str, Any]) -> bool:
        perms = self._user_permissions(user)
        if 'ticket.agent' in perms:
            rights = user.get('group_ids', {}).get(str(ticket['group_id']), [])
            if any(r in ('read', 'change', 'full') for r in rights):
                return True
        if 'ticket.customer' in perms and ticket.get('customer_id') == user['id']:
            return True
        return False

    def _can_write_ticket(self, user: dict[str, Any], ticket: dict[str, Any]) -> bool:
        perms = self._user_permissions(user)
        if 'ticket.agent' in perms:
            rights = user.get('group_ids', {}).get(str(ticket['group_id']), [])
            if any(r in ('change', 'full') for r in rights):
                return True
        if 'ticket.customer' in perms and ticket.get('customer_id') == user['id']:
            return True
        return False

    def _check_csrf(self, request: httpx.Request, sess: dict[str, Any]) -> httpx.Response | None:
        token = request.headers.get('x-csrf-token')
        if token != sess['csrf_token']:
            return httpx.Response(403, json={'error': 'CSRF token verification failed'})
        return None

    def _match_fault(self, method: str, path: str) -> FaultRule | None:
        for idx, rule in enumerate(self._faults):
            if rule.method == method and rule.pattern.search(path):
                rule.remaining -= 1
                if rule.remaining <= 0:
                    self._faults.pop(idx)
                return rule
        return None

    def _render_fault(self, rule: FaultRule) -> httpx.Response:
        if rule.exc is not None:
            raise rule.exc
        if rule.invalid_json:
            return httpx.Response(rule.status or 200, content=b'{not-valid-json', headers={'Content-Type': 'application/json'})
        return httpx.Response(rule.status or 500, json=rule.body or {'error': 'Injected fault'})

    def _serialize_user(self, user: dict[str, Any]) -> dict[str, Any]:
        return dict(user)

    def _serialize_ticket(self, ticket: dict[str, Any]) -> dict[str, Any]:
        self._refresh_ticket_labels(ticket)
        return dict(ticket)

    def _build_kb_assets(self, content_ids: list[int], is_staff: bool) -> dict[str, Any]:
        answers = {}
        translations = {}
        contents = {}
        for ans in self.kb_answers.values():
            if not is_staff and not ans.get('published_at'):
                continue
            if not is_staff and ans.get('archived_at'):
                continue
            aid = ans['id']
            answers[str(aid)] = {
                'id': aid,
                'category_id': ans['category_id'],
                'published_at': ans['published_at'],
                'internal_at': ans['internal_at'],
                'archived_at': ans['archived_at'],
            }
            translations[str(aid)] = {
                'id': aid,
                'answer_id': aid,
                'title': ans['title'],
                'content_id': aid,
                'kb_locale_id': ans['locale_id'],
                'updated_at': '2025-01-15T12:00:00Z',
            }
            if aid in content_ids:
                contents[str(aid)] = {'id': aid, 'body': ans['body']}

        categories = {
            str(cid): {'id': cid, 'knowledge_base_id': 1}
            for cid in self.kb_categories
        }
        cat_translations = {
            str(cid): {'id': cid, 'category_id': cid, 'kb_locale_id': 1, 'title': cat['title']}
            for cid, cat in self.kb_categories.items()
        }
        return {
            'KnowledgeBase': {'1': {'id': 1, 'active': True}},
            'KnowledgeBaseCategory': categories,
            'KnowledgeBaseCategoryTranslation': cat_translations,
            'KnowledgeBaseAnswer': answers,
            'KnowledgeBaseAnswerTranslation': translations,
            'KnowledgeBaseAnswerTranslationContent': contents,
        }

    def handle(self, request: httpx.Request) -> httpx.Response:
        method = request.method.upper()
        path = request.url.path
        query_bytes = request.url.query or b''
        query_str = query_bytes.decode('utf-8', errors='replace') if isinstance(query_bytes, bytes) else str(query_bytes)
        params = parse_qs(query_str, keep_blank_values=True)

        body_data: Any = None
        if request.content:
            try:
                body_data = json.loads(request.content.decode('utf-8'))
            except Exception:
                body_data = request.content.decode('utf-8', errors='replace')

        entry = {
            'method': method,
            'path': path,
            'query': params,
            'body': body_data,
            'status_code': None,
            'fault': False,
        }
        self.record_requests.append(entry)

        fault = self._match_fault(method, path)
        if fault is not None and not fault.commit_before_fault:
            entry['fault'] = True
            if fault.exc is not None:
                entry['status_code'] = -1
            else:
                entry['status_code'] = fault.status or 500
            return self._render_fault(fault)

        resp = self._dispatch(request, method, path, params, body_data)
        if fault is not None and fault.commit_before_fault:
            entry['fault'] = True
            if fault.exc is not None:
                entry['status_code'] = -1
            else:
                entry['status_code'] = fault.status or 500
            return self._render_fault(fault)

        entry['status_code'] = resp.status_code
        return resp

    def _dispatch(
        self,
        request: httpx.Request,
        method: str,
        path: str,
        params: dict[str, list[str]],
        body_data: Any,
    ) -> httpx.Response:
        session_pair = self._session_from_request(request)

        # Public Help Center HTML routes
        if method == 'GET' and path == '/help':
            return httpx.Response(200, text='<html><body><h1>Priyo Help Center</h1></body></html>', headers={'Content-Type': 'text/html; charset=utf-8'})

        m_help = re.fullmatch(r'/help/([a-z0-9-]+)/([0-9]+)/([0-9]+)', path)
        if method == 'GET' and m_help:
            ans_id = int(m_help.group(3))
            ans = self.kb_answers.get(ans_id)
            if not ans or not ans.get('published_at') or ans.get('archived_at'):
                return httpx.Response(404, text='<html><body>Not Found</body></html>', headers={'Content-Type': 'text/html; charset=utf-8'})
            html = f"<html><body><h1>{ans['title']}</h1>{ans['body']}</body></html>"
            return httpx.Response(200, text=html, headers={'Content-Type': 'text/html; charset=utf-8'})

        # Public Widget KB Search
        if method == 'POST' and path == '/api/v1/knowledge_bases/search':
            q = ((body_data or {}).get('query') or '').strip().casefold()
            details = []
            for ans in self.kb_answers.values():
                if not ans.get('published_at') or ans.get('archived_at'):
                    continue
                if q in (ans['title'] + ' ' + ans['body']).casefold():
                    details.append({
                        'type': 'KnowledgeBase::Answer::Translation',
                        'url': f"/help/{ans['locale']}/{ans['category_id']}/{ans['id']}",
                        'title': ans['title'],
                        'body': ans['body'],
                    })
            return httpx.Response(200, json={'details': details})

        # signshow works authenticated or unauthenticated (for portal/account-options)
        if method == 'GET' and path == '/api/v1/signshow':
            sess_info = {'id': session_pair[1]['id']} if session_pair else {}
            return httpx.Response(200, json={
                'session': sess_info,
                'config': {
                    'chat': self.chat_enabled,
                    'customer_ticket_create': self.customer_ticket_create,
                    'customer_ticket_create_group_ids': list(self.customer_ticket_create_group_ids),
                    'user_show_password_login': True,
                    'user_create_account': False,
                    'user_lost_password': False,
                },
                'assets': {
                    'Permission': self.permissions_catalog,
                    'TicketArticleType': {str(k): v for k, v in self.article_types.items()},
                    'TicketStateType': {str(t['id']): t for t in self.state_types},
                    'TicketState': {str(k): v for k, v in self.states.items()},
                },
            })

        # Authenticated endpoints below
        if session_pair is None:
            return httpx.Response(401, json={'error': 'Authentication required'})
        sess, user = session_pair

        if method == 'GET' and path == '/api/v1/users/me':
            return httpx.Response(
                200,
                json=self._serialize_user(user),
                headers={'CSRF-TOKEN': sess['csrf_token']},
            )

        if method == 'GET' and path == '/api/v1/roles':
            rows = [
                {
                    'id': r['id'],
                    'name': r['name'],
                    'active': r['active'],
                    'default_at_signup': r['default_at_signup'],
                    'permissions': list(r['permissions']),
                }
                for r in self.roles.values()
            ]
            return httpx.Response(200, json=rows)

        m_role = re.fullmatch(r'/api/v1/roles/([0-9]+)', path)
        if method == 'GET' and m_role:
            rid = int(m_role.group(1))
            role = self.roles.get(rid)
            if not role:
                return httpx.Response(404, json={'error': 'Role not found'})
            if role.get('use_permission_ids_on_show'):
                return httpx.Response(200, json={
                    'id': role['id'],
                    'name': role['name'],
                    'active': role['active'],
                    'default_at_signup': role['default_at_signup'],
                    'permission_ids': list(role['permission_ids']),
                })
            return httpx.Response(200, json={
                'id': role['id'],
                'name': role['name'],
                'active': role['active'],
                'default_at_signup': role['default_at_signup'],
                'permissions': list(role['permissions']),
            })

        if method == 'GET' and path == '/api/v1/groups':
            page = int(params.get('page', ['1'])[0])
            per_page = int(params.get('per_page', ['100'])[0])
            all_groups = list(self.groups.values())
            start = (page - 1) * per_page
            return httpx.Response(200, json=all_groups[start:start + per_page])

        m_group = re.fullmatch(r'/api/v1/groups/([0-9]+)', path)
        if method == 'GET' and m_group:
            gid = int(m_group.group(1))
            grp = self.groups.get(gid)
            if not grp:
                return httpx.Response(404, json={'error': 'Group not found'})
            return httpx.Response(200, json=dict(grp))

        m_email = re.fullmatch(r'/api/v1/email_addresses/([0-9]+)', path)
        if method == 'GET' and m_email:
            eid = int(m_email.group(1))
            addr = self.email_addresses.get(eid)
            if not addr:
                return httpx.Response(404, json={'error': 'Email address not found'})
            return httpx.Response(200, json=dict(addr))

        if method == 'GET' and path == '/api/v1/users/search':
            q = (params.get('query', [''])[0] or '').strip().casefold()
            ids_filter = {int(v) for v in params.get('ids[]', []) if v.isdigit()}
            perms_filter = set(params.get('permissions[]', []))
            roles_filter = {int(v) for v in params.get('role_ids[]', []) if v.isdigit()}
            page = int(params.get('page', ['1'])[0])
            per_page = int(params.get('per_page', ['20'])[0])

            matched = []
            for candidate in self.users.values():
                if not candidate.get('active'):
                    continue
                if ids_filter and candidate['id'] not in ids_filter:
                    continue
                if roles_filter and not roles_filter.intersection(candidate.get('role_ids', [])):
                    continue
                if perms_filter:
                    cperms = self._user_permissions(candidate)
                    if not perms_filter.intersection(cperms):
                        continue
                if q and q != '*':
                    hay = ' '.join(
                        str(candidate.get(f) or '')
                        for f in ('firstname', 'lastname', 'login', 'email', 'phone')
                    ).casefold()
                    if q not in hay:
                        continue
                matched.append(self._serialize_user(candidate))
            start = (page - 1) * per_page
            return httpx.Response(200, json=matched[start:start + per_page])

        m_user = re.fullmatch(r'/api/v1/users/([0-9]+)', path)
        if method == 'GET' and m_user:
            uid = int(m_user.group(1))
            target = self.users.get(uid)
            if not target:
                return httpx.Response(404, json={'error': 'User not found'})
            return httpx.Response(200, json=self._serialize_user(target))

        if method == 'POST' and path == '/api/v1/users':
            csrf_err = self._check_csrf(request, sess)
            if csrf_err:
                return csrf_err
            if 'ticket.agent' not in self._user_permissions(user):
                return httpx.Response(403, json={'error': 'Forbidden'})
            uid = self._next_user_id
            self._next_user_id += 1
            stamp = self._next_stamp()
            email = (body_data or {}).get('email', f'customer{uid}@example.invalid')
            created = {
                'id': uid,
                'active': bool((body_data or {}).get('active', True)),
                'firstname': (body_data or {}).get('firstname', ''),
                'lastname': (body_data or {}).get('lastname', ''),
                'login': email,
                'email': email,
                'phone': (body_data or {}).get('phone', ''),
                'note': (body_data or {}).get('note', ''),
                'vip': bool((body_data or {}).get('vip', False)),
                'organization_id': (body_data or {}).get('organization_id'),
                'organization': (body_data or {}).get('organization'),
                'role_ids': list((body_data or {}).get('role_ids') or [3]),
                'group_ids': {},
                'preferences': {'timezone': 'Asia/Dhaka'},
                'created_at': stamp,
                'updated_at': stamp,
            }
            self.users[uid] = created
            return httpx.Response(201, json=self._serialize_user(created))

        if method == 'PUT' and m_user:
            csrf_err = self._check_csrf(request, sess)
            if csrf_err:
                return csrf_err
            if 'ticket.agent' not in self._user_permissions(user):
                return httpx.Response(403, json={'error': 'Forbidden'})
            uid = int(m_user.group(1))
            target = self.users.get(uid)
            if not target:
                return httpx.Response(404, json={'error': 'User not found'})
            for key in ('firstname', 'lastname', 'phone', 'note', 'vip'):
                if key in (body_data or {}):
                    target[key] = body_data[key]
            target['updated_at'] = self._next_stamp()
            return httpx.Response(200, json=self._serialize_user(target))

        if method == 'GET' and path == '/api/v1/ticket_overview':
            deps: dict[str, dict[str, list[int]]] = {}
            for gid in self.groups:
                owners = [
                    u['id'] for u in self.users.values()
                    if u.get('active') and 'full' in u.get('group_ids', {}).get(str(gid), [])
                ]
                deps[str(gid)] = {'owner_id': owners}
            return httpx.Response(200, json={'form_meta': {'dependencies': {'group_id': deps}}})

        if method == 'GET' and path == '/api/v1/ticket_states':
            return httpx.Response(200, json=list(self.states.values()))

        if method == 'GET' and path == '/api/v1/ticket_priorities':
            return httpx.Response(200, json=list(self.priorities.values()))

        if method == 'GET' and path == '/api/v1/tickets':
            page = int(params.get('page', ['1'])[0])
            per_page = int(params.get('per_page', ['25'])[0])
            visible = [self._serialize_ticket(t) for t in self.tickets.values() if self._can_read_ticket(user, t)]
            visible.sort(key=lambda t: (t['updated_at'], t['id']), reverse=True)
            start = (page - 1) * per_page
            return httpx.Response(200, json=visible[start:start + per_page])

        if method == 'GET' and path == '/api/v1/tickets/search':
            q = (params.get('query', ['*'])[0] or '*').strip()
            page = int(params.get('page', ['1'])[0])
            per_page = int(params.get('per_page', ['30'])[0])
            sort_by = params.get('sort_by', ['updated_at'])[0]
            reverse = params.get('order_by', ['desc'])[0] == 'desc'
            only_count = params.get('only_total_count', ['false'])[0] == 'true'

            conds: dict[str, set[int]] = {}
            for field in ('id', 'group_id', 'customer_id', 'owner_id', 'priority_id', 'state_id', 'create_article_type_id'):
                vals = params.get(f'condition[ticket.{field}][value][]', [])
                if vals:
                    conds[field] = {int(v) for v in vals if v.isdigit()}

            is_staff = 'ticket.agent' in self._user_permissions(user)
            matched = []
            for t in self.tickets.values():
                if not self._can_read_ticket(user, t):
                    continue
                if any(t.get(f) not in allowed for f, allowed in conds.items()):
                    continue
                if q and q != '*':
                    ql = q.casefold()
                    ticket_hay = f"{t['id']} {t['number']} {t['title']}".casefold()
                    art_hay = ' '.join(
                        f"{a.get('subject') or ''} {a.get('body') or ''}"
                        for a in self.articles.get(t['id'], [])
                        if is_staff or not a.get('internal')
                    ).casefold()
                    if ql not in ticket_hay and ql not in art_hay:
                        continue
                matched.append(self._serialize_ticket(t))

            matched.sort(key=lambda t: (t.get(sort_by) or '', t['id']), reverse=reverse)
            if only_count:
                return httpx.Response(200, json={'total_count': len(matched)})
            start = (page - 1) * per_page
            return httpx.Response(200, json=matched[start:start + per_page])

        m_ticket = re.fullmatch(r'/api/v1/tickets/([0-9]+)', path)
        if method == 'GET' and m_ticket:
            tid = int(m_ticket.group(1))
            t = self.tickets.get(tid)
            if not t:
                return httpx.Response(404, json={'error': 'Ticket not found'})
            if not self._can_read_ticket(user, t):
                return httpx.Response(403, json={'error': 'Forbidden'})
            return httpx.Response(200, json=self._serialize_ticket(t))

        if method == 'POST' and path == '/api/v1/tickets':
            csrf_err = self._check_csrf(request, sess)
            if csrf_err:
                return csrf_err
            data = body_data or {}
            gid = int(data.get('group_id', 1))
            cust_id = int(data.get('customer_id', user['id']))
            perms = self._user_permissions(user)
            if 'ticket.agent' in perms:
                rights = user.get('group_ids', {}).get(str(gid), [])
                if not any(r in ('change', 'full') for r in rights):
                    return httpx.Response(403, json={'error': 'Forbidden'})
            elif 'ticket.customer' in perms:
                if cust_id != user['id']:
                    return httpx.Response(403, json={'error': 'Forbidden'})
            else:
                return httpx.Response(403, json={'error': 'Forbidden'})

            tid = self._next_ticket_id
            self._next_ticket_id += 1
            stamp = self._next_stamp()
            art = data.get('article') or {}
            state_name = data.get('state', 'new')
            state_id = data.get('state_id') or self._state_ids_by_name.get(state_name, 1)
            prio_id = int(data.get('priority_id') or 2)
            art_type = art.get('type', 'note')
            create_type_id = self._article_type_ids_by_name.get(art_type, 12)
            ticket = {
                'id': tid,
                'number': str(10000 + tid),
                'title': data.get('title', 'Untitled ticket'),
                'group_id': gid,
                'owner_id': int(data.get('owner_id') or 1),
                'customer_id': cust_id,
                'state_id': state_id,
                'priority_id': prio_id,
                'create_article_type_id': create_type_id,
                'created_at': stamp,
                'updated_at': stamp,
                'escalation_at': None,
                'last_contact_agent_at': None,
                'last_contact_customer_at': None,
            }
            self._refresh_ticket_labels(ticket)
            self.tickets[tid] = ticket
            self.articles[tid] = []
            if art:
                self._add_article(tid, art, created_by_id=user['id'])
            return httpx.Response(201, json=self._serialize_ticket(ticket))

        if method == 'PUT' and m_ticket:
            csrf_err = self._check_csrf(request, sess)
            if csrf_err:
                return csrf_err
            tid = int(m_ticket.group(1))
            t = self.tickets.get(tid)
            if not t:
                return httpx.Response(404, json={'error': 'Ticket not found'})
            if not self._can_write_ticket(user, t):
                return httpx.Response(403, json={'error': 'Forbidden'})
            data = body_data or {}
            for field in ('owner_id', 'group_id', 'state_id', 'priority_id', 'title'):
                if field in data and data[field] is not None:
                    t[field] = data[field]
            t['updated_at'] = self._next_stamp()
            if isinstance(data.get('article'), dict):
                self._add_article(tid, data['article'], created_by_id=user['id'])
            return httpx.Response(200, json=self._serialize_ticket(t))

        m_arts = re.fullmatch(r'/api/v1/ticket_articles/by_ticket/([0-9]+)', path)
        if method == 'GET' and m_arts:
            tid = int(m_arts.group(1))
            t = self.tickets.get(tid)
            if not t:
                return httpx.Response(404, json={'error': 'Ticket not found'})
            if not self._can_read_ticket(user, t):
                return httpx.Response(403, json={'error': 'Forbidden'})
            is_staff = 'ticket.agent' in self._user_permissions(user)
            arts = [
                dict(a) for a in self.articles.get(tid, [])
                if is_staff or not a.get('internal')
            ]
            return httpx.Response(200, json=arts)

        if method == 'POST' and path == '/api/v1/ticket_articles':
            csrf_err = self._check_csrf(request, sess)
            if csrf_err:
                return csrf_err
            data = body_data or {}
            tid = int(data.get('ticket_id', 0))
            t = self.tickets.get(tid)
            if not t:
                return httpx.Response(404, json={'error': 'Ticket not found'})
            if not self._can_write_ticket(user, t):
                return httpx.Response(403, json={'error': 'Forbidden'})
            if 'ticket.agent' not in self._user_permissions(user) and data.get('internal'):
                return httpx.Response(403, json={'error': 'Customers cannot create internal notes'})
            created = self._add_article(tid, data, created_by_id=user['id'])
            return httpx.Response(201, json=dict(created))

        m_att = re.fullmatch(r'/api/v1/ticket_attachment/([0-9]+)/([0-9]+)/([0-9]+)', path)
        if method == 'GET' and m_att:
            tid, aid, att_id = int(m_att.group(1)), int(m_att.group(2)), int(m_att.group(3))
            t = self.tickets.get(tid)
            if not t:
                return httpx.Response(404, json={'error': 'Ticket not found'})
            if not self._can_read_ticket(user, t):
                return httpx.Response(403, json={'error': 'Forbidden'})
            art = next((a for a in self.articles.get(tid, []) if a['id'] == aid), None)
            if not art or ('ticket.agent' not in self._user_permissions(user) and art.get('internal')):
                return httpx.Response(404, json={'error': 'Article not found'})
            att = self.attachments.get((tid, aid, att_id))
            if not att:
                return httpx.Response(404, json={'error': 'Attachment not found'})
            return httpx.Response(
                200,
                content=att['bytes'],
                headers={
                    'Content-Type': 'application/octet-stream',
                    'Content-Disposition': f'attachment; filename="{att["filename"]}"',
                },
            )

        if method == 'GET' and path == '/api/v1/text_modules':
            page = int(params.get('page', ['1'])[0])
            per_page = int(params.get('per_page', ['20'])[0])
            rows = sorted(self.text_modules.values(), key=lambda r: r['id'])
            start = (page - 1) * per_page
            return httpx.Response(200, json=rows[start:start + per_page])

        m_tm = re.fullmatch(r'/api/v1/text_modules/([0-9]+)', path)
        if method == 'GET' and m_tm:
            tmid = int(m_tm.group(1))
            tm = self.text_modules.get(tmid)
            if not tm:
                return httpx.Response(404, json={'error': 'Text module not found'})
            return httpx.Response(200, json=dict(tm))

        if method == 'POST' and path == '/api/v1/knowledge_bases/init':
            csrf_err = self._check_csrf(request, sess)
            if csrf_err:
                return csrf_err
            content_ids = [int(x) for x in (body_data or {}).get('answer_translation_content_ids') or []]
            is_staff = 'ticket.agent' in self._user_permissions(user)
            return httpx.Response(200, json=self._build_kb_assets(content_ids, is_staff=is_staff))

        return httpx.Response(404, json={'error': f'Unhandled FakeZammad route: {method} {path}'})
