"""Milestone E1 smoke tests verifying isolated DB, FakeZammad, ACLs, ClamAV, fault recovery, and UI contracts."""
from __future__ import annotations

import base64
import uuid

import httpx
import pytest

from priyo_bridge.migrate import REVISION
from .harness import EICAR_TEST_SIGNATURE, E2EHarness


@pytest.mark.tier1
@pytest.mark.module('M18')
def test_bridge_readiness_and_prefix_middleware(e2e_env: E2EHarness) -> None:
    anon = e2e_env.as_anonymous()
    live = anon.get('/health/live')
    assert live.status_code == 200
    assert live.json()['status'] == 'alive'

    ready = anon.get('/health/ready')
    assert ready.status_code == 200
    assert ready.json() == {'status': 'ready', 'schema_revision': REVISION, 'core_backend': 'zammad'}

    status = anon.get('/priyo/cx/status')
    assert status.status_code == 200
    assert status.json()['name'] == 'Priyo CX'


@pytest.mark.tier1
@pytest.mark.module('M01')
def test_personas_acls_org_isolation_and_csrf_boundaries(bridge_client: E2EHarness) -> None:
    env = bridge_client

    # Manager aliases
    for alias in ('manager', 'manager1', 'manager2'):
        me = env.as_manager(alias).get('/cx/me')
        assert me.status_code == 200
        assert me.json()['manager'] is True

    # Agent aliases & group ACLs
    for alias in ('agent_a', 'agent1'):
        me = env.as_agent(alias).get('/cx/me')
        assert me.status_code == 200
        assert me.json()['manager'] is False
        assert 1 in me.json()['group_ids']

    # Group 2 agent cannot access Group 1 ticket 101; can access Group 2 ticket 103
    for alias in ('agent_b', 'agent_group2'):
        agent_b = env.as_agent(alias)
        assert agent_b.get('/cx/desk/tickets/101').status_code == 403
        assert agent_b.get('/cx/desk/tickets/103').status_code == 200

    # Read-only agent sees ticket 101 with can_write=False and is rejected on write
    for alias in ('agent_ro', 'agent_readonly'):
        ro = env.as_agent(alias)
        detail = ro.get('/cx/desk/tickets/101')
        assert detail.status_code == 200
        assert detail.json()['can_write'] is False
        write_resp = ro.post(
            '/cx/desk/tickets/101/messages',
            json={'request_id': str(uuid.uuid4()), 'mode': 'note', 'body': 'Should fail'},
        )
        assert write_resp.status_code == 403

    # Chat permission boundary
    assert env.as_agent('agent_a').get('/cx/desk/live-chat').status_code == 200
    assert env.as_agent('agent_no_chat').get('/cx/desk/live-chat').status_code == 403

    # Customer aliases (permission_ids resolved via /api/v1/signshow) + shared-org isolation
    for alias in ('customer_1', 'customer1'):
        cust = env.as_customer(alias)
        assert cust.get('/cx/portal/me').status_code == 200
        assert cust.get('/cx/desk/tickets').status_code == 403
        assert cust.get('/cx/portal/tickets/101').status_code == 200

    for alias in ('customer_2', 'customer2'):
        cust2 = env.as_customer(alias)
        assert cust2.get('/cx/portal/me').status_code == 200
        # customer_1 & customer_2 share organization_id=10, yet customer_2 MUST NOT see ticket 101
        assert cust2.get('/cx/portal/tickets/101').status_code == 404

    # Anonymous & operator gates
    assert env.as_anonymous().get('/cx/me').status_code == 401
    assert env.as_anonymous().get('/cx/portal/me').status_code == 401
    assert env.as_anonymous().get('/ops/queue').status_code == 401
    assert env.as_operator().get('/ops/queue').status_code == 200

    # CSRF & Origin & Content-Type checks
    agent = env.as_agent('agent_a')
    payload = {'request_id': str(uuid.uuid4()), 'mode': 'note', 'body': 'CSRF check'}
    assert agent.without_csrf().post('/cx/desk/tickets/101/messages', json=payload).status_code == 403
    assert agent.with_origin('https://attacker.example').post('/cx/desk/tickets/101/messages', json=payload).status_code == 403
    bad_ct = env.request_raw(
        'POST',
        '/cx/desk/tickets/101/messages',
        headers={
            'Cookie': env.zammad.cookie_header('agent_a'),
            'Origin': env.config.public_origin,
            'X-Priyo-Request': '1',
            'Content-Type': 'text/plain',
        },
        content='plain text',
    )
    assert bad_ct.status_code == 415


@pytest.mark.tier1
@pytest.mark.module('M17')
def test_webhook_hmac_signatures(e2e_env: E2EHarness) -> None:
    raw = e2e_env.raw_client()
    body = b'{"ticket":{"id":101,"updated_at":"2026-11-30T10:00:00Z","state_id":2,"group_id":1,"owner_id":7}}'

    assert raw.post('/webhooks/zammad', content=body, headers={'Content-Type': 'application/json'}).status_code == 401
    ok = raw.post(
        '/webhooks/zammad',
        content=body,
        headers={'Content-Type': 'application/json', **e2e_env.sign_zammad_webhook(body)},
    )
    assert ok.status_code == 202
    assert ok.json()['duplicate'] is False

    dup = raw.post(
        '/webhooks/zammad',
        content=body,
        headers={'Content-Type': 'application/json', **e2e_env.sign_zammad_webhook(body)},
    )
    assert dup.status_code == 202
    assert dup.json()['duplicate'] is True

    # Channel adapter registration & HMAC signature helper check
    mgr = e2e_env.as_manager()
    adapter_resp = mgr.post(
        '/cx/desk/channels/adapters',
        json={
            'group_id': 1,
            'provider': 'whatsapp',
            'account_label': 'WhatsApp Test',
            'webhook_secret_configured': True,
            'enabled': False,
        },
    )
    assert adapter_resp.status_code == 201
    adapter_id = adapter_resp.json()['id']

    ch_body = b'{"external_id":"msg-1","text":"hello"}'
    ch_sig_headers = e2e_env.sign_channel_webhook(ch_body)
    assert ch_sig_headers['X-Priyo-Channel-Signature'].startswith('sha256=')
    # Adapter is disabled until live provider credentials are enabled (409 in M1)
    ch_disabled = raw.post(
        f'/cx/webhooks/channel/{adapter_id}',
        content=ch_body,
        headers=ch_sig_headers,
    )
    assert ch_disabled.status_code == 409


@pytest.mark.tier1
@pytest.mark.module('M02')
def test_stateful_zammad_ticket_note_portal_reply_and_customer_roundtrip(e2e_env: E2EHarness) -> None:
    agent = e2e_env.as_agent('agent_a')
    cust = e2e_env.as_customer('customer_1')

    # Create ticket via Bridge -> persisted in FakeZammad
    create_resp = agent.post(
        '/cx/desk/tickets',
        json={
            'request_id': str(uuid.uuid4()),
            'title': 'Smoke lifecycle ticket',
            'body': 'Initial internal intake note',
            'group_id': 1,
            'customer_id': 30,
            'priority_id': 2,
            'kind': 'note',
        },
    )
    assert create_resp.status_code == 200
    ticket = create_resp.json()['ticket']
    tid = ticket['id']
    assert e2e_env.zammad.get_ticket(tid) is not None

    # List in desk queue
    listed = agent.get('/cx/desk/tickets', params={'view': 'all'})
    assert listed.status_code == 200
    assert any(item['id'] == tid for item in listed.json()['items'])

    # Post private note and ensure customer portal hides it
    note_resp = agent.post(
        f'/cx/desk/tickets/{tid}/messages',
        json={'request_id': str(uuid.uuid4()), 'mode': 'note', 'body': 'Secret internal triage note'},
    )
    assert note_resp.status_code == 200
    assert note_resp.json()['delivery'] == 'internal'

    portal_view = cust.get(f'/cx/portal/tickets/{tid}')
    assert portal_view.status_code == 200
    assert all('Secret internal triage note' not in m['body'] for m in portal_view.json()['messages'])

    # Post customer portal reply with clean attachment and download exact bytes
    sample_bytes = b'Invoice check line 1\n'
    reply_resp = cust.post(
        f'/cx/portal/tickets/{tid}/messages',
        json={
            'request_id': str(uuid.uuid4()),
            'body': 'Customer follow-up with attachment',
            'attachments': [{'filename': 'note.txt', 'data': base64.b64encode(sample_bytes).decode('ascii')}],
        },
    )
    assert reply_resp.status_code == 200
    art_id = reply_resp.json()['article_id']

    desk_detail = agent.get(f'/cx/desk/tickets/{tid}')
    assert desk_detail.status_code == 200
    msg = next(m for m in desk_detail.json()['messages'] if m['id'] == art_id)
    att_id = msg['attachments'][0]['id']

    dl = agent.get(f'/cx/desk/tickets/{tid}/articles/{art_id}/attachments/{att_id}')
    assert dl.status_code == 200
    assert dl.content == sample_bytes

    # Update ticket priority via PUT
    upd = agent.put(
        f'/cx/desk/tickets/{tid}',
        json={'updated_at': desk_detail.json()['ticket']['updated_at'], 'priority_id': 3},
    )
    assert upd.status_code == 200
    assert upd.json()['priority_id'] == 3

    # Create customer via POST /cx/desk/customers
    cust_resp = agent.post(
        '/cx/desk/customers',
        json={
            'request_id': str(uuid.uuid4()),
            'firstname': 'Zara',
            'lastname': 'Khan',
            'email': 'zara.khan@example.invalid',
            'phone': '+8801700000099',
        },
    )
    assert cust_resp.status_code == 200
    new_cid = cust_resp.json()['customer']['id']
    assert e2e_env.zammad.get_user(new_cid)['email'] == 'zara.khan@example.invalid'


@pytest.mark.tier1
@pytest.mark.module('M01')
def test_fault_injection_and_non_retrying_receipt_recovery(e2e_env: E2EHarness) -> None:
    agent = e2e_env.as_agent('agent_a')

    # 1. Timeout on ticket_articles POST -> 409 + receipt unknown + no duplicate retry
    req_id = str(uuid.uuid4())
    e2e_env.zammad.inject_next_fault(
        'POST',
        r'^/api/v1/ticket_articles$',
        exc=httpx.ReadTimeout('Simulated timeout'),
    )
    res = agent.post(
        '/cx/desk/tickets/101/messages',
        json={'request_id': req_id, 'mode': 'note', 'body': 'Timeout safety check'},
    )
    assert res.status_code == 409

    receipt = agent.get(f'/cx/desk/tickets/101/messages/{req_id}')
    assert receipt.status_code == 200
    assert receipt.json()['status'] == 'unknown'

    # Repeating same request_id must NOT re-send to Zammad
    retry_res = agent.post(
        '/cx/desk/tickets/101/messages',
        json={'request_id': req_id, 'mode': 'note', 'body': 'Timeout safety check'},
    )
    assert retry_res.status_code == 409
    article_writes = [w for w in e2e_env.zammad.writes() if w['path'] == '/api/v1/ticket_articles']
    assert len(article_writes) == 1

    # 2. simulate_next_write_failure on ticket creation
    t_req_id = str(uuid.uuid4())
    e2e_env.zammad.simulate_next_write_failure(502, path_pattern=r'^/api/v1/tickets$')
    fail_create = agent.post(
        '/cx/desk/tickets',
        json={
            'request_id': t_req_id,
            'title': 'Failed create receipt test',
            'body': 'Body text',
            'group_id': 1,
            'customer_id': 30,
            'kind': 'note',
        },
    )
    assert fail_create.status_code == 409
    t_receipt = agent.get(f'/cx/desk/ticket-requests/{t_req_id}')
    assert t_receipt.status_code == 200
    assert t_receipt.json()['status'] == 'unknown'


@pytest.mark.tier1
@pytest.mark.module('M12')
def test_clamav_scanner_modes_and_socket_server(e2e_env: E2EHarness) -> None:
    agent = e2e_env.as_agent('agent_a')

    # Clean file passes
    clean_b64 = base64.b64encode(b'Clean plain text content\n').decode('ascii')
    ok = agent.post(
        '/cx/desk/tickets/101/messages',
        json={
            'request_id': str(uuid.uuid4()),
            'mode': 'note',
            'body': 'Clean upload',
            'attachments': [{'filename': 'clean.txt', 'data': clean_b64}],
        },
    )
    assert ok.status_code == 200

    # EICAR signature blocked (422)
    eicar_b64 = base64.b64encode(EICAR_TEST_SIGNATURE).decode('ascii')
    eicar_res = agent.post(
        '/cx/desk/tickets/101/messages',
        json={
            'request_id': str(uuid.uuid4()),
            'mode': 'note',
            'body': 'EICAR upload',
            'attachments': [{'filename': 'eicar.txt', 'data': eicar_b64}],
        },
    )
    assert eicar_res.status_code == 422

    # Unavailable scanner fails closed (424)
    e2e_env.scanner.set_unavailable()
    unavail = agent.post(
        '/cx/desk/tickets/101/messages',
        json={
            'request_id': str(uuid.uuid4()),
            'mode': 'note',
            'body': 'Unavailable scan',
            'attachments': [{'filename': 'clean.txt', 'data': clean_b64}],
        },
    )
    assert unavail.status_code == 424

    # Disabled scanner reports attachment_uploads=False and fails closed (424)
    e2e_env.scanner.set_disabled()
    opts = agent.get('/cx/desk/options')
    assert opts.status_code == 200
    assert opts.json()['attachment_uploads'] is False
    disabled_res = agent.post(
        '/cx/desk/tickets/101/messages',
        json={
            'request_id': str(uuid.uuid4()),
            'mode': 'note',
            'body': 'Disabled scan',
            'attachments': [{'filename': 'clean.txt', 'data': clean_b64}],
        },
    )
    assert disabled_res.status_code == 424
    e2e_env.scanner.reset()

    # Real TCP clamd socket protocol via FakeClamdSocketServer
    with e2e_env.clamd_socket_server(mode='clean'):
        assert agent.get('/cx/desk/options').json()['attachment_uploads'] is True
        sock_ok = agent.post(
            '/cx/desk/tickets/101/messages',
            json={
                'request_id': str(uuid.uuid4()),
                'mode': 'note',
                'body': 'Socket clean scan',
                'attachments': [{'filename': 'sock.txt', 'data': clean_b64}],
            },
        )
        assert sock_ok.status_code == 200

    with e2e_env.clamd_socket_server(mode='infected'):
        sock_inf = agent.post(
            '/cx/desk/tickets/101/messages',
            json={
                'request_id': str(uuid.uuid4()),
                'mode': 'note',
                'body': 'Socket infected scan',
                'attachments': [{'filename': 'sock.txt', 'data': clean_b64}],
            },
        )
        assert sock_inf.status_code == 422

    with e2e_env.clamd_socket_server(mode='stale'):
        sock_stale = agent.post(
            '/cx/desk/tickets/101/messages',
            json={
                'request_id': str(uuid.uuid4()),
                'mode': 'note',
                'body': 'Socket stale DB',
                'attachments': [{'filename': 'sock.txt', 'data': clean_b64}],
            },
        )
        assert sock_stale.status_code == 424


@pytest.mark.tier1
@pytest.mark.module('M01')
def test_workspace_ui_and_design_contracts(e2e_env: E2EHarness) -> None:
    e2e_env.ui_contracts.assert_all(run_node_checks=True)
