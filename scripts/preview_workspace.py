#!/usr/bin/env python3
"""Local-only sample workspace. The fake native service is never run as a production service."""
import argparse
import base64
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'services/bridge'))
from fastapi import FastAPI, HTTPException, Request, Depends, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
import uvicorn
from priyo_bridge.api import create_app
from priyo_bridge.db import WorkspaceRecord, WorkspaceAudit, connect, utcnow
from priyo_bridge.migrate import migrate
from priyo_bridge.settings import Settings
from priyo_bridge.native import mutation

PEOPLE={3:'Nadia Rahman',4:'Sadia Islam',7:'Rafi Ahmed',8:'Mehedi Hasan',12:'Tasnim Akter',16:'Imran Khan'}
GROUPS=[{'id':1,'name':'Customer support','active':True},{'id':2,'name':'Specialist operations','active':True}]
native=FastAPI(docs_url=None,redoc_url=None)


@native.get('/help')
def sample_help_center():
    # Real Zammad redirects /help to the primary locale's help root
    # (KnowledgeBase::Public::CategoriesController#forward_root); the
    # bridge reads the primary locale's code from this redirect.
    return RedirectResponse('/help/en-us', status_code=302)


@native.get('/help/en-us', response_class=HTMLResponse)
def sample_help_root():
    return """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Priyo CX Help Center</title>
<main><h1>Priyo CX Help Center</h1><p>Local preview · sample help articles</p>
<h2>Checking a delayed payment confirmation</h2>
<p>Check your payment history and keep the transaction reference for your support request.</p>
<h2>Troubleshooting a missing sign-in code</h2>
<p>Confirm your contact details and wait before requesting another code. Keep your sign-in code private.</p>
<a href="/priyo/workspace/#portal">Go to your support requests</a></main></html>"""

CUSTOMERS={30:('Amina Begum','amina@example.invalid'),31:('Nabil Hassan','nabil@example.invalid'),32:('Farhan Ahmed','farhan@example.invalid'),33:('Nusrat Jahan','nusrat@example.invalid'),34:('Arif Rahman','arif@example.invalid'),35:('Jannat Islam','jannat@example.invalid')}
PREVIEW_CUSTOMER_DETAILS={}
PREVIEW_REPLY_READ_DELAY=0
PREVIEW_SAVED_REPLIES=[
 {'id':1,'name':'Payment investigation acknowledgement','keywords':'payment follow-up','active':True,'group_ids':[], 'content':'<p>Hello #{ticket.customer.firstname},</p><p>Thank you for contacting us about case ##{ticket.number}. We are checking the details and will update you in this conversation.</p>'},
 {'id':2,'name':'ব্যক্তিগত তদন্ত নোট','keywords':'internal Bengali','active':True,'group_ids':[1], 'content':'<p>অভ্যন্তরীণ নোট: প্রাসঙ্গিক তথ্য যাচাই করে পরবর্তী পদক্ষেপ ঠিক করুন।</p>'},
 {'id':3,'name':'Native-only dynamic reply','keywords':'unsupported','active':True,'group_ids':[], 'content':'<p>Review #{config.product_name} before sending.</p>'},
 {'id':4,'name':'Specialist handover','keywords':'specialist','active':True,'group_ids':[2], 'content':'<p>Internal specialist investigation summary.</p>'},
]

PREVIEW_TICKETS=[]
PREVIEW_MESSAGES={}
for i,(title,channel,state,owner,priority) in enumerate([
 ('Payment confirmation taking longer than expected','email','open',7,'3 high'),
 ('Help updating verification details','whatsapp message','open',3,'2 normal'),
 ('Cannot receive the sign-in code','chat','new',1,'3 high'),
 ('Question about my account settings','email','open',3,'2 normal'),
 ('A refund is still showing as pending','telegram personal-message','pending reminder',4,'2 normal'),
 ('Thank you for helping with my account','facebook feed comment','closed',7,'1 low')]):
 id=101+i;customer=30+i;created=(utcnow()-timedelta(minutes=48-i*5)).isoformat()
 PREVIEW_TICKETS.append({'id':id,'number':str(10430+i),'title':title,'group_id':1,'group':'Customer support','owner_id':owner,'owner':PEOPLE.get(owner,'Unassigned'),'customer_id':customer,'customer':CUSTOMERS[customer][0],'state':state,'state_type':state,'state_id':{'new':1,'open':2,'pending reminder':3,'closed':4}[state],'priority':priority,'priority_id':int(priority[0]),'created_at':created,'updated_at':created,'escalation_at':None,'create_article_type':channel})
 customer_body=['Hi, I completed a payment about an hour ago, but the confirmation has not appeared in my account. Could you help me check it?','I need to update my verification details. Which documents should I provide?','I have tried requesting a sign-in code twice, but nothing has arrived yet.','Where can I update the notification preferences for my account?','My refund was confirmed yesterday. Can you check when it will appear?','Everything is working now. Thank you for your help!'][i]
 PREVIEW_MESSAGES[id]=[{'id':id*10,'ticket_id':id,'created_at':created,'created_by_id':customer,'from':CUSTOMERS[customer][0],'to':'Priyo Support','subject':title,'type':channel,'sender':'Customer','internal':False,'body':customer_body,'content_type':'text/plain','attachments':[]}]
 if i==0:
  for j,(body,sender,internal) in enumerate([('Hi Amina, thanks for letting us know. I’m checking the payment status with our team. Please avoid making another payment while we investigate.','Agent',False),('Thank you. The payment reference is SAMPLE-TX-0142. Please let me know if you need anything else.','Customer',False),('Matched to the payment processing incident. Follow up once the pending queue has cleared.','Agent',True)],1):
   PREVIEW_MESSAGES[id].append({'id':id*10+j,'ticket_id':id,'created_at':(utcnow()-timedelta(minutes=35-j*8)).isoformat(),'created_by_id':customer if sender=='Customer' else 7,'from':CUSTOMERS[customer][0] if sender=='Customer' else 'Rafi Ahmed','to':'Priyo Support' if sender=='Customer' else CUSTOMERS[customer][1],'subject':title,'type':channel if not internal else 'note','sender':sender,'internal':internal,'body':body,'content_type':'text/plain','attachments':[]})


SAMPLE_FILE = b'Priyo CX synthetic attachment for local preview.\n'
PREVIEW_FILES = {}
PREVIEW_MESSAGES[101][0]['attachments'] = [{'id':1,'filename':'sample-attachment.txt','size':len(SAMPLE_FILE)}]
PREVIEW_FILES[101, PREVIEW_MESSAGES[101][0]['id'], 1] = SAMPLE_FILE


def scan_sample(content):
    # Only the known synthetic fixture is allowed through this preview-only stub.
    if content != SAMPLE_FILE:
        raise HTTPException(422, 'Use the sample-attachment.txt file from ticket #10430 in this preview.')


@native.get('/api/v1/{path:path}')
def native_api(path:str, request:Request):
    customer_session=request.cookies.get('priyo_preview')=='sample-customer'
    if request.cookies.get('priyo_preview') not in ('sample-supervisor','sample-customer'):return JSONResponse({'error':'No sample session'},status_code=401)
    if customer_session:
        if path=='users/me':return {'id':33,'active':True,'firstname':'Nusrat','lastname':'Jahan','role_ids':[2],'group_ids':{}}
        if path=='roles/2':return {'id':2,'active':True,'permissions':['ticket.customer']}
        if path=='signshow':return {'session':{'id':33},'config':{'customer_ticket_create':True,'customer_ticket_create_group_ids':[1]}}
        if path=='groups':return [{**group,'active':True} for group in GROUPS]
        allowed=path=='tickets/search' or path.startswith(('tickets/','ticket_articles/by_ticket/','ticket_attachment/'))
        if not allowed:return JSONResponse({},status_code=403)
    if path in ('text_modules','text_modules/search'):
        rows=[r for r in PREVIEW_SAVED_REPLIES if request.query_params.get('query','').lower() in (r['name']+' '+r['keywords']).lower()]
        page=int(request.query_params.get('page','1'));size=int(request.query_params.get('per_page','20'))
        return rows[(page-1)*size:page*size]
    if path.startswith('text_modules/'):
        if PREVIEW_REPLY_READ_DELAY:time.sleep(PREVIEW_REPLY_READ_DELAY)
        return next((r for r in PREVIEW_SAVED_REPLIES if str(r['id'])==path.rsplit('/',1)[1]),JSONResponse({},status_code=404))
    if path=='roles':return [{'id':2,'active':True,'default_at_signup':True,'permissions':['ticket.customer','user_preferences']}]
    if path=='signshow':return {'config':{'chat':True},'assets':{'TicketArticleType':{str(i):{'id':i,'name':name} for i,name in enumerate(['email','whatsapp message','facebook feed post','facebook feed comment','facebook direct-message','telegram personal-message','sms','phone','web','twitter status','twitter direct-message','chat'],1)},'TicketStateType':{str(i):{'id':i,'name':name} for i,name in [(1,'new'),(2,'open'),(3,'pending reminder'),(4,'closed')]},'TicketState':{str(i):{'id':i,'state_type_id':i} for i in range(1,5)}}}
    if path=='ticket_overview':return {'form_meta':{'dependencies':{'group_id':{str(id):{'owner_id':list(PEOPLE)} for id in (1,2)}}}}
    if path=='users/me':return {'id':3,'active':True,'firstname':'Nadia','lastname':'Rahman','role_ids':[1], 'group_ids':{'1':['full'],'2':['full']}}
    if path.startswith('roles/'):return {'id':1,'active':True,'permissions':['ticket.agent','admin.role','chat.agent']}
    if path=='users/search' and request.query_params.get('permissions[]')=='ticket.customer':return [{**{'id':id,'active':True,'firstname':name.split()[0],'lastname':' '.join(name.split()[1:]),'email':email},**PREVIEW_CUSTOMER_DETAILS.get(id,{})} for id,(name,email) in CUSTOMERS.items() if request.query_params.get('query','').lower() in (name+' '+email).lower() and (not request.query_params.get('ids[]') or str(id)==request.query_params['ids[]'])]
    if path=='users/search':return [{'id':id,'active':True,'role_ids':[1] if id in (3,4) else [2],'firstname':name.split()[0],'lastname':' '.join(name.split()[1:])} for id,name in PEOPLE.items() if request.query_params.get('query','').lower() in name.lower() and (not request.query_params.get('ids[]') or str(id)==request.query_params['ids[]']) and (request.query_params.get('permissions[]')!='admin.role' or id in (3,4))]
    if path=='users':return [{**{'id':id,'active':True,'role_ids':[2],'firstname':name.split()[0],'lastname':' '.join(name.split()[1:]),'email':email},**PREVIEW_CUSTOMER_DETAILS.get(id,{})} for id,(name,email) in CUSTOMERS.items()] + [{'id':id,'active':True,'role_ids':[1],'firstname':name.split()[0],'lastname':' '.join(name.split()[1:])} for id,name in PEOPLE.items()]
    if path.startswith('users/') and path.rsplit('/',1)[1].isdigit() and int(path.rsplit('/',1)[1]) in CUSTOMERS:
        id=int(path.rsplit('/',1)[1]);name,email=CUSTOMERS[id]
        if id in PREVIEW_CUSTOMER_DETAILS:return PREVIEW_CUSTOMER_DETAILS[id]
        return {'id':id,'active':True,'firstname':name.split()[0],'lastname':' '.join(name.split()[1:]),'email':email,'phone':'+880 1XXX XXX XXX','created_at':'2026-05-14T08:00:00Z','organization_id':None}
    if path.startswith('users/'):
        try:id=int(path.rsplit('/',1)[1])
        except ValueError:return JSONResponse({},status_code=404)
        return {'id':id,'active':id in PEOPLE,'firstname':PEOPLE.get(id,'Unknown').split()[0],'lastname':' '.join(PEOPLE.get(id,'Unknown').split()[1:])}
    if path=='groups':return GROUPS
    if path.startswith('groups/'):return {**GROUPS[int(path.rsplit('/',1)[1])-1],'email_address_id':1}
    if path.startswith('email_addresses/'):return {'id':1,'email':'support@priyo.example.invalid','active':True}
    if path=='ticket_states':return [{'id':i,'name':name,'active':True,'state_type':name} for i,name in [(1,'new'),(2,'open'),(3,'pending reminder'),(4,'closed')]]
    if path=='ticket_priorities':return [{'id':i,'name':name,'active':True} for i,name in [(1,'1 low'),(2,'2 normal'),(3,'3 high')]]
    if path.startswith('ticket_attachment/'):
        if customer_session:
            keys=path.split('/')[1:]
            if not all(value.isdigit() for value in keys) or len(keys)!=3:return Response(status_code=404)
            case,article,file=map(int,keys)
            own=next((row for row in PREVIEW_TICKETS if row['id']==case and row['customer_id']==33),None)
            public=next((row for row in PREVIEW_MESSAGES.get(case,[]) if row['id']==article and row['internal'] is False and any(a['id']==file for a in row['attachments'])),None)
            if not own or not public:return Response(status_code=403)
        keys = path.split('/')[1:]
        content = PREVIEW_FILES.get(tuple(map(int, keys))) if all(key.isdigit() for key in keys) else None
        return Response(content, media_type='application/octet-stream') if content is not None else Response(status_code=404)
    if path.startswith('ticket_articles/by_ticket/'):
        case=int(path.rsplit('/',1)[1])
        if customer_session and not any(row['id']==case and row['customer_id']==33 for row in PREVIEW_TICKETS):return JSONResponse({},status_code=403)
        return [row for row in PREVIEW_MESSAGES.get(case,[]) if not customer_session or row['internal'] is False]
    if path.startswith('tickets/') and path!='tickets/search':
        try:id=int(path.rsplit('/',1)[1])
        except ValueError:return JSONResponse({},status_code=404)
        if customer_session and not any(row['id']==id and row['customer_id']==33 for row in PREVIEW_TICKETS):return JSONResponse({},status_code=403)
        found=next((row for row in PREVIEW_TICKETS if row['id']==id),None)
        if found:return found
        return {'id':id,'group_id':1 if id<200 else 2,'title':'Sample support case','customer_id':30,'updated_at':utcnow().isoformat()} if 100<=id<=299 else JSONResponse({},status_code=404)
    if path in ('tickets','tickets/search'):
        query=request.query_params.get('query','');rows=[row for row in PREVIEW_TICKETS if not customer_session or row['customer_id']==33]
        # Keep in sync with the TicketArticleType fixture in signshow above;
        # 'chat' is id 12 in both, so ?source=chat filters to chat-created tickets.
        type_names=['email','whatsapp message','facebook feed post','facebook feed comment','facebook direct-message','telegram personal-message','sms','phone','web','twitter status','twitter direct-message','chat']
        ids=request.query_params.getlist('condition[ticket.create_article_type_id][value][]')
        if ids:
            allowed={name for i,name in enumerate(type_names,1) if str(i) in ids}
            rows=[r for r in rows if r.get('create_article_type') in allowed]
        for field in ('state_id','group_id','customer_id','owner_id','priority_id','id'):
            values=request.query_params.getlist('condition[ticket.'+field+'][value][]')
            if values:rows=[r for r in rows if str(r.get(field)) in values]
        if 'state_type:closed' in query:rows=[r for r in rows if r['state']=='closed']
        elif 'state_type:' in query and 'state_type:open' not in query:rows=[r for r in rows if r['state'] in ('pending reminder','pending action')]
        elif 'state_type:' in query:rows=[r for r in rows if r['state']!='closed' and ('pending reminder' in query or r['state']!='pending reminder')]
        match=re.search(r'owner_id:(\d+)',query)
        if match:rows=[r for r in rows if r['owner_id']==int(match[1])]
        if 'priority_id:3' in query:rows=[r for r in rows if r['priority_id']==3]
        customer_match=re.search(r'customer_id:(\d+)',query)
        if customer_match:rows=[r for r in rows if r['customer_id']==int(customer_match[1])]
        group_match=re.search(r'group_id:(\d+)',query)
        if group_match:rows=[r for r in rows if r['group_id']==int(group_match[1])]
        ticket_match=re.search(r'(?<![\w_])id:(\d+)',query)
        if ticket_match:rows=[r for r in rows if r['id']==int(ticket_match[1])]
        for expression in re.findall(r'\(([^()]*)\)',query):
            if not re.search(r'\w+:',expression):
                needle=expression.strip(' \"').casefold();rows=[r for r in rows if needle in (r['title']+' '+r['customer']+' '+r['number']).casefold()]
        if query!='*' and not re.search(r'[():]',query):
            needle=query.strip(' \"*').casefold();rows=[r for r in rows if needle in (r['title']+' '+r['customer']+' '+r['number']).casefold()]
        if request.query_params.get('only_total_count')=='true':return {'total_count':len(rows)}
        rows.sort(key=lambda r:r['updated_at'],reverse=True)
        page=int(request.query_params.get('page',1));size=int(request.query_params.get('per_page',30))
        return rows[(page-1)*size:page*size]

    return JSONResponse({},status_code=404)


@native.post('/api/v1/knowledge_bases/search')
async def sample_public_knowledge(request: Request):
    query = (await request.json()).get('query', '').casefold()
    items = [
        {'title': 'Checking a delayed payment confirmation', 'body': 'Check your payment history and keep the transaction reference.'},
        {'title': 'Troubleshooting a missing sign-in code', 'body': 'Confirm your contact details and keep your sign-in code private.'},
    ]
    return {'details': [
        {**row, 'type': 'KnowledgeBase::Answer::Translation', 'url': f'/help/en-us/1/{i}'}
        for i, row in enumerate(items, 1)
        if query in (row['title'] + ' ' + row['body']).casefold()
    ]}


@native.get('/help/en-us/1/{id}', response_class=HTMLResponse)
def sample_help_article(id: int):
    articles = {1: 'Check your payment history and keep the transaction reference.', 2: 'Confirm your contact details and keep your sign-in code private.'}
    if id not in articles:
        raise HTTPException(404)
    return f'<article><div class="article-content"><p>{articles[id]}</p></div></article>'


@native.post('/api/v1/knowledge_bases/init')
async def sample_knowledge(request:Request):
    if request.cookies.get('priyo_preview')!='sample-supervisor':return JSONResponse({},status_code=401)
    data=await request.json();titles=['Checking a delayed payment confirmation','Helping a customer update verification details','Troubleshooting a missing sign-in code']
    bodies=['Sample procedure for interface review.\n\n1. Confirm the customer’s payment reference.\n2. Check the current processing status.\n3. Review any active incident before giving a timeline.\n4. Record the findings and agree on the next update.','Sample procedure for interface review.\n\nExplain which approved verification route to use. Never request a password or sign-in code. Record the customer’s question without copying identity documents into a public reply.','Sample procedure for interface review.\n\nConfirm the delivery channel and whether the customer requested the code recently. Avoid requesting repeated codes too quickly. Escalate persistent delivery failures with the time and channel.']
    assets={'KnowledgeBase':{'1':{'id':1,'active':True}},'KnowledgeBaseCategory':{'1':{'id':1,'knowledge_base_id':1}},'KnowledgeBaseCategoryTranslation':{'1':{'id':1,'category_id':1,'kb_locale_id':1,'title':'Customer support'}}}
    # Real Zammad init-bundle shape: locale rows carry ids and the
    # primary flag, no codes; the KB-name translation exists per locale.
    assets['KnowledgeBase::Locale']={'1':{'id':1,'knowledge_base_id':1,'system_locale_id':1,'primary':True,'active':True}}
    assets['KnowledgeBase::Translation']={'1':{'id':1,'kb_locale_id':1,'title':'Priyo Knowledge Base','footer_note':'© Priyo'}}
    assets['KnowledgeBaseAnswer']={str(i):{'id':i,'category_id':1,'published_at':'2026-11-20T08:00:00Z'} for i in range(1,4)}
    assets['KnowledgeBaseAnswer']['2'].update(published_at=None,internal_at='2026-11-20T08:00:00Z')
    assets['KnowledgeBaseAnswerTranslation']={str(i):{'id':i,'answer_id':i,'content_id':i,'title':titles[i-1],'kb_locale_id':1,'updated_at':'2026-11-25T08:00:00Z'} for i in range(1,4)}
    assets['KnowledgeBaseAnswerTranslationContent']={str(i):{'id':i,'body':bodies[i-1]} for i in data.get('answer_translation_content_ids',[]) if i in range(1,4)}
    return assets


@native.post('/api/v1/users',status_code=201)
async def sample_customer(request:Request):
    if request.cookies.get('priyo_preview')!='sample-supervisor':return JSONResponse({},status_code=401)
    data=await request.json()
    if any(email.lower()==data['email'].lower() for _,email in CUSTOMERS.values()):return JSONResponse({'error':'Email already exists'},status_code=422)
    id=max(CUSTOMERS)+1
    CUSTOMERS[id]=(' '.join(filter(None,[data['firstname'],data['lastname']])),data['email'])
    PREVIEW_CUSTOMER_DETAILS[id]={**data,'id':id,'created_at':utcnow().isoformat()}
    return PREVIEW_CUSTOMER_DETAILS[id]


@native.post('/api/v1/tickets',status_code=201)
async def sample_ticket(request:Request):
    mode=request.cookies.get('priyo_preview')
    if mode not in ('sample-supervisor','sample-customer'):return JSONResponse({},status_code=401)
    data=await request.json()
    customer_id=33 if mode=='sample-customer' else data['customer_id']
    if mode=='sample-customer' and (data['group_id']!=1 or data['article']['type']!='web' or data['article']['internal'] is not False):
        return JSONResponse({},status_code=422)
    data.setdefault('priority_id',2)
    id=max(r['id'] for r in PREVIEW_TICKETS)+1;created=utcnow().isoformat()
    ticket={'id':id,'number':str(10430+id-101),'title':data['title'],'group_id':data['group_id'],'group':next(g['name'] for g in GROUPS if g['id']==data['group_id']),'owner_id':1,'owner':'Unassigned','customer_id':customer_id,'customer':CUSTOMERS[customer_id][0],'state':data.get('state','new'),'state_type':data.get('state','new'),'state_id':2 if data.get('state')=='open' else 1,'priority_id':data['priority_id'],'priority':{1:'1 low',2:'2 normal',3:'3 high'}[data['priority_id']],'created_at':created,'updated_at':created,'escalation_at':None,'create_article_type':data['article']['type']}
    PREVIEW_TICKETS.append(ticket)
    row={**data['article'],'id':id*10,'ticket_id':id,'created_at':created,'created_by_id':33 if mode=='sample-customer' else 3,'from':CUSTOMERS[customer_id][0] if data['article']['sender']=='Customer' else data['article'].get('from',PEOPLE[3]),'to':data['article'].get('to','Priyo Support'),'attachments':[]}
    save_sample_attachments(data['article'],row)
    PREVIEW_MESSAGES[id]=[row]
    return ticket


def save_sample_attachments(data, row):
    for index, attachment in enumerate(data.get('attachments', []), 1):
        content = base64.b64decode(attachment['data'])
        PREVIEW_FILES[row['ticket_id'],row['id'],index] = content
        row['attachments'].append({'id':index,'filename':attachment['filename'],'size':len(content)})


@native.post('/api/v1/ticket_articles',status_code=201)
async def sample_article(request:Request):
    customer_session=request.cookies.get('priyo_preview')=='sample-customer'
    if request.cookies.get('priyo_preview') not in ('sample-supervisor','sample-customer'):return JSONResponse({},status_code=401)
    data=await request.json();id=data['ticket_id']
    if customer_session:
        if not any(row['id']==id and row['customer_id']==33 for row in PREVIEW_TICKETS):return JSONResponse({},status_code=403)
        data.update(sender='Customer',type='web',internal=False)
    row={**data,'id':int(time.time()*1000000),'created_at':utcnow().isoformat(),'created_by_id':33 if customer_session else 3,'from':CUSTOMERS[33][0] if customer_session else 'Nadia Rahman','attachments':[]}
    save_sample_attachments(data,row)
    PREVIEW_MESSAGES.setdefault(id,[]).append(row)
    for ticket in PREVIEW_TICKETS:
        if ticket['id']==id:
            ticket['updated_at']=row['created_at']
            if row.get('internal') is False:
                if row.get('sender')=='Customer':ticket['last_contact_customer_at']=row['created_at']
                else:ticket['last_contact_agent_at']=row['created_at']
    return row


@native.put('/api/v1/tickets/{id}')
async def sample_update(id:int,request:Request):
    if request.cookies.get('priyo_preview')!='sample-supervisor':return JSONResponse({},status_code=401)
    data=await request.json();ticket=next((t for t in PREVIEW_TICKETS if t['id']==id),None)
    if not ticket:return JSONResponse({},status_code=404)
    prev_state_id=ticket.get('state_id')
    ticket.update(data);ticket['updated_at']=utcnow().isoformat()
    ticket['state']={1:'new',2:'open',3:'pending reminder',4:'closed'}[ticket['state_id']];ticket['state_type']=ticket['state'];ticket['owner']=PEOPLE.get(ticket['owner_id'],'Unassigned');ticket['priority']={1:'1 low',2:'2 normal',3:'3 high'}[ticket['priority_id']]
    # Mirror real Zammad 7.3.0 Ticket::SetsCloseTime: last_close_at moves on
    # every close, close_at is stamped once on the first close, and neither
    # moves when an article is added — the portal feed tells a reply after
    # the close apart from the resolution with these two stamps.
    if ticket['state']=='closed':
        if ticket.get('state_id')!=prev_state_id or not ticket.get('last_close_at'):ticket['last_close_at']=ticket['updated_at']
        if not ticket.get('close_at'):ticket['close_at']=ticket['updated_at']
    return ticket


def seed(sessions):
    stamp=utcnow()
    with sessions.begin() as db:
        def add(kind,data,group=1,ticket=None,author=3,minutes=0):
            id=secrets.token_hex(16);created=stamp-timedelta(minutes=minutes)
            db.add(WorkspaceRecord(id=id,kind=kind,group_id=group,ticket_id=ticket,author_id=author,data=data,created_at=created,updated_at=created))
            db.flush();db.add(WorkspaceAudit(id=secrets.token_hex(16),record_id=id,actor_id=author,action='created',detail={'sample':True},created_at=created))
            return id
        incidents=[('Delayed payment confirmations','major','identified',3,'Some customers are waiting longer for a payment confirmation. The team has isolated a delayed processing queue and is checking the affected cases.'),('Intermittent sign-in errors','critical','investigating',12,'Collecting affected sessions and confirming whether retries succeed. Support agents should preserve the error details on each linked case.'),('Document uploads timing out','major','monitoring',8,'The upload service has recovered. Continue monitoring new submissions and follow up on cases that still need documents.'),('Verification email delays','minor','investigating',16,'Reviewing delivery queues and bounced addresses before recommending another attempt.'),('Help center search unavailable','minor','resolved',3,'Search indexing has recovered and article access is working normally.')]
        for i,(title,severity,status,coordinator,summary) in enumerate(incidents):
            add('incidents',{'title':title,'severity':severity,'status':status,'coordinator_id':coordinator,'summary':summary,'resolution':'Index rebuild completed and sample searches verified.' if status=='resolved' else ''},minutes=i*37+8)
        add('approvals',{'title':'Approve a case correction','reason':'The supporting evidence has been collected. Please review the proposed correction before the specialist team proceeds.','approver_ids':[3,4],'status':'pending','decisions':[]},ticket=101,author=7,minutes=30)
        add('approvals',{'title':'Release a customer update','reason':'The incident update is ready for a supervisor review.','approver_ids':[3],'status':'pending','decisions':[]},ticket=102,author=12,minutes=50)
        add('approvals',{'title':'Confirm a document exception','reason':'The submitted document has been reviewed by the specialist team.','approver_ids':[3],'status':'approved','decisions':[{'actor_id':3,'decision':'approved','comment':'The evidence is sufficient for the documented exception.','created_at':(stamp-timedelta(hours=2)).isoformat()}]},ticket=103,author=8,minutes=140)
        fields=[{'key':'issue_type','label':'What does the customer need help with?','type':'select','required':True,'options':['Payment confirmation','Account access','Document review'],'visible_if':None},{'key':'reference','label':'Payment reference','type':'text','required':True,'options':[],'visible_if':{'field':'issue_type','equals':'Payment confirmation'}},{'key':'details','label':'What has already been checked?','type':'textarea','required':True,'options':[],'visible_if':None}]
        add('forms', {'title': 'Payment confirmation', 'description': 'Share the details of your sample payment.', 'status': 'published', 'audience': 'customer', 'fields': [
            {'key': 'method', 'label': 'Payment method', 'type': 'select', 'required': True, 'options': ['Bank transfer', 'Card'], 'visible_if': None},
            {'key': 'reference', 'label': 'Transfer reference', 'type': 'text', 'required': True, 'options': [], 'visible_if': {'field': 'method', 'equals': 'Bank transfer'}},
        ]})
        form_id=add('forms',{'title':'Specialist investigation intake','description':'Gather the essentials before a case moves to specialist operations.','status':'published','fields':fields},minutes=240)
        add('forms',{'title':'Document review checklist','description':'Collect the document context without duplicating sensitive files.','status':'draft','fields':[{'key':'document_type','label':'Document type','type':'text','required':True,'options':[],'visible_if':None}]},minutes=360)
        add('submissions',{'title':'Specialist investigation intake','form_id':form_id,'form_version':1,'fields':fields,'values':{'issue_type':'Payment confirmation','reference':'SAMPLE-TX-0142','details':'The customer has confirmed the payment time. No duplicate transaction was found.'}},ticket=101,author=7,minutes=55)
        steps=[{'id':'check','title':'Confirm the customer’s connection','instruction':'Ask the customer to check their internet connection and try the action once more. Did the action succeed?','outcome':'continue','options':[{'label':'Yes, it works now','next':'done'},{'label':'The issue continues','next':'details'}]},{'id':'details','title':'Collect the error details','instruction':'Record the visible error message, the time of the attempt, and the affected screen. Check the known incidents before escalating.','outcome':'continue','options':[{'label':'Matches a known incident','next':'handoff'},{'label':'Needs specialist investigation','next':'handoff'}]},{'id':'done','title':'Confirm the resolution','instruction':'Confirm the customer can continue and record the successful outcome on the linked case.','outcome':'resolved','options':[]},{'id':'handoff','title':'Hand over to a specialist','instruction':'Assign the ticket to the responsible specialist team. Include the attempted steps and the error details.','outcome':'escalate','options':[]}]
        guide=add('guides',{'title':'Troubleshoot a failed customer action','status':'published','steps':steps},minutes=180)
        add('guide_sessions',{'title':'Troubleshoot a failed customer action','guide_id':guide,'guide_version':1,'steps':steps,'current_step':'details','status':'continue','history':[{'step_id':'check','choice':'The issue continues','actor_id':7,'created_at':(stamp-timedelta(minutes=15)).isoformat()}]},ticket=103,author=7,minutes=15)
        add('reviews',{'title':'Clear explanation and next steps','agent_id':7,'status':'published','criteria':[{'name':'Accuracy','score':5,'weight':2,'comment':'Used the approved investigation steps.'},{'name':'Empathy','score':4,'weight':1,'comment':'Acknowledged the customer’s concern.'},{'name':'Resolution','score':4,'weight':2,'comment':'Add the expected follow-up time.'}],'score':88.0,'feedback':'The explanation was clear and well grounded. In the next conversation, confirm when the customer should expect an update.'},ticket=101,minutes=70)
        add('reviews',{'title':'Verification case review','agent_id':12,'status':'draft','criteria':[{'name':'Accuracy','score':5,'weight':2,'comment':''},{'name':'Communication','score':4,'weight':1,'comment':''}],'score':93.3,'feedback':'Review the final customer acknowledgement before publishing this evaluation.'},ticket=102,minutes=100)
        tomorrow=(stamp+timedelta(days=1)).date()
        start=datetime.fromisoformat(str(tomorrow)+'T09:00:00+06:00')
        for i,(agent,title) in enumerate([(7,'Morning support'),(12,'Specialist coverage'),(8,'Evening support'),(16,'Late support')]):
            begins=start+timedelta(hours=i*3)
            add('shifts',{'title':title,'agent_id':agent,'starts_at':begins.astimezone(timezone.utc).isoformat(),'ends_at':(begins+timedelta(hours=8)).astimezone(timezone.utc).isoformat(),'timezone':'Asia/Dhaka','note':'Review pending handovers and near-due cases at the start of the shift.'},minutes=i*20+20)
        add('sla_policies',{'name':'Standard Support SLA','priority_id':None,'first_response_minutes':30,'resolution_minutes':240,'warn_percent':80},group=1,minutes=300)
        add('sla_policies',{'name':'High-Priority SLA','priority_id':3,'first_response_minutes':15,'resolution_minutes':90,'warn_percent':80},group=1,minutes=290)
        add('routing_rules',{'name':'Payment priority escalation','keyword':'Payment','priority_id':None,'target_owner_id':7,'set_priority_id':3,'active':True},group=1,minutes=280)
        add('routing_rules',{'name':'Sign-in triage','keyword':'sign-in','priority_id':None,'target_owner_id':4,'set_priority_id':None,'active':True},group=1,minutes=270)
        add('macros',{'title':'Pending verification follow-up','state_id':3,'priority_id':None,'note_body':'Waiting for customer verification details.'},group=1,minutes=260)
        add('macros',{'title':'Escalate to high priority','state_id':2,'priority_id':3,'note_body':'Escalated via quick macro.'},group=1,minutes=250)
        topic1=add('community_topics',{'title':'How do I download my payment receipt?','body':'Where can I find the PDF receipt for a completed payment?','category':'Billing','author_name':CUSTOMERS[30][0],'voter_ids':[30,31],'accepted_reply_id':None},group=1,author=30,minutes=120)
        reply1=add('community_replies',{'topic_id':topic1,'body':'Open your closed support request in the portal and click the PDF attachment.','author_name':PEOPLE[3],'staff':True},group=1,author=3,minutes=110)
        db.get(WorkspaceRecord,topic1).data={**db.get(WorkspaceRecord,topic1).data,'accepted_reply_id':reply1}
        topic2=add('community_topics',{'title':'Verification code delayed on mobile sign-in','body':'My SMS code arrived 10 minutes late. Should I open a ticket or wait?','category':'Account','author_name':CUSTOMERS[33][0],'voter_ids':[33],'accepted_reply_id':None},group=1,author=33,minutes=40)
        add('community_replies',{'topic_id':topic2,'body':'Same issue happened to me earlier today.','author_name':CUSTOMERS[31][0],'staff':False},group=1,author=31,minutes=25)
        for cid,consent_data,mins in [
            (30,{'email_updates':True,'whatsapp_updates':True,'sms_updates':False,'proactive_campaigns':True,'suppression_reason':''},90),
            (31,{'email_updates':True,'whatsapp_updates':False,'sms_updates':False,'proactive_campaigns':False,'suppression_reason':'Customer requested opt-out'},75),
        ]:
            rec_id=hashlib.sha256(f'consent:{cid}'.encode()).hexdigest()[:32]
            created=stamp-timedelta(minutes=mins)
            db.add(WorkspaceRecord(id=rec_id,kind='customer_consent',group_id=1,ticket_id=cid,author_id=3,data=consent_data,created_at=created,updated_at=created))
            db.flush();db.add(WorkspaceAudit(id=secrets.token_hex(16),record_id=rec_id,actor_id=3,action='consent.updated',detail={'customer_id':cid,'sample':True},created_at=created))
        for ticket_id,mins,cat,billable,note,age in [
            (101,25,'investigation',True,'Checked payment settlement queue.',40),
            (102,15,'customer_call',False,'Confirmed verification requirements with customer.',30),
            (106,20,'resolution',True,'Finalized account update and closed ticket.',20),
        ]:
            add('time_entries',{'minutes':mins,'category':cat,'billable':billable,'note':note},group=1,ticket=ticket_id,author=7,minutes=age)


@native.websocket('/ws')
async def sample_chat(socket: WebSocket):
    if socket.headers.get('origin') not in ('http://127.0.0.1:5173', 'http://localhost:5173'):
        await socket.close(code=1008)
        return
    await socket.accept()
    if socket.cookies.get('priyo_preview') != 'sample-supervisor':
        await sample_visitor(socket)
        return
    active = False
    session = None
    async def emit(event, data):
        await socket.send_json([{'event': event, 'data': data}])
    async def status():
        await emit('chat_status_agent', {'active':active, 'waiting_chat_count':0 if session else 1, 'active_sessions':[session] if session else []})
    try:
        while True:
            row = await socket.receive_json()
            event, data = row.get('event'), row.get('data', {})
            if event == 'login':await emit('app_version', {})
            elif event == 'ping':await emit('pong', {})
            elif event == 'chat_status_agent':await status()
            elif event == 'chat_agent_state':
                active = data.get('active') is True
                await emit('chat_agent_state', {'active':active, 'state':'ok'})
            elif event == 'chat_session_start' and active and not session:
                session = {'id':1, 'session_id':'synthetic-preview-chat', 'chat_id':1, 'user_id':3, 'name':'Sample website visitor', 'state':'running', 'messages':[{'id':1, 'content':'Hello, I need help checking my account. This is a synthetic visitor.', 'created_by_id':None, 'created_at':utcnow().isoformat()}]}
                await emit('chat_session_start', {'session':session})
            elif event == 'chat_session_message' and session and session['state']=='running' and data.get('session_id') == session['session_id']:
                message = {'id':len(session['messages'])+1, 'content':str(data.get('content',''))[:4000], 'created_by_id':3, 'created_at':utcnow().isoformat()}
                session['messages'].append(message)
                await emit('chat_session_message', {'session_id':session['session_id'], 'message':message, 'self_written':True})
            elif event == 'chat_session_close' and session:
                session['state']='closed'
                await emit('chat_session_closed', {'session_id':session['session_id']})
    except WebSocketDisconnect:
        pass


async def sample_visitor(socket: WebSocket):
    session_id = secrets.token_hex(16)
    messages = []

    async def emit(event, data):
        await socket.send_json([{'event': event, 'data': data}])

    try:
        while True:
            row = await socket.receive_json()
            event, data = row.get('event'), row.get('data', {})
            if event == 'ping':
                await emit('pong', {})
            elif event == 'chat_status_customer':
                await emit(event, {'state': 'online'})
            elif event == 'chat_session_init':
                await emit('chat_session_queue', {'session_id': session_id, 'position': 1})
                await emit('chat_session_start', {'session_id': session_id})
            elif event == 'chat_session_message' and data.get('session_id') == session_id:
                for author, content in [(None, str(data.get('content', ''))[:4000]), (3, 'This is a sample reply from Priyo Support.')]:
                    message = {'id': len(messages)+1, 'created_by_id': author, 'content': content}
                    messages.append(message)
                    await emit(event, {'session_id': session_id, 'message': message, 'self_written': author is None})
    except WebSocketDisconnect:
        pass


class InterruptFirstTicketResponse:
    """Opt-in preview fault: commit one creation, then truncate its HTTP response."""
    def __init__(self, app, path='/cx/desk/tickets'):
        self.app = app
        self.path = path
        self.armed = True

    async def __call__(self, scope, receive, send):
        pattern = re.escape(self.path).replace(r'\{id\}', r'[1-9][0-9]*')
        candidate = scope['type'] == 'http' and scope.get('method') == 'POST' and re.fullmatch(pattern, scope.get('path', '')) is not None
        interrupt = False

        async def intercepted(message):
            nonlocal interrupt
            if candidate and self.armed and message['type'] == 'http.response.start' and message['status'] in (200, 201):
                self.armed = False
                interrupt = True
            if interrupt and message['type'] == 'http.response.body':
                # Headers reached the client, but its JSON body never arrives.
                print(f'PREVIEW FAULT: interrupted one committed response at {self.path}; recover using its receipt.', flush=True)
                raise ConnectionResetError('Opt-in preview response interruption')
            await send(message)

        await self.app(scope, receive, intercepted)


def main():
    global PREVIEW_REPLY_READ_DELAY
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--interrupt-first-ticket-response', action='store_true', help='Preview only: truncate the first successful ticket creation response after committing it.')
    parser.add_argument('--interrupt-first-customer-response', action='store_true', help='Preview only: truncate the first successful customer creation response after committing it.')
    parser.add_argument('--interrupt-first-message-response', action='store_true', help='Preview only: truncate one committed article response to test locked drafts and receipt recovery.')
    parser.add_argument('--saved-reply-read-delay', type=float, choices=[0,1,2,3,4,5], default=0, help='Preview only: delay native reply detail reads by this many seconds for draft-race checks.')
    parser.add_argument('--email-status-fixture', choices=['unconfirmed','success','fail'], default='unconfirmed', help='Synthetic native email metadata for interface checks; never real delivery.')
    parser.add_argument('--interrupt-first-portal-response', action='store_true', help='Synthetic only: truncate a committed customer reply response.')
    parser.add_argument('--web-conversation-fixture', action='store_true', help='Synthetic only: make sample104 a web request for composer qualification.')
    parser.add_argument('--interrupt-first-portal-creation', action='store_true', help='Synthetic only: truncate a committed customer creation response.')
    args = parser.parse_args()
    if args.web_conversation_fixture:
        next(row for row in PREVIEW_TICKETS if row['id']==104)['create_article_type']='web'
        PREVIEW_MESSAGES[104][0]['type']='web'
        PREVIEW_MESSAGES[104].append({'id':10499,'ticket_id':104,'created_at':utcnow().isoformat(),'created_by_id':3,'from':'Nadia Rahman','type':'note','sender':'Agent','internal':True,'body':'Sample private staff-only note — never shown in customer requests.','content_type':'text/plain','attachments':[{'id':1,'filename':'sample-private.txt','size':len(SAMPLE_FILE)}]})
        PREVIEW_FILES[104,10499,1]=SAMPLE_FILE
    PREVIEW_MESSAGES[101][1]['preferences']={} if args.email_status_fixture=='unconfirmed' else {'delivery_status':args.email_status_fixture,'delivery_retry':1,'delivery_status_date':utcnow().isoformat()}
    PREVIEW_REPLY_READ_DELAY=args.saved_reply_read_delay
    with tempfile.TemporaryDirectory(prefix='priyo-preview-') as folder:
        config=Settings(database_url='sqlite:///'+folder+'/sample.db',webhook_secret=secrets.token_hex(32),operator_token=secrets.token_hex(32),zammad_url='http://127.0.0.1:8111',public_origin='http://127.0.0.1:5173',preview=True)
        engine,sessions=connect(config.database_url.get_secret_value());migrate(engine);seed(sessions)
        app=create_app(config,engine,sessions)
        app.state.attachment_scanner=scan_sample
        @app.post('/cx/preview/session',dependencies=[Depends(mutation)])
        def sample_session():
            response=JSONResponse({'sample_session':True});response.set_cookie('priyo_preview','sample-supervisor',httponly=True,samesite='strict',path='/');return response
        @app.post('/cx/preview/customer-session',dependencies=[Depends(mutation)])
        def sample_customer_session():
            response=JSONResponse({'sample_session':True});response.set_cookie('priyo_preview','sample-customer',httponly=True,samesite='strict',path='/');return response
        stub=uvicorn.Server(uvicorn.Config(native,host='127.0.0.1',port=8111,log_level='warning',access_log=False))
        thread=threading.Thread(target=stub.run,daemon=True);thread.start()
        print('LOCAL PREVIEW: sample data only. API :8100, sample native service :8111. No real customer data. Start the Vite workspace on :5173.',flush=True)
        served=app
        if args.interrupt_first_ticket_response:served=InterruptFirstTicketResponse(served)
        if args.interrupt_first_customer_response:served=InterruptFirstTicketResponse(served,path='/cx/desk/customers')
        if args.interrupt_first_message_response:served=InterruptFirstTicketResponse(served,path='/cx/desk/tickets/{id}/messages')
        if args.interrupt_first_portal_creation:served=InterruptFirstTicketResponse(served,path='/cx/portal/tickets')
        if args.interrupt_first_portal_response:served=InterruptFirstTicketResponse(served,path='/cx/portal/tickets/{id}/messages')
        try:uvicorn.run(served,host='127.0.0.1',port=8100,log_level='warning',access_log=False)
        finally:stub.should_exit=True;thread.join(timeout=5);engine.dispose()

if __name__=='__main__':main()
