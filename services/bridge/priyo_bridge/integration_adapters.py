"""Test-fake adapters for integrations (Increment 27).

One generic adapter — :class:`IntegrationAdapter` — covers every entry
in ``channel_registry.INTEGRATIONS``. It never contacts a provider:
each integration declares canned ``test_actions`` in the registry, and
the adapter executes them deterministically against an in-memory fake
transport, returning the declared sample result labelled as sample
data. There is no live call, no credential use, and no data sync —
a "sync preview" shows what WOULD be sent, it does not send it.

This is the integration half of the Increment-12 adapter policy:

* No live provider is contacted, ever, on this transport.
* Sample results are labelled ``sample: True`` and must never be
  presented as live data.
* ``secret_ref`` is a secret-store *name* only, never a value
  (``connections.SECRET_REF_PATTERN``).
* A live connection request is refused here and stored as
  ``pending_live`` (disabled) by the ecosystem module — the same rule
  as ``connections.connect_decision`` for channels.
* The adapter keeps no state between requests beyond its outbox of
  recorded test actions, so a test run is reproducible.
"""
from .channel_registry import INTEGRATIONS
from .connections import SECRET_REF_PATTERN


class IntegrationNotFound(ValueError):
    """No integration with this id exists in the registry."""


class IntegrationActionUnknown(ValueError):
    """The integration declares no test action with this id."""


class LiveNotQualifiedError(ValueError):
    """A live integration action was requested. No live call exists."""


class FakeIntegrationTransport:
    """In-memory transport: records test actions, returns canned results."""

    TRANSPORT = 'test-fake'

    def __init__(self):
        self.calls = []

    def run(self, integration, action, payload):
        record = {
            'integration': integration,
            'action': action['id'],
            'label': action['label'],
            'payload': dict(payload or {}),
            'transport': self.TRANSPORT,
        }
        self.calls.append(record)
        return {'sample': True, **dict(action['sample'])}


def integration_test_actions(integration_id):
    """Declared canned test actions for an integration (registry data)."""
    entry = INTEGRATIONS.get(integration_id)
    if entry is None:
        raise IntegrationNotFound('Unknown integration: %r.' % (integration_id,))
    return [dict(a) for a in entry.get('test_actions', [])]


def integration_action(integration_id, action_id):
    """One declared test action, or raise."""
    for action in integration_test_actions(integration_id):
        if action['id'] == action_id:
            return action
    raise IntegrationActionUnknown(
        'Integration %r declares no test action %r.' % (integration_id, action_id))


class IntegrationAdapter:
    """Test-fake adapter for one integration.

    ``ping`` answers without a provider. ``test_action`` runs a declared
    canned action and returns its sample result. ``live_action`` always
    refuses: there is no live provider call until the integration is
    live-qualified (see the ecosystem module's supply table).
    """

    def __init__(self, integration_id, transport=None):
        if integration_id not in INTEGRATIONS:
            raise IntegrationNotFound('Unknown integration: %r.' % (integration_id,))
        self.integration_id = integration_id
        self.entry = INTEGRATIONS[integration_id]
        self.transport = transport or FakeIntegrationTransport()
        self.outbox = []

    @property
    def label(self):
        return self.entry['label']

    @property
    def family(self):
        return self.entry['family']

    def ping(self):
        """Test-transport health check: no provider is contacted."""
        return {
            'integration': self.integration_id,
            'label': self.label,
            'ok': True,
            'transport': 'test-fake',
            'live_qualified': False,
            'note': 'Test transport only. The in-memory fake transport answered; no live provider was contacted.',
        }

    def test_action(self, action_id, payload=None):
        """Run a declared canned test action; returns its sample result."""
        action = integration_action(self.integration_id, action_id)
        result = self.transport.run(self.integration_id, action, payload or {})
        record = {
            'integration': self.integration_id,
            'action': action_id,
            'label': action['label'],
            'result': result,
            'transport': 'test-fake',
            'live': False,
        }
        self.outbox.append(record)
        return record

    def live_action(self, action_id, payload=None):
        """Refused: no live provider call exists for any integration."""
        raise LiveNotQualifiedError(
            'Live %s is not connected: no live provider call exists and no live qualification has run. '
            'Supply the credentials listed for this integration and a live qualification will be scheduled.'
            % self.label)


def make_integration_adapter(integration_id, transport=None):
    """Build the test-fake adapter for an integration id."""
    return IntegrationAdapter(integration_id, transport=transport)


def check_secret_ref(secret_ref):
    """Validate a secret-store name (never a value). Returns True/False."""
    return secret_ref is None or bool(SECRET_REF_PATTERN.match(secret_ref))
