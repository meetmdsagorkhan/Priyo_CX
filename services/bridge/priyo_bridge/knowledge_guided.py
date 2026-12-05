"""Guided Conversations: zero-code self-service flows for customers.

Increment 21 (Zoho rebuild). Zoho's Guided Conversations is a
zero-code flow builder with a template gallery (Account / Order /
Subscription Management) that walks a customer through a task and
ends in a knowledge article or a ticket. Priyo's version is its own
design and wording — the flow *shape* (steps, choices, templates) is
the capability; nothing of Zoho's UI, copy or layout is reproduced.

A flow is a directed graph of steps:

* ``message`` — show text, then continue to ``next``.
* ``question`` — show text with 1-8 choices; each choice names the
  next step.
* ``kb_search`` — run a keyword search over native knowledge articles
  and show the matches, then continue to ``next``.
* ``create_ticket`` — return a prefilled ticket (subject/body with
  ``{step_id}`` placeholders filled from the visitor's earlier
  answers). The flow never creates a ticket by itself: the visitor
  (or the widget) submits the prefill through the existing
  ``POST /desk/tickets`` endpoint, so ticket creation keeps its
  normal permission and duplicate checks.
* ``end`` — a final step; the run completes.

Graph rules are validated on write (unique step ids, every edge
points at a known step, no loops, every step reachable from the
first step) — the same discipline as the internal Guides model,
implemented here so this module does not touch ``domain.py``.

Runs snapshot the flow's steps at start, so editing a published flow
never rewrites a conversation already in progress.

Record kinds (``WorkspaceRecord``, no schema change):

* ``guided_flows`` — the flow definition, group-scoped.
* ``guided_runs`` — one visitor run, with its step snapshot and the
  answers given so far.
"""
import secrets

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, model_validator
from sqlalchemy import select

from .db import WorkspaceAudit, WorkspaceRecord, utcnow
from .domain import StrictModel
from .inbox import knowledge_assets, knowledge_rows
from .native import identity, manager, mutation
from .workspace import timestamp

router = APIRouter(prefix='/cx/desk/knowledge/guided')

STEP_KINDS = ('message', 'question', 'kb_search', 'create_ticket', 'end')
MAX_STEPS = 40
MAX_FLOWS = 200


class GuidedOption(StrictModel):
    label: str = Field(min_length=1, max_length=160)
    next: str | None = Field(default=None, max_length=40)


class GuidedStep(StrictModel):
    id: str = Field(pattern=r'^[a-z][a-z0-9_]{0,39}$')
    kind: str = Field(pattern='^(message|question|kb_search|create_ticket|end)$')
    title: str = Field(min_length=1, max_length=240)
    text: str = Field(min_length=1, max_length=8000)
    options: list[GuidedOption] = Field(default_factory=list, max_length=8)
    kb_query: str = Field(default='', max_length=200)
    ticket_subject: str = Field(default='', max_length=240)
    ticket_body: str = Field(default='', max_length=8000)
    next: str | None = Field(default=None, max_length=40)


class GuidedFlowPayload(StrictModel):
    group_id: int = Field(gt=0, strict=True)
    title: str = Field(min_length=3, max_length=240)
    description: str = Field(default='', max_length=2000)
    steps: list[GuidedStep] = Field(min_length=1, max_length=MAX_STEPS)

    @model_validator(mode='after')
    def _graph(self):
        _validate_steps(self.steps)
        return self


class GuidedFlowPatch(StrictModel):
    title: str | None = Field(default=None, min_length=3, max_length=240)
    description: str | None = Field(default=None, max_length=2000)
    steps: list[GuidedStep] | None = Field(default=None, max_length=MAX_STEPS)

    @model_validator(mode='after')
    def _graph(self):
        if self.steps is not None:
            _validate_steps(self.steps)
        return self


def _validate_steps(steps):
    ids = {step.id for step in steps}
    if len(ids) != len(steps):
        raise ValueError('Step IDs must be unique.')
    edges: dict[str, list[str | None]] = {}
    for step in steps:
        if step.kind == 'end':
            if step.options or step.next is not None:
                raise ValueError('A final step cannot have choices or a next step.')
        elif step.kind == 'question':
            if not step.options or step.next is not None:
                raise ValueError('A question step needs 1-8 choices and no next step.')
            if len({option.label for option in step.options}) != len(step.options):
                raise ValueError('Choice labels must be unique within each step.')
        else:
            if step.options or step.next is None:
                raise ValueError('A continuing step needs a next step and no choices.')
        if step.kind == 'kb_search' and not step.kb_query.strip():
            raise ValueError('A knowledge-search step needs a search phrase.')
        if step.kind == 'create_ticket' and not step.ticket_subject.strip():
            raise ValueError('A ticket step needs a ticket subject.')
        targets = ([option.next for option in step.options] if step.kind == 'question'
                   else ([step.next] if step.next is not None else []))
        if any(target not in ids for target in targets):
            raise ValueError('Every choice must point to a known step.')
        edges[step.id] = targets
    seen, active = set(), set()

    def walk(step_id):
        if step_id in active:
            raise ValueError('Flow steps cannot form a loop.')
        if step_id in seen:
            return
        active.add(step_id)
        for target in edges[step_id]:
            walk(target)
        active.remove(step_id)
        seen.add(step_id)

    walk(steps[0].id)
    if seen != ids:
        raise ValueError('Every step must be reachable from the first step.')


# --------------------------------------------------------------------------
# Built-in templates (Priyo wording; the categories mirror the audit's
# gallery — Account / Order / Subscription Management — because those
# are the tasks customers actually ask about. The audit records 10
# templates as 3 + 3 + 3, which sums to 9; the tenth here is a
# "Find help fast" starter so the gallery is complete at 10.)
# --------------------------------------------------------------------------

def _step(step_id, kind, title, text, **extra):
    row = {'id': step_id, 'kind': kind, 'title': title, 'text': text}
    row.update(extra)
    return row


TEMPLATES = {
    'account-reset-password': {
        'category': 'Account Management',
        'title': 'Reset your password',
        'description': 'Walk a customer through signing back in after a forgotten password.',
        'steps': [
            _step('start', 'question', 'Signing in',
                  'What happens when you try to sign in?',
                  options=[{'label': 'I forgot my password', 'next': 'reset'},
                           {'label': 'I never received the reset email', 'next': 'email'},
                           {'label': 'Something else', 'next': 'ticket'}]),
            _step('reset', 'kb_search', 'Reset your password',
                  'Here is how to reset your password. If the steps do not work, tell us below.',
                  kb_query='reset password sign in', next='done'),
            _step('email', 'message', 'Check your inbox',
                  'Reset emails usually arrive within a few minutes. Check spam and promotions, '
                  'then try again from the sign-in page. If it still does not arrive, raise a ticket.',
                  next='ticket'),
            _step('ticket', 'create_ticket', 'Raise a ticket',
                  'We will help you get back in. Your answers above are attached to the ticket.',
                  ticket_subject='Cannot sign in: {start}',
                  ticket_body='The customer could not sign in. Their answer: {start}.',
                  next='done'),
            _step('done', 'end', 'Done', 'Thanks — you can close this conversation now.'),
        ],
    },
    'account-update-details': {
        'category': 'Account Management',
        'title': 'Update your contact details',
        'description': 'Help a customer change the email or phone number on their account.',
        'steps': [
            _step('start', 'question', 'What needs updating?',
                  'Which detail do you want to change?',
                  options=[{'label': 'Email address', 'next': 'email'},
                           {'label': 'Phone number', 'next': 'phone'}]),
            _step('email', 'kb_search', 'Change your email address',
                  'Here is how to change the email address on your account.',
                  kb_query='change email address account', next='done'),
            _step('phone', 'kb_search', 'Change your phone number',
                  'Here is how to change the phone number on your account.',
                  kb_query='change phone number account', next='done'),
            _step('done', 'end', 'Done', 'Your details are updated. Anything else we can help with?'),
        ],
    },
    'account-close': {
        'category': 'Account Management',
        'title': 'Close your account',
        'description': 'Confirm what closing means, then collect the request as a ticket.',
        'steps': [
            _step('start', 'question', 'Close your account?',
                  'Closing removes your profile and stops future messages. Are you sure?',
                  options=[{'label': 'Yes, close it', 'next': 'ticket'},
                           {'label': 'No, keep my account', 'next': 'done'}]),
            _step('ticket', 'create_ticket', 'Request account closure',
                  'Tell us anything we should know before closing the account.',
                  ticket_subject='Account closure request',
                  ticket_body='The customer asked to close their account.',
                  next='done'),
            _step('done', 'end', 'Done', 'Your account stays open. We are here if you change your mind.'),
        ],
    },
    'order-track': {
        'category': 'Order Management',
        'title': 'Track your order',
        'description': 'Point a customer at order tracking, then offer a ticket if it is stuck.',
        'steps': [
            _step('start', 'kb_search', 'Track your order',
                  'Here is where to find your order status and delivery estimate.',
                  kb_query='track order delivery status', next='stuck'),
            _step('stuck', 'question', 'Is your order moving?',
                  'Does the tracking look right to you?',
                  options=[{'label': 'Yes, all good', 'next': 'done'},
                           {'label': 'No, it looks stuck', 'next': 'ticket'}]),
            _step('ticket', 'create_ticket', 'Ask about a delivery',
                  'We will check the delivery with you. Add your order number to the ticket.',
                  ticket_subject='Delivery looks stuck',
                  ticket_body='The customer says their order tracking looks stuck.',
                  next='done'),
            _step('done', 'end', 'Done', 'Glad that helped — safe delivery!'),
        ],
    },
    'order-return': {
        'category': 'Order Management',
        'title': 'Return an order',
        'description': 'Explain the return steps, then collect the return as a ticket.',
        'steps': [
            _step('start', 'kb_search', 'How returns work',
                  'Here is how to return an order and how refunds are handled.',
                  kb_query='return order refund', next='ticket'),
            _step('ticket', 'create_ticket', 'Start a return',
                  'We will confirm the return with you. Add your order number to the ticket.',
                  ticket_subject='Return request',
                  ticket_body='The customer wants to return an order.',
                  next='done'),
            _step('done', 'end', 'Done', 'Your return request is with us. We will confirm the next steps.'),
        ],
    },
    'order-change-address': {
        'category': 'Order Management',
        'title': 'Change a delivery address',
        'description': 'Check whether the order can still be redirected, then raise a ticket.',
        'steps': [
            _step('start', 'question', 'Has your order shipped?',
                  'An address can usually be changed before dispatch.',
                  options=[{'label': 'Not yet shipped', 'next': 'ticket'},
                           {'label': 'Already shipped', 'next': 'shipped'}]),
            _step('shipped', 'message', 'Already on its way',
                  'Once an order has shipped we cannot redirect it, but we can help with '
                  'delivery or a return once it arrives.',
                  next='ticket'),
            _step('ticket', 'create_ticket', 'Change delivery address',
                  'Tell us the new address in the ticket and we will do what we can.',
                  ticket_subject='Change delivery address',
                  ticket_body='The customer wants to change the delivery address on an order.',
                  next='done'),
            _step('done', 'end', 'Done', 'Thanks — we will confirm whether the new address applies.'),
        ],
    },
    'subscription-change-plan': {
        'category': 'Subscription Management',
        'title': 'Change your plan',
        'description': 'Explain plan changes, then collect the change as a ticket.',
        'steps': [
            _step('start', 'kb_search', 'Plans and billing',
                  'Here is how plans differ and when a change takes effect.',
                  kb_query='change plan subscription billing', next='ticket'),
            _step('ticket', 'create_ticket', 'Change my plan',
                  'Tell us which plan you want and we will apply the change.',
                  ticket_subject='Plan change request',
                  ticket_body='The customer wants to change their subscription plan.',
                  next='done'),
            _step('done', 'end', 'Done', 'Your plan change is with us. We will confirm once it applies.'),
        ],
    },
    'subscription-cancel': {
        'category': 'Subscription Management',
        'title': 'Cancel your subscription',
        'description': 'Confirm the consequences of cancelling, then collect the request.',
        'steps': [
            _step('start', 'question', 'Cancel your subscription?',
                  'Cancelling stops renewal at the end of the current period. Are you sure?',
                  options=[{'label': 'Yes, cancel it', 'next': 'ticket'},
                           {'label': 'No, keep it', 'next': 'done'}]),
            _step('ticket', 'create_ticket', 'Cancel my subscription',
                  'Tell us the reason if you like — it helps us improve.',
                  ticket_subject='Subscription cancellation',
                  ticket_body='The customer asked to cancel their subscription.',
                  next='done'),
            _step('done', 'end', 'Done', 'Your subscription stays active. Thanks for staying with us.'),
        ],
    },
    'subscription-payment': {
        'category': 'Subscription Management',
        'title': 'Update your payment method',
        'description': 'Point at the payment settings, then offer a ticket if payment fails.',
        'steps': [
            _step('start', 'kb_search', 'Payment methods',
                  'Here is how to update the card or payment method on your subscription.',
                  kb_query='update payment method card subscription', next='failed'),
            _step('failed', 'question', 'Did the payment go through?',
                  'Is your subscription active again?',
                  options=[{'label': 'Yes, it worked', 'next': 'done'},
                           {'label': 'No, it still fails', 'next': 'ticket'}]),
            _step('ticket', 'create_ticket', 'Payment keeps failing',
                  'We will check the payment with you. Never share full card numbers in a ticket.',
                  ticket_subject='Subscription payment failing',
                  ticket_body='The customer updated their payment method but the payment still fails.',
                  next='done'),
            _step('done', 'end', 'Done', 'Glad that worked — your subscription is up to date.'),
        ],
    },
    'getting-started-find-help': {
        'category': 'Getting Started',
        'title': 'Find help fast',
        'description': 'A starter flow: search the knowledge base, then raise a ticket if needed.',
        'steps': [
            _step('start', 'question', 'What do you need help with?',
                  'Pick the closest topic and we will find the right help.',
                  options=[{'label': 'My account', 'next': 'account'},
                           {'label': 'An order', 'next': 'order'},
                           {'label': 'My subscription', 'next': 'subscription'},
                           {'label': 'Something else', 'next': 'ticket'}]),
            _step('account', 'kb_search', 'Account help',
                  'Here are the account help articles.',
                  kb_query='account password sign in', next='done'),
            _step('order', 'kb_search', 'Order help',
                  'Here are the order help articles.',
                  kb_query='order delivery return', next='done'),
            _step('subscription', 'kb_search', 'Subscription help',
                  'Here are the subscription help articles.',
                  kb_query='subscription plan payment', next='done'),
            _step('ticket', 'create_ticket', 'Raise a ticket',
                  'Tell us what happened and we will pick it up.',
                  ticket_subject='Help needed: {start}',
                  ticket_body='The customer came through guided help and needs support. Topic: {start}.',
                  next='done'),
            _step('done', 'end', 'Done', 'Thanks — we hope that helped.'),
        ],
    },
}


def _audit(db, row, user, action, detail=None):
    db.add(WorkspaceAudit(id=secrets.token_hex(16), record_id=row.id, actor_id=user.id,
                          action=action, detail=detail or {}))


def _readable_groups(user):
    return {gid for gid, rights in user.groups.items() if {'full', 'change', 'read'}.intersection(rights)}


def flow_view(row):
    data = dict(row.data or {})
    return {
        'id': row.id, 'group_id': row.group_id, 'title': data.get('title'),
        'description': data.get('description') or '', 'steps': data.get('steps') or [],
        'status': data.get('status'), 'updated_at': timestamp(row.updated_at),
    }


def _get_flow(db, flow_id):
    row = db.get(WorkspaceRecord, flow_id)
    if row is None or row.kind != 'guided_flows':
        raise HTTPException(404, 'Guided flow not found.')
    return row


def _render_step(user, step, answers):
    """The visitor-facing shape of one step, with live data attached.

    ``kb_search`` steps carry matching articles; ``create_ticket``
    steps carry the prefilled ticket with ``{step_id}`` placeholders
    filled from answers already given."""
    rendered = {'id': step['id'], 'kind': step['kind'], 'title': step['title'], 'text': step['text']}
    if step['kind'] == 'question':
        rendered['options'] = [option['label'] for option in step.get('options') or []]
    if step['kind'] == 'kb_search':
        rendered['articles'] = _kb_results(user, step.get('kb_query') or '')
    if step['kind'] == 'create_ticket':
        rendered['ticket_prefill'] = {
            'subject': _fill(step.get('ticket_subject') or '', answers),
            'body': _fill(step.get('ticket_body') or '', answers),
        }
    return rendered


def _fill(template, answers):
    text = template
    for step_id, answer in answers.items():
        text = text.replace('{%s}' % step_id, str(answer))
    return text


def _kb_results(user, query):
    words = [word for word in query.casefold().split() if len(word) > 2]
    if not words:
        return []
    rows = knowledge_rows(knowledge_assets(user))
    scored = []
    for row in rows:
        if row['visibility'] == 'archived':
            continue
        haystack = (row['title'] + ' ' + row['category']).casefold()
        hits = sum(1 for word in words if word in haystack)
        if hits:
            scored.append((hits, row))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [{'id': row['id'], 'title': row['title'], 'category': row['category']}
            for _, row in scored[:5]]


# --------------------------------------------------------------------------
# Templates
# --------------------------------------------------------------------------

@router.get('/templates')
def list_templates(request: Request, user=Depends(identity)):
    return {'items': [
        {'key': key, 'category': value['category'], 'title': value['title'],
         'description': value['description'], 'steps': len(value['steps'])}
        for key, value in TEMPLATES.items()]}


@router.post('/templates/{key}/use', status_code=201, dependencies=[Depends(mutation)])
def use_template(key: str, payload: dict, request: Request, user=Depends(manager)):
    template = TEMPLATES.get(key)
    if template is None:
        raise HTTPException(404, 'Guided flow template not found.')
    group_id = payload.get('group_id')
    if type(group_id) is not int or group_id <= 0:
        raise HTTPException(422, 'Choose a department for the new flow.')
    user.group(group_id, write=True)
    with request.app.state.sessions.begin() as db:
        count = len(list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'guided_flows'))))
        if count >= MAX_FLOWS:
            raise HTTPException(409, 'The maximum number of guided flows already exists.')
        row = WorkspaceRecord(id=secrets.token_hex(16), kind='guided_flows',
                              group_id=group_id, ticket_id=None, author_id=user.id,
                              data={'title': template['title'], 'description': template['description'],
                                    'steps': template['steps'], 'status': 'draft'})
        db.add(row)
        db.flush()  # The audit row FK-references this record; flush it first.
        _audit(db, row, user, 'knowledge.guided_flow_created', {'template': key})
    return flow_view(row)


# --------------------------------------------------------------------------
# Flows
# --------------------------------------------------------------------------

@router.get('/flows')
def list_flows(request: Request, status: str = Query(default='', pattern='^(|draft|published|archived)$'),
               user=Depends(identity)):
    readable = _readable_groups(user)
    if not readable:
        return {'items': []}
    with request.app.state.sessions() as db:
        rows = list(db.scalars(
            select(WorkspaceRecord)
            .where(WorkspaceRecord.kind == 'guided_flows',
                   WorkspaceRecord.group_id.in_(readable))
            .order_by(WorkspaceRecord.updated_at.desc())))
    items = [flow_view(r) for r in rows]
    if status:
        items = [item for item in items if item['status'] == status]
    return {'items': items}


@router.post('/flows', status_code=201, dependencies=[Depends(mutation)])
def create_flow(payload: GuidedFlowPayload, request: Request, user=Depends(manager)):
    user.group(payload.group_id, write=True)
    with request.app.state.sessions.begin() as db:
        count = len(list(db.scalars(select(WorkspaceRecord).where(
            WorkspaceRecord.kind == 'guided_flows'))))
        if count >= MAX_FLOWS:
            raise HTTPException(409, 'The maximum number of guided flows already exists.')
        row = WorkspaceRecord(id=secrets.token_hex(16), kind='guided_flows',
                              group_id=payload.group_id, ticket_id=None, author_id=user.id,
                              data={**payload.model_dump(), 'status': 'draft'})
        db.add(row)
        db.flush()  # The audit row FK-references this record; flush it first.
        _audit(db, row, user, 'knowledge.guided_flow_created', {'title': payload.title})
    return flow_view(row)


@router.get('/flows/{flow_id}')
def get_flow(flow_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = _get_flow(db, flow_id)
        user.group(row.group_id)
    return flow_view(row)


@router.patch('/flows/{flow_id}', dependencies=[Depends(mutation)])
def update_flow(flow_id: str, payload: GuidedFlowPatch, request: Request, user=Depends(manager)):
    with request.app.state.sessions.begin() as db:
        row = _get_flow(db, flow_id)
        user.group(row.group_id, write=True)
        data = dict(row.data)
        if payload.title is not None:
            data['title'] = payload.title
        if payload.description is not None:
            data['description'] = payload.description
        if payload.steps is not None:
            data['steps'] = [step.model_dump() for step in payload.steps]
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        _audit(db, row, user, 'knowledge.guided_flow_updated', {'title': data.get('title')})
    return flow_view(row)


def _set_flow_status(flow_id, request, user, status):
    with request.app.state.sessions.begin() as db:
        row = _get_flow(db, flow_id)
        user.group(row.group_id, write=True)
        data = dict(row.data)
        data['status'] = status
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
        _audit(db, row, user, 'knowledge.guided_flow_published' if status == 'published'
               else 'knowledge.guided_flow_archived')
    return flow_view(row)


@router.post('/flows/{flow_id}/publish', dependencies=[Depends(mutation)])
def publish_flow(flow_id: str, request: Request, user=Depends(manager)):
    return _set_flow_status(flow_id, request, user, 'published')


@router.post('/flows/{flow_id}/archive', dependencies=[Depends(mutation)])
def archive_flow(flow_id: str, request: Request, user=Depends(manager)):
    return _set_flow_status(flow_id, request, user, 'archived')


# --------------------------------------------------------------------------
# Runs
# --------------------------------------------------------------------------

def run_view(row, user):
    data = dict(row.data or {})
    steps = data.get('steps') or []
    current = next((step for step in steps if step['id'] == data.get('current_step_id')), None)
    answers = {item['step_id']: item['answer'] for item in data.get('answers') or []}
    rendered = _render_step(user, current, answers) if current else None
    return {
        'id': row.id, 'flow_id': data.get('flow_id'), 'flow_title': data.get('flow_title'),
        'status': data.get('status'), 'current_step': rendered,
        'answers': data.get('answers') or [], 'updated_at': timestamp(row.updated_at),
    }


def _get_run(db, run_id):
    row = db.get(WorkspaceRecord, run_id)
    if row is None or row.kind != 'guided_runs':
        raise HTTPException(404, 'Guided conversation run not found.')
    return row


@router.post('/flows/{flow_id}/start', status_code=201, dependencies=[Depends(mutation)])
def start_run(flow_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions.begin() as db:
        flow = _get_flow(db, flow_id)
        user.group(flow.group_id)
        data = dict(flow.data or {})
        if data.get('status') != 'published':
            raise HTTPException(409, 'Only a published flow can be started.')
        steps = data.get('steps') or []
        if not steps:
            raise HTTPException(409, 'This flow has no steps.')
        row = WorkspaceRecord(id=secrets.token_hex(16), kind='guided_runs',
                              group_id=flow.group_id, ticket_id=None, author_id=user.id,
                              data={'flow_id': flow.id, 'flow_title': data.get('title'),
                                    'steps': steps, 'current_step_id': steps[0]['id'],
                                    'answers': [], 'status': 'active'})
        db.add(row)
    return run_view(row, user)


@router.get('/runs/{run_id}')
def get_run(run_id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = _get_run(db, run_id)
    return run_view(row, user)


class GuidedAnswer(StrictModel):
    choice: int | None = Field(default=None, ge=0, le=7)


@router.post('/runs/{run_id}/answer', dependencies=[Depends(mutation)])
def answer_run(run_id: str, payload: GuidedAnswer, request: Request, user=Depends(identity)):
    """Advance one step. A question needs ``choice`` (the option index);
    any other step advances with no choice. Answering a ``create_ticket``
    step does not create a ticket — the next response carries the
    prefilled ticket for the visitor to submit."""
    with request.app.state.sessions.begin() as db:
        row = _get_run(db, run_id)
        data = dict(row.data or {})
        if data.get('status') != 'active':
            raise HTTPException(409, 'This conversation has already finished.')
        steps = data.get('steps') or []
        by_id = {step['id']: step for step in steps}
        current = by_id.get(data.get('current_step_id'))
        if current is None:
            raise HTTPException(409, 'This conversation has no current step.')
        answers = list(data.get('answers') or [])
        if current['kind'] == 'question':
            if payload.choice is None:
                raise HTTPException(422, 'Choose one of the options to continue.')
            options = current.get('options') or []
            if payload.choice >= len(options):
                raise HTTPException(422, 'That choice does not exist on this step.')
            chosen = options[payload.choice]
            answers.append({'step_id': current['id'], 'answer': chosen['label']})
            next_id = chosen['next']
        else:
            if current['kind'] != 'end':
                answers.append({'step_id': current['id'],
                                'answer': 'continued' if current['kind'] == 'message' else 'shown'})
            next_id = current.get('next')
        data['answers'] = answers
        if next_id is None:
            data['status'] = 'completed'
            data['current_step_id'] = None
        else:
            data['current_step_id'] = next_id
            if by_id[next_id]['kind'] == 'end':
                data['status'] = 'completed'
        row.data = data
        row.updated_at = utcnow()
        row.version += 1
    return run_view(row, user)
