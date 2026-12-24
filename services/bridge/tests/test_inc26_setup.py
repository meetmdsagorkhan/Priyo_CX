"""Increment 26 — Settings / admin full (Zoho rebuild, GAP-MAP §16).

Tests run against the native-API test double in test_inbox.py; the
fixture below extends it with the native agent directory used by the
agents read-through and skill assignment. Live native-Zammad
verification is deferred to the CI native probe — this VM has no Docker.

Named evidence per test:
* test_business_time_* — pure calendar math, including the SQLite
  naive/aware trap (timestamps read back without tzinfo).
* test_company_* / test_rebranding_* — singleton settings + validation.
* test_business_hours_* — create/check/holiday-list delete guard.
* test_holiday_dates_* — impossible dates rejected.
* test_products_* — CRUD + duplicate name 409.
* test_happiness_* / test_gamescope_* — template validation, D-trim scope.
* test_agents_* — native-owned read-through (mocked directory).
* test_teams_* / test_roles_* / test_profiles_* / test_data_sharing_*.
* test_fields_* / test_layout_rules_* / test_validation_rules_* —
  builder guards (choice options, bad field refs, bad regex).
* test_email_templates_* — unknown {{variable}} rejected.
* test_ticket_templates_* / test_modules_* / test_languages_* /
  test_skills_* / test_time_tracking_* / test_general_*.
* test_migration_* / test_backup_* / test_sandbox_* / test_exports_* /
  test_recycle_bin_* — preview-only / manifest-only honesty.
* test_dev_* — secret_ref never holds a value, live refused, functions
  never execute, webhook tests never ping.
* test_dsr_* — intake, 30-day due date, illegal transitions, erasure
  needs the linked executed request.
* test_privacy_lists_* — domains, recipients, allow/block validation.
* test_personal_* — per-agent isolation of my-information/workstation.
* test_manager_gate_* — non-managers cannot write; reads stay open.
* test_every_*_action_is_audited — setup writes append audit rows.
"""
from datetime import date, datetime, timezone

import httpx
import pytest
from sqlalchemy import select

from priyo_bridge.audit_chain import verify_chain
from priyo_bridge.db import WorkspaceAudit, WorkspaceRecord
from priyo_bridge.setup_common import (
    business_preview, days_until, is_business_time, parse_iso_date, record_id,
)
from test_inbox import desk  # noqa: F401

G = 1
AGENTS = [
    {'id': 3, 'active': True, 'firstname': 'Manager', 'lastname': 'One',
     'email': 'manager@example.invalid', 'login': 'manager@example.invalid', 'roles': [{'name': 'Admin'}]},
    {'id': 7, 'active': True, 'firstname': 'Agent', 'lastname': 'Seven',
     'email': 'agent@example.invalid', 'login': 'agent@example.invalid', 'roles': [{'name': 'Agent'}]},
]


@pytest.fixture
def setup_env(desk):
    client, headers, state, as_user, sessions, engine = desk
    original = client.app.state.native_transport.handler

    def handler(request):
        path = request.url.path
        if path == '/api/v1/users/search':
            query = (request.url.params.get('query') or '').casefold()
            matches = [a for a in AGENTS if query in f"{a['firstname']} {a['lastname']}".casefold()]
            return httpx.Response(200, json=matches)
        if path.startswith('/api/v1/users/') and path.rsplit('/', 1)[1].isdigit():
            agent_id = int(path.rsplit('/', 1)[1])
            agent = next((a for a in AGENTS if a['id'] == agent_id), None)
            return httpx.Response(200, json=agent) if agent else httpx.Response(404)
        return original(request)

    client.app.state.native_transport = httpx.MockTransport(handler)
    return client, headers, state, as_user, sessions, engine


def post(client, headers, path, payload):
    return client.post(path, headers=headers, json=payload)


def put(client, headers, path, payload):
    return client.put(path, headers=headers, json=payload)


# ------------------------------------------------------------ pure helpers

def test_business_time_weekday_window_and_naive_sqlite_readback():
    calendar = {'timezone': 'Asia/Dhaka',
                'windows': {'sun': ['09:00', '18:00'], 'mon': ['09:00', '18:00']},
                'holiday_dates': []}
    # Sunday 2026-12-06 10:00 Dhaka — inside the window.
    assert is_business_time(calendar, datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)) is True
    # Same instant read back from SQLite drops tzinfo — must not crash.
    assert is_business_time(calendar, datetime(2026, 12, 6, 10, 0)) is True
    # 20:00 Dhaka is outside.
    assert is_business_time(calendar, datetime(2026, 12, 6, 20, 0, tzinfo=timezone.utc)) is False
    # Friday has no window.
    assert is_business_time(calendar, datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)) is False
    # Holiday closes an otherwise open day.
    assert is_business_time({**calendar, 'holiday_dates': ['2026-12-06']},
                            datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)) is False


def test_business_preview_and_days_until():
    calendar = {'timezone': 'Asia/Dhaka', 'windows': {'sun': ['09:00', '18:00']}, 'holiday_dates': []}
    assert business_preview(calendar, date(2026, 12, 6)) == 'open 09:00–18:00'
    assert business_preview(calendar, date(2026, 12, 7)) == 'closed'
    assert days_until('2026-12-31', today=date(2026, 12, 5)) == 26
    assert days_until('2026-12-01', today=date(2026, 12, 5)) == -4


def test_parse_iso_date_rejects_impossible_dates():
    assert parse_iso_date('2026-12-31').isoformat() == '2026-12-31'
    for bad in ('2026-02-31', '31-12-2026', 'not-a-date', '2026-13-01'):
        with pytest.raises(Exception):
            parse_iso_date(bad)
    assert record_id('setup_products', 1, 'Acme') == record_id('setup_products', 1, 'acme')


# ------------------------------------------------------------ organisation

def test_company_singleton_and_validation(setup_env):
    client, h, *_ = setup_env
    assert client.get(f'/cx/desk/setup/org/company?group_id={G}').json()['currency'] == 'BDT'
    bad = put(client, h, '/cx/desk/setup/org/company',
              {'group_id': G, 'name': 'Priyo', 'employee_count': 1,
               'primary_contact_email': 'not-an-email', 'phone': '', 'currency': 'BDT',
               'locale': 'bn-BD', 'website': '', 'address': ''})
    assert bad.status_code == 422
    saved = put(client, h, '/cx/desk/setup/org/company',
                {'group_id': G, 'name': 'Priyo Ltd', 'employee_count': 42,
                 'primary_contact_email': 'owner@priyo.example', 'phone': '+880', 'currency': 'BDT',
                 'locale': 'bn-BD', 'website': '', 'address': 'Dhaka'})
    assert saved.status_code == 200 and saved.json()['name'] == 'Priyo Ltd'
    assert client.get(f'/cx/desk/setup/org/company?group_id={G}').json()['employee_count'] == 42


def test_rebranding_colour_and_logo_validation(setup_env):
    client, h, *_ = setup_env
    bad_colour = put(client, h, '/cx/desk/setup/org/rebranding',
                     {'group_id': G, 'portal_name': 'Priyo Support', 'primary_colour': 'green',
                      'accent_colour': '#16865b', 'help_centre_title': '', 'logo_url': '', 'footer_text': ''})
    assert bad_colour.status_code == 422
    bad_logo = put(client, h, '/cx/desk/setup/org/rebranding',
                   {'group_id': G, 'portal_name': 'Priyo Support', 'primary_colour': '#196e4b',
                    'accent_colour': '#16865b', 'help_centre_title': '', 'logo_url': 'ftp://x/y.png', 'footer_text': ''})
    assert bad_logo.status_code == 422
    saved = put(client, h, '/cx/desk/setup/org/rebranding',
                {'group_id': G, 'portal_name': 'Priyo Support', 'primary_colour': '#196e4b',
                 'accent_colour': '#16865b', 'help_centre_title': '', 'logo_url': 'https://priyo.com/logo.png', 'footer_text': ''})
    assert saved.status_code == 200


def test_business_hours_create_check_and_holiday_guard(setup_env):
    client, h, *_ = setup_env
    holiday = post(client, h, '/cx/desk/setup/org/holiday-lists',
                   {'group_id': G, 'name': 'National 2026', 'description': '', 'dates': ['2026-12-16']})
    assert holiday.status_code == 201
    holiday_id = holiday.json()['id']
    bad_dates = post(client, h, '/cx/desk/setup/org/holiday-lists',
                     {'group_id': G, 'name': 'Bad', 'description': '', 'dates': ['2026-02-31']})
    assert bad_dates.status_code == 422
    calendar = post(client, h, '/cx/desk/setup/org/business-hours',
                    {'group_id': G, 'name': 'Dhaka support', 'timezone': 'Asia/Dhaka',
                     'windows': {}, 'holiday_list_id': holiday_id, 'active': True})
    assert calendar.status_code == 201
    calendar_id = calendar.json()['id']
    # Sunday 2026-12-06 04:00 UTC == 10:00 Dhaka, inside the default window.
    check = client.get(f'/cx/desk/setup/org/business-hours/{calendar_id}/check?group_id={G}&at=2026-12-06T04:00:00Z')
    assert check.status_code == 200 and check.json()['is_business_time'] is True
    # Holiday 2026-12-16 is a Wednesday — closed despite the window.
    check = client.get(f'/cx/desk/setup/org/business-hours/{calendar_id}/check?group_id={G}&at=2026-12-16T04:00:00Z')
    assert check.json()['is_business_time'] is False
    # A holiday list in use cannot be deleted.
    assert client.post(f'/cx/desk/setup/org/holiday-lists/{holiday_id}/delete?group_id={G}', headers=h, json={}).status_code == 409
    bad_tz = post(client, h, '/cx/desk/setup/org/business-hours',
                  {'group_id': G, 'name': 'Nowhere', 'timezone': 'Mars/Olympus',
                   'windows': {}, 'holiday_list_id': '', 'active': True})
    assert bad_tz.status_code == 422


def test_products_duplicate_name_rejected(setup_env):
    client, h, *_ = setup_env
    first = post(client, h, '/cx/desk/setup/org/products',
                 {'group_id': G, 'name': 'Priyo Wallet', 'sku': 'PW-1', 'category': '', 'description': '', 'active': True})
    assert first.status_code == 201
    assert post(client, h, '/cx/desk/setup/org/products',
                {'group_id': G, 'name': 'priyo wallet', 'sku': 'PW-2', 'category': '', 'description': '', 'active': True}).status_code == 409
    listed = client.get(f'/cx/desk/setup/org/products?group_id={G}').json()['items']
    assert len(listed) == 1


def test_happiness_template_and_gamescope_scope(setup_env):
    client, h, *_ = setup_env
    templates = client.get('/cx/desk/setup/org/happiness/templates').json()['items']
    assert len(templates) == 9
    bad = put(client, h, '/cx/desk/setup/org/happiness',
              {'group_id': G, 'enabled': True, 'rating_question': 'How was it?', 'scale': 'three',
               'rating_link_placement': 'every_reply', 'reopen_on_bad_rating': False,
               'notify_owner_on_bad_rating': True, 'template_id': 'nope'})
    assert bad.status_code == 422
    scope = client.get(f'/cx/desk/setup/org/gamescope?group_id={G}').json()
    assert scope['scope'] == 'quality_leaderboard_only'
    assert 'badges' in scope['not_built'] and 'challenges' in scope['not_built']


# ------------------------------------------------------------ people

def test_agents_read_through_native_directory(setup_env):
    client, h, *_ = setup_env
    found = client.get('/cx/desk/setup/people/agents?q=agent').json()
    assert found['native_owned'] is True
    assert [a['name'] for a in found['items']] == ['Agent Seven']
    assert client.get('/cx/desk/setup/people/agents?q=a').status_code == 422


def test_teams_roles_profiles_data_sharing(setup_env):
    client, h, *_ = setup_env
    team = post(client, h, '/cx/desk/setup/people/teams',
                {'group_id': G, 'name': 'Payments', 'description': '', 'sources': ['email', 'chat'],
                 'member_ids': [7]})
    assert team.status_code == 201
    assert post(client, h, '/cx/desk/setup/people/teams',
                {'group_id': G, 'name': 'Bad sources', 'description': '', 'sources': ['pigeon'],
                 'member_ids': []}).status_code == 422
    roles = client.get(f'/cx/desk/setup/people/roles?group_id={G}').json()
    assert roles['native_owned'] is True
    assert {r['name'] for r in roles['items']} == {'CEO', 'Manager', 'Agent'}
    assert client.post('/cx/desk/setup/people/roles/role-ceo/delete?group_id=1', headers=h, json={}).status_code == 409
    profile = post(client, h, '/cx/desk/setup/people/profiles',
                   {'group_id': G, 'name': 'Senior agent', 'description': '', 'based_on_role': 'Agent',
                    'permissions': {'tickets': 'write', 'reports': 'read'}})
    assert profile.status_code == 201
    assert post(client, h, '/cx/desk/setup/people/profiles',
                {'group_id': G, 'name': 'Bad perms', 'description': '', 'based_on_role': '',
                 'permissions': {'tickets': 'delete'}}).status_code == 422
    rule = post(client, h, '/cx/desk/setup/people/data-sharing',
                {'group_id': G, 'name': 'Payments see all', 'rule': 'all_groups', 'applies_to': ['Manager'], 'active': True})
    assert rule.status_code == 201
    assignment = put(client, h, '/cx/desk/setup/people/team-assignment',
                     {'group_id': G, 'enabled': False})
    assert assignment.status_code == 200 and assignment.json()['enabled'] is False


# ------------------------------------------------------------ customization

def test_fields_layout_rules_validation_rules(setup_env):
    client, h, *_ = setup_env
    no_options = post(client, h, '/cx/desk/setup/custom/fields',
                      {'group_id': G, 'module': 'ticket', 'name': 'priority_reason', 'label': 'Priority reason',
                       'field_type': 'dropdown', 'required': False, 'options': [], 'default_value': '', 'active': True})
    assert no_options.status_code == 422
    field = post(client, h, '/cx/desk/setup/custom/fields',
                 {'group_id': G, 'module': 'ticket', 'name': 'priority_reason', 'label': 'Priority reason',
                  'field_type': 'dropdown', 'required': False, 'options': ['Fraud', 'Delay'], 'default_value': '', 'active': True})
    assert field.status_code == 201
    field_id = field.json()['id']
    layout = post(client, h, '/cx/desk/setup/custom/layouts',
                  {'group_id': G, 'name': 'Payments layout', 'module': 'ticket', 'description': '',
                   'sections': [], 'active': True})
    assert layout.status_code == 201
    layout_id = layout.json()['id']
    bad_rule = post(client, h, '/cx/desk/setup/custom/layout-rules',
                    {'group_id': G, 'layout_id': layout_id, 'name': 'Show reason',
                     'condition_field': 'missing-field', 'condition_operator': 'equals',
                     'condition_value': 'Fraud', 'action': 'show', 'target_field': field_id, 'action_value': '', 'active': True})
    assert bad_rule.status_code == 422
    rule = post(client, h, '/cx/desk/setup/custom/layout-rules',
                {'group_id': G, 'layout_id': layout_id, 'name': 'Show reason',
                 'condition_field': field_id, 'condition_operator': 'equals',
                 'condition_value': 'Fraud', 'action': 'show', 'target_field': field_id, 'action_value': '', 'active': True})
    assert rule.status_code == 201
    bad_regex = post(client, h, '/cx/desk/setup/custom/validation-rules',
                     {'group_id': G, 'field_id': field_id, 'name': 'Bad regex',
                      'rule_type': 'regex', 'expression': '([', 'message': 'Nope', 'active': True})
    assert bad_regex.status_code == 422
    dep = post(client, h, '/cx/desk/setup/custom/field-dependencies',
               {'group_id': G, 'controlling_field_id': field_id, 'controlled_field_id': field_id, 'mapping': {}, 'active': True})
    assert dep.status_code == 422
    # Deleting the field is refused while rules reference it.
    assert client.post(f'/cx/desk/setup/custom/fields/{field_id}/delete?group_id={G}', headers=h, json={}).status_code == 409


def test_email_templates_reject_unknown_variables(setup_env):
    client, h, *_ = setup_env
    bad = post(client, h, '/cx/desk/setup/custom/email-templates',
               {'group_id': G, 'name': 'Bad vars', 'audience': 'contact',
                'subject': 'Hi {{customer_name}}', 'body': 'Your secret is {{password}}.', 'active': True})
    assert bad.status_code == 422
    good = post(client, h, '/cx/desk/setup/custom/email-templates',
                {'group_id': G, 'name': 'Ticket acknowledged', 'audience': 'contact',
                 'subject': 'Ticket {{ticket_number}} received',
                 'body': 'Hello {{customer_name}}, we have ticket {{ticket_number}}.', 'active': True})
    assert good.status_code == 201
    template_id = good.json()['id']
    rule = post(client, h, '/cx/desk/setup/custom/notification-rules',
                {'group_id': G, 'name': 'Acknowledge', 'event': 'ticket_created',
                 'recipients': 'contact', 'template_id': template_id, 'channel': 'email', 'active': True})
    assert rule.status_code == 201
    # Template in use cannot be deleted.
    assert client.post(f'/cx/desk/setup/custom/email-templates/{template_id}/delete?group_id={G}', headers=h, json={}).status_code == 409


def test_ticket_templates_modules_languages_skills_time_general(setup_env):
    client, h, *_ = setup_env
    bad_prefill = post(client, h, '/cx/desk/setup/custom/ticket-templates',
                       {'group_id': G, 'name': 'Bad', 'prefilled': {'secret': 'x'}, 'show_to_contact': False, 'active': True})
    assert bad_prefill.status_code == 422
    good = post(client, h, '/cx/desk/setup/custom/ticket-templates',
                {'group_id': G, 'name': 'Refund request', 'prefilled': {'title': 'Refund'}, 'show_to_contact': True, 'active': True})
    assert good.status_code == 201
    assert client.put('/cx/desk/setup/custom/modules/tickets', headers=h, json={'group_id': G, 'enabled': False}).status_code == 422
    hidden = client.put('/cx/desk/setup/custom/modules/gamification', headers=h, json={'group_id': G, 'enabled': False})
    assert hidden.status_code == 200 and hidden.json()['enabled'] is False
    bad_lang = put(client, h, '/cx/desk/setup/custom/languages',
                   {'group_id': G, 'enabled': ['en'], 'default': 'bn'})
    assert bad_lang.status_code == 422
    skill = post(client, h, '/cx/desk/setup/custom/skills',
                 {'group_id': G, 'name': 'Payments', 'category': '', 'description': ''})
    assert skill.status_code == 201
    skill_id = skill.json()['id']
    assigned = post(client, h, f'/cx/desk/setup/custom/skills/{skill_id}/assign',
                    {'group_id': G, 'agent_id': 7})
    assert assigned.status_code == 200 and assigned.json()['data']['agent_ids'] == [7]
    assert post(client, h, f'/cx/desk/setup/custom/skills/{skill_id}/assign',
                {'group_id': G, 'agent_id': 999}).status_code == 422
    bad_rounding = put(client, h, '/cx/desk/setup/custom/time-tracking',
                       {'group_id': G, 'billable_default': False, 'rounding_minutes': 7, 'cost_rates': []})
    assert bad_rounding.status_code == 422
    bad_tz = put(client, h, '/cx/desk/setup/custom/general',
                 {'group_id': G, 'timezone': 'Nowhere/Here', 'date_format': 'DD MMM YYYY', 'time_format': '12h',
                  'default_language': 'en', 'ticket_number_prefix': 'PRIYO', 'default_group_id': 0,
                  'week_start': 'sun', 'auto_close_days': 0})
    assert bad_tz.status_code == 422


# ------------------------------------------------------------ data admin

def test_migration_preview_only_and_backup_and_sandbox(setup_env):
    client, h, *_ = setup_env
    mapping = post(client, h, '/cx/desk/setup/data/migration/mappings',
                   {'group_id': G, 'name': 'Zendesk tickets', 'source': 'zendesk', 'object': 'tickets',
                    'field_map': {'subject': 'title'}})
    assert mapping.status_code == 201
    job = post(client, h, '/cx/desk/setup/data/migration/jobs',
               {'group_id': G, 'mapping_id': mapping.json()['id'], 'name': 'First import', 'source_rows': 120})
    assert job.status_code == 201
    assert job.json()['data']['status'] == 'preview'
    assert job.json()['data']['imported_rows'] == 0
    backup = post(client, h, '/cx/desk/setup/data/backups',
                  {'group_id': G, 'name': 'Weekly full', 'kind': 'full', 'frequency': 'weekly'})
    assert backup.status_code == 201
    verified = post(client, h, f"/cx/desk/setup/data/backups/{backup.json()['id']}/verify",
                    {'group_id': G, 'verified': True, 'checksum': 'abc123'})
    assert verified.status_code == 200 and verified.json()['data']['status'] == 'verified'
    sandbox = post(client, h, '/cx/desk/setup/data/sandbox/refresh?group_id=1', {})
    assert sandbox.status_code == 200 and sandbox.json()['status'] == 'refresh_requested'
    export = post(client, h, '/cx/desk/setup/data/exports',
                  {'group_id': G, 'object': 'tickets', 'name': 'All tickets', 'filters': {}})
    assert export.status_code == 201
    assert export.json()['data']['file_ready'] is False
    log = client.get(f'/cx/desk/setup/data/bulk-action-log?group_id={G}', headers=h).json()
    assert log['items'] == []


def test_recycle_bin_restore_and_purge(setup_env):
    client, h, state, as_user, sessions, engine = setup_env
    product = post(client, h, '/cx/desk/setup/org/products',
                   {'group_id': G, 'name': 'Doomed', 'sku': '', 'category': '', 'description': '', 'active': True})
    product_id = product.json()['id']
    assert client.post(f'/cx/desk/setup/org/products/{product_id}/delete?group_id={G}', headers=h, json={}).status_code == 200
    bin_items = client.get(f'/cx/desk/setup/data/recycle-bin?group_id={G}', headers=h).json()['items']
    assert any(item['id'] == product_id for item in bin_items)
    restored = client.post(f'/cx/desk/setup/data/recycle-bin/{product_id}/restore?group_id={G}', headers=h, json={})
    assert restored.status_code == 200 and restored.json()['deleted'] is False
    listed = client.get(f'/cx/desk/setup/org/products?group_id={G}').json()['items']
    assert any(item['id'] == product_id for item in listed)
    # Purge is refused while audit rows reference the record.
    client.post(f'/cx/desk/setup/org/products/{product_id}/delete?group_id={G}', headers=h, json={})
    assert client.post(f'/cx/desk/setup/data/recycle-bin/{product_id}/purge?group_id={G}', headers=h, json={}).status_code == 409


# ------------------------------------------------------------ developer space

def test_dev_connections_functions_webhooks_mobile(setup_env):
    client, h, *_ = setup_env
    pasted = post(client, h, '/cx/desk/setup/dev/connections',
                  {'group_id': G, 'name': 'Bad', 'provider': 'Example', 'auth_type': 'api_key',
                   'base_url': 'https://example.com', 'scopes': [], 'secret_ref': 'sk-live-abc123'})
    assert pasted.status_code == 422
    conn = post(client, h, '/cx/desk/setup/dev/connections',
                {'group_id': G, 'name': 'Example CRM', 'provider': 'Example', 'auth_type': 'oauth2',
                 'base_url': 'https://example.com', 'scopes': [], 'secret_ref': 'EXAMPLE_API_KEY'})
    assert conn.status_code == 201
    conn_id = conn.json()['id']
    live = post(client, h, f'/cx/desk/setup/dev/connections/{conn_id}/connect',
                {'group_id': G, 'mode': 'live'})
    assert live.status_code == 501
    test = post(client, h, f'/cx/desk/setup/dev/connections/{conn_id}/connect',
                {'group_id': G, 'mode': 'test'})
    assert test.status_code == 200 and test.json()['data']['status'] == 'connected_test'
    fn = post(client, h, '/cx/desk/setup/dev/functions',
              {'group_id': G, 'name': 'Escalate old', 'trigger': 'scheduled',
               'description': '', 'code': 'return true;', 'active': True})
    assert fn.status_code == 201
    assert post(client, h, f"/cx/desk/setup/dev/functions/{fn.json()['id']}/test-run",
                {'group_id': G}).status_code == 501
    bad_hook = post(client, h, '/cx/desk/setup/dev/webhooks/subscriptions',
                    {'group_id': G, 'name': 'Plain', 'url': 'http://example.com/hook',
                     'events': ['ticket.created'], 'secret_ref': '', 'active': True})
    assert bad_hook.status_code == 422
    hook = post(client, h, '/cx/desk/setup/dev/webhooks/subscriptions',
                {'group_id': G, 'name': 'CRM hook', 'url': 'https://example.com/hook',
                 'events': ['ticket.created'], 'secret_ref': '', 'active': True})
    assert hook.status_code == 201
    dry = post(client, h, f"/cx/desk/setup/dev/webhooks/subscriptions/{hook.json()['id']}/test",
               {'group_id': G})
    assert dry.status_code == 200 and dry.json()['test'] == 'refused' and dry.json()['delivered'] is False  # round 2.9: real pings, local core only
    inbound = client.get(f'/cx/desk/setup/dev/webhooks/inbound?group_id={G}').json()
    assert any(r['channel'] == 'whatsapp' for r in inbound['receivers'])
    bad_mobile = put(client, h, '/cx/desk/setup/dev/mobile',
                     {'group_id': G, 'app_name': 'Priyo CX', 'deep_link_scheme': 'priyo',
                      'push_provider': 'none', 'android_package': '', 'ios_bundle_id': '', 'enabled': True})
    assert bad_mobile.status_code == 422
    extensions = client.get(f'/cx/desk/setup/dev/extensions?group_id={G}').json()
    assert extensions['items'] == []


# ------------------------------------------------------------ privacy

def test_dsr_intake_transitions_and_due_date(setup_env):
    client, h, *_ = setup_env
    created = post(client, h, '/cx/desk/setup/privacy/dsr',
                   {'group_id': G, 'type': 'access', 'customer_id': 30,
                    'requested_by': 'Customer', 'reason': 'I want my data.',
                    'linked_erasure_request_id': ''})
    assert created.status_code == 201
    dsr_id = created.json()['id']
    data = created.json()['data']
    assert data['status'] == 'received'
    # Due 30 days after receipt.
    assert (datetime.fromisoformat(data['due_at']).date() - datetime.fromisoformat(data['created_at']).date()).days == 30
    # received -> approved skips in_review.
    assert post(client, h, f'/cx/desk/setup/privacy/dsr/{dsr_id}/transition',
                {'group_id': G, 'status': 'approved', 'note': ''}).status_code == 409
    assert post(client, h, f'/cx/desk/setup/privacy/dsr/{dsr_id}/transition',
                {'group_id': G, 'status': 'in_review', 'note': ''}).status_code == 200
    erasure = post(client, h, '/cx/desk/setup/privacy/dsr',
                   {'group_id': G, 'type': 'erasure', 'customer_id': 30,
                    'requested_by': 'Customer', 'reason': 'Delete everything.',
                    'linked_erasure_request_id': ''})
    erasure_id = erasure.json()['id']
    post(client, h, f'/cx/desk/setup/privacy/dsr/{erasure_id}/transition',
         {'group_id': G, 'status': 'in_review', 'note': ''})
    post(client, h, f'/cx/desk/setup/privacy/dsr/{erasure_id}/transition',
         {'group_id': G, 'status': 'approved', 'note': ''})
    # Erasure cannot be marked executed without a linked executed request.
    assert post(client, h, f'/cx/desk/setup/privacy/dsr/{erasure_id}/transition',
                {'group_id': G, 'status': 'executed', 'note': ''}).status_code == 409


def test_privacy_lists_validation(setup_env):
    client, h, *_ = setup_env
    assert post(client, h, '/cx/desk/setup/privacy/trusted-domains',
                {'group_id': G, 'domain': 'not a domain', 'purpose': 'widget', 'active': True}).status_code == 422
    assert post(client, h, '/cx/desk/setup/privacy/trusted-domains',
                {'group_id': G, 'domain': 'support.priyo.com', 'purpose': 'widget', 'active': True}).status_code == 201
    assert post(client, h, '/cx/desk/setup/privacy/email-recipients',
                {'group_id': G, 'pattern': 'junk', 'list': 'allow', 'scope': 'outbound', 'reason': '', 'active': True}).status_code == 422
    assert post(client, h, '/cx/desk/setup/privacy/email-recipients',
                {'group_id': G, 'pattern': '@priyo.com', 'list': 'allow', 'scope': 'outbound', 'reason': '', 'active': True}).status_code == 201
    assert post(client, h, '/cx/desk/setup/privacy/allow-block',
                {'group_id': G, 'type': 'block', 'kind': 'ip', 'value': '999.1.1.1', 'reason': '', 'active': True}).status_code == 422
    assert post(client, h, '/cx/desk/setup/privacy/allow-block',
                {'group_id': G, 'type': 'block', 'kind': 'ip', 'value': '203.0.113.7', 'reason': 'abuse', 'active': True}).status_code == 201
    assert put(client, h, '/cx/desk/setup/privacy/attachments-control',
               {'group_id': G, 'max_size_mb': 10, 'allowed_extensions': ['exe'],
                'blocked_extensions': ['exe'], 'scan_required': True, 'quarantine_on_fail': True}).status_code == 422
    bad_job = post(client, h, '/cx/desk/setup/privacy/anonymization/jobs',
                   {'group_id': G, 'customer_ids': []})
    assert bad_job.status_code == 422
    job = post(client, h, '/cx/desk/setup/privacy/anonymization/jobs',
               {'group_id': G, 'customer_ids': [30, 31]})
    assert job.status_code == 201 and job.json()['data']['status'] == 'recorded'


# ------------------------------------------------------------ personalization

def test_personal_per_agent_isolation(setup_env):
    client, h, state, as_user, *_ = setup_env
    mine = client.get('/cx/desk/setup/personal/my-profile').json()
    assert mine['id'] == 3 and mine['manager'] is True
    put(client, h, '/cx/desk/setup/personal/my-information',
        {'display_name': 'Boss', 'job_title': 'Lead', 'phone': '', 'location': 'Dhaka', 'bio': '', 'avatar_url': ''})
    as_user(7)
    assert client.get('/cx/desk/setup/personal/my-profile').json()['display_name'] == 'Test'
    put(client, h, '/cx/desk/setup/personal/my-information',
        {'display_name': 'Agent Seven', 'job_title': 'Agent', 'phone': '', 'location': '', 'bio': '', 'avatar_url': ''})
    as_user(3)
    assert client.get('/cx/desk/setup/personal/my-profile').json()['display_name'] == 'Boss'
    bad_column = put(client, h, '/cx/desk/setup/personal/workstation',
                     {'group_id': G, 'default_queue': 'my_tickets', 'default_group_id': 0,
                      'list_density': 'comfortable', 'inspector_default_tab': 'details',
                      'ticket_columns': ['number', 'telepathy'], 'theme': 'system'})
    assert bad_column.status_code == 422
    saved = put(client, h, '/cx/desk/setup/personal/workstation',
                {'group_id': G, 'default_queue': 'unassigned', 'default_group_id': 0,
                 'list_density': 'compact', 'inspector_default_tab': 'time',
                 'ticket_columns': ['number', 'subject'], 'theme': 'dark'})
    assert saved.status_code == 200 and saved.json()['default_queue'] == 'unassigned'
    as_user(7)
    other = client.get(f'/cx/desk/setup/personal/workstation?group_id={G}').json()
    assert other['default_queue'] == 'my_tickets'

    # A2-C-2: the exact record GET returns must save back (it carries the
    # server-owned agent_id/theme); a spoofed agent_id is ignored, never
    # stored — the session decides whose workstation this is.
    as_user(3)
    record = client.get(f'/cx/desk/setup/personal/workstation?group_id={G}').json()
    round_trip = put(client, h, '/cx/desk/setup/personal/workstation',
                     {'group_id': G, **record, 'agent_id': 999999,
                      'list_density': 'comfortable'})
    assert round_trip.status_code == 200, round_trip.text
    assert round_trip.json()['agent_id'] == 3
    assert round_trip.json()['list_density'] == 'comfortable'
    empty_columns = put(client, h, '/cx/desk/setup/personal/workstation',
                        {'group_id': G, 'ticket_columns': []})
    assert empty_columns.status_code == 422
    assert 'at least one ticket column' in empty_columns.text


# ------------------------------------------------------------ gates + audit

def test_manager_gate_and_reads(setup_env):
    client, h, state, as_user, *_ = setup_env
    as_user(7)
    assert post(client, h, '/cx/desk/setup/org/products',
                {'group_id': G, 'name': 'Nope', 'sku': '', 'category': '', 'description': '', 'active': True}).status_code == 403
    assert client.get(f'/cx/desk/setup/org/products?group_id={G}').status_code == 200
    as_user(8)
    assert client.get(f'/cx/desk/setup/org/products?group_id={G}').status_code == 200
    assert client.get('/cx/desk/setup/privacy/audit-log?group_id=1', headers=h).status_code == 403


def test_every_setup_action_is_audited(setup_env):
    client, h, state, as_user, sessions, engine = setup_env
    post(client, h, '/cx/desk/setup/org/products',
         {'group_id': G, 'name': 'Audited', 'sku': '', 'category': '', 'description': '', 'active': True})
    put(client, h, '/cx/desk/setup/org/company',
        {'group_id': G, 'name': 'Priyo', 'employee_count': 1,
         'primary_contact_email': 'owner@priyo.example', 'phone': '', 'currency': 'BDT',
         'locale': 'bn-BD', 'website': '', 'address': ''})
    with sessions() as db:
        actions = {row.action for row in db.scalars(select(WorkspaceAudit))}
        assert 'setup.product_created' in actions
        assert 'setup.company_updated' in actions
        assert verify_chain(db)['status'] == 'valid'


# ------------------------------------------------------------ supplement:
# Layouts & Fields, audit-verified 2026-12-05 (ZOHO-AUDIT.md supplement)

def test_seeded_fields_list_search_and_type_filter(setup_env):
    client, h, *_ = setup_env
    listed = client.get(f'/cx/desk/setup/custom/fields?group_id={G}&module=ticket').json()
    assert listed['seeded_count'] == 21
    names = {item['data']['name'] for item in listed['items']}
    for needed in ('subject', 'category', 'sub_category', 'priority', 'classifications',
                   'due_date', 'product_name', 'ticket_owner', 'status', 'language'):
        assert needed in names, needed
    subject = next(i for i in listed['items'] if i['data']['name'] == 'subject')
    assert subject['data']['api_name'] == 'subject'
    assert subject['data']['department'] == 'Support'
    assert subject['data']['field_type'] == 'text'
    searched = client.get(f'/cx/desk/setup/custom/fields?group_id={G}&module=ticket&q=prior').json()
    assert {i['data']['name'] for i in searched['items']} == {'priority'}
    picklists = client.get(f'/cx/desk/setup/custom/fields?group_id={G}&module=ticket&field_type=dropdown').json()
    assert picklists['items'] and all(i['data']['field_type'] == 'dropdown' for i in picklists['items'])
    assert {i['data']['name'] for i in picklists['items']} >= {'category', 'priority', 'status'}


def test_field_limits_enforced_per_bucket(setup_env):
    client, h, *_ = setup_env
    limits = client.get(f'/cx/desk/setup/custom/fields/limits?group_id={G}&module=ticket').json()['limits']
    lookup = next(l for l in limits if l['bucket'] == 'lookup')
    assert lookup == {'bucket': 'lookup', 'limit': 5, 'used': 0, 'left': 5}
    for n in range(5):
        created = post(client, h, '/cx/desk/setup/custom/fields',
                       {'group_id': G, 'module': 'ticket', 'name': f'ref_{n}', 'label': f'Reference {n}',
                        'field_type': 'lookup', 'required': False, 'options': [], 'default_value': '', 'active': True})
        assert created.status_code == 201
    sixth = post(client, h, '/cx/desk/setup/custom/fields',
                 {'group_id': G, 'module': 'ticket', 'name': 'ref_5', 'label': 'Reference 5',
                  'field_type': 'lookup', 'required': False, 'options': [], 'default_value': '', 'active': True})
    assert sixth.status_code == 409
    limits = client.get(f'/cx/desk/setup/custom/fields/limits?group_id={G}&module=ticket').json()['limits']
    assert next(l for l in limits if l['bucket'] == 'lookup')['left'] == 0


def test_default_layout_seeded_and_editable(setup_env):
    client, h, *_ = setup_env
    layouts = client.get(f'/cx/desk/setup/custom/layouts?group_id={G}').json()['items']
    default = next(i for i in layouts if i['id'] == 'layout-default')
    assert default['data']['name'] == 'Testbusiness'
    assert default['data']['profiles'] == ['Support Administrator', 'Agent']
    assert default['data']['show_in_help_center'] is True
    assert [s['title'] for s in default['data']['sections']] == ['Ticket Information', 'Additional Information']
    detail = client.get(f'/cx/desk/setup/custom/layouts/layout-default?group_id={G}').json()
    assert len(detail['unused_fields']) == 21
    assert any(f['id'] == 'field-category' for f in detail['unused_fields'])
    # Click-to-add: put Subject into Ticket Information; unused shrinks.
    saved = put(client, h, '/cx/desk/setup/custom/layouts/layout-default',
                {'group_id': G, 'name': 'Testbusiness', 'module': 'ticket', 'description': 'Default ticket layout',
                 'sections': [{'title': 'Ticket Information', 'field_ids': ['field-subject']},
                              {'title': 'Additional Information', 'field_ids': []}],
                 'profiles': ['Support Administrator', 'Agent'], 'show_in_help_center': True, 'active': True})
    assert saved.status_code == 200
    detail = client.get(f'/cx/desk/setup/custom/layouts/layout-default?group_id={G}').json()
    assert len(detail['unused_fields']) == 20
    assert all(f['id'] != 'field-subject' for f in detail['unused_fields'])
    # The default layout cannot be deleted.
    assert client.post('/cx/desk/setup/custom/layouts/layout-default/delete?group_id=1', headers=h, json={}).status_code == 409


def test_layout_rule_secondary_condition_and_zoho_actions(setup_env):
    client, h, *_ = setup_env
    rule = post(client, h, '/cx/desk/setup/custom/layout-rules',
                {'group_id': G, 'layout_id': 'layout-default', 'name': 'Show due date',
                 'condition_field': 'field-status', 'condition_operator': 'equals',
                 'condition_value': 'OPEN',
                 'secondary_condition': {'field': 'field-priority', 'operator': 'equals', 'value': 'High'},
                 'action': 'show_fields', 'target_field': 'field-due_date', 'action_value': '',
                 'apply_to_help_center': True, 'active': True})
    assert rule.status_code == 201
    assert rule.json()['data']['secondary_condition']['field'] == 'field-priority'
    assert rule.json()['data']['apply_to_help_center'] is True
    bad_secondary = post(client, h, '/cx/desk/setup/custom/layout-rules',
                         {'group_id': G, 'layout_id': 'layout-default', 'name': 'Bad secondary',
                          'condition_field': 'field-status', 'condition_operator': 'equals',
                          'condition_value': 'OPEN',
                          'secondary_condition': {'field': 'field-priority'},
                          'action': 'show_sections', 'target_field': 'field-due_date', 'action_value': '',
                          'apply_to_help_center': False, 'active': True})
    assert bad_secondary.status_code == 422
    mandatory = post(client, h, '/cx/desk/setup/custom/layout-rules',
                     {'group_id': G, 'layout_id': 'layout-default', 'name': 'Require resolution',
                      'condition_field': 'field-status', 'condition_operator': 'equals',
                      'condition_value': 'CLOSED', 'secondary_condition': {},
                      'action': 'set_mandatory', 'target_field': 'field-resolution', 'action_value': '',
                      'apply_to_help_center': False, 'active': True})
    assert mandatory.status_code == 201


def test_validation_rules_listed_by_field_name(setup_env):
    client, h, *_ = setup_env
    for expression in ("Contact Name is Muse test", "Contact Name is empty"):
        created = post(client, h, '/cx/desk/setup/custom/validation-rules',
                       {'group_id': G, 'field_id': 'field-contact_name', 'name': '',
                        'rule_type': 'required_if', 'expression': expression,
                        'message': 'Check the contact name.', 'active': True})
        assert created.status_code == 201
        assert created.json()['data']['name'] == 'Contact Name'
    listed = client.get(f'/cx/desk/setup/custom/validation-rules?group_id={G}').json()
    assert len(listed['by_field']['field-contact_name']) == 2
    assert all(item['field_name'] == 'Contact Name' for item in listed['items'])


def test_field_dependencies_picklist_only(setup_env):
    client, h, *_ = setup_env
    listed = client.get(f'/cx/desk/setup/custom/field-dependencies?group_id={G}').json()['items']
    assert any(i['id'] == 'dep-category-sub_category' for i in listed)
    good = post(client, h, '/cx/desk/setup/custom/field-dependencies',
                {'group_id': G, 'controlling_field_id': 'field-priority',
                 'controlled_field_id': 'field-classifications',
                 'mapping': {'High': ['Problem', 'Feature']}, 'active': True})
    assert good.status_code == 201
    bad = post(client, h, '/cx/desk/setup/custom/field-dependencies',
               {'group_id': G, 'controlling_field_id': 'field-subject',
                'controlled_field_id': 'field-sub_category', 'mapping': {}, 'active': True})
    assert bad.status_code == 422


def test_field_permissions_zoho_levels(setup_env):
    client, h, *_ = setup_env
    saved = put(client, h, '/cx/desk/setup/custom/field-permissions',
                {'group_id': G, 'permissions': {'field-subject': {'Support Administrator': 'read_only'}}})
    assert saved.status_code == 200
    assert saved.json()['permissions']['field-subject']['Support Administrator'] == 'read_only'
    assert saved.json()['levels']['read_only'] == 'Read Only'
    # Legacy spellings normalise onto the Zoho levels.
    aliased = put(client, h, '/cx/desk/setup/custom/field-permissions',
                  {'group_id': G, 'permissions': {'field-subject': {'Support Administrator': 'visible'}}})
    assert aliased.json()['permissions']['field-subject']['Support Administrator'] == 'read_only'
    bad = put(client, h, '/cx/desk/setup/custom/field-permissions',
              {'group_id': G, 'permissions': {'field-subject': {'Support Administrator': 'delete'}}})
    assert bad.status_code == 422


def test_search_fields_all_vs_specific(setup_env):
    client, h, *_ = setup_env
    current = client.get(f'/cx/desk/setup/custom/search-fields?group_id={G}').json()
    assert current['mode'] == 'all'
    assert current['all_fields_count'] == 21
    saved = put(client, h, '/cx/desk/setup/custom/search-fields',
                {'group_id': G, 'mode': 'specific', 'fields': {'ticket': ['field-subject', 'field-status']}})
    assert saved.status_code == 200 and saved.json()['mode'] == 'specific'
    assert client.get(f'/cx/desk/setup/custom/search-fields?group_id={G}').json()['fields']['ticket'] == ['field-subject', 'field-status']


def test_ticket_status_defaults_and_fallback(setup_env):
    client, h, *_ = setup_env
    current = client.get(f'/cx/desk/setup/custom/ticket-status?group_id={G}').json()
    labels = [(s['label'], s['state_group'], s['default']) for s in current['statuses']]
    assert labels == [('Open', 'OPEN', True), ('On Hold', 'ON HOLD', False),
                      ('Escalated', 'OPEN', False), ('Closed', 'CLOSED', False)]
    assert current['fallback_note'] == 'Ticket status will be reset to default on customer reply.'
    two_defaults = put(client, h, '/cx/desk/setup/custom/ticket-status',
                       {'group_id': G, 'statuses': [
                           {'label': 'Open', 'native_state': 'open', 'state_group': 'OPEN', 'default': True},
                           {'label': 'Waiting', 'native_state': 'pending reminder', 'state_group': 'ON HOLD', 'default': True}]})
    assert two_defaults.status_code == 422
    added = put(client, h, '/cx/desk/setup/custom/ticket-status',
                {'group_id': G, 'statuses': [
                    {'label': 'Open', 'native_state': 'open', 'state_group': 'OPEN', 'default': True},
                    {'label': 'On Hold', 'native_state': 'pending reminder', 'state_group': 'ON HOLD', 'default': False},
                    {'label': 'Escalated', 'native_state': 'open', 'state_group': 'OPEN', 'default': False},
                    {'label': 'Closed', 'native_state': 'closed', 'state_group': 'CLOSED', 'default': False},
                    {'label': 'Waiting', 'native_state': 'pending reminder', 'state_group': 'ON HOLD', 'default': False}]})
    assert added.status_code == 200
    assert len(added.json()['statuses']) == 5
