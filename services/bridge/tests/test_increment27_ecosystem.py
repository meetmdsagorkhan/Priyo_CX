"""Increment 27: ecosystem — pure-function tests.

Registry data, integration adapters, automation catalogue and Zia
rules. No server, no database, no provider is contacted. Sample
results are asserted to be labelled sample data.
"""
import pytest

from priyo_bridge.automation_catalogue import (
    ACTIONS,
    TRIGGERS,
    action_view,
    trigger_view,
    validate_recipe,
)
from priyo_bridge.channel_registry import (
    INTEGRATIONS,
    integration_supply_list,
    inventory_summary,
)
from priyo_bridge.extension_registry import (
    CATEGORIES,
    EXTENSIONS,
    EXTENSION_ACTIONS,
    PRICING_MODELS,
    TELEPHONY_PROVIDERS,
    category_counts,
    extension_search,
    telephony_search,
)
from priyo_bridge.integration_adapters import (
    IntegrationActionUnknown,
    IntegrationAdapter,
    IntegrationNotFound,
    LiveNotQualifiedError,
    check_secret_ref,
    integration_action,
    integration_test_actions,
    make_integration_adapter,
)
from priyo_bridge import zia


# --- Extension registry -----------------------------------------------------

def test_marketplace_lists_only_real_connectors():
    # A2-B-5: no competitor catalogue entries and no invented products.
    # Every entry maps to a third-party integration with a test adapter.
    names = {e['name'] for e in EXTENSIONS.values()}
    for expected in ('Slack', 'Jira', 'Calendly', 'Stripe', 'Shopify',
                     'WooCommerce', 'Zapier', 'Make', 'n8n', 'SimPRO',
                     'Google Sheets', 'Notion', 'Microsoft Teams'):
        assert expected in names, expected
    blob = repr(list(EXTENSIONS.values())).lower()
    for banned in ('zoho', 'bigin', 'cliq', 'qntrl', 'salesiq',
                   'servicedesk plus', 'checklist', 'cloudtalk', 'aircall'):
        assert banned not in blob, banned
    assert all(e['integration'] in INTEGRATIONS for e in EXTENSIONS.values())
    assert {e['integration'] for e in EXTENSIONS.values()} == set(INTEGRATIONS)

def test_extension_entries_are_well_formed():
    assert len(EXTENSIONS) == 58
    for entry in EXTENSIONS.values():
        assert entry['category'] in CATEGORIES
        assert entry['action'] in EXTENSION_ACTIONS
        assert entry['pricing_model'] in PRICING_MODELS
        assert entry['summary']
        # Linked integrations must exist in the registry.
        assert entry['integration'] in INTEGRATIONS


def test_no_extension_carries_a_price():
    # Audit §19.10: prices were not opened per extension — never hard-code one.
    blob = repr(list(EXTENSIONS.values()))
    for token in ('$', '€', '£', '৳'):
        assert token not in blob
    assert 'price' not in blob.lower().replace('pricing_model', '')


def test_category_counts_are_the_registry_only():
    counts = category_counts()
    # No competitor category sizes are published as Priyo's own.
    assert all(v['audit_count'] is None for v in counts.values())
    assert 'Zoho Desk' not in counts and 'Telephony' not in counts
    assert counts['Finance']['registry_count'] == 3
    assert sum(v['registry_count'] for v in counts.values()) == len(EXTENSIONS)

def test_extension_search_filters_by_text_and_category():
    assert {e['id'] for e in extension_search('shopify')} == {'shopify-ext'}
    assert extension_search('', 'Finance') and all(
        e['category'] == 'Finance' for e in extension_search('', 'Finance'))
    assert extension_search('stripe', 'Finance')[0]['id'] == 'stripe-360'
    assert extension_search('no-such-extension') == []


def test_telephony_registry_is_honestly_empty():
    # A2-B-5: no voice provider is connected, so none is listed —
    # phone support is call logging only.
    assert TELEPHONY_PROVIDERS == {}
    assert telephony_search('') == []
    assert telephony_search('twilio') == []

def test_no_telephony_features_are_claimed():
    from priyo_bridge.extension_registry import TELEPHONY_FEATURES
    assert TELEPHONY_FEATURES == []

def test_every_integration_has_a_test_fake_adapter():
    summary = inventory_summary()
    assert summary['integrations_total'] == len(INTEGRATIONS) == 58
    assert summary['integrations_missing'] == 0
    assert summary['integrations_test_transport'] == 58
    for entry in INTEGRATIONS.values():
        assert entry['implementation'] == 'test_transport'
        assert entry['family'] == 'third_party'
        assert entry['user_supply']
        assert entry['test_actions']


def test_only_real_third_party_integrations_are_registered():
    for expected in (
        'google_calendar', 'google_translator', 'microsoft_teams',
        'microsoft_powerbi', 'microsoft_office365', 'slack', 'jira',
        'asana', 'trello', 'azure_devops', 'shopify', 'woocommerce',
        'bigcommerce', 'stripe', 'freshbooks', 'xero', 'docusign',
        'adobe_sign', 'chatgpt', 'typeform', 'surveygizmo', 'dhl',
        'zapier', 'make', 'n8n',
    ):
        assert expected in INTEGRATIONS, expected
    # A2-B-5: invented Priyo-branded products are gone.
    for invented in ('crm', 'bigin', 'projects', 'analytics', 'assist',
                     'lens', 'invoice', 'books', 'inventory', 'billing',
                     'flow', 'cliq', 'survey', 'workdrive', 'bookings',
                     'campaigns', 'sign', 'vault', 'expenses', 'translator',
                     'fsm', 'calendar', 'qntrl', 'sprints', 'meeting',
                     'salesiq', 'voice', 'social'):
        assert invented not in INTEGRATIONS, invented
    assert not any(v['label'].startswith('Priyo ') for v in INTEGRATIONS.values())

def test_integration_supply_lists_are_itemised():
    supplies = integration_supply_list()
    assert len(supplies) == 58
    assert 'Slack' in INTEGRATIONS['slack']['label']
    assert any('Slack' in item for item in supplies['slack'])
    assert any('Secure Vault' in item or 'secret store' in item
               for item in supplies['chatgpt'])


# --- Integration adapters ---------------------------------------------------

def test_adapter_ping_is_test_transport_only():
    adapter = make_integration_adapter('slack')
    assert adapter.label == 'Slack'
    result = adapter.ping()
    assert result['ok'] is True
    assert result['transport'] == 'test-fake'
    assert result['live_qualified'] is False


def test_adapter_runs_declared_canned_actions_and_labels_samples():
    adapter = IntegrationAdapter('slack')
    result = adapter.test_action('post_message_preview')
    assert result['live'] is False
    assert result['transport'] == 'test-fake'
    assert result['result']['sample'] is True
    assert adapter.outbox and adapter.outbox[0]['action'] == 'post_message_preview'
    assert [a['id'] for a in integration_test_actions('zapier')] == ['list_triggers', 'test_trigger']
    assert integration_action('stripe', 'lookup_invoice_preview')['label'].startswith('Preview')


def test_adapter_refuses_unknown_integration_action_and_live():
    with pytest.raises(IntegrationNotFound):
        IntegrationAdapter('no-such-integration')
    with pytest.raises(IntegrationActionUnknown):
        IntegrationAdapter('slack').test_action('no-such-action')
    with pytest.raises(LiveNotQualifiedError):
        IntegrationAdapter('slack').live_action('post_message_preview')


def test_secret_ref_names_are_validated_never_values():
    assert check_secret_ref('SLACK_BOT_TOKEN')
    assert check_secret_ref(None)
    assert not check_secret_ref('xoxb-1234-secret-value')
    assert not check_secret_ref('ab')


# --- Automation catalogue ---------------------------------------------------

def test_catalogue_covers_ticket_customer_kb_chat_community_and_webhook():
    assert 'ticket.created' in TRIGGERS and 'webhook.received' in TRIGGERS
    assert 'ticket.sla_breached' in TRIGGERS
    # Wave 3 G1: the SLA breach trigger fires from the sweep now.
    assert TRIGGERS['ticket.sla_breached']['status'] == 'available'
    assert 'ticket.send_reply' in ACTIONS and 'notify.slack' in ACTIONS
    assert ACTIONS['notify.slack']['status'] == 'test_only'
    assert trigger_view('nope') is None and action_view('nope') is None
    assert trigger_view('ticket.created')['label'] == 'Ticket created'


def test_validate_recipe_accepts_a_good_recipe():
    report = validate_recipe('ticket.created', [
        {'action_id': 'ticket.set_priority', 'params': {'priority': 'High'}},
        {'action_id': 'schedule.reminder', 'params': {'remind_at': '2026-12-06T09:00:00Z'}},
    ])
    assert report['valid'] and not report['errors'] and not report['warnings']


def test_validate_recipe_rejects_unknown_ids_and_missing_params():
    report = validate_recipe('no-such-trigger', [{'action_id': 'ticket.set_priority', 'params': {}}])
    assert not report['valid']
    assert any('Unknown trigger' in e for e in report['errors'])
    assert any("needs param 'priority'" in e for e in report['errors'])
    assert validate_recipe('ticket.created', [])['errors']


def test_validate_recipe_warns_on_pending_and_test_only_steps():
    report = validate_recipe('ticket.sla_breached', [
        {'action_id': 'ticket.add_tag', 'params': {'tag': 'callback'}},
        {'action_id': 'notify.slack', 'params': {'channel': '#support', 'text': 'hi'}},
    ])
    assert report['valid']  # warnings, not errors — the recipe may be saved
    # 2, not 3: ticket.sla_breached is available since Wave 3 G1, so only
    # the pending add_tag and test-only slack steps warn.
    assert len(report['warnings']) == 2


# --- Zia --------------------------------------------------------------------

def test_zia_suggests_tags_from_ticket_text():
    result = zia.suggest_tags('Refund not received', 'I paid twice and want my money back please')
    tags = {t['tag'] for t in result['tags']}
    assert {'billing', 'refund', 'payout'} <= tags
    assert result['label'] == 'model_output'
    assert result['requires_human_review'] is True
    assert zia.suggest_tags('Hello', 'Just saying hi')['tags'] == []


def test_zia_sentiment_is_a_lexicon_not_a_model():
    assert zia.sentiment('Thank you, great help, very happy!')['sentiment'] == 'positive'
    assert zia.sentiment('This is terrible, I am furious and still waiting')['sentiment'] == 'negative'
    assert zia.sentiment('What time do you open?')['sentiment'] == 'neutral'
    assert zia.sentiment('Thank you')['method'].startswith('word-list')


def test_zia_anomaly_finds_a_spike_and_needs_enough_points():
    series = [{'label': '2026-12-%02d' % d, 'count': 10} for d in range(1, 10)]
    series.append({'label': '2026-12-10', 'count': 90})
    result = zia.detect_anomalies(series)
    assert result['status'] == 'ok'
    assert [a['label'] for a in result['anomalies']] == ['2026-12-10']
    assert result['anomalies'][0]['direction'] == 'spike'
    short = zia.detect_anomalies([{'label': 'a', 'count': 1}, {'label': 'b', 'count': 2}])
    assert short['status'] == 'insufficient_data' and short['anomalies'] == []


def test_zia_predicts_priority_and_classification():
    result = zia.predict_fields('Urgent: payout not received', 'My money is missing, this is urgent')
    assert result['priority'] == 'high'
    assert result['classification'] in ('Problem', 'Others')
    assert result['requires_human_review'] is True
    question = zia.predict_fields('How do I reset my password?', 'How do I change it?')
    assert question['classification'] == 'Question'
    assert question['priority'] == 'low'


def test_zia_grounded_draft_uses_the_provider_interface():
    sources = [{'id': '1', 'title': 'Refunds', 'excerpt': 'Refunds take 3-5 working days.'}]
    draft = zia.grounded_draft('How long is a refund?', sources)
    assert draft['provider'] == 'deterministic'
    assert draft['grounded'] is True
    assert '[source:1]' in draft['draft']
    assert draft['requires_human_review'] is True and draft['auto_send'] is False
    fake = zia.grounded_draft('How long is a refund?', sources, provider='fake')
    assert fake['provider'] == 'fake' and 'FakeProvider' in fake['draft']


def test_zia_grounded_draft_refuses_an_unconfigured_provider():
    from priyo_bridge.ai_provider import UnconfiguredProviderError
    sources = [{'id': '1', 'title': 'Refunds', 'excerpt': 'Refunds take 3-5 working days.'}]
    with pytest.raises(UnconfiguredProviderError):
        zia.grounded_draft('How long is a refund?', sources, provider='openai')


def test_zia_grounded_draft_reports_ungrounded_citations():
    draft = zia.grounded_draft('Anything?', [])
    assert draft['grounded'] is False
    assert draft['problems']


def test_zia_capabilities_list_the_deferred_autonomous_agent():
    agents = [c for c in zia.ZIA_CAPABILITIES if c['id'] == 'zia_agents']
    assert agents and agents[0]['status'] == 'deferred'
    assert zia.LIVE_QUALIFICATION_NEEDS


def test_no_competitor_names_in_the_catalogue():
    # A2-B-5 supersedes the D14 attribution approach: competitor
    # entries are removed, not labelled.
    blob = repr(list(EXTENSIONS.values())).lower()
    assert 'zoho' not in blob
    assert all(e['provider'] is None for e in EXTENSIONS.values())
