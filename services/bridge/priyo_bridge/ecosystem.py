"""Ecosystem / integrations — marketplace, connectors, automation, Zia (Increment 27).

Priyo's own ecosystem surface, built from the Zoho audit §17 (the
worst gap area: 45 MISSING of 54 rows) and the Increment-12
connection framework. Four parts, one router (``/cx/ecosystem``):

1. **Marketplace** — browse the extension catalogue by category,
   install / activate / enable / disable. Extensions are registry
   entries + install records. No live store, no real purchases: a
   ``buy`` / ``visit`` extension is never "installed" here — the
   endpoint refuses with 409 and says the purchase happens on the
   provider's site. No price is ever shown (audit §19.10).
2. **Integrations** — every Priyo-product-style and third-party
   connector from the audit as a connection entry on the test-fake
   transport (``integration_adapters.IntegrationAdapter``). A ``live``
   connect is stored as ``pending_live`` (disabled) and refused with
   501 — the same rule as ``connections.connect_decision``. Each
   entry carries exactly what live qualification still needs.
3. **Automation** — the trigger/action catalogue
   (``automation_catalogue.py``) plus saved recipes. Recipes are
   stored drafts: ``execution: 'not_implemented'``. Nothing runs
   until Increment 25's workflow engine consumes them (see the
   catalogue's merge-point note).
4. **Zia** — intelligence, anomaly detection, field predictions,
   Answer Bot and generative drafts, all behind the copilot provider
   interface (``ai_provider``). Deterministic by default; a live
   model still needs the user's provider choice + credentials +
   data-handling policy. Zia services are OFF until enabled.

Records (``WorkspaceRecord``, all ``group_id=0`` — ecosystem state is
workspace-wide, not per group):

* ``extension_installs`` — id ``extinst-<hex>``; ``{extension_id,
  name, category, action, status}``. ``status`` is ``installed`` or
  ``disabled``.
* ``ecosystem_connections`` — id ``econn-<integration>``; one record
  per integration, same shape as a channel connection record.
* ``automation_recipes`` — id ``recipe-<hex>``; ``{name, trigger_id,
  actions, enabled, execution, status}``.
* ``zia_settings`` — id ``zia-settings``; ``{enabled, provider}``.

Push-time wiring (api.py): ``from .ecosystem import router as
ecosystem_router`` + ``app.include_router(ecosystem_router)`` next to
the connections router. Nothing else in this delta touches api.py.
"""
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select

from .ai_provider import UnconfiguredProviderError, resolve_provider
from .automation_catalogue import ACTIONS, TRIGGERS, validate_recipe
from .channel_registry import INTEGRATIONS, inventory_summary
from .connections import SECRET_REF_PATTERN
from .db import WorkspaceRecord
from .domain import StrictModel
from .extension_registry import (
    CATEGORIES,
    EXTENSIONS,
    TELEPHONY_PROVIDERS,
    category_counts,
    extension_search,
    telephony_search,
)
from .integration_adapters import (
    IntegrationActionUnknown,
    IntegrationAdapter,
    IntegrationNotFound,
    LiveNotQualifiedError,
)
from .native import identity, manager, mutation
from .workspace import timestamp
from . import zia

router = APIRouter(prefix='/cx/ecosystem')

INSTALL_KIND = 'extension_installs'
CONNECTION_KIND = 'ecosystem_connections'
RECIPE_KIND = 'automation_recipes'
ZIA_SETTINGS_ID = 'zia-settings'
ZIA_SETTINGS_KIND = 'zia_settings'


# ---------------------------------------------------------------------------
# Payloads
# ---------------------------------------------------------------------------
class IntegrationConnect(StrictModel):
    transport: str = Field(pattern='^(test-fake|live)$')
    account_label: str | None = Field(default=None, min_length=2, max_length=120)
    # Name of the secret in the operator secret store, e.g. SLACK_BOT_TOKEN. Never a secret value.
    secret_ref: str | None = Field(default=None, max_length=120)
    webhook_configured: bool = False


class IntegrationTestAction(StrictModel):
    action_id: str = Field(min_length=1, max_length=80)
    payload: dict = Field(default_factory=dict)


class RecipeAction(StrictModel):
    action_id: str = Field(min_length=1, max_length=80)
    params: dict = Field(default_factory=dict)


class RecipeCreate(StrictModel):
    name: str = Field(min_length=2, max_length=120)
    trigger_id: str = Field(min_length=1, max_length=80)
    actions: list[RecipeAction] = Field(min_length=1, max_length=20)


class RecipeValidate(StrictModel):
    trigger_id: str = Field(min_length=1, max_length=80)
    actions: list[RecipeAction] = Field(min_length=1, max_length=20)


class ZiaEnable(StrictModel):
    provider: str | None = Field(default=None, max_length=40)


class ZiaText(StrictModel):
    title: str = Field(default='', max_length=500)
    body: str = Field(default='', max_length=40000)
    provider: str | None = Field(default=None, max_length=40)


class ZiaSentiment(StrictModel):
    text: str = Field(min_length=1, max_length=40000)
    provider: str | None = Field(default=None, max_length=40)


class ZiaSeriesPoint(StrictModel):
    label: str = Field(min_length=1, max_length=80)
    count: int = Field(ge=0, le=10000000)


class ZiaAnomaly(StrictModel):
    series: list[ZiaSeriesPoint] = Field(min_length=1, max_length=365)
    provider: str | None = Field(default=None, max_length=40)


class ZiaSource(StrictModel):
    id: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=500)
    excerpt: str = Field(min_length=1, max_length=40000)


class ZiaAsk(StrictModel):
    question: str = Field(min_length=1, max_length=4000)
    sources: list[ZiaSource] = Field(default_factory=list, max_length=20)
    provider: str | None = Field(default=None, max_length=40)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _install_rows(db):
    return {r.data['extension_id']: r for r in db.scalars(
        select(WorkspaceRecord).where(WorkspaceRecord.kind == INSTALL_KIND))}


def _connection_rows(db):
    return {r.data['integration']: r for r in db.scalars(
        select(WorkspaceRecord).where(WorkspaceRecord.kind == CONNECTION_KIND))}


def _default_integration(integration_id):
    entry = INTEGRATIONS[integration_id]
    return {
        'integration': integration_id, 'label': entry['label'],
        'family': entry['family'], 'status': 'not_connected',
        'health': 'unknown',
        'health_reason': 'Not connected. No provider has been contacted.',
        'transport': 'test-fake', 'live_qualified': False,
        'account_label': None, 'secret_ref': None,
        'webhook_configured': False, 'enabled': False,
    }


def _integration_view(integration_id, stored_row=None):
    record = dict(stored_row.data) if stored_row is not None else _default_integration(integration_id)
    entry = INTEGRATIONS[integration_id]
    return {
        **record,
        'user_supply': list(entry['user_supply']),
        'notes': entry['notes'],
        'test_actions': [{'id': a['id'], 'label': a['label']} for a in entry.get('test_actions', [])],
    }


def _save_connection(db, integration_id, record, author_id):
    row_id = 'econn-%s' % integration_id
    row = db.get(WorkspaceRecord, row_id)
    if row is None:
        row = WorkspaceRecord(id=row_id, kind=CONNECTION_KIND, group_id=0,
                              ticket_id=None, author_id=author_id, data=record)
        db.add(row)
    else:
        row.data = record
        row.author_id = author_id
    db.commit()
    return row


def _zia_settings(db):
    row = db.get(WorkspaceRecord, ZIA_SETTINGS_ID)
    if row is None:
        return {'enabled': False, 'provider': 'deterministic'}
    return {'enabled': bool(row.data.get('enabled')), 'provider': row.data.get('provider') or 'deterministic'}


def _require_zia_enabled(db):
    settings = _zia_settings(db)
    if not settings['enabled']:
        raise HTTPException(409, 'Zia services are not enabled. Enable Zia first (POST /cx/ecosystem/zia/enable).')
    return settings


def _check_provider(name):
    try:
        resolve_provider(name)
    except UnconfiguredProviderError as error:
        raise HTTPException(409, str(error)) from None


def _recipe_view(row):
    return {'id': row.id, **row.data, 'created_at': timestamp(row.created_at)}


# ---------------------------------------------------------------------------
# Marketplace — categories + extensions
# ---------------------------------------------------------------------------
@router.get('/extensions/categories')
def list_categories(user=Depends(identity)):
    counts = category_counts()
    return {'items': [
        {'name': name, 'audit_count': meta['audit_count'],
         'registry_count': counts[name]['registry_count'], 'blurb': meta['blurb']}
        for name, meta in CATEGORIES.items()
    ]}


@router.get('/extensions')
def list_extensions(request: Request, category: str | None = None, q: str | None = None, user=Depends(identity)):
    if category is not None and category not in CATEGORIES:
        raise HTTPException(404, 'Unknown category: %s.' % category)
    with request.app.state.sessions() as db:
        installs = _install_rows(db)
    items = []
    for entry in extension_search(q, category):
        installed = installs.get(entry['id'])
        items.append({**entry, 'install_status': installed.data['status'] if installed else 'not_installed'})
    return {'items': items, 'total': len(items)}


@router.get('/extensions/{extension_id}')
def get_extension(extension_id: str, request: Request, user=Depends(identity)):
    entry = EXTENSIONS.get(extension_id)
    if entry is None:
        raise HTTPException(404, 'Unknown extension: %s.' % extension_id)
    with request.app.state.sessions() as db:
        installs = _install_rows(db)
        connections = _connection_rows(db)
    installed = installs.get(extension_id)
    detail = {**entry, 'install_status': installed.data['status'] if installed else 'not_installed'}
    if entry['integration']:
        detail['integration'] = _integration_view(entry['integration'], connections.get(entry['integration']))
    else:
        # No linked integration: the registry's internal ``None`` must not
        # leak into the detail — the key is present only when linked.
        del detail['integration']
    return detail


@router.post('/extensions/{extension_id}/install', dependencies=[Depends(mutation)])
def install_extension(extension_id: str, request: Request, user=Depends(manager)):
    entry = EXTENSIONS.get(extension_id)
    if entry is None:
        raise HTTPException(404, 'Unknown extension: %s.' % extension_id)
    if entry['action'] in ('buy', 'visit'):
        raise HTTPException(
            409, '%s is %s in the catalogue. Purchase or sign-up happens on the provider\u2019s site; '
            'this registry never takes payment and never installs a paid/external extension.' % (
                entry['name'], 'paid' if entry['action'] == 'buy' else 'an external listing'))
    with request.app.state.sessions.begin() as db:
        installs = _install_rows(db)
        existing = installs.get(extension_id)
        if existing is not None:
            return {'id': existing.id, **existing.data, 'install_status': existing.data['status'],
                    'created_at': timestamp(existing.created_at)}
        row = WorkspaceRecord(
            id='extinst-' + secrets.token_hex(8), kind=INSTALL_KIND, group_id=0,
            ticket_id=None, author_id=user.id,
            data={'extension_id': extension_id, 'name': entry['name'],
                  'category': entry['category'], 'action': entry['action'],
                  'status': 'installed'})
        db.add(row)
    return {'id': row.id, **row.data, 'install_status': 'installed', 'created_at': timestamp(row.created_at)}


@router.post('/extensions/{extension_id}/enable', dependencies=[Depends(mutation)])
def enable_extension(extension_id: str, request: Request, user=Depends(manager)):
    entry = EXTENSIONS.get(extension_id)
    if entry is None:
        raise HTTPException(404, 'Unknown extension: %s.' % extension_id)
    return _set_install_status(extension_id, 'installed', request, user, entry['name'])


@router.post('/extensions/{extension_id}/disable', dependencies=[Depends(mutation)])
def disable_extension(extension_id: str, request: Request, user=Depends(manager)):
    entry = EXTENSIONS.get(extension_id)
    if entry is None:
        raise HTTPException(404, 'Unknown extension: %s.' % extension_id)
    return _set_install_status(extension_id, 'disabled', request, user, entry['name'])


def _set_install_status(item_id, status, request, user, label):
    with request.app.state.sessions.begin() as db:
        installs = _install_rows(db)
        row = installs.get(item_id)
        if row is None:
            raise HTTPException(409, '%s is not installed.' % label)
        data = dict(row.data)
        data['status'] = status
        row.data = data
    return {'id': row.id, **row.data, 'install_status': status}


@router.post('/extensions/{extension_id}/uninstall', dependencies=[Depends(mutation)])
def uninstall_extension(extension_id: str, request: Request, user=Depends(manager)):
    entry = EXTENSIONS.get(extension_id)
    if entry is None:
        raise HTTPException(404, 'Unknown extension: %s.' % extension_id)
    with request.app.state.sessions.begin() as db:
        installs = _install_rows(db)
        row = installs.get(extension_id)
        if row is None:
            raise HTTPException(409, '%s is not installed.' % entry['name'])
        db.delete(row)
    return {'extension_id': extension_id, 'install_status': 'not_installed'}


# ---------------------------------------------------------------------------
# Integrations — connection entries on the test transport
# ---------------------------------------------------------------------------
@router.get('/integrations')
def list_integrations(request: Request, family: str | None = None, user=Depends(identity)):
    if family is not None and family not in ('priyo_product', 'third_party'):
        raise HTTPException(404, 'Unknown family: %s.' % family)
    with request.app.state.sessions() as db:
        stored = _connection_rows(db)
    items = []
    for integration_id in INTEGRATIONS:
        entry = INTEGRATIONS[integration_id]
        if family is not None and entry['family'] != family:
            continue
        items.append(_integration_view(integration_id, stored.get(integration_id)))
    return {'items': items, 'total': len(items),
            'summary': {**inventory_summary(), 'live_connected': []}}


@router.get('/integrations/{integration_id}')
def get_integration(integration_id: str, request: Request, user=Depends(identity)):
    if integration_id not in INTEGRATIONS:
        raise HTTPException(404, 'Unknown integration: %s.' % integration_id)
    with request.app.state.sessions() as db:
        stored = _connection_rows(db)
    return _integration_view(integration_id, stored.get(integration_id))


@router.post('/integrations/{integration_id}/connect', dependencies=[Depends(mutation)])
def connect_integration(integration_id: str, payload: IntegrationConnect, request: Request, user=Depends(manager)):
    if integration_id not in INTEGRATIONS:
        raise HTTPException(404, 'Unknown integration: %s.' % integration_id)
    if payload.secret_ref is not None and not SECRET_REF_PATTERN.match(payload.secret_ref):
        raise HTTPException(422, 'secret_ref must be the name of a secret in the operator secret store (e.g. SLACK_BOT_TOKEN), never a secret value.')
    entry = INTEGRATIONS[integration_id]
    if payload.transport == 'live':
        record = {**_default_integration(integration_id), 'status': 'pending_live', 'health': 'unknown',
                  'health_reason': 'Live connection requested but not qualified. No provider was contacted.',
                  'transport': 'live', 'account_label': payload.account_label,
                  'secret_ref': payload.secret_ref, 'webhook_configured': payload.webhook_configured,
                  'enabled': False}
        with request.app.state.sessions() as db:
            _save_connection(db, integration_id, record, user.id)
        raise HTTPException(501, 'Live %s is not connected: no live provider call exists and no live qualification has run. '
                                 'Supply the credentials listed for this integration and a live qualification will be scheduled.' % entry['label'])
    record = {**_default_integration(integration_id), 'status': 'connected_test', 'health': 'ok',
              'health_reason': 'Test transport only. The in-memory fake transport answered; no live provider was contacted.',
              'transport': 'test-fake', 'account_label': payload.account_label,
              'secret_ref': payload.secret_ref, 'webhook_configured': payload.webhook_configured,
              'enabled': True}
    with request.app.state.sessions() as db:
        _save_connection(db, integration_id, record, user.id)
    return {**record, 'user_supply': list(entry['user_supply']), 'notes': entry['notes'],
            'test_actions': [{'id': a['id'], 'label': a['label']} for a in entry.get('test_actions', [])]}


@router.post('/integrations/{integration_id}/disconnect', dependencies=[Depends(mutation)])
def disconnect_integration(integration_id: str, request: Request, user=Depends(manager)):
    if integration_id not in INTEGRATIONS:
        raise HTTPException(404, 'Unknown integration: %s.' % integration_id)
    with request.app.state.sessions() as db:
        stored = _connection_rows(db)
        record = dict(stored[integration_id].data) if integration_id in stored else _default_integration(integration_id)
        record.update({'status': 'disabled', 'health': 'unknown',
                       'health_reason': 'Disconnected by an operator. No provider is contacted.',
                       'enabled': False})
        _save_connection(db, integration_id, record, user.id)
    entry = INTEGRATIONS[integration_id]
    return {**record, 'user_supply': list(entry['user_supply']), 'notes': entry['notes'],
            'test_actions': [{'id': a['id'], 'label': a['label']} for a in entry.get('test_actions', [])]}


@router.post('/integrations/{integration_id}/check', dependencies=[Depends(mutation)])
def check_integration(integration_id: str, request: Request, user=Depends(manager)):
    if integration_id not in INTEGRATIONS:
        raise HTTPException(404, 'Unknown integration: %s.' % integration_id)
    with request.app.state.sessions() as db:
        stored = _connection_rows(db)
    record = dict(stored[integration_id].data) if integration_id in stored else _default_integration(integration_id)
    if record['status'] == 'connected_test':
        try:
            return IntegrationAdapter(integration_id).ping()
        except IntegrationNotFound as error:
            raise HTTPException(404, str(error)) from None
    return {'integration': integration_id, 'label': INTEGRATIONS[integration_id]['label'],
            'ok': False, 'transport': record['transport'], 'live_qualified': False,
            'note': 'Not connected on the test transport (%s); nothing to check.' % record['status']}


@router.post('/integrations/{integration_id}/test-action')
def run_test_action(integration_id: str, payload: IntegrationTestAction, request: Request, user=Depends(identity)):
    if integration_id not in INTEGRATIONS:
        raise HTTPException(404, 'Unknown integration: %s.' % integration_id)
    with request.app.state.sessions() as db:
        stored = _connection_rows(db)
    record = dict(stored[integration_id].data) if integration_id in stored else _default_integration(integration_id)
    if record['status'] != 'connected_test':
        raise HTTPException(409, '%s is not connected on the test transport. Connect it first.' % INTEGRATIONS[integration_id]['label'])
    try:
        return IntegrationAdapter(integration_id).test_action(payload.action_id, payload.payload)
    except IntegrationActionUnknown as error:
        raise HTTPException(404, str(error)) from None
    except LiveNotQualifiedError as error:
        raise HTTPException(501, str(error)) from None


# ---------------------------------------------------------------------------
# Telephony providers registry (~180, supplement-confirmed).
#
# Provider cards with Install, like Zoho's Telephony Marketplace
# (search + source filters + Install). Installing a provider records
# the choice in the same install records extensions use — it does NOT
# create a provider account, contact a provider, or claim a live
# connection. The provider account itself still needs live
# qualification. Zoho Voice was opened in the audit but NOT installed,
# for exactly this reason (installing would create a real external
# telephony account/billing).
# ---------------------------------------------------------------------------
@router.get('/telephony')
def list_telephony(request: Request, q: str | None = None, source: str | None = None,
                   limit: int = 50, offset: int = 0, user=Depends(identity)):
    if limit < 1 or limit > 200 or offset < 0:
        raise HTTPException(422, 'limit must be 1-200 and offset >= 0.')
    if source is not None and source not in ('audit', 'marketplace'):
        raise HTTPException(404, 'Unknown source: %s.' % source)
    with request.app.state.sessions() as db:
        installs = _install_rows(db)
    rows = telephony_search(q, source)
    items = [{**p, 'install_status': installs[p['id']].data['status'] if p['id'] in installs else 'not_installed'}
             for p in rows[offset:offset + limit]]
    return {'items': items, 'total': len(rows),
            'audit_named': sum(1 for p in TELEPHONY_PROVIDERS.values() if p['source'] == 'audit'),
            'note': 'Registry entries only — installing a provider records your choice; the provider account still needs live qualification and no provider is contacted.'}


@router.get('/telephony/{provider_id}')
def get_telephony(provider_id: str, request: Request, user=Depends(identity)):
    entry = TELEPHONY_PROVIDERS.get(provider_id)
    if entry is None:
        raise HTTPException(404, 'Unknown telephony provider: %s.' % provider_id)
    with request.app.state.sessions() as db:
        installs = _install_rows(db)
    installed = installs.get(provider_id)
    return {**entry, 'install_status': installed.data['status'] if installed else 'not_installed',
            'live_qualified': False,
            'note': 'Registry entry only. Installing records your choice; a live voice provider still needs an account, a number and live qualification.'}


@router.post('/telephony/{provider_id}/install', dependencies=[Depends(mutation)])
def install_telephony(provider_id: str, request: Request, user=Depends(manager)):
    entry = TELEPHONY_PROVIDERS.get(provider_id)
    if entry is None:
        raise HTTPException(404, 'Unknown telephony provider: %s.' % provider_id)
    with request.app.state.sessions.begin() as db:
        installs = _install_rows(db)
        existing = installs.get(provider_id)
        if existing is not None:
            return {'id': existing.id, **existing.data, 'install_status': existing.data['status'],
                    'created_at': timestamp(existing.created_at)}
        row = WorkspaceRecord(
            id='extinst-' + secrets.token_hex(8), kind=INSTALL_KIND, group_id=0,
            ticket_id=None, author_id=user.id,
            data={'extension_id': provider_id, 'name': entry['name'],
                  'category': 'Telephony', 'action': 'install',
                  'status': 'installed', 'registry': 'telephony',
                  'features': list(entry['features'])})
        db.add(row)
    return {'id': row.id, **row.data, 'install_status': 'installed',
            'created_at': timestamp(row.created_at),
            'note': 'Install records your choice of provider. The provider account itself still needs live qualification — no account is created here, and no provider is contacted.'}


@router.post('/telephony/{provider_id}/enable', dependencies=[Depends(mutation)])
def enable_telephony(provider_id: str, request: Request, user=Depends(manager)):
    entry = TELEPHONY_PROVIDERS.get(provider_id)
    if entry is None:
        raise HTTPException(404, 'Unknown telephony provider: %s.' % provider_id)
    return _set_install_status(provider_id, 'installed', request, user, entry['name'])


@router.post('/telephony/{provider_id}/disable', dependencies=[Depends(mutation)])
def disable_telephony(provider_id: str, request: Request, user=Depends(manager)):
    entry = TELEPHONY_PROVIDERS.get(provider_id)
    if entry is None:
        raise HTTPException(404, 'Unknown telephony provider: %s.' % provider_id)
    return _set_install_status(provider_id, 'disabled', request, user, entry['name'])


@router.post('/telephony/{provider_id}/uninstall', dependencies=[Depends(mutation)])
def uninstall_telephony(provider_id: str, request: Request, user=Depends(manager)):
    entry = TELEPHONY_PROVIDERS.get(provider_id)
    if entry is None:
        raise HTTPException(404, 'Unknown telephony provider: %s.' % provider_id)
    with request.app.state.sessions.begin() as db:
        installs = _install_rows(db)
        row = installs.get(provider_id)
        if row is None:
            raise HTTPException(409, '%s is not installed.' % entry['name'])
        db.delete(row)
    return {'provider_id': provider_id, 'install_status': 'not_installed'}


# ---------------------------------------------------------------------------
# Automation — catalogue + saved recipes (stored, never executed here)
# ---------------------------------------------------------------------------
@router.get('/automation/triggers')
def list_triggers(user=Depends(identity)):
    return {'items': [{'id': tid, **entry} for tid, entry in TRIGGERS.items()]}


@router.get('/automation/actions')
def list_actions(user=Depends(identity)):
    return {'items': [{'id': aid, **entry} for aid, entry in ACTIONS.items()]}


@router.post('/automation/recipes/validate')
def validate_recipe_endpoint(payload: RecipeValidate, user=Depends(identity)):
    return validate_recipe(payload.trigger_id, [a.model_dump() for a in payload.actions])


@router.post('/automation/recipes', status_code=201, dependencies=[Depends(mutation)])
def create_recipe(payload: RecipeCreate, request: Request, user=Depends(manager)):
    report = validate_recipe(payload.trigger_id, [a.model_dump() for a in payload.actions])
    if not report['valid']:
        raise HTTPException(422, 'Recipe is not valid: ' + '; '.join(report['errors']))
    row = WorkspaceRecord(
        id='recipe-' + secrets.token_hex(8), kind=RECIPE_KIND, group_id=0,
        ticket_id=None, author_id=user.id,
        data={'name': payload.name, 'trigger_id': payload.trigger_id,
              'actions': [a.model_dump() for a in payload.actions],
              'enabled': False, 'execution': 'not_implemented', 'status': 'draft',
              'warnings': report['warnings']})
    with request.app.state.sessions.begin() as db:
        db.add(row)
    return _recipe_view(row)


@router.get('/automation/recipes')
def list_recipes(request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        rows = list(db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == RECIPE_KIND)
                               .order_by(WorkspaceRecord.created_at.desc())))
    return {'items': [_recipe_view(r) for r in rows]}


@router.get('/automation/recipes/{recipe_id}')
def get_recipe(recipe_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = db.get(WorkspaceRecord, recipe_id)
    if row is None or row.kind != RECIPE_KIND:
        raise HTTPException(404, 'Recipe not found.')
    return _recipe_view(row)


@router.post('/automation/recipes/{recipe_id}/toggle', dependencies=[Depends(mutation)])
def toggle_recipe(recipe_id: str, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, recipe_id)
        if row is None or row.kind != RECIPE_KIND:
            raise HTTPException(404, 'Recipe not found.')
        data = dict(row.data)
        data['enabled'] = not bool(data.get('enabled'))
        data['status'] = 'active' if data['enabled'] else 'draft'
        # Execution stays not_implemented: enabling a recipe does not run
        # it. Increment 25's workflow engine is what will run recipes.
        data['execution'] = 'not_implemented'
        row.data = data
    return _recipe_view(row)


@router.post('/automation/recipes/{recipe_id}/test')
def test_recipe(recipe_id: str, request: Request, user=Depends(identity)):
    """Dry-run validation only: what WOULD happen, with no execution."""
    with request.app.state.sessions() as db:
        row = db.get(WorkspaceRecord, recipe_id)
    if row is None or row.kind != RECIPE_KIND:
        raise HTTPException(404, 'Recipe not found.')
    report = validate_recipe(row.data['trigger_id'], row.data['actions'])
    return {
        'recipe_id': recipe_id, 'name': row.data['name'],
        'would_trigger': report['trigger'], 'would_run': report['actions'],
        'valid': report['valid'], 'errors': report['errors'],
        'warnings': report['warnings'],
        'executed': False,
        'note': 'Dry run only. Recipes do not execute until Increment 25 wires the workflow engine.',
    }


# ---------------------------------------------------------------------------
# Zia — behind the copilot provider interface; OFF until enabled
# ---------------------------------------------------------------------------
@router.get('/zia/status')
def zia_status(request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        settings = _zia_settings(db)
    return {
        'enabled': settings['enabled'],
        'provider': settings['provider'],
        'capabilities': zia.ZIA_CAPABILITIES,
        'live_provider': None,
        'live_qualified': False,
        'live_qualification_needs': zia.LIVE_QUALIFICATION_NEEDS,
    }


@router.post('/zia/enable', dependencies=[Depends(mutation)])
def zia_enable(payload: ZiaEnable, request: Request, user=Depends(manager)):
    _check_provider(payload.provider)
    provider = (payload.provider or 'deterministic').strip().lower()
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, ZIA_SETTINGS_ID)
        data = {'enabled': True, 'provider': provider}
        if row is None:
            db.add(WorkspaceRecord(id=ZIA_SETTINGS_ID, kind=ZIA_SETTINGS_KIND, group_id=0,
                                   ticket_id=None, author_id=user.id, data=data))
        else:
            row.data = data
    return {'enabled': True, 'provider': provider,
            'note': 'Zia enabled on the %s provider. A live model still needs a provider choice, credentials and a data-handling policy.' % provider}


@router.post('/zia/disable', dependencies=[Depends(mutation)])
def zia_disable(request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = db.get(WorkspaceRecord, ZIA_SETTINGS_ID)
        if row is None:
            db.add(WorkspaceRecord(id=ZIA_SETTINGS_ID, kind=ZIA_SETTINGS_KIND, group_id=0,
                                   ticket_id=None, author_id=user.id,
                                   data={'enabled': False, 'provider': 'deterministic'}))
        else:
            row.data = {'enabled': False, 'provider': row.data.get('provider') or 'deterministic'}
    return {'enabled': False, 'provider': 'deterministic'}


@router.post('/zia/intelligence/tags')
def zia_tags(payload: ZiaText, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        _require_zia_enabled(db)
    _check_provider(payload.provider)
    return zia.suggest_tags(payload.title, payload.body)


@router.post('/zia/intelligence/sentiment')
def zia_sentiment(payload: ZiaSentiment, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        _require_zia_enabled(db)
    _check_provider(payload.provider)
    return zia.sentiment(payload.text)


@router.post('/zia/anomaly/scan')
def zia_anomaly(payload: ZiaAnomaly, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        _require_zia_enabled(db)
    _check_provider(payload.provider)
    return zia.detect_anomalies([p.model_dump() for p in payload.series])


@router.post('/zia/field-predictions')
def zia_field_predictions(payload: ZiaText, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        _require_zia_enabled(db)
    _check_provider(payload.provider)
    return zia.predict_fields(payload.title, payload.body)


@router.post('/zia/answer-bot/ask')
def zia_answer_bot(payload: ZiaAsk, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        _require_zia_enabled(db)
    _check_provider(payload.provider)
    return zia.grounded_draft(payload.question, [s.model_dump() for s in payload.sources], payload.provider)


@router.post('/zia/generative/draft')
def zia_generative(payload: ZiaAsk, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        _require_zia_enabled(db)
    # Map an unconfigured provider to 409 here, like the other Zia
    # endpoints: without this, grounded_draft's UnconfiguredProviderError
    # (a ValueError) surfaces as a 503 from the API error handler.
    _check_provider(payload.provider)
    return zia.grounded_draft(payload.question, [s.model_dump() for s in payload.sources], payload.provider)
