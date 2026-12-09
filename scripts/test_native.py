#!/usr/bin/env python3
"""Disposable real-Zammad qualification. Requires Docker and development dependencies.

No production configuration, credentials, database or provider accounts are used.
The complete production topology is deliberately separate from this isolated test.
"""
import argparse
import base64
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'services/bridge'), str(ROOT/'scripts')]
import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient
from priyo_bridge.api import create_app
from priyo_bridge.settings import Settings
from priyo_bridge.db import connect
from priyo_bridge.migrate import migrate
from bootstrap_zammad import configure
from native_account_probe import MAILPIT_IMAGE, qualify_accounts


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--with-chat', action='store_true', help='Qualify actual agent/visitor websocket chat in the disposable stack.')
    args = parser.parse_args()
    project = 'priyo-native-test-'+secrets.token_hex(5)
    with tempfile.TemporaryDirectory(prefix=project+'-') as directory:
        folder=Path(directory);folder.chmod(0o700)
        port,bridge_port,mail_port=free_port(),free_port(),free_port()
        password=secrets.token_urlsafe(24)+'aA1!';secret=secrets.token_hex(32);operator=secrets.token_hex(32)
        locked=json.loads((ROOT/'deploy/images.lock.json').read_text())['images']
        upstream=json.loads(subprocess.check_output(['docker','compose','-f',str(ROOT/'deploy/upstream/compose.yml'),'config','--format','json'],stderr=subprocess.DEVNULL))
        (folder/'init.sh').write_text(upstream['configs']['postgresql-initdb']['content'].replace('$$','$'), encoding='utf-8', newline='\n')
        env={'POSTGRESQL_HOST':'db','POSTGRESQL_DB':'zammad_test','POSTGRESQL_USER':'zammad','POSTGRESQL_PASS':password,'POSTGRESQL_DB_CREATE':'false','REDIS_URL':'redis://redis:6379','MEMCACHE_SERVERS':'cache:11211','ELASTICSEARCH_ENABLED':'false','TZ':'Asia/Dhaka','ZAMMAD_WEB_CONCURRENCY':'0','ZAMMAD_FQDN':f'localhost:{port}','ZAMMAD_HTTP_TYPE':'http'}
        app={'image':locked['zammad']['locked'],'environment':env,'volumes':['storage:/opt/zammad/storage'],'mem_limit':'1200m','memswap_limit':'2400m'}
        services={
            'db':{'image':locked['postgresql']['locked'],'environment':{'POSTGRES_USER':'postgres','POSTGRES_PASSWORD':password,'ZAMMAD_DB':'zammad_test','ZAMMAD_DB_USER':'zammad','ZAMMAD_DB_PASS':password},'volumes':['db:/var/lib/postgresql/data',str(folder/'init.sh')+':/docker-entrypoint-initdb.d/10-init.sh:ro'],'mem_limit':'256m'},
            'redis':{'image':locked['redis']['locked'],'mem_limit':'96m'},
            'cache':{'image':locked['memcached']['locked'],'command':['memcached','-m','32'],'mem_limit':'64m'},
            'mail':{'image':MAILPIT_IMAGE,'ports':[f'127.0.0.1:{mail_port}:8025'],'environment':{'MP_MAX_MESSAGES':'30'},'mem_limit':'64m'},
            'init':{**app,'command':['zammad-init'],'user':'0:0'},
            'rails':{**app,'command':['zammad-railsserver']},
            'nginx':{**app,'environment':{**env,'ZAMMAD_RAILSSERVER_HOST':'rails'},'command':['zammad-nginx'],'ports':[f'127.0.0.1:{port}:8080'],'mem_limit':'96m'},
            'priyo-bridge':{'image':'priyo-cx/bridge:0.3.0','environment':{'BRIDGE_DATABASE_URL':'sqlite:////tmp/native-test.db','BRIDGE_WEBHOOK_SECRET':secret,'BRIDGE_OPERATOR_TOKEN':operator,'BRIDGE_ZAMMAD_URL':'http://nginx:8080','BRIDGE_PUBLIC_ORIGIN':'http://testserver'},'command':['sh','-c','python -m priyo_bridge.migrate && exec uvicorn priyo_bridge.api:app --host 0.0.0.0 --port 8100 --no-access-log'],'read_only':True,'tmpfs':['/tmp:uid=10001,gid=10001'],'ports':[f'127.0.0.1:{bridge_port}:8100'],'mem_limit':'192m','cap_drop':['ALL'],'security_opt':['no-new-privileges:true']},
        }
        if args.with_chat:
            services['websocket'] = {**app, 'command':['zammad-websocket']}
            services['nginx']['environment']['ZAMMAD_WEBSOCKET_HOST'] = 'websocket'
        compose=folder/'compose.json';compose.write_text(json.dumps({'name':project,'services':services,'volumes':{'db':{},'storage':{}}}));compose.chmod(0o600)
        command=['docker','compose','-f',str(compose)]
        def run(*args):
            return subprocess.run([*command,*args],check=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True).stdout
        try:
            print('Starting isolated native dependencies…',flush=True)
            run('up','-d','db','redis','cache','priyo-bridge','mail');run('run','--rm','init');run('up','-d','rails','nginx', *(['websocket'] if args.with_chat else []))
            print('Native database initialized; checking real sessions…',flush=True)
            base=f'http://127.0.0.1:{port}'
            c=httpx.Client(base_url=base,timeout=45,trust_env=False,headers={'X-Browser-Fingerprint':'priyo-disposable-qualification'})
            for attempt in range(120):
                try:
                    r=c.get('/api/v1/signshow')
                    if r.status_code==200:break
                except httpx.HTTPError:pass
                time.sleep(1)
            else:raise RuntimeError('Native server did not become ready.')
            r=c.post('/api/v1/users',headers={'X-CSRF-Token':r.headers['csrf-token']},json={'firstname':'Synthetic','lastname':'Supervisor','email':'supervisor@priyo-test.invalid','password':password});assert r.status_code==201, 'First administrator setup failed.'
            r=c.get('/api/v1/signshow');r=c.post('/api/v1/signin',headers={'X-CSRF-Token':r.headers['csrf-token']},json={'username':'supervisor@priyo-test.invalid','password':password});assert r.status_code==201, 'Native sign-in failed.'
            class Native:
                def request(self,method,path,data=None):
                    if method!='GET':c.headers['X-CSRF-Token']=c.get('/api/v1/users/me').headers['csrf-token']
                    result=c.request(method,path,json=data) if data is not None else c.request(method,path)
                    if result.status_code>=400:raise RuntimeError(f'Native {method} {path.split("?")[0]} failed: HTTP {result.status_code}')
                    return result.json()
                def all(self,resource):
                    result=[]
                    for page in range(1,100):
                        rows=self.request('GET',f'/api/v1/{resource}?per_page=100&page={page}');result+=rows
                        if len(rows)<100:return result
                    raise RuntimeError('Native pagination exceeded limit.')
            native=Native();config=json.loads((ROOT/'config/bootstrap.json').read_text())
            configure(native,config,secret);configure(native,config,secret,True,'Synthetic Priyo');configure(native,config,secret,True,'Synthetic Priyo')
            hooks=native.all('webhooks');assert sum(row['name']==config['webhook_name'] for row in hooks)==1
            assert all(sum(row['name']==f'Priyo CX - ticket {event} metadata' for row in native.all('triggers'))==1 for event in ('create','update'))
            print('Native login and repeated bootstrap passed; checking access and events…',flush=True)
            roles={row['name']:row['id'] for row in native.all('roles')}
            customer=native.request('POST','/api/v1/users',{'firstname':'Synthetic','lastname':'Customer','email':'customer@priyo-test.invalid','password':password,'role_ids':[roles['Customer']],'active':True})
            ticket=native.request('POST','/api/v1/tickets',{'title':'Synthetic native qualification','group_id':1,'customer_id':customer['id'],'state':'new','priority':'2 normal','article':{'subject':'Synthetic test','body':'No real customer data. Qualification only.','type':'note','internal':True}})
            settings=Settings(database_url='sqlite:///'+str(folder/'workspace.db'),webhook_secret=secret,operator_token=operator,zammad_url=base,public_origin='http://testserver',clamd_host=os.environ.get('PRIYO_TEST_CLAMD_HOST',''),clamd_port=int(os.environ.get('PRIYO_TEST_CLAMD_PORT','3310')))
            engine,sessions=connect(settings.database_url.get_secret_value());migrate(engine)
            fixture_bytes = 'Synthetic attachment — নমুনা\n'.encode('utf-8')
            def scan_fixture(content):
                if content != fixture_bytes:
                    raise HTTPException(422, 'Only the disposable attachment fixture is accepted.')
            attachment = {'filename':'synthetic-attachment.txt','data':base64.b64encode(fixture_bytes).decode('ascii')}
            app=create_app(settings,engine,sessions)
            if not settings.clamd_host:
                app.state.attachment_scanner=scan_fixture
            print('Attachment scanner: actual clamd' if settings.clamd_host else 'Attachment scanner: fixture only', flush=True)
            with TestClient(app) as workspace:
                # Check the actual customer authorization shape before long staff probes.
                with httpx.Client(base_url=base,timeout=45,trust_env=False,headers={'X-Browser-Fingerprint':'priyo-portal-identity-probe'}) as probe:
                    token=probe.get('/api/v1/signshow').headers['csrf-token']
                    signed=probe.post('/api/v1/signin',headers={'X-CSRF-Token':token},json={'username':'customer@priyo-test.invalid','password':password})
                    assert signed.status_code==201
                    workspace.cookies.update(dict(probe.cookies))
                    portal_me=workspace.get('/cx/portal/me')
                    assert portal_me.status_code==200,f'Native customer portal identity: {portal_me.status_code} {portal_me.text}'
                workspace.cookies.update(dict(c.cookies));me=workspace.get('/cx/me');assert me.status_code==200 and me.json()['manager']
                assert workspace.get('/cx/people?q=Synthetic&supervisors=true').status_code==200
                packaged=httpx.get(f'http://127.0.0.1:{bridge_port}/cx/me',cookies=dict(c.cookies),timeout=55,trust_env=False)
                assert packaged.status_code==200 and packaged.json()['manager'], 'Packaged native session authorization failed.'
                headers={'Origin':'http://testserver','X-Priyo-Request':'1'}
                created=workspace.post('/cx/records/incidents',headers=headers,json={'group_id':1,'ticket_id':ticket['id'],'data':{'title':'Synthetic incident','summary':'Native ticket/session qualification','severity':'minor','status':'investigating','coordinator_id':me.json()['id']}})
                assert created.status_code==201, f'Native authorized write failed: {created.status_code}'
                assert workspace.get('/cx/desk/options').status_code==200
                queue=workspace.get('/cx/desk/tickets?view=all');assert queue.status_code==200 and any(r['id']==ticket['id'] for r in queue.json()['items']), 'Native queue search failed.'
                context=workspace.get('/cx/desk/tickets/'+str(ticket['id']));assert context.status_code==200, 'Native conversation failed.'
                from uuid import uuid4
                # Qualify customer intake as an ordinary native agent, not only admin.
                agent_user=native.request('POST','/api/v1/users',{'firstname':'Synthetic','lastname':'Intake Agent','email':'intake-agent@priyo-test.invalid','password':password,'role_ids':[roles['Agent']],'group_ids':{'1':['full']},'active':True})
                with httpx.Client(base_url=base,timeout=45,trust_env=False,headers={'X-Browser-Fingerprint':'priyo-synthetic-intake-agent'}) as agent_http:
                    signshow=agent_http.get('/api/v1/signshow')
                    signed=agent_http.post('/api/v1/signin',headers={'X-CSRF-Token':signshow.headers['csrf-token']},json={'username':'intake-agent@priyo-test.invalid','password':password})
                    assert signed.status_code==201,'Native intake agent login failed.'
                    workspace.cookies.clear();workspace.cookies.update(dict(agent_http.cookies))
                    from native_saved_replies import qualify as qualify_saved_replies
                    qualify_saved_replies(native,workspace,ticket,customer)
                    assignment_path='/cx/desk/tickets/'+str(ticket['id'])
                    before=workspace.get(assignment_path).json()['ticket']
                    assigned=workspace.put(assignment_path,headers=headers,json={'updated_at':before['updated_at'],'owner_id':agent_user['id']})
                    assert assigned.status_code==200 and assigned.json()['owner_id']==agent_user['id'],f'Native eligible assignment failed: {assigned.status_code} {assigned.text}'
                    # An active agent without full target-group access must not
                    # be silently converted into an unassignment by Zammad.
                    native.request('PUT','/api/v1/users/'+str(agent_user['id']),{'group_ids':{'1':['change']}})
                    workspace.cookies.clear();workspace.cookies.update(dict(c.cookies))
                    context_after_revocation=workspace.get(assignment_path)
                    assert context_after_revocation.status_code==200,'Supervisor lost test ticket access.'
                    before=context_after_revocation.json()['ticket']
                    denied=workspace.put(assignment_path,headers=headers,json={'updated_at':before['updated_at'],'owner_id':agent_user['id']})
                    assert denied.status_code==422,f'Native ineligible assignment was not rejected: {denied.status_code} {denied.text}'
                    native.request('PUT','/api/v1/users/'+str(agent_user['id']),{'group_ids':{'1':['full']}})
                    workspace.cookies.clear();workspace.cookies.update(dict(agent_http.cookies))
                    print('PASS: ordinary native assignment and full-department-access revocation guard.',flush=True)
                    contact={'request_id':str(uuid4()),'firstname':'নতুন','lastname':'Synthetic Contact','email':'intake-customer@priyo-test.invalid','phone':'+880 1700 000000'}
                    intake=workspace.post('/cx/desk/customers',headers=headers,json=contact)
                    assert intake.status_code==200,f'Native agent customer creation failed: {intake.status_code} {intake.text}'
                    intake_customer=intake.json()['customer']
                    repeated=workspace.post('/cx/desk/customers',headers=headers,json=contact)
                    assert repeated.status_code==200 and repeated.json()['duplicate'] and repeated.json()['customer']['id']==intake_customer['id']
                    saved=workspace.get('/cx/desk/customer-requests/'+contact['request_id'])
                    assert saved.status_code==200 and saved.json()['customer']['id']==intake_customer['id']
                    workspace.cookies.clear();workspace.cookies.update(dict(c.cookies))
                    assert workspace.get('/cx/desk/customer-requests/'+contact['request_id']).status_code==404,'Customer receipt leaked to another actor.'
                    native_contact=native.request('GET','/api/v1/users/'+str(intake_customer['id']))
                    assert native_contact['role_ids']==[roles['Customer']],'Customer received unexpected native roles.'
                print('PASS: ordinary native agent customer intake, customer-only role, duplicate receipt and actor-private recovery.',flush=True)
                # A macro's note and metadata share one native update and receipt.
                macro_body = 'Synthetic atomic macro note. No real customer data.'
                macro = workspace.post('/cx/desk/macros', headers=headers, json={
                    'group_id': 1, 'title': 'Synthetic atomic macro', 'priority_id': 2, 'note_body': macro_body,
                })
                assert macro.status_code == 201, macro.text
                macro_path = f"/cx/desk/tickets/{ticket['id']}/macros/{macro.json()['id']}"
                macro_payload = {'request_id': str(uuid4())}
                applied = workspace.post(macro_path, headers=headers, json=macro_payload)
                assert applied.status_code == 200 and applied.json()['duplicate'] is False, applied.text
                repeated = workspace.post(macro_path, headers=headers, json=macro_payload)
                assert repeated.status_code == 200 and repeated.json()['duplicate'] is True, repeated.text
                native_macro = native.request('GET', f"/api/v1/tickets/{ticket['id']}")
                macro_articles = native.request('GET', f"/api/v1/ticket_articles/by_ticket/{ticket['id']}")
                matching = [a for a in macro_articles if a.get('body') == macro_body]
                assert native_macro['priority_id'] == 2 and len(matching) == 1 and matching[0]['internal'] is True
                print('PASS: atomic native macro metadata/private note, duplicate receipt and exactly one article.', flush=True)
                action={'request_id':str(uuid4()),'mode':'note','body':'Synthetic desk private note. No real customer data.'}
                note=workspace.post('/cx/desk/tickets/'+str(ticket['id'])+'/messages',headers=headers,json=action);assert note.status_code==200, f'Native private note failed: {note.status_code}'
                duplicate=workspace.post('/cx/desk/tickets/'+str(ticket['id'])+'/messages',headers=headers,json=action);assert duplicate.status_code==200 and duplicate.json()['duplicate']
                context=workspace.get('/cx/desk/tickets/'+str(ticket['id'])).json();assert any(r['id']==note.json()['article_id'] and r['internal'] for r in context['messages'])
                changed=workspace.put('/cx/desk/tickets/'+str(ticket['id']),headers=headers,json={'updated_at':context['ticket']['updated_at'],'priority_id':3});assert changed.status_code==200, f'Native priority update failed: {changed.status_code}'
                stale=workspace.put('/cx/desk/tickets/'+str(ticket['id']),headers=headers,json={'updated_at':context['ticket']['updated_at'],'priority_id':2})
                assert stale.status_code==409,'Stale native ticket edit was not rejected.'
                assert workspace.get('/cx/desk/tickets/'+str(ticket['id'])).json()['ticket']['priority_id']==3,'Stale edit changed native priority.'
                new_case={'request_id':str(uuid4()),'title':'Synthetic desk-created case','body':'Private initial case context.','group_id':1,'customer_id':intake_customer['id'],'kind':'note','priority_id':2,'attachments':[attachment]}
                created_case=workspace.post('/cx/desk/tickets',headers=headers,json=new_case)
                assert created_case.status_code==200, f'Native dashboard ticket creation failed: {created_case.status_code}'
                duplicate_case=workspace.post('/cx/desk/tickets',headers=headers,json=new_case)
                assert duplicate_case.status_code==200 and duplicate_case.json()['duplicate'] and duplicate_case.json()['ticket']['id']==created_case.json()['ticket']['id'], 'Native duplicate ticket guard failed.'
                creation_receipt=workspace.get('/cx/desk/ticket-requests/'+new_case['request_id'])
                assert creation_receipt.status_code==200 and creation_receipt.json()['ticket']['id']==created_case.json()['ticket']['id']
                created_context=workspace.get('/cx/desk/tickets/'+str(created_case.json()['ticket']['id'])).json()
                assert created_context['messages'][0]['internal'] and created_context['messages'][0]['body']==new_case['body']
                saved_article = created_context['messages'][0]
                [saved_file] = saved_article['attachments']
                assert saved_file['filename'] == attachment['filename']
                attachment_url = f"/cx/desk/tickets/{created_context['ticket']['id']}/articles/{saved_article['id']}/attachments/{saved_file['id']}"
                downloaded = workspace.get(attachment_url)
                assert downloaded.status_code == 200 and downloaded.content == fixture_bytes, 'Native attachment bytes did not round-trip.'
                assert downloaded.headers['content-disposition'].startswith('attachment;')
                # No scheduler service exists in this disposable stack. This
                # channel uses loopback/discard and synthetic .invalid envelopes;
                # qualify native queued storage only, never actual delivery.
                email_seed=r"""
channel = Channel.create!(area: 'Email::Account', options: {outbound: {adapter: 'smtp', options: {host: '127.0.0.1', port: 9, ssl: false}}}, active: true, created_by_id: 1, updated_by_id: 1)
address = EmailAddress.create!(name: 'Synthetic Support', email: 'support@priyo-test.invalid', channel: channel, created_by_id: 1, updated_by_id: 1)
Group.find(1).update!(email_address: address)
"""
                run('exec','-T','rails','bundle','exec','rails','runner',email_seed)
                workspace.cookies.clear();workspace.cookies.update(dict(agent_http.cookies))
                sender_options=workspace.get('/cx/desk/new-ticket-email?group_id=1')
                assert sender_options.status_code==200 and sender_options.json()['email_from']=='support@priyo-test.invalid',f'Ordinary agent sender check failed: {sender_options.text}'
                outgoing={**new_case,'request_id':str(uuid4()),'kind':'email','title':'Synthetic queued outgoing email','body':'নমুনা queued email only.'}
                email_case=workspace.post('/cx/desk/tickets',headers=headers,json=outgoing)
                assert email_case.status_code==200,f'Native outgoing ticket failed: {email_case.status_code} {email_case.text}'
                assert email_case.json()['delivery']=='queued'
                assert workspace.post('/cx/desk/tickets',headers=headers,json=outgoing).json()['duplicate']
                email_id=email_case.json()['ticket']['id']
                email_context=workspace.get('/cx/desk/tickets/'+str(email_id)).json()
                assert email_context['channel']=='email' and email_context['can_reply_email']
                [email_article]=[row for row in email_context['messages'] if row['sender']=='Agent' and row['type']=='email']
                assert not email_article['internal'] and email_article['body']==outgoing['body']
                assert 'support@priyo-test.invalid' in email_article['from'] and 'intake-customer@priyo-test.invalid' in email_article['to']
                [email_file]=email_article['attachments']
                email_bytes=workspace.get(f"/cx/desk/tickets/{email_id}/articles/{email_article['id']}/attachments/{email_file['id']}")
                assert email_bytes.status_code==200 and email_bytes.content==fixture_bytes
                assert workspace.get('/cx/desk/ticket-requests/'+outgoing['request_id']).json()['ticket']['id']==email_id
                assert email_article['delivery']['status']=='unconfirmed','Missing native attempt was presented as recipient delivery.'
                # Deliberately exercise only the isolated loopback SMTP fixture.
                # No scheduler is running and no real recipient can be reached.
                fail_attempt=f"begin; TicketArticleCommunicateEmailJob.perform_now({email_article['id']}); rescue StandardError; end"
                run('exec','-T','rails','bundle','exec','rails','runner',fail_attempt)
                failed_context=workspace.get('/cx/desk/tickets/'+str(email_id)).json()
                failed_article=next(row for row in failed_context['messages'] if row['id']==email_article['id'])
                assert failed_article['delivery']['status']=='attempt_failed' and failed_article['delivery']['attempts']>=1,'Native failed SMTP attempt was not reconciled.'
                assert 'preferences' not in failed_article,'Raw native provider diagnostics escaped into desk payload.'
                print('PASS: native loopback-only failed email attempt metadata; no recipient delivery or automatic Priyo resend.',flush=True)
                workspace.cookies.clear();workspace.cookies.update(dict(c.cookies))
                print('PASS: ordinary-agent outbound first email, duplicate receipt, public envelope, reply eligibility and scanned attachment bytes; storage/queue only.',flush=True)
                phone_case=workspace.post('/cx/desk/tickets',headers=headers,json={**new_case,'request_id':str(uuid4()),'kind':'phone','title':'Synthetic recorded call','attachments':[]})
                assert phone_case.status_code==200, f'Native call-record ticket failed: {phone_case.status_code}'
                call_context=workspace.get('/cx/desk/tickets/'+str(phone_case.json()['ticket']['id'])).json()
                assert call_context['channel']=='phone' and call_context['messages'][0]['internal'] is False
                phone_queue=workspace.get('/cx/desk/tickets?view=all&source=phone')
                assert phone_queue.status_code==200 and any(row['id']==phone_case.json()['ticket']['id'] for row in phone_queue.json()['items']),f'Native source filter missed recorded call: {phone_queue.status_code} {phone_queue.text[:700]}'
                assert not any(row['id']==created_case.json()['ticket']['id'] for row in phone_queue.json()['items']),'Native source filter included private-note-created ticket.'
                closed_state=next(row['id'] for row in native.request('GET','/api/v1/ticket_states') if row['name']=='closed')
                close_call=workspace.put('/cx/desk/tickets/'+str(phone_case.json()['ticket']['id']),headers=headers,json={'updated_at':call_context['ticket']['updated_at'],'state_id':closed_state})
                assert close_call.status_code==200,'Could not close test call.'
                closed_calls=workspace.get('/cx/desk/tickets?view=closed&source=phone')
                assert closed_calls.status_code==200 and any(row['id']==phone_case.json()['ticket']['id'] for row in closed_calls.json()['items']),f'Closed-source selector failed: {closed_calls.status_code} {closed_calls.text[:700]}'
                open_calls=workspace.get('/cx/desk/tickets?view=open&source=phone')
                assert open_calls.status_code==200 and not any(row['id']==phone_case.json()['ticket']['id'] for row in open_calls.json()['items']),'Closed call leaked into open source queue.'
                print('PASS: native ticket creation-channel filter includes phone, excludes note and composes with closed/open status.',flush=True)
                counts=workspace.get('/cx/desk/reports');assert counts.status_code==200,'Native structured counts failed.'
                for report_view in ('open','unassigned','high_priority','closed'):
                    report_queue=workspace.get('/cx/desk/tickets?view='+report_view)
                    assert report_queue.status_code==200 and report_queue.json()['next_page'] is None,'Native report queue fixture exceeded a page or failed.'
                    assert len(report_queue.json()['items'])==counts.json()['counts'][report_view],f'Native {report_view} count/queue mismatch.'
                exact=workspace.get('/cx/desk/tickets',params={'view':'all','q':'id:'+str(phone_case.json()['ticket']['id'])})
                assert exact.status_code==200 and [row['id'] for row in exact.json()['items']]==[phone_case.json()['ticket']['id']],'Native exact-case structured lookup failed.'
                print('PASS: SQL-fallback report/queue parity and exact case lookup.',flush=True)
                assert workspace.get('/cx/desk/reports').status_code==200, 'Native reporting counts failed.'
                assert workspace.get('/cx/desk/knowledge').status_code==200, 'Native knowledge initialization failed.'
                receipt=workspace.get('/cx/desk/tickets/'+str(ticket['id'])+'/messages/'+action['request_id'])
                assert receipt.status_code==200 and receipt.json()['status']=='posted', 'Native send receipt failed.'
                print('Qualifying populated native knowledge assets and reader permissions…',flush=True)
                kb_seed=r"""
UserInfo.current_user_id = User.find_by!(email: 'supervisor@priyo-test.invalid').id
editor = Role.create!(name: 'Synthetic knowledge editor', permissions: [Permission.find_by!(name: 'knowledge_base.editor')])
reader = Role.create!(name: 'Synthetic knowledge reader', permissions: Permission.where(name: %w[ticket.agent knowledge_base.reader]))
User.find(UserInfo.current_user_id).roles << editor
kb = KnowledgeBase.create!(active: true, iconset: 'FontAwesome', color_highlight: '#2465d1', color_header: '#253650', color_header_link: '#ffffff', category_layout: 'list', homepage_layout: 'list', kb_locales_attributes: [{system_locale: Locale.find_by!(locale: 'en-us'), primary: true}])
locale = kb.kb_locales.first
category = KnowledgeBase::Category.create!(knowledge_base: kb, category_icon: 'f115', translations_attributes: [{kb_locale: locale, title: 'Synthetic procedures'}])
ids = {}
answer_ids = {}
{public: 'Synthetic public procedure', internal: 'Synthetic internal procedure', draft: 'Synthetic draft procedure'}.each do |visibility,title|
  answer = KnowledgeBase::Answer.create!(category: category)
  translation = KnowledgeBase::Answer::Translation.create!(answer: answer, kb_locale: locale, title: title, content_attributes: {body: '<p>Synthetic guidance only.</p>'})
  answer.update!(published_at: 1.hour.ago) if visibility == :public
  answer.update!(internal_at: 1.hour.ago) if visibility == :internal
  ids[visibility] = translation.id
  answer_ids[visibility] = answer.id
end
puts 'PRIYO_KB_FIXTURE=' + {ids: ids, answer_ids: answer_ids, category_id: category.id, knowledge_base_id: kb.id, reader_role_id: reader.id, reader_permission_id: Permission.find_by!(name: 'knowledge_base.reader').id}.to_json
"""
                assert workspace.get('/cx/portal/help').json() == {'available': False}, 'Help was advertised before an active knowledge base existed.'
                seeded=run('exec','-T','rails','bundle','exec','rails','runner',kb_seed)
                assert workspace.get('/cx/portal/help').json() == {'available': True}, 'Public help was unavailable with the active knowledge base.'
                fixture=json.loads(next(line.split('=',1)[1] for line in seeded.splitlines() if line.startswith('PRIYO_KB_FIXTURE=')))
                with httpx.Client(base_url=base, timeout=45, follow_redirects=True, trust_env=False) as visitor:
                    public_help = visitor.get('/help')
                    assert public_help.status_code == 200, 'Guest could not open public help.'
                    help_category = public_help.url.path.rstrip('/') + '/' + str(fixture['category_id'])
                    category_page = visitor.get(help_category)
                    assert category_page.status_code == 200 and 'Synthetic public procedure' in category_page.text
                    assert 'Synthetic internal procedure' not in category_page.text and 'Synthetic draft procedure' not in category_page.text
                    for visibility, answer_id in fixture['answer_ids'].items():
                        answer_page = visitor.get(f'{help_category}/{answer_id}')
                        assert answer_page.status_code == (200 if visibility == 'public' else 404), visibility
                widget = workspace.get('/cx/widget/settings')
                assert widget.status_code == 200, 'Administrator could not read widget settings.'
                saved_widget = workspace.put('/cx/widget/settings', headers=headers, json={
                    'version': widget.json()['version'],
                    'settings': widget.json()['settings'] | {'enabled': True, 'knowledge_base': fixture['knowledge_base_id']},
                })
                assert saved_widget.status_code == 200, saved_widget.text
                widget_results = workspace.get('/cx/widget/knowledge?q=Synthetic')
                assert widget_results.status_code == 200, widget_results.text
                assert [row['title'] for row in widget_results.json()['items']] == ['Synthetic public procedure']
                widget_article = workspace.get('/cx/widget/article', params={'path': widget_results.json()['items'][0]['url']})
                assert widget_article.status_code == 200 and widget_article.json()['body'] == 'Synthetic guidance only.'
                private_article = f"/help/en-us/{fixture['category_id']}/{fixture['answer_ids']['internal']}"
                assert workspace.get('/cx/widget/article', params={'path': private_article}).status_code == 404
                packaged_frame = httpx.get(f'http://127.0.0.1:{bridge_port}/workspace/widget.html', timeout=15, trust_env=False)
                assert packaged_frame.status_code == 200 and 'Priyo Support' in packaged_frame.text
                packaged_loader = httpx.get(f'http://127.0.0.1:{bridge_port}/workspace/widget.js', timeout=15, trust_env=False)
                assert packaged_loader.status_code == 200 and packaged_loader.headers['Cross-Origin-Resource-Policy'] == 'cross-origin'
                print('PASS: native widget settings, public-only knowledge search and packaged embed assets.', flush=True)
                articles=workspace.get('/cx/desk/knowledge')
                assert articles.status_code==200 and {r['id'] for r in articles.json()['items']}==set(fixture['ids'].values()), 'Populated editor knowledge listing failed.'
                article=workspace.get('/cx/desk/knowledge/'+str(fixture['ids']['internal']))
                assert article.status_code==200 and article.json()['body']=='Synthetic guidance only.' and article.json()['category']=='Synthetic procedures', 'Populated native knowledge body/category failed.'
                insert_prefix=f"/cx/desk/tickets/{ticket['id']}/knowledge-inserts"
                public_inserts=workspace.get(insert_prefix+'?mode=email')
                assert public_inserts.status_code==200 and {r['id'] for r in public_inserts.json()['items']}=={fixture['ids']['public']}
                assert workspace.get(insert_prefix+'/'+str(fixture['ids']['internal'])+'?mode=email').status_code==404
                internal_insert=workspace.get(insert_prefix+'/'+str(fixture['ids']['internal'])+'?mode=note')
                assert internal_insert.status_code==200 and internal_insert.json()['restricted'] and internal_insert.json()['body']=='Synthetic guidance only.'
                native.request('POST','/api/v1/users',{'firstname':'Synthetic','lastname':'Knowledge reader','email':'kb-reader@priyo-test.invalid','password':password,'role_ids':[fixture['reader_role_id']],'active':True})
                with httpx.Client(base_url=base,timeout=45,trust_env=False,headers={'X-Browser-Fingerprint':'priyo-synthetic-reader'}) as reader:
                    token=reader.get('/api/v1/signshow').headers['csrf-token']
                    login=reader.post('/api/v1/signin',headers={'X-CSRF-Token':token},json={'username':'kb-reader@priyo-test.invalid','password':password});assert login.status_code==201
                    workspace.cookies.clear();workspace.cookies.update(dict(reader.cookies))
                    listing=workspace.get('/cx/desk/knowledge');assert listing.status_code==200
                    assert {r['id'] for r in listing.json()['items']}=={fixture['ids']['public'],fixture['ids']['internal']}, 'Knowledge reader saw wrong publication scope.'
                    assert workspace.get('/cx/desk/knowledge/'+str(fixture['ids']['internal'])).status_code==200
                    assert workspace.get('/cx/desk/knowledge/'+str(fixture['ids']['draft'])).status_code==404
                    revoke=f"role=Role.find({fixture['reader_role_id']});role.permissions.delete(Permission.find({fixture['reader_permission_id']}))"
                    run('exec','-T','rails','bundle','exec','rails','runner',revoke)
                    assert workspace.get('/cx/desk/knowledge/'+str(fixture['ids']['internal'])).status_code in (403,404), 'Revoked knowledge access was retained.'
                workspace.cookies.clear()
                workspace.cookies.update(dict(c.cookies))
                print('Qualifying bridge knowledge publish/revoke against native Zammad…',flush=True)
                # Phase 4 probe: draft (intake agent) -> approve -> publish
                # (supervisor, knowledge_base.editor) -> guest /help read ->
                # revoke -> guest 404 + agent-library absence. This is the
                # qualification gate for the native POST/PATCH contract in
                # priyo_bridge/knowledge_publish.py; the bridge unit tests
                # only prove the state machine against a test double.
                with httpx.Client(base_url=base,timeout=45,trust_env=False,headers={'X-Browser-Fingerprint':'priyo-synthetic-kb-author'}) as author_http:
                    token=author_http.get('/api/v1/signshow').headers['csrf-token']
                    login=author_http.post('/api/v1/signin',headers={'X-CSRF-Token':token},json={'username':'intake-agent@priyo-test.invalid','password':password});assert login.status_code==201
                    workspace.cookies.clear();workspace.cookies.update(dict(author_http.cookies))
                    kb_draft=workspace.post('/cx/desk/knowledge/drafts',headers=headers,json={'group_id':1,'title':'Synthetic published procedure','body':'Synthetic published guidance only.','audience':'public','locale':'en-us','category_id':fixture['category_id']})
                    assert kb_draft.status_code==201, kb_draft.text
                    kb_draft_id=kb_draft.json()['id']
                workspace.cookies.clear()
                workspace.cookies.update(dict(c.cookies))
                assert workspace.post(f'/cx/desk/knowledge/drafts/{kb_draft_id}/publish',headers=headers,json={}).status_code==409, 'Unapproved draft was publishable.'
                assert workspace.post(f'/cx/desk/knowledge/drafts/{kb_draft_id}/approve',headers=headers,json={}).status_code==200, 'Supervisor approval failed.'
                kb_published=workspace.post(f'/cx/desk/knowledge/drafts/{kb_draft_id}/publish',headers=headers,json={})
                assert kb_published.status_code==200, kb_published.text
                assert kb_published.json()['status']=='published' and kb_published.json()['native_answer_id'], 'Draft was not recorded as published.'
                kb_answer_id=kb_published.json()['native_answer_id']
                with httpx.Client(base_url=base,timeout=45,follow_redirects=True,trust_env=False) as guest:
                    kb_help=guest.get(f'{help_category}/{kb_answer_id}')
                    assert kb_help.status_code==200 and 'Synthetic published procedure' in kb_help.text, 'Published draft was not readable in the guest help center.'
                kb_listing=workspace.get('/cx/desk/knowledge')
                assert kb_listing.status_code==200 and kb_answer_id in {r['answer_id'] for r in kb_listing.json()['items']}, 'Published draft missing from the agent library.'
                kb_revoked=workspace.post(f'/cx/desk/knowledge/drafts/{kb_draft_id}/revoke',headers=headers,json={})
                assert kb_revoked.status_code==200 and kb_revoked.json()['status']=='revoked', kb_revoked.text
                with httpx.Client(base_url=base,timeout=45,follow_redirects=True,trust_env=False) as guest:
                    assert guest.get(f'{help_category}/{kb_answer_id}').status_code==404, 'Revoked article stayed readable in the guest help center.'
                assert kb_answer_id not in {r['answer_id'] for r in workspace.get('/cx/desk/knowledge').json()['items']}, 'Revoked article stayed in the agent library.'
                print('PASS: native knowledge draft/approve/publish/revoke with guest help-center readback.',flush=True)
                print('Qualifying Phase 5 automation/routing/SLA/approval gates against native Zammad…',flush=True)
                # Phase 5 probe: (a) one native Sla record holds
                # first_response_time + update_time + solution_time together
                # (the recorded gap, resolved by the admin docs — this is the
                # live check); (b) bridge SLA policy + holiday + business-clock
                # read against the live ticket; (c) skill/capacity routing
                # allocation against the live ticket, with an audit row;
                # (d) approval-gated close refused (409) then allowed once
                # approved. Bridge unit tests only prove these against a test
                # double; this probe is the qualification gate. It does NOT
                # create a real native SLA (that needs a deployment calendar
                # and is a manual admin mirror step) and it does NOT test
                # concurrent allocation against live native (see REPORT.md).
                sla_model=run('exec','-T','rails','bundle','exec','rails','runner',"sla=Sla.new(name:'Synthetic Phase 5',first_response_time:60,update_time:120,solution_time:480);puts [sla.first_response_time,sla.update_time,sla.solution_time].join(',')")
                assert '60,120,480' in sla_model, f'Native SLA cannot hold all three timers on one record: {sla_model}'
                phase5_policy=workspace.post('/cx/desk/sla-policies',headers=headers,json={'group_id':1,'name':'Synthetic Phase 5 SLA','first_response_minutes':5,'resolution_minutes':1440,'update_minutes':60,'update_mode':'between_agent_updates'})
                assert phase5_policy.status_code==201, phase5_policy.text
                phase5_holiday=workspace.post('/cx/desk/sla-holidays',headers=headers,json={'group_id':1,'date':'2027-01-01','name':'Synthetic holiday'})
                assert phase5_holiday.status_code==201, phase5_holiday.text
                sla_read=workspace.get(f"/cx/desk/tickets/{ticket['id']}/sla")
                assert sla_read.status_code==200, sla_read.text
                sla_body=sla_read.json()['policy']
                assert sla_body['native_mirror']['timers']==['first_response','update','solution'], sla_body
                assert sla_body['calendar']['timezone']=='Asia/Dhaka'
                assert sla_body['update'] is not None and sla_body['update']['target_minutes']==60
                supervisor_id=me.json()['id']
                capacity=workspace.put('/cx/desk/workforce/capacity',headers=headers,json={'group_id':1,'agent_id':supervisor_id,'max_open_tickets':10,'skills':['payments'],'available_for_routing':True})
                assert capacity.status_code==200, capacity.text
                rule=workspace.post('/cx/desk/routing-rules',headers=headers,json={'group_id':1,'name':'Synthetic Phase 5 routing','mode':'least_busy','required_skills':['payments']})
                assert rule.status_code==201, rule.text
                routed=workspace.post(f"/cx/desk/tickets/{ticket['id']}/route",headers=headers,json={})
                assert routed.status_code==200, routed.text
                assert routed.json()['applied'] is True and routed.json()['owner_id']==supervisor_id, routed.text
                allocation_activity=workspace.get('/cx/record/'+routed.json()['allocation_id']+'/activity')
                assert any(event['action']=='routing.assigned' for event in allocation_activity.json()), 'Live routing assignment was not audited.'
                # An approver must be a real active support agent: real Zammad
                # 7.3.0 users/search with permissions[]=ticket.agent only returns
                # users whose roles grant ticket.agent, and the Admin role does
                # NOT grant it (db/seeds/permissions.rb), so an Admin-only user
                # is refused with "Choose an active support agent". Seed the
                # approver as Admin+Agent, as Zammad itself seeds its first
                # admin, so the approval creation passes the agent check and
                # the supervisor check (Admin grants admin.role).
                # The approver also needs direct membership of group 1: the
                # decision is a write to a group-1 record, and the bridge
                # checks group access from the user JSON's group_ids, which
                # real Zammad 7.3.0 reports as direct memberships only
                # (HasGroups#groups_access_map) — the seeded Admin/Agent
                # roles carry no groups (db/seeds/roles.rb), so a user
                # created without group_ids has no group access and the
                # decision is correctly refused with "You do not have access
                # to this support group." (PR #6 run 7). Seed it the same
                # way the intake agent above is seeded.
                second_admin=native.request('POST','/api/v1/users',{'firstname':'Synthetic','lastname':'Approver','email':'approver@priyo-test.invalid','password':password,'role_ids':[roles['Admin'],roles['Agent']],'group_ids':{'1':['full']},'active':True})
                approval=workspace.post('/cx/records/approvals',headers=headers,json={'group_id':1,'ticket_id':ticket['id'],'data':{'title':'Synthetic close approval','reason':'Qualification only.','approver_ids':[second_admin['id']],'gated_state_id':closed_state,'gated_state_name':'closed'}})
                assert approval.status_code==201, approval.text
                approval_id=approval.json()['id']
                detail=workspace.get(f"/cx/desk/tickets/{ticket['id']}").json()
                refused=workspace.put(f"/cx/desk/tickets/{ticket['id']}",headers=headers,json={'updated_at':detail['ticket']['updated_at'],'state_id':closed_state})
                assert refused.status_code==409 and refused.json()['detail']['code']=='approval_required', f'Unapproved close was not refused by the bridge: {refused.status_code} {refused.text}'
                with httpx.Client(base_url=base,timeout=45,trust_env=False,headers={'X-Browser-Fingerprint':'priyo-synthetic-approver'}) as approver_http:
                    signshow=approver_http.get('/api/v1/signshow')
                    login=approver_http.post('/api/v1/signin',headers={'X-CSRF-Token':signshow.headers['csrf-token']},json={'username':'approver@priyo-test.invalid','password':password});assert login.status_code==201
                    workspace.cookies.clear();workspace.cookies.update(dict(approver_http.cookies))
                    decision=workspace.post(f'/cx/approvals/{approval_id}/decision',headers=headers,json={'version':1,'decision':'approved','comment':'Verified in qualification.'})
                    assert decision.status_code==200, decision.text
                workspace.cookies.clear()
                workspace.cookies.update(dict(c.cookies))
                detail=workspace.get(f"/cx/desk/tickets/{ticket['id']}").json()
                allowed=workspace.put(f"/cx/desk/tickets/{ticket['id']}",headers=headers,json={'updated_at':detail['ticket']['updated_at'],'state_id':closed_state})
                assert allowed.status_code==200, allowed.text
                print('PASS: native SLA three-timer model, bridge SLA business clocks, live routing allocation with audit, and approval-gated close refused then approved.',flush=True)
                print('Qualifying Phase 6 AI assistance against native Zammad…',flush=True)
                # Phase 6 probe: (a) copilot suggest is labelled model output,
                # grounded, human-review-only, and refuses an unconfigured
                # provider (409); (b) feedback + one-shot acceptance with an
                # audit record and no native write; (c) QA sampling policy,
                # human-only review (ai_score refused), dispute + corrected
                # resolution, calibration, trends; (d) eval programme —
                # corpus seed (Bengali + English), prompt version release,
                # deterministic corpus run (5/6: the out-of-scope case must
                # fail), human review queue, dashboard; (e) autonomous agent
                # stays deferred (GET reports D5, POST is 501). No live LLM
                # provider is called anywhere in this probe: there is none
                # configured. Bridge unit tests only prove these against a
                # test double; this probe is the qualification gate.
                suggest=workspace.post(f"/cx/desk/tickets/{ticket['id']}/copilot-suggest",headers=headers,json={'mode':'email'})
                assert suggest.status_code==200, suggest.text
                assert suggest.json()['label']=='model_output' and suggest.json()['requires_human_review'] is True and suggest.json()['auto_send'] is False
                assert suggest.json()['provider']=='deterministic' and suggest.json()['cost']=={'prompt_tokens':0,'completion_tokens':0,'calls':0}
                assert workspace.post(f"/cx/desk/tickets/{ticket['id']}/copilot-suggest",headers=headers,json={'mode':'email','provider':'openai'}).status_code==409, 'Unconfigured AI provider was not refused.'
                if suggest.json()['suggestion_id']:
                    sid=suggest.json()['suggestion_id']
                    assert workspace.post(f"/cx/desk/tickets/{ticket['id']}/copilot-suggestions/{sid}/feedback",headers=headers,json={'outcome':'accepted'}).status_code==200
                    accepted=workspace.post(f"/cx/desk/tickets/{ticket['id']}/copilot-suggestions/{sid}/accept",headers=headers,json={})
                    assert accepted.status_code==200 and accepted.json()['status']=='accepted', accepted.text
                    assert workspace.post(f"/cx/desk/tickets/{ticket['id']}/copilot-suggestions/{sid}/accept",headers=headers,json={}).status_code==409, 'Accepted suggestion could be accepted twice.'
                policy6=workspace.post('/cx/desk/qa/sampling-policies',headers=headers,json={'group_id':1,'name':'Synthetic Phase 6 sample','strategy':'random','sample_percent':10})
                assert policy6.status_code==201, policy6.text
                review6=workspace.post('/cx/desk/qa/reviews',headers=headers,json={'group_id':1,'ticket_id':ticket['id'],'agent_id':supervisor_id,'scores':{'accuracy':4,'empathy':5,'communication':4,'process':3,'compliance':5,'resolution':4},'sampled_via':'random'})
                assert review6.status_code==201, review6.text
                assert review6.json()['overall']==4.17
                assert workspace.post('/cx/desk/qa/reviews',headers=headers,json={'group_id':1,'ticket_id':ticket['id'],'agent_id':supervisor_id,'scores':{'accuracy':5,'empathy':5,'communication':5,'process':5,'compliance':5,'resolution':5},'ai_score':{'overall':5}}).status_code==422, 'AI-assisted QA scoring was not refused.'
                dispute6=workspace.post(f"/cx/desk/qa/reviews/{review6.json()['id']}/dispute",headers=headers,json={'reason':'Synthetic dispute for qualification.'})
                assert dispute6.status_code==201, dispute6.text
                resolved6=workspace.post(f"/cx/desk/qa/disputes/{dispute6.json()['id']}/resolve",headers=headers,json={'decision':'upheld'})
                assert resolved6.status_code==200 and resolved6.json()['review']['status']=='final', resolved6.text
                trends6=workspace.get('/cx/desk/qa/trends?group_id=1')
                assert trends6.status_code==200 and trends6.json()['reviews']>=1 and trends6.json()['ai_scoring']=='not_enabled', trends6.text
                assert workspace.post('/cx/desk/ai/programme/corpus/seed',headers=headers,json={}).status_code==201
                prompt6=workspace.post('/cx/desk/ai/programme/prompt-versions',headers=headers,json={'name':'Synthetic Phase 6 prompt','prompt_text':'Answer only from the cited sources.','policy_version':'policy-1','source_version':'kb-2026-12-04'})
                assert prompt6.status_code==201, prompt6.text
                assert workspace.post(f"/cx/desk/ai/programme/prompt-versions/{prompt6.json()['id']}/release",headers=headers,json={}).status_code==200
                run6=workspace.post('/cx/desk/ai/programme/runs',headers=headers,json={'prompt_version_id':prompt6.json()['id'],'provider':'deterministic'})
                assert run6.status_code==201, run6.text
                assert run6.json()['total']==6 and run6.json()['passed']==5 and run6.json()['failed']==1, run6.text
                assert [r['case_key'] for r in run6.json()['results'] if not r['passed']]==['en-no-matching-source']
                queue6=workspace.get('/cx/desk/ai/programme/review-queue')
                assert queue6.status_code==200 and len(queue6.json()['items'])==1, queue6.text
                assert workspace.post(f"/cx/desk/ai/programme/runs/{run6.json()['id']}/review",headers=headers,json={'case_key':'en-no-matching-source','decision':'fail','notes':'Out-of-scope answer confirmed in qualification.'}).status_code==200
                assert workspace.get('/cx/desk/ai/programme/review-queue').json()['items']==[]
                dash6=workspace.get('/cx/desk/ai/programme/dashboard')
                assert dash6.status_code==200 and dash6.json()['live_provider_evaluation']=='deferred_no_provider_chosen', dash6.text
                auto6=workspace.get('/cx/desk/ai/programme/autonomous-agent')
                assert auto6.status_code==200 and auto6.json()['status']=='deferred' and auto6.json()['decision']=='D5', auto6.text
                assert workspace.post('/cx/desk/ai/programme/autonomous-agent',headers=headers,json={}).status_code==501, 'Autonomous agent was not refused as deferred.'
                print('PASS: native copilot suggestion/feedback/acceptance, human-only QA with dispute, and evaluation programme run with human review; autonomous agent deferred.',flush=True)
                print('Qualifying Phase 7 engagement, workforce and admin against native Zammad…',flush=True)
                # Phase 7 probe: (a) survey suppression is a hard no-send —
                # a suppressed customer gets 409 and no invitation record
                # exists, and the frequency cap refuses a second survey;
                # (b) NPS invitation on the already-closed ticket (the
                # open-ticket refusal is covered by bridge unit tests, not
                # re-proven here: Phase 5 already closed this ticket);
                # (c) coaching links a calibrated QA review and trends
                # reuse QA averages; (d) workforce roster + coverage +
                # moving-average forecast; (e) admin — SSO config refuses
                # credentials and reports native enforcement, audit chain
                # verifies, security status reads; (f) erasure executed by
                # a second supervisor deletes the bridge records (verified
                # by re-reading: invitations and suppressions gone, export
                # empty) while reporting native erasure pending. Bridge
                # unit tests only prove these against a test double; this
                # probe is the qualification gate. No live delivery
                # provider is called: survey invitations are recorded,
                # not sent.
                cust7=customer['id']
                survey7=workspace.post('/cx/desk/surveys/definitions',headers=headers,json={'group_id':1,'name':'Synthetic Phase 7 NPS','kind':'nps','trigger':'ticket_closed','channel':'portal'})
                assert survey7.status_code==201, survey7.text
                survey_id7=survey7.json()['id']
                assert workspace.post('/cx/desk/surveys/suppressions',headers=headers,json={'customer_id':cust7,'channel':'all','reason':'Synthetic Phase 7 suppression.'}).status_code==201
                assert workspace.post('/cx/desk/surveys/invitations',headers=headers,json={'survey_id':survey_id7,'customer_id':cust7,'ticket_id':ticket['id']}).status_code==409, 'Suppressed customer was offered a survey.'
                assert workspace.get('/cx/desk/surveys/invitations?group_id=1',headers=headers).json()['items']==[], 'A suppressed invitation left a record behind.'
                supps7=workspace.get('/cx/desk/surveys/suppressions?customer_id='+str(cust7),headers=headers).json()['items']
                assert len(supps7)==1
                assert workspace.post(f"/cx/desk/surveys/suppressions/{supps7[0]['id']}/remove",headers=headers,json={}).status_code==200
                invited7=workspace.post('/cx/desk/surveys/invitations',headers=headers,json={'survey_id':survey_id7,'customer_id':cust7,'ticket_id':ticket['id']})
                assert invited7.status_code==201, invited7.text
                assert invited7.json()['delivery']=='pending_provider'
                assert workspace.post('/cx/desk/surveys/invitations',headers=headers,json={'survey_id':survey_id7,'customer_id':cust7,'ticket_id':ticket['id']}).status_code==409, 'Frequency cap did not refuse a second survey.'
                report7=workspace.get('/cx/desk/surveys/report?group_id=1',headers=headers).json()
                assert report7['invitations']>=1 and report7['delivery']=='pending_provider', report7
                review7=workspace.post('/cx/desk/qa/reviews',headers=headers,json={'group_id':1,'ticket_id':ticket['id'],'agent_id':supervisor_id,'scores':{'accuracy':4,'empathy':5,'communication':4,'process':3,'compliance':5,'resolution':4},'sampled_via':'random'})
                assert review7.status_code==201, review7.text
                session7=workspace.post('/cx/desk/coaching/sessions',headers=headers,json={'group_id':1,'agent_id':supervisor_id,'ticket_id':ticket['id'],'focus_area':'Empathy on first replies','action_plan':'Mirror the concern before troubleshooting.','review_id':review7.json()['id']})
                assert session7.status_code==201, session7.text
                assert session7.json()['review_id']==review7.json()['id']
                trends7=workspace.get('/cx/desk/coaching/trends?group_id=1',headers=headers).json()
                assert trends7['sessions']>=1 and trends7['effectiveness']=='not_measured', trends7
                roster7=workspace.post('/cx/desk/workforce/rosters',headers=headers,json={'group_id':1,'agent_id':supervisor_id,'weekday':6,'start_time':'09:00','end_time':'13:00'})
                assert roster7.status_code==201, roster7.text
                assert workspace.post('/cx/desk/workforce/rosters',headers=headers,json={'group_id':1,'agent_id':supervisor_id,'weekday':6,'start_time':'12:00','end_time':'17:00'}).status_code==409, 'Overlapping roster shift was accepted.'
                coverage7=workspace.get('/cx/desk/workforce/coverage?group_id=1&on=2026-11-29',headers=headers).json()
                assert coverage7['available']>=1 and coverage7['understaffed'] is False, coverage7
                forecast7=workspace.post('/cx/desk/workforce/forecast',headers=headers,json={'group_id':1,'history':[{'date':f'2026-11-{d:02d}','tickets':t} for d,t in zip(range(17,24),[10,12,8,10,14,6,10])],'tickets_per_agent_per_day':8})
                assert forecast7.status_code==200, forecast7.text
                assert forecast7.json()['required_agents']==2 and forecast7.json()['average_daily_tickets']==10.0, forecast7.text
                sso7=workspace.put('/cx/desk/admin/sso-config',headers=headers,json={'group_id':1,'provider':'saml','enabled':True,'issuer_url':'https://idp.example.invalid/saml'})
                assert sso7.status_code==200, sso7.text
                assert sso7.json()['enforcement']=='native' and sso7.json()['verified'] is False, sso7.text
                assert workspace.put('/cx/desk/admin/sso-config',headers=headers,json={'group_id':1,'provider':'oidc','enabled':True,'issuer_url':'https://user:pass@idp.example.invalid/'}).status_code==422, 'SSO config accepted embedded credentials.'
                chain7=workspace.get('/cx/desk/admin/audit-log/verify',headers=headers).json()
                assert chain7['status'] in ('valid','valid_with_erasure_gaps'), chain7
                assert chain7['broken_links']==[], chain7
                assert workspace.get('/cx/desk/admin/security-status?group_id=1',headers=headers).status_code==200
                assert workspace.get('/cx/desk/customers/'+str(cust7),headers=headers).json()['email'], 'Customer profile unreadable.'
                # Erasure, executed by the second supervisor (dual control):
                # bridge records must actually be gone, native stays pending.
                erasure7=workspace.post('/cx/desk/privacy/erasure-requests',headers=headers,json={'group_id':1,'customer_id':cust7,'reason':'Synthetic Phase 7 erasure qualification.'})
                assert erasure7.status_code==201, erasure7.text
                with httpx.Client(base_url=base,timeout=45,trust_env=False,headers={'X-Browser-Fingerprint':'priyo-synthetic-approver'}) as approver_http:
                    signshow=approver_http.get('/api/v1/signshow')
                    login=approver_http.post('/api/v1/signin',headers={'X-CSRF-Token':signshow.headers['csrf-token']},json={'username':'approver@priyo-test.invalid','password':password});assert login.status_code==201
                    workspace.cookies.clear();workspace.cookies.update(dict(approver_http.cookies))
                    executed7=workspace.post(f"/cx/desk/privacy/erasure-requests/{erasure7.json()['id']}/execute",headers=headers,json={})
                    assert executed7.status_code==200, executed7.text
                    assert executed7.json()['status']=='executed' and executed7.json()['native_erasure']=='pending_native_admin', executed7.text
                    assert executed7.json()['bridge_erased']['survey_records']>=1, executed7.text
                workspace.cookies.clear()
                workspace.cookies.update(dict(c.cookies))
                assert workspace.get('/cx/desk/surveys/invitations?group_id=1',headers=headers).json()['items']==[], 'Erased survey invitation still listed.'
                assert workspace.get('/cx/desk/surveys/suppressions?customer_id='+str(cust7),headers=headers).json()['items']==[], 'Erased suppression still listed.'
                assert workspace.post(f"/cx/desk/privacy/erasure-requests/{erasure7.json()['id']}/execute",headers=headers,json={}).status_code in (403,409), 'Executed erasure could run twice.'
                print('PASS: native survey no-send gates, coaching linked to calibrated QA, workforce roster/coverage/forecast, admin SSO/audit-chain status, and bridge-scope erasure verified by absence with native pending.',flush=True)
                published_form = workspace.post('/cx/records/forms', headers=headers, json={
                    'group_id': 1, 'data': {'title': 'Synthetic payment request', 'status': 'published', 'audience': 'customer', 'fields': [
                        {'key': 'reference', 'label': 'Payment reference', 'required': True},
                    ]},
                })
                assert published_form.status_code == 201, published_form.text
                form = published_form.json()
                # Synthetic organization sharing is intentionally broader in
                # native Zammad. Priyo's personal portal must still show only own
                # requests and explicitly public articles/files.
                portal_attachment={**attachment,'mime-type':'text/plain'}
                portal_public=native.request('POST','/api/v1/ticket_articles',{'ticket_id':ticket['id'],'subject':'Synthetic portal history','body':'Public portal fixture — নমুনা','content_type':'text/plain','type':'email','sender':'Customer','internal':False,'from':'customer@priyo-test.invalid','to':'support@priyo-test.invalid','attachments':[portal_attachment]})
                portal_private=native.request('POST','/api/v1/ticket_articles',{'ticket_id':ticket['id'],'body':'Private portal exclusion fixture','content_type':'text/plain','type':'note','sender':'Agent','internal':True,'attachments':[portal_attachment]})
                native_articles=native.request('GET','/api/v1/ticket_articles/by_ticket/'+str(ticket['id']))
                private_file=next(row for row in native_articles if row['id']==portal_private['id'])['attachments'][0]
                organization=native.request('POST','/api/v1/organizations',{'name':'Synthetic portal sharing boundary','shared':True,'active':True})
                for contact_id in (customer['id'],intake_customer['id']):
                    native.request('PUT','/api/v1/users/'+str(contact_id),{'organization_id':organization['id']})
                for case_id in (ticket['id'],created_case.json()['ticket']['id']):
                    native.request('PUT','/api/v1/tickets/'+str(case_id),{'organization_id':organization['id']})
                workspace.cookies.clear();assert workspace.get('/cx/me').status_code==401
                with httpx.Client(base_url=base,timeout=45,trust_env=False,headers={'X-Browser-Fingerprint':'priyo-synthetic-customer'}) as account:
                    token=account.get('/api/v1/signshow').headers['csrf-token']
                    result=account.post('/api/v1/signin',headers={'X-CSRF-Token':token},json={'username':'customer@priyo-test.invalid','password':password});assert result.status_code==201
                    workspace.cookies.update(dict(account.cookies));assert workspace.get('/cx/me').status_code==403
                    assert workspace.get(attachment_url).status_code == 403, 'Customer session accessed a private attachment.'
                    assert workspace.get('/cx/portal/me').status_code==200,'Native customer portal session failed.'
                    portal_case=workspace.get('/cx/portal/tickets/'+str(ticket['id']))
                    assert portal_case.status_code==200,f'Native personal portal history failed: {portal_case.status_code} {portal_case.text}'
                    assert isinstance(portal_case.json()['ticket']['state'],str) and portal_case.json()['attachment_uploads'] is True,'Native expanded portal status/file capability failed.'
                    assert portal_case.json()['milestones']['current'] and len(portal_case.json()['milestones']['stages'])==5,'Native portal milestones failed.'
                    assert workspace.get('/cx/portal/incidents').status_code==200,'Native portal incidents endpoint failed.'
                    public_messages=portal_case.json()['messages']
                    assert portal_private['id'] not in [row['id'] for row in public_messages] and 'Private portal exclusion fixture' not in portal_case.text
                    public_message=next(row for row in public_messages if row['id']==portal_public['id'])
                    [public_file]=public_message['attachments']
                    public_url=f"/cx/portal/tickets/{ticket['id']}/articles/{portal_public['id']}/attachments/{public_file['id']}"
                    public_download=workspace.get(public_url)
                    assert public_download.status_code==200 and public_download.content==fixture_bytes,'Customer public-file bytes failed.'
                    private_url=f"/cx/portal/tickets/{ticket['id']}/articles/{portal_private['id']}/attachments/{private_file['id']}"
                    assert workspace.get(private_url).status_code==404,'Customer portal exposed a private article file.'
                    foreign_id=created_case.json()['ticket']['id']
                    assert account.get('/api/v1/tickets/'+str(foreign_id)).status_code==200,'Synthetic native sharing fixture did not establish organization access.'
                    assert workspace.get('/cx/portal/tickets/'+str(foreign_id)).status_code==404,'Personal portal exposed shared-organization case.'
                    own_queue=workspace.get('/cx/portal/tickets')
                    assert own_queue.status_code==200 and [row['id'] for row in own_queue.json()['items']]==[ticket['id']],f'Native customer search was not own scoped: {own_queue.text}'
                    create_options = workspace.get('/cx/portal/request-options')
                    assert create_options.status_code == 200, create_options.text
                    assert 1 in [row['id'] for row in create_options.json()['groups']], create_options.text
                    assert [row['id'] for row in create_options.json()['forms']] == [form['id']]
                    request_data = {'request_id': str(uuid4()), 'title': 'Synthetic customer request — নমুনা',
                                    'body': 'Customer request with a scanned attachment.', 'group_id': 1,
                                    'attachments': [attachment],
                                    'form': {'id': form['id'], 'version': form['version'], 'values': {'reference': 'SAMPLE-10430'}}}
                    created_request = workspace.post('/cx/portal/tickets', headers=headers, json=request_data)
                    assert created_request.status_code == 200, created_request.text
                    request_ticket = created_request.json()['ticket']
                    repeated_request = workspace.post('/cx/portal/tickets', headers=headers, json=request_data)
                    assert repeated_request.json()['duplicate'] and repeated_request.json()['ticket']['id'] == request_ticket['id']
                    creation_receipt = '/cx/portal/ticket-requests/' + request_data['request_id']
                    assert workspace.get(creation_receipt).json()['ticket']['id'] == request_ticket['id']
                    request_path = '/cx/portal/tickets/' + str(request_ticket['id'])
                    request_history = workspace.get(request_path)
                    assert request_history.status_code == 200, request_history.text
                    # Configured native actions can add other public entries.
                    messages = request_history.json()['messages']
                    customer_messages = [row for row in messages if row['sender'] == 'Customer']
                    assert len(customer_messages) == 1, messages
                    first_article = customer_messages[0]
                    assert first_article['type'] == 'web'
                    assert first_article['body'] == request_data['body'] + '\n\nSynthetic payment request\nPayment reference: SAMPLE-10430'
                    first_file, = first_article['attachments']
                    first_download = workspace.get(f"{request_path}/articles/{first_article['id']}/attachments/{first_file['id']}")
                    assert first_download.status_code == 200 and first_download.content == fixture_bytes
                    native.request('PUT', '/api/v1/tickets/'+str(request_ticket['id']), {'customer_id': intake_customer['id']})
                    assert workspace.get(creation_receipt).status_code == 404
                    print('PASS: native customer request creation, first public web article and scanned file bytes, duplicate recovery and ownership revocation.', flush=True)
                    # A customer follow-up and ordinary-agent public response
                    # remain native web articles; the API confirms storage only.
                    reply_path=f"/cx/portal/tickets/{ticket['id']}/messages"
                    reply_data={'request_id':str(uuid4()),'body':'Customer public follow-up — নমুনা','attachments':[attachment]}
                    reply=workspace.post(reply_path,headers=headers,json=reply_data)
                    assert reply.status_code==200,f'Native customer reply failed: {reply.status_code} {reply.text}'
                    repeated=workspace.post(reply_path,headers=headers,json=reply_data)
                    assert repeated.status_code==200 and repeated.json()['duplicate'] and repeated.json()['article_id']==reply.json()['article_id']
                    assert workspace.get(reply_path+'/'+reply_data['request_id']).json()['status']=='posted'
                    reply_history=workspace.get('/cx/portal/tickets/'+str(ticket['id'])).json()['messages']
                    reply_article=next(row for row in reply_history if row['id']==reply.json()['article_id'])
                    assert reply_article['sender']=='Customer' and reply_article['type']=='web' and reply_article['body']==reply_data['body']
                    [reply_file]=reply_article['attachments']
                    reply_url=f"/cx/portal/tickets/{ticket['id']}/articles/{reply_article['id']}/attachments/{reply_file['id']}"
                    assert workspace.get(reply_url).content==fixture_bytes
                    with httpx.Client(base_url=base,timeout=45,trust_env=False,headers={'X-Browser-Fingerprint':'priyo-public-web-agent'}) as web_agent:
                        token=web_agent.get('/api/v1/signshow').headers['csrf-token']
                        assert web_agent.post('/api/v1/signin',headers={'X-CSRF-Token':token},json={'username':'intake-agent@priyo-test.invalid','password':password}).status_code==201
                        workspace.cookies.clear();workspace.cookies.update(dict(web_agent.cookies))
                        assert workspace.get('/cx/desk/tickets/'+str(ticket['id'])).json()['can_reply_web']
                        response=workspace.post(f"/cx/desk/tickets/{ticket['id']}/messages",headers=headers,json={'request_id':str(uuid4()),'mode':'web','body':'Agent public portal response — নমুনা','attachments':[attachment]})
                        assert response.status_code==200 and response.json()['delivery']=='recorded',f'Native agent web reply failed: {response.text}'
                    workspace.cookies.clear();workspace.cookies.update(dict(account.cookies))
                    refreshed=workspace.get('/cx/portal/tickets/'+str(ticket['id'])).json()['messages']
                    assert any(row['id']==response.json()['article_id'] and row['body']=='Agent public portal response — নমুনা' and row['sender']=='Agent' and row['type']=='web' for row in refreshed)
                    assert sum(row['id']==reply.json()['article_id'] for row in refreshed)==1
                    notif_feed=workspace.get('/cx/portal/notifications')
                    assert notif_feed.status_code==200,f'Native customer notifications failed: {notif_feed.status_code} {notif_feed.text}'
                    notif_item=next((row for row in notif_feed.json()['items'] if row['ticket_id']==ticket['id']),None)
                    assert notif_item and notif_item['kind']=='reply' and notif_item['unread'] is True,f'Expected unread reply notification: {notif_feed.json()}'
                    assert workspace.post('/cx/portal/notifications/read',headers=headers,json={'ticket_id':ticket['id']}).status_code==200
                    after_read=workspace.get('/cx/portal/notifications').json()
                    assert next(row for row in after_read['items'] if row['ticket_id']==ticket['id'])['unread'] is False
                    assert workspace.put('/cx/portal/notifications/preferences',headers=headers,json={'notify_on_reply':False,'notify_on_status':True,'digest_mode':'portal_only'}).status_code==200
                    assert all(row['ticket_id']!=ticket['id'] for row in workspace.get('/cx/portal/notifications').json()['items'])
                    assert workspace.put('/cx/portal/notifications/preferences',headers=headers,json={'notify_on_reply':True,'notify_on_status':True,'digest_mode':'immediate'}).status_code==200
                    # The ticket has been closed since the Phase 5 approval-gated close:
                    # neither the customer follow-up nor the agent public reply reopened it.
                    # Real Zammad 7.3.0 never reopens a closed ticket on a new article
                    # (Ticket::Article::ResetsTicketState only moves new -> open on an
                    # agent reply; customer articles never reset the state). CSAT is
                    # therefore already eligible here; the close below re-asserts it.
                    assert workspace.get('/cx/portal/tickets/'+str(ticket['id'])+'/csat').json()['eligible'] is True
                    native.request('PUT','/api/v1/tickets/'+str(ticket['id']),{'state':'closed'})
                    assert workspace.post('/cx/portal/tickets/'+str(ticket['id'])+'/csat',headers=headers,json={'rating':5,'comment':'Helpful native support — ধন্যবাদ'}).status_code==201
                    assert workspace.post('/cx/portal/tickets/'+str(ticket['id'])+'/csat',headers=headers,json={'rating':2,'comment':'Duplicate'}).status_code==409
                    native.request('PUT','/api/v1/tickets/'+str(ticket['id']),{'state':'open'})
                    # Now that the ticket is genuinely open again, CSAT is not eligible.
                    assert workspace.get('/cx/portal/tickets/'+str(ticket['id'])+'/csat').json()['eligible'] is False
                    print('PASS: native customer public web reply/file/duplicate/receipt, case notifications/read-state/preferences, CSAT and ordinary-agent public web response; recorded, not email delivery.',flush=True)
                    native.request('PUT','/api/v1/tickets/'+str(ticket['id']),{'customer_id':intake_customer['id']})
                    assert workspace.get('/cx/portal/tickets/'+str(ticket['id'])).status_code==404 and workspace.get(public_url).status_code==404,'Portal retained access after ownership change.'
                    assert workspace.get(reply_path+'/'+reply_data['request_id']).status_code==404,'Portal retained a reply receipt after ownership change.'
                    native.request('PUT','/api/v1/tickets/'+str(ticket['id']),{'customer_id':customer['id']})
                    print('PASS: native customer own history/search/public-file bytes, private exclusion, shared-organization boundary and ownership revocation; staff APIs remain denied.',flush=True)

                qualify_accounts(base, f'http://127.0.0.1:{mail_port}', run, workspace, password)

            if args.with_chat:
                from native_chat_probe import qualify_chat
                qualify_chat(base, c.cookies, run, me.json()['id'])
            engine.dispose()
            # Execute only the synthetic webhook jobs, never unrelated scheduled jobs/mail.
            run('exec','-T','rails','bundle','exec','rails','runner','Delayed::Job.where("handler LIKE ?", "%TriggerWebhookJob%").limit(20).each { |job| job.invoke_job; job.destroy! }')
            ops={'Authorization':'Bearer '+operator};events=httpx.get(f'http://127.0.0.1:{bridge_port}/ops/events',headers=ops,trust_env=False).json();assert any(row['ticket_id']==ticket['id'] for row in events), 'Native signed webhook was not accepted.'
            run('exec','-T','priyo-bridge','python','-c','from priyo_bridge.settings import settings; from priyo_bridge.db import connect; from priyo_bridge.worker import run_once; c=settings();e,s=connect(c.database_url.get_secret_value());assert run_once(s,c);e.dispose()')
            events=httpx.get(f'http://127.0.0.1:{bridge_port}/ops/events',headers=ops,trust_env=False).json();assert any(row['ticket_id']==ticket['id'] and row['status']=='processed' for row in events)
            print('PASS: real native setup/login, roles, supervisor lookup, repeated bootstrap, linked incident, ticket search/conversation/private note/idempotency/priority/ticket creation and deduplication/private attachment round trip with reported scanner mode/call record/reporting/send receipt/populated knowledge editor-reader-draft-revocation checks, anonymous/customer denial, signed ticket webhook and worker projection.',flush=True)
        except BaseException:
            # Preserve bounded diagnostics from this disposable bridge before
            # cleanup; never inspect unrelated containers or environment data.
            subprocess.run([*command, 'logs', '--no-color', '--tail', '25', 'priyo-bridge'], check=False)
            raise
        finally:
            run('down','--volumes','--remove-orphans')
            print('Removed only this test project and its disposable volumes.',flush=True)


if __name__=='__main__':
    try:main()
    except (AssertionError, RuntimeError, subprocess.CalledProcessError):
        import traceback
        traceback.print_exc()
        raise SystemExit(1)
