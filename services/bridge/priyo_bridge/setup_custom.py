"""Setup — Customization (Increment 26, GAP-MAP §16e).

Modules & tabs, layouts & fields builder (layouts, layout rules,
validation rules, field dependencies, field permissions, search fields,
ticket status), general settings, notification rules, languages, skills,
time-tracking admin, email template library and ticket templates.

Scope note: the layouts/fields defined here are the Priyo admin model.
Applying a layout to the live ticket form (NewTicket.tsx / TicketDesk
inspector) is a follow-up — the form is still the single fixed layout
until that wiring lands. Nothing here claims the form already changes.
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field

from .db import WorkspaceRecord, utcnow
from .domain import StrictModel
from .native import identity, manager, mutation
from .setup_common import (
    create_named, get_named, get_singleton, list_kind, put_singleton,
    record_id, soft_delete, update_named, valid_iana_timezone,
)

router = APIRouter(prefix='/cx/desk/setup/custom')

MODULES = [
    ('tickets', 'Tickets'), ('customers', 'Customers'), ('knowledge', 'Knowledge base'),
    ('community', 'Community'), ('reports', 'Reports'), ('operations', 'Operations'),
    ('contracts', 'Contracts'), ('livechat', 'Live chat'), ('activities', 'Activities'),
    ('surveys', 'Surveys'), ('campaigns', 'Campaigns'), ('macros', 'Macros'),
    ('sla', 'Service levels'), ('routing', 'Routing'), ('gamification', 'Quality board'),
    ('portal', 'Customer portal'), ('widget', 'Help widget'), ('time_tracking', 'Time tracking'),
    ('custom_objects', 'Custom records'), ('integrations', 'Connections'),
    ('channels', 'Channels'), ('workforce', 'Coverage'), ('coaching', 'Coaching'),
    ('qa', 'Quality reviews'), ('reminders', 'Reminders'), ('saved_replies', 'Saved replies'),
]
MODULE_KEYS = {key for key, _ in MODULES}
# Zoho's 18 Add-Field types (audit supplement 2026-12-05, audit-verified),
# plus Priyo's legacy 'number' (alias of integer) and 'encrypted' (from
# the custom-field limits). 'text' = Single Line, 'textarea' = Multi-Line,
# 'dropdown' = Pick List, 'multiselect' = Multi-Select.
FIELD_TYPES = {'text', 'textarea', 'integer', 'number', 'percent', 'decimal',
               'currency', 'date', 'datetime', 'email', 'phone', 'dropdown',
               'multiselect', 'url', 'checkbox', 'lookup', 'coloured_picklist',
               'coloured_multiselect', 'formula', 'encrypted'}
FIELD_TYPE_PATTERN = ('^(text|textarea|integer|number|percent|decimal|currency|date|datetime|'
                      'email|phone|dropdown|multiselect|url|checkbox|lookup|coloured_picklist|'
                      'coloured_multiselect|formula|encrypted)$')
CHOICE_TYPES = {'dropdown', 'multiselect', 'coloured_picklist', 'coloured_multiselect'}
PICKLIST_TYPES = {'dropdown', 'multiselect', 'coloured_picklist', 'coloured_multiselect'}
FIELD_MODULES = {'ticket', 'contact', 'account', 'task', 'article'}
# Custom-field limits per module, audit-verified from Zoho (supplement):
# String 100, Other 30, Integer 20, Decimal/%/Currency 20, Date 20,
# Date/Time 20, Checkbox 20, LookUp 5, Encrypted 10, Formula 10.
FIELD_LIMIT_BUCKETS = {
    'text': 'string', 'textarea': 'string', 'email': 'string', 'phone': 'string', 'url': 'string',
    'dropdown': 'other', 'multiselect': 'other', 'coloured_picklist': 'other', 'coloured_multiselect': 'other',
    'integer': 'integer', 'number': 'integer', 'decimal': 'decimal', 'percent': 'percent',
    'currency': 'currency', 'date': 'date', 'datetime': 'datetime', 'checkbox': 'checkbox',
    'lookup': 'lookup', 'encrypted': 'encrypted', 'formula': 'formula',
}
FIELD_LIMITS = {'string': 100, 'other': 30, 'integer': 20, 'decimal': 20, 'percent': 20,
                'currency': 20, 'date': 20, 'datetime': 20, 'checkbox': 20,
                'lookup': 5, 'encrypted': 10, 'formula': 10}
# Zoho's 21 ticket fields (supplement): name, type, API name, department.
# Seeded as read-only defaults — they are the fields every ticket has.
SEEDED_FIELDS = [
    {'id': 'field-account_name', 'name': 'account_name', 'label': 'Account Name', 'field_type': 'lookup', 'api_name': 'account_name', 'department': 'Support', 'module': 'ticket'},
    {'id': 'field-category', 'name': 'category', 'label': 'Category', 'field_type': 'dropdown', 'api_name': 'category', 'department': 'Support', 'module': 'ticket'},
    {'id': 'field-channel', 'name': 'channel', 'label': 'Channel', 'field_type': 'dropdown', 'api_name': 'channel', 'department': 'Support', 'module': 'ticket'},
    {'id': 'field-classifications', 'name': 'classifications', 'label': 'Classifications', 'field_type': 'multiselect', 'api_name': 'classifications', 'department': 'Support', 'module': 'ticket'},
    {'id': 'field-contact_name', 'name': 'contact_name', 'label': 'Contact Name', 'field_type': 'lookup', 'api_name': 'contact_name', 'department': 'Support', 'module': 'ticket'},
    {'id': 'field-department', 'name': 'department', 'label': 'Department', 'field_type': 'dropdown', 'api_name': 'department', 'department': 'Support', 'module': 'ticket'},
    {'id': 'field-description', 'name': 'description', 'label': 'Description', 'field_type': 'textarea', 'api_name': 'description', 'department': 'Support', 'module': 'ticket'},
    {'id': 'field-due_date', 'name': 'due_date', 'label': 'Due Date', 'field_type': 'date', 'api_name': 'due_date', 'department': 'Support', 'module': 'ticket'},
    {'id': 'field-email', 'name': 'email', 'label': 'Email', 'field_type': 'email', 'api_name': 'email', 'department': 'Support', 'module': 'ticket'},
    {'id': 'field-language', 'name': 'language', 'label': 'Language', 'field_type': 'dropdown', 'api_name': 'language', 'department': 'Support', 'module': 'ticket'},
    {'id': 'field-layout', 'name': 'layout', 'label': 'Layout', 'field_type': 'dropdown', 'api_name': 'layout', 'department': 'Support', 'module': 'ticket'},
    {'id': 'field-phone', 'name': 'phone', 'label': 'Phone', 'field_type': 'phone', 'api_name': 'phone', 'department': 'Support', 'module': 'ticket'},
    {'id': 'field-priority', 'name': 'priority', 'label': 'Priority', 'field_type': 'dropdown', 'api_name': 'priority', 'department': 'Support', 'module': 'ticket'},
    {'id': 'field-product_name', 'name': 'product_name', 'label': 'Product Name', 'field_type': 'lookup', 'api_name': 'product_name', 'department': 'Support', 'module': 'ticket'},
    {'id': 'field-resolution', 'name': 'resolution', 'label': 'Resolution', 'field_type': 'textarea', 'api_name': 'resolution', 'department': 'Support', 'module': 'ticket'},
    {'id': 'field-skills', 'name': 'skills', 'label': 'Skills', 'field_type': 'multiselect', 'api_name': 'skills', 'department': 'Support', 'module': 'ticket'},
    {'id': 'field-status', 'name': 'status', 'label': 'Status', 'field_type': 'dropdown', 'api_name': 'status', 'department': 'Support', 'module': 'ticket'},
    {'id': 'field-sub_category', 'name': 'sub_category', 'label': 'Sub Category', 'field_type': 'dropdown', 'api_name': 'sub_category', 'department': 'Support', 'module': 'ticket'},
    {'id': 'field-subject', 'name': 'subject', 'label': 'Subject', 'field_type': 'text', 'api_name': 'subject', 'department': 'Support', 'module': 'ticket'},
    {'id': 'field-ticket_id', 'name': 'ticket_id', 'label': 'Ticket Id', 'field_type': 'integer', 'api_name': 'ticket_id', 'department': 'Support', 'module': 'ticket'},
    {'id': 'field-ticket_owner', 'name': 'ticket_owner', 'label': 'Ticket Owner', 'field_type': 'lookup', 'api_name': 'ticket_owner', 'department': 'Support', 'module': 'ticket'},
]
SEEDED_FIELD_IDS = {f['id'] for f in SEEDED_FIELDS}
# Zoho's default layout (supplement): 1 default layout 'Testbusiness',
# profiles Support Administrator/Agent +3, shown in Help Center, Active ON,
# sections Ticket Information + Additional Information.
SEEDED_LAYOUT = {
    'id': 'layout-default', 'name': 'Testbusiness', 'module': 'ticket',
    'description': 'Default ticket layout', 'profiles': ['Support Administrator', 'Agent'],
    'show_in_help_center': True, 'active': True,
    'sections': [{'title': 'Ticket Information', 'field_ids': []},
                 {'title': 'Additional Information', 'field_ids': []}],
    'seeded': True,
}
# Zoho's existing dependency (supplement): Category -> Sub Category.
SEEDED_DEPENDENCIES = [
    {'id': 'dep-category-sub_category', 'controlling_field_id': 'field-category',
     'controlled_field_id': 'field-sub_category', 'mapping': {}, 'active': True, 'seeded': True},
]
# Field-permission levels (supplement): Read & Write / Read Only / Don't show.
PERMISSION_LEVELS = {'read_write': 'Read & Write', 'read_only': 'Read Only', 'hidden': "Don't show"}
PERMISSION_ALIASES = {'visible': 'read_only', 'editable': 'read_write'}
# Ticket statuses (supplement): Open (Default, OPEN), On Hold (ON HOLD),
# Escalated (OPEN), Closed (CLOSED); fall-back = reset to default on reply.
DEFAULT_TICKET_STATUSES = [
    {'label': 'Open', 'native_state': 'open', 'state_group': 'OPEN', 'default': True},
    {'label': 'On Hold', 'native_state': 'pending reminder', 'state_group': 'ON HOLD', 'default': False},
    {'label': 'Escalated', 'native_state': 'open', 'state_group': 'OPEN', 'default': False},
    {'label': 'Closed', 'native_state': 'closed', 'state_group': 'CLOSED', 'default': False},
]
TICKET_STATUS_FALLBACK = 'Ticket status will be reset to default on customer reply.'
NOTIFICATION_EVENTS = {'ticket_created', 'ticket_assigned', 'ticket_replied', 'ticket_resolved',
                       'ticket_closed', 'sla_breach', 'sla_warning', 'comment_added',
                       'customer_replied', 'ticket_escalated'}
TEMPLATE_VARIABLES = {'customer_name', 'agent_name', 'ticket_number', 'ticket_subject',
                      'ticket_status', 'ticket_priority', 'organisation_name', 'portal_link',
                      'ticket_link', 'due_date'}
LANGUAGES = [
    {'code': 'en', 'name': 'English', 'native_name': 'English'},
    {'code': 'bn', 'name': 'Bengali', 'native_name': 'বাংলা'},
]


class LayoutPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=80)
    module: str = Field(default='ticket', pattern='^(ticket|contact|account|task|article)$')
    description: str = Field(default='', max_length=300)
    sections: list[dict] = Field(default_factory=list, max_length=20)
    profiles: list[str] = Field(default_factory=list, max_length=20)
    show_in_help_center: bool = False
    active: bool = True


class FieldPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    module: str = Field(default='ticket', pattern='^(ticket|contact|account|task|article)$')
    name: str = Field(min_length=2, max_length=60)
    label: str = Field(min_length=1, max_length=80)
    field_type: str = Field(default='text', pattern=FIELD_TYPE_PATTERN)
    required: bool = False
    options: list[str] = Field(default_factory=list, max_length=100)
    default_value: str = Field(default='', max_length=200)
    active: bool = True


class LayoutRulePayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    layout_id: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=2, max_length=80)
    condition_field: str = Field(min_length=1, max_length=60)
    condition_operator: str = Field(default='equals', pattern='^(equals|not_equals|contains|is_empty|is_not_empty)$')
    condition_value: str = Field(default='', max_length=200)
    secondary_condition: dict = Field(default_factory=dict)
    action: str = Field(default='show_fields', pattern='^(show_fields|show_sections|set_mandatory|show|hide|require|set_value)$')
    target_field: str = Field(min_length=1, max_length=60)
    action_value: str = Field(default='', max_length=200)
    apply_to_help_center: bool = False
    active: bool = True


class ValidationRulePayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    field_id: str = Field(min_length=1, max_length=32)
    # Rules are listed BY FIELD NAME, not by a rule name (supplement) —
    # the name is optional and defaults to the field's label.
    name: str = Field(default='', max_length=80)
    rule_type: str = Field(default='required_if', pattern='^(regex|range|required_if|length)$')
    expression: str = Field(min_length=1, max_length=500)
    message: str = Field(min_length=1, max_length=300)
    active: bool = True


class FieldDependencyPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    controlling_field_id: str = Field(min_length=1, max_length=32)
    controlled_field_id: str = Field(min_length=1, max_length=32)
    mapping: dict = Field(default_factory=dict)
    active: bool = True


class GeneralPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    timezone: str = Field(default='Asia/Dhaka', max_length=60)
    date_format: str = Field(default='DD MMM YYYY', pattern='^(DD MMM YYYY|YYYY-MM-DD|DD/MM/YYYY)$')
    time_format: str = Field(default='12h', pattern='^(12h|24h)$')
    default_language: str = Field(default='en', pattern='^(en|bn)$')
    ticket_number_prefix: str = Field(default='PRIYO', max_length=10)
    default_group_id: int = Field(default=0, ge=0, strict=True)
    week_start: str = Field(default='sun', pattern='^(sun|mon)$')
    auto_close_days: int = Field(default=0, ge=0, le=90, strict=True)


class NotificationRulePayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=80)
    event: str = Field(pattern='^(ticket_created|ticket_assigned|ticket_replied|ticket_resolved|ticket_closed|sla_breach|sla_warning|comment_added|customer_replied|ticket_escalated)$')
    recipients: str = Field(default='owner', pattern='^(owner|team|group_managers|contact|all_agents)$')
    template_id: str = Field(default='', max_length=32)
    channel: str = Field(default='email', pattern='^(email|in_app|both)$')
    active: bool = True


class SkillPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=80)
    category: str = Field(default='', max_length=80)
    description: str = Field(default='', max_length=300)


class TimeTrackingPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    billable_default: bool = False
    rounding_minutes: int = Field(default=15, strict=True)
    cost_rates: list[dict] = Field(default_factory=list, max_length=100)


class EmailTemplatePayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=80)
    audience: str = Field(default='contact', pattern='^(agent|contact|team|secondary)$')
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=20000)
    active: bool = True


class TicketTemplatePayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=80)
    prefilled: dict = Field(default_factory=dict)
    show_to_contact: bool = False
    active: bool = True


class CustomTabPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    name: str = Field(min_length=2, max_length=80)
    module: str = Field(min_length=1, max_length=40)
    visible_to: str = Field(default='agents', pattern='^(agents|managers|all)$')


def _check_variables(body):
    import re
    for var in re.findall(r'\{\{\s*([a-z_]+)\s*\}\}', body or ''):
        if var not in TEMPLATE_VARIABLES:
            raise HTTPException(422, f'Unknown template variable {{{{{var}}}}}. Allowed: {", ".join(sorted(TEMPLATE_VARIABLES))}.')


def _resolve_field(db, group_id, field_id):
    """Resolve a field id to (kind, data): seeded Zoho fields count too.

    Returns ('seeded', seeded-dict) or ('stored', record-data) or None.
    """
    seeded = next((f for f in SEEDED_FIELDS if f['id'] == field_id), None)
    if seeded is not None:
        return ('seeded', dict(seeded))
    row = db.get(WorkspaceRecord, field_id)
    if row is not None and row.kind == 'setup_fields' and row.group_id == group_id \
            and not (row.data or {}).get('_deleted'):
        return ('stored', dict(row.data or {}))
    return None


def _check_field_ref(db, group_id, field_id, label='field'):
    if _resolve_field(db, group_id, field_id) is None:
        raise HTTPException(422, f'The {label} does not exist in this group.')


def _check_field_limit(db, group_id, module, field_type):
    """Enforce Zoho's custom-field limits per module (supplement)."""
    bucket = FIELD_LIMIT_BUCKETS[field_type]
    limit = FIELD_LIMITS[bucket]
    stored = [i for i in list_kind(db, 'setup_fields', group_id)
              if (i['data'] or {}).get('module') == module
              and FIELD_LIMIT_BUCKETS.get((i['data'] or {}).get('field_type', '')) == bucket]
    if len(stored) >= limit:
        raise HTTPException(409, f'Only {limit} {bucket} custom fields are allowed per module.')
    return {'bucket': bucket, 'limit': limit, 'used': len(stored), 'left': limit - len(stored)}


# --- Modules & tabs ---------------------------------------------------------

@router.get('/modules')
def list_modules(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        overrides = {item['data'].get('module'): item['data']
                     for item in list_kind(db, 'setup_module_overrides', group_id)}
    return {'items': [{'key': key, 'label': label,
                       'enabled': overrides.get(key, {}).get('enabled', True)}
                      for key, label in MODULES]}


class ModulePayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    enabled: bool = True


@router.put('/modules/{module_key}', dependencies=[Depends(mutation)])
def set_module(module_key: str, payload: ModulePayload, request: Request, user=Depends(manager)):
    group_id = payload.group_id
    enabled = payload.enabled
    user.group(group_id, write=True)
    if module_key not in MODULE_KEYS:
        raise HTTPException(422, 'Unknown module.')
    if module_key == 'tickets' and not enabled:
        raise HTTPException(422, 'Tickets is the core module and cannot be hidden.')
    with request.app.state.sessions.begin() as db:
        rid = record_id('setup_module_overrides', group_id, module_key)
        row = db.get(WorkspaceRecord, rid)
        now = utcnow()
        if row is None:
            row = WorkspaceRecord(id=rid, kind='setup_module_overrides', group_id=group_id,
                                  ticket_id=None, author_id=user.id,
                                  data={'module': module_key, 'enabled': enabled},
                                  created_at=now, updated_at=now)
            db.add(row)
        else:
            row.data = {'module': module_key, 'enabled': enabled}
            row.updated_at = now
            row.version += 1
    return {'module': module_key, 'enabled': enabled}


@router.get('/custom-tabs')
def list_custom_tabs(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        return {'items': list_kind(db, 'setup_custom_tabs', group_id)}


@router.post('/custom-tabs', status_code=201, dependencies=[Depends(mutation)])
def create_custom_tab(payload: CustomTabPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return create_named(db, 'setup_custom_tabs', payload.group_id, user, payload.name,
                            payload.model_dump(exclude={'group_id'}), 'setup.custom_tab_created')


@router.post('/custom-tabs/{tab_id}/delete', dependencies=[Depends(mutation)])
def delete_custom_tab(tab_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return soft_delete(db, 'setup_custom_tabs', tab_id, group_id, user, 'setup.custom_tab_deleted')


# --- Layouts & fields -------------------------------------------------------

@router.get('/layouts')
def list_layouts(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    """Layouts, with Zoho's default 'Testbusiness' layout seeded in.

    The seeded layout is the audit-verified default: profiles Support
    Administrator + Agent, shown in Help Center, Active ON, sections
    Ticket Information + Additional Information.
    """
    user.group(group_id)
    with request.app.state.sessions() as db:
        items = list_kind(db, 'setup_layouts', group_id)
    if not any(item['id'] == SEEDED_LAYOUT['id'] for item in items):
        seeded = {'id': SEEDED_LAYOUT['id'], 'kind': 'setup_layouts', 'group_id': group_id,
                  'data': dict(SEEDED_LAYOUT), 'version': 1, 'deleted': False}
        items = [seeded] + items
    return {'items': items}


@router.get('/layouts/{layout_id}')
def get_layout(layout_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    """One layout plus its Unused Fields — fields for the module that
    are not placed in any section yet."""
    user.group(group_id)
    with request.app.state.sessions() as db:
        stored = db.get(WorkspaceRecord, layout_id)
        if stored is not None and stored.kind == 'setup_layouts' and stored.group_id == group_id \
                and not (stored.data or {}).get('_deleted'):
            layout = {'id': stored.id, 'kind': stored.kind, 'group_id': stored.group_id,
                      'data': dict(stored.data or {}), 'version': stored.version, 'deleted': False}
            module = (stored.data or {}).get('module', 'ticket')
        elif layout_id == SEEDED_LAYOUT['id']:
            layout = {'id': SEEDED_LAYOUT['id'], 'kind': 'setup_layouts', 'group_id': group_id,
                      'data': dict(SEEDED_LAYOUT), 'version': 1, 'deleted': False}
            module = 'ticket'
        else:
            row = get_named(db, 'setup_layouts', layout_id, group_id, user)
            layout = {'id': row.id, 'kind': row.kind, 'group_id': row.group_id,
                      'data': dict(row.data or {}), 'version': row.version, 'deleted': False}
            module = (row.data or {}).get('module', 'ticket')
        placed = {fid for section in (layout['data'].get('sections') or [])
                  for fid in (section.get('field_ids') or [])}
        stored = list_kind(db, 'setup_fields', group_id)
        unused = [{'id': f['id'], 'name': f['name'], 'label': f['label'],
                   'field_type': f['field_type'], 'api_name': f['api_name'],
                   'department': f['department'], 'seeded': True}
                  for f in SEEDED_FIELDS
                  if f['module'] == module and f['id'] not in placed]
        unused += [{'id': item['id'], 'name': (item['data'] or {}).get('name'),
                    'label': (item['data'] or {}).get('label'),
                    'field_type': (item['data'] or {}).get('field_type'),
                    'api_name': (item['data'] or {}).get('name'),
                    'department': 'Support', 'seeded': False}
                   for item in stored
                   if (item['data'] or {}).get('module') == module and item['id'] not in placed]
    return {**layout, 'unused_fields': unused}


@router.post('/layouts', status_code=201, dependencies=[Depends(mutation)])
def create_layout(payload: LayoutPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return create_named(db, 'setup_layouts', payload.group_id, user, payload.name,
                            payload.model_dump(exclude={'group_id'}), 'setup.layout_created')


@router.put('/layouts/{layout_id}', dependencies=[Depends(mutation)])
def update_layout(layout_id: str, payload: LayoutPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        if layout_id == SEEDED_LAYOUT['id']:
            # First edit materialises the seeded default layout as a
            # stored record, so later reads show the edited version.
            from .db import WorkspaceRecord, utcnow
            from .workspace import audit as chain_audit
            now = utcnow()
            row = db.get(WorkspaceRecord, SEEDED_LAYOUT['id'])
            data = payload.model_dump(exclude={'group_id'})
            if row is None:
                row = WorkspaceRecord(id=SEEDED_LAYOUT['id'], kind='setup_layouts',
                                      group_id=payload.group_id, ticket_id=None,
                                      author_id=user.id, data=data, created_at=now, updated_at=now)
                db.add(row)
                db.flush()
            else:
                row.data = data
                row.updated_at = now
                row.version += 1
            chain_audit(db, row, user, 'setup.layout_updated', {'kind': 'setup_layouts'})
            return {'id': row.id, 'kind': row.kind, 'group_id': row.group_id,
                    'data': row.data, 'version': row.version, 'deleted': False}
        return update_named(db, 'setup_layouts', layout_id, payload.group_id, user,
                            payload.model_dump(exclude={'group_id'}), 'setup.layout_updated')


@router.post('/layouts/{layout_id}/delete', dependencies=[Depends(mutation)])
def delete_layout(layout_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    if layout_id == SEEDED_LAYOUT['id']:
        raise HTTPException(409, 'The default layout cannot be deleted. Deactivate it instead.')
    with request.app.state.sessions.begin() as db:
        rules = [r for r in list_kind(db, 'setup_layout_rules', group_id)
                 if (r['data'] or {}).get('layout_id') == layout_id]
        if rules:
            raise HTTPException(409, 'This layout still has layout rules. Delete them first.')
        return soft_delete(db, 'setup_layouts', layout_id, group_id, user, 'setup.layout_deleted')


@router.get('/fields')
def list_fields(request: Request, group_id: int = Query(gt=0),
                module: str = Query(default=''),
                q: str = Query(default='', max_length=100),
                field_type: str = Query(default=''), user=Depends(identity)):
    """Fields List: Zoho's 21 seeded ticket fields plus custom fields.

    Columns: Field Name / Data Type / API Name / Associated Department.
    ``q`` searches names, labels and API names; ``field_type`` filters
    (the dependency pickers use it to offer pick-list fields only).
    """
    user.group(group_id)
    if module and module not in FIELD_MODULES:
        raise HTTPException(422, 'module must be ticket, contact, account, task or article.')
    if field_type and field_type not in FIELD_TYPES:
        raise HTTPException(422, 'Unknown field type.')
    with request.app.state.sessions() as db:
        stored = list_kind(db, 'setup_fields', group_id)
    items = [{'id': f['id'], 'kind': 'setup_fields', 'group_id': group_id,
              'data': {**f, 'api_name': f['api_name']}, 'version': 1, 'deleted': False}
             for f in SEEDED_FIELDS]
    items += [{**item, 'data': {**(item['data'] or {}),
                                'api_name': (item['data'] or {}).get('name'),
                                'department': 'Support'}}
              for item in stored]
    if module:
        items = [i for i in items if (i['data'] or {}).get('module') == module or i['id'] in SEEDED_FIELD_IDS and module == 'ticket']
    if field_type:
        items = [i for i in items if (i['data'] or {}).get('field_type') == field_type]
    if q:
        needle = q.strip().casefold()
        items = [i for i in items
                 if needle in str((i['data'] or {}).get('name', '')).casefold()
                 or needle in str((i['data'] or {}).get('label', '')).casefold()
                 or needle in str((i['data'] or {}).get('api_name', '')).casefold()]
    return {'items': items, 'seeded_count': len(SEEDED_FIELDS)}


@router.get('/fields/limits')
def field_limits(request: Request, group_id: int = Query(gt=0),
                 module: str = Query(default='ticket'), user=Depends(identity)):
    """Custom Fields Left, per limit bucket (supplement)."""
    user.group(group_id)
    if module not in FIELD_MODULES:
        raise HTTPException(422, 'Unknown module.')
    with request.app.state.sessions() as db:
        stored = [i for i in list_kind(db, 'setup_fields', group_id)
                  if (i['data'] or {}).get('module') == module]
    used: dict[str, int] = {}
    for item in stored:
        bucket = FIELD_LIMIT_BUCKETS.get((item['data'] or {}).get('field_type', ''))
        if bucket:
            used[bucket] = used.get(bucket, 0) + 1
    return {'module': module,
            'limits': [{'bucket': bucket, 'limit': limit, 'used': used.get(bucket, 0),
                        'left': limit - used.get(bucket, 0)}
                       for bucket, limit in FIELD_LIMITS.items()]}


@router.post('/fields', status_code=201, dependencies=[Depends(mutation)])
def create_field(payload: FieldPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    if payload.field_type in CHOICE_TYPES and not payload.options:
        raise HTTPException(422, 'Choice fields need at least one option.')
    if payload.field_type not in CHOICE_TYPES and payload.options:
        raise HTTPException(422, 'Options only apply to pick-list and multi-select fields.')
    if payload.field_type == 'formula' and not payload.default_value:
        raise HTTPException(422, 'A formula field needs its formula in default_value.')
    with request.app.state.sessions.begin() as db:
        _check_field_limit(db, payload.group_id, payload.module, payload.field_type)
        data = payload.model_dump(exclude={'group_id'})
        data['api_name'] = 'cf_' + ''.join(c if c.isalnum() else '_' for c in payload.name.strip().casefold())
        return create_named(db, 'setup_fields', payload.group_id, user, payload.name,
                            data, 'setup.field_created')


@router.put('/fields/{field_id}', dependencies=[Depends(mutation)])
def update_field(field_id: str, payload: FieldPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    if payload.field_type in CHOICE_TYPES and not payload.options:
        raise HTTPException(422, 'Choice fields need at least one option.')
    with request.app.state.sessions.begin() as db:
        data = payload.model_dump(exclude={'group_id'})
        data['api_name'] = 'cf_' + ''.join(c if c.isalnum() else '_' for c in payload.name.strip().casefold())
        return update_named(db, 'setup_fields', field_id, payload.group_id, user,
                            data, 'setup.field_updated')


@router.post('/fields/{field_id}/delete', dependencies=[Depends(mutation)])
def delete_field(field_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        for kind in ('setup_layout_rules', 'setup_validation_rules', 'setup_field_dependencies'):
            refs = [r for r in list_kind(db, kind, group_id)
                    if field_id in {str(v) for v in (r['data'] or {}).values() if isinstance(v, str)}]
            if refs:
                raise HTTPException(409, 'This field is used by a rule or dependency. Remove those first.')
        return soft_delete(db, 'setup_fields', field_id, group_id, user, 'setup.field_deleted')


@router.get('/layout-rules')
def list_layout_rules(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        return {'items': list_kind(db, 'setup_layout_rules', group_id)}


@router.post('/layout-rules', status_code=201, dependencies=[Depends(mutation)])
def create_layout_rule(payload: LayoutRulePayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        layout = db.get(WorkspaceRecord, payload.layout_id)
        if payload.layout_id != SEEDED_LAYOUT['id'] and (
                layout is None or layout.kind != 'setup_layouts' or layout.group_id != payload.group_id):
            raise HTTPException(422, 'The layout does not exist in this group.')
        _check_field_ref(db, payload.group_id, payload.condition_field, 'condition field')
        _check_field_ref(db, payload.group_id, payload.target_field, 'target field')
        if payload.secondary_condition:
            for key in ('field', 'operator', 'value'):
                if key not in payload.secondary_condition:
                    raise HTTPException(422, 'A secondary condition needs field, operator and value.')
            _check_field_ref(db, payload.group_id, payload.secondary_condition['field'], 'secondary condition field')
        data = payload.model_dump(exclude={'group_id'})
        # Zoho's actions are Show Fields / Show Sections / Set Mandatory
        # Fields; Priyo's older show/require spellings map onto them.
        data['action'] = {'show': 'show_fields', 'require': 'set_mandatory'}.get(data['action'], data['action'])
        return create_named(db, 'setup_layout_rules', payload.group_id, user, payload.name,
                            data, 'setup.layout_rule_created')


@router.post('/layout-rules/{rule_id}/delete', dependencies=[Depends(mutation)])
def delete_layout_rule(rule_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return soft_delete(db, 'setup_layout_rules', rule_id, group_id, user, 'setup.layout_rule_deleted')


@router.get('/validation-rules')
def list_validation_rules(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    """Rules listed BY FIELD NAME, not by a rule name (supplement).

    ``by_field`` groups rule ids under each field id; every item also
    carries its ``field_name``.
    """
    user.group(group_id)
    with request.app.state.sessions() as db:
        items = list_kind(db, 'setup_validation_rules', group_id)
        for item in items:
            resolved = _resolve_field(db, group_id, (item['data'] or {}).get('field_id', ''))
            item['field_name'] = (resolved[1].get('label') if resolved else (item['data'] or {}).get('field_id', ''))
    by_field: dict[str, list] = {}
    for item in items:
        by_field.setdefault((item['data'] or {}).get('field_id', ''), []).append(item['id'])
    return {'items': items, 'by_field': by_field}


@router.post('/validation-rules', status_code=201, dependencies=[Depends(mutation)])
def create_validation_rule(payload: ValidationRulePayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    if payload.rule_type == 'regex':
        import re
        try:
            re.compile(payload.expression)
        except re.error:
            raise HTTPException(422, 'The regex expression is not valid.')
    with request.app.state.sessions.begin() as db:
        resolved = _resolve_field(db, payload.group_id, payload.field_id)
        if resolved is None:
            raise HTTPException(422, 'The field does not exist in this group.')
        data = payload.model_dump(exclude={'group_id'})
        if not data['name']:
            data['name'] = resolved[1].get('label') or resolved[1].get('name') or payload.field_id
        # Rules are identified by field, not by name — several rules may
        # share a field, so ids are random, not name-derived.
        return create_named(db, 'setup_validation_rules', payload.group_id, user, data['name'],
                            data, 'setup.validation_rule_created', unique_name=False)


@router.post('/validation-rules/{rule_id}/delete', dependencies=[Depends(mutation)])
def delete_validation_rule(rule_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return soft_delete(db, 'setup_validation_rules', rule_id, group_id, user, 'setup.validation_rule_deleted')


@router.get('/field-dependencies')
def list_field_dependencies(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    """Dependencies, with Zoho's existing Category -> Sub Category seeded."""
    user.group(group_id)
    with request.app.state.sessions() as db:
        items = list_kind(db, 'setup_field_dependencies', group_id)
    if not any(item['id'] == SEEDED_DEPENDENCIES[0]['id'] for item in items):
        items = [{'id': SEEDED_DEPENDENCIES[0]['id'], 'kind': 'setup_field_dependencies',
                  'group_id': group_id, 'data': dict(SEEDED_DEPENDENCIES[0]),
                  'version': 1, 'deleted': False}] + items
    return {'items': items}


@router.post('/field-dependencies', status_code=201, dependencies=[Depends(mutation)])
def create_field_dependency(payload: FieldDependencyPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    if payload.controlling_field_id == payload.controlled_field_id:
        raise HTTPException(422, 'A field cannot depend on itself.')
    with request.app.state.sessions.begin() as db:
        controlling = _resolve_field(db, payload.group_id, payload.controlling_field_id)
        controlled = _resolve_field(db, payload.group_id, payload.controlled_field_id)
        if controlling is None or controlled is None:
            raise HTTPException(422, 'Both fields must exist in this group.')
        # Parent/child pickers only offer pick-list fields (supplement):
        # Category -> Sub Category, Priority -> Classifications.
        for label, resolved in (('controlling', controlling), ('controlled', controlled)):
            if resolved[1].get('field_type') not in PICKLIST_TYPES:
                raise HTTPException(422, f'The {label} field must be a pick-list field.')
        return create_named(db, 'setup_field_dependencies', payload.group_id, user,
                            f"{payload.controlling_field_id}->{payload.controlled_field_id}",
                            payload.model_dump(exclude={'group_id'}), 'setup.field_dependency_created')


@router.post('/field-dependencies/{dep_id}/delete', dependencies=[Depends(mutation)])
def delete_field_dependency(dep_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return soft_delete(db, 'setup_field_dependencies', dep_id, group_id, user, 'setup.field_dependency_deleted')


@router.get('/field-permissions')
def get_field_permissions(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        saved = get_singleton(db, 'setup_field_permissions', group_id)
    return saved['data'] if saved else {'permissions': {}}


class FieldPermissionsPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    permissions: dict = Field(default_factory=dict)


@router.put('/field-permissions', dependencies=[Depends(mutation)])
def put_field_permissions(payload: FieldPermissionsPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    permissions = payload.permissions or {}
    normalised: dict = {}
    for field_id, by_profile in permissions.items():
        if not isinstance(by_profile, dict):
            raise HTTPException(422, 'Field permissions map field ids to profile visibility.')
        normalised[field_id] = {}
        for profile, level in by_profile.items():
            level = PERMISSION_ALIASES.get(level, level)
            if level not in PERMISSION_LEVELS:
                raise HTTPException(422, 'Permission level must be Read & Write, Read Only or Don\'t show.')
            normalised[field_id][profile] = level
    permissions = normalised
    with request.app.state.sessions.begin() as db:
        saved = put_singleton(db, 'setup_field_permissions', payload.group_id, user,
                              {'permissions': permissions, 'levels': PERMISSION_LEVELS},
                              'setup.field_permissions_updated')
    return saved['data']


@router.get('/search-fields')
def get_search_fields(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    """'All Fields' (every field searchable) vs 'Specific Fields'.

    Zoho shows 29 field checkboxes; Priyo's count is the 21 seeded
    fields plus custom fields for the module.
    """
    user.group(group_id)
    with request.app.state.sessions() as db:
        saved = get_singleton(db, 'setup_search_fields', group_id)
        stored = list_kind(db, 'setup_fields', group_id)
    all_fields = [f['id'] for f in SEEDED_FIELDS] + [i['id'] for i in stored]
    data = saved['data'] if saved else {'mode': 'all', 'fields': {}}
    return {**data, 'all_fields': all_fields, 'all_fields_count': len(all_fields)}


class SearchFieldsPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    mode: str = Field(default='all', pattern='^(all|specific)$')
    fields: dict = Field(default_factory=dict)


@router.put('/search-fields', dependencies=[Depends(mutation)])
def put_search_fields(payload: SearchFieldsPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    fields = payload.fields or {}
    for module, names in fields.items():
        if module not in FIELD_MODULES or not isinstance(names, list) or len(names) > 50:
            raise HTTPException(422, 'Search fields map a module to at most 50 field names.')
    with request.app.state.sessions.begin() as db:
        saved = put_singleton(db, 'setup_search_fields', payload.group_id, user,
                              {'mode': payload.mode, 'fields': fields}, 'setup.search_fields_updated')
    return saved['data']


@router.get('/ticket-status')
def list_ticket_status(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    """Custom ticket-status labels mapped onto native Zammad states.

    Native states stay authoritative; these labels are display names a
    group prefers, plus which native state each maps to.
    """
    user.group(group_id)
    with request.app.state.sessions() as db:
        saved = get_singleton(db, 'setup_ticket_status', group_id)
    return saved['data'] if saved else {
        'statuses': [dict(status) for status in DEFAULT_TICKET_STATUSES],
        'fallback_note': TICKET_STATUS_FALLBACK, 'native_owned': True}


class TicketStatusPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    statuses: list[dict] = Field(default_factory=list)


@router.put('/ticket-status', dependencies=[Depends(mutation)])
def put_ticket_status(payload: TicketStatusPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    statuses = payload.statuses or []
    if len(statuses) > 20:
        raise HTTPException(422, 'At most 20 ticket statuses.')
    for status in statuses:
        if not status.get('label') or status.get('native_state') not in ('new', 'open', 'pending reminder', 'pending close', 'closed'):
            raise HTTPException(422, 'Each status needs a label and a native state (new, open, pending reminder, pending close, closed).')
        if status.get('state_group') not in ('OPEN', 'ON HOLD', 'CLOSED', None):
            raise HTTPException(422, 'state_group must be OPEN, ON HOLD or CLOSED.')
    if sum(1 for status in statuses if status.get('default')) != 1:
        raise HTTPException(422, 'Exactly one ticket status must be the default.')
    with request.app.state.sessions.begin() as db:
        saved = put_singleton(db, 'setup_ticket_status', payload.group_id, user,
                              {'statuses': statuses, 'fallback_note': TICKET_STATUS_FALLBACK,
                               'native_owned': True}, 'setup.ticket_status_updated')
    return saved['data']


# --- General settings -------------------------------------------------------

@router.get('/general')
def get_general(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        saved = get_singleton(db, 'setup_general', group_id)
    return saved['data'] if saved else {
        'timezone': 'Asia/Dhaka', 'date_format': 'DD MMM YYYY', 'time_format': '12h',
        'default_language': 'en', 'ticket_number_prefix': 'PRIYO', 'default_group_id': 0,
        'week_start': 'sun', 'auto_close_days': 0}


@router.put('/general', dependencies=[Depends(mutation)])
def put_general(payload: GeneralPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    valid_iana_timezone(payload.timezone)
    with request.app.state.sessions.begin() as db:
        saved = put_singleton(db, 'setup_general', payload.group_id, user,
                              payload.model_dump(exclude={'group_id'}), 'setup.general_updated')
    return saved['data']


# --- Notification rules -----------------------------------------------------

@router.get('/notification-rules')
def list_notification_rules(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        return {'items': list_kind(db, 'setup_notification_rules', group_id)}


@router.post('/notification-rules', status_code=201, dependencies=[Depends(mutation)])
def create_notification_rule(payload: NotificationRulePayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        if payload.template_id:
            template = db.get(WorkspaceRecord, payload.template_id)
            if template is None or template.kind != 'setup_email_templates' or template.group_id != payload.group_id:
                raise HTTPException(422, 'The email template does not exist in this group.')
        return create_named(db, 'setup_notification_rules', payload.group_id, user, payload.name,
                            payload.model_dump(exclude={'group_id'}), 'setup.notification_rule_created')


@router.post('/notification-rules/{rule_id}/delete', dependencies=[Depends(mutation)])
def delete_notification_rule(rule_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return soft_delete(db, 'setup_notification_rules', rule_id, group_id, user, 'setup.notification_rule_deleted')


# --- Languages --------------------------------------------------------------

@router.get('/languages')
def list_languages(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        saved = get_singleton(db, 'setup_languages', group_id)
    settings = saved['data'] if saved else {'enabled': ['en', 'bn'], 'default': 'en'}
    return {'languages': [{**lang, 'enabled': lang['code'] in settings['enabled']}
                          for lang in LANGUAGES],
            'default': settings['default']}


class LanguagesPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    enabled: list[str] = Field(default_factory=lambda: ['en'])
    default: str = Field(default='en', pattern='^(en|bn)$')


@router.put('/languages', dependencies=[Depends(mutation)])
def put_languages(payload: LanguagesPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    enabled = payload.enabled or ['en']
    if payload.default not in enabled or any(code not in ('en', 'bn') for code in enabled):
        raise HTTPException(422, 'Languages are en and bn; the default must be enabled.')
    with request.app.state.sessions.begin() as db:
        saved = put_singleton(db, 'setup_languages', payload.group_id, user,
                              {'enabled': enabled, 'default': payload.default}, 'setup.languages_updated')
    return saved['data']


# --- Skills -----------------------------------------------------------------

@router.get('/skills')
def list_skills(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        return {'items': list_kind(db, 'setup_skills', group_id)}


@router.post('/skills', status_code=201, dependencies=[Depends(mutation)])
def create_skill(payload: SkillPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return create_named(db, 'setup_skills', payload.group_id, user, payload.name,
                            payload.model_dump(exclude={'group_id'}), 'setup.skill_created')


@router.put('/skills/{skill_id}', dependencies=[Depends(mutation)])
def update_skill(skill_id: str, payload: SkillPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return update_named(db, 'setup_skills', skill_id, payload.group_id, user,
                            payload.model_dump(exclude={'group_id'}), 'setup.skill_updated')


@router.post('/skills/{skill_id}/delete', dependencies=[Depends(mutation)])
def delete_skill(skill_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return soft_delete(db, 'setup_skills', skill_id, group_id, user, 'setup.skill_deleted')


class SkillAssignPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    agent_id: int = Field(gt=0, strict=True)


@router.post('/skills/{skill_id}/assign', dependencies=[Depends(mutation)])
def assign_skill(skill_id: str, payload: SkillAssignPayload, request: Request, user=Depends(manager)):
    """Record that an agent has a skill (routing input — see sla_routing).

    The agent id is verified against the native directory first.
    """
    group_id = payload.group_id
    agent_id = payload.agent_id
    user.group(group_id, write=True)
    response = user.client.get(f'/api/v1/users/{agent_id}')
    if response.status_code != 200 or not response.json().get('active'):
        raise HTTPException(422, 'Agent not found in the native directory.')
    with request.app.state.sessions.begin() as db:
        skill = get_named(db, 'setup_skills', skill_id, group_id, user)
        data = dict(skill.data or {})
        agents = sorted({*data.get('agent_ids', []), agent_id})
        data['agent_ids'] = agents
        return update_named(db, 'setup_skills', skill_id, group_id, user, data, 'setup.skill_assigned')


# --- Time-tracking admin ----------------------------------------------------

@router.get('/time-tracking')
def get_time_tracking(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        saved = get_singleton(db, 'setup_time_tracking', group_id)
    return saved['data'] if saved else {'billable_default': False, 'rounding_minutes': 15, 'cost_rates': []}


@router.put('/time-tracking', dependencies=[Depends(mutation)])
def put_time_tracking(payload: TimeTrackingPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    if payload.rounding_minutes not in (1, 5, 15, 30, 60):
        raise HTTPException(422, 'Rounding must be 1, 5, 15, 30 or 60 minutes.')
    for rate in payload.cost_rates:
        if rate.get('rate_per_hour') is None or float(rate['rate_per_hour']) < 0:
            raise HTTPException(422, 'Each cost rate needs a rate_per_hour of 0 or more.')
        if rate.get('currency', 'BDT') not in ('BDT', 'USD'):
            raise HTTPException(422, 'Cost-rate currency is BDT or USD.')
    with request.app.state.sessions.begin() as db:
        saved = put_singleton(db, 'setup_time_tracking', payload.group_id, user,
                              payload.model_dump(exclude={'group_id'}), 'setup.time_tracking_updated')
    return saved['data']


# --- Email templates ---------------------------------------------------------

@router.get('/email-templates')
def list_email_templates(request: Request, group_id: int = Query(gt=0),
                         audience: str = Query(default=''), user=Depends(identity)):
    user.group(group_id)
    if audience and audience not in ('agent', 'contact', 'team', 'secondary'):
        raise HTTPException(422, 'audience must be agent, contact, team or secondary.')
    with request.app.state.sessions() as db:
        items = list_kind(db, 'setup_email_templates', group_id)
    if audience:
        items = [i for i in items if (i['data'] or {}).get('audience') == audience]
    return {'items': items, 'variables': sorted(TEMPLATE_VARIABLES)}


@router.post('/email-templates', status_code=201, dependencies=[Depends(mutation)])
def create_email_template(payload: EmailTemplatePayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    _check_variables(payload.subject)
    _check_variables(payload.body)
    with request.app.state.sessions.begin() as db:
        return create_named(db, 'setup_email_templates', payload.group_id, user, payload.name,
                            payload.model_dump(exclude={'group_id'}), 'setup.email_template_created')


@router.put('/email-templates/{template_id}', dependencies=[Depends(mutation)])
def update_email_template(template_id: str, payload: EmailTemplatePayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    _check_variables(payload.subject)
    _check_variables(payload.body)
    with request.app.state.sessions.begin() as db:
        return update_named(db, 'setup_email_templates', template_id, payload.group_id, user,
                            payload.model_dump(exclude={'group_id'}), 'setup.email_template_updated')


@router.post('/email-templates/{template_id}/delete', dependencies=[Depends(mutation)])
def delete_email_template(template_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        in_use = [r for r in list_kind(db, 'setup_notification_rules', group_id)
                  if (r['data'] or {}).get('template_id') == template_id]
        if in_use:
            raise HTTPException(409, 'This template is used by a notification rule. Remove the rule first.')
        return soft_delete(db, 'setup_email_templates', template_id, group_id, user, 'setup.email_template_deleted')


# --- Ticket templates --------------------------------------------------------

@router.get('/ticket-templates')
def list_ticket_templates(request: Request, group_id: int = Query(gt=0), user=Depends(identity)):
    user.group(group_id)
    with request.app.state.sessions() as db:
        return {'items': list_kind(db, 'setup_ticket_templates', group_id)}


@router.post('/ticket-templates', status_code=201, dependencies=[Depends(mutation)])
def create_ticket_template(payload: TicketTemplatePayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    _check_prefilled(payload.prefilled)
    with request.app.state.sessions.begin() as db:
        return create_named(db, 'setup_ticket_templates', payload.group_id, user, payload.name,
                            payload.model_dump(exclude={'group_id'}), 'setup.ticket_template_created')


@router.put('/ticket-templates/{template_id}', dependencies=[Depends(mutation)])
def update_ticket_template(template_id: str, payload: TicketTemplatePayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    _check_prefilled(payload.prefilled)
    with request.app.state.sessions.begin() as db:
        return update_named(db, 'setup_ticket_templates', template_id, payload.group_id, user,
                            payload.model_dump(exclude={'group_id'}), 'setup.ticket_template_updated')


@router.post('/ticket-templates/{template_id}/delete', dependencies=[Depends(mutation)])
def delete_ticket_template(template_id: str, request: Request, group_id: int = Query(gt=0), user=Depends(manager)):
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        return soft_delete(db, 'setup_ticket_templates', template_id, group_id, user, 'setup.ticket_template_deleted')


def _check_prefilled(prefilled):
    allowed = {'title', 'priority_id', 'state_id', 'group_id', 'tags', 'note', 'customer_id'}
    for key in prefilled:
        if key not in allowed:
            raise HTTPException(422, f'Prefilled field "{key}" is not supported. Allowed: {", ".join(sorted(allowed))}.')
