import secrets
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, Query
from pydantic import ValidationError
from sqlalchemy import select, update, text
from sqlalchemy.exc import IntegrityError
from .db import WorkspaceRecord, WorkspaceAudit, utcnow
from .domain import MODELS, CreateRecord, UpdateRecord, Decision, Submission, GuideStart, GuideAdvance, CaseLink, validate_submission
from .native import identity, manager, mutation

router = APIRouter(prefix='/cx')


def timestamp(value):
    # SQLite drops timezone metadata; every stored timestamp is UTC.
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def dump(row):
    return {'id': row.id, 'kind': row.kind, 'group_id': row.group_id, 'ticket_id': row.ticket_id, 'author_id': row.author_id, 'data': row.data, 'version': row.version, 'created_at': timestamp(row.created_at), 'updated_at': timestamp(row.updated_at)}


def audit(db, row, user, action, detail=None):
    """Append an audit row with a tamper-evident chain link (ZD-042).

    The chain hash is stored inside the row's JSON ``detail`` under
    ``chain`` (see ``audit_chain``). Legacy rows written without the
    helper are skipped when finding the previous hash, so a legacy row
    interleaved between two chained rows does not break the link.
    """
    from .audit_chain import chain_hash, latest_chained_hash

    detail = dict(detail or {})
    # M1/M2: a service identity stamps its actor label here, so the
    # chain hash covers who (or what) acted. Real agent sessions
    # carry no label and are unchanged; automated actions are never
    # attributed to a real agent's numeric id alone.
    actor = getattr(user, 'actor', None)
    if isinstance(actor, str) and actor:
        detail['actor'] = actor
    now = utcnow()
    prev = latest_chained_hash(db)
    digest = chain_hash(prev, action, user.id, row.id, detail, now.isoformat())
    detail['chain'] = {'prev': prev, 'hash': digest}
    db.add(WorkspaceAudit(id=secrets.token_hex(16), record_id=row.id, actor_id=user.id, action=action, detail=detail, created_at=now))


def permitted(row, user, write=False):
    user.group(row.group_id, write=write)
    if row.ticket_id:
        user.ticket(row.ticket_id)
    if row.kind == 'reviews' and not user.manager and not (row.data['status'] == 'published' and row.data['agent_id'] == user.id):
        raise HTTPException(403, 'Only your published reviews are visible to you.')
    if row.kind in ('guide_sessions', 'submissions') and not user.manager and row.author_id != user.id:
        raise HTTPException(403, 'This record is private to its author and supervisors.')


def find(db, id, user, write=False, kind=None):
    row = db.get(WorkspaceRecord, id)
    if row is None or kind and row.kind != kind:
        raise HTTPException(404, 'Record not found.')
    permitted(row, user, write)
    return row


def checked_ticket(user, ticket_id, group_id):
    user.group(group_id, write=True)
    if ticket_id and user.ticket(ticket_id).get('group_id') != group_id:
        raise HTTPException(422, 'The linked ticket belongs to a different support group.')


def person(user, id, supervisor=False):
    response = user.client.get('/api/v1/users/search', params={'ids[]': id, 'permissions[]': 'ticket.agent', 'per_page': 1, 'page': 1})
    if response.status_code != 200 or not isinstance(response.json(), list) or not any(row.get('id') == id and row.get('active') for row in response.json()):
        raise HTTPException(422, f'Choose an active support agent for user {id}.')
    row = next(row for row in response.json() if row['id'] == id)
    if supervisor and not set(row.get('role_ids', [])).intersection(user.supervisor_role_ids):
        result = user.client.get('/api/v1/users/search', params={'ids[]': id, 'permissions[]': 'admin.role', 'per_page': 1, 'page': 1})
        if result.status_code != 200 or not isinstance(result.json(), list) or not any(row.get('id') == id and row.get('active') for row in result.json()):
            raise HTTPException(422, 'Choose a supervisor for each approval step.')


def validate(kind, data):
    if kind not in MODELS:
        raise HTTPException(404, 'Workspace module not found.')
    try:
        normalized = MODELS[kind].model_validate(data).model_dump(mode='json')
    except ValidationError as error:
        raise HTTPException(422, '; '.join(str(e['msg']).replace('Value error, ', '') for e in error.errors())) from None
    if kind == 'reviews':
        criteria = normalized['criteria']
        normalized['score'] = round(100*sum(c['score']*c['weight'] for c in criteria)/(5*sum(c['weight'] for c in criteria)), 1)
    return normalized


def shift_available(db, data, exclude=None):
    # Serialize all schedule writes for an agent before checking overlaps.
    if db.bind.dialect.name == 'postgresql':
        db.execute(text('SELECT pg_advisory_xact_lock(:key)'), {'key': 6200000000 + data['agent_id']})
    for row in db.scalars(select(WorkspaceRecord).where(WorkspaceRecord.kind == 'shifts')):
        if row.id != exclude and row.data['agent_id'] == data['agent_id']:
            if datetime.fromisoformat(data['starts_at']) < datetime.fromisoformat(row.data['ends_at']) and datetime.fromisoformat(data['ends_at']) > datetime.fromisoformat(row.data['starts_at']):
                raise HTTPException(409, 'This agent already has a shift during that time.')


def save_update(db, row, user, version, data, action):
    result = db.execute(update(WorkspaceRecord).where(WorkspaceRecord.id == row.id, WorkspaceRecord.version == version).values(data=data, version=WorkspaceRecord.version+1, updated_at=utcnow()).execution_options(synchronize_session=False))
    if result.rowcount != 1:
        raise HTTPException(409, 'This record changed while you were working. Refresh it before trying again.')
    audit(db, row, user, action)
    db.flush()
    db.refresh(row)
    return row


@router.get('/status')
def status(request: Request):
    config = request.app.state.config
    # sign_in tells the workspace which sign-in screen to show: Priyo's own form (local core) or Zammad's page.
    return {'name': 'Priyo CX', 'preview': config.preview, 'modules': list(MODELS),
            'sign_in': 'local' if config.core_backend == 'local' and not config.preview else 'zammad'}


@router.get('/me')
def me(user=Depends(identity)):
    return {'id': user.id, 'name': user.name, 'manager': user.manager, 'group_ids': list(user.groups), 'timezone': user.timezone}


@router.get('/groups')
def groups(user=Depends(identity)):
    result = []
    for page in range(1, 101):
        response = user.client.get('/api/v1/groups', params={'per_page': 100, 'page': page})
        if response.status_code != 200 or not isinstance(response.json(), list):
            raise HTTPException(503, 'Could not load support groups.')
        batch = response.json()
        result.extend({'id': group['id'], 'name': group['name'], 'can_write': bool(set(user.groups[group['id']]).intersection({'change', 'full'}))} for group in batch if group['id'] in user.groups and group.get('active', True))
        if len(batch) < 100: return result
    raise HTTPException(503, 'Support group configuration exceeds the supported pagination limit.')



@router.get('/people')
def people(q: str = Query(min_length=2, max_length=100), supervisors: bool = False, user=Depends(identity)):
    params = {'query': q, 'permissions[]': 'admin.role' if supervisors else 'ticket.agent', 'per_page': 20, 'page': 1, 'expand': 'true'}
    if supervisors and user.supervisor_role_ids:
        params['role_ids[]'] = user.supervisor_role_ids
    response = user.client.get('/api/v1/users/search', params=params)
    if response.status_code != 200 or not isinstance(response.json(), list):
        raise HTTPException(503, 'Could not search the agent directory.')
    return [{'id': row['id'], 'name': (' '.join(filter(None, [row.get('firstname'), row.get('lastname')])) or row.get('label', row.get('login', 'Agent')).split('<')[0].strip())} for row in response.json() if row.get('active', True)]


@router.get('/people/{id}')
def person_name(id: int, user=Depends(identity)):
    response = user.client.get(f'/api/v1/users/{id}')
    if response.status_code != 200 or not response.json().get('active'):
        raise HTTPException(404, 'Agent not found.')
    row = response.json()
    return {'id': row['id'], 'name': ' '.join(filter(None, [row.get('firstname'), row.get('lastname')])) or row.get('login', 'Agent')}


@router.get('/tickets')
def tickets(query: str = Query(default='', max_length=200), user=Depends(identity)):
    path = '/api/v1/tickets/search' if query else '/api/v1/tickets'
    params = {'per_page': 25, 'page': 1, 'expand': 'true'}
    if query:
        params['query'] = query
    response = user.client.get(path, params=params)
    if response.status_code != 200:
        raise HTTPException(503, 'Could not load tickets.')
    data = response.json()
    # The endpoint may return a full search envelope when requested by upstream.
    if not isinstance(data, list):
        raise HTTPException(503, 'Unexpected ticket search response.')
    return [{key: row.get(key) for key in ('id', 'number', 'title', 'group_id', 'state', 'owner', 'customer', 'updated_at')} for row in data]


@router.get('/records/{kind}')
def records(kind: str, request: Request, limit: int = Query(default=50, ge=1, le=200), offset: int = Query(default=0, ge=0, le=1000000), q: str = Query(default='', max_length=200), status: str = Query(default='', max_length=30), parent_id: str = Query(default='', max_length=32), user=Depends(identity)):
    if kind not in MODELS and kind not in ('guide_sessions', 'submissions', 'incident_links'):
        raise HTTPException(404, 'Workspace module not found.')
    with request.app.state.sessions() as db:
        query = select(WorkspaceRecord).where(WorkspaceRecord.kind == kind, WorkspaceRecord.group_id.in_(list(user.groups))).order_by(WorkspaceRecord.updated_at.desc(), WorkspaceRecord.id).offset(offset).limit(limit)
        if parent_id and kind == 'incident_links':
            query = query.where(WorkspaceRecord.data['incident_id'].as_string() == parent_id)
        if status:
            query = query.where(WorkspaceRecord.data['status'].as_string().in_(['investigating','identified','monitoring']) if status == 'active' else WorkspaceRecord.data['status'].as_string() == status)
        if q:
            from .like_escape import like_contains
            query = query.where(WorkspaceRecord.data['title'].as_string().ilike(like_contains(q), escape='\\'))
        if not user.manager:
            if kind == 'reviews':
                query = query.where(WorkspaceRecord.data['agent_id'].as_integer() == user.id, WorkspaceRecord.data['status'].as_string() == 'published')
            elif kind in ('guide_sessions','submissions'):
                query = query.where(WorkspaceRecord.author_id == user.id)
        rows = []
        page = list(db.scalars(query))
        for row in page:
            try:
                permitted(row, user)
            except HTTPException as error:
                if error.status_code == 403:
                    continue
                raise
            rows.append(dump(row))
        return {'items': rows, 'next_offset': offset+limit if len(page) == limit else None}


@router.post('/records/{kind}', dependencies=[Depends(mutation)], status_code=201)
def create(kind: str, payload: CreateRecord, request: Request, user=Depends(identity)):
    data = validate(kind, payload.data)
    if kind != 'approvals' and not user.manager:
        raise HTTPException(403, 'A supervisor must create this record.')
    if kind == 'forms' and data['audience'] == 'customer' and payload.ticket_id is not None:
        raise HTTPException(422, 'Customer request forms must be linked to a department only.')
    checked_ticket(user, payload.ticket_id, payload.group_id)
    if kind in ('approvals', 'reviews') and payload.ticket_id is None:
        raise HTTPException(422, 'Link this record to its support ticket.')
    if kind == 'approvals':
        if user.id in data['approver_ids']:
            raise HTTPException(422, 'You cannot approve your own request.')
        for id in data['approver_ids']: person(user, id, supervisor=True)
        # Phase 5: a gating approval names a real native ticket state.
        # The state id is validated against native ticket states now,
        # so a typo cannot silently gate a transition that never fires.
        if data.get('gated_state_id') is not None:
            response = user.client.get('/api/v1/ticket_states')
            states = response.json() if response.status_code == 200 else None
            if not isinstance(states, list) or not any(
                    isinstance(s, dict) and s.get('id') == data['gated_state_id'] and s.get('active', True)
                    for s in states):
                raise HTTPException(422, 'Choose a valid native ticket state to gate.')
        data.update(status='pending', decisions=[])
    if kind == 'incidents': person(user, data['coordinator_id'])
    if kind in ('shifts', 'reviews'): person(user, data['agent_id'])
    with request.app.state.sessions() as db:
        if kind == 'shifts': shift_available(db, data)
        row = WorkspaceRecord(id=secrets.token_hex(16), kind=kind, group_id=payload.group_id, ticket_id=payload.ticket_id, author_id=user.id, data=data)
        db.add(row); db.flush(); audit(db, row, user, 'created'); db.commit()
        return dump(row)


@router.get('/record/{id}')
def detail(id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        return dump(find(db, id, user))


@router.put('/record/{id}', dependencies=[Depends(mutation)])
def update_record(id: str, payload: UpdateRecord, request: Request, user=Depends(manager)):
    with request.app.state.sessions() as db:
        row = find(db, id, user, True)
        if row.kind not in MODELS or row.kind == 'approvals':
            raise HTTPException(409, 'This record uses its dedicated action workflow.')
        if row.kind == 'reviews' and row.data['status'] == 'published':
            raise HTTPException(409, 'Published reviews are frozen. Record a new evaluation to correct a score.')
        data = validate(row.kind, payload.data)
        if row.kind == 'forms' and data['audience'] == 'customer' and row.ticket_id is not None:
            raise HTTPException(422, 'Customer request forms must be linked to a department only.')
        if row.kind == 'incidents':
            allowed = {'investigating': {'investigating','identified'}, 'identified': {'identified','investigating','monitoring'}, 'monitoring': {'monitoring','identified','resolved'}, 'resolved': {'resolved','investigating'}}
            if data['status'] not in allowed[row.data['status']]:
                raise HTTPException(409, 'Complete the intervening incident stages before this transition.')
            person(user, data['coordinator_id'])
        if row.kind in ('shifts','reviews'): person(user, data['agent_id'])
        if row.kind == 'shifts': shift_available(db, data, row.id)
        save_update(db, row, user, payload.version, data, 'updated')
        db.commit()
        return dump(row)


@router.get('/record/{id}/activity')
def activity(id: str, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        find(db, id, user)
        return [{'id': row.id, 'actor_id': row.actor_id, 'action': row.action, 'detail': row.detail, 'created_at': timestamp(row.created_at)} for row in db.scalars(select(WorkspaceAudit).where(WorkspaceAudit.record_id == id).order_by(WorkspaceAudit.created_at))]


@router.post('/approvals/{id}/decision', dependencies=[Depends(mutation)])
def decision(id: str, payload: Decision, request: Request, user=Depends(manager)):
    with request.app.state.sessions() as db:
        row = find(db, id, user, True, 'approvals')
        data = dict(row.data)
        if row.author_id == user.id:
            raise HTTPException(403, 'You cannot approve your own request.')
        if data['status'] != 'pending':
            raise HTTPException(409, 'This request has already been decided.')
        if data['approver_ids'][len(data['decisions'])] != user.id:
            raise HTTPException(403, 'This approval step belongs to another supervisor.')
        decisions = [*data['decisions'], {'actor_id': user.id, 'decision': payload.decision, 'comment': payload.comment, 'created_at': utcnow().isoformat()}]
        data['decisions'] = decisions
        if payload.decision == 'rejected': data['status'] = 'rejected'
        elif len(decisions) == len(data['approver_ids']): data['status'] = 'approved'
        save_update(db, row, user, payload.version, data, 'approval.'+payload.decision)
        db.commit()
        return dump(row)


@router.post('/forms/{id}/submissions', dependencies=[Depends(mutation)], status_code=201)
def submit(id: str, payload: Submission, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        form = find(db, id, user, False, 'forms')
        if form.data['status'] != 'published':
            raise HTTPException(409, 'Only published forms accept responses.')
        if form.version != payload.form_version:
            raise HTTPException(409, 'The form changed. Reload it before submitting.')
        checked_ticket(user, payload.ticket_id, form.group_id)
        values = validate_submission(form.data, payload.values)
        data = {'title': form.data['title'], 'form_id': form.id, 'form_version': form.version, 'fields': form.data['fields'], 'values': values}
        row = WorkspaceRecord(id=secrets.token_hex(16), kind='submissions', group_id=form.group_id, ticket_id=payload.ticket_id, author_id=user.id, data=data)
        db.add(row); db.flush(); audit(db, row, user, 'form.submitted'); db.commit()
        return dump(row)


@router.post('/guides/{id}/sessions', dependencies=[Depends(mutation)], status_code=201)
def start(id: str, payload: GuideStart, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        guide = find(db, id, user, False, 'guides')
        if guide.data['status'] != 'published' or guide.version != payload.guide_version:
            raise HTTPException(409, 'Reload a published guide before starting.')
        checked_ticket(user, payload.ticket_id, guide.group_id)
        first = guide.data['steps'][0]
        row = WorkspaceRecord(id=secrets.token_hex(16), kind='guide_sessions', group_id=guide.group_id, ticket_id=payload.ticket_id, author_id=user.id, data={'title': guide.data['title'], 'guide_id': guide.id, 'guide_version': guide.version, 'steps': guide.data['steps'], 'current_step': first['id'], 'status': first['outcome'], 'history': []})
        db.add(row); db.flush(); audit(db, row, user, 'guide.started'); db.commit()
        return dump(row)


@router.post('/guide-sessions/{id}/advance', dependencies=[Depends(mutation)])
def advance(id: str, payload: GuideAdvance, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        row = find(db, id, user, True, 'guide_sessions')
        data = dict(row.data)
        if data['status'] != 'continue':
            raise HTTPException(409, 'This guide has already reached its outcome.')
        current = next(step for step in data['steps'] if step['id'] == data['current_step'])
        if payload.choice >= len(current['options']):
            raise HTTPException(422, 'Choose one of the available responses.')
        choice = current['options'][payload.choice]
        step = next(step for step in data['steps'] if step['id'] == choice['next'])
        data.update(current_step=step['id'], status=step['outcome'], history=[*data['history'], {'step_id': current['id'], 'choice': choice['label'], 'actor_id': user.id, 'created_at': utcnow().isoformat()}])
        save_update(db, row, user, payload.version, data, 'guide.advanced'); db.commit()
        return dump(row)


@router.post('/incidents/{id}/tickets', dependencies=[Depends(mutation)], status_code=201)
def link_ticket(id: str, payload: CaseLink, request: Request, user=Depends(identity)):
    with request.app.state.sessions() as db:
        incident = find(db, id, user, True, 'incidents')
        checked_ticket(user, payload.ticket_id, incident.group_id)
        # Deterministic key prevents duplicate incident-case links even under concurrency.
        import hashlib
        link_id = hashlib.sha256(f'{id}:{payload.ticket_id}'.encode()).hexdigest()[:32]
        existing = db.get(WorkspaceRecord, link_id)
        if existing: return dump(existing)
        row = WorkspaceRecord(id=link_id, kind='incident_links', group_id=incident.group_id, ticket_id=payload.ticket_id, author_id=user.id, data={'title': incident.data['title'], 'incident_id': id})
        try:
            with db.begin_nested():
                db.add(row); db.flush()
        except IntegrityError:
            existing = db.get(WorkspaceRecord, link_id)
            if existing is None: raise
            return dump(existing)
        audit(db, incident, user, 'incident.ticket_linked', {'ticket_id': payload.ticket_id}); db.commit()
        return dump(row)
