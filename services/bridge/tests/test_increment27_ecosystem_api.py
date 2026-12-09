"""Increment 27: ecosystem — endpoint tests.

Runs against the test app (``desk`` fixture from ``test_inbox``),
on the test transport only. No test contacts a provider, holds a
credential, or claims a live connection.

These tests need the ``ecosystem`` router registered in ``api.py``
(push-time wiring in increment-27/README.md). They were written and
run with that wiring applied in the scratch tree; in the delta the
wiring is still a push-time step, so CI runs them after the wiring
lands.

RUN — see increment-27/TESTS-TO-RUN.md for the recorded results.
"""
from test_inbox import desk  # noqa: F401


SOURCES = [{'id': '1', 'title': 'Refunds', 'excerpt': 'Refunds take 3-5 working days.'}]


# --- Marketplace ------------------------------------------------------------

def test_extensions_list_categories_and_search(desk):
    c, h, *_ = desk
    categories = c.get('/cx/ecosystem/extensions/categories', headers=h).json()
    assert len(categories['items']) == 26
    by_name = {item['name']: item for item in categories['items']}
    assert by_name['Agent Productivity']['audit_count'] == 42
    assert by_name['Agent Productivity']['registry_count'] == 8
    all_items = c.get('/cx/ecosystem/extensions', headers=h).json()
    assert all_items['total'] == 90
    assert all(e['install_status'] == 'not_installed' for e in all_items['items'])
    finance = c.get('/cx/ecosystem/extensions?category=Finance', headers=h).json()
    assert finance['total'] == 6
    shopify = c.get('/cx/ecosystem/extensions?q=shopify', headers=h).json()
    assert {e['id'] for e in shopify['items']} == {'shopify-orders', 'shopify-ext'}
    assert c.get('/cx/ecosystem/extensions?category=Nope', headers=h).status_code == 404
    assert c.get('/cx/ecosystem/extensions/nope', headers=h).status_code == 404


def test_extension_detail_links_its_integration(desk):
    c, h, *_ = desk
    detail = c.get('/cx/ecosystem/extensions/slack-ext', headers=h).json()
    assert detail['integration']['integration'] == 'slack'
    assert detail['integration']['status'] == 'not_connected'
    assert detail['integration']['user_supply']
    plain = c.get('/cx/ecosystem/extensions/checklist-ext', headers=h).json()
    assert 'integration' not in plain


def test_extension_install_enable_disable_uninstall(desk):
    c, h, *_ = desk
    installed = c.post('/cx/ecosystem/extensions/calendly/install', headers=h, json={})
    assert installed.status_code == 200, installed.text
    assert installed.json()['install_status'] == 'installed'
    again = c.post('/cx/ecosystem/extensions/calendly/install', headers=h, json={}).json()
    assert again['id'] == installed.json()['id']
    assert c.post('/cx/ecosystem/extensions/calendly/disable', headers=h, json={}).json()['install_status'] == 'disabled'
    assert c.post('/cx/ecosystem/extensions/calendly/enable', headers=h, json={}).json()['install_status'] == 'installed'
    assert c.post('/cx/ecosystem/extensions/calendly/uninstall', headers=h, json={}).json()['install_status'] == 'not_installed'
    assert c.post('/cx/ecosystem/extensions/calendly/disable', headers=h, json={}).status_code == 409
    assert c.post('/cx/ecosystem/extensions/nope/install', headers=h, json={}).status_code == 404


def test_paid_and_external_extensions_are_never_installed_here(desk):
    c, h, *_ = desk
    assert c.post('/cx/ecosystem/extensions/chatgpt-helper/install', headers=h, json={}).status_code == 409
    assert c.post('/cx/ecosystem/extensions/cloudtalk-ext/install', headers=h, json={}).status_code == 409
    assert c.get('/cx/ecosystem/extensions', headers=h).json()['total'] == 90


# --- Integrations -----------------------------------------------------------

def test_integrations_list_and_detail(desk):
    c, h, *_ = desk
    listed = c.get('/cx/ecosystem/integrations', headers=h).json()
    assert listed['total'] == 88
    assert listed['summary']['integrations_missing'] == 0
    assert listed['summary']['live_connected'] == []
    assert all(item['live_qualified'] is False for item in listed['items'])
    products = c.get('/cx/ecosystem/integrations?family=priyo_product', headers=h).json()
    assert products['total'] == 28
    assert all(item['family'] == 'priyo_product' for item in products['items'])
    detail = c.get('/cx/ecosystem/integrations/slack', headers=h).json()
    assert detail['label'] == 'Slack'
    assert detail['test_actions'][0]['id'] == 'post_message_preview'
    assert c.get('/cx/ecosystem/integrations/nope', headers=h).status_code == 404


def test_integration_connect_test_fake_then_check_then_test_action(desk):
    c, h, *_ = desk
    assert c.post('/cx/ecosystem/integrations/slack/test-action', headers=h,
                  json={'action_id': 'post_message_preview'}).status_code == 409
    connected = c.post('/cx/ecosystem/integrations/slack/connect', headers=h,
                       json={'transport': 'test-fake', 'account_label': 'Test Slack',
                             'secret_ref': 'SLACK_BOT_TOKEN'})
    assert connected.status_code == 200, connected.text
    assert connected.json()['status'] == 'connected_test'
    assert connected.json()['live_qualified'] is False
    assert connected.json()['secret_ref'] == 'SLACK_BOT_TOKEN'
    check = c.post('/cx/ecosystem/integrations/slack/check', headers=h, json={}).json()
    assert check['ok'] is True and check['transport'] == 'test-fake'
    ran = c.post('/cx/ecosystem/integrations/slack/test-action', headers=h,
                 json={'action_id': 'post_message_preview',
                       'payload': {'channel': '#support', 'text': 'hello'}})
    assert ran.status_code == 200, ran.text
    assert ran.json()['result']['sample'] is True
    assert ran.json()['live'] is False
    assert c.post('/cx/ecosystem/integrations/slack/test-action', headers=h,
                  json={'action_id': 'nope'}).status_code == 404
    assert c.post('/cx/ecosystem/integrations/slack/disconnect', headers=h, json={}).json()['status'] == 'disabled'
    assert c.post('/cx/ecosystem/integrations/slack/check', headers=h, json={}).json()['ok'] is False


def test_integration_live_connect_is_stored_pending_and_refused(desk):
    c, h, *_ = desk
    live = c.post('/cx/ecosystem/integrations/stripe/connect', headers=h,
                  json={'transport': 'live', 'account_label': 'Live Stripe'})
    assert live.status_code == 501, live.text
    stored = c.get('/cx/ecosystem/integrations/stripe', headers=h).json()
    assert stored['status'] == 'pending_live'
    assert stored['enabled'] is False
    assert stored['live_qualified'] is False


def test_integration_secret_ref_must_be_a_name_never_a_value(desk):
    c, h, *_ = desk
    bad = c.post('/cx/ecosystem/integrations/slack/connect', headers=h,
                 json={'transport': 'test-fake', 'secret_ref': 'xoxb-1234-secret'})
    assert bad.status_code == 422
    assert c.post('/cx/ecosystem/integrations/nope/connect', headers=h,
                  json={'transport': 'test-fake'}).status_code == 404


# --- Telephony --------------------------------------------------------------

def test_telephony_registry_lists_180_providers(desk):
    c, h, *_ = desk
    first = c.get('/cx/ecosystem/telephony', headers=h).json()
    assert first['total'] == 180
    assert first['audit_named'] == 26
    assert len(first['items']) == 50
    assert all(item['install_status'] == 'not_installed' for item in first['items'])
    page2 = c.get('/cx/ecosystem/telephony?limit=50&offset=50', headers=h).json()
    assert len(page2['items']) == 50
    assert {e['id'] for e in first['items']} .isdisjoint({e['id'] for e in page2['items']})
    last = c.get('/cx/ecosystem/telephony?limit=50&offset=150', headers=h).json()
    assert len(last['items']) == 30
    audit_only = c.get('/cx/ecosystem/telephony?source=audit', headers=h).json()
    assert audit_only['total'] == 26
    assert c.get('/cx/ecosystem/telephony?source=nope', headers=h).status_code == 404
    twilio = c.get('/cx/ecosystem/telephony?q=twilio', headers=h).json()
    # 'Twilio Flex' is a distinct marketplace provider, not Twilio itself.
    assert [e['name'] for e in twilio['items']] == ['Twilio', 'Twilio Flex']
    one = c.get('/cx/ecosystem/telephony/tel-twilio', headers=h).json()
    assert one['live_qualified'] is False
    assert one['install_status'] == 'not_installed'
    voice = c.get('/cx/ecosystem/telephony/tel-zoho-voice', headers=h).json()
    assert voice['features'] == ['cloud PBX', 'call recording', 'IVR', 'voicemail']
    assert c.get('/cx/ecosystem/telephony/tel-nope', headers=h).status_code == 404
    assert c.get('/cx/ecosystem/telephony?limit=0', headers=h).status_code == 422


def test_telephony_install_records_the_choice_without_a_live_account(desk):
    c, h, *_ = desk
    installed = c.post('/cx/ecosystem/telephony/tel-twilio/install', headers=h, json={})
    assert installed.status_code == 200, installed.text
    assert installed.json()['install_status'] == 'installed'
    assert 'no account is created here' in installed.json()['note']
    again = c.post('/cx/ecosystem/telephony/tel-twilio/install', headers=h, json={}).json()
    assert again['id'] == installed.json()['id']
    listed = c.get('/cx/ecosystem/telephony?q=twilio', headers=h).json()
    assert listed['items'][0]['install_status'] == 'installed'
    assert c.post('/cx/ecosystem/telephony/tel-twilio/disable', headers=h, json={}).json()['install_status'] == 'disabled'
    assert c.post('/cx/ecosystem/telephony/tel-twilio/enable', headers=h, json={}).json()['install_status'] == 'installed'
    assert c.post('/cx/ecosystem/telephony/tel-twilio/uninstall', headers=h, json={}).json()['install_status'] == 'not_installed'
    assert c.post('/cx/ecosystem/telephony/tel-twilio/disable', headers=h, json={}).status_code == 409
    assert c.post('/cx/ecosystem/telephony/tel-nope/install', headers=h, json={}).status_code == 404
    # Installing records a choice only: the provider is still not live.
    assert c.get('/cx/ecosystem/telephony/tel-twilio', headers=h).json()['live_qualified'] is False


# --- Automation -------------------------------------------------------------

def test_automation_catalogue_lists_triggers_and_actions(desk):
    c, h, *_ = desk
    triggers = c.get('/cx/ecosystem/automation/triggers', headers=h).json()
    assert 'ticket.created' in {t['id'] for t in triggers['items']}
    assert 'zia.anomaly_found' in {t['id'] for t in triggers['items']}
    actions = c.get('/cx/ecosystem/automation/actions', headers=h).json()
    assert 'notify.slack' in {a['id'] for a in actions['items']}
    assert 'ticket.add_tag' in {a['id'] for a in actions['items']}


def test_recipe_validate_create_toggle_and_dry_run(desk):
    c, h, *_ = desk
    good = {'trigger_id': 'ticket.created',
            'actions': [{'action_id': 'ticket.set_priority', 'params': {'priority': 'High'}}]}
    valid = c.post('/cx/ecosystem/automation/recipes/validate', headers=h, json=good).json()
    assert valid['valid'] and not valid['errors']
    bad = c.post('/cx/ecosystem/automation/recipes/validate', headers=h, json={
        'trigger_id': 'ticket.created',
        'actions': [{'action_id': 'ticket.set_priority', 'params': {}}]}).json()
    assert bad['valid'] is False
    created = c.post('/cx/ecosystem/automation/recipes', headers=h, json={
        'name': 'Escalate new high-priority', **good})
    assert created.status_code == 201, created.text
    recipe = created.json()
    assert recipe['status'] == 'draft'
    assert recipe['enabled'] is False
    assert recipe['execution'] == 'not_implemented'
    rejected = c.post('/cx/ecosystem/automation/recipes', headers=h, json={
        'name': 'Bad recipe', 'trigger_id': 'ticket.created',
        'actions': [{'action_id': 'ticket.set_priority', 'params': {}}]})
    assert rejected.status_code == 422
    toggled = c.post('/cx/ecosystem/automation/recipes/%s/toggle' % recipe['id'], headers=h, json={}).json()
    assert toggled['enabled'] is True and toggled['status'] == 'active'
    assert toggled['execution'] == 'not_implemented'
    dry = c.post('/cx/ecosystem/automation/recipes/%s/test' % recipe['id'], headers=h).json()
    assert dry['executed'] is False and dry['valid'] is True
    listed = c.get('/cx/ecosystem/automation/recipes', headers=h).json()
    assert [r['id'] for r in listed['items']] == [recipe['id']]
    assert c.get('/cx/ecosystem/automation/recipes/nope', headers=h).status_code == 404


# --- Zia --------------------------------------------------------------------

def test_zia_is_off_until_enabled_and_gates_every_capability(desk):
    c, h, *_ = desk
    status = c.get('/cx/ecosystem/zia/status', headers=h).json()
    assert status['enabled'] is False
    assert status['live_provider'] is None
    assert status['live_qualification_needs']
    assert any(cap['id'] == 'zia_agents' and cap['status'] == 'deferred'
               for cap in status['capabilities'])
    for path, body in (
        ('/cx/ecosystem/zia/intelligence/tags', {'title': 'x', 'body': 'refund'}),
        ('/cx/ecosystem/zia/intelligence/sentiment', {'text': 'thank you'}),
        ('/cx/ecosystem/zia/anomaly/scan', {'series': [{'label': 'a', 'count': 1}]}),
        ('/cx/ecosystem/zia/field-predictions', {'title': 'x', 'body': 'urgent'}),
        ('/cx/ecosystem/zia/answer-bot/ask', {'question': 'q?', 'sources': SOURCES}),
        ('/cx/ecosystem/zia/generative/draft', {'question': 'q?', 'sources': SOURCES}),
    ):
        assert c.post(path, headers=h, json=body).status_code == 409, path
    enabled = c.post('/cx/ecosystem/zia/enable', headers=h, json={}).json()
    assert enabled['enabled'] is True and enabled['provider'] == 'deterministic'
    assert c.post('/cx/ecosystem/zia/enable', headers=h, json={'provider': 'openai'}).status_code == 409
    tags = c.post('/cx/ecosystem/zia/intelligence/tags', headers=h,
                  json={'title': 'Refund not received', 'body': 'I want my money back'}).json()
    assert 'refund' in {t['tag'] for t in tags['tags']}
    assert tags['label'] == 'model_output'
    sentiment = c.post('/cx/ecosystem/zia/intelligence/sentiment', headers=h,
                       json={'text': 'Thank you, great help!'}).json()
    assert sentiment['sentiment'] == 'positive'
    anomaly = c.post('/cx/ecosystem/zia/anomaly/scan', headers=h, json={
        'series': [{'label': 'd%d' % d, 'count': 10} for d in range(1, 10)]
                  + [{'label': 'd10', 'count': 90}]}).json()
    assert [a['label'] for a in anomaly['anomalies']] == ['d10']
    predicted = c.post('/cx/ecosystem/zia/field-predictions', headers=h,
                       json={'title': 'Urgent outage', 'body': 'Everything is down'}).json()
    assert predicted['priority'] == 'high'
    answer = c.post('/cx/ecosystem/zia/answer-bot/ask', headers=h,
                    json={'question': 'How long is a refund?', 'sources': SOURCES}).json()
    assert answer['grounded'] is True and '[source:1]' in answer['draft']
    assert answer['requires_human_review'] is True
    draft = c.post('/cx/ecosystem/zia/generative/draft', headers=h,
                   json={'question': 'How long is a refund?', 'sources': SOURCES,
                         'provider': 'fake'}).json()
    assert draft['provider'] == 'fake'
    assert c.post('/cx/ecosystem/zia/generative/draft', headers=h,
                  json={'question': 'q?', 'sources': SOURCES, 'provider': 'openai'}).status_code == 409
    assert c.post('/cx/ecosystem/zia/disable', headers=h, json={}).json()['enabled'] is False
    assert c.post('/cx/ecosystem/zia/intelligence/tags', headers=h,
                  json={'title': 'x', 'body': 'y'}).status_code == 409
