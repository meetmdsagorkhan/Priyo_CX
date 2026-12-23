import httpx
import pytest
from sqlalchemy import select, func
from priyo_bridge.db import WorkspaceRecord, WorkspaceAudit
from priyo_bridge.domain import Guide
from test_inbox import ROLE_PERMISSIONS, search_users


@pytest.fixture
def workspace(system):
    client, config, engine, sessions = system
    state = {'denied': set(), 'inactive': set()}
    # Supervisors 3 and 4 are Admin+Agent, as Zammad seeds its first admin:
    # the Agent role grants ticket.agent (the Admin role does not), so they
    # pass the agent check, and the Admin role grants admin, so they pass
    # the supervisor/manager check. Observer 8 is Agent-only, so it is an
    # agent but not a supervisor; customer 9 is Customer-only. User 10 is
    # Admin-only on purpose: real Zammad does not treat it as a support
    # agent, so it must fail every agent check (regression: PR #6 run 6).
    # User 11 is Admin+Agent with NO group membership on purpose: real
    # Zammad 7.3.0 reports only direct memberships in the user JSON's
    # group_ids (HasGroups#groups_access_map) and the seeded Admin/Agent
    # roles carry no groups (db/seeds/roles.rb), so it must fail every
    # group write — a decision by it is refused with the group error
    # (regression: PR #6 run 7). Group access is never implied by roles.
    users = {3: {'role_ids':[1, 2], 'group_ids': {'1':['full'],'2':['full']}, 'firstname':'Supervisor'}, 4: {'role_ids':[1, 2], 'group_ids':{'1':['full']}, 'firstname':'Approver'}, 7: {'role_ids':[2], 'group_ids':{'1':['full']}, 'firstname':'Agent'}, 8: {'role_ids':[2], 'group_ids':{'1':['read']}, 'firstname':'Observer'}, 9: {'role_ids':[3], 'group_ids':{}, 'firstname':'Customer'}, 10: {'role_ids':[1], 'group_ids':{'1':['full']}, 'firstname':'Admin Only'}, 11: {'role_ids':[1, 2], 'group_ids':{}, 'firstname':'Ungrouped Approver'}}
    def handler(request):
        cookie = request.headers.get('cookie','')
        id = next((id for id in users if f'cx_user={id}' in cookie), None)
        if id is None: return httpx.Response(401)
        path = request.url.path
        if path == '/api/v1/users/me': return httpx.Response(200,json={'id':id,'active':id not in state['inactive'],**users[id]})
        if path.startswith('/api/v1/roles/'):
            role = int(path.rsplit('/',1)[1]); return httpx.Response(200,json={'id':role,'active':True,'permissions': sorted(ROLE_PERMISSIONS[role])})
        if path == '/api/v1/users/search':
            return httpx.Response(200,json=search_users([{'id':person,'active':True,**info} for person,info in users.items()],request.url.params))
        if path.startswith('/api/v1/users/'):
            person = int(path.rsplit('/',1)[1]); return httpx.Response(200,json={'id':person,'active':True}) if person in users else httpx.Response(404)
        if path.startswith('/api/v1/tickets/'):
            ticket = int(path.rsplit('/',1)[1])
            if ticket in state['denied'] or ticket not in (101,202): return httpx.Response(403)
            group = 1 if ticket == 101 else 2
            if str(group) not in users[id]['group_ids']: return httpx.Response(403)
            return httpx.Response(200,json={'id':ticket,'group_id':group,'title':'Example ticket'})
        if path == '/api/v1/groups': return httpx.Response(200,json=[{'id':1,'name':'Support','active':True},{'id':2,'name':'Restricted','active':True}])
        if path == '/api/v1/tickets': return httpx.Response(200,json=[])
        return httpx.Response(404)
    client.app.state.native_transport = httpx.MockTransport(handler)
    def as_user(id):
        client.cookies.clear(); client.cookies.set('cx_user', str(id))
    as_user(3)
    headers = {'Origin':config.public_origin,'X-Priyo-Request':'1'}
    yield client, headers, as_user, state, sessions


def create(workspace, kind, data, ticket_id=None, group_id=1):
    client, headers, *_ = workspace
    return client.post('/cx/records/'+kind,json={'group_id':group_id,'ticket_id':ticket_id,'data':data},headers=headers)


def incident(**extra):
    return {'title':'Payment service issue','summary':'Investigating delayed confirmations.','severity':'major','status':'investigating','coordinator_id':3,**extra}


def test_native_session_is_required_and_customer_accounts_cannot_enter(workspace):
    client, _, as_user, state, _ = workspace
    client.cookies.clear(); assert client.get('/cx/me').status_code == 401
    as_user(9); assert client.get('/cx/me').status_code == 403
    as_user(7); assert client.get('/cx/me').json()['manager'] is False
    state['inactive'].add(7); assert client.get('/cx/me').status_code == 403


def test_cookie_writes_require_origin_and_custom_csrf_header(workspace):
    client, headers, *_ = workspace
    data = {'group_id':1,'data':incident()}
    assert client.post('/cx/records/incidents',json=data).status_code == 403
    assert client.post('/cx/records/incidents',json=data,headers={**headers,'Origin':'https://attacker.test'}).status_code == 403
    assert client.post('/cx/records/incidents',json=data,headers={'Origin':headers['Origin']}).status_code == 403
    assert create(workspace,'incidents',incident()).status_code == 201


def test_scopes_group_access_and_live_ticket_revocation(workspace):
    client, headers, as_user, state, _ = workspace
    row = create(workspace,'incidents',incident(),ticket_id=202,group_id=2).json()
    as_user(7)
    assert client.get('/cx/record/'+row['id']).status_code == 403
    assert client.get('/cx/records/incidents').json()['items'] == []
    assert create(workspace,'incidents',incident()).status_code == 403
    as_user(3)
    row = create(workspace,'incidents',incident(),ticket_id=101).json()
    state['denied'].add(101)
    assert client.get('/cx/record/'+row['id']).status_code == 403
    assert all(item['id'] != row['id'] for item in client.get('/cx/records/incidents').json()['items'])


def test_incident_lifecycle_optimistic_lock_and_audit(workspace):
    client, headers, *_ = workspace
    row = create(workspace,'incidents',incident()).json(); id=row['id']
    assert client.put('/cx/record/'+id,json={'version':1,'data':incident(status='resolved')},headers=headers).status_code == 422
    assert client.put('/cx/record/'+id,json={'version':1,'data':incident(status='resolved',resolution='Fixed')},headers=headers).status_code == 409
    for version,status in enumerate(('identified','monitoring','resolved'),1):
        result=client.put('/cx/record/'+id,json={'version':version,'data':incident(status=status,resolution='Configuration corrected' if status=='resolved' else '')},headers=headers)
        assert result.status_code == 200, result.text
    assert client.put('/cx/record/'+id,json={'version':1,'data':incident()},headers=headers).status_code == 409
    assert len(client.get('/cx/record/'+id+'/activity').json()) == 4


def test_ticket_group_mismatch_and_read_only_mutation_denied(workspace):
    client, headers, as_user, *_ = workspace
    assert create(workspace,'incidents',incident(),ticket_id=202,group_id=1).status_code == 422
    row=create(workspace,'incidents',incident()).json()
    as_user(8)
    assert client.get('/cx/record/'+row['id']).status_code == 200
    assert client.post('/cx/incidents/'+row['id']+'/tickets',json={'ticket_id':101},headers=headers).status_code == 403


def test_ordered_approval_chain_rejects_self_approval_and_duplicate_decisions(workspace):
    client, headers, as_user, *_ = workspace
    request={'title':'Approve correction','reason':'Supporting evidence reviewed','approver_ids':[3,4]}
    assert create(workspace,'approvals',request,ticket_id=101).status_code == 422
    as_user(7); row=create(workspace,'approvals',request,ticket_id=101).json(); id=row['id']
    decision=lambda version: {'version':version,'decision':'approved','comment':'Verified the evidence.'}
    assert client.post('/cx/approvals/'+id+'/decision',json=decision(1),headers=headers).status_code == 403
    as_user(4); assert client.post('/cx/approvals/'+id+'/decision',json=decision(1),headers=headers).status_code == 403
    as_user(3); response=client.post('/cx/approvals/'+id+'/decision',json=decision(1),headers=headers)
    assert response.json()['data']['status']=='pending'
    assert response.json()['version']==2
    as_user(4); response=client.post('/cx/approvals/'+id+'/decision',json=decision(2),headers=headers)
    assert response.json()['data']['status']=='approved'
    assert client.post('/cx/approvals/'+id+'/decision',json=decision(3),headers=headers).status_code == 409
    assert client.put('/cx/record/'+id,json={'version':3,'data':request},headers=headers).status_code == 409


def test_approval_decision_requires_group_access(workspace):
    client, headers, as_user, *_ = workspace
    # Regression: PR #6 run 7. The native probe seeded its approver
    # Admin+Agent with no group_ids and the decision was refused with
    # "You do not have access to this support group." That refusal is
    # correct and must stay: a decision writes a group-1 record, and
    # group access comes only from direct memberships — real Zammad
    # 7.3.0 reports only direct memberships in the user JSON's
    # group_ids (HasGroups#groups_access_map) and the seeded Admin/Agent
    # roles carry no groups (db/seeds/roles.rb). The probe must seed
    # group_ids for its approver, as it already does for the intake
    # agent in scripts/test_native.py.
    request={'title':'Approve correction','reason':'Supporting evidence reviewed','approver_ids':[11]}
    as_user(7); row=create(workspace,'approvals',request,ticket_id=101).json(); id=row['id']
    as_user(11)
    response=client.post('/cx/approvals/'+id+'/decision',json={'version':1,'decision':'approved','comment':'Verified the evidence.'},headers=headers)
    assert response.status_code == 403, response.text
    assert response.json()['detail'] == 'You do not have access to this support group.'


def test_conditional_form_validation_and_immutable_submission_snapshot(workspace):
    client, headers, as_user, *_ = workspace
    form={'title':'Investigation intake','status':'published','fields':[{'key':'kind','label':'Issue type','type':'select','required':True,'options':['payment','login']},{'key':'reference','label':'Transaction reference','required':True,'visible_if':{'field':'kind','equals':'payment'}}]}
    row=create(workspace,'forms',form).json(); id=row['id']
    as_user(7)
    submit=lambda values,version=1:client.post('/cx/forms/'+id+'/submissions',json={'form_version':version,'ticket_id':101,'values':values},headers=headers)
    assert submit({'kind':'payment'}).status_code == 422
    assert submit({'kind':'login','reference':'hidden value'}).status_code == 422
    assert submit({'kind':'login','extra':'not a question'}).status_code == 422
    response=submit({'kind':'payment','reference':'TX123'}); assert response.status_code == 201
    saved=response.json()
    assert saved['data']['form_version']==1 and saved['data']['values']['reference']=='TX123'
    assert submit({'kind':'login'},2).status_code == 409
    as_user(4); assert client.get('/cx/record/'+saved['id']).status_code==200
    as_user(8); assert client.get('/cx/record/'+saved['id']).status_code==403


def guide():
    return {'title':'Connection troubleshooting','status':'published','steps':[{'id':'start','title':'Check connection','instruction':'Restart the connection. Did this resolve the issue?','options':[{'label':'Yes','next':'done'},{'label':'No','next':'handoff'}]},{'id':'done','title':'Resolved','instruction':'Confirm the customer can continue.','outcome':'resolved'},{'id':'handoff','title':'Escalate','instruction':'Collect diagnostic details and escalate.','outcome':'escalate'}]}


def test_guide_graph_validation_resumption_and_revision_snapshot(workspace):
    client, headers, as_user, *_ = workspace
    cyclic=guide(); cyclic['steps'][0]['options'][0]['next']='start'
    assert create(workspace,'guides',cyclic).status_code==422
    row=create(workspace,'guides',guide()).json(); as_user(7)
    session=client.post('/cx/guides/'+row['id']+'/sessions',json={'guide_version':1,'ticket_id':101},headers=headers).json()
    assert session['data']['current_step']=='start'
    assert client.get('/cx/record/'+session['id']).json()['data']['guide_version']==1
    response=client.post('/cx/guide-sessions/'+session['id']+'/advance',json={'version':1,'choice':1},headers=headers)
    assert response.json()['data']['status']=='escalate'
    assert response.json()['data']['history'][0]['choice']=='No'
    assert client.post('/cx/guide-sessions/'+session['id']+'/advance',json={'version':2,'choice':0},headers=headers).status_code==409


def test_qa_scores_are_computed_and_only_published_own_reviews_are_visible(workspace):
    client, headers, as_user, *_ = workspace
    review={'title':'Resolution quality','agent_id':7,'status':'draft','feedback':'Clear explanation; add confirmation before closing.','criteria':[{'name':'Accuracy','score':5,'weight':2},{'name':'Empathy','score':3,'weight':1}]}
    row=create(workspace,'reviews',review,ticket_id=101).json()
    assert row['data']['score']==86.7
    as_user(7); assert client.get('/cx/record/'+row['id']).status_code==403
    assert client.get('/cx/records/reviews').json()['items']==[]
    as_user(3); review['status']='published'
    assert client.put('/cx/record/'+row['id'],json={'version':1,'data':review},headers=headers).status_code==200
    as_user(7); assert client.get('/cx/record/'+row['id']).status_code==200
    as_user(8); assert client.get('/cx/record/'+row['id']).status_code==403
    as_user(3); assert client.put('/cx/record/'+row['id'],json={'version':2,'data':review},headers=headers).status_code==409


def test_shift_overlap_timezone_and_boundary_validation(workspace):
    shift={'title':'Morning coverage','agent_id':7,'starts_at':'2026-11-25T09:00:00+06:00','ends_at':'2026-11-25T17:00:00+06:00','timezone':'Asia/Dhaka'}
    assert create(workspace,'shifts',shift).status_code==201
    assert create(workspace,'shifts',shift).status_code==409
    assert create(workspace,'shifts',{**shift,'starts_at':shift['ends_at'],'ends_at':'2026-11-25T20:00:00+06:00'}).status_code==201
    assert create(workspace,'shifts',{**shift,'timezone':'invalid'}).status_code==422
    assert create(workspace,'shifts',{**shift,'ends_at':'2026-11-24T17:00:00+06:00'}).status_code==422


def test_incident_links_are_idempotent_and_all_records_are_paginated(workspace):
    client, headers, *_ = workspace
    row=create(workspace,'incidents',incident()).json()
    a=client.post('/cx/incidents/'+row['id']+'/tickets',json={'ticket_id':101},headers=headers)
    b=client.post('/cx/incidents/'+row['id']+'/tickets',json={'ticket_id':101},headers=headers)
    assert a.status_code == b.status_code == 201 and a.json()['id']==b.json()['id']
    assert client.get('/cx/records/incidents?limit=1').json()['next_offset']==1
    assert client.get('/cx/records/incidents?limit=1&offset=1').json()['items']==[]
    assert client.get('/cx/records/incidents?q=notfound').json()['items']==[]


def test_only_active_support_staff_can_own_work_or_approve(workspace):
    client, headers, as_user, *_ = workspace
    as_user(7)
    data={'title':'Sensitive case request','reason':'Review the evidence before proceeding.','approver_ids':[8]}
    assert create(workspace,'approvals',data,ticket_id=101).status_code == 422
    as_user(3)
    assert create(workspace,'incidents',incident(coordinator_id=9)).status_code == 422


def test_admin_only_account_cannot_approve(workspace):
    """Regression: PR #6 CI run 6. The native probe seeded its approver
    Admin-only and real Zammad 7.3.0 refused the approval, because the
    Admin role does not grant ticket.agent and users/search with
    permissions[]=ticket.agent filters such a user out. An Admin-only
    account must be refused here with the exact detail the probe saw."""
    client, headers, as_user, *_ = workspace
    as_user(3)
    data={'title':'Sensitive case request','reason':'Review the evidence before proceeding.','approver_ids':[10]}
    response = create(workspace,'approvals',data,ticket_id=101)
    assert response.status_code == 422
    assert response.json()['detail'] == 'Choose an active support agent for user 10.'


def test_workspace_body_limits_and_security_headers(workspace):
    client, headers, *_ = workspace
    assert client.post('/cx/records/incidents',content=b'x'*1_048_577,headers={**headers,'Content-Type':'application/json'}).status_code == 413
    response=client.get('/cx/me')
    assert response.json()['timezone']=='Asia/Dhaka'
    assert "frame-ancestors 'self'" in response.headers['content-security-policy']
    assert response.headers['cross-origin-resource-policy']=='same-origin'


def test_workspace_timestamps_are_explicit_utc(workspace):
    client, *_ = workspace
    row=create(workspace,'incidents',incident()).json()
    assert row['created_at'].endswith(('Z','+00:00'))
    assert row['updated_at'].endswith(('Z','+00:00'))
    assert client.get('/cx/record/'+row['id']+'/activity').json()[0]['created_at'].endswith(('Z','+00:00'))


def test_additive_revision_two_preserves_existing_events(system):
    from priyo_bridge.db import SchemaRevision, InboxEvent, WorkspaceRecord, WorkspaceAudit
    from priyo_bridge.migrate import REVISION, migrate
    client, config, engine, sessions=system
    with sessions.begin() as db:
        db.add(InboxEvent(id='migration-preserve',ticket_id=101,source_updated_at='2026-11-25T00:00:00Z',metadata_json={'id':101}))
        db.query(SchemaRevision).delete();db.add(SchemaRevision(version=1))
    # Represent a real v1 schema, which predates both workspace tables.
    WorkspaceAudit.__table__.drop(engine);WorkspaceRecord.__table__.drop(engine)
    migrate(engine);migrate(engine)
    with sessions() as db:
        assert db.get(InboxEvent,'migration-preserve').ticket_id == 101
        assert list(db.scalars(select(SchemaRevision.version))) == [REVISION]
        assert db.scalar(select(func.count()).select_from(WorkspaceRecord)) == 0


def test_postgres_concurrent_approval_shift_and_case_link_writes(workspace):
    from concurrent.futures import ThreadPoolExecutor
    client,headers,as_user,state,sessions=workspace
    with sessions() as db:
        if db.bind.dialect.name!='postgresql':pytest.skip('Requires PostgreSQL transaction/concurrency semantics.')
    approval=create(workspace,'approvals',{'title':'Concurrent approval','reason':'Synthetic concurrency qualification','approver_ids':[4]},ticket_id=101).json()
    as_user(4)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:client.post('/cx/approvals/'+approval['id']+'/decision',headers=headers,json={'version':1,'decision':'approved','comment':'Verified'}).status_code,range(2)))
    assert sorted(results)==[200,409]
    assert len(client.get('/cx/record/'+approval['id']).json()['data']['decisions'])==1
    as_user(3)
    shift={'title':'Concurrent shift','agent_id':7,'starts_at':'2026-11-27T03:00:00Z','ends_at':'2026-11-27T11:00:00Z','timezone':'Asia/Dhaka','note':''}
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(lambda _:create(workspace,'shifts',shift).status_code,range(4)))
    assert sorted(results)==[201,409,409,409]
    row=create(workspace,'incidents',incident()).json()
    with ThreadPoolExecutor(max_workers=3) as pool:
        links=list(pool.map(lambda _:client.post('/cx/incidents/'+row['id']+'/tickets',headers=headers,json={'ticket_id':101}),range(3)))
    assert all(link.status_code==201 for link in links)
    assert len({link.json()['id'] for link in links})==1
    activity=client.get('/cx/record/'+row['id']+'/activity').json()
    assert sum(event['action']=='incident.ticket_linked' for event in activity)==1
