import json
from uuid import uuid4
import httpx
import pytest
from sqlalchemy import select
from priyo_bridge.db import CustomerCreation, NativeAction, WorkspaceRecord, SchemaRevision
from priyo_bridge.migrate import REVISION, migrate


# Role -> permission names, mirroring Zammad 7.3.0 db/seeds/permissions.rb.
# The Admin role (1) is granted admin, user_preferences, report and
# knowledge_base.editor — it does NOT grant ticket.agent. Only the Agent
# role (2) grants ticket.agent; only the Customer role (3) grants
# ticket.customer. Real Zammad's users/search enforces this server-side:
# a permissions[] filter is converted to the roles granting it
# (Role.with_permissions, expanding each key to its parents via
# Permission.with_parents, e.g. ticket.agent -> ticket, ticket.agent).
ROLE_PERMISSIONS = {
    1: {'admin', 'user_preferences', 'report', 'knowledge_base.editor'},
    2: {'ticket.agent', 'chat.agent', 'cti.agent', 'knowledge_base.reader', 'user_preferences'},
    3: {'ticket.customer', 'user_preferences', 'user_preferences.password',
        'user_preferences.two_factor_authentication', 'user_preferences.language',
        'user_preferences.linked_accounts', 'user_preferences.avatar',
        'user_preferences.appearance'},
}


def role_grants_permission(role_ids, permission):
    """True when any of the given native roles grants ``permission``.

    Mirrors Permission.with_parents: 'ticket.agent' matches a role holding
    'ticket' or 'ticket.agent'; 'admin.role' matches 'admin' or 'admin.role'.
    """
    wanted = set()
    parts = permission.split('.')
    for index in range(len(parts)):
        wanted.add('.'.join(parts[:index + 1]))
    return any(wanted & ROLE_PERMISSIONS.get(role, set()) for role in (role_ids or []))


def search_users(rows, params):
    """Filter canned native users the way real Zammad 7.3.0 users/search does.

    ``ids[]`` restricts to one id; ``permissions[]`` restricts to users whose
    roles grant that permission. A row without role_ids grants nothing, so a
    double that forgets to seed roles fails closed instead of silently
    passing every agent check.
    """
    ids = params.get('ids[]')
    required = params.get('permissions[]')
    return [row for row in rows
            if (not ids or str(row['id']) == ids)
            and (not required or role_grants_permission(row.get('role_ids'), required))]


@pytest.fixture
def desk(system):
    client,config,engine,sessions=system
    state={'customer_posts':[], 'customer_roles':[{'id':3,'active':True,'default_at_signup':True,'permissions':['ticket.customer','user_preferences']}], 'customer_reject':False, 'chat_permission':False,'chat_enabled':True,'invalid_write':False,'created':[],'searches':[],'posts':[],'writes':[],'deny':False,'timeout':False,'email':True,'knowledge_status':200,'knowledge_assets':{},'knowledge_contents':{},'knowledge_requests':[],'counts':{'open':5,'unassigned':2,'high_priority':1,'closed':8}}
    ticket={'id':101,'number':'100101','title':'Synthetic case','group_id':1,'owner_id':7,'customer_id':30,'state_id':2,'priority_id':2,'state':'open','priority':'2 normal','customer':'Customer','owner':'Agent','updated_at':'2026-11-25T14:00:00Z','created_at':'2026-11-25T13:00:00Z'}
    state['ticket']=ticket
    articles=[{'id':1,'ticket_id':101,'sender':'Customer','type':'email','internal':False,'body':'<p>Hello</p><script>steal()</script><img onerror="bad()">','content_type':'text/html','attachments':[{'id':30,'filename':'sample.txt','size':5}]}]
    state.update(saved_replies=[], saved_reply_requests=[], saved_reply_status=200)
    state['assignee_meta']={'form_meta':{'dependencies':{'group_id':{'1':{'owner_id':[7]}}}}}
    def handler(request):
        cookie=request.headers.get('cookie','');uid=next((n for n in (3,7,8,9) if f'desk_user={n}' in cookie),None)
        if uid is None:return httpx.Response(401)
        path=request.url.path
        if path=='/api/v1/ticket_overview':return httpx.Response(200,json=state['assignee_meta'])
        if path.startswith('/api/v1/text_modules'):
            state['saved_reply_requests'].append((path,dict(request.url.params)))
            if state['saved_reply_status']!=200:return httpx.Response(state['saved_reply_status'])
            if path in ('/api/v1/text_modules','/api/v1/text_modules/search'):return httpx.Response(200,json=state.get('saved_reply_pages',{}).get(int(request.url.params.get('page',1)),state['saved_replies']))
            row=next((r for r in state['saved_replies'] if r['id']==int(path.rsplit('/',1)[1])),None)
            return httpx.Response(200,json=row) if row else httpx.Response(404)
        if path=='/api/v1/roles':return httpx.Response(200,json=state['customer_roles'])
        if path=='/api/v1/users/301':return httpx.Response(403) if state['deny'] else httpx.Response(200,json={'id':301,'firstname':'নমুনা','lastname':'Customer','email':'new@example.invalid','role_ids':[3]})
        if path=='/api/v1/signshow' and 'auth_session' in state:return httpx.Response(200,json=state['auth_session'])
        if path=='/api/v1/signshow' and uid==9:
            return httpx.Response(200,json={'session':{'id':uid},'config':state.get('portal_config',{'customer_ticket_create':True,'customer_ticket_create_group_ids':[1]})})
        if path=='/api/v1/signshow':return httpx.Response(200,json=state.get('filter_metadata',{'config':{'chat':state['chat_enabled']},'assets':{'TicketArticleType':{str(i):{'id':i,'name':name} for i,name in enumerate(['email','whatsapp message','facebook feed post','facebook feed comment','facebook direct-message','phone'],1)},'TicketStateType':{str(i):{'id':i,'name':name} for i,name in enumerate(['new','open','pending reminder','closed','pending action'],1)},'TicketState':{str(i):{'id':i,'state_type_id':i} for i in range(1,6)}}}))
        if path=='/api/v1/users/me':return httpx.Response(200,headers={'CSRF-TOKEN':'native-session-csrf'},json=state.get('session_user',{'id':uid,'active':True,'firstname':'Test','role_ids':[3 if uid==9 else 1 if uid==3 else 2],'group_ids':{'1':['read' if uid==8 else 'full']}}))
        if path.startswith('/api/v1/roles/'):return httpx.Response(200,json=state.get('session_role',{'active':True,'permissions':['ticket.customer'] if uid==9 else ['ticket.agent','admin']+(['chat.agent'] if state['chat_permission'] else []) if uid==3 else ['ticket.agent']+(['chat.agent'] if state['chat_permission'] else [])}))
        if request.method in ('POST','PUT'):
            assert request.headers.get('x-csrf-token')=='native-session-csrf'
            data=json.loads(request.content)
            if path=='/api/v1/users':
                state['customer_posts'].append(data)
                if state['timeout']:raise httpx.ReadTimeout('Synthetic customer timeout',request=request)
                if state['customer_reject']:return httpx.Response(422,json={'error':'Rejected'})
                if state['invalid_write']:return httpx.Response(201,json=[])
                return httpx.Response(201,json={**data,'id':301})
            if path=='/api/v1/knowledge_bases/init':
                state['knowledge_requests'].append(data)
                return httpx.Response(state['knowledge_status'],json=state['knowledge_contents'] if data.get('answer_translation_content_ids') else state['knowledge_assets'])
            if path=='/api/v1/tickets':
                state['created'].append(data)
                if state['timeout']:raise httpx.ReadTimeout('Synthetic create timeout',request=request)
                if state['invalid_write']:return httpx.Response(201,json=[])
                return httpx.Response(201,json={**ticket,**data,'id':201,'number':'100201'})
            if path=='/api/v1/ticket_articles':
                state['posts'].append(data)
                if state['timeout']:raise httpx.ReadTimeout('Synthetic timeout',request=request)
                if state['invalid_write']:return httpx.Response(201,json={'unexpected':'result'})
                article={**data,'created_by_id':uid,'id':len(articles)+1};articles.append(article);return httpx.Response(201,json=article)
            if path=='/api/v1/tickets/101':
                if state.get('corrupt_put'):return httpx.Response(200,json=ticket)
                state['writes'].append(data);ticket.update(data)
                if state.get('bump_updated_at'):
                    state['write_count']=state.get('write_count',0)+1
                    ticket['updated_at']=f"2026-11-25T14:00:{state['write_count']:02d}Z"
                return httpx.Response(200,json=ticket)
            if path=='/api/v1/users/30':state.setdefault('customer_30',{'id':30,'firstname':'Synthetic','lastname':'Customer','email':'customer@example.invalid','phone':'','note':'','vip':False,'active':True}).update(data);return httpx.Response(200,json=state['customer_30'])
        if path=='/api/v1/tickets/search':
            state['searches'].append({**dict(request.url.params),'source_type_ids':request.url.params.get_list('condition[ticket.create_article_type_id][value][]'),'state_ids':request.url.params.get_list('condition[ticket.state_id][value][]')})
            if request.url.params.get('only_total_count')=='true':
                params=request.url.params;key='closed' if params.get_list('condition[ticket.state_id][value][]')==['4'] else 'unassigned' if params.get('condition[ticket.owner_id][value][]')=='1' else 'high_priority' if params.get('condition[ticket.priority_id][value][]')=='3' else 'open'
                return httpx.Response(200,json={'total_count':state['counts'][key]})
            return httpx.Response(200,json=[ticket,{'id':202,'group_id':2,'title':'Hidden case'}])
        if path=='/api/v1/tickets/201' and state['created']:return httpx.Response(200,json={**ticket,**state['created'][0],'id':201,'number':'100201'})
        if path=='/api/v1/tickets/101':
            state.setdefault('ticket_reads',[]).append(dict(request.url.params))
            return httpx.Response(403) if state['deny'] else httpx.Response(200,json=ticket)
        if path=='/api/v1/ticket_articles/by_ticket/101':
            return httpx.Response(200,json=state.get('articles',[{**articles[0],'type':state.get('channel','email')},*articles[1:]]))
        if path=='/api/v1/ticket_attachment/101/1/30':
            return httpx.Response(state.get('download_status',200),content=b'hello')
        if path=='/api/v1/users/30':return httpx.Response(200,json={'id':30,'firstname':'Synthetic','lastname':'Customer','email':state.get('customer_email','customer@example.invalid'),'phone':'','active':True})
        if path=='/api/v1/users/search':
            customer_30=dict(state.get('customer_30',{'id':30,'firstname':'Synthetic','lastname':'Customer','email':'customer@example.invalid','phone':'','note':'','vip':False,'active':True}))
            customer_30.setdefault('role_ids',[3])
            return httpx.Response(200,json=search_users([{'id':7,'active':True,'firstname':'Agent','role_ids':[2]},customer_30],request.url.params))
        if path=='/api/v1/groups':return httpx.Response(200,json=[{'id':1,'name':'Support','active':True},{'id':2,'name':'Other','active':True}])
        if path=='/api/v1/groups/1':return httpx.Response(200,json={'id':1,'email_address_id':1 if state['email'] else None})
        if path=='/api/v1/email_addresses/1':return httpx.Response(200,json=state.get('email_address',{'id':1,'email':'support@example.invalid','active':True}))
        if path=='/api/v1/ticket_states':return httpx.Response(200,json=[{'id':2,'name':'open','active':True},{'id':4,'name':'closed','active':True}])
        if path=='/api/v1/ticket_priorities':return httpx.Response(200,json=[{'id':2,'name':'2 normal','active':True}])
        return httpx.Response(404)
    client.app.state.native_transport=httpx.MockTransport(handler)
    def as_user(id):client.cookies.clear();client.cookies.set('desk_user',str(id))
    as_user(3)
    return client,{'Origin':config.public_origin,'X-Priyo-Request':'1'},state,as_user,sessions,engine


def test_native_ticket_queue_is_scoped_and_customer_accounts_denied(desk):
    c,h,state,as_user,*_=desk
    assert [r['id'] for r in c.get('/cx/desk/tickets').json()['items']]==[101]
    assert c.get('/cx/desk/tickets?group_id=2').status_code==403
    assert c.get('/cx/groups').json()==[{'id':1,'name':'Support','can_write':True}]
    as_user(8);assert c.get('/cx/groups').json()==[{'id':1,'name':'Support','can_write':False}]
    as_user(9);assert c.get('/cx/desk/tickets').status_code==403
    c.cookies.clear();assert c.get('/cx/desk/tickets').status_code==401


def test_conversation_renders_text_without_html_and_rechecks_live_access(desk):
    c,h,state,*_=desk
    context=c.get('/cx/desk/tickets/101').json()
    assert context['messages'][0]['body']=='Hello'
    assert context['can_reply_email'] is True
    state['deny']=True;assert c.get('/cx/desk/tickets/101').status_code==403


def test_private_note_is_native_csrf_authorized_and_idempotent(desk):
    c,h,state,as_user,sessions,_=desk
    data={'request_id':str(uuid4()),'mode':'note','body':'Only the team can read this.'}
    assert c.post('/cx/desk/tickets/101/messages',json=data).status_code==403
    first=c.post('/cx/desk/tickets/101/messages',json=data,headers=h)
    second=c.post('/cx/desk/tickets/101/messages',json=data,headers=h)
    assert first.status_code==second.status_code==200
    assert second.json()['duplicate'] is True and len(state['posts'])==1
    assert state['posts'][0]['internal'] is True and state['posts'][0]['type']=='note'
    assert c.post('/cx/desk/tickets/101/messages',json={**data,'body':'Different body'},headers=h).status_code==409
    with sessions() as db:
        receipt=db.get(NativeAction,data['request_id']);assert receipt.status=='posted' and receipt.article_id
        assert 'Only the team' not in str(receipt.__dict__)
    as_user(8);assert c.post('/cx/desk/tickets/101/messages',json={**data,'request_id':str(uuid4())},headers=h).status_code==403


def test_email_recipient_and_from_are_server_derived(desk):
    c,h,state,*_=desk
    data={'request_id':str(uuid4()),'mode':'email','body':'We are investigating.'}
    assert c.post('/cx/desk/tickets/101/messages',json={**data,'to':'attacker@example.invalid'},headers=h).status_code==422
    result=c.post('/cx/desk/tickets/101/messages',json=data,headers=h)
    assert result.status_code==200 and result.json()['delivery']=='queued'
    article=state['posts'][0];assert article['to']=='customer@example.invalid' and article['from']=='support@example.invalid' and article['internal'] is False
    state['email']=False;assert c.post('/cx/desk/tickets/101/messages',json={**data,'request_id':str(uuid4())},headers=h).status_code==409


def test_ambiguous_send_is_not_automatically_retried(desk):
    c,h,state,_,sessions,_=desk;state['timeout']=True
    data={'request_id':str(uuid4()),'mode':'note','body':'Synthetic interrupted request'}
    assert c.post('/cx/desk/tickets/101/messages',json=data,headers=h).status_code==409
    assert c.post('/cx/desk/tickets/101/messages',json=data,headers=h).status_code==409
    assert len(state['posts'])==1
    with sessions() as db:assert db.get(NativeAction,data['request_id']).status=='unknown'


def test_native_ticket_edits_reject_stale_and_forbidden_changes(desk):
    c,h,state,*_=desk
    data={'updated_at':'2026-11-25T14:00:00Z','priority_id':3}
    assert c.put('/cx/desk/tickets/101',headers=h,json={**data,'updated_at':'old'}).status_code==409
    assert c.put('/cx/desk/tickets/101',headers=h,json={**data,'group_id':2}).status_code==403
    assert c.put('/cx/desk/tickets/101',headers=h,json={**data,'customer_id':100}).status_code==422
    assert c.put('/cx/desk/tickets/101',headers=h,json=data).status_code==200
    assert state['writes']==[{'priority_id':3}]


def test_assignment_uses_native_department_eligibility_and_rechecks_revocation(desk):
    c,h,state,*_=desk
    data={'updated_at':'2026-11-25T14:00:00Z','owner_id':7}
    assert c.put('/cx/desk/tickets/101',headers=h,json=data).status_code==200
    state['assignee_meta']['form_meta']['dependencies']['group_id']['1']['owner_id']=[]
    assert c.put('/cx/desk/tickets/101',headers=h,json=data).status_code==422
    assert state['writes']==[{'owner_id':7}]
    assert c.put('/cx/desk/tickets/101',headers=h,json={**data,'owner_id':1}).status_code==200


@pytest.mark.parametrize('metadata',[{},None,{'form_meta':{'dependencies':None}},{'form_meta':{'dependencies':{'group_id':{'1':{'owner_id':['7']}}}}}])
def test_assignment_fails_closed_with_missing_or_invalid_native_eligibility(desk,metadata):
    c,h,state,*_=desk
    state['assignee_meta']=metadata
    response=c.put('/cx/desk/tickets/101',headers=h,json={'updated_at':'2026-11-25T14:00:00Z','owner_id':7})
    assert response.status_code==503
    assert not state['writes']


def test_revision_three_preserves_workspace_records(desk):
    c,h,state,_,sessions,engine=desk
    with sessions.begin() as db:
        db.add(WorkspaceRecord(id='preserved',kind='incidents',group_id=1,author_id=3,data={'title':'Preserve me'}))
        db.query(SchemaRevision).delete();db.add(SchemaRevision(version=2))
    NativeAction.__table__.drop(engine);migrate(engine)
    with sessions() as db:
        assert db.get(WorkspaceRecord,'preserved').data['title']=='Preserve me'
        assert list(db.scalars(select(SchemaRevision.version)))==[REVISION]
        assert db.get(NativeAction,'unused') is None


def test_postgres_concurrent_dispatch_never_posts_twice(desk):
    from concurrent.futures import ThreadPoolExecutor
    c,h,state,_,sessions,engine=desk
    if engine.dialect.name!='postgresql':pytest.skip('Requires PostgreSQL compare-and-swap behavior.')
    c.app.state.attachment_scanner = lambda content: None
    data={'request_id':str(uuid4()),'mode':'note','body':'Concurrent synthetic note',
          'attachments':[{'filename':'sample.txt','data':'aGVsbG8='}]}
    with ThreadPoolExecutor(max_workers=3) as pool:
        responses=list(pool.map(lambda _:c.post('/cx/desk/tickets/101/messages',headers=h,json=data),range(3)))
    assert all(r.status_code in (200,409) for r in responses)
    assert any(r.status_code==200 for r in responses)
    assert len(state['posts'])==1


def test_knowledge_locales_content_safety_and_live_permission_denial(desk):
    c,h,state,as_user,*_=desk
    state['knowledge_assets']={
        'KnowledgeBase::Answer':{'10':{'id':10,'category_id':20,'internal_at':'2026-11-25T00:00:00Z'}},
        'KnowledgeBase::Category':{'20':{'id':20}},
        'KnowledgeBase::Category::Translation':{'1':{'category_id':20,'kb_locale_id':1,'title':'Payments'},'2':{'category_id':20,'kb_locale_id':2,'title':'পেমেন্ট'}},
        'KnowledgeBase::Answer::Translation':{'11':{'id':11,'answer_id':10,'content_id':31,'kb_locale_id':1,'title':'Payment help'},'12':{'id':12,'answer_id':10,'content_id':32,'kb_locale_id':2,'title':'পেমেন্ট সহায়তা'}}}
    state['knowledge_contents']={'KnowledgeBase::Answer::Translation::Content':{'31':{'id':31,'body':'<p>Safe guidance</p><script>unsafe()</script>'}}}
    listing=c.get('/cx/desk/knowledge').json()['items']
    assert [(r['locale_id'],r['category']) for r in listing]==[(1,'Payments'),(2,'পেমেন্ট')]
    assert all('content_id' not in r for r in listing)
    assert len(c.get('/cx/desk/knowledge?q=পেমেন্ট').json()['items'])==1
    article=c.get('/cx/desk/knowledge/11')
    assert article.status_code==200 and article.json()['body']=='Safe guidance'
    assert state['knowledge_requests'][-1]=={'answer_translation_content_ids':[31]}
    assert c.get('/cx/desk/knowledge/12').status_code==403
    assert c.get('/cx/desk/knowledge/999').status_code==404
    state['knowledge_status']=403
    assert c.get('/cx/desk/knowledge/11').status_code==403
    as_user(9);assert c.get('/cx/desk/knowledge').status_code==403
    c.cookies.clear();assert c.get('/cx/desk/knowledge').status_code==401


def test_reports_use_native_counts_and_reject_invalid_results(desk):
    c,h,state,as_user,*_=desk
    response=c.get('/cx/desk/reports')
    assert response.status_code==200 and response.json()['counts']==state['counts']
    assert response.json()['scope']=='Tickets visible to your account'
    state['counts']['closed']='8'
    assert c.get('/cx/desk/reports').status_code==503
    as_user(9);assert c.get('/cx/desk/reports').status_code==403
    c.cookies.clear();assert c.get('/cx/desk/reports').status_code==401


def test_queue_report_links_use_matching_filters_and_recent_sort(desk):
    c,h,state,*_=desk
    for view in ('unassigned','high_priority'):
        state['searches'].clear()
        assert c.get('/cx/desk/tickets?view='+view).status_code==200
        queue=state['searches'][-1]
        assert queue['sort_by']=='updated_at' and queue['order_by']=='desc'
        assert c.get('/cx/desk/reports').status_code==200
        field='condition[ticket.owner_id][value][]' if view=='unassigned' else 'condition[ticket.priority_id][value][]'
        count=next(r for r in state['searches'][1:] if r.get(field)==('1' if view=='unassigned' else '3'))
        assert {k:v for k,v in queue.items() if k.startswith('condition[')}=={k:v for k,v in count.items() if k.startswith('condition[')}
    assert c.get('/cx/desk/tickets?view=invalid').status_code==422


def test_send_receipts_are_private_and_recheck_ticket_access(desk):
    c,h,state,as_user,*_=desk
    key=str(uuid4());data={'request_id':key,'mode':'note','body':'Receipt qualification'}
    assert c.get('/cx/desk/tickets/101/messages/'+key).status_code==404
    assert c.post('/cx/desk/tickets/101/messages',json=data,headers=h).status_code==200
    response=c.get('/cx/desk/tickets/101/messages/'+key)
    assert response.status_code==200
    assert response.json()=={'status':'posted','article_id':2,'delivery':'not_confirmed'}
    assert len(state['posts'])==1
    as_user(7);assert c.get('/cx/desk/tickets/101/messages/'+key).status_code==404
    as_user(3);state['deny']=True
    assert c.get('/cx/desk/tickets/101/messages/'+key).status_code==403
    state['deny']=False;state['timeout']=True
    key=str(uuid4())
    assert c.post('/cx/desk/tickets/101/messages',json={**data,'request_id':key},headers=h).status_code==409
    assert c.get('/cx/desk/tickets/101/messages/'+key).json()['status']=='unknown'
    assert len(state['posts'])==2


def test_create_ticket_is_native_scoped_idempotent_and_receipted(desk):
    c,h,state,as_user,sessions,*_=desk
    payload={'request_id':str(uuid4()),'title':'New synthetic case','body':'Private initial context','group_id':1,'customer_id':30,'kind':'note','priority_id':2}
    assert c.post('/cx/desk/tickets',json=payload).status_code==403
    assert c.post('/cx/desk/tickets',json={**payload,'group_id':2},headers=h).status_code==403
    assert c.post('/cx/desk/tickets',json={**payload,'to':'other@example.invalid'},headers=h).status_code==422
    first=c.post('/cx/desk/tickets',json=payload,headers=h);second=c.post('/cx/desk/tickets',json=payload,headers=h)
    assert first.status_code==second.status_code==200
    assert first.json()['ticket']['id']==201 and second.json()['duplicate'] is True
    assert len(state['created'])==1
    assert state['created'][0]['article']['internal'] is True and state['created'][0]['article']['type']=='note'
    assert c.get('/cx/desk/ticket-requests/'+payload['request_id']).json()['ticket']['id']==201
    assert c.post('/cx/desk/tickets',json={**payload,'title':'Different case'},headers=h).status_code==409
    with sessions() as db:
        receipt=db.get(NativeAction,payload['request_id']);assert receipt.ticket_id==201 and receipt.status=='posted'
        assert 'Private initial context' not in str(receipt.__dict__)
    as_user(7);assert c.get('/cx/desk/ticket-requests/'+payload['request_id']).status_code==404
    as_user(8);assert c.post('/cx/desk/tickets',json={**payload,'request_id':str(uuid4())},headers=h).status_code==403
    as_user(9);assert c.post('/cx/desk/tickets',json=payload,headers=h).status_code==403


def test_create_ticket_ambiguous_outcome_blocks_retry(desk):
    c,h,state,*_=desk;state['timeout']=True
    payload={'request_id':str(uuid4()),'title':'Synthetic call case','body':'A call already received.','group_id':1,'customer_id':30,'kind':'phone'}
    assert c.post('/cx/desk/tickets',json=payload,headers=h).status_code==409
    assert c.post('/cx/desk/tickets',json=payload,headers=h).status_code==409
    assert len(state['created'])==1
    assert state['created'][0]['article']['sender']=='Customer' and state['created'][0]['article']['internal'] is False
    assert c.get('/cx/desk/ticket-requests/'+payload['request_id']).json()=={'status':'unknown','ticket':None}


@pytest.mark.parametrize('kind',['note','email'])
def test_postgres_concurrent_creation_never_creates_twice(desk,kind):
    from concurrent.futures import ThreadPoolExecutor
    c,h,state,_,_,engine=desk
    if engine.dialect.name!='postgresql':pytest.skip('Requires PostgreSQL compare-and-swap behavior.')
    payload={'request_id':str(uuid4()),'title':'Concurrent synthetic case','body':'Only one case should exist.','group_id':1,'customer_id':30,'kind':kind}
    with ThreadPoolExecutor(max_workers=3) as pool:
        results=list(pool.map(lambda _:c.post('/cx/desk/tickets',json=payload,headers=h),range(3)))
    assert all(r.status_code in (200,409) for r in results) and any(r.status_code==200 for r in results)
    assert len(state['created'])==1


def test_malformed_native_success_is_uncertain_and_never_replayed(desk):
    c,h,state,*_=desk;state['invalid_write']=True
    message={'request_id':str(uuid4()),'mode':'note','body':'Synthetic malformed article response'}
    for _ in range(2):assert c.post('/cx/desk/tickets/101/messages',json=message,headers=h).status_code==409
    assert len(state['posts'])==1
    assert c.get('/cx/desk/tickets/101/messages/'+message['request_id']).json()['status']=='unknown'
    ticket={'request_id':str(uuid4()),'title':'Synthetic malformed case response','body':'Do not retry this creation.','group_id':1,'customer_id':30}
    for _ in range(2):assert c.post('/cx/desk/tickets',json=ticket,headers=h).status_code==409
    assert len(state['created'])==1
    assert c.get('/cx/desk/ticket-requests/'+ticket['request_id']).json()=={'status':'unknown','ticket':None}


@pytest.mark.parametrize(('mode', 'internal', 'delivery'), [('note', True, 'internal'), ('email', False, 'queued')])
def test_attachments_share_article_visibility_and_receipt(desk, mode, internal, delivery):
    c, h, state, _, sessions, _ = desk
    path = '/cx/desk/tickets/101/messages'
    scanned = []
    c.app.state.attachment_scanner = scanned.append
    data = {'request_id': str(uuid4()), 'mode': mode, 'body': 'Attached', 'attachments': [
        {'filename': 'নমুনা.txt', 'data': 'aGVsbG8='},
    ]}
    assert c.post(path, json=data, headers=h).json()['delivery'] == delivery
    assert c.post(path, json=data, headers=h).json()['duplicate'] is True
    assert scanned == [b'hello']
    [article] = state['posts']
    assert article['type'] == mode and article['internal'] is internal
    assert article['attachments'] == [{'filename': 'নমুনা.txt', 'data': 'aGVsbG8=', 'mime-type': 'text/plain'}]
    data['attachments'][0]['data'] = 'd29ybGQ='
    assert c.post(path, json=data, headers=h).status_code == 409
    assert len(state['posts']) == 1
    with sessions() as db:
        receipt = db.get(NativeAction, data['request_id'])
        assert receipt.status == 'posted' and len(receipt.fingerprint) == 64


def test_attachment_upload_blocks_before_native_write(desk):
    from fastapi import HTTPException

    c, h, state, as_user, sessions, _ = desk
    path = '/cx/desk/tickets/101/messages'
    data = {'request_id': str(uuid4()), 'mode': 'note', 'body': 'Draft', 'attachments': [
        {'filename': 'sample.txt', 'data': 'aGVsbG8='},
    ]}
    assert c.post(path, json=data, headers=h).status_code == 424

    def blocked(content):
        assert content == b'hello'
        raise HTTPException(422, 'Blocked by scanner.')

    c.app.state.attachment_scanner = blocked
    assert c.post(path, json=data, headers=h).json() == {'detail': 'Blocked by scanner.'}
    data['attachments'][0]['filename'] = '../sample.txt'
    assert c.post(path, json=data, headers=h).status_code == 422
    data['attachments'][0]['filename'] = 'sample.png'
    assert c.post(path, json=data, headers=h).status_code == 422
    data['attachments'][0]['data'] = 'private-data!'
    response = c.post(path, json=data, headers=h)
    assert response.status_code == 422 and 'private-data!' not in response.text
    data['attachments'] *= 4
    response = c.post(path, json=data, headers=h)
    assert response.status_code == 422 and 'private-data!' not in response.text
    as_user(8)
    data['attachments'] = []
    assert c.post(path, json=data, headers=h).status_code == 403
    assert state['posts'] == []
    with sessions() as db:
        assert db.get(NativeAction, data['request_id']) is None


def test_attachment_download_requires_live_ticket_article_and_file_access(desk):
    c, _, state, as_user, *_ = desk
    path = '/cx/desk/tickets/101/articles/1/attachments/30'
    assert c.get(path).status_code == 424
    assert c.get(path + '0').status_code == 404
    assert c.get(path.replace('/articles/1/', '/articles/2/')).status_code == 404
    scanned = []
    c.app.state.attachment_scanner = scanned.append
    response = c.get(path)
    assert response.content == b'hello'
    assert response.headers['content-type'] == 'application/octet-stream'
    assert response.headers['content-disposition'] == "attachment; filename*=UTF-8''sample.txt"
    assert response.headers['cache-control'] == 'no-store'
    assert response.headers['x-content-type-options'] == 'nosniff'
    assert scanned == [b'hello']
    state['download_status'] = 403
    assert c.get(path).status_code == 403
    state['deny'] = True
    assert c.get(path).status_code == 403
    as_user(9)
    assert c.get(path).status_code == 403
    assert scanned == [b'hello']


def test_channel_switch_to_non_email_blocks_outbound_attachments(desk):
    c, h, state, *_ = desk
    state['channel'] = 'facebook feed comment'
    detail = c.get('/cx/desk/tickets/101').json()
    assert detail['channel'] == 'facebook feed comment'
    assert detail['can_reply_email'] is False
    data = {'request_id': str(uuid4()), 'mode': 'email', 'body': 'Do not dispatch',
            'attachments': [{'filename': 'sample.txt', 'data': 'aGVsbG8='}]}
    assert c.post('/cx/desk/tickets/101/messages', json=data, headers=h).status_code == 409
    assert state['posts'] == []


def test_large_authorized_upload_has_its_own_request_limit(desk):
    import base64

    c, h, state, *_ = desk
    c.app.state.attachment_scanner = lambda content: None
    path = '/cx/desk/tickets/101/messages'
    data = {'request_id': str(uuid4()), 'mode': 'note', 'body': 'Large attachment', 'attachments': [
        {'filename': 'sample.txt', 'data': base64.b64encode(b'a' * (1024 * 1024)).decode('ascii')},
    ]}
    assert c.post(path, json=data, headers=h).status_code == 200
    assert len(state['posts']) == 1
    assert c.put('/cx/desk/tickets/101', json=data, headers=h).status_code == 413


def test_new_ticket_attachments_remain_on_the_private_first_article(desk):
    c, h, state, _, sessions, _ = desk
    scanned = []
    c.app.state.attachment_scanner = scanned.append
    payload = {'request_id': str(uuid4()), 'title': 'Attached context', 'body': 'Private details',
               'customer_id': 30, 'group_id': 1, 'attachments': [
                   {'filename': 'evidence.txt', 'data': 'aGVsbG8='},
               ]}
    assert c.post('/cx/desk/tickets', json={**payload, 'kind': 'phone'}, headers=h).status_code == 422
    assert state['created'] == [] and scanned == []
    first = c.post('/cx/desk/tickets', json=payload, headers=h)
    assert first.status_code == 200
    assert c.post('/cx/desk/tickets', json=payload, headers=h).json()['duplicate'] is True
    assert scanned == [b'hello']
    [ticket] = state['created']
    assert ticket['article']['internal'] is True and ticket['article']['sender'] == 'Agent'
    assert ticket['article']['attachments'][0]['mime-type'] == 'text/plain'
    receipt = c.get('/cx/desk/ticket-requests/' + payload['request_id']).json()
    assert receipt['status'] == 'posted' and receipt['ticket']['id'] == first.json()['ticket']['id']
    payload['attachments'][0]['data'] = 'd29ybGQ='
    assert c.post('/cx/desk/tickets', json=payload, headers=h).status_code == 409
    assert len(state['created']) == 1
    with sessions() as db:
        assert db.get(NativeAction, payload['request_id']).status == 'posted'


def test_new_ticket_upload_requires_scanner_before_reserving_a_write(desk):
    c, h, state, _, sessions, _ = desk
    payload = {'request_id': str(uuid4()), 'title': 'Attached context', 'body': 'Private details',
               'customer_id': 30, 'group_id': 1, 'attachments': [
                   {'filename': 'evidence.txt', 'data': 'aGVsbG8='},
               ]}
    assert c.post('/cx/desk/tickets', json=payload, headers=h).status_code == 424
    assert state['created'] == []
    with sessions() as db:
        assert db.get(NativeAction, payload['request_id']) is None


def test_chat_options_require_explicit_native_chat_permission(desk):
    client,headers,state,*_=desk
    client.cookies.clear()
    assert client.get('/cx/desk/live-chat').status_code==401
    client.cookies.set('desk_user','3')
    assert client.get('/cx/desk/live-chat').status_code==403
    state['chat_permission']=True
    assert client.get('/cx/desk/live-chat').json()=={'enabled':True,'websocket_path':'/ws'}
    state['chat_enabled']=False
    assert client.get('/cx/desk/live-chat').json()['enabled'] is False
    client.cookies.set('desk_user','9')
    assert client.get('/cx/desk/live-chat').status_code==403



def customer_payload():
    return {'request_id':str(uuid4()),'firstname':'নমুনা','lastname':'Customer','email':'new@example.invalid','phone':'+880 1700 000000'}


def test_customer_creation_has_one_native_write_and_private_receipt(desk):
    c,h,state,as_user,sessions,_=desk
    payload=customer_payload()
    assert c.post('/cx/desk/customers',json=payload).status_code==403
    first=c.post('/cx/desk/customers',json=payload,headers=h)
    assert first.status_code==200,first.text
    assert first.json()['customer']['id']==301
    assert c.post('/cx/desk/customers',json=payload,headers=h).json()['duplicate'] is True
    assert len(state['customer_posts'])==1
    written=state['customer_posts'][0]
    assert written['role_ids']==[3] and written['active'] is True
    assert not {'invite','password','group_ids','organization_id'}.intersection(written)
    assert c.get('/cx/desk/customer-requests/'+payload['request_id']).json()['customer']['id']==301
    with sessions() as db:
        receipt=db.get(CustomerCreation,payload['request_id'])
        assert receipt.status=='posted' and receipt.customer_id==301
        assert payload['email'] not in str(receipt.__dict__) and payload['phone'] not in str(receipt.__dict__)
    as_user(7)
    assert c.get('/cx/desk/customer-requests/'+payload['request_id']).status_code==404
    assert c.post('/cx/desk/customers',json=payload,headers=h).status_code==409


@pytest.mark.parametrize('actor',[8,9])
def test_customer_intake_denies_readonly_and_customer_accounts(desk,actor):
    c,h,state,as_user,*_=desk;as_user(actor)
    assert c.post('/cx/desk/customers',json=customer_payload(),headers=h).status_code==403
    assert not state['customer_posts']


@pytest.mark.parametrize('extra',[{'role_ids':[1]},{'password':'not-accepted'},{'invite':True},{'organization_id':1},{'email':'bad email'},{'firstname':'bad\nname'}])
def test_customer_intake_rejects_extra_privileges_and_invalid_contact(desk,extra):
    c,h,state,*_=desk
    assert c.post('/cx/desk/customers',json={**customer_payload(),**extra},headers=h).status_code==422
    assert not state['customer_posts']


@pytest.mark.parametrize('mode',['timeout','invalid_write','customer_reject'])
def test_customer_creation_never_replays_unconfirmed_write(desk,mode):
    c,h,state,*_=desk;state[mode]=True;payload=customer_payload()
    assert c.post('/cx/desk/customers',json=payload,headers=h).status_code==409
    assert c.post('/cx/desk/customers',json=payload,headers=h).status_code==409
    assert len(state['customer_posts'])==1
    saved=c.get('/cx/desk/customer-requests/'+payload['request_id']).json()
    assert saved['status']==('rejected' if mode=='customer_reject' else 'unknown') and saved['customer'] is None


def test_customer_creation_role_and_live_read_guards(desk):
    c,h,state,_,sessions,_=desk;payload=customer_payload()
    state['customer_roles'][0]['permissions'].append('admin')
    assert c.post('/cx/desk/customers',json=payload,headers=h).status_code==409
    assert not state['customer_posts']
    with sessions() as db:assert db.get(CustomerCreation,payload['request_id']) is None
    state['customer_roles'][0]['permissions'].remove('admin')
    assert c.post('/cx/desk/customers',json=payload,headers=h).status_code==200
    state['deny']=True
    assert c.get('/cx/desk/customer-requests/'+payload['request_id']).status_code==403
    assert c.post('/cx/desk/customers',json={**payload,'firstname':'Changed'},headers=h).status_code==409


def test_revision_four_preserves_native_receipts_and_customer_migration(desk):
    c,h,state,_,sessions,engine=desk
    with sessions.begin() as db:
        db.add(NativeAction(id='preserved-native',actor_id=3,ticket_id=101,fingerprint='x'*64,status='posted',article_id=4))
        db.query(SchemaRevision).delete();db.add(SchemaRevision(version=3))
    CustomerCreation.__table__.drop(engine);migrate(engine);migrate(engine)
    with sessions() as db:
        assert db.get(NativeAction,'preserved-native').article_id==4
        assert list(db.scalars(select(SchemaRevision.version)))==[REVISION]
        assert db.get(CustomerCreation,'missing') is None


def test_postgres_simultaneous_customer_creation_dispatches_once(desk):
    c,h,state,_,sessions,engine=desk
    if engine.dialect.name!='postgresql':pytest.skip('PostgreSQL concurrency qualification.')
    from concurrent.futures import ThreadPoolExecutor
    payload=customer_payload()
    with ThreadPoolExecutor(max_workers=3) as pool:
        replies=list(pool.map(lambda _:c.post('/cx/desk/customers',json=payload,headers=h),range(3)))
    assert all(r.status_code in (200,409) for r in replies)
    assert len(state['customer_posts'])==1
    assert c.post('/cx/desk/customers',json=payload,headers=h).json()['duplicate'] is True


def test_saved_replies_filter_by_current_department_and_recheck_live_access(desk):
    c,h,state,as_user,*_=desk
    state['saved_replies']=[
        {'id':1,'name':'Global','active':True,'group_ids':[],'content':'Hello'},
        {'id':2,'name':'Current','active':True,'group_ids':[1],'content':'Current team'},
        {'id':3,'name':'Other','active':True,'group_ids':[2],'content':'Other team'},
        {'id':4,'name':'Inactive','active':False,'group_ids':[],'content':'Do not use'},
    ]
    assert [r['id'] for r in c.get('/cx/desk/tickets/101/saved-replies?page=2').json()['items']]==[1,2]
    path,params=state['saved_reply_requests'][-1]
    assert path=='/api/v1/text_modules' and params=={'page':'2','per_page':'20','sort_by':'id','order_by':'asc'}
    assert c.get('/cx/desk/tickets/101/saved-replies/3').status_code==404
    assert c.get('/cx/desk/tickets/101/saved-replies/4').status_code==404
    assert c.get('/cx/desk/tickets/101/saved-replies/1').status_code==200
    state['saved_reply_status']=403
    assert c.get('/cx/desk/tickets/101/saved-replies/1').status_code==403
    state['saved_reply_status']=200;state['deny']=True
    assert c.get('/cx/desk/tickets/101/saved-replies/1').status_code==403
    state['deny']=False;as_user(8)
    assert c.get('/cx/desk/tickets/101/saved-replies').status_code==403
    as_user(9)
    assert c.get('/cx/desk/tickets/101/saved-replies/1').status_code==403
    assert not state['posts'] and not state['writes']


def test_saved_reply_is_plain_text_with_allowlisted_variables_and_no_evaluation(desk):
    c,h,state,*_=desk
    row={'id':1,'name':'Follow up','active':True,'group_ids':[],
         'content':'<p>Hello #{ticket.customer.firstname} &amp; team</p><script>steal()</script><p>Case #{ticket.number}: #{ticket.title}. #{user.fullname}</p>'}
    state['saved_replies']=[row]
    rendered=c.get('/cx/desk/tickets/101/saved-replies/1').json()
    assert rendered['body']=='Hello Synthetic & team\n\nCase 100101: Synthetic case. Test'
    assert rendered['insertable'] and rendered['format']=='plain_text'
    row['content']='#{config.secret} #{ticket.customer.password} #{__import__("os")}'
    blocked=c.get('/cx/desk/tickets/101/saved-replies/1').json()
    assert not blocked['insertable'] and 'config.secret' in blocked['unresolved']
    row['content']='<img src="private.png">'
    assert not c.get('/cx/desk/tickets/101/saved-replies/1').json()['insertable']
    row['content']='x'*40001
    assert not c.get('/cx/desk/tickets/101/saved-replies/1').json()['insertable']
    assert not state['posts'] and not state['writes']


def test_saved_reply_pagination_and_invalid_native_scope_fail_closed(desk):
    c,h,state,*_=desk
    state['saved_replies']=[{'id':i+1,'name':'Other team','active':True,'group_ids':[2],'content':'No'} for i in range(20)]
    assert c.get('/cx/desk/tickets/101/saved-replies').json()=={'items':[],'next_page':2}
    state['saved_replies']=[{'id':1,'name':'Missing group metadata','active':True,'content':'No'}]
    assert c.get('/cx/desk/tickets/101/saved-replies').status_code==503
    assert c.get('/cx/desk/tickets/101/saved-replies/1').status_code==503
    state['saved_replies']=[]
    assert c.get('/cx/desk/tickets/101/saved-replies').json()=={'items':[],'next_page':None}


def test_saved_reply_search_continues_across_native_pages_without_admin_endpoint(desk):
    c,h,state,*_=desk
    others=[{'id':i+1,'name':'Other team','active':True,'group_ids':[2],'content':'No'} for i in range(20)]
    state['saved_reply_pages']={i:others for i in range(1,6)}
    state['saved_reply_pages'][6]=[{'id':101,'name':'বাংলা উত্তর','keywords':'Followup','active':True,'group_ids':[],'content':'Yes'}]
    first=c.get('/cx/desk/tickets/101/saved-replies?q=FOLLOWUP').json()
    assert first=={'items':[],'next_page':6}
    later=c.get('/cx/desk/tickets/101/saved-replies?q=FOLLOWUP&page=6').json()
    assert later=={'items':[{'id':101,'name':'বাংলা উত্তর'}],'next_page':None}
    assert len(state['saved_reply_requests'])==6
    assert all(path=='/api/v1/text_modules' for path,_ in state['saved_reply_requests'])


def test_knowledge_insertion_filters_public_audience_and_guards_case_access(desk):
    c,h,state,as_user,*_=desk
    state['knowledge_assets']={
        'KnowledgeBaseAnswer':{str(i):{'id':i,'category_id':1,**status} for i,status in enumerate([
            {'published_at':'2026-01-01T00:00:00Z'},
            {'internal_at':'2026-01-01T00:00:00Z'},
            {'published_at':'2999-01-01T00:00:00Z'},
            {'published_at':'2026-01-01T00:00:00Z','archived_at':'2026-01-02T00:00:00Z'},
        ],1)},
        'KnowledgeBaseAnswerTranslation':{str(i):{'id':i,'answer_id':i,'content_id':i,'title':'Article '+str(i)} for i in range(1,5)}}
    state['knowledge_contents']={'KnowledgeBaseAnswerTranslationContent':{str(i):{'id':i,'body':'<p>Article '+str(i)+' body</p>'} for i in range(1,5)}}
    prefix='/cx/desk/tickets/101/knowledge-inserts'
    assert [r['id'] for r in c.get(prefix+'?mode=email').json()['items']]==[1]
    assert [r['id'] for r in c.get(prefix+'?mode=note').json()['items']]==[1,2,3]
    public=c.get(prefix+'/1?mode=email').json()
    assert public['insertable'] and public['body']=='Article 1 body' and not public['restricted']
    internal=c.get(prefix+'/2?mode=note').json()
    assert internal['insertable'] and internal['restricted'] and internal['visibility']=='internal'
    assert c.get(prefix+'/2?mode=email').status_code==404
    assert c.get(prefix+'/3?mode=email').status_code==404
    assert c.get(prefix+'/4?mode=note').status_code==404
    state['knowledge_assets']['KnowledgeBaseAnswer']['1']['published_at']=None
    assert c.get(prefix+'/1?mode=email').status_code==404
    state['knowledge_status']=403
    assert c.get(prefix+'/2?mode=note').status_code==403
    state['knowledge_status']=200;state['deny']=True
    assert c.get(prefix+'?mode=note').status_code==403
    state['deny']=False;as_user(8)
    assert c.get(prefix+'/1?mode=note').status_code==403
    as_user(9)
    assert c.get(prefix+'?mode=note').status_code==403
    assert not state['posts'] and not state['writes']


@pytest.mark.parametrize('stamp',['2999-01-01T00:00:00Z','2026-01-01T00:00:00','not-a-date',True,None])
def test_knowledge_insertion_never_treats_uncertain_publication_as_public(stamp):
    from priyo_bridge.knowledge_insert import effective_visibility
    assert effective_visibility({'published_at':stamp})!='public'


def test_pending_queue_is_distinct_from_open_and_closed(desk):
    c,h,state,*_=desk
    expected={'open':['1','2'],'pending':['3','5'],'closed':['4']}
    for view,states in expected.items():
        assert c.get('/cx/desk/tickets?view='+view).status_code==200
        assert state['searches'][-1]['query']=='*'
        assert state['searches'][-1]['state_ids']==states
    assert c.get('/cx/desk/reports').status_code==200
    assert any(r['state_ids']==expected['open'] and r.get('only_total_count')=='true' for r in state['searches'])


def test_source_filters_use_native_creation_channel_and_keep_other_filters(desk):
    c,h,state,as_user,*_=desk
    for source,ids in {'email':['1'],'whatsapp':['2'],'facebook':['3','4'],'messenger':['5']}.items():
        r=c.get('/cx/desk/tickets',params={'source':source,'view':'pending','group_id':1,'customer_id':30,'page':2})
        assert r.status_code==200
        params=state['searches'][-1]
        assert params['query']=='*'
        assert params['condition[ticket.create_article_type_id][operator]']=='is'
        assert params['source_type_ids']==ids
        assert params['condition[ticket.state_id][value][]']=='3'
        assert params['condition[ticket.group_id][value][]']=='1'
        assert params['condition[ticket.customer_id][value][]']=='30'
        assert params['page']=='2'
    assert c.get('/cx/desk/tickets?source=unknown').status_code==422
    assert c.get('/cx/desk/tickets?source=email&group_id=2').status_code==403
    state['filter_metadata']={}
    assert c.get('/cx/desk/tickets?source=email').status_code==503
    as_user(9);assert c.get('/cx/desk/tickets?source=email').status_code==403


def test_chat_source_filter_maps_to_native_chat_article_type(desk):
    c, h, state, as_user, *_ = desk
    state['filter_metadata'] = {'config': {'chat': True}, 'assets': {'TicketArticleType': {str(i): {'id': i, 'name': name} for i, name in enumerate(['email', 'whatsapp message', 'facebook feed post', 'facebook feed comment', 'facebook direct-message', 'telegram personal-message', 'sms', 'phone', 'web', 'twitter status', 'twitter direct-message', 'note', 'chat'], 1)}, 'TicketStateType': {str(i): {'id': i, 'name': name} for i, name in enumerate(['new', 'open', 'pending reminder', 'closed', 'pending action'], 1)}, 'TicketState': {str(i): {'id': i, 'state_type_id': i} for i in range(1, 6)}}}
    r = c.get('/cx/desk/tickets', params={'source': 'chat', 'view': 'all'})
    assert r.status_code == 200
    params = state['searches'][-1]
    assert params['condition[ticket.create_article_type_id][operator]'] == 'is'
    assert params['source_type_ids'] == ['13']
    assert c.get('/cx/desk/tickets?source=unknown').status_code == 422


def test_structured_case_lookup_and_plain_search_preserve_scope(desk):
    c,h,state,*_=desk
    assert c.get('/cx/desk/tickets',params={'view':'all','q':'id:101','group_id':1,'customer_id':30}).status_code==200
    params=state['searches'][-1]
    assert params['query']=='*' and params['condition[ticket.id][value][]']=='101'
    assert params['condition[ticket.group_id][value][]']=='1'
    assert params['condition[ticket.customer_id][value][]']=='30'
    assert c.get('/cx/desk/tickets',params={'view':'mine','q':'পেমেন্ট'}).status_code==200
    params=state['searches'][-1]
    assert params['query']=='পেমেন্ট' and params['condition[ticket.owner_id][value][]']=='3'
    assert params['state_ids']==['1','2','3','5']


def test_queue_metadata_failure_and_negative_counts_fail_closed(desk):
    c,h,state,*_=desk
    state['counts']['closed']=-1
    assert c.get('/cx/desk/reports').status_code==503
    state['filter_metadata']={}
    assert c.get('/cx/desk/tickets?view=open').status_code==503
    assert c.get('/cx/desk/reports').status_code==503


def test_outgoing_first_email_uses_native_envelope_and_one_scanned_write(desk):
    c,h,state,as_user,sessions,_=desk
    scanned=[];c.app.state.attachment_scanner=scanned.append
    assert c.get('/cx/desk/new-ticket-email?group_id=1').json()=={'email_from':'support@example.invalid'}
    assert c.get('/cx/desk/new-ticket-email?group_id=2').status_code==403
    payload={'request_id':str(uuid4()),'title':'নতুন email','body':'Customer-visible first message','group_id':1,'customer_id':30,'kind':'email','attachments':[{'filename':'context.txt','data':'aGVsbG8='}]}
    assert c.post('/cx/desk/tickets',json={**payload,'from':'other@example.invalid'},headers=h).status_code==422
    first=c.post('/cx/desk/tickets',json=payload,headers=h)
    repeated=c.post('/cx/desk/tickets',json=payload,headers=h)
    assert first.status_code==repeated.status_code==200 and repeated.json()['duplicate']
    assert first.json()['delivery']==repeated.json()['delivery']=='queued'
    assert len(state['created'])==1 and scanned==[b'hello']
    created=state['created'][0];article=created['article']
    assert created['state']=='open'
    assert article['type']=='email' and article['sender']=='Agent' and article['internal'] is False
    assert article['from']=='support@example.invalid' and article['to']=='customer@example.invalid'
    assert article['attachments'][0]['data']=='aGVsbG8='
    assert c.get('/cx/desk/ticket-requests/'+payload['request_id']).json()['ticket']['id']==first.json()['ticket']['id']
    as_user(7);assert c.get('/cx/desk/ticket-requests/'+payload['request_id']).status_code==404
    as_user(8);assert c.get('/cx/desk/new-ticket-email?group_id=1').status_code==403


@pytest.mark.parametrize('address',[{'active':False,'email':'support@example.invalid'},{'active':True,'email':'one@example.invalid,two@example.invalid'},{'active':True,'email':'support@example.invalid\r\nBcc:bad@example.invalid'},{}])
def test_new_email_fails_closed_before_reservation_when_sender_is_invalid(desk,address):
    c,h,state,_,sessions,_=desk;state['email_address']=address
    assert c.get('/cx/desk/new-ticket-email?group_id=1').json()=={'email_from':None}
    payload={'request_id':str(uuid4()),'title':'New email','body':'Hello','group_id':1,'customer_id':30,'kind':'email'}
    assert c.post('/cx/desk/tickets',json=payload,headers=h).status_code==422
    assert not state['created']
    with sessions() as db:assert db.get(NativeAction,payload['request_id']) is None


@pytest.mark.parametrize('recipient',['',None,'one@example.invalid;two@example.invalid','Customer <one@example.invalid>','one@example.invalid\nBcc:bad@example.invalid'])
def test_new_email_requires_a_single_native_customer_address(desk,recipient):
    c,h,state,*_=desk;state['customer_email']=recipient
    payload={'request_id':str(uuid4()),'title':'New email','body':'Hello','group_id':1,'customer_id':30,'kind':'email'}
    assert c.post('/cx/desk/tickets',json=payload,headers=h).status_code==422
    assert not state['created']


def test_ambiguous_first_email_never_replays(desk):
    c,h,state,*_=desk;state['timeout']=True
    payload={'request_id':str(uuid4()),'title':'New email','body':'Hello','group_id':1,'customer_id':30,'kind':'email'}
    assert c.post('/cx/desk/tickets',json=payload,headers=h).status_code==409
    assert c.post('/cx/desk/tickets',json=payload,headers=h).status_code==409
    assert c.get('/cx/desk/ticket-requests/'+payload['request_id']).json()['status']=='unknown'
    assert len(state['created'])==1


def test_new_email_rechecks_sender_on_submit_and_rejects_subject_controls(desk):
    c,h,state,*_=desk
    payload={'request_id':str(uuid4()),'title':'New email','body':'Hello','group_id':1,'customer_id':30,'kind':'email'}
    assert c.get('/cx/desk/new-ticket-email?group_id=1').json()['email_from']
    state['email']=False
    assert c.post('/cx/desk/tickets',json=payload,headers=h).status_code==422
    state['email']=True
    assert c.post('/cx/desk/tickets',json={**payload,'title':'Hello\r\nBcc:bad@example.invalid'},headers=h).status_code==422
    assert not state['created']


def test_agent_initiated_email_enables_followup_without_overriding_inbound_channel(desk):
    c,h,state,*_=desk
    state['articles']=[{'id':1,'type':'email','sender':'Agent','internal':False,'body':'Hello'}]
    context=c.get('/cx/desk/tickets/101').json()
    assert context['channel']=='email' and context['can_reply_email']
    state['articles'].append({'id':2,'type':'whatsapp message','sender':'Customer','internal':False,'body':'Reply'})
    context=c.get('/cx/desk/tickets/101').json()
    assert context['channel']=='whatsapp message' and not context['can_reply_email']


def test_outgoing_first_email_requires_scan_before_reserving(desk):
    c,h,state,_,sessions,_=desk
    payload={'request_id':str(uuid4()),'title':'Email with file','body':'Hello','group_id':1,'customer_id':30,'kind':'email','attachments':[{'filename':'context.txt','data':'aGVsbG8='}]}
    assert c.post('/cx/desk/tickets',json=payload,headers=h).status_code==424
    assert not state['created']
    with sessions() as db:assert db.get(NativeAction,payload['request_id']) is None


def test_email_attempt_metadata_is_scoped_and_raw_diagnostics_are_not_exposed(desk):
    c,h,state,*_=desk
    state['articles']=[{'id':1,'type':'email','sender':'Agent','internal':False,'body':'Hello','preferences':{'delivery_status':'fail','delivery_retry':1,'delivery_status_message':'sensitive SMTP configuration','delivery_status_date':'2026-11-28T12:00:00Z'}}]
    response=c.get('/cx/desk/tickets/101')
    assert response.status_code==200
    assert response.json()['messages'][0]['delivery']=={'status':'attempt_failed','attempts':1,'updated_at':'2026-11-28T12:00:00Z'}
    assert 'sensitive SMTP' not in response.text and 'preferences' not in response.json()['messages'][0]
    state['deny']=True
    assert c.get('/cx/desk/tickets/101').status_code==403


def test_portal_customer_session_does_not_relax_staff_authorization(desk):
    c,h,state,as_user,*_=desk
    as_user(9)
    assert c.get('/cx/portal/me').json()['id']==9
    assert c.get('/cx/desk/tickets?permission=ticket.customer&required_permission=ticket.customer').status_code==403
    assert c.get('/cx/me?permission=ticket.customer').status_code==403
    assert c.get('/cx/groups').status_code==403
    invalid = c.post('/cx/portal/tickets',headers=h,json={'title':'Missing required fields'})
    assert invalid.status_code==422 and 'Missing required fields' not in invalid.text
    as_user(7);assert c.get('/cx/portal/me').status_code==403
    c.cookies.clear();assert c.get('/cx/portal/me').status_code==401


def test_portal_search_is_own_customer_scoped_and_does_not_return_staff_fields(desk):
    c,h,state,as_user,*_=desk;as_user(9);state['ticket']['customer_id']=9
    result=c.get('/cx/portal/tickets?q=নমুনা&page=2')
    assert result.status_code==200
    assert [row['id'] for row in result.json()['items']]==[101]
    row=result.json()['items'][0]
    assert 'owner_id' not in row and 'customer_id' not in row and 'group_id' not in row
    search=state['searches'][-1]
    assert search['condition[ticket.customer_id][operator]']=='is' and search['condition[ticket.customer_id][value][]']=='9'
    assert search['query']=='নমুনা' and search['page']=='2' and search['per_page']=='20'
    state['ticket']['customer_id']=30
    assert c.get('/cx/portal/tickets').json()=={'items':[],'next_page':None}


def test_portal_detail_excludes_private_missing_visibility_and_other_case_articles(desk):
    c,h,state,as_user,*_=desk;as_user(9);state['ticket']['customer_id']=9
    base={'ticket_id':101,'type':'email','sender':'Agent','body':'Public text','internal':False,'attachments':[]}
    state['articles']=[{**base,'id':1,'content_type':'text/html','body':'<p>Public</p><script>secret()</script>','preferences':{'delivery_status_message':'private diagnostics'}},{**base,'id':2,'internal':True,'body':'Private note'},{**base,'id':3,'internal':None,'body':'Unknown visibility'},{**base,'id':4,'ticket_id':202,'body':'Other customer'}]
    result=c.get('/cx/portal/tickets/101')
    assert result.status_code==200
    assert result.json()['messages']==[{'id':1,'created_at':None,'from':None,'type':'email','sender':'Agent','body':'Public','attachments':[]}]
    assert 'Private note' not in result.text and 'private diagnostics' not in result.text
    state['ticket']['customer_id']=30
    assert c.get('/cx/portal/tickets/101').status_code==404
    state['ticket']['customer_id']=9;state['deny']=True
    assert c.get('/cx/portal/tickets/101').status_code==404


def test_portal_download_requires_current_ownership_public_article_and_scan(desk):
    c,h,state,as_user,*_=desk;as_user(9);state['ticket']['customer_id']=9
    url='/cx/portal/tickets/101/articles/1/attachments/30'
    assert c.get(url).status_code==424
    scanned=[];c.app.state.attachment_scanner=scanned.append
    file=c.get(url)
    assert file.status_code==200 and file.content==b'hello' and scanned==[b'hello']
    assert file.headers['content-disposition'].startswith('attachment;')
    state['articles']=[{'id':1,'ticket_id':101,'type':'note','internal':True,'body':'Private','attachments':[{'id':30,'filename':'private.txt'}]}]
    assert c.get(url).status_code==404
    assert scanned==[b'hello']
    state['articles'][0]['internal']=False;state['ticket']['customer_id']=30
    assert c.get(url).status_code==404 and scanned==[b'hello']


@pytest.mark.parametrize('override', [[], {'id': True}, {'id': 0}, {'id': -1}, {'active': 'true'}, {'role_ids': {}}, {'role_ids': [True]}, {'preferences': []}, {'group_ids': []}])
def test_session_rejects_malformed_identity_before_portal_access(desk, override):
    c,h,state,as_user,*_=desk;as_user(9)
    baseline={'id':9,'active':True,'firstname':'Customer','role_ids':[3],'group_ids':{}}
    state['session_user']={**baseline,**override} if isinstance(override,dict) else override
    assert c.get('/cx/portal/me').status_code in (403,503)
    assert c.get('/cx/desk/tickets').status_code in (403,503)
    assert state['posts']==[]


@pytest.mark.parametrize('role', [[], {'active':'true','permissions':['ticket.customer']}, {'active':True,'permissions':'ticket.customer'}, {'active':True,'permissions':[{'name':'ticket.customer'}]}])
def test_session_rejects_malformed_role_permissions(desk, role):
    c,h,state,as_user,*_=desk;as_user(9);state['session_role']=role
    assert c.get('/cx/portal/me').status_code==503
    assert c.get('/cx/desk/tickets').status_code==503


@pytest.mark.parametrize('metadata', [True, {'id':30}, [None], ['30']])
def test_portal_invalid_attachment_metadata_fails_before_download(desk, metadata):
    c,h,state,as_user,*_=desk;as_user(9);state['ticket']['customer_id']=9
    state['articles']=[{'id':1,'ticket_id':101,'internal':False,'body':'Public','attachments':metadata}]
    scanned=[];c.app.state.attachment_scanner=scanned.append
    assert c.get('/cx/portal/tickets/101').status_code==503
    assert c.get('/cx/portal/tickets/101/articles/1/attachments/30').status_code==503
    assert scanned==[]


def test_customer_scoped_permission_ids_resolve_live_session_assets_without_staff_access(desk):
    c,h,state,as_user,*_=desk;as_user(9)
    state['session_role']={'id':3,'active':True,'permission_ids':[70]}
    state['auth_session']={'session':{'id':9},'assets':{'Permission':{'70':{'id':70,'name':'ticket.customer','active':True},'71':{'id':71,'name':'ticket.agent','active':True}}}}
    assert c.get('/cx/portal/me').status_code==200
    assert c.get('/cx/me').status_code==403
    # An unrelated staff permission in the catalogue must never be granted.
    state['auth_session']['assets']['Permission']['70']['active']=False
    assert c.get('/cx/portal/me').status_code==403
    state['auth_session']['assets']['Permission']['70']['active']=True
    state['session_role']['active']=False
    assert c.get('/cx/portal/me').status_code==403


@pytest.mark.parametrize('session', [{}, {'session':{'id':8},'assets':{'Permission':{}}}, {'session':{'id':True},'assets':{'Permission':{}}}, {'session':{'id':9},'assets':{'Permission':[]}}, {'session':{'id':9},'assets':{'Permission':{}}}, {'session':{'id':9},'assets':{'Permission':{'70':{'id':71,'name':'ticket.customer','active':True}}}}])
def test_customer_permission_resolution_rejects_mismatch_missing_or_malformed_assets(desk, session):
    c,h,state,as_user,*_=desk;as_user(9)
    state['session_role']={'id':3,'active':True,'permission_ids':[70]};state['auth_session']=session
    assert c.get('/cx/portal/me').status_code==503
    assert state['posts']==[]


def test_customer_public_reply_is_native_scoped_scanned_and_duplicate_protected(desk):
    from priyo_bridge.portal_reply import receipt_key
    c,h,state,as_user,sessions,_=desk;as_user(9);state['ticket']['customer_id']=9
    import base64
    data={'request_id':str(uuid4()),'body':'Customer follow-up — নমুনা','attachments':[{'filename':'reply.txt','data':base64.b64encode(b'public fixture').decode()}]}
    url='/cx/portal/tickets/101/messages'
    assert c.post(url,json=data).status_code==403
    assert c.post(url,headers=h,json=data).status_code==424
    with sessions() as db:assert db.get(NativeAction,receipt_key(data['request_id'])) is None
    scanned=[];c.app.state.attachment_scanner=scanned.append
    first=c.post(url,headers=h,json=data);assert first.status_code==200
    second=c.post(url,headers=h,json=data);assert second.status_code==200 and second.json()['duplicate']
    assert len(state['posts'])==1 and scanned==[b'public fixture']
    article=state['posts'][0]
    assert article['type']=='web' and article['sender']=='Customer' and article['internal'] is False
    assert article['attachments'][0]['mime-type']=='text/plain'
    assert first.json()['delivery']=='recorded'
    assert c.get(url+'/'+data['request_id']).json()['article_id']==first.json()['article_id']
    assert c.post(url,headers=h,json={**data,'body':'Changed'}).status_code==409
    with sessions() as db:
        action=db.get(NativeAction,receipt_key(data['request_id']));assert action.actor_id==9 and action.status=='posted'
        assert data['body'] not in str(action.__dict__)
    # Native edits to private visibility revoke receipt access as well as reads.
    state['articles']=[{**article,'id':first.json()['article_id'],'created_by_id':9,'internal':True}]
    assert c.get(url+'/'+data['request_id']).status_code==404
    assert c.post(url,headers=h,json=data).status_code==404
    assert len(state['posts'])==1


@pytest.mark.parametrize('extra', [{'internal':True},{'sender':'Agent'},{'type':'email'},{'to':'other@example.invalid'},{'mode':'note'}])
def test_customer_reply_cannot_select_visibility_sender_or_envelope(desk, extra):
    c,h,state,as_user,*_=desk;as_user(9);state['ticket']['customer_id']=9
    secret='Private attempt data'
    response=c.post('/cx/portal/tickets/101/messages',headers=h,json={'request_id':str(uuid4()),'body':secret,**extra})
    assert response.status_code==422 and secret not in response.text
    assert state['posts']==[]


def test_customer_reply_unknown_outcome_never_replays_and_ownership_revokes_receipt(desk):
    c,h,state,as_user,*_=desk;as_user(9);state['ticket']['customer_id']=9;state['timeout']=True
    data={'request_id':str(uuid4()),'body':'Uncertain public reply'};url='/cx/portal/tickets/101/messages'
    assert c.post(url,headers=h,json=data).status_code==409
    assert c.post(url,headers=h,json=data).status_code==409
    assert len(state['posts'])==1
    assert c.get(url+'/'+data['request_id']).json()=={'status':'unknown','article_id':None,'delivery':'not_confirmed'}
    state['ticket']['customer_id']=30
    assert c.get(url+'/'+data['request_id']).status_code==404
    assert c.post(url,headers=h,json=data).status_code==404
    as_user(7);assert c.get(url+'/'+data['request_id']).status_code==403
    assert len(state['posts'])==1


def test_agent_public_web_reply_is_distinct_from_private_note_and_email(desk):
    c,h,state,*_=desk;state['channel']='web'
    context=c.get('/cx/desk/tickets/101').json();assert context['can_reply_web'] and not context['can_reply_email']
    data={'request_id':str(uuid4()),'body':'Visible in your support request','mode':'web'}
    first=c.post('/cx/desk/tickets/101/messages',headers=h,json=data)
    assert first.status_code==200 and first.json()['delivery']=='recorded'
    assert state['posts'][0]['internal'] is False and state['posts'][0]['sender']=='Agent' and state['posts'][0]['type']=='web'
    assert c.post('/cx/desk/tickets/101/messages',headers=h,json=data).json()['duplicate']
    state['channel']='whatsapp message'
    assert c.post('/cx/desk/tickets/101/messages',headers=h,json={**data,'request_id':str(uuid4())}).status_code==409
    assert len(state['posts'])==1


def test_postgres_customer_reply_concurrent_dispatch_posts_once(desk):
    from concurrent.futures import ThreadPoolExecutor
    c,h,state,as_user,_,engine=desk
    if engine.dialect.name!='postgresql':pytest.skip('Requires PostgreSQL compare-and-swap behavior.')
    as_user(9);state['ticket']['customer_id']=9;c.app.state.attachment_scanner=lambda content:None
    data={'request_id':str(uuid4()),'body':'Concurrent customer follow-up','attachments':[{'filename':'sample.txt','data':'aGVsbG8='}]}
    with ThreadPoolExecutor(max_workers=3) as pool:
        responses=list(pool.map(lambda _:c.post('/cx/portal/tickets/101/messages',headers=h,json=data),range(3)))
    assert all(r.status_code in (200,409) for r in responses) and any(r.status_code==200 for r in responses)
    assert len(state['posts'])==1


def test_customer_reply_malformed_success_is_unknown_and_cannot_replay(desk):
    c,h,state,as_user,*_=desk;as_user(9);state['ticket']['customer_id']=9;state['invalid_write']=True
    data={'request_id':str(uuid4()),'body':'Unconfirmed customer reply'};url='/cx/portal/tickets/101/messages'
    assert c.post(url,headers=h,json=data).status_code==409
    assert c.post(url,headers=h,json=data).status_code==409
    assert len(state['posts'])==1 and c.get(url+'/'+data['request_id']).json()['status']=='unknown'


def test_customer_reply_receipt_namespace_cannot_read_staff_private_receipt(desk):
    c,h,state,as_user,sessions,_=desk;as_user(9);state['ticket']['customer_id']=9
    request_id=str(uuid4())
    with sessions() as db:
        db.add(NativeAction(id=request_id,actor_id=9,ticket_id=101,fingerprint='a'*64,status='posted',article_id=99));db.commit()
    assert c.get('/cx/portal/tickets/101/messages/'+request_id).status_code==404


def test_customer_detail_requests_native_expanded_status_and_current_file_capability(desk):
    c,h,state,as_user,*_=desk;as_user(9);state['ticket']['customer_id']=9
    response=c.get('/cx/portal/tickets/101')
    assert response.status_code==200 and response.json()['ticket']['state']=='open'
    assert state['ticket_reads'][-1]=={'expand':'true'}
    assert response.json()['attachment_uploads'] is False
    c.app.state.attachment_scanner=lambda content:None
    assert c.get('/cx/portal/tickets/101').json()['attachment_uploads'] is True


def test_portal_creation_is_scoped_and_has_an_actor_private_receipt(desk):
    c, headers, state, as_user, sessions, _ = desk
    as_user(9)
    url = '/cx/portal/tickets'
    payload = {'request_id': str(uuid4()), 'title': 'New request', 'body': 'Customer message', 'group_id': 1,
               'attachments': [{'filename': 'context.txt', 'data': 'aGVsbG8='}]}
    scanned = []
    c.app.state.attachment_scanner = scanned.append
    # Wave 3 G3: request-options also carries the truthful scanner state.
    assert c.get('/cx/portal/request-options').json() == {
        'groups': [{'id': 1, 'name': 'Support'}], 'attachment_uploads': True, 'forms': [],
        'attachment_scanner': {'configured': True, 'state': 'ready',
                               'detail': 'Files are checked by the malware scanner when uploaded and again before download. '
                                         'A file that cannot be checked is not accepted or released.'},
    }
    assert c.post(url, json=payload).status_code == 403
    assert c.post(url, headers=headers, json={**payload, 'customer_id': 30}).status_code == 422
    assert c.post(url, headers=headers, json={**payload, 'group_id': 2}).status_code == 422
    assert not state['created']

    first = c.post(url, headers=headers, json=payload)
    assert first.status_code == 200, first.text
    assert first.json()['ticket']['id'] == 201
    assert 'customer_id' not in first.json()['ticket']
    native, = state['created']
    assert native['customer_id'] == 9
    article = native['article']
    assert (article['type'], article['sender'], article['internal']) == ('web', 'Customer', False)
    assert article['attachments'][0]['data'] == 'aGVsbG8='
    assert scanned[-1] == b'hello'

    state['portal_config'] = {'customer_ticket_create': False}
    assert c.get('/cx/portal/request-options').json()['groups'] == []
    assert c.post(url, headers=headers, json={**payload, 'request_id': str(uuid4())}).status_code == 422
    assert c.post(url, headers=headers, json=payload).json()['duplicate'] is True
    assert c.post(url, headers=headers, json={**payload, 'body': 'Edited'}).status_code == 409
    assert len(state['created']) == 1
    receipt_url = '/cx/portal/ticket-requests/'+payload['request_id']
    assert c.get(receipt_url).json()['ticket']['id'] == 201
    with sessions() as db:
        assert db.get(NativeAction, payload['request_id']) is None
    as_user(7)
    assert c.get(receipt_url).status_code == 403
    assert c.post(url, headers=headers, json=payload).status_code == 403
    as_user(9)
    native['customer_id'] = 30
    assert c.get(receipt_url).status_code == 404


@pytest.mark.parametrize('failure', ['timeout', 'invalid_write'])
def test_portal_creation_never_replays_an_unconfirmed_native_write(desk, failure):
    c, headers, state, as_user, *_ = desk
    as_user(9)
    state[failure] = True
    payload = {'request_id': str(uuid4()), 'title': 'New request', 'body': 'Uncertain save', 'group_id': 1}
    url = '/cx/portal/tickets'
    for _ in range(2):
        assert c.post(url, headers=headers, json=payload).status_code == 409
    assert len(state['created']) == 1
    assert c.get('/cx/portal/ticket-requests/'+payload['request_id']).json() == {'status': 'unknown', 'ticket': None}


def test_postgres_portal_creation_concurrent_dispatch_posts_once(desk):
    from concurrent.futures import ThreadPoolExecutor

    c, headers, state, as_user, _, engine = desk
    if engine.dialect.name != 'postgresql':
        pytest.skip('Requires PostgreSQL compare-and-swap behavior.')
    as_user(9)
    payload = {'request_id': str(uuid4()), 'title': 'New request', 'body': 'Concurrent submissions', 'group_id': 1}
    with ThreadPoolExecutor(max_workers=3) as pool:
        replies = list(pool.map(lambda _: c.post('/cx/portal/tickets', headers=headers, json=payload), range(3)))
    assert all(reply.status_code in (200, 409) for reply in replies)
    assert any(reply.status_code == 200 for reply in replies)
    assert len(state['created']) == 1


@pytest.mark.parametrize(('status', 'headers', 'available'), [
    (302, {'Location': '/help/en-us'}, True),
    (200, {'Content-Type': 'text/html; charset=utf-8'}, True),
    (404, {}, False),
    (503, {}, False),
])
def test_portal_help_availability_uses_guest_access(system, status, headers, available):
    c, *_ = system

    def public_help(request):
        assert request.url.path == '/help'
        assert 'cookie' not in request.headers and 'authorization' not in request.headers
        assert not request.url.query
        return httpx.Response(status, headers=headers)

    c.app.state.native_transport = httpx.MockTransport(public_help)
    c.cookies.set('customer_session', 'synthetic')
    assert c.get('/cx/portal/help?preview_token=synthetic').json() == {'available': available}


@pytest.mark.parametrize(('config', 'expected'), [
    ({'user_create_account': True, 'user_lost_password': True}, (True, True)),
    ({'user_create_account': False, 'user_lost_password': True}, (False, True)),
    ({'user_create_account': True, 'user_lost_password': True, 'user_show_password_login': False}, (False, False)),
    ({'user_create_account': 'true', 'user_lost_password': None}, (False, False)),
    (None, (False, False)),
])
def test_customer_account_options_are_public_flags_only(system, config, expected):
    c, *_ = system

    def signin_metadata(request):
        assert request.url.path == '/api/v1/signshow'
        assert not request.url.query and 'cookie' not in request.headers and 'authorization' not in request.headers
        return httpx.Response(200, json={'config': config, 'session': {'name': 'Synthetic guest'}})

    c.app.state.native_transport = httpx.MockTransport(signin_metadata)
    c.cookies.set('synthetic_session', 'fixture')
    response = c.get('/cx/portal/account-options?ignored=1')
    assert response.status_code == 200
    body = response.json()
    # A2-D-10/11: account-options also truthfully reports guest requests,
    # email/confirmation and attachment-scanner state. Still public flags
    # only: exact key set, booleans, and a scanner status dict.
    assert set(body) == {'registration', 'password_reset', 'guest_requests',
                         'email_configured', 'confirmation_required',
                         'attachment_uploads', 'attachment_scanner'}
    assert (body['registration'], body['password_reset']) == expected
    for key in ('guest_requests', 'email_configured', 'confirmation_required',
                'attachment_uploads'):
        assert type(body[key]) is bool, key
    assert body['confirmation_required'] == body['email_configured']
    assert type(body['attachment_scanner']) is dict
    assert type(body['attachment_scanner'].get('configured')) is bool


def test_customer_forms_are_explicitly_published_and_versioned(desk):
    c, headers, state, as_user, sessions, _ = desk
    fields = [
        {'key': 'method', 'label': 'Payment method', 'type': 'select', 'required': True, 'options': ['Bank', 'Card']},
        {'key': 'reference', 'label': 'Transfer reference', 'required': True, 'visible_if': {'field': 'method', 'equals': 'Bank'}},
    ]
    definition = {'title': 'Payment confirmation', 'audience': 'customer', 'status': 'published', 'fields': fields}
    created = c.post('/cx/records/forms', headers=headers, json={'group_id': 1, 'data': definition})
    assert created.status_code == 201, created.text
    public = created.json()
    for overrides in ({'audience': 'staff'}, {'status': 'draft'}, {'status': 'archived'}):
        assert c.post('/cx/records/forms', headers=headers, json={'group_id': 1, 'data': definition | overrides}).status_code == 201
    assert c.post('/cx/records/forms', headers=headers, json={'group_id': 1, 'ticket_id': 101, 'data': definition}).status_code == 422
    with sessions() as db:
        db.add(WorkspaceRecord(id='f' * 32, kind='forms', group_id=2, author_id=3, data=public['data']))
        db.commit()

    as_user(9)
    assert c.get('/cx/records/forms').status_code == 403
    form, = c.get('/cx/portal/request-options').json()['forms']
    assert form['id'] == public['id'] and form['version'] == public['version'] and form['group_id'] == 1
    assert set(form) == {'id', 'version', 'group_id', 'title', 'description', 'fields'}
    payload = {'request_id': str(uuid4()), 'title': 'New request', 'body': 'The payment is still pending.', 'group_id': 1}
    form_data = {'id': form['id'], 'version': form['version'], 'values': {'method': 'Bank', 'reference': 'SAMPLE-001'}}
    for invalid in (form_data | {'version': 99}, form_data | {'id': 'f' * 32},
                    form_data | {'values': {'method': 'Card', 'reference': 'Unexpected'}},
                    form_data | {'values': {'method': 'Bank'}}):
        assert c.post('/cx/portal/tickets', headers=headers, json=payload | {'form': invalid}).status_code == 422
    assert not state['created']

    request = payload | {'form': form_data}
    assert c.post('/cx/portal/tickets', headers=headers, json=request).status_code == 200
    article = state['created'][0]['article']
    assert article['body'] == 'The payment is still pending.\n\nPayment confirmation\nPayment method: Bank\nTransfer reference: SAMPLE-001'
    assert article['internal'] is False
    as_user(3)
    archive = c.put('/cx/record/'+form['id'], headers=headers, json={'version': form['version'], 'data': definition | {'status': 'archived'}})
    assert archive.status_code == 200
    as_user(9)
    assert c.get('/cx/portal/request-options').json()['forms'] == []
    assert c.post('/cx/portal/tickets', headers=headers, json=request).json()['duplicate'] is True
    assert c.post('/cx/portal/tickets', headers=headers, json=request | {'request_id': str(uuid4())}).status_code == 422
    assert len(state['created']) == 1


def test_widget_admin_versions_origins_and_public_search(desk):
    c, headers, _, as_user, _, _ = desk
    assert c.get('/cx/widget/config').json() == {'enabled': False}
    assert c.get('/workspace/widget.html').headers['Content-Security-Policy'].endswith("frame-ancestors 'self'")
    as_user(7)
    assert c.get('/cx/widget/settings').status_code == 403
    as_user(3)
    empty = c.get('/cx/widget/settings').json()
    assert empty['version'] == 0
    settings = empty['settings'] | {
        'enabled': True, 'origins': ['https://dashboard.example.invalid:443/', 'https://www.example.invalid'],
        'knowledge_base': 1, 'chat_topic': 3, 'title': 'Website support',
    }
    for forbidden in ('https://*.example.invalid', 'https://example.invalid/settings', 'http://example.invalid'):
        assert c.put('/cx/widget/settings', headers=headers, json={'version': 0, 'settings': settings | {'origins': [forbidden]}}).status_code == 422
    assert c.put('/cx/widget/settings', json={'version': 0, 'settings': settings}).status_code == 403
    saved = c.put('/cx/widget/settings', headers=headers, json={'version': 0, 'settings': settings})
    assert saved.status_code == 200, saved.text
    assert saved.json()['version'] == 1
    assert saved.json()['settings']['origins'] == ['https://dashboard.example.invalid', 'https://www.example.invalid']
    assert c.put('/cx/widget/settings', headers=headers, json={'version': 0, 'settings': settings}).status_code == 409
    assert c.put('/cx/widget/settings', headers=headers, json={'version': 1, 'settings': settings | {'position': 'left'}}).json()['version'] == 2
    # Dark round: the widget theme setting defaults to following the
    # visitor's system, round-trips on save, and rejects unknowns.
    assert empty['settings']['theme'] == 'system'
    saved_theme = c.put('/cx/widget/settings', headers=headers, json={'version': 2, 'settings': settings | {'theme': 'dark', 'position': 'left'}})
    assert saved_theme.status_code == 200, saved_theme.text
    assert saved_theme.json()['settings']['theme'] == 'dark'
    assert c.put('/cx/widget/settings', headers=headers, json={'version': 3, 'settings': settings | {'theme': 'sepia'}}).status_code == 422

    as_user(9)
    assert c.get('/cx/widget/settings').status_code == 403
    public = c.get('/cx/widget/config').json()
    assert public['title'] == 'Website support' and public['position'] == 'left' and 'origins' not in public
    assert "frame-ancestors 'self' https://dashboard.example.invalid https://www.example.invalid" in c.get('/workspace/widget.html').headers['Content-Security-Policy']
    assert c.get('/workspace/widget.js').headers['Cross-Origin-Resource-Policy'] == 'cross-origin'
    assert "frame-ancestors 'self';" in c.get('/workspace/').headers['Content-Security-Policy']

    def public_search(request):
        assert request.url.path == '/api/v1/knowledge_bases/search'
        assert 'cookie' not in request.headers and 'authorization' not in request.headers
        lookup = json.loads(request.content)
        assert lookup['flavor'] == 'public' and lookup['index'] == 'KnowledgeBase::Answer::Translation'
        assert lookup['knowledge_base_id'] == 1 and lookup['query'] == 'payment'
        return httpx.Response(200, json={'details': [
            {'type': lookup['index'], 'title': 'Payment &amp; support', 'body': '<p>Keep your reference.</p><script>hide</script>', 'url': '/help/en-us/1/2'},
            {'type': lookup['index'], 'title': 'Unusable link', 'body': 'ignored', 'url': '//other.example.invalid/help/en-us/1/3'},
            {'type': 'KnowledgeBase::Category::Translation', 'title': 'Category', 'body': 'ignored', 'url': '/help/en-us/1'},
        ]})

    c.app.state.native_transport = httpx.MockTransport(public_search)
    assert c.get('/cx/widget/knowledge?q=payment').json() == {'items': [
        {'title': 'Payment & support', 'excerpt': 'Keep your reference.', 'url': '/help/en-us/1/2'},
    ]}

    def public_article(request):
        assert request.url.path == '/help/en-us/1/2'
        assert not request.url.query and 'cookie' not in request.headers
        return httpx.Response(200, headers={'Content-Type': 'text/html'}, text=(
            '<header>Not in the article</header><div class="article-content"><p>Public answer.</p>'
            '<div><p>Second paragraph.</p></div><script>hide</script></div><footer>Not included</footer>'
        ))

    c.app.state.native_transport = httpx.MockTransport(public_article)
    article = c.get('/cx/widget/article', params={'path': '/help/en-us/1/2'})
    assert article.status_code == 200
    assert [line for line in article.json()['body'].splitlines() if line] == ['Public answer.', 'Second paragraph.']
    for unsafe in ('/api/v1/users', '//example.invalid/help/en-us/1/2', '/help/en-us/1/2?preview_token=secret',
                   '/help/en-us/1/2%2f..'):
        assert c.get('/cx/widget/article', params={'path': unsafe}).status_code == 404


def test_portal_notifications_are_customer_scoped_and_track_read_state(desk):
    c, h, state, as_user, *_ = desk
    as_user(9)
    state['ticket']['customer_id'] = 9
    state['ticket']['created_at'] = '2026-11-29T10:00:00Z'
    state['ticket']['updated_at'] = '2026-11-29T10:15:00Z'
    state['ticket']['last_contact_agent_at'] = '2026-11-29T10:15:00Z'

    feed = c.get('/cx/portal/notifications')
    assert feed.status_code == 200
    body = feed.json()
    assert body['unread_count'] == 1
    assert body['items'] == [{
        'ticket_id': 101,
        'number': state['ticket']['number'],
        'title': state['ticket']['title'],
        'state': 'open',
        'kind': 'reply',
        'updated_at': '2026-11-29T10:15:00Z',
        'unread': True,
    }]

    # Marking own ticket read clears unread without affecting newer future updates.
    assert c.post('/cx/portal/notifications/read', headers=h, json={'ticket_id': 101, 'seen_updated_at': '2026-11-29T10:15:00Z'}).status_code == 200
    assert c.get('/cx/portal/notifications').json()['unread_count'] == 0

    # Advancing updated_at produces a new unread alert; mark_all clears it.
    state['ticket']['updated_at'] = '2026-11-29T10:30:00Z'
    state['ticket']['state'] = 'closed'
    refreshed = c.get('/cx/portal/notifications').json()
    assert refreshed['unread_count'] == 1
    assert refreshed['items'][0]['kind'] == 'resolved'

    assert c.post('/cx/portal/notifications/read', headers=h, json={'mark_all': True, 'seen_updated_at': '2026-11-29T10:30:00Z'}).status_code == 200
    assert c.get('/cx/portal/notifications').json()['unread_count'] == 0

    # Foreign ticket cannot be marked read, and staff cannot access customer notifications.
    state['ticket']['customer_id'] = 30
    assert c.post('/cx/portal/notifications/read', headers=h, json={'ticket_id': 101}).status_code == 404
    as_user(7)
    assert c.get('/cx/portal/notifications').status_code == 403


def test_portal_notification_agent_reply_after_close_is_reply_not_resolved(desk):
    """An agent reply after the close is the newest event, not the resolution.

    Real Zammad 7.3.0 stamps close_at on the first close and last_close_at
    on every close (Ticket::SetsCloseTime); neither moves when an article is
    added, while last_contact_agent_at does. The CI probe closes the ticket,
    then the customer follows up and the agent replies publicly; the feed
    must show that reply as kind 'reply', not 'resolved'.
    """
    c, h, state, as_user, *_ = desk
    as_user(9)
    state['ticket']['customer_id'] = 9
    state['ticket']['created_at'] = '2026-11-29T10:00:00Z'
    state['ticket']['updated_at'] = '2026-11-29T10:15:00Z'
    state['ticket']['last_contact_agent_at'] = '2026-11-29T10:15:00Z'

    assert c.get('/cx/portal/notifications').json()['items'][0]['kind'] == 'reply'

    # Close: the resolution notifies as 'resolved' while the close is newest.
    state['ticket']['state'] = 'closed'
    state['ticket']['updated_at'] = '2026-11-29T10:20:00Z'
    state['ticket']['close_at'] = '2026-11-29T10:20:00Z'
    state['ticket']['last_close_at'] = '2026-11-29T10:20:00Z'
    assert c.get('/cx/portal/notifications').json()['items'][0]['kind'] == 'resolved'

    # Customer follow-up, then an agent public reply after the close.
    state['ticket']['last_contact_customer_at'] = '2026-11-29T10:25:00Z'
    state['ticket']['last_contact_agent_at'] = '2026-11-29T10:30:00Z'
    state['ticket']['updated_at'] = '2026-11-29T10:30:00Z'
    feed = c.get('/cx/portal/notifications').json()
    assert feed['items'][0]['kind'] == 'reply'
    assert feed['items'][0]['unread'] is True


def test_portal_notification_preferences_filter_and_persist(desk):
    c, h, state, as_user, *_ = desk
    as_user(9)
    state['ticket']['customer_id'] = 9
    state['ticket']['created_at'] = '2026-11-29T10:00:00Z'
    state['ticket']['updated_at'] = '2026-11-29T10:15:00Z'
    state['ticket']['last_contact_agent_at'] = '2026-11-29T10:15:00Z'

    assert c.get('/cx/portal/notifications/preferences').json() == {
        'notify_on_reply': True,
        'notify_on_status': True,
        'digest_mode': 'immediate',
    }
    assert c.put('/cx/portal/notifications/preferences', headers=h, json={
        'notify_on_reply': False,
        'notify_on_status': True,
        'digest_mode': 'daily_summary',
    }).status_code == 200

    # Reply notification is filtered when notify_on_reply is false.
    assert c.get('/cx/portal/notifications').json()['items'] == []

    # Status notification still appears when ticket resolves.
    state['ticket']['state'] = 'closed'
    res = c.get('/cx/portal/notifications').json()
    assert res['unread_count'] == 1
    assert res['items'][0]['kind'] == 'resolved'
    assert res['preferences']['digest_mode'] == 'daily_summary'

    # Invalid inputs fail validation.
    assert c.put('/cx/portal/notifications/preferences', headers=h, json={'notify_on_reply': True, 'notify_on_status': True, 'digest_mode': 'sms'}).status_code == 422
    assert c.post('/cx/portal/notifications/read', headers=h, json={'mark_all': True, 'seen_updated_at': '2026-11-29T10:00:00'}).status_code == 422


def test_portal_csat_and_group_scoped_reporting(desk):
    c, h, state, as_user, *_ = desk
    as_user(9)
    state['ticket']['customer_id'] = 9
    state['ticket']['group_id'] = 1
    state['ticket']['state'] = 'open'

    # Open ticket is not eligible for CSAT yet.
    assert c.get('/cx/portal/tickets/101/csat').json()['eligible'] is False
    assert c.post('/cx/portal/tickets/101/csat', headers=h, json={'rating': 5, 'comment': 'Too early'}).status_code == 422

    # Closed own ticket accepts one rating; duplicate submission returns 409.
    state['ticket']['state'] = 'closed'
    assert c.get('/cx/portal/tickets/101/csat').json()['eligible'] is True
    created = c.post('/cx/portal/tickets/101/csat', headers=h, json={'rating': 5, 'comment': 'Fast resolution!'})
    assert created.status_code == 201
    assert created.json()['rating'] == 5
    assert c.post('/cx/portal/tickets/101/csat', headers=h, json={'rating': 1, 'comment': 'Duplicate'}).status_code == 409

    # Foreign customer cannot read or rate; customer cannot read staff CSAT report.
    state['ticket']['customer_id'] = 30
    assert c.get('/cx/portal/tickets/101/csat').status_code == 404
    assert c.get('/cx/desk/reports/csat').status_code == 403

    # Staff agent with group 1 access sees the CSAT aggregate; agent without group 1 access does not.
    as_user(7)
    report = c.get('/cx/desk/reports/csat')
    assert report.status_code == 200
    assert report.json()['total_responses'] == 1
    assert report.json()['average_rating'] == 5.0
    assert report.json()['satisfied_percent'] == 100.0
    assert report.json()['recent'][0]['comment'] == 'Fast resolution!'

    state['session_user'] = {'id': 7, 'active': True, 'firstname': 'Test', 'role_ids': [2], 'group_ids': {'2': ['full']}}
    assert c.get('/cx/desk/reports/csat').json()['total_responses'] == 0


def test_portal_milestones_and_public_incidents(desk):
    from priyo_bridge.db import WorkspaceRecord
    from priyo_bridge.domain import Incident
    c, h, state, as_user, sessions, _ = desk
    as_user(3)
    # Incident with customer_visible=True requires a public_note.
    bad = c.post('/cx/records/incidents', headers=h, json={
        'group_id': 1,
        'data': {'title': 'Gateway latency', 'summary': 'Internal stack trace', 'severity': 'major', 'status': 'investigating', 'coordinator_id': 3, 'customer_visible': True, 'public_note': ''},
    })
    assert bad.status_code == 422

    internal_data = Incident.model_validate({'title': 'Internal DB alert', 'summary': 'Private infra note', 'severity': 'minor', 'status': 'investigating', 'coordinator_id': 3, 'customer_visible': False, 'public_note': ''}).model_dump(mode='json')
    public_data = Incident.model_validate({'title': 'Payment delay', 'summary': 'Internal root cause', 'severity': 'major', 'status': 'identified', 'coordinator_id': 3, 'customer_visible': True, 'public_note': 'Card confirmations may take up to 15 minutes.'}).model_dump(mode='json')
    with sessions.begin() as db:
        db.add(WorkspaceRecord(id='inc-internal', kind='incidents', group_id=1, author_id=3, data=internal_data))
        db.add(WorkspaceRecord(id='inc-public', kind='incidents', group_id=1, author_id=3, data=public_data))

    as_user(9)
    state['ticket']['customer_id'] = 9
    state['ticket']['state'] = 'pending reminder'
    detail = c.get('/cx/portal/tickets/101')
    assert detail.status_code == 200
    milestones = detail.json()['milestones']
    assert milestones['current'] == 'Awaiting Information'
    assert [s['key'] for s in milestones['stages']] == ['received', 'under_review', 'awaiting_info', 'in_progress', 'resolved']

    advisories = c.get('/cx/portal/incidents')
    assert advisories.status_code == 200
    items = advisories.json()['items']
    assert len(items) == 1
    assert items[0]['title'] == 'Payment delay'
    assert items[0]['public_note'] == 'Card confirmations may take up to 15 minutes.'
    assert 'summary' not in items[0] and 'coordinator_id' not in items[0] and 'Internal root cause' not in advisories.text
    assert 'Internal DB alert' not in advisories.text


def test_desk_case_links_and_parent_child_cycle_guard(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    state['created'] = [{'title': 'Child case', 'group_id': 1}]
    # Self-link is rejected.
    assert c.post('/cx/desk/tickets/101/links', headers=h, json={'target_ticket_id': 101, 'relation': 'related'}).status_code == 422

    # Link 101 as parent of 201 (which is open).
    created = c.post('/cx/desk/tickets/101/links', headers=h, json={'target_ticket_id': 201, 'relation': 'parent'})
    assert created.status_code == 201
    link_id = created.json()['id']

    parent_view = c.get('/cx/desk/tickets/101/links')
    assert parent_view.status_code == 200
    assert parent_view.json()['has_open_children'] is True
    assert parent_view.json()['items'][0]['relation'] == 'child'

    child_view = c.get('/cx/desk/tickets/201/links')
    assert child_view.status_code == 200
    assert child_view.json()['has_open_children'] is False
    assert child_view.json()['items'][0]['relation'] == 'parent'

    # Cycle guard rejects making 201 parent of 101.
    assert c.post('/cx/desk/tickets/201/links', headers=h, json={'target_ticket_id': 101, 'relation': 'parent'}).status_code == 422

    # Read-only agent (8) and customer (9) cannot mutate links.
    as_user(8)
    assert c.post('/cx/desk/tickets/101/links', headers=h, json={'target_ticket_id': 201, 'relation': 'related'}).status_code == 403
    assert c.post(f'/cx/desk/tickets/101/links/{link_id}/delete', headers=h, json={}).status_code == 403
    as_user(9)
    assert c.get('/cx/desk/tickets/101/links').status_code == 403

    as_user(3)
    assert c.post(f'/cx/desk/tickets/101/links/{link_id}/delete', headers=h, json={}).status_code == 200
    assert c.get('/cx/desk/tickets/101/links').json()['items'] == []


def test_desk_bulk_update_respects_eligibility_and_is_all_or_nothing(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    state['created'] = [{'title': 'Second case', 'group_id': 1}]

    # Empty field selection fails validation.
    assert c.post('/cx/desk/tickets/bulk', headers=h, json={'ticket_ids': [101]}).status_code == 422

    # D-T5 all-or-nothing: accessible ticket 101 + missing ticket 999
    # writes NOTHING; 999 carries the reason, 101 is bulk_aborted.
    res = c.post('/cx/desk/tickets/bulk', headers=h, json={'ticket_ids': [101, 999], 'priority_id': 3, 'state_id': 4})
    assert res.status_code == 200
    body = res.json()
    assert body['updated'] == [] and body['all_or_nothing'] is True
    codes = {f['ticket_id']: f.get('code') for f in body['failed']}
    assert codes[101] == 'bulk_aborted' and 999 in codes
    assert not state['writes']

    # Read-only agent (8) cannot bulk update.
    as_user(8)
    denied = c.post('/cx/desk/tickets/bulk', headers=h, json={'ticket_ids': [101], 'priority_id': 2})
    assert denied.status_code == 200
    assert denied.json()['updated'] == [] and len(denied.json()['failed']) == 1

    # Customer (9) is rejected at route level.
    as_user(9)
    assert c.post('/cx/desk/tickets/bulk', headers=h, json={'ticket_ids': [101], 'priority_id': 2}).status_code == 403


def test_desk_customer_profile_read_and_update(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    profile = c.get('/cx/desk/customers/30')
    assert profile.status_code == 200
    assert profile.json()['id'] == 30

    updated = c.put('/cx/desk/customers/30', headers=h, json={
        'firstname': 'Amina',
        'lastname': 'Begum',
        'phone': '+8801700000000',
        'note': 'VIP escalation contact',
        'vip': True,
    })
    assert updated.status_code == 200
    assert updated.json()['name'] == 'Amina Begum'
    assert updated.json()['note'] == 'VIP escalation contact'
    assert updated.json()['vip'] is True

    # Read-only agent (8) cannot update customer profile; customer (9) cannot access.
    as_user(8)
    assert c.put('/cx/desk/customers/30', headers=h, json={'firstname': 'Amina'}).status_code == 403
    as_user(9)
    assert c.get('/cx/desk/customers/30').status_code == 403


def test_desk_channel_reports_returns_all_sources(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    res = c.get('/cx/desk/reports/channels')
    assert res.status_code == 200
    channels = res.json()['channels']
    assert set(channels) == {'email', 'whatsapp', 'facebook', 'messenger', 'instagram', 'telegram', 'sms', 'phone', 'web', 'widget', 'x', 'chat', 'api', 'team', 'other'}
    as_user(9)
    assert c.get('/cx/desk/reports/channels').status_code == 403


def test_desk_macros_crud_and_apply(desk):
    c, h, state, as_user, *_ = desk
    as_user(3)
    # Empty macro is rejected.
    assert c.post('/cx/desk/macros', headers=h, json={'group_id': 1, 'title': 'Empty macro'}).status_code == 422

    created = c.post('/cx/desk/macros', headers=h, json={
        'group_id': 1,
        'title': 'Close with internal note',
        'state_id': 4,
        'priority_id': 3,
        'note_body': 'Resolved via macro',
    })
    assert created.status_code == 201
    macro_id = created.json()['id']

    # Ordinary agent (7) cannot create or delete macros, but can list and apply to writable ticket 101.
    as_user(7)
    assert c.post('/cx/desk/macros', headers=h, json={'group_id': 1, 'title': 'Denied', 'state_id': 4}).status_code == 403
    assert c.post(f'/cx/desk/macros/{macro_id}/delete', headers=h, json={}).status_code == 403
    assert len(c.get('/cx/desk/macros?group_id=1').json()['items']) == 1

    applied = c.post(f'/cx/desk/tickets/101/macros/{macro_id}', headers=h, json={'request_id': 'c172e35a-7820-4db3-9442-7a8fb2e07cb6'})
    assert applied.status_code == 200
    assert applied.json() == {'ticket_id': 101, 'applied': 'Close with internal note', 'updated_ticket': True, 'added_note': True, 'duplicate': False}
    assert state['writes'][-1]['state_id'] == 4 and state['writes'][-1]['priority_id'] == 3
    assert state['writes'][-1]['article']['internal'] is True
    assert state['writes'][-1]['article']['body'] == 'Resolved via macro'
    count = len(state['writes'])
    assert c.post(f'/cx/desk/tickets/101/macros/{macro_id}', headers=h, json={'request_id': 'c172e35a-7820-4db3-9442-7a8fb2e07cb6'}).json()['duplicate'] is True
    assert len(state['writes']) == count

    # Read-only agent (8) cannot apply; customer (9) cannot list.
    as_user(8)
    assert c.post(f'/cx/desk/tickets/101/macros/{macro_id}', headers=h, json={'request_id': 'c172e35a-7820-4db3-9442-7a8fb2e07cb6'}).status_code == 403
    as_user(9)
    assert c.get('/cx/desk/macros').status_code == 403

    as_user(3)
    assert c.post(f'/cx/desk/macros/{macro_id}/delete', headers=h, json={}).status_code == 200
    assert c.get('/cx/desk/macros?group_id=1').json()['items'] == []






# ---------------------------------------------------------------------------
# Increment 1 — native ticket conflict handling.
#
# These tests run against the mock native transport in the desk fixture
# above. They prove detection + structured 409 + audit, not atomicity:
# Zammad 7.3.0 has no observed compare-and-swap, so a direct Zammad
# write landing between the bridge's final re-read and its PUT can
# still win. That residual race is recorded in AUDIT.md, not hidden.
# ---------------------------------------------------------------------------


def _conflict_rows(sessions):
    from priyo_bridge.db import TicketConflictAudit
    with sessions() as db:
        return list(db.scalars(select(TicketConflictAudit)))


def test_ticket_change_conflict_returns_structured_detail_and_audit(desk):
    c, h, state, _, sessions, _ = desk
    response = c.put('/cx/desk/tickets/101', headers=h, json={
        'updated_at': 'old', 'priority_id': 3})
    assert response.status_code == 409
    detail = response.json()['detail']
    assert detail['code'] == 'ticket_conflict'
    assert detail['outcome'] == 'precheck_conflict'
    assert detail['expected_updated_at'] == 'old'
    assert detail['current']['id'] == 101
    assert detail['current']['updated_at'] == '2026-11-25T14:00:00Z'
    assert detail['attempted'] == {'priority_id': 3}
    assert state['writes'] == []
    rows = _conflict_rows(sessions)
    assert len(rows) == 1
    assert rows[0].ticket_id == 101 and rows[0].actor_id == 3
    assert rows[0].outcome == 'precheck_conflict'
    assert rows[0].attempted == {'priority_id': 3}


def test_ticket_change_accepts_an_equivalent_timestamp_format(desk):
    c, h, state, *_ = desk
    # Same instant, different spelling: must not be a spurious conflict.
    response = c.put('/cx/desk/tickets/101', headers=h, json={
        'updated_at': '2026-11-25T14:00:00+00:00', 'priority_id': 3})
    assert response.status_code == 200
    assert state['writes'] == [{'priority_id': 3}]


def test_ticket_change_detects_a_change_after_the_first_read(desk):
    c, h, state, *_ = desk
    state['bump_updated_at'] = True
    assert c.put('/cx/desk/tickets/101', headers=h, json={
        'updated_at': '2026-11-25T14:00:00Z', 'priority_id': 3}).status_code == 200
    # Another agent's write has advanced updated_at; the old value now conflicts.
    response = c.put('/cx/desk/tickets/101', headers=h, json={
        'updated_at': '2026-11-25T14:00:00Z', 'priority_id': 2})
    assert response.status_code == 409
    assert response.json()['detail']['code'] == 'ticket_conflict'
    assert response.json()['detail']['current']['priority_id'] == 3
    assert state['writes'] == [{'priority_id': 3}]


def test_concurrent_ticket_changes_only_one_wins(desk):
    from concurrent.futures import ThreadPoolExecutor
    c, h, state, *_ = desk
    state['bump_updated_at'] = True
    data = {'updated_at': '2026-11-25T14:00:00Z', 'priority_id': 3}
    with ThreadPoolExecutor(max_workers=3) as pool:
        responses = list(pool.map(
            lambda _: c.put('/cx/desk/tickets/101', headers=h, json=data),
            range(3)))
    # D36: identical concurrent changes are idempotent — one write lands,
    # the duplicates succeed against the already-desired state instead of
    # reporting a false conflict.
    assert sorted(r.status_code for r in responses) == [200, 200, 200]
    assert len(state['writes']) == 1


def test_ticket_change_post_write_mismatch_is_a_conflict_not_a_success(desk):
    c, h, state, _, sessions, _ = desk
    state['corrupt_put'] = True
    response = c.put('/cx/desk/tickets/101', headers=h, json={
        'updated_at': '2026-11-25T14:00:00Z', 'priority_id': 3})
    assert response.status_code == 409
    detail = response.json()['detail']
    assert detail['code'] == 'ticket_conflict'
    assert detail['outcome'] == 'post_write_mismatch'
    assert detail['current']['priority_id'] == 2
    assert state['writes'] == []
    rows = _conflict_rows(sessions)
    assert len(rows) == 1 and rows[0].outcome == 'post_write_mismatch'


def test_bulk_update_reports_conflict_and_skips_the_stale_ticket(desk):
    c, h, state, *_ = desk
    stale = c.post('/cx/desk/tickets/bulk', headers=h, json={
        'ticket_ids': [101], 'priority_id': 3,
        'expected_updated_at': {'101': 'old'}})
    assert stale.status_code == 200
    assert stale.json()['updated'] == []
    assert len(stale.json()['failed']) == 1
    assert stale.json()['failed'][0]['code'] == 'ticket_conflict'
    assert stale.json()['failed'][0]['ticket_id'] == 101
    assert state['writes'] == []
    fresh = c.post('/cx/desk/tickets/bulk', headers=h, json={
        'ticket_ids': [101], 'priority_id': 3,
        'expected_updated_at': {'101': '2026-11-25T14:00:00Z'}})
    assert fresh.status_code == 200
    assert fresh.json()['updated'] == [101]
    assert fresh.json()['failed'] == []
