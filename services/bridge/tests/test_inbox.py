import json
from uuid import uuid4
import httpx
import pytest
from sqlalchemy import select
from priyo_bridge.db import NativeAction, WorkspaceRecord, SchemaRevision
from priyo_bridge.migrate import migrate


@pytest.fixture
def desk(system):
    client,config,engine,sessions=system
    state={'posts':[],'writes':[],'deny':False,'timeout':False,'email':True,'knowledge_status':200,'knowledge_assets':{},'knowledge_contents':{},'knowledge_requests':[],'counts':{'open':5,'unassigned':2,'high_priority':1,'closed':8}}
    ticket={'id':101,'number':'100101','title':'Synthetic case','group_id':1,'owner_id':7,'customer_id':30,'state_id':2,'priority_id':2,'state':'open','priority':'2 normal','customer':'Customer','owner':'Agent','updated_at':'2026-11-25T14:00:00Z','created_at':'2026-11-25T13:00:00Z'}
    articles=[{'id':1,'sender':'Customer','type':'email','internal':False,'body':'<p>Hello</p><script>steal()</script><img onerror="bad()">','content_type':'text/html','attachments':[]}]
    def handler(request):
        cookie=request.headers.get('cookie','');uid=next((n for n in (3,7,8,9) if f'desk_user={n}' in cookie),None)
        if uid is None:return httpx.Response(401)
        path=request.url.path
        if path=='/api/v1/users/me':return httpx.Response(200,headers={'CSRF-TOKEN':'native-session-csrf'},json={'id':uid,'active':True,'firstname':'Test','role_ids':[3 if uid==9 else 1 if uid==3 else 2],'group_ids':{'1':['read' if uid==8 else 'full']}})
        if path.startswith('/api/v1/roles/'):return httpx.Response(200,json={'active':True,'permissions':['ticket.customer'] if uid==9 else ['ticket.agent','admin'] if uid==3 else ['ticket.agent']})
        if request.method in ('POST','PUT'):
            assert request.headers.get('x-csrf-token')=='native-session-csrf'
            data=json.loads(request.content)
            if path=='/api/v1/knowledge_bases/init':
                state['knowledge_requests'].append(data)
                return httpx.Response(state['knowledge_status'],json=state['knowledge_contents'] if data.get('answer_translation_content_ids') else state['knowledge_assets'])
            if path=='/api/v1/ticket_articles':
                state['posts'].append(data)
                if state['timeout']:raise httpx.ReadTimeout('Synthetic timeout',request=request)
                article={**data,'id':len(articles)+1};articles.append(article);return httpx.Response(201,json=article)
            if path=='/api/v1/tickets/101':state['writes'].append(data);ticket.update(data);return httpx.Response(200,json=ticket)
        if path=='/api/v1/tickets/search':
            if request.url.params.get('only_total_count')=='true':
                query=request.url.params['query'];key='closed' if query=='state_type:closed' else 'unassigned' if 'owner_id:1' in query else 'high_priority' if 'priority_id:3' in query else 'open'
                return httpx.Response(200,json={'total_count':state['counts'][key]})
            return httpx.Response(200,json=[ticket,{'id':202,'group_id':2,'title':'Hidden case'}])
        if path=='/api/v1/tickets/101':return httpx.Response(403) if state['deny'] else httpx.Response(200,json=ticket)
        if path=='/api/v1/ticket_articles/by_ticket/101':return httpx.Response(200,json=articles)
        if path=='/api/v1/users/30':return httpx.Response(200,json={'id':30,'firstname':'Synthetic','lastname':'Customer','email':'customer@example.invalid','phone':'','active':True})
        if path=='/api/v1/users/search':return httpx.Response(200,json=[{'id':7,'active':True,'firstname':'Agent'}])
        if path=='/api/v1/groups/1':return httpx.Response(200,json={'id':1,'email_address_id':1 if state['email'] else None})
        if path=='/api/v1/email_addresses/1':return httpx.Response(200,json={'id':1,'email':'support@example.invalid','active':True})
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


def test_revision_three_preserves_workspace_records(desk):
    c,h,state,_,sessions,engine=desk
    with sessions.begin() as db:
        db.add(WorkspaceRecord(id='preserved',kind='incidents',group_id=1,author_id=3,data={'title':'Preserve me'}))
        db.query(SchemaRevision).delete();db.add(SchemaRevision(version=2))
    NativeAction.__table__.drop(engine);migrate(engine)
    with sessions() as db:
        assert db.get(WorkspaceRecord,'preserved').data['title']=='Preserve me'
        assert list(db.scalars(select(SchemaRevision.version)))==[3]
        assert db.get(NativeAction,'unused') is None


def test_postgres_concurrent_dispatch_never_posts_twice(desk):
    from concurrent.futures import ThreadPoolExecutor
    c,h,state,_,sessions,engine=desk
    if engine.dialect.name!='postgresql':pytest.skip('Requires PostgreSQL compare-and-swap behavior.')
    data={'request_id':str(uuid4()),'mode':'note','body':'Concurrent synthetic note'}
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
        'KnowledgeBase::CategoryTranslation':{'1':{'category_id':20,'kb_locale_id':1,'title':'Payments'},'2':{'category_id':20,'kb_locale_id':2,'title':'পেমেন্ট'}},
        'KnowledgeBase::AnswerTranslation':{'11':{'id':11,'answer_id':10,'content_id':31,'kb_locale_id':1,'title':'Payment help'},'12':{'id':12,'answer_id':10,'content_id':32,'kb_locale_id':2,'title':'পেমেন্ট সহায়তা'}}}
    state['knowledge_contents']={'KnowledgeBase::AnswerTranslationContent':{'31':{'id':31,'body':'<p>Safe guidance</p><script>unsafe()</script>'}}}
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
    assert response.json()['scope']=='Tickets visible to your Zammad account'
    state['counts']['closed']='8'
    assert c.get('/cx/desk/reports').status_code==503
    as_user(9);assert c.get('/cx/desk/reports').status_code==403
    c.cookies.clear();assert c.get('/cx/desk/reports').status_code==401
